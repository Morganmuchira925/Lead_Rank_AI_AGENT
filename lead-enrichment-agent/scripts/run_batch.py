#!/usr/bin/env python3
"""Batch runner: CSV of company names in, ranked scored CSV out.

Designed for the Gemini free tier:
  - skips companies already scored, so a crashed run resumes
  - paces requests with a fixed gap between companies
  - retries rate-limit errors with exponential backoff
  - caches raw research so re-scoring never costs a search

Usage
-----
    python scripts/run_batch.py                      # all of data/companies.csv
    python scripts/run_batch.py --limit 5            # first 5 only
    python scripts/run_batch.py --company "Acme Inc" # one company
    python scripts/run_batch.py --force              # re-run already-scored rows
"""

import argparse
import asyncio
import csv
import inspect
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

from lead_agent import cache, config  # noqa: E402

load_dotenv(config.ENV_PATH)

from google.adk.runners import Runner  # noqa: E402
from google.adk.sessions import InMemorySessionService  # noqa: E402
from google.genai import types  # noqa: E402

from lead_agent.agent import root_agent  # noqa: E402

RATE_LIMIT_MARKERS = ("429", "resource_exhausted", "rate limit", "quota")


def is_rate_limit(err: Exception) -> bool:
    text = str(err).lower()
    return any(marker in text for marker in RATE_LIMIT_MARKERS)


async def maybe_await(value):
    return await value if inspect.isawaitable(value) else value


def read_companies(limit: int | None) -> list[str]:
    if not config.INPUT_CSV.exists():
        sys.exit(f"Missing input file: {config.INPUT_CSV}")
    names: list[str] = []
    with config.INPUT_CSV.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            name = (row.get("company") or "").strip()
            if name:
                names.append(name)
    return names[:limit] if limit else names


async def run_one(runner, session_service, company: str) -> str:
    """Runs the full pipeline for one company. Returns the agent's final text."""
    session_id = f"batch-{abs(hash(company))}-{int(time.time())}"
    await maybe_await(
        session_service.create_session(
            app_name=config.APP_NAME,
            user_id=config.USER_ID,
            session_id=session_id,
        )
    )

    message = types.Content(
        role="user",
        parts=[types.Part(text=f"Research and score this company: {company}")],
    )

    final_text = "(no final response)"
    async for event in runner.run_async(
        user_id=config.USER_ID,
        session_id=session_id,
        new_message=message,
    ):
        if event.is_final_response():
            if event.content and event.content.parts:
                final_text = event.content.parts[0].text or final_text

    # Persist the raw research so a future re-score costs zero searches.
    session = await maybe_await(
        session_service.get_session(
            app_name=config.APP_NAME,
            user_id=config.USER_ID,
            session_id=session_id,
        )
    )
    findings = (session.state or {}).get("research_findings") if session else None
    if findings:
        cache.save_findings(company, findings)

    return final_text


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--company", type=str, default=None)
    parser.add_argument("--force", action="store_true", help="re-run scored companies")
    args = parser.parse_args()

    companies = [args.company] if args.company else read_companies(args.limit)
    if not companies:
        sys.exit("No companies to process.")

    session_service = InMemorySessionService()
    runner = Runner(
        agent=root_agent,
        app_name=config.APP_NAME,
        session_service=session_service,
    )

    print(f"{len(companies)} companies queued")
    print(f"model requests logged today: {cache.request_count_today()}")
    print(f"pacing: {config.SECONDS_BETWEEN_COMPANIES}s between companies\n")

    processed = skipped = failed = 0

    for index, company in enumerate(companies, start=1):
        if not args.force and cache.has_result(company):
            row = cache.get_result(company)
            if row and row["score"] is not None:
                print(f"[{index}/{len(companies)}] {company} — cached "
                      f"(score {row['score']}), skipping")
                skipped += 1
                continue

        backoff = config.INITIAL_BACKOFF_SECONDS
        for attempt in range(1, config.MAX_RETRIES + 1):
            try:
                print(f"[{index}/{len(companies)}] {company} — researching…")
                text = await run_one(runner, session_service, company)
                cache.log_usage(company, "pipeline", ok=True)
                print(f"    {text.strip()[:160]}")
                processed += 1
                break
            except Exception as err:  # noqa: BLE001
                if is_rate_limit(err) and attempt < config.MAX_RETRIES:
                    print(f"    rate limited, waiting {backoff:.0f}s "
                          f"(attempt {attempt}/{config.MAX_RETRIES})")
                    cache.log_usage(company, "pipeline", ok=False, note="rate limit")
                    await asyncio.sleep(backoff)
                    backoff *= 2
                    continue
                print(f"    FAILED: {type(err).__name__}: {err}")
                cache.log_usage(company, "pipeline", ok=False, note=str(err)[:300])
                failed += 1
                break

        if index < len(companies):
            await asyncio.sleep(config.SECONDS_BETWEEN_COMPANIES)

    written = cache.export_csv()
    print(f"\nprocessed {processed} | skipped {skipped} | failed {failed}")
    print(f"{written} scored rows written to {config.RESULTS_CSV}")


if __name__ == "__main__":
    asyncio.run(main())

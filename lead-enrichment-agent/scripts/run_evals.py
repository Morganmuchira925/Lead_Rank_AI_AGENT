#!/usr/bin/env python3
"""Eval harness. Run this BEFORE tuning prompts, and after every change.

Without this you cannot tell a real improvement from a lucky run. It is the
step most people skip, and it is the difference between a tool and a demo.

It reports three numbers:
  MAE           average absolute gap between the agent's score and yours
  Verdict match how often the agent agrees with you on good-fit vs bad-fit
  Sourced       how often the score carried at least one real URL

Verdict match is the number that matters. MAE of 12 with perfect verdict
agreement is a working agent. MAE of 5 that flips good and bad is not.

Usage
-----
    python scripts/run_evals.py                # uses cached research if present
    python scripts/run_evals.py --fresh        # re-searches everything
"""

import argparse
import asyncio
import inspect
import json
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

from lead_agent.agent import root_agent, scorer  # noqa: E402

GOOD_FIT_THRESHOLD = 60


async def maybe_await(value):
    return await value if inspect.isawaitable(value) else value


async def score_from_cache(company: str, findings: str) -> None:
    """Runs ONLY the scorer, seeding the research into session state.

    This is why research is cached: prompt tuning costs zero searches.
    """
    session_service = InMemorySessionService()
    runner = Runner(
        agent=scorer,
        app_name=config.APP_NAME,
        session_service=session_service,
    )
    session_id = f"eval-{abs(hash(company))}-{int(time.time())}"
    await maybe_await(
        session_service.create_session(
            app_name=config.APP_NAME,
            user_id=config.USER_ID,
            session_id=session_id,
            state={"research_findings": findings},
        )
    )
    message = types.Content(
        role="user",
        parts=[types.Part(text=f"Score this company: {company}")],
    )
    async for event in runner.run_async(
        user_id=config.USER_ID,
        session_id=session_id,
        new_message=message,
    ):
        _ = event.is_final_response()


async def score_fresh(company: str) -> None:
    """Runs the full research + score pipeline."""
    session_service = InMemorySessionService()
    runner = Runner(
        agent=root_agent,
        app_name=config.APP_NAME,
        session_service=session_service,
    )
    session_id = f"evalfresh-{abs(hash(company))}-{int(time.time())}"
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
    async for event in runner.run_async(
        user_id=config.USER_ID,
        session_id=session_id,
        new_message=message,
    ):
        _ = event.is_final_response()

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


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fresh", action="store_true", help="re-search every company")
    args = parser.parse_args()

    cases = json.loads(config.EVALS_PATH.read_text(encoding="utf-8"))
    if not cases:
        sys.exit("data/evals.json is empty. Write your own 15 cases first.")

    rows = []
    for index, case in enumerate(cases, start=1):
        company = case["company"]
        expected = int(case["expected_score"])

        findings = None if args.fresh else cache.get_findings(company)
        try:
            if findings:
                print(f"[{index}/{len(cases)}] {company} — scoring from cache")
                await score_from_cache(company, findings)
            else:
                print(f"[{index}/{len(cases)}] {company} — full run")
                await score_fresh(company)
        except Exception as err:  # noqa: BLE001
            print(f"    FAILED: {type(err).__name__}: {err}")
            continue

        result = cache.get_result(company)
        actual = result["score"] if result and result["score"] is not None else None
        sources = (result["sources"] if result else "") or ""

        rows.append(
            {
                "company": company,
                "expected": expected,
                "actual": actual,
                "sourced": "http" in sources,
                "note": case.get("note", ""),
            }
        )
        await asyncio.sleep(config.SECONDS_BETWEEN_COMPANIES)

    scored = [r for r in rows if r["actual"] is not None]
    if not scored:
        sys.exit("\nNo companies scored. Check your API key and quota.")

    mae = sum(abs(r["actual"] - r["expected"]) for r in scored) / len(scored)
    verdict_hits = sum(
        1
        for r in scored
        if (r["actual"] >= GOOD_FIT_THRESHOLD) == (r["expected"] >= GOOD_FIT_THRESHOLD)
    )
    sourced = sum(1 for r in scored if r["sourced"])

    print("\n" + "-" * 68)
    print(f"{'company':<28}{'yours':>7}{'agent':>7}{'gap':>6}{'src':>6}")
    print("-" * 68)
    for r in sorted(scored, key=lambda x: -abs(x["actual"] - x["expected"])):
        gap = r["actual"] - r["expected"]
        print(f"{r['company'][:27]:<28}{r['expected']:>7}{r['actual']:>7}"
              f"{gap:>+6}{'yes' if r['sourced'] else 'NO':>6}")
    print("-" * 68)
    print(f"cases scored     {len(scored)}/{len(cases)}")
    print(f"MAE              {mae:.1f}")
    print(f"verdict match    {verdict_hits}/{len(scored)} "
          f"({100 * verdict_hits / len(scored):.0f}%)")
    print(f"sourced scores   {sourced}/{len(scored)}")
    print("\nFix the largest gaps first, and fix them in the instruction —"
          "\nnot by switching models.")


if __name__ == "__main__":
    asyncio.run(main())

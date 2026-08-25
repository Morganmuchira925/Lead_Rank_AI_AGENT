"""SQLite storage for results and cached research.

Why this exists: the free tier is generous for real work but easy to burn on
debugging. Every company you research is stored here, so re-runs cost nothing
and a crashed batch resumes instead of restarting.
"""

import csv
import sqlite3
from typing import Optional

from .config import DB_PATH, RESULTS_CSV

SCHEMA = """
CREATE TABLE IF NOT EXISTS results (
    company     TEXT PRIMARY KEY,
    score       INTEGER,
    reasoning   TEXT,
    sources     TEXT,
    findings    TEXT,
    created_at  TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS usage (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    company     TEXT,
    stage       TEXT,
    ok          INTEGER,
    note        TEXT,
    created_at  TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def upsert_result(
    company: str,
    score: int,
    reasoning: str,
    sources: str,
    findings: str = "",
) -> None:
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO results (company, score, reasoning, sources, findings)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(company) DO UPDATE SET
                score=excluded.score,
                reasoning=excluded.reasoning,
                sources=excluded.sources,
                findings=CASE
                    WHEN excluded.findings != '' THEN excluded.findings
                    ELSE results.findings
                END,
                created_at=CURRENT_TIMESTAMP
            """,
            (company.strip(), int(score), reasoning, sources, findings),
        )


def get_result(company: str) -> Optional[sqlite3.Row]:
    with connect() as conn:
        cur = conn.execute(
            "SELECT * FROM results WHERE lower(company) = lower(?)",
            (company.strip(),),
        )
        return cur.fetchone()


def has_result(company: str) -> bool:
    return get_result(company) is not None


def save_findings(company: str, findings: str) -> None:
    """Stores raw research so the company can be re-scored without searching again."""
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO results (company, score, reasoning, sources, findings)
            VALUES (?, NULL, '', '', ?)
            ON CONFLICT(company) DO UPDATE SET findings=excluded.findings
            """,
            (company.strip(), findings),
        )


def get_findings(company: str) -> Optional[str]:
    row = get_result(company)
    if row and row["findings"]:
        return row["findings"]
    return None


def log_usage(company: str, stage: str, ok: bool, note: str = "") -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO usage (company, stage, ok, note) VALUES (?, ?, ?, ?)",
            (company, stage, 1 if ok else 0, note),
        )


def request_count_today() -> int:
    """Rough count of model requests logged today, for free-tier awareness."""
    with connect() as conn:
        cur = conn.execute(
            "SELECT COUNT(*) AS n FROM usage WHERE date(created_at) = date('now')"
        )
        return cur.fetchone()["n"]


def export_csv() -> int:
    """Writes all scored rows to results.csv, ranked best first."""
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT company, score, reasoning, sources
            FROM results
            WHERE score IS NOT NULL
            ORDER BY score DESC
            """
        ).fetchall()

    with RESULTS_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["company", "score", "reasoning", "sources"])
        for r in rows:
            writer.writerow([r["company"], r["score"], r["reasoning"], r["sources"]])
    return len(rows)

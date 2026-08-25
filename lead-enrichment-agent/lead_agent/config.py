"""Central configuration. Edit values here, not scattered through the code."""

import pathlib

# --- Paths -------------------------------------------------------------------

PACKAGE_DIR = pathlib.Path(__file__).resolve().parent
PROJECT_DIR = PACKAGE_DIR.parent
DATA_DIR = PROJECT_DIR / "data"
OUTPUT_DIR = PROJECT_DIR / "output"

DB_PATH = OUTPUT_DIR / "leads.db"
RESULTS_CSV = OUTPUT_DIR / "results.csv"
INPUT_CSV = DATA_DIR / "companies.csv"
EVALS_PATH = DATA_DIR / "evals.json"
ICP_PATH = PACKAGE_DIR / "icp.md"
ENV_PATH = PACKAGE_DIR / ".env"

OUTPUT_DIR.mkdir(exist_ok=True)

# --- Model -------------------------------------------------------------------
# Flash has the largest free-tier allowance and is plenty for this task.
# Do not switch to Pro to fix bad output. Fix the instruction instead.
MODEL = "gemini-3.6-flash"

# --- Free-tier pacing --------------------------------------------------------
# Free-tier limits are per project (requests per minute, tokens per minute,
# requests per day) and daily quotas reset at midnight Pacific time.
# Check your live limits in Google AI Studio and tune these two numbers.
#
# This pipeline costs 2 model requests per company (researcher + scorer).
# Daily company budget = (your requests-per-day allowance) / 2.

SECONDS_BETWEEN_COMPANIES = 4.0   # spacing to stay under requests-per-minute
MAX_RETRIES = 5                   # retries on a rate-limit error
INITIAL_BACKOFF_SECONDS = 10.0    # doubles on each retry

# --- Run identity ------------------------------------------------------------

APP_NAME = "lead_enrichment"
USER_ID = "local_user"


def load_icp() -> str:
    """Reads the ideal customer profile from icp.md."""
    return ICP_PATH.read_text(encoding="utf-8").strip()

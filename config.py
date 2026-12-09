"""Settings for the whole project. This is the only file you normally edit."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).parent

WEBSITE_URL = "https://analyst-assessment-production.up.railway.app"
API_BASE = WEBSITE_URL + "/api/v1"
OPENAPI_URL = WEBSITE_URL + "/api/openapi.json"

# If the pipeline picks the wrong Bellhaven parent account, put the right id here, e.g. "acc_001" or 1.
BELLHAVEN_PARENT_ID = None

# Website pages whose address contains any of these words are NOT scraped
# (so we never mistake the CRM browser or the API docs for the public website).
SKIP_PATH_WORDS = ["api", "crm", "admin", "login", "logout", "docs", "static", "assets"]
MAX_PAGES = 300

# Website care wording (left) mapped to the CRM's care types (right).
# The CRM uses: Independent Living, Assisted Living, Memory Care, Skilled Nursing.
CARE_SYNONYMS = {
    "independent living": "Independent Living",
    "assisted living": "Assisted Living",
    "memory": "Memory Care",            # "Memory Care", "Memory Support"
    "skilled nursing": "Skilled Nursing",
    "nursing": "Skilled Nursing",       # "Short-Term Rehabilitation & Nursing"
    "rehab": "Skilled Nursing",
}

# Extra fields to send when creating a new account, if the API demands them (see check_setup output).
CREATE_EXTRA_FIELDS = {}

# Safety brake for daily runs: if the scraper finds fewer locations than this share of the
# Bellhaven accounts in the CRM, stop instead of proposing to deactivate everything.
MIN_SCRAPE_RATIO = 0.5

DB_PATH = BASE_DIR / "state.db"
OUTPUT_DIR = BASE_DIR / "output"


def get_token():
    token = os.environ.get("BELLHAVEN_TOKEN", "").strip()
    token_file = BASE_DIR / "token.txt"
    if not token and token_file.exists():
        token = token_file.read_text().strip()
    if not token:
        raise SystemExit("No API token found. Paste your token into token.txt (one line, nothing else).")
    return token

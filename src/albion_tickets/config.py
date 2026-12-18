"""Fixed settings. Nothing personal lives here: the points total is in data/."""
import os
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

BASE_URL = "https://www.brightonandhovealbion.com"
ALLOWED_HOST = "www.brightonandhovealbion.com"
USER_AGENT = "albion-tickets/0.1 (personal reminder tool)"
REQUEST_TIMEOUT = 20
REQUEST_PAUSE_S = 2

# Set from the source recon (docs/superpowers/notes/2026-11-13-source-recon.md).
LISTING_PATHS: list[str] = ["/all-latest-news"]
FIXTURES_PATH: str | None = "/fixtures-first-team-men"

TZ = ZoneInfo("Europe/London")

# Thursdays of European rounds Albion have reached but whose tie isn't drawn,
# so no source lists it yet (see europe.py). Update each season: 2026-27
# Conference League round of 16, reached by finishing in the top eight.
EUROPEAN_NIGHTS: list[date] = [date(2027, 3, 11), date(2027, 3, 18)]
CALENDAR_NAME = "Albion tickets"

REPO_DIR = Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    """Where all local state lives. ALBION_DATA_DIR overrides (used by tests)."""
    override = os.environ.get("ALBION_DATA_DIR")
    return Path(override) if override else REPO_DIR / "data"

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
CALENDAR_NAME = "Albion tickets"

# This season's European knockout rounds (see europe.py): name, legs, reached
# (known to be through before any tie is listed), and a final's city. Update
# each season. 2026-27: top eight in the league phase, so straight into the
# round of 16 (dates from UEFA's calendar).
EUROPEAN_COMPETITION = "UEFA Conference League"
EUROPEAN_ROUNDS: list[tuple[str, list[date], bool, str]] = [
    ("round of 16", [date(2027, 3, 11), date(2027, 3, 18)], True, ""),
    ("quarter-final", [date(2027, 4, 8), date(2027, 4, 15)], False, ""),
    ("semi-final", [date(2027, 4, 29), date(2027, 5, 6)], False, ""),
    ("final", [date(2027, 6, 2)], False, "Istanbul"),
]
# Where Albion finished in the league phase: the higher-placed club plays the
# second leg at home (europe.seeded_home). 2026-27: sixth.
EUROPEAN_LEAGUE_POSITION: int | None = 6
# The club's supporter-information pages for European home legs (europe_page.py):
# the home leg's day and its sale dates. On the main website, though reached
# from the ticket menu. Check the address each round.
EUROPEAN_INFO_PATHS: list[str] = ["/uefa-conference-supporter-info"]

REPO_DIR = Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    """Where all local state lives. ALBION_DATA_DIR overrides (used by tests)."""
    override = os.environ.get("ALBION_DATA_DIR")
    return Path(override) if override else REPO_DIR / "data"

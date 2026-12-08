"""Find ticket-news articles in the all-news listing page."""
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from . import config
from .payload import unescape

_ITEM = re.compile(
    r'(\w+)\.name="((?:[^"\\]|\\.)*)";\1\.slug="([^"]+)";\1\.mediaType="Article";'
    r'.{0,2000}?\1\.publishDateTime="([^"]+)";\1\.categories=\[\{name:"([^"]+)"',
    re.DOTALL,
)
_EXCLUDE = re.compile(r"\b(wsl|women'?s?|academy|under-\d+s|u\d{2}s?)\b", re.IGNORECASE)


@dataclass(frozen=True)
class ArticleRef:
    url: str
    title: str
    published: date


def article_count(listing_html: str) -> int:
    """How many articles of any kind the listing holds (0 means the format changed)."""
    return sum(1 for _ in _ITEM.finditer(listing_html))


TICKET_NEWS, FIXTURE_NEWS = "Ticket News", "Fixture News"

# Cup draws are news wherever the club files them: the 2026-27 FA Cup
# third-round draw came as "Club news". A result ("Albion draw 0-0") names no
# cup, and match reports and previews never announce one.
_DRAW = re.compile(r"\b(draw|drawn)\b", re.IGNORECASE)
_CUP = re.compile(r"\b(fa cup|carabao cup|league cup|efl cup|europa league|champions league|conference league)\b",
                  re.IGNORECASE)
_NOT_DRAWS = {"Match Reports", "Match Previews"}


def _is_draw(title: str, slug: str, category: str) -> bool:
    words = f"{title} {slug.replace('-', ' ')}"
    return category not in _NOT_DRAWS and bool(_DRAW.search(words) and _CUP.search(words))


def articles(listing_html: str, category: str) -> list[ArticleRef]:
    """The men's first-team articles of one category in the listing."""
    return _matching(listing_html, lambda title, slug, cat: cat == category)


def draw_articles(listing_html: str) -> list[ArticleRef]:
    """The men's first-team cup draw announcements, in any category."""
    return _matching(listing_html, _is_draw)


def _matching(listing_html: str, wanted: Callable[[str, str, str], bool]) -> list[ArticleRef]:
    found: dict[str, ArticleRef] = {}
    for m in _ITEM.finditer(listing_html):
        title, slug, when, cat = unescape(m.group(2)), m.group(3), m.group(4), m.group(5)
        if not wanted(title, slug, cat) or _EXCLUDE.search(title) or _EXCLUDE.search(slug.replace("-", " ")):
            continue
        url = f"{config.BASE_URL}/media-article/{slug}"
        found.setdefault(url, ArticleRef(url, title, date.fromisoformat(when[:10])))
    return list(found.values())


def ticket_articles(listing_html: str) -> list[ArticleRef]:
    return articles(listing_html, TICKET_NEWS)

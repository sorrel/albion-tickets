"""The club's European supporter-information page: the home leg's day and its sale stages.

The page (`config.EUROPEAN_INFO_PATHS`) is reached from the ticket menu but
lives on the main website, and its folded sections are all in the HTML.
"Home fixture on sale dates" gives one stage a line:

    Season ticket holders | Monday 21 December at 9am | Up to two guest tickets per fan number

and the terms name the day: "The match will take place on Thursday 18 March".
Which round it is comes from that day (europe.py matches it to a leg).
"""
import re
from dataclasses import dataclass
from datetime import date
from html import unescape

from .dates import parse_day_date
from .model import Stage
from .parse_stages import parse_stages

_HEADING = re.compile(r">\s*Home fixture on sale dates\s*<", re.IGNORECASE)
_NEXT_SECTION = "accordion-tab-title"
_TAKES_PLACE = re.compile(r"match will take place on\s+([^,.]+)", re.IGNORECASE)
_LINE_BREAK = re.compile(r"<br\s*/?>|</(?:p|div|li|h\d|tr)>", re.IGNORECASE)
_TAG = re.compile(r"<[^>]+>")
_HIDDEN = re.compile(r"<(script|style)\b.*?</\1>", re.IGNORECASE | re.DOTALL)


@dataclass(frozen=True)
class HomeLeg:
    day: date | None  # None: the page doesn't say (or not in a way that can be read)
    stages: list[Stage]
    unreadable: list[str]  # stage lines whose date couldn't be read
    has_sales: bool  # the "on sale dates" section is there at all


def _text(html: str) -> str:
    """HTML → text, a line per paragraph or line break."""
    return unescape(_TAG.sub("", _LINE_BREAK.sub("\n", _HIDDEN.sub("", html)))).replace("\xa0", " ")


def _sales_section(html: str) -> str | None:
    if (m := _HEADING.search(html)) is None:
        return None
    end = html.find(_NEXT_SECTION, m.end())
    return _text(html[m.end() - 1: end if end != -1 else m.end() + 20_000])


def parse(html: str, today: date) -> HomeLeg | None:
    """What the page says of the home leg; None if it says nothing this tool can use."""
    text = _text(html)
    day = None
    if said := _TAKES_PLACE.search(text):
        day = parse_day_date(said.group(1), before=None, after=today)
    section = _sales_section(html)
    if day is None and section is None:
        return None
    stages, unreadable = [], []
    if section is not None:
        lines = "\n".join(line.replace("|", ":", 1) for line in section.splitlines())  # "who | when | …"
        stages, unreadable = parse_stages(lines, day, today)
    return HomeLeg(day, stages, unreadable, section is not None)

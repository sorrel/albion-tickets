"""Shared pieces of terminal output: dates, competition names, match cells, tables.

Widths are always measured on plain text and styling applied afterwards,
since an ANSI escape takes no columns.
"""
import re
from datetime import datetime
from itertools import pairwise

import click

from . import config
from .europe import european_night, sunday_after
from .model import short_name
from .store import MatchRecord

_COMP = {"Premier League": "PL", "UEFA Europa League": "Europa", "UEFA Conference League": "Conference",
         "UEFA Champions League": "Champions"}

# 'Sat 02 Jan 12:30' or 'Sat 2 Jan 12.30pm', with or without the time
_DATE = re.compile(r"\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun)( \d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b)"
                   r"(?:([ ,]+)(\d\d:\d\d|\d{1,2}(?:[.:]\d\d)?[ap]m)\b)?")
_ESCAPES = re.compile(r"\x1b\[[0-9;]*m")

type RGB = tuple[int, int, int]

# The usual kick-off times, earliest to latest, run through the spectrum from red to pink.
TIME_COLOURS: dict[str, RGB] = {
    "12:30": (255, 85, 85), "14:00": (255, 150, 50), "14:30": (255, 215, 60), "15:00": (90, 220, 90),
    "17:30": (50, 215, 215), "19:30": (90, 155, 255), "19:45": (175, 125, 255), "20:00": (255, 110, 215)}
# The week runs through the same order in paler shades, so a day isn't mistaken for a time.
DAY_COLOURS: dict[str, RGB] = {
    "Mon": (255, 175, 175), "Tue": (255, 205, 155), "Wed": (250, 240, 165), "Thu": (185, 240, 185),
    "Fri": (170, 235, 240), "Sat": (170, 200, 255), "Sun": (220, 185, 255)}


def when(moment: datetime | str | None) -> str:
    """'2026-12-02T20:15…' → 'Wed 02 Dec 20:15' (two-digit days, so columns line up)."""
    if not moment:
        return "—"
    if isinstance(moment, str):
        moment = datetime.fromisoformat(moment)
    return f"{moment.astimezone(config.TZ):%a %d %b %H:%M}"


def day(moment: datetime | str | None) -> str:
    """As `when`, without the time."""
    return when(moment)[:10] if moment else "—"


def comp(name: str) -> str:
    """A competition's short name for tables: 'UEFA Conference League' → 'Conference'."""
    return _COMP.get(name, name)


def match_cells(key: str, rec: MatchRecord, european_nights: set | None = None) -> list[str]:
    """The Match, Comp and Kick-off cells every match table shares.

    Given the European nights, a league game they move shows on its Sunday (europe.py).
    """
    s = rec.summary
    if rec.news.get("postponed"):
        kickoff_cell = "postponed"
    elif night := european_night(s.get("competition", ""), rec.kickoff, european_nights or set()):
        kickoff_cell = when(sunday_after(night)) + "?"
    else:  # "?" marks a date or time the club hasn't fixed yet
        unsure = not (s.get("kickoff_confirmed", True) and s.get("date_confirmed", True))
        kickoff_cell = when(rec.kickoff) + ("?" if unsure else "")
    return [short_name(s.get("opponent", key), rec.home), comp(s.get("competition", "")), kickoff_cell]


def _minutes(clock: str) -> int:
    """Minutes past midnight: '19:30' or '7.30pm'."""
    hour, minute = re.match(r"(\d+)(?:[.:](\d\d))?", clock).groups(default="0")
    if clock[-1] == "m":
        hour = int(hour) % 12 + (12 if clock.endswith("pm") else 0)
    return int(hour) * 60 + int(minute)


def time_colour(clock: str) -> RGB:
    """A time's place in the spectrum: one not listed blends its neighbours, or takes the nearest end."""
    at = _minutes(clock)
    stops = [(_minutes(t), colour) for t, colour in TIME_COLOURS.items()]
    for (start, low), (end, high) in pairwise(stops):
        if at <= end:
            share = max(0, at - start) / (end - start)
            return tuple(round(a + (b - a) * share) for a, b in zip(low, high, strict=True))
    return stops[-1][1]


def colour_dates(text: str) -> str:
    """Finished output with every date's weekday and time in their own colours.

    Applied once, as text is printed, so all commands match. Whatever style
    surrounds a date (a dim row, a bold title) carries on after each colour.
    """
    def paint(found: re.Match) -> str:
        before = text[:found.start()].rpartition("\x1b[0m")[2]
        around = "".join(_ESCAPES.findall(before))
        weekday, date, gap, clock = found.groups()
        out = click.style(weekday, fg=DAY_COLOURS[weekday]) + around + date
        return out + gap + click.style(clock, fg=time_colour(clock)) + around if clock else out

    return _DATE.sub(paint, text)


def echo(text: str, err: bool = False) -> None:
    """Print for reading: `click.echo` with the dates coloured (plain when piped)."""
    click.echo(colour_dates(text), err=err)


def table(rows: list[list[str]], header: list[str], styles: list[dict] | None = None) -> str:
    """Rows under a bold header and a dim rule; each row's style (if any) applied last."""
    widths = [max(len(r[i]) for r in [header, *rows]) for i in range(len(header))]
    line = lambda r: "  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)).rstrip()
    styles = styles or [{}] * len(rows)
    styled = (click.style(line(r), **st) if st else line(r) for r, st in zip(rows, styles, strict=True))
    rule = "─" * len(line(["x" * w for w in widths]))
    return "\n".join([click.style(line(header), bold=True), click.style(rule, dim=True), *styled])


def title(text: str) -> str:
    return click.style(text, fg="yellow", bold=True)


def dim(text: str) -> str:
    return click.style(text, dim=True)

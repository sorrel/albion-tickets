"""League games after a European Thursday: the Premier League moves them to the Sunday.

A club that plays in the Conference League (or the Europa League) on a
Thursday never plays the league on the Friday or Saturday after. Until the
club announces the new date, such a game is shown on the Sunday at 2pm and
marked unconfirmed. Nothing is recorded: the move is worked out afresh each
time from the match's latest kick-off, so the club's own date (a Fixture News
article, the fixtures page, a saved ticket page) takes over the moment it
leaves the Saturday, and arrives as an ordinary kick-off move.

The European nights are the Thursdays of tracked European ties, plus
`config.EUROPEAN_NIGHTS`: rounds Albion have reached whose opponent isn't
drawn yet, so no source lists the tie.
"""
from collections.abc import Iterable
from dataclasses import replace
from datetime import date, datetime, time, timedelta

from . import config
from .dates import at_london
from .model import Match
from .notices import spoken
from .store import State

EUROPEAN = ("UEFA Conference League", "UEFA Europa League")  # Thursday competitions
THURSDAY = 3
SUNDAY_KICKOFF = time(14, 0)  # the usual Sunday slot, until the club says


def nights(state: State, reserved: Iterable[date] | None = None) -> set[date]:
    """Thursdays Albion play in Europe: tracked ties and reserved rounds."""
    out = set(config.EUROPEAN_NIGHTS if reserved is None else reserved)
    for rec in state.matches.values():
        if rec.summary.get("competition") in EUROPEAN and rec.kickoff is not None:
            out.add(rec.kickoff.astimezone(config.TZ).date())
    return {d for d in out if d.weekday() == THURSDAY}


def european_night(competition: str, kickoff: datetime | None, thursdays: set[date]) -> date | None:
    """The European Thursday a league kick-off falls one or two days after, if any."""
    if competition != "Premier League" or kickoff is None:
        return None
    day = kickoff.astimezone(config.TZ).date()
    return next((day - timedelta(days=d) for d in (1, 2) if day - timedelta(days=d) in thursdays), None)


def sunday_after(night: date) -> datetime:
    """When a game moved by a European night is shown: that Sunday at 2pm."""
    return at_london(night + timedelta(days=3), SUNDAY_KICKOFF)


def after_europe(m: Match, thursdays: set[date]) -> Match:
    """m as it will be played: on the Sunday, unconfirmed, when it falls in the two days after a European night."""
    if m.postponed or (night := european_night(m.competition, m.kickoff, thursdays)) is None:
        return m
    note = (f"Listed for {spoken(m.kickoff.astimezone(config.TZ))}, but Albion play in Europe on "
            f"{night:%a} {night.day} {night:%b}, so the Premier League moves it to the Sunday. "
            "Shown at 2pm until the club confirms the date and time.")
    return replace(m, kickoff=sunday_after(night), kickoff_confirmed=False, moved_for_europe=True,
                   note="\n".join(filter(None, [m.note, note])))

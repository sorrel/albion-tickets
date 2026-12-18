"""The European knockout rounds: placeholders in the calendar, and the league games they move.

**Rounds.** `config.EUROPEAN_ROUNDS` lists this season's rounds and their
dates. Each round is, at any moment:

- *reached*: Albion are through (set in config, or a tracked tie falls in it).
  Each leg no tracked tie covers yet gets a placeholder, "opponent to be drawn".
- *pending*: not yet qualified, and still possible. Each leg gets a placeholder
  marked NOT YET QUALIFIED.
- *out*: the round before ended (its last leg plus `GRACE`, for the next tie to
  be listed) with no tie in this one, or that round was itself out. No
  placeholders: those already in the calendar are removed.

A real tie (from a draw article or the fixtures page) replaces its leg's
placeholder, and so qualifies the round. Before that, the fixtures page may
list a leg with no opponent yet ("Winner of …", "TBC"): `learn` keeps whether
it is at home and its kick-off (`state.europe_legs`), so the placeholder says
"(at home)" with the Amex as its location, or "(away)".

**League games.** A club that plays in Europe on a Thursday never plays the
league on the Friday or Saturday after. Such a game is shown on the Sunday at
2pm, marked unconfirmed, but only after rounds Albion have reached: after a
pending one its notes say it may move. Nothing is recorded: the move is worked
out afresh from the latest kick-off, so the club's own date takes over the
moment it leaves the Saturday, and arrives as an ordinary kick-off move.
"""
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from typing import Literal

from . import config, venues
from .dates import at_london
from .model import Match, season_of, slug
from .notices import Notice, spoken
from .store import State

EUROPEAN = ("UEFA Conference League", "UEFA Europa League")  # Thursday competitions
THURSDAY = 3
SUNDAY_KICKOFF = time(14, 0)  # the usual Sunday slot, until the club says
PLACEHOLDER_KICKOFF = time(20, 0)  # the usual UK time of a Conference League night
MATCH_LENGTH = timedelta(hours=2)
SAME_LEG = timedelta(days=3)  # a tie this close to a leg's date is that leg
GRACE = timedelta(days=4)  # after a round ends, how long the next round's tie may take to be listed

type Status = Literal["reached", "pending", "out"]


@dataclass(frozen=True)
class Round:
    name: str  # "quarter-final"
    legs: tuple[date, ...]
    reached: bool = False  # known to be through, before any tie is listed
    where: str = ""  # a final's city


def configured() -> tuple[Round, ...]:
    return tuple(Round(name, tuple(legs), reached, where) for name, legs, reached, where in config.EUROPEAN_ROUNDS)


def _rounds(rounds: Iterable[Round] | None) -> tuple[Round, ...]:
    return configured() if rounds is None else tuple(rounds)


def _competition() -> str:
    return config.EUROPEAN_COMPETITION.removeprefix("UEFA ")


def _ties(state: State) -> list[date]:
    """The days of every tracked European tie."""
    return [rec.kickoff.astimezone(config.TZ).date() for rec in state.matches.values()
            if rec.summary.get("competition") in EUROPEAN and rec.kickoff is not None]


def _tied(leg: date, ties: list[date]) -> bool:
    return any(abs(t - leg) <= SAME_LEG for t in ties)


def _reached(r: Round, ties: list[date]) -> bool:
    return r.reached or any(_tied(leg, ties) for leg in r.legs)


def statuses(state: State, now: datetime, rounds: Iterable[Round] | None = None) -> list[tuple[Round, Status]]:
    """Each round, in order, with where Albion stand in it."""
    ties = _ties(state)
    today = now.astimezone(config.TZ).date()
    out: list[tuple[Round, Status]] = []
    for r in _rounds(rounds):
        before = out[-1] if out else None
        if _reached(r, ties):
            status: Status = "reached"
        elif before and (before[1] == "out" or (before[1] == "reached" and today > max(before[0].legs) + GRACE)):
            status = "out"
        else:
            status = "pending"
        out.append((r, status))
    return out


def nights(state: State, rounds: Iterable[Round] | None = None) -> set[date]:
    """Thursdays Albion play in Europe: tracked ties, and every leg of a round reached."""
    ties = _ties(state)
    legs = [leg for r in _rounds(rounds) if _reached(r, ties) for leg in r.legs]
    return {d for d in [*ties, *legs] if d.weekday() == THURSDAY}


def maybe_nights(state: State, now: datetime, rounds: Iterable[Round] | None = None) -> dict[date, str]:
    """Thursdays Albion would play in Europe if they qualify: each leg of a pending round, with its name."""
    return {leg: r.name for r, status in statuses(state, now, rounds) if status == "pending"
            for leg in r.legs if leg.weekday() == THURSDAY}


def placeholders(state: State, now: datetime, rounds: Iterable[Round] | None = None) -> list[Notice]:
    """An event for each leg no tie covers yet, in every round still possible."""
    ties = _ties(state)
    out: list[Notice] = []
    previous: Round | None = None
    for r, status in statuses(state, now, rounds):
        for i, leg in enumerate(r.legs, 1):
            if status != "out" and not _tied(leg, ties):
                out.append(_placeholder(r, i, leg, status, previous, state.europe_legs.get(leg.isoformat())))
        previous = r
    return out


def learn(state: State, rows: Iterable, rounds: Iterable[Round] | None = None) -> None:
    """Keep what the fixtures page says of legs whose opponent isn't drawn: home or away, and kick-off.

    Rows (fixtures_page.Listed) near no leg are ignored. What was learnt stays
    when a row leaves the page: by then the real tie is listed and replaces the placeholder.
    """
    legs = [leg for r in _rounds(rounds) for leg in r.legs]
    for row in rows:
        day = row.kickoff.astimezone(config.TZ).date()
        if (leg := next((leg for leg in legs if abs(leg - day) <= SAME_LEG), None)) is not None:
            state.europe_legs[leg.isoformat()] = {"home": row.home, "kickoff": row.kickoff.isoformat()}


def owners(rounds: Iterable[Round] | None = None) -> set[str]:
    """Every placeholder's owner: worked out from the state, so always settled, and any not wanted may go."""
    return {_key(r, i).split(":", 1)[1] for r in _rounds(rounds) for i in range(1, len(r.legs) + 1)}


def _key(r: Round, i: int) -> str:
    leg = f"-{i}" if len(r.legs) > 1 else ""
    return f"europe:{season_of(r.legs[0])}-{slug(_competition())}-{slug(r.name)}{leg}"


def _placeholder(r: Round, i: int, leg: date, status: Status, previous: Round | None,
                 listed: dict | None) -> Notice:
    """One leg's event. `listed` is what the fixtures page said of it (europe_legs), if anything."""
    what = f"{_competition()} {r.name}"
    if len(r.legs) > 1:
        what += f", {'1st' if i == 1 else '2nd'} leg"
        if listed:
            what += " (at home)" if listed["home"] else " (away)"
    elif r.where:
        what += f", {r.where}"
    start = datetime.fromisoformat(listed["kickoff"]) if listed else at_london(leg, PLACEHOLDER_KICKOFF)
    if status == "reached":
        title = f"⚽ {what}: opponent to be drawn"
        notes = (f"A placeholder: Albion are through to the {r.name}. The draw decides the opponent and which "
                 "leg is at home. It is replaced by the real fixture once the club lists it.")
    else:
        title = f"⚽ NOT YET QUALIFIED: {what}"
        first = f"get through the {previous.name}" if previous else "qualify"
        notes = (f"A placeholder: ALBION HAVE NOT QUALIFIED FOR THIS YET. They must first {first}. "
                 "If they do, it is replaced by the real fixture and the Saturday league game after it moves "
                 "to the Sunday; if they go out, it is removed.")
    if listed:
        notes += ("\nHome or away and kick-off from the club's fixtures page: "
                  f"{config.BASE_URL}{config.FIXTURES_PATH or ''}")
    else:
        if len(r.legs) > 1:
            notes += "\nHome or away: not known yet; the club's fixtures page will say once the draw is made."
        notes += f"\nTime shown {spoken(start).rsplit(' ', 1)[1]} until the club gives one."
    home = venues.HOME if listed and listed["home"] else None
    return Notice(_key(r, i), title, start, start + MATCH_LENGTH, [], notes,
                  location=home.address if home else r.where, geo=(home.lat, home.lon) if home else None)


def european_night(competition: str, kickoff: datetime | None, thursdays: Iterable[date]) -> date | None:
    """The European Thursday a league kick-off falls one or two days after, if any."""
    if competition != "Premier League" or kickoff is None:
        return None
    day = kickoff.astimezone(config.TZ).date()
    return next((day - timedelta(days=d) for d in (1, 2) if day - timedelta(days=d) in thursdays), None)


def sunday_after(night: date) -> datetime:
    """When a game moved by a European night is shown: that Sunday at 2pm."""
    return at_london(night + timedelta(days=3), SUNDAY_KICKOFF)


def after_europe(m: Match, thursdays: set[date], maybe: dict[date, str] | None = None) -> Match:
    """m as it will be played: on the Sunday, unconfirmed, when it falls in the two days after a European night.

    After a night only `maybe` gives (a round not yet reached), it stays put, with a note that it may move.
    """
    if m.postponed:
        return m
    if (night := european_night(m.competition, m.kickoff, thursdays)) is not None:
        note = (f"Listed for {spoken(m.kickoff.astimezone(config.TZ))}, but Albion play in Europe on "
                f"{_day(night)}, so the Premier League moves it to the Sunday. "
                "Shown at 2pm until the club confirms the date and time.")
        return replace(m, kickoff=sunday_after(night), kickoff_confirmed=False, moved_for_europe=True,
                       note=_join(m.note, note))
    if maybe and (night := european_night(m.competition, m.kickoff, maybe)) is not None:
        sunday = sunday_after(night)
        note = (f"Moves to Sunday {sunday.day} {sunday:%b} if Albion reach the {_competition()} "
                f"{maybe[night]} ({_day(night)}).")
        return replace(m, note=_join(m.note, note))
    return m


def shown(m: Match, state: State, now: datetime) -> Match:
    """m as its fixture event shows it."""
    return after_europe(m, nights(state), maybe_nights(state, now))


def _day(d: date) -> str:
    return f"{d:%a} {d.day} {d:%b}"


def _join(*notes: str) -> str:
    return "\n".join(filter(None, notes))

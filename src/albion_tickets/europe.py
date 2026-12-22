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

**Home or away** is known before that, best source first: the fixtures page;
the club's supporter-information page, which names the home leg's day
(`read_page`, `state.europe_tickets`), so the round's other leg is away; and
UEFA's seeding (`seeded_home`): the club placed higher in the league phase
plays the second leg at home, and a club that knocks out a higher-placed one
takes its place.

**Sales.** The supporter-information page also gives the home leg's sale
stages. `sales` turns them into a sale reminder like any other, rebuilt from
the state every run (so a failed read never loses it), until the leg is played.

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
from .model import Match, Stage, season_of, slug
from .model import Status as SaleStatus
from .notices import Notice, check_this, moved, notices_for, spoken
from .rules import decide
from .store import MatchRecord, State

EUROPEAN = ("UEFA Conference League", "UEFA Europa League")  # Thursday competitions
THURSDAY = 3
SUNDAY_KICKOFF = time(14, 0)  # the usual Sunday slot, until the club says
PLACEHOLDER_KICKOFF = time(20, 0)  # the usual UK time of a Conference League night
MATCH_LENGTH = timedelta(hours=2)
SAME_LEG = timedelta(days=3)  # a tie this close to a leg's date is that leg
SAME_ROUND = timedelta(days=10)  # a home tie this close to a round's home leg is it, rearranged or swapped
GRACE = timedelta(days=4)  # after a round ends, how long the next round's tie may take to be listed
# The league-phase places that play a round's second leg at home (UEFA's format since 2024-25).
SEEDED_UP_TO = {"knockout play-off": 16, "round of 16": 8, "quarter-final": 4, "semi-final": 2}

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
    seeded = seeded_home(rounds)
    out: list[Notice] = []
    previous: Round | None = None
    for r, status in statuses(state, now, rounds):
        for i, leg in enumerate(r.legs, 1):
            if status != "out" and not _tied(leg, ties):
                out.append(_placeholder(r, i, leg, status, previous, state.europe_legs.get(leg.isoformat()),
                                        _home(state, r, leg, seeded)))
        previous = r
    return out


def seeded_home(rounds: Iterable[Round] | None = None, position: int | None = None) -> dict[date, bool]:
    """Whether Albion play each two-leg round's legs at home, by UEFA's seeding.

    The club placed higher in the league phase plays the second leg at home:
    places 1–8 in the round of 16, 1–4 in the quarter-finals, 1–2 in the
    semi-finals. Beat a higher-placed club and you take its place, which the
    bracket fixes: in a round where places up to `n` are seeded, place p meets
    place 2n + 1 − p's half of the draw. Stops at a round it doesn't know.
    """
    held = config.EUROPEAN_LEAGUE_POSITION if position is None else position
    out: dict[date, bool] = {}
    if held is None:
        return out
    for r in _rounds(rounds):
        if len(r.legs) != 2 or (seeded := SEEDED_UP_TO.get(r.name)) is None:
            break
        second_at_home = held <= seeded
        out[r.legs[0]], out[r.legs[1]] = not second_at_home, second_at_home
        if not second_at_home:
            held = 2 * seeded + 1 - held
    return out


type Home = tuple[bool | None, str]  # at home?, and who says so


def home_of(state: State, r: Round, leg: date, rounds: Iterable[Round] | None = None) -> Home:
    """Whether a leg is at home, and who says so: (None, "") while nobody knows."""
    return _home(state, r, leg, seeded_home(rounds))


def home_sale(state: State, r: Round) -> tuple[str, str] | None:
    """A round's home-leg sale for the user, as (its key, when it opens, iso), if the page gave one."""
    for i, leg in enumerate(r.legs, 1):
        if (info := state.europe_tickets.get(leg.isoformat())) and info.get("your_opens"):
            return _key(r, i).split(":", 1)[1], info["your_opens"]
    return None


def _home(state: State, r: Round, leg: date, seeded: dict[date, bool]) -> Home:
    """Whether a leg is at home, from the best source that knows."""
    if (listed := state.europe_legs.get(leg.isoformat())) is not None:
        return listed["home"], "the club's fixtures page"
    if ticketed := [d for d in r.legs if d.isoformat() in state.europe_tickets]:
        return leg in ticketed, "the club's supporter-information page"
    if leg in seeded:
        return seeded[leg], f"UEFA's seeding (Albion finished {_ordinal(config.EUROPEAN_LEAGUE_POSITION)})"
    return None, ""


def _ordinal(n: int | None) -> str:
    if n is None:
        return "?"
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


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
                 listed: dict | None, where: Home = (None, "")) -> Notice:
    """One leg's event. `listed` is what the fixtures page said of it (europe_legs), if anything;
    `where`, whether it is at home and who says so."""
    at_home, said = where
    what = f"{_competition()} {r.name}"
    if len(r.legs) > 1:
        what += f", {'1st' if i == 1 else '2nd'} leg"
        if at_home is not None:
            what += " (at home)" if at_home else " (away)"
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
            notes += (f"\nHome or away: from {said}." if at_home is not None else
                      "\nHome or away: not known yet; the club's fixtures page will say once the draw is made.")
        notes += f"\nTime shown {spoken(start).rsplit(' ', 1)[1]} until the club gives one."
    home = venues.HOME if at_home else None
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


# --- the supporter-information page: the home leg's sales -----------------------------

KEEP_SALE = timedelta(days=1)  # a home leg's sale event stays until the day after the match


def leg_of(day: date, rounds: Iterable[Round] | None = None) -> tuple[Round, int] | None:
    """The round and leg (1-based) a day belongs to."""
    return next(((r, i) for r in _rounds(rounds) for i, leg in enumerate(r.legs, 1) if abs(leg - day) <= SAME_LEG),
                None)


def _stage_dict(st: Stage) -> dict:
    return {"label": st.label, "audience": st.audience, "min_points": st.min_points,
            "pending": st.brackets_pending, "opens": st.opens.isoformat(), "time_assumed": st.time_assumed}


def _stages(info: dict) -> list[Stage]:
    return [Stage(st["label"], st["audience"], st.get("min_points"), st.get("pending", False),
                  datetime.fromisoformat(st["opens"]), st.get("time_assumed", False)) for st in info["stages"]]


def _home_tie(state: State, leg: date) -> tuple[str, MatchRecord] | None:
    """The tracked home tie (key, record) on a leg, once the club lists one."""
    return next(((k, rec) for k, rec in state.matches.items() if rec.summary.get("competition") in EUROPEAN
                 and rec.home and rec.kickoff and abs(rec.kickoff.astimezone(config.TZ).date() - leg) <= SAME_LEG),
                None)


def _sale_match(r: Round, i: int, stages: list[Stage], url: str, state: State) -> Match:
    """The home leg as a match, for the sale rules: named after its tie once the club lists one."""
    tie = _home_tie(state, r.legs[i - 1])
    tie = tie and tie[1]
    return Match(_key(r, i).split(":", 1)[1], tie.opponent if tie else "", True, config.EUROPEAN_COMPETITION,
                 None, False, stages, SaleStatus(), None, url)


def read_page(state: State, day: date | None, stages: list[Stage], unreadable: list[str], url: str,
              now: datetime, rounds: Iterable[Round] | None = None) -> tuple[list[Notice], str | None]:
    """Keep what a supporter-information page says of a home leg: (alerts, a problem to check)."""
    if day is None:
        return [], "couldn't find which day the home leg is (“The match will take place on …”)"
    if (found := leg_of(day, rounds)) is None:
        return [], f"the home leg it gives ({day:%a} {day.day} {day:%b}) is in none of the configured rounds"
    r, i = found
    leg = r.legs[i - 1].isoformat()
    for other in r.legs:  # one home leg a round: an older reading of a different day is wrong
        if other.isoformat() != leg:
            state.europe_tickets.pop(other.isoformat(), None)
    info = state.europe_tickets.setdefault(leg, {"url": url, "stages": [], "your_opens": None, "seen": None})
    info["url"] = url
    problem = f"couldn't read a sale line: “{unreadable[0]}”" if unreadable else None
    if not stages:
        return [], problem
    info["stages"] = [_stage_dict(st) for st in stages]
    outcome = decide(_sale_match(r, i, stages, url, state), state.points or 0, now, None)
    if outcome.opens is None:
        return [], problem or "found no sale stage for season ticket holders"
    new, old = outcome.opens.isoformat(), info.get("your_opens")
    alerts = []
    if old != new:
        if old is not None and max(datetime.fromisoformat(old), outcome.opens) > now:
            alerts.append(moved("sale_moved", _key(r, i).split(":", 1)[1], _what(r, i, state, url), old, new,
                                url, now))
        info.update(your_opens=new, seen=now.isoformat())
    info["your_stage"] = outcome.stage.label  # may be reworded with its time unchanged
    return alerts, problem


def _what(r: Round, i: int, state: State, url: str) -> str:
    m = _sale_match(r, i, [], url, state)
    name = f"{_competition()} {r.name}"
    return f"Albion v {m.opponent} ({name})" if m.opponent else f"{name} home leg" if len(r.legs) > 1 else name


def sales(state: State, now: datetime, rounds: Iterable[Round] | None = None) -> list[Notice]:
    """The sale reminder of each home leg the supporter-information page gave, until it is played."""
    out: list[Notice] = []
    for r, status in statuses(state, now, rounds):
        for i, leg in enumerate(r.legs, 1):
            info = state.europe_tickets.get(leg.isoformat())
            if status == "out" or not info or not info.get("your_opens") or now > at_london(leg, time()) + KEEP_SALE:
                continue
            m = _sale_match(r, i, _stages(info), info["url"], state)
            if m.key in state.have_tickets or ((tie := _home_tie(state, leg)) and tie[0] in state.have_tickets):
                continue
            outcome = decide(m, state.points or 0, now, None)
            if outcome.opens is None:
                continue
            seen = datetime.fromisoformat(info["seen"]) if info.get("seen") else now
            for n in notices_for(m, outcome, state.points or 0, now, seen, None):
                if n.key.startswith("sale:"):
                    title = (f"🎟️ {_what(r, i, state, info['url'])}: your sale {spoken(outcome.opens)} "
                             f"({outcome.stage.label})")
                    out.append(replace(n, title=title))
    return out


def with_home_legs(state: State, today: date, rounds: Iterable[Round] | None = None) -> State:
    """The state as `history` and `export` list it: with each home leg whose sale the page gave.

    A tracked tie carries the sale, unless its own source gave the user's. That needs no
    configured round, so past seasons keep theirs. Until the tie is listed the leg is a match of
    its own, "to be drawn", while the round is possible. Worked out afresh, never recorded.
    """
    matches = dict(state.matches)
    ties = _ties(state)
    possible = {r for r, status in statuses(state, at_london(today, time(12)), rounds) if status != "out"}
    for iso, info in state.europe_tickets.items():
        if not info.get("your_opens"):
            continue
        day = date.fromisoformat(iso)
        sale = {"stages": info["stages"], "your_stage": info["your_stage"]}
        if tie := _home_tie_of_round(state, day):
            key, rec = tie
            if rec.your_sale is None:
                matches[key] = replace(rec, summary={**rec.summary, **sale})
        elif (found := leg_of(day, rounds)) and found[0] in possible:
            r = found[0]
            if (leg := _open_home_leg(state, r, day, ties)) is None:
                continue
            listed = state.europe_legs.get(leg.isoformat())
            kickoff = listed["kickoff"] if listed else at_london(leg, PLACEHOLDER_KICKOFF).isoformat()
            matches[_key(r, r.legs.index(leg) + 1).split(":", 1)[1]] = MatchRecord(
                kickoffs=[(kickoff, info["seen"])],
                summary={"opponent": f"{r.name[0].upper()}{r.name[1:]}, to be drawn", "home": True,
                         "competition": config.EUROPEAN_COMPETITION, "kickoff_confirmed": False,
                         "url": info["url"], **sale})
    return replace(state, matches=matches)


def _home_tie_of_round(state: State, day: date) -> tuple[str, MatchRecord] | None:
    """The tracked home tie (key, record) nearest a home leg's day, even if rearranged or on the other leg."""
    near = [(abs(rec.kickoff.astimezone(config.TZ).date() - day), key) for key, rec in state.matches.items()
            if rec.summary.get("competition") in EUROPEAN and rec.home and rec.kickoff]
    gap, key = min(near, default=(None, ""))
    return (key, state.matches[key]) if gap is not None and gap <= SAME_ROUND else None


def _open_home_leg(state: State, r: Round, day: date, ties: list[date]) -> date | None:
    """The leg to list as at home: the page's, or the other if a tie or the fixtures page makes that one away."""
    legs = sorted(r.legs, key=lambda leg: abs(leg - day))
    return next((leg for leg in legs if not _tied(leg, ties)
                 and state.europe_legs.get(leg.isoformat(), {}).get("home", True)), None)


def ticketed_leg(state: State, query: str, rounds: Iterable[Round] | None = None) -> tuple[str, str] | None:
    """A home leg with a sale reminder (its key and name), by key or words of its name: for `albion got`."""
    for r in _rounds(rounds):
        for i, leg in enumerate(r.legs, 1):
            if (info := state.europe_tickets.get(leg.isoformat())) is None:
                continue
            key, name = _key(r, i).split(":", 1)[1], _what(r, i, state, info["url"])
            if query == key or query.lower() in name.lower():
                return key, name
    return None


def page_problem(key: str, url: str, why: str, state: State, now: datetime) -> Notice:
    """A "check this" for a supporter-information page, dated from when the problem was first seen."""
    first = datetime.fromisoformat(state.page_checks.setdefault(key, now.isoformat()))
    return check_this(key, url, "European supporter information", first, None, why)


def worth_reading(state: State, now: datetime, rounds: Iterable[Round] | None = None) -> bool:
    """Whether Albion may still play a European home leg this season (else the page is left alone)."""
    today = now.astimezone(config.TZ).date()
    return any(status != "out" and max(r.legs) >= today for r, status in statuses(state, now, rounds))

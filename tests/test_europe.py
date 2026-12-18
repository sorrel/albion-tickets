"""A league game on the Saturday after a European Thursday is shown on the Sunday, unconfirmed."""
from datetime import date, datetime

import pytest

from albion_tickets import europe
from albion_tickets.calendar_app import FakeCalendar
from albion_tickets.config import TZ
from albion_tickets.display import match_cells
from albion_tickets.model import Match, Status
from albion_tickets.notices import fixture
from albion_tickets.run import run_check
from albion_tickets.store import MatchRecord, State, load, save

from .test_run import Fetcher, pages, state_path  # noqa: F401 (a fixture)

LEEDS = "2026-27-leeds-united-a-premier-league"
NIGHTS = {date(2027, 3, 11), date(2027, 3, 18)}


def at(m, d, h=15, mi=0, y=2027):
    return datetime(y, m, d, h, mi, tzinfo=TZ)


def leeds(kickoff=at(3, 13), comp="Premier League", **kw):
    return Match(LEEDS, "Leeds United", False, comp, kickoff, True, [], Status(), 5, "saved page", **kw)


def test_saturday_after_a_european_thursday_moves_to_sunday_unconfirmed():
    m = europe.after_europe(leeds(), NIGHTS)
    assert m.kickoff == at(3, 14, 14) and not m.kickoff_confirmed and m.moved_for_europe
    assert "Thu 11 Mar" in m.note and "Sat 13 Mar 3pm" in m.note
    (ev,) = fixture(m)
    assert ev.title == "⚽ Leeds United v Albion (moved to Sunday: unconfirmed)"
    assert ev.start == at(3, 14, 14)


@pytest.mark.parametrize("m", [
    leeds(at(3, 6)),  # no European game that week
    leeds(at(3, 14, 14)),  # already on the Sunday
    leeds(comp="FA Cup"),  # only the league moves
    leeds(postponed=True),
    leeds(None),
])
def test_other_matches_stay_as_they_are(m):
    assert europe.after_europe(m, NIGHTS) is m


R16 = europe.Round("round of 16", (date(2027, 3, 11), date(2027, 3, 18)), reached=True)
QF = europe.Round("quarter-final", (date(2027, 4, 8), date(2027, 4, 15)))
FINAL = europe.Round("final", (date(2027, 6, 2),), where="Istanbul")
ROUNDS = (R16, QF, FINAL)
BEFORE = datetime(2026, 12, 18, 12, tzinfo=TZ)


def tie(day, opponent="Celje"):
    return MatchRecord(kickoffs=[(f"{day}T20:00:00+00:00", "x")],
                       summary={"competition": "UEFA Conference League", "opponent": opponent})


def state(**ties):
    return State(matches={f"2026-27-{k}-a-uefa-conference-league": v for k, v in ties.items()})


def titles(ns):
    return {n.key.removeprefix("europe:2026-27-conference-league-"): n.title for n in ns}


def test_placeholders_say_qualified_or_not():
    ns = europe.placeholders(state(), BEFORE, ROUNDS)
    assert titles(ns) == {
        "round-of-16-1": "⚽ Conference League round of 16, 1st leg: opponent to be drawn",
        "round-of-16-2": "⚽ Conference League round of 16, 2nd leg: opponent to be drawn",
        "quarter-final-1": "⚽ NOT YET QUALIFIED: Conference League quarter-final, 1st leg",
        "quarter-final-2": "⚽ NOT YET QUALIFIED: Conference League quarter-final, 2nd leg",
        "final": "⚽ NOT YET QUALIFIED: Conference League final, Istanbul",
    }
    qf = next(n for n in ns if n.key.endswith("quarter-final-1"))
    assert qf.start == at(4, 8, 20) and "round of 16" in qf.notes and "removed" in qf.notes


def test_a_real_tie_replaces_its_placeholder_and_qualifies_the_round():
    s = state(celje=tie("2027-03-11"), legia=tie("2027-04-08", "Legia Warsaw"))
    got = titles(europe.placeholders(s, BEFORE, ROUNDS))
    assert "round-of-16-1" not in got and "quarter-final-1" not in got
    assert got["quarter-final-2"] == "⚽ Conference League quarter-final, 2nd leg: opponent to be drawn"


def test_going_out_erases_the_later_rounds():
    s = state(celje=tie("2027-03-11"), celje2=tie("2027-03-18"))
    assert set(titles(europe.placeholders(s, datetime(2027, 3, 21, 12, tzinfo=TZ), ROUNDS))) == {
        "quarter-final-1", "quarter-final-2", "final"}  # a few days for the next tie to be listed
    assert titles(europe.placeholders(s, datetime(2027, 3, 23, 12, tzinfo=TZ), ROUNDS)) == {}
    assert europe.owners(ROUNDS) >= {"2026-27-conference-league-quarter-final-1", "2026-27-conference-league-final"}


def test_saturdays_move_only_for_rounds_reached():
    assert europe.nights(state(), ROUNDS) == {date(2027, 3, 11), date(2027, 3, 18)}
    s = state(legia=tie("2027-04-08", "Legia Warsaw"), fulham=MatchRecord(
        kickoffs=[("2027-01-07T20:00:00+00:00", "x")], summary={"competition": "FA Cup"}))
    assert europe.nights(s, ROUNDS) == {date(2027, 3, 11), date(2027, 3, 18), date(2027, 4, 8),
                                                date(2027, 4, 15)}


def test_a_saturday_after_an_unqualified_round_says_it_may_move():
    m = europe.after_europe(leeds(at(4, 10)), NIGHTS, europe.maybe_nights(state(), BEFORE, ROUNDS))
    assert m.kickoff == at(4, 10) and not m.moved_for_europe
    assert "if Albion reach the Conference League quarter-final" in m.note


def test_the_configured_rounds_are_this_seasons_conference_league():
    from albion_tickets import config
    rounds = europe.configured()
    assert [r.name for r in rounds] == ["round of 16", "quarter-final", "semi-final", "final"]
    assert rounds[0].reached and not any(r.reached for r in rounds[1:])
    assert all(d.weekday() == 3 for r in rounds[:3] for d in r.legs) and rounds[3].legs == (date(2027, 6, 2),)
    assert config.EUROPEAN_COMPETITION == "UEFA Conference League"


def test_upcoming_table_shows_the_expected_sunday_with_a_query():
    rec = MatchRecord(kickoffs=[(at(3, 13).isoformat(), "x")],
                      summary={"opponent": "Leeds United", "home": False, "competition": "Premier League"})
    assert match_cells(LEEDS, rec, NIGHTS)[2] == "Sun 14 Mar 14:00?"
    assert match_cells(LEEDS, rec)[2] == "Sat 13 Mar 15:00"


def test_check_moves_a_saved_page_match_and_a_confirmed_move_takes_over(state_path):  # noqa: F811
    s = load(state_path)
    s.matches[LEEDS] = MatchRecord(
        kickoffs=[(at(3, 13).isoformat(), "x")],
        summary={"opponent": "Leeds United", "home": False, "competition": "Premier League",
                 "url": "saved page", "source": "import"})
    save(s, state_path)
    cal = FakeCalendar()
    now = datetime(2026, 12, 18, 12, tzinfo=TZ)
    run_check(cal, Fetcher(pages()), state_path, now, dry_run=False)
    ev = next(n for n in cal.events.values() if n.key == f"fixture:{LEEDS}")
    assert ev.start == at(3, 14, 14) and "unconfirmed" in ev.title
    assert sum("NOT YET QUALIFIED" in n.title for n in cal.events.values()) == 5  # QF, SF, final

    s = load(state_path)  # the club confirms Sunday 4.30pm
    s.matches[LEEDS].kickoffs.append((at(3, 14, 16, 30).isoformat(), now.isoformat()))
    save(s, state_path)
    run_check(cal, Fetcher(pages()), state_path, now, dry_run=False)
    ev = next(n for n in cal.events.values() if n.key == f"fixture:{LEEDS}")
    assert ev.start == at(3, 14, 16, 30) and ev.title == "⚽ Leeds United v Albion"


def test_upcoming_lists_the_rounds_and_where_albion_stand():
    import click
    from albion_tickets.upcoming import render
    out = click.unstyle(render(State(points=200), BEFORE))
    assert "Conference League" in out
    assert "Round of 16    Thu 11 Mar, Thu 18 Mar  through" in out
    assert "Quarter-final  Thu 08 Apr, Thu 15 Apr  NOT YET QUALIFIED" in out
    assert "Final          Wed 02 Jun              NOT YET QUALIFIED" in out


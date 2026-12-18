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


def test_european_nights_are_the_reserved_dates_and_tracked_thursday_ties():
    s = State(matches={
        "2026-27-panathinaikos-a-uefa-conference-league": MatchRecord(
            kickoffs=[("2026-12-17T20:00:00+00:00", "x")], summary={"competition": "UEFA Conference League"}),
        "2026-27-fulham-a-fa-cup": MatchRecord(
            kickoffs=[("2027-01-07T20:00:00+00:00", "x")], summary={"competition": "FA Cup"})})
    got = europe.nights(s, reserved={date(2027, 3, 11)})
    assert got == {date(2026, 12, 17), date(2027, 3, 11)}


def test_the_reserved_nights_are_the_round_of_16():
    from albion_tickets import config
    assert set(config.EUROPEAN_NIGHTS) == NIGHTS
    assert all(d.weekday() == 3 for d in config.EUROPEAN_NIGHTS)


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

    s = load(state_path)  # the club confirms Sunday 4.30pm
    s.matches[LEEDS].kickoffs.append((at(3, 14, 16, 30).isoformat(), now.isoformat()))
    save(s, state_path)
    run_check(cal, Fetcher(pages()), state_path, now, dry_run=False)
    ev = next(n for n in cal.events.values() if n.key == f"fixture:{LEEDS}")
    assert ev.start == at(3, 14, 16, 30) and ev.title == "⚽ Leeds United v Albion"

"""The club's fixtures page: confirms cup dates, corrects kick-offs and finds new ties, article or no article."""
import functools
import gzip
from datetime import datetime
from pathlib import Path

import pytest

from albion_tickets.calendar_app import FakeCalendar
from albion_tickets.config import BASE_URL, TZ
from albion_tickets.fetch import FetchResult
from albion_tickets.fixtures_page import parse
from albion_tickets.run import run_check
from albion_tickets.store import MatchRecord, load, save
from .test_fixture_news import (FULHAM, FULHAM_DRAW_TEXT, FULHAM_DRAW_TITLE, Fetcher, article, fixtures, pages,
                                state_path, tracked)  # noqa: F401  (state_path is a fixture)
from .test_import import away

PAGE = BASE_URL + "/fixtures-first-team-men"
NOW = datetime(2026, 12, 15, 9, tzinfo=TZ)
TIE = "2026-27-fulham-a-fa-cup"
PANATHINAIKOS = ("2026-27-panathinaikos-a-uefa-conference-league", "Panathinaikos", False, "UEFA Conference League",
                 "2026-12-17T22:00:00+00:00")  # 10pm in Athens, as the ticket site shows it
DRAW_SLUG = "emirates-fa-cup-third-round-draw-information"
DRAW = (DRAW_SLUG, FULHAM_DRAW_TITLE, "2026-12-07T18:55+00:00",
        article(DRAW_SLUG, FULHAM_DRAW_TITLE, "2026-12-07T18:55+00:00", *FULHAM_DRAW_TEXT))


@functools.cache
def real() -> str:
    return gzip.open(Path(__file__).parent / "fixtures/fixtures-first-team-men.html.gz", "rt").read()


def listed(home: str, away: str, when: str, comp: str = "Premier League", tba: str = "false") -> str:
    return (f'{{Round:"1",Venue:"A Ground",Timestamp:"{when}",IsTBA:"{tba}",HomeTeam:{{FullName:"{home}",Id:"1"}},'
            f'AwayTeam:{{FullName:"{away}",Id:"2"}},State:"P",Competition:{{Name:"{comp}",LogoUrl:"x"}},Buttons:[]}}')


US = "Brighton & Hove Albion"


@pytest.fixture(autouse=True)
def page_on(no_fixtures_page, monkeypatch):
    monkeypatch.setattr("albion_tickets.config.FIXTURES_PATH", "/fixtures-first-team-men")


def check(cal, state_path, body, *articles, now=NOW, category="Club news"):
    table = pages(*(articles or [("other", "Other", "2026-12-01T09:00+00:00", "")]), category=category)
    return run_check(cal, Fetcher(table | {PAGE: body}), state_path, now, dry_run=False)


def with_draw(state_path, cal):
    """The tie as the draw article left it, before the page is read."""
    check(cal, state_path, listed("Arsenal", US, "2027-05-30T15:00:00Z"), DRAW, now=datetime(2026, 12, 8, 9, tzinfo=TZ))
    assert fixtures(cal)[f"fixture:{TIE}"].title.endswith("(date not confirmed)")


def moves(cal):
    return [n.title for n in cal.events.values() if n.key.startswith("kickoff_moved:")]


def checks(cal):
    return [n for n in cal.events.values() if n.key.startswith("check:fixtures:")]


# --- reading ----------------------------------------------------------------

def test_reads_the_real_page():
    found, unreadable = parse(real())
    assert len(found) == 25 and unreadable == 0
    tie = next(f for f in found if f.competition == "FA Cup")
    assert (tie.opponent, tie.home, tie.tba) == ("Fulham", False, False)
    assert tie.kickoff == datetime(2027, 1, 9, 15, tzinfo=TZ)
    assert next(f for f in found if "Bournemouth" in f.opponent).opponent == "Bournemouth"  # not "AFC Bournemouth"
    assert next(f for f in found if f.opponent == "Everton").kickoff == datetime(2027, 4, 24, 15, tzinfo=TZ)  # BST


def test_an_unknown_competition_is_never_taken_for_the_league():
    found, unreadable = parse(listed("Fulham", US, "2026-12-20T15:00:00Z", comp="Club Friendly"))
    assert (found, unreadable) == ([], 0)


def test_a_fixture_it_cannot_read_is_counted():
    assert parse(listed("Fulham", US, "soon"))[1] == 1


# --- end to end ---------------------------------------------------------------

def test_the_page_confirms_a_draws_date(state_path):
    cal = FakeCalendar()
    with_draw(state_path, cal)
    report = check(cal, state_path, real())
    event = fixtures(cal)[f"fixture:{TIE}"]
    assert event.title == "⚽ Fulham v Albion" and event.start == datetime(2027, 1, 9, 15, tzinfo=TZ)
    assert "fixtures page" in event.notes and PAGE in event.notes
    assert any("Fulham" in c and "confirmed" in c for c in report.changes)
    assert moves(cal) == [] and report.errors == []
    summary = load(state_path).matches[TIE].summary
    assert summary["kickoff_confirmed"] and summary["date_confirmed"]  # `albion upcoming` reads these
    again = check(cal, state_path, real(), now=NOW.replace(hour=11))
    assert (again.changes, again.created, again.updated, again.removed) == ([], [], [], [])


def test_an_article_confirms_a_draws_date_too(state_path):
    cal = FakeCalendar()
    with_draw(state_path, cal)
    news = ("cup-date", "Fulham cup date confirmed", "2026-12-15T08:00+00:00",
            article("cup-date", "Fulham cup date confirmed", "2026-12-15T08:00+00:00",
                    "Our FA Cup tie away to Fulham will now take place on Saturday 9 January, kick-off 3pm."))
    check(cal, state_path, listed("Arsenal", US, "2027-05-30T15:00:00Z"), news, category="Fixture News")
    assert fixtures(cal)[f"fixture:{TIE}"].title == "⚽ Fulham v Albion"


def test_a_tie_still_to_be_arranged_stays_unconfirmed(state_path):
    cal = FakeCalendar()
    with_draw(state_path, cal)
    check(cal, state_path, listed("Fulham", US, "2027-01-09T15:00:00Z", "Emirates FA Cup", tba="true"))
    assert fixtures(cal)[f"fixture:{TIE}"].title.endswith("(date not confirmed)")


def test_the_page_corrects_a_kick_off_and_alerts_once(state_path):
    tracked(state_path, PANATHINAIKOS)
    cal = FakeCalendar()
    check(cal, state_path, real())
    assert fixtures(cal)[f"fixture:{PANATHINAIKOS[0]}"].start == datetime(2026, 12, 17, 20, tzinfo=TZ)
    assert moves(cal) == ["⚠️ Panathinaikos: kick-off moved Thu 17 Dec 10pm → Thu 17 Dec 8pm"]
    again = check(cal, state_path, real(), now=NOW.replace(hour=11))
    assert (again.changes, again.created, again.updated) == ([], [], [])


def test_the_page_adds_a_new_cup_tie_but_no_league_game(state_path):
    cal = FakeCalendar()
    check(cal, state_path, real())
    assert set(fixtures(cal)) == {f"fixture:{TIE}", "fixture:" + PANATHINAIKOS[0]}
    assert fixtures(cal)[f"fixture:{TIE}"].title == "⚽ Fulham v Albion"
    assert any(n.title.startswith("⚠️ New FA Cup tie: Fulham v Albion") for n in cal.events.values())


def test_a_tie_whose_name_is_spelt_differently_is_the_same_tie(state_path):
    tracked(state_path, ("2026-27-roma-h-uefa-conference-league", "Roma", True, "UEFA Conference League",
                         "2027-03-18T20:00:00+00:00"))
    cal = FakeCalendar()
    check(cal, state_path, listed(US, "AS Roma", "2027-03-18T17:45:00Z", "UEFA Conference League"))
    assert [n.start for n in fixtures(cal).values()] == [datetime(2027, 3, 18, 17, 45, tzinfo=TZ)]


def recent_move(published):
    words = "Our game away at Fulham will now be played on Sunday 27 December, kick-off 2pm."
    return ("fulham-moved", "Fulham moved", published, article("fulham-moved", "Fulham moved", published, words))


def test_a_recent_article_that_disagrees_asks_and_keeps_the_article(state_path):
    tracked(state_path, FULHAM)
    cal = FakeCalendar()
    body = listed("Fulham", US, "2026-12-26T15:00:00Z")
    move = recent_move("2026-12-14T10:00+00:00")
    check(cal, state_path, body, move, category="Fixture News")
    assert fixtures(cal)[f"fixture:{FULHAM[0]}"].start == datetime(2026, 12, 27, 14, tzinfo=TZ)
    [ask] = checks(cal)
    assert "Sun 27 Dec 2pm" in ask.notes and "Sat 26 Dec 3pm" in ask.notes and "fulham-moved" in ask.notes
    again = check(cal, state_path, body, move, now=NOW.replace(hour=11), category="Fixture News")
    assert (again.created, again.updated, again.removed) == ([], [], [])
    # The page catches up: nothing left to check.
    check(cal, state_path, listed("Fulham", US, "2026-12-27T14:00:00Z"), move, now=NOW.replace(hour=13),
          category="Fixture News")
    assert checks(cal) == []
    assert fixtures(cal)[f"fixture:{FULHAM[0]}"].start == datetime(2026, 12, 27, 14, tzinfo=TZ)


def test_the_page_wins_over_an_article_more_than_a_week_old(state_path):
    tracked(state_path, FULHAM)
    cal = FakeCalendar()
    body = listed("Fulham", US, "2026-12-26T15:00:00Z")
    move = recent_move("2026-12-05T10:00+00:00")
    check(cal, state_path, body, move, now=datetime(2026, 12, 6, 9, tzinfo=TZ), category="Fixture News")
    check(cal, state_path, body, move, now=NOW, category="Fixture News")
    assert fixtures(cal)[f"fixture:{FULHAM[0]}"].start == datetime(2026, 12, 26, 15, tzinfo=TZ)
    assert checks(cal) == []


def test_a_postponed_match_ignores_its_old_date_on_the_page(state_path):
    tracked(state_path, FULHAM)
    s = load(state_path)
    s.matches[FULHAM[0]].news = {"postponed": "yes", "published": "2026-12-14", "url": "u"}
    save(s, state_path)
    cal = FakeCalendar()
    check(cal, state_path, listed("Fulham", US, "2026-12-26T15:00:00Z"))
    assert fixtures(cal)[f"fixture:{FULHAM[0]}"].title.endswith("(postponed)")
    check(cal, state_path, listed("Fulham", US, "2027-02-03T19:30:00Z"), now=NOW.replace(hour=11))
    event = fixtures(cal)[f"fixture:{FULHAM[0]}"]
    assert event.title == "⚽ Fulham v Albion" and event.start == datetime(2027, 2, 3, 19, 30, tzinfo=TZ)


def test_a_second_tie_at_a_ground_already_played_asks(state_path):
    key = PANATHINAIKOS[0]
    tracked(state_path, (key, "Panathinaikos", False, "UEFA Conference League", "2026-12-10T20:00:00+00:00"))
    cal = FakeCalendar()
    check(cal, state_path, real())
    assert load(state_path).matches[key].kickoff_iso == "2026-12-10T20:00:00+00:00"  # the played match's history
    assert len(checks(cal)) == 1


def test_an_unreadable_page_is_an_error_and_changes_nothing(state_path):
    tracked(state_path, FULHAM)
    cal = FakeCalendar()
    check(cal, state_path, listed("Fulham", US, "2026-12-26T15:00:00Z"))
    before = dict(cal.events)
    report = check(cal, state_path, "<html>redesigned</html>", now=NOW.replace(hour=11))
    assert any("fixtures page" in e for e in report.errors) and cal.events == before
    down = run_check(cal, lambda url: FetchResult(None, "", url, "timed out"), state_path, NOW.replace(hour=13), False)
    assert any("fixtures page" in e for e in down.errors) and cal.events == before


def test_an_empty_page_in_the_close_season_is_no_error(state_path):
    report = check(FakeCalendar(), state_path, "<html>no fixtures</html>", now=datetime(2027, 6, 15, 9, tzinfo=TZ))
    assert report.errors == []


def test_importing_an_out_of_date_page_does_not_undo_the_correction(state_path):
    from albion_tickets.importing import run_import
    cal = FakeCalendar()
    earlier = datetime(2026, 11, 15, 9, tzinfo=TZ)
    run_import(cal, [away()], state_path, earlier, dry_run=False)
    newcastle = "2026-27-newcastle-united-a-premier-league"
    check(cal, state_path, listed("Newcastle United", US, "2027-01-31T14:00:00Z"), now=earlier.replace(day=16))
    run_import(cal, [away()], state_path, earlier.replace(day=18), dry_run=False)
    assert fixtures(cal)[f"fixture:{newcastle}"].start == datetime(2027, 1, 31, 14, tzinfo=TZ)
    assert len(moves(cal)) == 1


def test_the_page_dates_a_draw_that_had_none(state_path):
    tracked(state_path, FULHAM)
    s = load(state_path)
    s.matches[TIE] = MatchRecord(summary={"opponent": "Fulham", "home": False, "competition": "FA Cup", "url": "draw",
                                          "source": "draw", "kickoff_confirmed": False, "date_confirmed": False})
    save(s, state_path)
    cal = FakeCalendar()
    report = check(cal, state_path, real())
    assert report.errors == [] and moves(cal) == []
    assert fixtures(cal)[f"fixture:{TIE}"].start == datetime(2027, 1, 9, 15, tzinfo=TZ)
    assert any("Fulham: FA Cup date confirmed" in c for c in report.changes)


def test_a_fault_reading_the_page_does_not_stop_the_check(state_path, monkeypatch):
    def broken(html):
        raise RuntimeError("boom")
    monkeypatch.setattr("albion_tickets.fixtures_page.parse", broken)
    report = check(FakeCalendar(), state_path, real())
    assert any("fixtures page" in e and "boom" in e for e in report.errors)
    assert load(state_path).last_check == NOW.isoformat()


def test_a_ticket_article_moving_a_confirmed_cup_tie_alerts():
    from datetime import date

    from albion_tickets.parse_article import parse_text
    from albion_tickets.store import MatchRecord, State
    from albion_tickets.records import match_notices
    from albion_tickets.sync import Report
    key = "2026-27-fulham-a-fa-cup"
    summary = {"opponent": "Fulham", "home": False, "competition": "FA Cup", "source": "draw",
               "kickoff_confirmed": True, "date_confirmed": True}
    text = ("Fulham v Albion\nSunday 10 January - kick-off 4.30pm\nEmirates FA Cup: Third Round\n"
            "On sale dates:\nAll STHs/1901 Club members: Wed 23 Dec 9am")
    (m,) = parse_text(text, "u", "Fulham FA Cup ticket information", date(2026, 12, 19)).matches
    assert m.key == key
    for confirmed, alerted in ((True, True), (False, False)):  # a provisional draw date is no "move"
        s = State(points=214, matches={key: MatchRecord(kickoffs=[("2027-01-09T15:00:00+00:00", "x")],
                                                        summary=summary | {"date_confirmed": confirmed})})
        ns = match_notices(s, m, datetime(2026, 12, 19, 10, tzinfo=TZ), Report(), date(2026, 12, 19))
        assert any(n.key.startswith("kickoff_moved:") for n in ns) == alerted


# --- European legs before the opponent is known -------------------------------
def test_undrawn_european_rows_are_kept_for_their_home_and_away():
    from albion_tickets.fixtures_page import undrawn
    body = (listed(US, "Winner of Celje/Legia Warsaw", "2027-04-15T19:00:00Z", comp="UEFA Conference League")
            + listed("TBC", US, "2027-03-11T17:45:00Z", comp="UEFA Conference League")
            + listed(US, "Winners", "2027-01-09T15:00:00Z", comp="Emirates FA Cup"))  # not European: left alone
    rows = undrawn(body)
    assert [(r.home, r.kickoff) for r in rows] == [(True, datetime(2027, 4, 15, 20, tzinfo=TZ)),
                                                   (False, datetime(2027, 3, 11, 17, 45, tzinfo=TZ))]
    assert parse(body)[0] == []  # still no match for them


def test_the_page_says_which_leg_is_at_home(state_path):
    cal = FakeCalendar()
    body = (listed("TBC", US, "2027-03-11T17:45:00Z", comp="UEFA Conference League")
            + listed(US, "TBC", "2027-03-18T20:00:00Z", comp="UEFA Conference League"))
    check(cal, state_path, body)
    legs = {n.key.rsplit("-", 1)[1]: n for n in cal.events.values() if "round-of-16" in n.key}
    assert legs["1"].title == "⚽ Conference League round of 16, 1st leg (away): opponent to be drawn"
    assert legs["1"].start == datetime(2027, 3, 11, 17, 45, tzinfo=TZ) and legs["1"].location == ""
    assert legs["2"].title == "⚽ Conference League round of 16, 2nd leg (at home): opponent to be drawn"
    assert legs["2"].location.startswith("American Express Stadium") and legs["2"].geo
    assert "fixtures page" in legs["2"].notes
    qf = next(n for n in cal.events.values() if n.key.endswith("quarter-final-1"))
    assert "(" not in qf.title.split("leg")[1] and "not known yet" in qf.notes
    again = check(cal, state_path, real(), now=NOW.replace(hour=11))  # rows gone from the page: what it said stays
    assert not any("round of 16" in u for u in again.updated) and load(state_path).europe_legs["2027-03-18"]["home"] is True


def test_upcoming_shows_home_and_away_once_known():
    import click
    from albion_tickets.store import State
    from albion_tickets.upcoming import render
    s = State(points=200, europe_legs={"2027-03-11": {"home": False, "kickoff": "2027-03-11T17:45:00+00:00"},
                                       "2027-03-18": {"home": True, "kickoff": "2027-03-18T20:00:00+00:00"}})
    assert "Thu 11 Mar (A), Thu 18 Mar (H)" in click.unstyle(render(s, NOW))

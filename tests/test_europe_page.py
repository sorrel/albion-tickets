"""European home legs: the supporter-information page, UEFA's seeding, and the sale reminder."""
import gzip
from datetime import date, datetime
from pathlib import Path

import pytest

from albion_tickets import config, europe, europe_page
from albion_tickets.calendar_app import FakeCalendar
from albion_tickets.config import BASE_URL, TZ
from albion_tickets.model import Stage
from albion_tickets.run import run_check
from albion_tickets.store import MatchRecord, State, load, save

from .test_run import Fetcher, pages, state_path  # noqa: F401 (a fixture)

FIX = Path(__file__).parent / "fixtures"
PATH = "/uefa-conference-supporter-info"
URL = BASE_URL + PATH
NOW = datetime(2026, 12, 18, 16, tzinfo=TZ)
R16 = europe.Round("round of 16", (date(2027, 3, 11), date(2027, 3, 18)), reached=True)
QF = europe.Round("quarter-final", (date(2027, 4, 8), date(2027, 4, 15)))
SF = europe.Round("semi-final", (date(2027, 4, 29), date(2027, 5, 6)))
FINAL = europe.Round("final", (date(2027, 6, 2),), where="Istanbul")
ROUNDS = (R16, QF, SF, FINAL)
SALE_KEY = "sale:2026-27-conference-league-round-of-16-2"


def at(y, m, d, h=9, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=TZ)


@pytest.fixture(scope="module")
def html():
    return gzip.open(FIX / "europe-supporter-info.html.gz", "rt").read()


def test_the_real_page_gives_the_home_leg_and_its_sale_stages(html):
    page = europe_page.parse(html, NOW.date())
    assert page.day == date(2027, 3, 18) and page.has_sales and page.unreadable == []
    assert [(s.label, s.audience, s.opens) for s in page.stages] == [
        ("Season ticket holders", "sth", at(2026, 12, 21)),
        ("1901 Club members", "sth", at(2026, 12, 21)),
        ("MyAlbion+ Members", "myalbion", at(2026, 12, 23)),
        ("General sale", "general", at(2026, 12, 29)),
    ]


def test_a_page_with_neither_is_nothing():
    assert europe_page.parse("<html><p>Coming soon</p></html>", NOW.date()) is None


@pytest.mark.parametrize("position, expected", [
    # sixth: home in the round of 16's second leg; then the other club (3rd/4th, 1st/2nd) hosts it
    (6, [False, True, True, False, True, False]),
    (2, [False, True, False, True, False, True]),  # top two host every second leg
    (7, [False, True, True, False, False, True]),  # beating 2nd in the QF takes 2nd's place
    (12, [True, False, True, False, True, False]),  # through a play-off: never seeded after
])
def test_seeding_says_which_leg_is_at_home(position, expected):
    got = europe.seeded_home(ROUNDS, position)
    assert [got[d] for r in ROUNDS[:3] for d in r.legs] == expected
    assert date(2027, 6, 2) not in got  # the final is at a neutral ground


def test_placeholders_say_home_or_away_from_the_seeding():
    titles = [n.title for n in europe.placeholders(load_state(), NOW, ROUNDS)]
    assert "⚽ Conference League round of 16, 2nd leg (at home): opponent to be drawn" in titles
    assert "⚽ Conference League round of 16, 1st leg (away): opponent to be drawn" in titles
    assert "⚽ NOT YET QUALIFIED: Conference League quarter-final, 1st leg (at home)" in titles
    home = next(n for n in europe.placeholders(load_state(), NOW, ROUNDS) if "16, 2nd" in n.title)
    assert "UEFA's seeding (Albion finished 6th)" in home.notes and "American Express Stadium" in home.location


def load_state(**kw):
    return State(points=200, **kw)


def test_the_page_beats_the_seeding_and_makes_the_other_leg_away(monkeypatch):
    monkeypatch.setattr(config, "EUROPEAN_LEAGUE_POSITION", 2)  # seeding would say the 2nd leg
    s = load_state(europe_tickets={"2027-03-11": {"url": URL, "stages": []}})
    titles = [n.title for n in europe.placeholders(s, NOW, ROUNDS)]
    assert "⚽ Conference League round of 16, 1st leg (at home): opponent to be drawn" in titles
    assert "⚽ Conference League round of 16, 2nd leg (away): opponent to be drawn" in titles


def _check(cal, state_path, now, table):  # noqa: F811
    return run_check(cal, Fetcher(table), state_path, now, dry_run=False)


@pytest.fixture(autouse=True)
def sixth(monkeypatch):
    monkeypatch.setattr(config, "EUROPEAN_LEAGUE_POSITION", 6)


def test_check_reads_the_page_and_reminds_of_the_sale(state_path, html, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "EUROPEAN_INFO_PATHS", [PATH])
    cal = FakeCalendar()
    report = _check(cal, state_path, NOW, pages() | {URL: html})
    sale = next(n for n in cal.events.values() if n.key == SALE_KEY)
    assert sale.title == ("🎟️ Conference League round of 16 home leg: your sale Mon 21 Dec 9am "
                          "(Season ticket holders)")
    assert sale.start == at(2026, 12, 21)
    assert sale.alarms == [at(2026, 12, 19, 19), at(2026, 12, 20, 19), at(2026, 12, 21, 8, 30),
                           at(2026, 12, 21, 8, 55)]  # a week before had passed when first seen
    assert "MyAlbion+ Members: Wed 23 Dec 9am" in sale.notes and URL in sale.notes
    assert report.next_sale == sale.title
    assert any("16, 2nd leg (at home)" in n.title for n in cal.events.values())
    assert not any(n.key.startswith("check:europe") for n in cal.events.values())

    before = list(cal.calls)  # idempotent
    _check(cal, state_path, NOW.replace(hour=18), pages() | {URL: html})
    assert cal.calls == before


def test_a_failed_read_keeps_the_sale_and_a_tie_names_it(state_path, html, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "EUROPEAN_INFO_PATHS", [PATH])
    cal = FakeCalendar()
    _check(cal, state_path, NOW, pages() | {URL: html})
    report = _check(cal, state_path, NOW.replace(hour=18), pages())  # the page 404s
    assert any(SALE_KEY == n.key for n in cal.events.values())
    assert any("European ticket page" in e for e in report.errors)

    s = load(state_path)  # the draw: Celje at the Amex on the 18th
    s.matches["2026-27-celje-h-uefa-conference-league"] = MatchRecord(
        kickoffs=[("2027-03-18T20:00:00+00:00", "x")],
        summary={"competition": "UEFA Conference League", "opponent": "Celje", "home": True})
    save(s, state_path)
    _check(cal, state_path, NOW.replace(hour=20), pages() | {URL: html})
    sale = next(n for n in cal.events.values() if n.key == SALE_KEY)
    assert sale.title.startswith("🎟️ Albion v Celje (Conference League round of 16): your sale Mon 21 Dec 9am")


def test_a_moved_sale_alerts_and_moves_the_reminder(state_path, html, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "EUROPEAN_INFO_PATHS", [PATH])
    cal = FakeCalendar()
    _check(cal, state_path, NOW, pages() | {URL: html})
    later = html.replace("Monday 21 December at 9am", "Tuesday 22 December at 10am")
    _check(cal, state_path, NOW.replace(hour=18), pages() | {URL: later})
    sale = next(n for n in cal.events.values() if n.key == SALE_KEY)
    assert sale.start == at(2026, 12, 22, 10)
    assert any(n.title.startswith("⚠️ Conference League round of 16 home leg: sale moved Mon 21 Dec 9am → "
                                  "Tue 22 Dec 10am") for n in cal.events.values())


def test_an_unreadable_page_asks_for_a_look(state_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "EUROPEAN_INFO_PATHS", [PATH])
    cal = FakeCalendar()
    _check(cal, state_path, NOW, pages() | {URL: "<html><p>Something else entirely</p></html>"})
    (check,) = [n for n in cal.events.values() if n.key.startswith("check:europe-info")]
    assert "has the page changed" in check.notes and URL in check.notes


def test_the_page_is_left_alone_once_albion_are_out(state_path, html, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "EUROPEAN_INFO_PATHS", [PATH])
    fetcher = Fetcher(pages() | {URL: html})
    s = load(state_path)
    after_final = datetime(2027, 6, 10, 12, tzinfo=TZ)
    assert not europe.worth_reading(s, after_final)
    run_check(FakeCalendar(), fetcher, state_path, after_final, dry_run=False)
    assert URL not in fetcher.urls


def test_got_by_round_silences_the_home_legs_sale(state_path, html, monkeypatch):  # noqa: F811
    from click.testing import CliRunner

    from albion_tickets import cli as cli_mod
    monkeypatch.setattr(config, "EUROPEAN_INFO_PATHS", [PATH])
    cal = FakeCalendar()
    monkeypatch.setattr(cli_mod, "make_calendar", lambda: cal)
    _check(cal, state_path, NOW, pages() | {URL: html})
    res = CliRunner().invoke(cli_mod.cli, ["got", "round of 16"])
    assert res.exit_code == 0, res.output
    assert "Conference League round of 16 home leg: marked as having tickets. Removed 1 reminder." in res.output
    _check(cal, state_path, NOW.replace(hour=18), pages() | {URL: html})
    assert not any(n.key == SALE_KEY for n in cal.events.values())


def _read(state_path, html, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "EUROPEAN_INFO_PATHS", [PATH])
    _check(FakeCalendar(), state_path, NOW, pages() | {URL: html})
    return load(state_path)


def _history_row(s, start):
    from albion_tickets import history
    out = history.render(s, None, False, False, NOW.date())
    return next((line for line in out.splitlines() if line.startswith(start)), None)


def test_history_lists_the_home_leg_before_its_draw(state_path, html, monkeypatch):  # noqa: F811
    s = _read(state_path, html, monkeypatch)
    s.have_tickets.add(SALE_KEY.removeprefix("sale:"))  # bought: still part of the history
    row = _history_row(s, "Thu 18 Mar 20:00?")
    assert row and "Round of 16, to be drawn (H)" in row
    assert "Conference" in row and "Mon 21 Dec" in row
    assert not any("round-of-16" in k for k in s.matches)  # shown, never recorded


def test_history_gives_the_drawn_tie_the_home_legs_sale(state_path, html, monkeypatch):  # noqa: F811
    s = _read(state_path, html, monkeypatch)
    tie = MatchRecord(kickoffs=[("2027-03-18T17:45:00+00:00", "x")],
                      summary={"competition": "UEFA Conference League", "opponent": "Celje", "home": True})
    s.matches["2026-27-celje-h-uefa-conference-league"] = tie
    row = _history_row(s, "Thu 18 Mar 17:45")
    assert "Celje (H)" in row and "Mon 21 Dec" in row
    assert _history_row(s, "Thu 18 Mar 20:00") is None  # replaced, not listed twice
    assert "stages" not in tie.summary


def test_export_includes_the_home_leg(state_path, html, monkeypatch, tmp_path):  # noqa: F811
    from albion_tickets.export import export
    out = export(_read(state_path, html, monkeypatch), tmp_path / "none", tmp_path / "copy", NOW.date())
    text = (out / "history-2026-27.csv").read_text()
    assert "Round of 16, to be drawn" in text and "2026-12-21T09:00" in text


# --- the home leg in `history` and `export`: europe.with_home_legs ---

SALE = "2026-12-21T09:00:00+00:00"


def _stage(label="Season ticket holders"):
    return Stage(label, "sth", None, False, at(2026, 12, 21), False)


def _sold(day=date(2027, 3, 18), labels=("Season ticket holders",)):
    """A state after reading a supporter page for `day`, once per label."""
    s = load_state()
    for label in labels:
        europe.read_page(s, day, [_stage(label)], [], URL, NOW, ROUNDS)
    return s


def _tie(s, day="2027-03-18", home=True, **summary):
    s.matches[f"2026-27-celje-{'h' if home else 'a'}-uefa-conference-league"] = MatchRecord(
        kickoffs=[(f"{day}T20:00:00+00:00", "x")],
        summary={"competition": "UEFA Conference League", "opponent": "Celje", "home": home, **summary})


def _listed(s, today=NOW.date(), rounds=ROUNDS):
    recs = europe.with_home_legs(s, today, rounds).matches.values()
    return [(r.opponent, r.home, r.kickoff_iso[:10], r.your_sale) for r in recs]


def test_a_ties_sale_outlives_its_seasons_rounds():
    s = _sold()
    _tie(s)
    assert _listed(s, date(2027, 9, 1), rounds=()) == [("Celje", True, "2027-03-18", SALE)]


def test_a_reworded_stage_is_still_yours():
    s = _sold(labels=("Season ticket holders", "STHs/1901 Club Members"))
    assert _listed(s) == [("Round of 16, to be drawn", True, "2027-03-18", SALE)]


def test_a_sale_before_the_round_counts_as_reached_is_listed_until_albion_are_out():
    s = _sold(date(2027, 4, 8))
    assert _listed(s) == [("Quarter-final, to be drawn", True, "2027-04-08", SALE)]
    assert _listed(s, date(2027, 4, 1)) == []  # the round of 16 ended with no quarter-final tie


def test_a_rearranged_home_tie_keeps_its_sale_and_is_listed_once():
    s = _sold()
    _tie(s, "2027-03-23")
    assert _listed(s) == [("Celje", True, "2027-03-23", SALE)]


def test_swapped_legs_give_the_sale_to_the_home_one():
    s = _sold()
    _tie(s, home=False)
    assert _listed(s) == [("Celje", False, "2027-03-18", None),
                          ("Round of 16, to be drawn", True, "2027-03-11", SALE)]
    _tie(s, "2027-03-11")
    assert _listed(s) == [("Celje", False, "2027-03-18", None), ("Celje", True, "2027-03-11", SALE)]


def test_an_article_without_your_stage_takes_the_pages():
    s = _sold()
    _tie(s, stages=[{"label": "General sale", "opens": "2026-12-29T09:00:00+00:00"}], your_stage=None)
    assert _listed(s) == [("Celje", True, "2027-03-18", SALE)]


def test_the_fixtures_page_decides_which_leg_is_at_home():
    s = _sold()
    s.europe_legs["2027-03-18"] = {"home": False, "kickoff": "2027-03-18T20:00:00+00:00"}
    assert _listed(s) == [("Round of 16, to be drawn", True, "2027-03-11", SALE)]

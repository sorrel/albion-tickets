"""Fixture News: moved kick-offs, postponements and cup draws, end to end."""
import functools
import gzip
from datetime import date, datetime
from pathlib import Path

import pytest

from albion_tickets.calendar_app import FakeCalendar
from albion_tickets.config import BASE_URL, TZ
from albion_tickets.fetch import FetchResult
from albion_tickets.fixture_news import read
from albion_tickets.parse_article import article_text
from albion_tickets.run import run_check
from albion_tickets.store import MatchRecord, State, load, save

FIX = Path(__file__).parent / "fixtures"
ART = BASE_URL + "/media-article/"
NOV = "mft-fixture-news-brentford-hull-city-newcastle-united-november-selection-september-2026"
DRAW = "mft-fixture-news-emirates-fa-cup-manchester-united-third-round-december-2025"
CHANGED = "chelsea-and-coventry-city-fixture-dates-changed"


@functools.cache
def real(name: str) -> str:
    return gzip.open(FIX / f"article-{name}.html.gz", "rt").read()


def article(slug: str, title: str, published: str, *paragraphs: str) -> str:
    """A page in the club's payload format, as the trimmed fixtures are."""
    nodes = ",".join(f'{{nodeType:"paragraph",data:{{}},content:[{{nodeType:"text",value:"{p}",marks:[],data:{{}}}}]}}'
                     for p in paragraphs)
    return (f'<script>a.name="{title}";a.slug="{slug}";a.mediaType="Article";a.publishDateTime="{published}";'
            f'a.categories=[{{name:"Fixture News"}}];a.articleBody={{body:{{nodeType:"document",data:{{}},'
            f'content:[{nodes}]}}}};</script>')


def listing(*items: tuple[str, str, str], category: str = "Fixture News") -> str:
    """The all-news listing holding these (slug, title, published) items, all in one category."""
    return "".join(f'<script>b{i}.name="{t}";b{i}.slug="{s}";b{i}.mediaType="Article";'
                   f'b{i}.publishDateTime="{p}";b{i}.categories=[{{name:"{category}"}}];</script>'
                   for i, (s, t, p) in enumerate(items))


class Fetcher:
    def __init__(self, table):
        self.table, self.urls = table, []

    def __call__(self, url):
        self.urls.append(url)
        body = self.table.get(url)
        return FetchResult(200, body, url, None) if body else FetchResult(404, "", url, "HTTPError 404")


def pages(*articles: tuple[str, str, str, str], category: str = "Fixture News") -> dict[str, str]:
    """A listing plus each (slug, title, published, html) article."""
    return {BASE_URL + "/all-latest-news": listing(*[(s, t, p) for s, t, p, _ in articles], category=category),
            **{ART + s: html for s, _, _, html in articles}}


def tracked(path: Path, *matches: tuple[str, str, bool, str, str]) -> None:
    """Save a state tracking (key, opponent, home, competition, kick-off) matches, each with a fixture event."""
    s = load(path)
    for key, opponent, home, competition, kickoff in matches:
        s.matches[key] = MatchRecord(kickoffs=[(kickoff, "2026-09-01T00:00:00+00:00")], summary={
            "opponent": opponent, "home": home, "competition": competition, "url": "saved page", "source": "import"})
        s.events[f"fixture:{key}"] = {"uid": key, "owner": key, "one_shot": False, "fp": "old",
                                      "start": kickoff, "title": "x"}
    save(s, path)


@pytest.fixture
def state_path(tmp_path, monkeypatch):
    monkeypatch.setenv("ALBION_DATA_DIR", str(tmp_path))
    p = tmp_path / "state.json"
    save(State(points=184), p)
    return p


def fixtures(cal):
    return {n.key: n for n in cal.events.values() if n.key.startswith("fixture:")}


HULL = ("2026-27-hull-city-a-premier-league", "Hull City", False, "Premier League", "2026-11-21T15:00:00+00:00")
FULHAM = ("2026-27-fulham-a-premier-league", "Fulham", False, "Premier League", "2026-12-26T15:00:00+00:00")
NOV_PAGE = (NOV, "Three Premier League matches in November moved for TV", "2026-09-21T15:00+01:00", real("fixture-news-nov"))


# --- reading ----------------------------------------------------------------

def test_reads_the_real_articles():
    nov = read(article_text(real("fixture-news-nov"), NOV), "", date(2026, 9, 21),
               ["Hull City", "Brentford", "Newcastle United"])
    assert [(m.opponent, m.side, m.when, m.postponed) for m in nov.moves] == [
        ("Brentford", "home", datetime(2026, 11, 8, 14, tzinfo=TZ), False),
        ("Hull City", "away", datetime(2026, 11, 22, 14, tzinfo=TZ), False),
        ("Newcastle United", "home", datetime(2026, 11, 29, 14, 5, tzinfo=TZ), False)]
    changed = read(article_text(real("fixture-dates-changed"), CHANGED), "", date(2026, 7, 7), ["Chelsea"])
    assert [(m.side, m.when) for m in changed.moves] == [("away", datetime(2026, 8, 30, 14, tzinfo=TZ))]
    [tie] = read(article_text(real("fa-cup-draw"), DRAW), "Albion draw Manchester United away", date(2025, 12, 8),
                 []).draws
    assert (tie.opponent, tie.home, tie.competition, tie.date_confirmed) == ("Manchester United", False, "FA Cup", False)
    assert tie.kickoff == datetime(2026, 1, 10, 15, tzinfo=TZ)


# The club's own words for the 2026-27 third-round draw (7 December 2026): no
# "Fulham v Brighton & Hove Albion" line, and a weekend date with no weekday.
FULHAM_DRAW_TEXT = ("Albion will be away to Fulham in the third round of the Emirates FA Cup.",
                    "The tie at Craven Cottage will take place on the weekend of 9 January 2027.",
                    "Ticket information will be confirmed soon.")
FULHAM_DRAW_TITLE = "Albion drawn away to Fulham in Emirates FA Cup"


def test_a_draw_told_in_prose_with_a_weekend_and_no_weekday():
    [tie] = read("\n".join(FULHAM_DRAW_TEXT), FULHAM_DRAW_TITLE, date(2026, 12, 7), ["Fulham"]).draws
    assert (tie.opponent, tie.home, tie.competition) == ("Fulham", False, "FA Cup")
    assert tie.kickoff == datetime(2027, 1, 9, 15, tzinfo=TZ)
    assert not tie.date_confirmed and not tie.time_given


def test_a_home_draw_in_prose_without_a_year():
    text = "Albion will be at home to Wrexham in the fourth round of the Emirates FA Cup.\n" \
           "Ties will be played on the weekend of 13 February."
    [tie] = read(text, "Albion drawn at home to Wrexham", date(2027, 1, 12), []).draws
    assert (tie.opponent, tie.home, tie.kickoff) == ("Wrexham", True, datetime(2027, 2, 13, 15, tzinfo=TZ))


def test_postponed_names_the_old_date_and_new_date_wording_is_a_move():
    text = ("Our Premier League game at Fulham on Saturday 26 December has been postponed.\n"
            "Our game at Fulham will now take place on Wednesday 3 February, kick-off 7.30pm.")
    off, on = read(text, "", date(2026, 12, 20), ["Fulham"]).moves
    assert off.postponed and off.when.date() == date(2026, 12, 26)
    assert not on.postponed and on.when == datetime(2027, 2, 3, 19, 30, tzinfo=TZ)


def test_two_legged_tie():
    text = ("Albion have been drawn against AS Roma in the Conference League round of 16.\n"
            "Brighton & Hove Albion v AS Roma\n"
            "The first leg is away at the Stadio Olimpico on Thursday 11 March, kick-off 5.45pm UK time.\n"
            "The second leg is at home at the Amex on Thursday 18 March, kick-off 8pm.")
    legs = read(text, "Albion draw Roma", date(2027, 2, 26), []).draws
    assert [(t.home, t.kickoff) for t in legs] == [(False, datetime(2027, 3, 11, 17, 45, tzinfo=TZ)),
                                                    (True, datetime(2027, 3, 18, 20, tzinfo=TZ))]


# --- end to end ---------------------------------------------------------------

def test_a_tv_move_updates_the_match_and_alerts_once(state_path):
    tracked(state_path, HULL)
    cal = FakeCalendar()
    now = datetime(2026, 9, 22, 9, tzinfo=TZ)
    report = run_check(cal, Fetcher(pages(NOV_PAGE)), state_path, now, dry_run=False)
    hull = fixtures(cal)["fixture:2026-27-hull-city-a-premier-league"]
    assert hull.start == datetime(2026, 11, 22, 14, tzinfo=TZ) and hull.title == "⚽ Hull City v Albion"
    assert any(n.key.startswith("kickoff_moved:2026-27-hull-city") for n in cal.events.values())
    assert any("Hull City: kick-off moved" in c for c in report.changes)
    assert not any("Brentford" in c or "Newcastle" in c for c in report.changes)  # home league: not tracked
    again = run_check(cal, Fetcher(pages(NOV_PAGE)), state_path, datetime(2026, 9, 23, 9, tzinfo=TZ), False)
    assert (again.changes, again.created, again.updated) == ([], [], [])


def test_news_is_read_about_daily(state_path):
    fetch = Fetcher(pages(NOV_PAGE))
    run_check(FakeCalendar(), fetch, state_path, datetime(2026, 9, 22, 9, tzinfo=TZ), dry_run=False)
    run_check(FakeCalendar(), fetch, state_path, datetime(2026, 9, 22, 11, tzinfo=TZ), dry_run=False)
    run_check(FakeCalendar(), fetch, state_path, datetime(2026, 9, 23, 9, tzinfo=TZ), dry_run=False)
    assert fetch.urls.count(ART + NOV) == 2


def test_postponed_then_rearranged(state_path):
    tracked(state_path, FULHAM)
    cal = FakeCalendar()
    off = ("fulham-postponed", "Fulham game postponed", "2026-12-20T10:00+00:00",
           article("fulham-postponed", "Fulham game postponed", "2026-12-20T10:00+00:00",
                   "Our Premier League game at Fulham on Saturday 26 December has been postponed due to a frozen pitch."))
    run_check(cal, Fetcher(pages(off)), state_path, datetime(2026, 12, 20, 11, tzinfo=TZ), dry_run=False)
    assert fixtures(cal)["fixture:2026-27-fulham-a-premier-league"].title == "⚽ Fulham v Albion (postponed)"
    assert any(n.title == "⚠️ Fulham v Albion postponed" for n in cal.events.values())
    on = ("fulham-new-date", "New date for Fulham", "2027-01-05T10:00+00:00",
          article("fulham-new-date", "New date for Fulham", "2027-01-05T10:00+00:00",
                  "Our game away at Fulham, postponed in December, will now take place on Wednesday 3 February, "
                  "kick-off 7.30pm."))
    run_check(cal, Fetcher(pages(on)), state_path, datetime(2027, 1, 5, 11, tzinfo=TZ), dry_run=False)
    fulham = fixtures(cal)["fixture:2026-27-fulham-a-premier-league"]
    assert fulham.title == "⚽ Fulham v Albion" and fulham.start == datetime(2027, 2, 3, 19, 30, tzinfo=TZ)


def test_a_cup_draw_adds_the_tie(state_path):
    cal = FakeCalendar()
    draw = (DRAW, "Albion draw Manchester United away in FA Cup third round", "2025-12-08T19:00+00:00",
            real("fa-cup-draw"))
    report = run_check(cal, Fetcher(pages(draw)), state_path, datetime(2025, 12, 9, 9, tzinfo=TZ), dry_run=False)
    tie = fixtures(cal)["fixture:2025-26-manchester-united-a-fa-cup"]
    assert tie.title == "⚽ Manchester United v Albion (date not confirmed)"
    assert tie.start == datetime(2026, 1, 10, 15, tzinfo=TZ) and tie.location.startswith("Old Trafford")
    assert any(n.title.startswith("⚠️ New FA Cup tie: Manchester United v Albion") for n in cal.events.values())
    assert any(c.startswith("New FA Cup tie") for c in report.changes)


def test_a_cup_draw_filed_as_club_news_is_found(state_path):
    tracked(state_path, FULHAM)  # the league game at Fulham must stay as it is
    cal = FakeCalendar()
    slug = "emirates-fa-cup-third-round-draw-information"
    draw = (slug, FULHAM_DRAW_TITLE, "2026-12-07T18:55+00:00",
            article(slug, FULHAM_DRAW_TITLE, "2026-12-07T18:55+00:00", *FULHAM_DRAW_TEXT))
    run_check(cal, Fetcher(pages(draw, category="Club news")), state_path, datetime(2026, 12, 8, 9, tzinfo=TZ), False)
    tie = fixtures(cal)["fixture:2026-27-fulham-a-fa-cup"]
    assert tie.title == "⚽ Fulham v Albion (date not confirmed)"
    assert tie.start == datetime(2027, 1, 9, 15, tzinfo=TZ)
    assert fixtures(cal)["fixture:2026-27-fulham-a-premier-league"].start == datetime(2026, 12, 26, 15, tzinfo=TZ)


def test_other_club_news_and_drawn_matches_are_not_read(state_path):
    other = [("monaco-travel-information", "Monaco travel information", "2026-12-08T10:00+00:00", ""),
             ("albion-draw", "Matchday Live: Reaction after Albion draw 0-0 at Nottingham Forest",
              "2026-12-05T16:00+00:00", "")]
    fetch = Fetcher(pages(*other, category="Club news"))
    run_check(FakeCalendar(), fetch, state_path, datetime(2026, 12, 8, 9, tzinfo=TZ), dry_run=False)
    assert fetch.urls == [BASE_URL + "/all-latest-news"]


def test_an_unclear_sentence_asks_rather_than_guesses(state_path):
    tracked(state_path, FULHAM)
    cal = FakeCalendar()
    vague = ("fulham-vague", "Fixture update", "2026-11-10T10:00+00:00",
             article("fulham-vague", "Fixture update", "2026-11-10T10:00+00:00",
                     "The Fulham game will now be played on Sunday 14 February, kick-off 2pm."))
    run_check(cal, Fetcher(pages(vague)), state_path, datetime(2026, 11, 10, 11, tzinfo=TZ), dry_run=False)
    assert fixtures(cal)["fixture:2026-27-fulham-a-premier-league"].start.date() == date(2026, 12, 26)
    assert any(n.key == "check:fulham-vague" for n in cal.events.values())


def test_upcoming_shows_postponed_and_provisional_dates(state_path):
    from click.testing import CliRunner
    from albion_tickets import cli
    tracked(state_path, (FULHAM[0], "Fulham", False, "Premier League", "2000-12-26T15:00:00+00:00"))
    s = load(state_path)
    s.matches[FULHAM[0]].news = {"postponed": "yes", "published": "2000-12-20", "url": "u"}  # old date long gone
    s.matches["2026-27-wrexham-a-fa-cup"] = MatchRecord(kickoffs=[("2099-01-09T15:00:00+00:00", "x")], summary={
        "opponent": "Wrexham", "home": False, "competition": "FA Cup", "kind": "no_dates", "source": "draw",
        "kickoff_confirmed": False, "date_confirmed": False})
    save(s, state_path)
    out = CliRunner().invoke(cli.cli, ["upcoming"]).output
    assert next(l for l in out.splitlines() if l.startswith("Wrexham (A)")).rstrip().endswith("15:00?")
    assert "postponed" in next(l for l in out.splitlines() if l.startswith("Fulham (A)"))


def test_a_tv_move_reaches_a_home_league_game_but_not_the_away_one(state_path):
    """The season-ticket games are in the calendar too, so their TV moves count."""
    home = ("2026-27-brentford-h-premier-league", "Brentford", True, "Premier League", "2026-11-07T15:00:00+00:00")
    away = ("2026-27-brentford-a-premier-league", "Brentford", False, "Premier League", "2027-01-16T15:00:00+00:00")
    tracked(state_path, home, away)
    s = load(state_path)
    s.matches[home[0]].summary["kind"] = "season_ticket"
    save(s, state_path)
    cal = FakeCalendar()
    run_check(cal, Fetcher(pages(NOV_PAGE)), state_path, datetime(2026, 9, 22, 9, tzinfo=TZ), dry_run=False)
    events = fixtures(cal)
    assert events[f"fixture:{home[0]}"].start == datetime(2026, 11, 8, 14, tzinfo=TZ)
    assert events[f"fixture:{home[0]}"].location.startswith("American Express Stadium")
    assert events[f"fixture:{away[0]}"].start == datetime(2027, 1, 16, 15, tzinfo=TZ)  # the away game hasn't moved
    assert events[f"fixture:{away[0]}"].location.startswith("Gtech Community Stadium")


FEBRUARY = (
    "Fabian Hurzeler’s side start the month by hosting Hull City, and that game will remain on Saturday, 6 February "
    "with a 3pm kick-off.\n"
    "Albion will now face Manchester United at Old Trafford on Tuesday, 9 February. The game will be shown live on "
    "TNT Sports and kick-off at 8.15pm.\n"
    "Then on Monday, 22 February, Albion will welcome Tottenham Hotspur to the Amex Stadium. That will begin at 8pm "
    "and be shown live on Sky Sports.\n"
    "Albion complete the month with a trip to Ipswich’s Portman Road; that fixture remains at 3pm on Saturday, "
    "27 February."
)


def test_a_time_in_the_next_sentence_or_before_the_date_is_read():
    news = read(FEBRUARY, "Albion fixture changes for February", date(2026, 12, 22),
                ["Hull City", "Manchester United", "Tottenham Hotspur", "Ipswich Town"])
    assert [(m.opponent, f"{m.when:%d %H:%M}", m.time_given) for m in news.moves] == [
        ("Hull City", "06 15:00", True), ("Manchester United", "09 20:15", True),
        ("Tottenham Hotspur", "22 20:00", True), ("Ipswich Town", "27 15:00", True)]


@pytest.mark.parametrize("after", [
    "It was originally due to kick off at 3pm.",
    "Coverage on Sky Sports starts at 7pm.",
    "Tickets go on sale at 9am.",
    "Albion then host Hull City, with a 3pm kick-off.",
    "\nThe game will kick-off at 8pm.",
])
def test_a_time_that_is_not_this_matchs_kick_off_is_left(after):
    news = read(f"Albion will face Manchester United on Tuesday, 9 February. {after}", "Fixture changes",
                date(2026, 12, 22), ["Manchester United", "Hull City"])
    assert not news.moves[0].time_given

"""The club's first-team fixtures page: every match still to come, with its date, time and competition.

Cup dates and TV moves reach it without an article (the 2026-27 FA Cup tie at
Fulham was the first case). Its data is the feed behind the page, one object
per match:

    {Round:"3",Venue:"Craven Cottage",Timestamp:"2027-01-09T15:00:00Z",
     IsTBA:"false",HomeTeam:{FullName:"Fulham",…},AwayTeam:{…},…,
     Competition:{Name:"Emirates FA Cup",…},…}

IsTBA is "false" even for matches months ahead whose TV picks aren't made, so
it never proves a time is final: only that the page gives one.
"""
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import config, europe, news_updates
from .fixture_news import Draw, Move
from .model import match_key
from .notices import Notice, check_this, match_name, spoken
from .parse_article import competition
from .payload import object_at, unescape
from .store import MatchRecord, State
from .ticket_page import canonical

_ALBION = "Brighton & Hove Albion"
_TEXT = r'"((?:[^"\\]|\\.)*)"'
_STARTS = re.compile(r'\{Round:"')
_FIELDS = {"when": re.compile(r'\bTimestamp:' + _TEXT), "tba": re.compile(r'\bIsTBA:' + _TEXT),
           "home": re.compile(r'\bHomeTeam:\{FullName:' + _TEXT), "away": re.compile(r'\bAwayTeam:\{FullName:' + _TEXT),
           "comp": re.compile(r'\bCompetition:\{Name:' + _TEXT)}
_CLUB = re.compile(r"^(?:AFC|FC)\s+(?=\w{5,})|\s+(?:AFC|FC)$")  # "AFC Bournemouth" is "Bournemouth" in the news
_NOBODY_YET = re.compile(r"\b(TBC|TBA|winners?)\b|/", re.I)
SAME_TIE = timedelta(days=3)  # one cup, one end, this close: the same tie, however the opponent is spelt


@dataclass(frozen=True)
class Listed:
    opponent: str
    home: bool
    competition: str
    kickoff: datetime
    tba: bool


def parse(html: str) -> tuple[list[Listed], int]:
    """The page's matches, and how many it holds that couldn't be read. Friendlies are left out."""
    rows, unreadable = _rows(html)
    return [r for r in rows if not _NOBODY_YET.search(r.opponent)], unreadable


def undrawn(html: str) -> list[Listed]:
    """European ties whose opponent isn't known yet ("Winner of …", "TBC"): they still say home or away."""
    return [r for r in _rows(html)[0] if _NOBODY_YET.search(r.opponent) and r.competition in europe.EUROPEAN]


def _rows(html: str) -> tuple[list[Listed], int]:
    """Every Albion match on the page, opponent known or not; and how many couldn't be read."""
    found: dict[Listed, None] = {}
    unreadable = 0
    for start in _STARTS.finditer(html):
        obj = object_at(html, start.start()) or ""
        got = {name: unescape(m.group(1)) for name, rx in _FIELDS.items() if (m := rx.search(obj))}
        try:
            kickoff = datetime.fromisoformat(got["when"]).astimezone(config.TZ)
            home, away, comp = got["home"], got["away"], competition(got["comp"])
            if _ALBION not in (home, away):
                raise ValueError("not an Albion match")
        except (KeyError, ValueError):
            unreadable += 1
            continue
        if comp == "Premier League" and "premier league" not in got["comp"].lower():
            continue  # `competition` takes anything it doesn't know for the league
        at_home = home == _ALBION
        opponent = canonical(_CLUB.sub("", away if at_home else home))
        found[Listed(opponent, at_home, comp, kickoff, got.get("tba") == "true")] = None
    return list(found), unreadable


def apply(state: State, found: list[Listed], url: str, now: datetime,
          changes: list[str]) -> tuple[list[str], list[Notice]]:
    """Bring the records in line with the page: (keys of matches changed or added, alerts and "check this").

    The page beats everything but an article of the last week: if those two
    disagree, the article's time stays and a "check this" asks.
    """
    changed: list[str] = []
    out: list[Notice] = []
    open_checks: dict[str, str] = {}

    def ask(key: str, f: Listed, link: str, why: str) -> None:
        check = f"check:fixtures:{key}:{f.kickoff.isoformat()}"
        first = open_checks[check] = state.page_checks.get(check, now.isoformat())
        out.append(check_this(check, link, f"{match_name(f.opponent, f.home)} kick-off",
                              datetime.fromisoformat(first), f.kickoff, why))

    for f in found:
        if f.kickoff < now:
            continue
        key = _tracked_as(state, f)
        if key is None:
            if f.competition != "Premier League":  # league games come from the ticket pages
                tie = Draw(f.opponent, f.home, f.competition, f.kickoff, not f.tba, not f.tba, "")
                out.extend(news_updates.add_tie(state, tie, now.date(), url, now, changes))
                changed.append(match_key(f.kickoff.date(), f.opponent, f.home, f.competition))
            continue
        rec = state.matches[key]
        if not news_updates.upcoming(rec, now) and rec.kickoff is not None:
            ask(key, f, url, f"the fixtures page lists another match there on {spoken(f.kickoff)}; "
                             "one was already played this season")
            continue
        same = rec.kickoff in (None, f.kickoff)
        provisional = rec.summary.get("source") == "draw" and not (
            rec.summary.get("kickoff_confirmed", True) and rec.summary.get("date_confirmed", True))
        if f.tba or (same and not provisional):
            continue
        if not provisional and not rec.news.get("postponed") and (article := _recent_article(state, rec, url, now)):
            ask(key, f, article, f"the club's news says {spoken(rec.kickoff.astimezone(config.TZ))}, "
                                 f"its fixtures page {spoken(f.kickoff)}")
            continue
        move = Move(f.opponent, "home" if f.home else "away", f.kickoff, True, False, "")
        out.extend(news_updates.record_move(rec, key, move, now.date(), url, now, changes))
        rec.news["note"] = f"Date and time from the club's fixtures page: {url}"
        if provisional and same:
            changes.append(f"{rec.opponent}: {rec.summary['competition']} date confirmed, {spoken(f.kickoff)}")
        changed.append(key)
    state.page_checks = open_checks
    return changed, out


def _tracked_as(state: State, f: Listed) -> str | None:
    """The key of the record this is, allowing for a cup opponent spelt another way."""
    key = match_key(f.kickoff.date(), f.opponent, f.home, f.competition)
    if key in state.matches:
        return key
    if f.competition == "Premier League":
        return None
    return next((k for k, r in state.matches.items()
                 if r.kickoff and r.home == f.home and r.summary.get("competition") == f.competition
                 and abs(r.kickoff - f.kickoff) <= SAME_TIE), None)


def _recent_article(state: State, rec: MatchRecord, page: str, now: datetime) -> str | None:
    """The article the record's kick-off comes from, if it is under a week old."""
    if rec.news.get("kickoff") == rec.kickoff_iso:
        source, published = rec.news["url"], rec.news["published"]
    else:
        source = rec.summary.get("url", "")
        published = state.articles.get(source, {}).get("published")
    if source == page or not published:
        return None
    age = now.date() - datetime.fromisoformat(published).date()
    return source if age <= news_updates.KEEP_READING else None

"""Date colours: a set colour per weekday, and a spectrum through the kick-off times."""
import click
import pytest
from click.testing import CliRunner

from albion_tickets import cli as cli_mod
from albion_tickets.display import DAY_COLOURS, TIME_COLOURS, colour_dates, dim, time_colour
from albion_tickets.store import MatchRecord, State, save


def _day(name):
    return click.style(name, fg=DAY_COLOURS[name])


def _time(text, like=None):
    return click.style(text, fg=TIME_COLOURS[like or text])


def test_only_the_day_and_time_are_coloured():
    assert colour_dates("Fulham (H)  Wed 03 Mar 20:00?  x") == f"Fulham (H)  {_day('Wed')} 03 Mar {_time('20:00')}?  x"


def test_the_style_around_a_date_carries_on():
    assert colour_dates(dim("a Sat 06 Mar 15:00 b") + " c") == (
        f"\x1b[2ma {_day('Sat')}\x1b[2m 06 Mar {_time('15:00')}\x1b[2m b\x1b[0m c")


def test_a_style_already_ended_does_not_come_back():
    assert colour_dates(dim("a") + " Sat 06 Mar") == dim("a") + f" {_day('Sat')} 06 Mar"


def test_twelve_hour_times_match_the_24_hour_ones():
    assert colour_dates("Tue 5 Jan 7.30pm") == f"{_day('Tue')} 5 Jan {_time('7.30pm', '19:30')}"
    assert time_colour("3pm") == TIME_COLOURS["15:00"] and time_colour("12.30pm") == TIME_COLOURS["12:30"]


@pytest.mark.parametrize("text", ["postponed", "—", "Tue / Wed / Thu", "Sun moved"])
def test_text_without_a_date_is_left_alone(text):
    assert colour_dates(text) == text


def test_colours_are_distinct_and_other_times_fall_between_their_neighbours():
    assert len(set(TIME_COLOURS.values())) == 8 and len(set(DAY_COLOURS.values())) == 7
    assert all(time_colour(t) == c for t, c in TIME_COLOURS.items())
    assert time_colour("10:00") == TIME_COLOURS["12:30"]
    assert time_colour("20:15") == TIME_COLOURS["20:00"]
    assert time_colour("16:15") == tuple(
        round((a + b) / 2) for a, b in zip(TIME_COLOURS["15:00"], TIME_COLOURS["17:30"], strict=True))


@pytest.mark.parametrize("command", ["upcoming", "history"])
def test_commands_colour_dates_only_in_a_terminal(command, tmp_path, monkeypatch):
    monkeypatch.setenv("ALBION_DATA_DIR", str(tmp_path))
    kickoff = "2099-01-03T15:00:00+00:00"
    save(State(matches={"2098-99-a": MatchRecord(kickoffs=[(kickoff, kickoff)], summary={
        "opponent": "Fulham", "home": False, "kind": "sale", "opens": "2098-12-01T10:00:00+00:00"})}),
         tmp_path / "state.json")
    args = [command, "--all"] if command == "history" else [command]
    assert f"{_day('Sat')} 03 Jan {_time('15:00')}" in CliRunner().invoke(cli_mod.cli, args, color=True).output
    assert "\x1b" not in CliRunner().invoke(cli_mod.cli, args).output

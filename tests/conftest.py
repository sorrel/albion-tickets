"""Shared set-up: the fixtures page, the European ticket page and seeding are off unless a test asks."""
import pytest


@pytest.fixture(autouse=True)
def no_fixtures_page(monkeypatch):
    monkeypatch.setattr("albion_tickets.config.FIXTURES_PATH", None, raising=False)
    monkeypatch.setattr("albion_tickets.config.EUROPEAN_INFO_PATHS", [], raising=False)
    monkeypatch.setattr("albion_tickets.config.EUROPEAN_LEAGUE_POSITION", None, raising=False)

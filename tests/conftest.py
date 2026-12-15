"""Shared set-up: the fixtures page is off unless a test asks for it (test_fixtures_page.py does)."""
import pytest


@pytest.fixture(autouse=True)
def no_fixtures_page(monkeypatch):
    monkeypatch.setattr("albion_tickets.config.FIXTURES_PATH", None, raising=False)

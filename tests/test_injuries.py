import httpx
import pytest

from yahoo_fantasy_mcp import injuries


def entry(name, comment="note", return_date="2026-12-10", status="OUT", date="2026-12-01T10:00Z"):
    return {
        "shortComment": comment,
        "date": date,
        "athlete": {"displayName": name},
        "details": {"fantasyStatus": {"abbreviation": status}, "returnDate": return_date},
    }


FEED = {
    "injuries": [
        {"displayName": "Miami Heat", "injuries": [entry("Jaime Jaquez Jr.", "Heat note"), entry("Chris Smith", "Heat Smith")]},
        {"displayName": "Utah Jazz", "injuries": [entry("Chris Smith", "Jazz Smith"), entry("Nikola Jokić", return_date=None)]},
    ]
}


def test_matches_across_suffixes_and_accents():
    index = injuries.index_feed(FEED)
    assert injuries.estimate("Jaime Jaquez Jr", None, index)["note"] == "Heat note"
    assert injuries.estimate("Nikola Jokic", None, index) == {"espn_status": "OUT", "note": "note", "updated": "2026-12-01"}


def test_same_name_needs_the_team_to_match():
    index = injuries.index_feed(FEED)
    assert injuries.estimate("Chris Smith", None, index) is None
    assert injuries.estimate("Chris Smith", "Utah Jazz", index)["note"] == "Jazz Smith"
    assert injuries.estimate("Chris Smith", "Boston Celtics", index) is None


def test_unknown_player_is_none():
    assert injuries.estimate("Nobody Here", None, injuries.index_feed(FEED)) is None
    assert injuries.index_feed({}) == {}


def test_feed_is_cached(monkeypatch):
    calls = []
    monkeypatch.setattr(injuries, "_cache", {"at": 0.0, "index": None})
    monkeypatch.setattr(injuries, "fetch_feed", lambda http=None: calls.append(1) or FEED)
    injuries.load_index(now=1000.0)
    injuries.load_index(now=1000.0 + injuries.CACHE_SECONDS - 1)
    assert len(calls) == 1
    injuries.load_index(now=1000.0 + injuries.CACHE_SECONDS + 1)
    assert len(calls) == 2


def test_fetch_errors_become_injury_source_errors():
    def fail(request):
        return httpx.Response(503, request=request)

    with pytest.raises(injuries.InjurySourceError):
        injuries.fetch_feed(httpx.Client(transport=httpx.MockTransport(fail)))

    def not_json(request):
        return httpx.Response(200, text="<html>", request=request)

    with pytest.raises(injuries.InjurySourceError):
        injuries.fetch_feed(httpx.Client(transport=httpx.MockTransport(not_json)))

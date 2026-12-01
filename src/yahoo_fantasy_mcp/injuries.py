"""Return-date estimates from ESPN's public NBA injury feed.

Yahoo's API says a player is out and names the body part, but never says for how long.
ESPN's site API does, through an undocumented endpoint that needs no key. Because it is
unofficial it can change or vanish without notice, so everything here fails soft: if the
feed can't be read, or a player can't be matched by name, the caller gets None and says
the time out is unknown. Nothing here guesses a timeline.
"""

import logging
import time
from typing import Any

import httpx

from yahoo_fantasy_mcp.parse import normalize_name

ESPN_INJURIES_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"
CACHE_SECONDS = 600

# ESPN's "return date" for a day-to-day player is just their next game, reassessed daily,
# so it is passed on with this caveat rather than as a real estimate.
CAVEAT = (
    "Time-out estimates come from ESPN's public injury feed (unofficial). For day-to-day "
    "players ESPN's return date is usually just the next game; the note is the real signal."
)

log = logging.getLogger(__name__)

_cache: dict[str, Any] = {"at": 0.0, "index": None}


class InjurySourceError(RuntimeError):
    pass


def fetch_feed(http: httpx.Client | None = None) -> dict:
    try:
        response = (http or httpx).get(ESPN_INJURIES_URL, timeout=10)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise InjurySourceError(f"ESPN injury feed unavailable: {exc}") from exc


def index_feed(feed: dict) -> dict[str, list[dict]]:
    """Map each normalized player name to their ESPN entries (a list, in case two players share a name)."""
    index: dict[str, list[dict]] = {}
    for team in feed.get("injuries") or []:
        for entry in team.get("injuries") or []:
            name = (entry.get("athlete") or {}).get("displayName")
            if name:
                index.setdefault(normalize_name(name), []).append({**entry, "_team": team.get("displayName")})
    return index


def load_index(now: float | None = None) -> dict[str, list[dict]]:
    """The feed's name index, fetched at most once every CACHE_SECONDS."""
    now = time.time() if now is None else now
    if _cache["index"] is None or now - _cache["at"] > CACHE_SECONDS:
        _cache["index"] = index_feed(fetch_feed())
        _cache["at"] = now
    return _cache["index"]


def estimate(name: str, team_full_name: str | None, index: dict[str, list[dict]]) -> dict | None:
    """ESPN's view of one player's injury, or None if there's no single confident match."""
    matches = index.get(normalize_name(name), [])
    if len(matches) > 1 and team_full_name:
        matches = [m for m in matches if m.get("_team") == team_full_name]
    if len(matches) != 1:
        return None
    entry = matches[0]
    details = entry.get("details") or {}
    result = {
        "espn_status": (details.get("fantasyStatus") or {}).get("abbreviation") or entry.get("status"),
        "est_return": details.get("returnDate"),
        "note": entry.get("shortComment"),
        "updated": (entry.get("date") or "")[:10] or None,
    }
    return {k: v for k, v in result.items() if v}

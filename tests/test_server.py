"""Calls the tools through a real MCP client, with Yahoo replaced by saved fixtures."""

import asyncio
import json

from conftest import FakeYahoo, load
from mcp import Client

from yahoo_fantasy_mcp.server import mcp


def call(name: str, args: dict | None = None):
    async def run():
        async with Client(mcp) as client:
            return await client.call_tool(name, args or {})

    result = asyncio.run(run())
    payload = result.structured_content or json.loads(result.content[0].text) if not result.is_error else None
    return result, payload


def test_list_my_teams_sets_default(fake_yahoo):
    result, data = call("list_my_teams")
    assert not result.is_error
    assert data["teams"][0]["league_name"] == "Office League"
    assert "inactive_reason" not in data["teams"][0]
    assert data["default_team_key"] == "466.l.12345.t.3"


def test_team_stats_with_chosen_stats(fake_yahoo):
    _, data = call("get_team_stats", {"stats": ["PTS", "AST", "bogus"]})
    hali = next(p for p in data["players"] if p["name"] == "Tyrese Haliburton")
    assert hali["stats"] == {"PTS": 110, "AST": 48}
    assert hali["selected_position"] == "PG"
    assert data["unknown_stats"] == ["bogus"]
    assert any("player_keys=466.p.6001,466.p.6002" in p for p in fake_yahoo.paths)


def test_saved_stat_preferences_are_used(fake_yahoo):
    _, saved = call("set_stat_preferences", {"stats": ["reb", "points"]})
    assert saved["favorite_stats"] == ["REB", "PTS"]
    _, data = call("get_team_stats")
    jokic = next(p for p in data["players"] if p["name"] == "Nikola Jokić")
    assert list(jokic["stats"]) == ["REB", "PTS"]


def test_matchup_summary(fake_yahoo):
    _, data = call("get_matchup")
    assert data["my_category_record"] == {"won": 1, "lost": 1, "tied": 1}
    assert data["category_leader"] == {"PTS": "Splash Zone", "REB": "Rivals", "AST": "tied"}


def test_plan_lineup_change_links_yahoo_page(fake_yahoo):
    _, data = call("plan_lineup_change", {"changes": [{"player": "Brunson", "position": "G"}], "date": "2026-10-29"})
    assert data["ok"]
    assert data["yahoo_page"] == "https://basketball.fantasysports.yahoo.com/nba/12345/3?date=2026-10-29"
    assert "roster;date=2026-10-29" in " ".join(fake_yahoo.paths)


def test_plan_add_drop(fake_yahoo):
    _, data = call("plan_add_drop", {"add": "Walker Kessler", "drop": "Poole"})
    assert data["type"] == "waiver_claim_with_drop"
    assert data["yahoo_page"].endswith("/nba/12345/addplayer?apid=7001")


def test_errors_reach_claude_as_text(fake_yahoo):
    result, _ = call("plan_add_drop", {})
    assert result.is_error
    assert "Give a player to add" in result.content[0].text


def test_check_connection_reports_unapproved_app(fake_yahoo, monkeypatch, tmp_path):
    from yahoo_fantasy_mcp import auth, server
    from yahoo_fantasy_mcp.client import YahooAccessNotApproved

    def refuse(path):
        raise YahooAccessNotApproved("Yahoo hasn't approved this app for the Fantasy API yet.")

    tokens = tmp_path / "tokens.json"
    tokens.write_text("{}")
    monkeypatch.setattr(server, "TOKENS_PATH", tokens)
    monkeypatch.setattr(server, "client_credentials", lambda: ("id", "secret", "uri"))
    monkeypatch.setattr(auth, "access_token", lambda force_refresh=False: "token")
    monkeypatch.setattr(fake_yahoo, "get", refuse)
    result, data = call("check_connection")
    assert not result.is_error
    assert data["signed_in"] and not data["api_access"] and not data["ok"]
    assert "approved" in data["problem"]


def test_injury_report(fake_yahoo):
    result, data = call("get_injury_report")
    assert not result.is_error
    (team,) = data["teams"]
    assert team["scoring"] == "categories"
    assert team["healthy"] == 6
    turner, kawhi = team["injured"]  # roster order

    assert kawhi["status"] == "Out" and kawhi["injury"] == "Knee" and kawhi["slot"] == "IL"
    assert kawhi["time_out"] == {
        "espn_status": "OUT",
        "est_return": "2026-11-15",
        "note": "Leonard (knee) is expected to miss about three weeks.",
        "updated": "2026-10-25",
    }
    assert {s["name"] for s in kawhi["subs"]} == {"Tyrese Haliburton", "Nikola Jokić"}
    hali = next(s for s in kawhi["subs"] if s["name"] == "Tyrese Haliburton")
    assert "FGM/A" not in hali["per_game_last_month"]  # display-only stat left out
    assert hali["per_game_last_month"]["PTS"] == 110
    assert isinstance(hali["score"], float)
    searches = [p for p in fake_yahoo.paths if "/players;" in p and "status=A" in p]
    assert len(searches) == 2  # one per real position: SF and PF
    assert all("sort=AR" in p and "sort_type=lastmonth" in p and "type=average_lastmonth" in p for p in searches)

    # Questionable / game-time players get a status but no subs, and no ESPN match means "unknown".
    assert turner["status"] == "Game Time Decision"
    assert turner["time_out"] == "unknown"
    assert "subs" not in turner
    assert "ESPN" in data["time_out_source"]


def test_injury_report_points_league(fake_yahoo, monkeypatch):
    from yahoo_fantasy_mcp import server
    from yahoo_fantasy_mcp.parse import parse_league_settings

    from conftest import load

    settings = parse_league_settings(load("league_settings.xml"))
    settings["scoring_type"] = "point"
    monkeypatch.setattr(server, "_settings_cache", {"466.l.12345": settings})
    _, data = call("get_injury_report", {"team_key": "466.l.12345.t.3"})
    (team,) = data["teams"]
    assert team["scoring"] == "points"
    sub = team["injured"][1]["subs"][0]
    assert set(sub) == {"name", "nba_team", "positions", "fantasy_points_per_game", "fantasy_points_per_game_last_7_days"}


def test_injury_report_without_espn(fake_yahoo, monkeypatch):
    from yahoo_fantasy_mcp import injuries

    def down(http=None):
        raise injuries.InjurySourceError("ESPN injury feed unavailable: 503")

    monkeypatch.setattr(injuries, "fetch_feed", down)
    result, data = call("get_injury_report")
    assert not result.is_error
    kawhi = data["teams"][0]["injured"][1]
    assert kawhi["time_out"] == "unknown"
    assert kawhi["subs"]  # subs come from Yahoo, so they still work
    assert "couldn't be reached" in data["time_out_source"]


def test_injury_subs_are_not_repeated(fake_yahoo, monkeypatch):
    """Two injured players at one position get different subs while there are enough to go round."""
    from yahoo_fantasy_mcp import server

    real_roster = server._roster

    def roster_with_two_out(team_key, date):
        roster = real_roster(team_key, date)
        for p in roster["players"]:
            if p["name"] in ("Kawhi Leonard", "Myles Turner"):
                p.update(status="O", positions="SF")
        return roster

    monkeypatch.setattr(server, "_roster", roster_with_two_out)
    monkeypatch.setattr(server, "SUBS_PER_PLAYER", 1)
    _, data = call("get_injury_report")
    subs = [p["subs"] for p in data["teams"][0]["injured"]]
    assert sorted(s[0]["name"] for s in subs) == ["Nikola Jokić", "Tyrese Haliburton"]
    assert sum("position=SF" in p for p in fake_yahoo.paths) == 1  # one search per position


def test_injury_subs_show_last_7_days(fake_yahoo, monkeypatch):
    from yahoo_fantasy_mcp import server

    real = server._player_stats

    def week_without_jokic(league_key, keys, param):
        assert param == "type=average_lastweek"
        return {k: v for k, v in real(league_key, keys, param).items() if v["name"] != "Nikola Jokić"}

    monkeypatch.setattr(server, "_player_stats", week_without_jokic)
    _, data = call("get_injury_report")
    subs = {s["name"]: s for s in data["teams"][0]["injured"][1]["subs"]}
    assert isinstance(subs["Tyrese Haliburton"]["score_last_7_days"], float)
    assert subs["Nikola Jokić"]["last_7_days"] == "no games"
    week_calls = [p for p in fake_yahoo.paths if "player_keys=" in p]
    assert len(week_calls) == 1  # one call for all of a team's subs


class WeeklyLeagueYahoo(FakeYahoo):
    """A weekly-lineup league: only 2026-12-07 (next_lineup_date) is editable."""

    def get(self, path: str) -> dict:
        if "/settings" in path:
            self.paths.append(path)
            return load("league_settings_cats_live.xml")
        if "/roster" in path:
            self.paths.append(path)
            return load("roster_cats_lineup_day.xml" if "date=2026-12-07" in path else "roster_cats_locked.xml")
        return super().get(path)


def test_weekly_league_plans_for_next_lineup_date(fake_yahoo, monkeypatch):
    from yahoo_fantasy_mcp import server

    weekly = WeeklyLeagueYahoo()
    monkeypatch.setattr(server, "_client", weekly)
    args = {"changes": [{"player": "John Collins", "position": "Util"}], "team_key": "478.l.12345.t.8"}

    _, data = call("plan_lineup_change", args)
    assert data["ok"], data["errors"]
    assert data["date"] == "2026-12-07"
    assert data["lineup_changes"] == "weekly"
    assert "roster;date=2026-12-07" in " ".join(weekly.paths)

    _, data = call("plan_lineup_change", {**args, "date": "2026-12-02"})
    assert not data["ok"]
    assert data["errors"] == [
        "This league sets lineups weekly, and 2026-12-02 isn't a lineup-change day. "
        "The next date you can set the lineup for is 2026-12-07; plan for that date."
    ]

from yahoo_fantasy_mcp import subs

CATEGORIES = [
    {"stat_id": "9004003", "abbr": "FGM/A", "display_only": True, "sort_order": "1"},
    {"stat_id": "5", "abbr": "FG%", "display_only": False, "sort_order": "1"},
    {"stat_id": "12", "abbr": "PTS", "display_only": False, "sort_order": "1"},
    {"stat_id": "19", "abbr": "TO", "display_only": False, "sort_order": "0"},
]


def player(key, pts, to, fg, fga, fantasy_points=None):
    return {
        "player_key": key,
        "fantasy_points": fantasy_points,
        "stats": {"12": pts, "19": to, "5": fg, "9004003": f"{fg * fga:.1f}/{fga}"},
    }


def test_points_league_ranks_by_fantasy_points_per_game():
    pool = [player("a", 10, 1, 0.5, 10, 20.0), player("b", 10, 1, 0.5, 10, 27.2), player("c", 10, 1, 0.5, 10, None)]
    assert [p["player_key"] for p in subs.rank(pool, CATEGORIES, points_league=True)] == ["b", "a", "c"]


def test_turnovers_count_against():
    pool = [player("careless", 15, 4, 0.5, 10), player("careful", 15, 1, 0.5, 10)]
    ranked = subs.rank(pool, CATEGORIES, points_league=False)
    assert ranked[0]["player_key"] == "careful"
    assert ranked[0]["score"] > 0 > ranked[1]["score"]


def test_percentages_are_weighted_by_attempts():
    # "rare" shoots far better but on one attempt; "volume" is a bit above average on 15.
    pool = [player("rare", 10, 1, 0.80, 1), player("volume", 10, 1, 0.55, 15), player("bad", 10, 1, 0.40, 10)]
    scores = subs.category_scores(pool, CATEGORIES)
    assert scores["volume"] > scores["rare"]


def test_missing_stats_are_skipped():
    pool = [player("a", 10, 1, 0.5, 10), {"player_key": "empty", "stats": {}}]
    scores = subs.category_scores(pool, CATEGORIES)
    assert scores["empty"] == 0.0


def test_scores_against_a_reference_pool():
    month = [player("a", 10, 1, 0.5, 10), player("b", 20, 1, 0.5, 10)]
    hot_week = [player("a", 30, 1, 0.5, 10)]
    assert subs.category_scores(hot_week, CATEGORIES, month)["a"] > subs.category_scores(month, CATEGORIES)["b"]


def test_played():
    assert subs.played({"stats": {"12": 10}})
    assert not subs.played({"stats": {"12": None, "9004003": "-/-"}})
    assert not subs.played(None)

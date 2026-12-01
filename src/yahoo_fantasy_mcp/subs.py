"""Rank possible pickups by per-game value.

Yahoo can show per-game averages but only ranks players by totals, so a player who
simply played more games ranks higher. These functions re-sort a pool of candidates
(already narrowed by Yahoo's own rank, which keeps out tiny samples) per game:

- points leagues: fantasy points per game.
- category leagues: for each scoring category, how far the player is above or below the
  pool average, in standard deviations (a z-score), added up across categories.
  Categories where lower is better (turnovers) count against. FG% and FT% are weighted
  by attempts per game, so a 60% shooter on one attempt doesn't count like a big man on ten.
"""

from statistics import mean, pstdev

# Percentage stat id -> the display-only "made/attempted" stat id that holds its volume.
VOLUME_STAT = {"5": "9004003", "8": "9007006"}


def _attempts(value) -> float | None:
    try:
        return float(str(value).split("/")[1])
    except (IndexError, ValueError):
        return None


def category_scores(players: list[dict], categories: list[dict]) -> dict[str, float]:
    """Per-game category value for each player_key, relative to the pool."""
    scores = {p["player_key"]: 0.0 for p in players}
    for cat in categories:
        if cat["display_only"]:
            continue
        sid = cat["stat_id"]
        rows = [(p["player_key"], p.get("stats", {}).get(sid), p.get("stats", {})) for p in players]
        rows = [(k, v, s) for k, v, s in rows if isinstance(v, (int, float))]
        if len(rows) < 2:
            continue
        if sid in VOLUME_STAT:
            # Shots above or below the pool's overall rate (total made / total attempted).
            attempts = {k: _attempts(s.get(VOLUME_STAT[sid])) for k, _, s in rows}
            total = sum(a for a in attempts.values() if a)
            if total:
                avg = sum(v * attempts[k] for k, v, _ in rows if attempts[k]) / total
                values = [(k, (v - avg) * (attempts[k] or 0)) for k, v, _ in rows]
            else:  # no volume data: compare plain percentages
                avg = mean(v for _, v, _ in rows)
                values = [(k, v - avg) for k, v, _ in rows]
        else:
            values = [(k, float(v)) for k, v, _ in rows]
        spread = pstdev(v for _, v in values)
        if not spread:
            continue
        centre = mean(v for _, v in values)
        sign = -1 if str(cat.get("sort_order")) == "0" else 1
        for key, value in values:
            scores[key] += sign * (value - centre) / spread
    return scores


def rank(players: list[dict], categories: list[dict], points_league: bool) -> list[dict]:
    """The players sorted best first, per game. Adds 'score' (category leagues only)."""
    if points_league:
        return sorted(players, key=lambda p: p.get("fantasy_points") or 0, reverse=True)
    scores = category_scores(players, categories)
    for p in players:
        p["score"] = round(scores[p["player_key"]], 2)
    return sorted(players, key=lambda p: p["score"], reverse=True)

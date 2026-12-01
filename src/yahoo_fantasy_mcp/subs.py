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


def _weighted_values(rows: list[tuple], sid: str, rate: float | None) -> list[tuple[str, float]]:
    """For FG%/FT%: shots made above or below `rate` (the pool's made/attempted)."""
    out = []
    for key, value, stats in rows:
        attempts = _attempts(stats.get(VOLUME_STAT[sid]))
        if rate is None:
            out.append((key, value))  # no volume data anywhere: plain percentages
        else:
            out.append((key, (value - rate) * (attempts if attempts is not None else 1)))
    return out


def category_scores(
    players: list[dict], categories: list[dict], reference: list[dict] | None = None
) -> dict[str, float]:
    """Per-game category value for each player_key.

    Values are measured against `reference` (default: the players themselves), so last-week
    numbers can be scored on the same scale as the last-month pool.
    """
    scores = {p["player_key"]: 0.0 for p in players}
    for cat in categories:
        if cat["display_only"]:
            continue
        sid = cat["stat_id"]
        rows = _numeric_rows(players, sid)
        ref_rows = _numeric_rows(reference, sid) if reference is not None else rows
        if len(ref_rows) < 2 or not rows:
            continue
        if sid in VOLUME_STAT:
            rate = _pool_rate(ref_rows, sid)
            ref_values = _weighted_values(ref_rows, sid, rate)
            values = _weighted_values(rows, sid, rate)
        else:
            ref_values = [(k, float(v)) for k, v, _ in ref_rows]
            values = [(k, float(v)) for k, v, _ in rows]
        spread = pstdev(v for _, v in ref_values)
        if not spread:
            continue
        centre = mean(v for _, v in ref_values)
        sign = -1 if str(cat.get("sort_order")) == "0" else 1
        for key, value in values:
            scores[key] += sign * (value - centre) / spread
    return scores


def _numeric_rows(players: list[dict], sid: str) -> list[tuple]:
    rows = [(p["player_key"], (p.get("stats") or {}).get(sid), p.get("stats") or {}) for p in players]
    return [(k, v, s) for k, v, s in rows if isinstance(v, (int, float))]


def _pool_rate(rows: list[tuple], sid: str) -> float | None:
    attempts = {k: _attempts(s.get(VOLUME_STAT[sid])) for k, _, s in rows}
    total = sum(a for a in attempts.values() if a)
    if not total:
        return None
    return sum(v * attempts[k] for k, v, _ in rows if attempts[k]) / total


def played(player: dict | None) -> bool:
    """Whether a player has any numeric stats for the period (Yahoo sends '-' for no games)."""
    return bool(player) and any(isinstance(v, (int, float)) for v in (player.get("stats") or {}).values())


def rank(players: list[dict], categories: list[dict], points_league: bool) -> list[dict]:
    """The players sorted best first, per game. Adds 'score' (category leagues only)."""
    if points_league:
        return sorted(players, key=lambda p: p.get("fantasy_points") or 0, reverse=True)
    scores = category_scores(players, categories)
    for p in players:
        p["score"] = round(scores[p["player_key"]], 2)
    return sorted(players, key=lambda p: p["score"], reverse=True)

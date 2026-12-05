"""Schedule and swap math. No ESPN calls, so it's unit tested."""
from collections import Counter, defaultdict

SLOTS = 10  # starting lineup slots per day in this league
RECENT_WEIGHT = 0.6  # roles change fast, so recent form outweighs the season average

# A player in the swap math: (avg fantasy points per game, scoring-period days with a game left).
Line = tuple[float, list[int]]


def counts(player) -> bool:
    """OUT and IR players are skipped. DTD still counts (the output flags it)."""
    return player.injuryStatus != "OUT" and player.lineupSlot != "IR"


def form_avg(player) -> float:
    """60% last-15-days avg + 40% season avg. Season avg alone if no recent games."""
    recent = player.stats.get(f"{player.year}_last_15", {}).get("applied_avg", 0)
    if not recent:
        return round(player.avg_points, 1)
    return round(RECENT_WEIGHT * recent + (1 - RECENT_WEIGHT) * player.avg_points, 1)


def playing_per_day(games_by_player: dict[str, list[int]]) -> Counter:
    return Counter(d for days in games_by_player.values() for d in days)


def effective_games(games_by_player: dict[str, list[int]], slots: int = SLOTS) -> int:
    """Games that can score: each day counts at most `slots` players."""
    return sum(min(n, slots) for n in playing_per_day(games_by_player).values())


def week_points(lines, slots: int = SLOTS) -> float:
    """Expected points left: each day, the `slots` highest-avg players with a game start."""
    by_day = defaultdict(list)
    for avg, days in lines:
        for d in days:
            by_day[d].append(avg)
    return sum(sum(sorted(avgs, reverse=True)[:slots]) for avgs in by_day.values())


def best_swaps(roster: dict[str, Line], drops: list[str], pickups: dict[str, Line], max_adds: int) -> list[dict]:
    """Greedy: make the drop/pickup swap that adds the most expected points, repeat while it still helps.

    Only games on days with an open slot (or beating the day's weakest starter) add value,
    so open slots on light nights rank pickups higher on their own.
    """
    roster, drops, pickups = dict(roster), list(drops), dict(pickups)
    moves = []
    for _ in range(max_adds):
        base = week_points(roster.values())
        best = None
        for d in drops:
            kept = {k: v for k, v in roster.items() if k != d}
            for p, line in pickups.items():
                gain = week_points([*kept.values(), line]) - base
                if best is None or gain > best[0]:
                    best = (gain, d, p, {**kept, p: line})
        if best is None or best[0] <= 0:
            break
        gain, d, p, after = best
        net_games = effective_games({k: v[1] for k, v in after.items()}) - effective_games({k: v[1] for k, v in roster.items()})
        moves.append({"drop": d, "pickup": p, "net_games": net_games, "expected_gain": round(gain, 1)})
        roster = after
        drops.remove(d)
        del pickups[p]
    return moves

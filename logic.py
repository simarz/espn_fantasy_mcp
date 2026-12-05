"""Schedule, lineup and projection math. No ESPN calls, so it's unit tested."""
from collections import Counter, defaultdict
from collections.abc import Collection, Sequence
from math import erf, sqrt
from statistics import stdev

RECENT_WEIGHT = 0.6  # roles change fast, so recent form outweighs the season average
REPLACEMENT_RANK = 10  # wire depth you can count on: the top few free agents get claimed fast
DEFAULT_CV = 0.35  # typical game-to-game spread of NBA fantasy points as a share of avg, for players with few games

# A player in the lineup math: (avg fantasy points per game, scoring-period days with a game left, slots he can fill).
Line = tuple[float, list[int], Collection[str]]


def counts(player) -> bool:
    """OUT and IR players are skipped. DTD still counts (the output flags it)."""
    return player.injuryStatus != "OUT" and player.lineupSlot != "IR"


def form_avg(player) -> float:
    """60% last-15-days avg + 40% season avg. Season avg alone if no recent games."""
    recent = player.stats.get(f"{player.year}_last_15", {}).get("applied_avg", 0)
    if not recent:
        return round(player.avg_points, 1)
    return round(RECENT_WEIGHT * recent + (1 - RECENT_WEIGHT) * player.avg_points, 1)


def long_term(player) -> float:
    """Rest-of-season value: the better of season avg and ESPN's projection (which prices in role and usage),
    so a slump or a ramp-up after injury doesn't make a key player look droppable."""
    return round(max(player.avg_points, player.projected_avg_points or 0), 1)


def replacement_level(free_agents) -> float:
    """Long-term value you can reliably get back off the wire: the REPLACEMENT_RANK-th best available free agent."""
    values = sorted((long_term(p) for p in free_agents), reverse=True)
    return values[min(REPLACEMENT_RANK, len(values)) - 1] if values else 0.0


def keepers(roster, replacement: float, keep=()) -> set[str]:
    """Names never suggested as drops: top 6 by long-term value, anyone above replacement level
    (you couldn't get that value back off the wire), and anyone named in `keep`."""
    top6 = {p.name for p in sorted(roster, key=long_term, reverse=True)[:6]}
    return top6 | {p.name for p in roster if long_term(p) > replacement} | set(keep)


def playing_per_day(games_by_player: dict[str, list[int]]) -> Counter:
    return Counter(d for days in games_by_player.values() for d in days)


def best_lineup(players: list[tuple[float, Collection[str]]], slots: Sequence[str]) -> list[int]:
    """Indices of the players who start: highest avg first, each kept if everyone so far still fits a slot.

    Valid lineups form a matroid, so this greedy is optimal; the fit check is an augmenting path (Kuhn's algorithm).
    """
    owner: dict[int, int] = {}  # slot index -> player index

    def place(i: int, seen: set[int]) -> bool:
        for s, slot in enumerate(slots):
            if slot in players[i][1] and s not in seen:
                seen.add(s)
                if s not in owner or place(owner[s], seen):
                    owner[s] = i
                    return True
        return False

    for i in sorted(range(len(players)), key=lambda i: -players[i][0]):
        place(i, set())
    return sorted(owner.values())


def roster_strength(roster, slots: Sequence[str]) -> float:
    """Points the best healthy lineup scores, by long-term value, on a day everyone plays.

    Says who is strong now, after the trades and injuries that season points lag behind.
    """
    players = [(long_term(p), p.eligibleSlots) for p in roster if counts(p)]
    return round(sum(players[i][0] for i in best_lineup(players, slots)), 1)


def all_play(weekly_scores: dict[str, list[float]]) -> dict[str, tuple[int, int, int]]:
    """(wins, losses, ties) per team if it had played every other team every week.

    A record well above its all-play record is luck with opponents, not strength. Only weeks every team has played count.
    """
    weeks = min(map(len, weekly_scores.values()), default=0)
    out = {}
    for team, scores in weekly_scores.items():
        others = [s for t, s in weekly_scores.items() if t != team]
        pairs = [(scores[w], o[w]) for w in range(weeks) for o in others]
        out[team] = (sum(a > b for a, b in pairs), sum(a < b for a, b in pairs), sum(a == b for a, b in pairs))
    return out


def starts(lines: list[Line], slots: Sequence[str]) -> list[int]:
    """Line index for every game left that starts (one entry per player-game): each day, the best lineup by avg."""
    by_day = defaultdict(list)
    for i, (_, days, _) in enumerate(lines):
        for d in days:
            by_day[d].append(i)
    return [ids[j] for ids in by_day.values() for j in best_lineup([(lines[i][0], lines[i][2]) for i in ids], slots)]


def effective_games(lines, slots: Sequence[str]) -> int:
    """Games that can score: each day, only as many players as fit the starting slots by position."""
    return len(starts(list(lines), slots))


def week_points(lines, slots: Sequence[str]) -> float:
    """Expected points left: each day, the best lineup by avg that fits the starting slots."""
    lines = list(lines)
    return sum(lines[i][0] for i in starts(lines, slots))


def game_sd(log: list[float], avg: float) -> float:
    """Game-to-game std dev of a player's fantasy points: his last 20 games, or DEFAULT_CV x avg with under 5."""
    recent = log[-20:]
    return stdev(recent) if len(recent) >= 5 else DEFAULT_CV * avg


def win_probability(margin: float, variance: float) -> float:
    """P(final margin > 0) for a margin ~ Normal(margin, variance). A week sums many games, so normal is close."""
    if variance <= 0:
        return 0.5 if margin == 0 else float(margin > 0)
    return 0.5 * (1 + erf(margin / sqrt(2 * variance)))


def best_swaps(
    roster: dict[str, Line], drops: list[str], pickups: dict[str, Line], max_adds: int, slots: Sequence[str]
) -> list[dict]:
    """Greedy: make the drop/pickup swap that adds the most expected points, repeat while it still helps.

    Only games on days with an open slot the pickup can fill (or beating that day's weakest starter) add value,
    so open slots on light nights rank pickups higher on their own.
    """
    roster, drops, pickups = dict(roster), list(drops), dict(pickups)
    moves = []
    for _ in range(max_adds):
        base = week_points(roster.values(), slots)
        best = None
        for d in drops:
            kept = {k: v for k, v in roster.items() if k != d}
            for p, line in pickups.items():
                gain = week_points([*kept.values(), line], slots) - base
                if best is None or gain > best[0]:
                    best = (gain, d, p, {**kept, p: line})
        if best is None or best[0] <= 0:
            break
        gain, d, p, after = best
        net_games = effective_games(after.values(), slots) - effective_games(roster.values(), slots)
        moves.append({"drop": d, "pickup": p, "net_games": net_games, "expected_gain": round(gain, 1)})
        roster = after
        drops.remove(d)
        del pickups[p]
    return moves

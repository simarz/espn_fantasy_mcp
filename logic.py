"""Schedule math. No ESPN calls, so it's unit tested."""
from collections import Counter

SLOTS = 10  # starting lineup slots per day in this league


def counts(player) -> bool:
    """OUT and IR players are skipped. DTD still counts (the output flags it)."""
    return player.injuryStatus != "OUT" and player.lineupSlot != "IR"


def playing_per_day(games_by_player: dict[str, list[int]]) -> Counter:
    return Counter(d for days in games_by_player.values() for d in days)


def effective_games(games_by_player: dict[str, list[int]], slots: int = SLOTS) -> int:
    """Games that can score: each day counts at most `slots` players."""
    return sum(min(n, slots) for n in playing_per_day(games_by_player).values())

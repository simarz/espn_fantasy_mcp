"""MCP tool definitions. All ESPN access stays in league.py, schedule math in logic.py."""
from typing import Literal

from mcp.server.fastmcp import FastMCP

from league import day_label, days_left, load_league, my_matchup, my_team, nba_games
from logic import counts, effective_games, playing_per_day

mcp = FastMCP("espn-fantasy")


def _player(p) -> dict:
    return {
        "name": p.name,
        "team": p.proTeam,
        "position": p.position,
        "slot": p.lineupSlot,
        "injury": p.injuryStatus,
        "avg": round(p.avg_points, 1),
    }


def _by_avg(roster) -> list:
    return sorted(roster, key=lambda p: p.avg_points, reverse=True)


def _games(p, days: list[int]) -> list[int]:
    return [d for d in days if str(d) in p.schedule]


def _opponent(league, me):
    m = my_matchup(league, me)
    if m is None:
        raise ValueError("No opponent this week (bye or off-season).")
    return m[1]


@mcp.tool()
def get_my_roster() -> list[dict]:
    """My roster: NBA team, position, lineup slot, injury status, season avg fantasy points. Sorted by avg."""
    return [_player(p) for p in _by_avg(my_team(load_league()).roster)]


@mcp.tool()
def get_matchup() -> dict:
    """This week's matchup: opponent, both current scores, days left (including today), opponent roster."""
    league = load_league()
    me = my_team(league)
    m = my_matchup(league, me)
    if m is None:
        return {"note": "No matchup this period (bye or off-season)."}
    box, opp = m
    home = box.home_team is me
    return {
        "my_team": me.team_name,
        "my_score": box.home_score if home else box.away_score,
        "opponent": opp.team_name,
        "opponent_score": box.away_score if home else box.home_score,
        "days_left": len(days_left(league)),
        "opponent_roster": [_player(p) for p in _by_avg(opp.roster)],
    }


@mcp.tool()
def get_week_schedule(team: Literal["mine", "opponent"] = "mine", players: list[str] | None = None) -> dict:
    """Games left this matchup week, today included.

    Per player: games left and on which days; `counts` is false for OUT or IR players.
    Per day: total NBA games, so light nights stand out.
    Pass `players` (exact full names, any player incl. free agents) to check them instead of a roster.
    """
    league = load_league()
    days = days_left(league)
    labels = {d: day_label(league, d) for d in days}
    missing = []
    if players:
        found = [league.player_info(name=n) for n in players]
        missing = [n for n, p in zip(players, found) if p is None]
        roster = [p for p in found if p]
    else:
        me = my_team(league)
        roster = me.roster if team == "mine" else _opponent(league, me).roster
    result = {
        "days": [{"date": labels[d], "nba_games": nba_games(league, d)} for d in days],
        "players": [
            {**_player(p), "counts": counts(p), "games_left": len(g), "game_days": [labels[d] for d in g]}
            for p in _by_avg(roster)
            for g in [_games(p, days)]
        ],
    }
    if missing:
        result["not_found"] = missing
    return result


@mcp.tool()
def compare_games_left() -> dict:
    """My effective games left vs my opponent's after the 10-starter cap each day, plus the gap.

    OUT and IR players don't count; DTD players do. `by_day` shows raw players with a game,
    so days under 10 are open slots to stream into.
    """
    league = load_league()
    me = my_team(league)
    opp = _opponent(league, me)
    days = days_left(league)
    mine = {p.name: _games(p, days) for p in me.roster if counts(p)}
    theirs = {p.name: _games(p, days) for p in opp.roster if counts(p)}
    my_day, their_day = playing_per_day(mine), playing_per_day(theirs)
    my_eff, their_eff = effective_games(mine), effective_games(theirs)
    return {
        "my_effective_games": my_eff,
        "opponent_effective_games": their_eff,
        "gap": my_eff - their_eff,
        "by_day": [
            {"date": day_label(league, d), "mine": my_day[d], "opponent": their_day[d], "nba_games": nba_games(league, d)}
            for d in days
        ],
    }


if __name__ == "__main__":
    mcp.run()

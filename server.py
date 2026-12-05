"""MCP tool definitions. All ESPN access stays in league.py."""
from mcp.server.fastmcp import FastMCP

from league import load_league, my_team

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


@mcp.tool()
def get_my_roster() -> list[dict]:
    """My roster: NBA team, position, lineup slot, injury status, season avg fantasy points. Sorted by avg."""
    team = my_team(load_league())
    return [_player(p) for p in sorted(team.roster, key=lambda p: p.avg_points, reverse=True)]


@mcp.tool()
def get_matchup() -> dict:
    """This week's matchup: opponent, both current scores, days left (including today), opponent roster."""
    league = load_league()
    me = my_team(league)
    box = next((b for b in league.box_scores() if me in (b.home_team, b.away_team)), None)
    if box is None:
        return {"note": "No matchup this period (bye or off-season)."}
    home = box.home_team is me
    opp = box.away_team if home else box.home_team
    # matchup_ids only lists days already scored, so take the week's first day and assume 7 days.
    # shortcut: wrong for ESPN's stretched weeks (All-Star break, playoffs); upgrade when milestone 3 needs exact week ends.
    today = league.scoringPeriodId
    start = min((int(d) for d in league.matchup_ids.get(league.currentMatchupPeriod, [])), default=today)
    return {
        "my_team": me.team_name,
        "my_score": box.home_score if home else box.away_score,
        "opponent": opp.team_name,
        "opponent_score": box.away_score if home else box.home_score,
        "days_left": start + 7 - today,
        "opponent_roster": [_player(p) for p in sorted(opp.roster, key=lambda p: p.avg_points, reverse=True)],
    }


if __name__ == "__main__":
    mcp.run()

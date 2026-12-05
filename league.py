"""All ESPN access lives here."""
import json
import os
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv
from espn_api.basketball import League
from espn_api.requests.espn_requests import ESPNAccessDenied

load_dotenv()


def load_league() -> League:
    try:
        return League(
            league_id=int(os.environ["LEAGUE_ID"]),
            year=int(os.environ["YEAR"]),
            espn_s2=os.environ["ESPN_S2"],
            swid=os.environ["SWID"],
        )
    except ESPNAccessDenied as e:
        raise RuntimeError("ESPN denied access: re-copy espn_s2 and SWID cookies into .env") from e


def my_team(league: League):
    team_id = int(os.environ["TEAM_ID"])
    return next(t for t in league.teams if t.team_id == team_id)


def my_matchup(league: League, me):
    """(box score, opponent team) for the current matchup week, or None on a bye."""
    box = next((b for b in league.box_scores() if me in (b.home_team, b.away_team)), None)
    if box is None:
        return None
    return box, (box.away_team if box.home_team is me else box.home_team)


def _in_matchup(league: League, day: int, matchup_period: int) -> bool:
    filters = {"schedule": {"filterMatchupPeriodIds": {"value": [matchup_period]}}}
    data = league.espn_request.league_get(
        params={"view": ["mMatchupScore"], "scoringPeriodId": day},
        headers={"x-fantasy-filter": json.dumps(filters)},
    )
    # ESPN only attaches a day's rosters to the matchup whose week contains that day.
    return any("rosterForCurrentScoringPeriod" in m.get("home", {}) for m in data["schedule"])


def days_left(league: League) -> list[int]:
    """Scoring periods (one per day) from today through the last day of the current matchup week."""
    days = [league.scoringPeriodId]
    while days[-1] < league.finalScoringPeriod and _in_matchup(league, days[-1] + 1, league.currentMatchupPeriod):
        days.append(days[-1] + 1)
    return days


def nba_games(league: League, day: int) -> int:
    return sum(bool(games.get(str(day))) for games in league.pro_schedule.values()) // 2


def day_label(league: League, day: int) -> str:
    for games in league.pro_schedule.values():
        if games.get(str(day)):
            # UTC minus 6h puts every NBA tip-off (noon to 10:30pm ET) on its Eastern calendar date.
            tip = datetime.fromtimestamp(games[str(day)][0]["date"] / 1000, timezone.utc) - timedelta(hours=6)
            return tip.strftime("%a %b %d")
    return f"day {day}"


if __name__ == "__main__":
    team = my_team(load_league())
    print(team.team_name)
    for p in sorted(team.roster, key=lambda p: p.avg_points, reverse=True):
        print(f"{p.name:<26} {p.proTeam:<5} {p.lineupSlot:<5} {p.avg_points:>6.1f}  {p.injuryStatus}")

"""All ESPN access lives here."""
import os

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


if __name__ == "__main__":
    team = my_team(load_league())
    print(team.team_name)
    for p in sorted(team.roster, key=lambda p: p.avg_points, reverse=True):
        print(f"{p.name:<26} {p.proTeam:<5} {p.lineupSlot:<5} {p.avg_points:>6.1f}  {p.injuryStatus}")

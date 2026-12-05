"""All ESPN access lives here."""
import functools
import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv
from espn_api.basketball import League
from espn_api.basketball.constant import POSITION_MAP
from espn_api.basketball.player import Player
from espn_api.requests.espn_requests import ESPNAccessDenied

load_dotenv()

CACHE_SECONDS = 600


def cached(seconds: float = CACHE_SECONDS):
    """Remember results per arguments for `seconds`, so a burst of questions doesn't hammer ESPN.

    Results from a cached League are keyed on that League object, so they expire with it.
    """
    def wrap(fn):
        store, lock = {}, threading.Lock()

        @functools.wraps(fn)
        def inner(*args, **kwargs):
            key = (args, tuple(sorted(kwargs.items())))
            with lock:  # also stops two calls fetching the same thing at once
                now = time.monotonic()
                for k in [k for k, (t, _) in store.items() if now - t >= seconds]:
                    del store[k]  # drop expired entries so old League objects can be freed
                if key not in store:
                    store[key] = (now, fn(*args, **kwargs))
                return store[key][1]

        return inner
    return wrap


@cached()
def load_league() -> League:
    league_id = setting("LEAGUE_ID")
    if not league_id or not league_id.isdigit():
        raise RuntimeError("Set your ESPN League ID (the number after leagueId= in your league's URL).")
    try:
        league = League(
            league_id=int(league_id),
            year=int(setting("YEAR") or season_year(datetime.now())),
            espn_s2=setting("ESPN_S2"),
            swid=setting("SWID"),
        )
    except ESPNAccessDenied as e:
        raise RuntimeError(
            "ESPN denied access. Private leagues need espn_s2 and SWID; re-copy both cookies from a logged-in "
            "fantasy.espn.com session into the extension settings (or .env)."
        ) from e
    if "POINTS" not in (league.settings.scoring_type or ""):
        raise RuntimeError(f"Only points leagues are supported; this league scores {league.settings.scoring_type}.")
    return league


def setting(name: str) -> str | None:
    """An env setting, or None if unset, blank, or an unfilled ${user_config.*} placeholder from the extension."""
    value = (os.environ.get(name) or "").strip()
    return None if not value or value.startswith("${") else value


def season_year(now: datetime) -> int:
    """ESPN names a season by the year it ends (2026-27 = 2027); the next season opens on ESPN around June."""
    return now.year + 1 if now.month >= 7 else now.year


def my_team(league: League):
    """TEAM_ID if set, otherwise the team owned by the SWID cookie's account."""
    team_id, swid = setting("TEAM_ID"), (setting("SWID") or "").upper()
    for t in league.teams:
        if (team_id and str(t.team_id) == team_id) or (
            not team_id and swid and swid in (o.get("id", "").upper() for o in t.owners)
        ):
            return t
    raise RuntimeError("Couldn't find your team. Set Team ID (the number after teamId= in your team's URL).")


@cached()
def slot_counts(league: League) -> dict[str, int]:
    """Roster slots the league uses, in ESPN's order, e.g. {'PG': 1, ..., 'UT': 3, 'BE': 3, 'IR': 1}."""
    data = league.espn_request.league_get(params={"view": ["mSettings"]})
    counts = data["settings"]["rosterSettings"]["lineupSlotCounts"]
    return {POSITION_MAP[int(slot)]: n for slot, n in sorted(counts.items(), key=lambda kv: int(kv[0])) if n}


def starter_slots(league: League) -> tuple[str, ...]:
    """Starting lineup slots by position, e.g. ('PG', 'SG', ..., 'UT', 'UT'): every slot except bench and IR."""
    return tuple(pos for pos, n in slot_counts(league).items() if pos not in ("BE", "IR") for _ in range(n))


def ir_open(league: League, team) -> int:
    return max(slot_counts(league).get("IR", 0) - sum(p.lineupSlot == "IR" for p in team.roster), 0)


@cached()
def game_logs(league: League, ids: tuple[int, ...]) -> dict[int, list[float]]:
    """Fantasy points in each game played this season per player id, oldest first. One ESPN call for all of them.

    ESPN lists every team game; ones the player sat out have no minutes and are skipped.
    """
    if not ids:
        return {}
    found = league.player_info(playerId=list(ids))
    found = found if isinstance(found, list) else [found] if found else []
    return {
        p.playerId: [
            s["applied_total"] for k in sorted((k for k in p.stats if k.isdigit()), key=int)
            for s in [p.stats[k]] if (s.get("total") or {}).get("MIN")
        ]
        for p in found
    }


@cached()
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


@cached()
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


@cached()
def free_agents(league: League, position: str | None = None, size: int = 200) -> list[Player]:
    """Free agents and waiver players, most rostered first.

    espn_api's own free_agents() drops schedules, % rostered and waiver status, so this fetches them itself.
    """
    filters = {"players": {
        "filterStatus": {"value": ["FREEAGENT", "WAIVERS"]},
        "filterSlotIds": {"value": [POSITION_MAP[position]] if position else []},
        "limit": size,
        "sortPercOwned": {"sortPriority": 1, "sortAsc": False},
    }}
    data = league.espn_request.league_get(
        params={"view": "kona_player_info", "scoringPeriodId": league.scoringPeriodId},
        headers={"x-fantasy-filter": json.dumps(filters)},
    )
    players = []
    for raw in data["players"]:
        p = Player(raw, league.year, league.pro_schedule)
        p.rostered_pct = round(raw["player"].get("ownership", {}).get("percentOwned", 0), 1)
        p.on_waivers = raw.get("status") == "WAIVERS"
        players.append(p)
    return players


@cached()
def adds_left(league: League, me, week_end: int) -> int | None:
    """Adds left this matchup week, or None if the league has no weekly limit."""
    data = league.espn_request.league_get(params={"view": ["mSettings", "mTeam"]})
    acq = data["settings"]["acquisitionSettings"]
    limit = acq.get("matchupAcquisitionLimit", -1)
    if limit is None or limit < 0:
        return None
    if acq.get("matchupLimitPerScoringPeriod"):
        # The limit is per day of the matchup week: 1 x 7 days = 7 adds.
        start = min((int(d) for d in league.matchup_ids.get(league.currentMatchupPeriod, [])), default=league.scoringPeriodId)
        limit *= week_end - start + 1
    counter = next(t for t in data["teams"] if t["id"] == me.team_id)["transactionCounter"]
    used = counter.get("matchupAcquisitionTotals", {}).get(str(league.currentMatchupPeriod), 0)
    return max(int(limit - used), 0)


if __name__ == "__main__":
    team = my_team(load_league())
    print(team.team_name)
    for p in sorted(team.roster, key=lambda p: p.avg_points, reverse=True):
        print(f"{p.name:<26} {p.proTeam:<5} {p.lineupSlot:<5} {p.avg_points:>6.1f}  {p.injuryStatus}")

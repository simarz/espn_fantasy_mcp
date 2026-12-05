"""MCP tool definitions. All ESPN access stays in league.py, schedule math in logic.py."""
import base64
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Literal

import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import Icon
from starlette.requests import Request
from starlette.responses import Response

from league import (
    adds_left, day_label, days_left, free_agents, game_logs, ir_open, load_league, my_matchup, my_team, nba_games,
    slot_counts, starter_slots,
)
from logic import (
    all_play, best_swaps, counts, effective_games, form_avg, game_sd, keepers, long_term, playing_per_day, replacement_level,
    roster_strength, starts, win_probability,
)

Position = Literal["PG", "SG", "SF", "PF", "C", "G", "F"]

ICON = Path(__file__).parent / "icon.png"
mcp = FastMCP("espn-fantasy", icons=[Icon(
    src="data:image/png;base64," + base64.b64encode(ICON.read_bytes()).decode(), mimeType="image/png", sizes=["512x512"],
)])


@mcp.custom_route("/favicon.ico", methods=["GET"])
async def favicon(request: Request) -> Response:
    """Public on purpose (it's just the logo): clients that show a connector's site icon look here."""
    return Response(ICON.read_bytes(), media_type="image/png")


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


def _games_ahead(p, days: list[int]) -> list[int]:
    """Games left that haven't tipped off (today's live or finished games are already in the score)."""
    now = datetime.now()  # naive local time, same as espn_api's schedule dates
    return [d for d in _games(p, days) if p.schedule[str(d)]["date"] > now]


def _scoreboard(league, me):
    """(opponent, my score, opponent score) for this matchup week."""
    m = my_matchup(league, me)
    if m is None:
        raise ValueError("No opponent this week (bye or off-season).")
    box, opp = m
    home = box.home_team is me
    return opp, (box.home_score if home else box.away_score), (box.away_score if home else box.home_score)


def _project(players, days: list[int], slots, logs: dict) -> tuple[float, float]:
    """(expected points left, variance): the best lineup by form_avg starts each day; spread from each game log."""
    players = [p for p in players if counts(p)]
    lines = [(form_avg(p), _games_ahead(p, days), p.eligibleSlots) for p in players]
    started = starts(lines, slots)
    mean = sum(lines[i][0] for i in started)
    var = sum(game_sd(logs.get(players[i].playerId, []), players[i].avg_points) ** 2 for i in started)
    return mean, var


def _logs(league, *teams) -> dict:
    return game_logs(league, tuple(sorted(p.playerId for t in teams for p in t)))


def _b2b(p, game_days: list[int]) -> list[int]:
    """Days that are the second night of a back-to-back (stars often rest)."""
    return [d for d in game_days if str(d - 1) in p.schedule]


def _opponent(league, me):
    m = my_matchup(league, me)
    if m is None:
        raise ValueError("No opponent this week (bye or off-season).")
    return m[1]


@mcp.tool()
def get_my_roster() -> dict:
    """My roster: NBA team, position, lineup slot, injury status, season avg fantasy points, sorted by avg.

    `slots` is the league's roster slots by position (BE = bench, IR = injured reserve); `ir_open` is how many
    IR slots I have free.
    """
    league = load_league()
    me = my_team(league)
    return {"slots": slot_counts(league), "ir_open": ir_open(league, me), "players": [_player(p) for p in _by_avg(me.roster)]}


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


def _results(team) -> list[dict]:
    """Every matchup on the team's schedule in order; result is W, L, T, or None until decided."""
    out = []
    for m in team.schedule:
        home = m.home_team is team
        out.append({
            "opponent": (m.away_team if home else m.home_team).team_name,
            "score": m.home_final_score if home else m.away_final_score,
            "opponent_score": m.away_final_score if home else m.home_final_score,
            "result": {"HOME": "W" if home else "L", "AWAY": "L" if home else "W", "TIE": "T"}.get(m.winner),
        })
    return out


def _record(t) -> str:
    return f"{t.wins}-{t.losses}-{t.ties}"


@mcp.tool()
def get_standings() -> dict:
    """League standings, playoff format and season so far, for season recaps and championship or playoff predictions.

    Per team: seed, record, points for/against, avg points per decided week, W/L/T string and weekly scores in
    order (trend), all_play record (W-L-T had it played every team every week: a record well above it is luck),
    roster_strength (points the best healthy lineup scores by long-term value on a day everyone plays: who is
    strong now, after trades and injuries that past scores lag) and remaining regular-season opponents (the first
    is this week). Use get_team for a contender's roster and injuries. To predict a champion, weigh avg_per_week,
    all_play and roster_strength, and who has an easy finish to climb into the top `playoff_teams` seeds.
    """
    league = load_league()
    me = my_team(league)
    slots = starter_slots(league)
    s = league.settings
    # Keyed by team id: two teams can share a name.
    results = {t.team_id: _results(t)[:s.reg_season_count] for t in league.teams}
    decided = {i: [r for r in rs if r["result"]] for i, rs in results.items()}
    ap = all_play({i: [r["score"] for r in rs] for i, rs in decided.items()})
    weeks = s._raw_schedule_settings.get("matchupPeriods", {})  # every matchup week, playoffs included
    return {
        "league": s.name,
        "current_week": league.currentMatchupPeriod,
        "playoff_format": {
            "teams": s.playoff_team_count,
            "regular_season_ends_after_week": s.reg_season_count,
            "playoff_weeks": f"{s.reg_season_count + 1}-{len(weeks)}" if len(weeks) > s.reg_season_count else None,
            "weeks_per_round": s.playoff_matchup_period_length,
            "seeding_tiebreaker": s.playoff_seed_tie_rule,
            "reseed_each_round": s._raw_schedule_settings.get("playoffReseed"),
            "median_scoring": s.median_scoring,  # an extra W/L each week for beating the league median
        },
        "standings": [
            {
                "seed": t.standing, "team": t.team_name, "mine": t is me, "record": _record(t),
                "points_for": t.points_for, "points_against": t.points_against,
                "avg_per_week": round(t.points_for / len(d), 1) if d else 0,
                "results": "".join(r["result"] for r in d),
                "weekly_scores": [r["score"] for r in d],
                "all_play": "-".join(map(str, ap[t.team_id])),
                "roster_strength": roster_strength(t.roster, slots),
                "remaining": [r["opponent"] for r in results[t.team_id] if not r["result"]],
            }
            for t in league.standings() for d in [decided[t.team_id]]
        ],
        "my_results": decided[me.team_id],
    }


@mcp.tool()
def get_team(name: str) -> dict:
    """Any team in the league: record, seed, roster_strength (as in get_standings) and roster with injury status,
    season avg, form_avg (60% last 15 days + 40% season) and long_term value. `name` is the team name."""
    league = load_league()
    t = next((t for t in league.teams if t.team_name.strip().lower() == name.strip().lower()), None)
    if t is None:
        raise ValueError(f"No team named {name!r}. Teams: {', '.join(t.team_name.strip() for t in league.teams)}")
    return {
        "team": t.team_name, "seed": t.standing, "record": _record(t),
        "roster_strength": roster_strength(t.roster, starter_slots(league)),
        "roster": [{**_player(p), "form_avg": form_avg(p), "long_term": long_term(p)} for p in _by_avg(t.roster)],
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
            {**_player(p), "counts": counts(p), "games_left": len(g), "game_days": [labels[d] for d in g],
             "b2b_second_nights": [labels[d] for d in _b2b(p, g)]}
            for p in _by_avg(roster)
            for g in [_games(p, days)]
        ],
    }
    if missing:
        result["not_found"] = missing
    return result


@mcp.tool()
def compare_games_left() -> dict:
    """My effective games left vs my opponent's after the daily starter cap, plus the gap.

    Effective games fill the league's starting slots by position (`starter_slots`), so three centers can't all
    start in a lineup with one C slot. OUT and IR players don't count; DTD players do. `by_day` shows raw players
    with a game, so days with fewer than len(starter_slots) are open slots to stream into.
    """
    league = load_league()
    me = my_team(league)
    opp = _opponent(league, me)
    days = days_left(league)
    slots = starter_slots(league)
    lines = lambda team: [(p.avg_points, _games(p, days), p.eligibleSlots) for p in team.roster if counts(p)]
    per_day = lambda team: playing_per_day({p.name: _games(p, days) for p in team.roster if counts(p)})
    my_day, their_day = per_day(me), per_day(opp)
    my_eff, their_eff = effective_games(lines(me), slots), effective_games(lines(opp), slots)
    return {
        "starter_slots": list(slots),
        "my_effective_games": my_eff,
        "opponent_effective_games": their_eff,
        "gap": my_eff - their_eff,
        "by_day": [
            {"date": day_label(league, d), "mine": my_day[d], "opponent": their_day[d], "nba_games": nba_games(league, d)}
            for d in days
        ],
    }


@mcp.tool()
def search_free_agents(
    position: Position | None = None, min_avg: float = 0, min_games_left: int = 0, limit: int = 25
) -> list[dict]:
    """Free agents (and waiver players) sorted by season avg fantasy points.

    Each has games left this week and on which days, injury status, % rostered, form_avg
    (60% last 15 days + 40% season) and on_waivers (can't be added until waivers clear).
    """
    league = load_league()
    days = days_left(league)
    labels = {d: day_label(league, d) for d in days}
    out = []
    for p in _by_avg(free_agents(league, position)):
        g = _games(p, days)
        if p.avg_points >= min_avg and len(g) >= min_games_left:
            out.append({
                "name": p.name, "team": p.proTeam, "position": p.position, "injury": p.injuryStatus,
                "avg": round(p.avg_points, 1), "form_avg": form_avg(p), "rostered_pct": p.rostered_pct,
                "on_waivers": p.on_waivers, "games_left": len(g), "game_days": [labels[d] for d in g],
            })
    return out[:limit]


@mcp.tool()
def get_player(name: str) -> dict:
    """One player (any team or free agent): last 10 games (FPTS, minutes), injury news, games left this week.

    `name` must be the exact full name as ESPN spells it.
    """
    league = load_league()
    p = league.player_info(name=name, include_news=True)
    if p is None:
        raise ValueError(f"No player named {name!r}. Use the exact full name as ESPN spells it.")
    days = days_left(league)
    g = _games(p, days)
    log = sorted((int(k), v) for k, v in p.stats.items() if k.isdigit())[-10:]
    return {
        **_player(p),
        "form_avg": form_avg(p),
        "expected_return": str(p.expected_return_date) if p.expected_return_date else None,
        "news": [n["headline"] for n in p.news[:3]],
        "last_10_games": [
            {"date": day_label(league, d), "opp": s["team"], "fpts": s["applied_total"], "min": (s.get("total") or {}).get("MIN")}
            for d, s in reversed(log)
        ],
        "games_left": [
            {"date": day_label(league, d), "opp": p.schedule[str(d)]["team"], "b2b_second_night": d in _b2b(p, g)}
            for d in g
        ],
    }


@mcp.tool()
def predict_matchup() -> dict:
    """Projected final scores and my win probability for this matchup.

    Projection: current score + form_avg for every game left that hasn't tipped off, starting the best lineup
    each day that fits the league's slots by position. Win probability uses each starter's game-to-game spread
    (last 20 games played). Assumes both teams set their best lineup daily; OUT and IR players don't play, DTD do.
    """
    league = load_league()
    me = my_team(league)
    opp, my_score, opp_score = _scoreboard(league, me)
    days, slots = days_left(league), starter_slots(league)
    logs = _logs(league, me.roster, opp.roster)
    my_left, my_var = _project(me.roster, days, slots, logs)
    opp_left, opp_var = _project(opp.roster, days, slots, logs)
    return {
        "my_team": me.team_name,
        "opponent": opp.team_name,
        "my_score": my_score,
        "opponent_score": opp_score,
        "my_points_left": round(my_left, 1),
        "opponent_points_left": round(opp_left, 1),
        "my_projected_final": round(my_score + my_left, 1),
        "opponent_projected_final": round(opp_score + opp_left, 1),
        "win_probability": round(win_probability(my_score + my_left - opp_score - opp_left, my_var + opp_var), 2),
        "days_left": len(days),
    }


@mcp.tool()
def suggest_streams(max_adds: int | None = None, keep: list[str] | None = None) -> dict:
    """Ranked drop/pickup moves for the rest of this matchup week, best first, applied in order.

    Expected gain counts only games not yet tipped off that would start: each day the best lineup by form_avg
    that fits the league's slots by position, so open slots a pickup can fill matter. `win_probability_after`
    is my win chance after that move and all moves before it (null on a bye).
    Guardrails: never drops a keeper (`protected`): my top 6 by long-term value (the better of season avg and
    ESPN's projection, which prices in role and usage), anyone above `replacement_level` (the long-term value of
    the 10th-best available free agent), and names in `keep` (exact names; pass players the user wants to hold, e.g. returning from injury).
    OUT players are IR candidates, not drops, but only `ir_open` of them fit on IR; with IR full, moving one there
    means activating whoever holds the slot. Waiver players are skipped (they won't clear in time).
    Uses at most max_adds or the adds left this week.
    """
    league = load_league()
    me = my_team(league)
    days = days_left(league)
    slots = starter_slots(league)
    labels = {d: day_label(league, d) for d in days}
    left = adds_left(league, me, days[-1])
    fas = {p.name: p for p in free_agents(league) if counts(p) and not p.on_waivers}
    replacement = replacement_level(fas.values())
    protected = keepers(me.roster, replacement, keep or ())
    active = [p for p in me.roster if counts(p)]
    roster = {p.name: (form_avg(p), _games_ahead(p, days), p.eligibleSlots) for p in active}
    drops = [p.name for p in active if p.name not in protected]
    by_name = {p.name: p for p in active}
    pickups = {n: (form_avg(p), g, p.eligibleSlots) for n, p in fas.items() for g in [_games_ahead(p, days)] if g}
    budget = min((n for n in (max_adds, left) if n is not None), default=len(drops))  # left None = no weekly limit
    moves = best_swaps(roster, drops, pickups, budget, slots)

    win_after = lambda team: None
    if moves and my_matchup(league, me):
        opp, my_score, opp_score = _scoreboard(league, me)
        logs = _logs(league, me.roster, opp.roster, [fas[m["pickup"]] for m in moves])
        opp_left, opp_var = _project(opp.roster, days, slots, logs)

        def win_after(team):
            mine, var = _project(team, days, slots, logs)
            return round(win_probability(my_score + mine - opp_score - opp_left, var + opp_var), 2)

    team = list(me.roster)
    for m in moves:
        p = fas[m["pickup"]]
        g = pickups[m["pickup"]][1]
        team = [q for q in team if q.name != m["drop"]] + [p]
        d = by_name[m["drop"]]
        m |= {"drop_season_avg": round(d.avg_points, 1), "drop_long_term": long_term(d),
              "pickup_form_avg": form_avg(p), "pickup_long_term": long_term(p), "pickup_days": [labels[d] for d in g],
              "pickup_b2b_second_nights": [labels[d] for d in _b2b(p, g)], "win_probability_after": win_after(team)}
    return {
        "adds_left": left,
        "moves": moves,
        "ir_candidates": [p.name for p in me.roster if p.injuryStatus == "OUT" and p.lineupSlot != "IR"],
        "ir_open": ir_open(league, me),
        "protected": sorted(protected),
        "replacement_level": replacement,
    }


@mcp.tool()
def week_outlook(keep: list[str] | None = None) -> dict:
    """Matchup preview for planning the week: best at the start of a matchup week, works any day.

    Combines predict_matchup, compare_games_left and suggest_streams (each move shows my win probability after it),
    plus `light_week`: my non-keepers with 1 or fewer games left, the usual drops for someone with more games.
    `keep` works as in suggest_streams. Summarize: likely result, where the games gap comes from, and the moves
    worth making.
    """
    league = load_league()
    me = my_team(league)
    days = days_left(league)
    streams = suggest_streams(keep=keep)
    protected = set(streams["protected"])
    return {
        "prediction": predict_matchup(),
        "games": compare_games_left(),
        "streams": streams,
        "light_week": [
            {"name": p.name, "season_avg": round(p.avg_points, 1), "form_avg": form_avg(p), "long_term": long_term(p),
             "games_left": len(g)}
            for p in _by_avg(me.roster) if counts(p) and p.name not in protected
            for g in [_games_ahead(p, days)] if len(g) <= 1
        ],
    }


def serve_http(port: int, secret: str) -> None:
    """Hosted mode: streamable HTTP at /mcp/<secret>. The unguessable path is what keeps strangers out."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,}", secret):
        raise SystemExit("MCP_SECRET must be 32+ URL-safe characters (python -c \"import secrets; print(secrets.token_urlsafe(48))\").")
    mcp.settings.streamable_http_path = f"/mcp/{secret}"
    mcp.settings.stateless_http = True  # survives restarts and free-tier sleep without stale sessions
    # Host-header checks only guard localhost servers; this one is public and gated by the secret path.
    mcp.settings.transport_security = TransportSecuritySettings(enable_dns_rebinding_protection=False)
    # access_log off: it would write the secret path into the host's logs.
    uvicorn.run(mcp.streamable_http_app(), host="0.0.0.0", port=port, access_log=False)


if __name__ == "__main__":
    if os.environ.get("MCP_TRANSPORT") == "http":  # opt-in, so a stray PORT on a user's machine can't flip modes
        serve_http(int(os.environ.get("PORT", "8000")), os.environ.get("MCP_SECRET", ""))
    else:
        mcp.run()  # stdio for Claude Code / Claude Desktop

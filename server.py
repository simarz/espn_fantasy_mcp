"""MCP tool definitions. All ESPN access stays in league.py, schedule math in logic.py."""
import os
import re
from typing import Literal

import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from league import (
    adds_left, day_label, days_left, free_agents, load_league, my_matchup, my_team, nba_games, starter_slots,
)
from logic import best_swaps, counts, effective_games, form_avg, playing_per_day

Position = Literal["PG", "SG", "SF", "PF", "C", "G", "F"]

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


def _b2b(p, game_days: list[int]) -> list[int]:
    """Days that are the second night of a back-to-back (stars often rest)."""
    return [d for d in game_days if str(d - 1) in p.schedule]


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
    """My effective games left vs my opponent's after the daily starter cap
    (the league's starting lineup slots), plus the gap.

    OUT and IR players don't count; DTD players do. `by_day` shows raw players with a game,
    so days under `starter_slots` are open slots to stream into.
    """
    league = load_league()
    me = my_team(league)
    opp = _opponent(league, me)
    days = days_left(league)
    mine = {p.name: _games(p, days) for p in me.roster if counts(p)}
    theirs = {p.name: _games(p, days) for p in opp.roster if counts(p)}
    my_day, their_day = playing_per_day(mine), playing_per_day(theirs)
    slots = starter_slots(league)
    my_eff, their_eff = effective_games(mine, slots), effective_games(theirs, slots)
    return {
        "starter_slots": slots,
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
def suggest_streams(max_adds: int | None = None) -> dict:
    """Ranked drop/pickup moves for the rest of this matchup week, best first, applied in order.

    Expected gain counts only games that would start (starter slots per day, best form_avg first), so open slots matter.
    It covers this week only: weigh drop_season_avg before dropping someone for a one-game stream.
    Guardrails: my top 6 by season avg are never dropped; OUT players are IR candidates, not drops;
    waiver players are skipped (they won't clear in time). Uses at most max_adds or the adds left this week.
    """
    league = load_league()
    me = my_team(league)
    days = days_left(league)
    labels = {d: day_label(league, d) for d in days}
    left = adds_left(league, me, days[-1])
    protected = {p.name for p in _by_avg(me.roster)[:6]}
    active = [p for p in me.roster if counts(p)]
    roster = {p.name: (form_avg(p), _games(p, days)) for p in active}
    drops = [p.name for p in active if p.name not in protected]
    season_avg = {p.name: round(p.avg_points, 1) for p in active}
    fas = {p.name: p for p in free_agents(league) if counts(p) and not p.on_waivers}
    pickups = {n: (form_avg(p), g) for n, p in fas.items() for g in [_games(p, days)] if g}
    budget = min((n for n in (max_adds, left) if n is not None), default=len(drops))  # left None = no weekly limit
    moves = best_swaps(roster, drops, pickups, budget, starter_slots(league))
    for m in moves:
        p = fas[m["pickup"]]
        g = pickups[m["pickup"]][1]
        m |= {"drop_season_avg": season_avg[m["drop"]], "pickup_form_avg": form_avg(p), "pickup_days": [labels[d] for d in g],
              "pickup_b2b_second_nights": [labels[d] for d in _b2b(p, g)]}
    return {
        "adds_left": left,
        "moves": moves,
        "ir_candidates": [p.name for p in me.roster if p.injuryStatus == "OUT" and p.lineupSlot != "IR"],
        "protected": sorted(protected),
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

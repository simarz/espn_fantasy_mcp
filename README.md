# ESPN Fantasy Basketball MCP

Lets Claude read your ESPN fantasy basketball **points** league: roster, matchup, projected score and win probability,
games left after the daily starter slots, free agents, player lookups and stream suggestions. It's read-only and never changes your roster or lineup.

## Install (Claude Desktop)

1. Download `espn-fantasy-basketball.mcpb` and open it (or drag it into Claude Desktop → Settings → Extensions).
2. Fill in the form:
   - **League ID**: the number after `leagueId=` in your league's URL.
   - **espn_s2** and **SWID** (private leagues): on fantasy.espn.com while logged in, open DevTools →
     Application (Chrome) or Storage (Firefox) → Cookies → espn.com. Copy SWID with its curly braces.
   - **Team ID** and **Season**: leave blank. Your team is found from SWID; the season defaults to the current one.
3. Ask Claude "how's my matchup looking?"

Your cookies stay on your computer and are only sent to ESPN. Treat them like a password. They expire every few
months, or when you log out of ESPN in that browser; when Claude reports an access error, copy fresh ones into the
extension's settings. Tip: grab them from a private window and close it without logging out.

Category leagues aren't supported yet.

## Tools

| Tool | What it returns |
| --- | --- |
| `get_my_roster` | Your players: NBA team, position, slot, injury status, season avg |
| `get_matchup` | Opponent, both scores, days left, opponent roster |
| `get_week_schedule` | Games left per player (yours, your opponent's, or named players) and NBA games per day |
| `compare_games_left` | Your games left vs your opponent's after the daily starter slots (by position), by day |
| `search_free_agents` | Free agents by avg, with games left, % rostered, recent form, waiver status |
| `get_player` | Any player's last 10 games, injury news and games left |
| `predict_matchup` | Projected final scores and your win probability |
| `suggest_streams` | Ranked drop/pickup moves within your adds left, with win probability after each; never drops players you can't replace off the wire |
| `week_outlook` | Week preview: prediction, games gap, stream moves and light-week drop candidates |

Projections start the best lineup each day that fits your league's slots by position, using recent form (60% last
15 days + 40% season). Win probability uses each starter's game-to-game spread over their last 20 games. Drop suggestions skip keepers:
your top 6 by long-term value (the better of season avg and ESPN's projection, so a slumping lead scorer stays),
anyone above replacement level (the 10th-best available free agent), and anyone you ask Claude to keep.

## Development

```sh
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt   # macOS/Linux: .venv/bin/python
.venv/Scripts/python -m unittest
```

Put `LEAGUE_ID`, `ESPN_S2`, `SWID` (and optionally `TEAM_ID`, `YEAR`) in a gitignored `.env`, then register it with
Claude Code: `claude mcp add espn-fantasy -- <absolute path to .venv python> <absolute path to server.py>`.

Build the extension: `npx @anthropic-ai/mcpb pack . espn-fantasy-basketball.mcpb` (`.mcpbignore` keeps `.env` out).
Dependencies are listed in both `pyproject.toml` (used by the extension) and `requirements.txt` (used by Render);
keep them in sync.

## Personal hosting (Render, for the Claude mobile app)

Single-user only: the server runs with one person's cookies.

1. Make a secret: `python -c "import secrets; print(secrets.token_urlsafe(48))"`
2. Render → New → Blueprint → this repo. It reads `render.yaml` and asks for `LEAGUE_ID`, `TEAM_ID`, `YEAR`,
   `ESPN_S2`, `SWID` and `MCP_SECRET` (the value from step 1).
3. In claude.ai → Settings → Connectors, add `https://<your-service>.onrender.com/mcp/<MCP_SECRET>` with no auth.

Anyone with the full URL can read your league. If it leaks, change `MCP_SECRET` in Render and update the connector.
The free plan sleeps when idle, so the first call after a while takes ~30-60s.

<p align="center"><img src="assets/logo.svg" alt="fantasyMCP" width="240"></p>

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
| `get_my_roster` | Your players: NBA team, position, slot, injury status, season avg; the league's roster slots and your open IR slots |
| `get_matchup` | Opponent, both scores, days left, opponent roster |
| `get_standings` | Standings and playoff format (teams, last regular-season week, tiebreaker); per team: record, weekly scores, all-play record, current roster strength and remaining opponents |
| `get_team` | Any team's roster with injury status, season avg, recent form and long-term value |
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

## Use it on your phone (host your own copy on Render)

The Claude mobile app can't run extensions, so you host your own copy of the server on Render's free plan and add it
to Claude as a connector. Each copy runs with one person's ESPN cookies, so everyone hosts their own.

1. **Fork this repo** on GitHub (Fork button, top right).
2. **Make a secret** for your server's URL: 32+ characters of letters, digits, `-` and `_`. With Python:
   `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Keep it private.
3. **Create the service.** Sign in to [Render](https://render.com) with GitHub, then New → Blueprint and pick your
   fork. Render reads `render.yaml` and asks for:
   - `LEAGUE_ID`, `ESPN_S2`, `SWID`: same values as in [Install](#install-claude-desktop) step 2.
   - `MCP_SECRET`: the secret from step 2.
   - `TEAM_ID` and `YEAR`: optional, leave blank. If Render won't take a blank, use your team ID (the number after
     `teamId=` in your team's URL) and the season (ESPN names it by the year it ends: 2026-27 is `2027`).

   Wait for the deploy to finish. The logs should end with Uvicorn running.
4. **Add the connector** in a browser at claude.ai → Settings → Connectors → Add custom connector, with no auth:
   `https://<your-service>.onrender.com/mcp/<MCP_SECRET>`. Your service address is at the top of its Render page.
   Opening that address without `/mcp/<MCP_SECRET>` shows "Not Found"; that's expected.
5. **Use it.** The connector syncs to your account, so it's in the Claude mobile and desktop apps too. Start a new chat
   and ask "how's my matchup looking?"

Good to know:

- **Keep the full URL private.** Anyone with it can read your league, though not change anything: the tools are read-only.
  If it leaks, change `MCP_SECRET` in Render (Environment tab) and update the connector.
- **Cookies expire** every few months. When Claude reports an access error, paste fresh `ESPN_S2` and `SWID` into
  Render's Environment tab; it redeploys by itself.
- **Updates:** your fork doesn't get new versions automatically. On GitHub, open your fork and click Sync fork;
  Render redeploys, and new chats pick up any new tools.
- **The free plan sleeps** when idle, so the first call after a while takes ~30-60s. If Claude times out, ask again.

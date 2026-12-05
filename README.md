# espn_fantasy_mcp

Read-only MCP server for an ESPN fantasy basketball points league. Seven tools: roster, matchup, week schedule,
games left after the 10-starter cap, free agents, player lookup and stream suggestions. It never changes your roster.

## Local (Claude Code / Claude Desktop, stdio)

```sh
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt   # macOS/Linux: .venv/bin/python
```

Create `.env` (gitignored) with `LEAGUE_ID`, `TEAM_ID`, `YEAR` (2027 for the 2026-27 season), `ESPN_S2` and `SWID`
(cookies from a logged-in fantasy.espn.com session). Then register it:

```sh
claude mcp add espn-fantasy -- <absolute path to .venv python> <absolute path to server.py>
```

Tests: `.venv/Scripts/python -m unittest`

## Hosted (Render, for the Claude mobile app)

1. Make a secret: `python -c "import secrets; print(secrets.token_urlsafe(48))"`
2. Render dashboard → New → Blueprint → pick this repo. It reads `render.yaml` and asks for
   `LEAGUE_ID`, `TEAM_ID`, `YEAR`, `ESPN_S2`, `SWID` and `MCP_SECRET` (the value from step 1).
3. Once deployed, add a custom connector in claude.ai (Settings → Connectors) with the URL
   `https://<your-service>.onrender.com/mcp/<MCP_SECRET>` and no auth.

The secret path is the only lock: anyone with the full URL can read your league. If it leaks, change `MCP_SECRET`
in Render and update the connector. The free plan sleeps when idle, so the first call after a while takes ~30-60s.
When ESPN calls start failing with an access error, re-copy `ESPN_S2` and `SWID` into Render's environment.

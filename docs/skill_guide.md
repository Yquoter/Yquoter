# AI Agent Integration Guide (CLI, Skill & MCP)

Yquoter is designed to work cleanly with coding and research agents — including
**Claude Code**, **OpenAI Codex**, **Antigravity**, **Cursor**, and any
MCP-compatible client — through two complementary layers:

- **Tools (MCP Server or JSON CLI):** Provide live, grounded market data,
  official SEC EDGAR filings, XBRL financial statements, technical indicators,
  and reports.
- **Skill (`SKILL.md`):** Teaches the agent *when* to call each tool, *how* to
  run a repeatable multi-step equity research workflow, and *how* to enforce
  strict anti-hallucination and provenance rules.

---

## 1. Install the Cross-Agent Skill

### Option A: One-command install via `yquoter` CLI (Recommended)

```bash
pip install yquoter

# Install into ~/.agents/skills/yquoter (OpenAI Codex, Antigravity, OpenCode, universal standard)
yquoter skill install --target agents --scope user

# Install into ~/.claude/skills/yquoter (Claude Code)
yquoter skill install --target claude --scope user

# Install into both ~/.agents/skills/yquoter and ~/.claude/skills/yquoter
yquoter skill install --target all --scope user --force

# Or install scoped to the current repository (.agents/skills/yquoter)
yquoter skill install --target agents --scope project
```

Verify installation status at any time:

```bash
yquoter skill check --json
```

Remove an installed skill:

```bash
yquoter skill uninstall --target all --scope user
```

### Option B: Direct GitHub installation (`npx skills add`)

The repository root exposes `skills/yquoter/SKILL.md` (kept byte-for-byte
identical to the PyPI-bundled copy and verified in CI), so Agent Skills CLI
users can install straight from GitHub without an npm package:

```bash
npx skills add YottaAlpha/Yquoter
```

Make sure the `yquoter` Python package is also installed in the shell
environment (`pip install yquoter`) so the agent can invoke `yquoter ... --json`.

---

## 2. Using the JSON CLI Directly

All CLI subcommands support `--json` (before or after the subcommand) and emit
a single JSON envelope to `stdout`, keeping all diagnostic logs on `stderr`:

```bash
yquoter status --json
yquoter search "NVIDIA" --market us --json
yquoter filings us AAPL --forms 10-K,10-Q --limit 5 --json
yquoter financials us AAPL --type LRB --limit 4 --json
yquoter history us AAPL --start 2026-01-01 --compact --limit 20 --tail --json
yquoter indicator rsi us AAPL --n 14 --limit 5 --json
yquoter report us AAPL --start 2026-01-01 --format markdown --chart svg --json
```

---

## 3. Connecting the MCP Server (Optional)

For agents that support Model Context Protocol (MCP) natively (Claude Desktop,
Claude Code, Codex, Cursor, VS Code), install the `server` extra:

```bash
pip install yquoter[server]
```

Add Yquoter to your MCP client configuration:

```json
{
  "mcpServers": {
    "yquoter": {
      "command": "yquoter-server"
    }
  }
}
```

Or invoke via Python module:

```json
{
  "mcpServers": {
    "yquoter": {
      "command": "python",
      "args": ["-m", "yquoter.mcp_server"]
    }
  }
}
```

When both the **MCP server** and the **Yquoter Skill** are active, the Skill
automatically prefers MCP tools and falls back seamlessly to `yquoter ... --json`
in terminal-only sessions.

---

## 4. Recommended Data Source Configuration

| Goal | Setup |
|:-----|:------|
| Official US SEC 10-K/10-Q/8-K & XBRL financials | Built-in (`sec_edgar`); optionally set `SEC_EDGAR_USER_AGENT="MyApp me@example.com"` |
| Compliant US bars & snapshots | Set `ALPACA_API_KEY` and `ALPACA_SECRET_KEY` (`alpaca`) |
| Broad US / HK / CN quotes, valuation factors & news | `pip install yquoter[yfinance]` (`yfinance`) |
| Licensed China A-share bars & quotes | `pip install yquoter[tushare]` and set `TUSHARE_TOKEN` (`tushare`) |

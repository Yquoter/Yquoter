---
name: yquoter
description: Exact US/CN/HK stock quotes, date-range K-line/OHLCV history, SEC filings, financials, technical indicators (MA/RSI/BOLL/drawdown), and chart-backed reports via Yquoter.
---

# Yquoter Financial Data & Research Skill

Yquoter provides grounded, multi-source market data, deterministic technical
indicators, and chart-backed report generation across **US**, **CN (A-shares)**,
and **HK** equities (`sec_edgar`, `alpaca`, `yfinance`, `tushare`, and built-in
fallbacks).

## 1. Scope & Tool Boundaries

Choose the right tool for each part of a financial request:

- **Broad qualitative narratives & macro context** (for example, "summarize
  what drove NVDA this half-year" or sector sentiment): Web search is well
  suited for news narratives, product launches, and analyst commentary. Pair it
  with a quick `yquoter history` or `filings` call when anchoring exact price
  performance or official filing dates.
- **Exact numerical & structured data** (date-range K-lines/OHLCV, real-time
  quotes, SEC 10-K/10-Q/8-K filings, XBRL or CN financial statements, valuation
  factors): Call Yquoter directly rather than piecing figures together from web
  snippets, so records remain complete, adjustment-aware, and traceable via
  `data_source`.
- **Technical indicators** (`ma`, `rsi`, `boll`, `rv`, `vol_ratio`, `drawdown`):
  Delegate calculation to `yquoter indicator` / `stock_*` instead of computing
  rolling metrics in-context on a short slice. Yquoter automatically fetches the
  pre-window warm-up bars (`20 + n` days before `--start`), keeping rolling
  values accurate from the first day of the requested range.
- **Stock reports vs. quick answers**:
  - When asked to **generate a stock report** (such as a stock analysis report
    or chart-backed research report), start with `yquoter report` / `stock_report`
    to produce the reproducible base report (with standardized summary
    statistics and an embedded candlestick chart), then edit, localize, or
    enrich that base report with filing takeaways and qualitative commentary.
  - When answering a **targeted lookup or brief question**, respond concisely
    from the specific Yquoter tool calls without generating a full report file.

## 2. Execution Mode Selection

1. **MCP Tools (Preferred when connected):**
   When Yquoter MCP tools (`yquoter_status`, `stock_search`, `stock_history`,
   `stock_filings`, `stock_financials`, `stock_report`, etc.) are present in
   the session, invoke them directly.
2. **JSON CLI (Universal fallback for terminal-capable agents):**
   Run `yquoter <command> ... --json` (or `python -m yquoter <command> ... --json`).
   - Pass `--json` so `stdout` emits a single self-describing JSON envelope
     echoing effective parameters (`market`, `code`, `fqt`/`adjust`, `klt`,
     `data_source`), while diagnostic logs go only to `stderr`. Both runtime
     and argument errors emit `{"status": "error", "error": "..."}` to `stdout`.
   - Use `--compact`, `--limit`, and `--tail` on time-series calls to keep
     output concise.
3. **If Yquoter is unavailable in the environment:**
   Tell the user to install it (`pip install yquoter`, optionally
   `pip install yquoter[yfinance]` or configure `ALPACA_API_KEY` /
   `ALPACA_SECRET_KEY`) instead of estimating figures from memory.

## 3. Quick Command & Tool Matrix

| Task | MCP Tool | JSON CLI Command |
|:-----|:---------|:-----------------|
| Inspect sources & readiness | `yquoter_status` | `yquoter status --json` |
| Resolve ticker / company | `stock_search` | `yquoter search "<query>" --market us --json` |
| Historical OHLCV K-lines | `stock_history` | `yquoter history us AAPL --start 2026-11-10 --end 2026-11-20 --compact --json` |
| Real-time quote snapshot | `stock_realtime` / `_batch` | `yquoter quote us AAPL MSFT --compact --json` |
| Company profile | `stock_profile` | `yquoter profile us AAPL --json` |
| Valuation factors (PE/PB) | `stock_factors` | `yquoter factors us AAPL --date 2026-10-30 --json` |
| Financial statements | `stock_financials` | `yquoter financials us NVDA --type LRB --limit 4 --json` |
| Official SEC filings | `stock_filings` | `yquoter filings us NVDA --forms 10-K,10-Q,8-K --limit 10 --json` |
| Recent headlines | `stock_news` | `yquoter news us AAPL --limit 10 --json` |
| Technical indicators | `stock_ma`, `stock_rsi`, `stock_bollinger`, `stock_volatility`, `stock_max_drawdown` | `yquoter indicator rsi us AAPL --start 2026-11-10 --end 2026-11-20 --n 14 --json` |
| Base stock report (with chart) | `stock_report` | `yquoter report us NVDA --start 2026-07-01 --end 2026-11-20 --lang cn --format markdown --chart svg --json` |

## 4. Workflows

### Path A: Targeted Data Lookup or Research Q&A

1. **Resolve ticker and market** via `stock_search` / `yquoter search` whenever
   the symbol or market (`us`, `cn`, `hk`) is ambiguous.
2. **Fetch only what the question needs** using default `"auto"` routing (which
   prefers official APIs like `sec_edgar` and `alpaca` before fallbacks). If a
   call fails or returns empty, run `yquoter status --json` to inspect active
   sources and pass `--source <name>` only when an explicit override helps.
3. **Use `yquoter indicator` for technical metrics** rather than hand-computing
   rolling indicators from a truncated price slice.
4. **Present a concise, grounded answer** citing exact dates, period ends,
   adjustment basis (`adjust`), and `data_source`.

### Path B: Full Stock Report (Base-Report First)

1. **Generate the base report first** using `stock_report` / `yquoter report`
   with the requested date range, `--lang` (`cn` or `en`), `--format`
   (`markdown` or `html`), and `--chart` (`svg`, `plotly`, or `auto`).
2. **Collect targeted supplements** as needed — for example, `yquoter filings`
   and `yquoter financials` for official SEC disclosures, `yquoter indicator`
   for specific lookback windows, or web search for qualitative event context.
3. **Refine the base report** in place: keep the verified numbers and embedded
   chart intact while integrating commentary, filing links, and risk notes.

## 5. Data Integrity & Source Trust Tiers

Interpret the returned `data_source` field using this reliability hierarchy:

| `data_source` | Trust Tier | Typical Scope |
|:--------------|:-----------|:--------------|
| `sec_edgar` | Official regulatory primary source | Authoritative US SEC 10-K/10-Q/8-K filings, XBRL statements, CIK profile |
| `alpaca`, `tushare` | Licensed official market API | Compliant US (`alpaca`) or CN (`tushare`) OHLCV bars and quotes |
| `yfinance` | Unofficial free aggregator | Broad US/HK/CN prices, valuation factors, profiles; subject to upstream limits |
| `spider` | Best-effort scraper fallback | Public Eastmoney endpoints; lowest reliability tier — flag provenance clearly |

Reporting standards:
- **Grounded figures only:** Cite prices, ratios, financial statement items,
  filing dates, and SEC URLs directly from tool outputs in the current session.
- **Explicit provenance & adjustment:** Report `data_source`, exact date ranges
  or fiscal period end dates, and the echoed `adjust` value (`forward`,
  `unadjusted`, or `backward`) for historical prices.
- **Separate facts from hypotheses:** Do not attribute price gaps, sharp moves,
  or volume spikes to a specific cause (such as splits, dividends, or earnings)
  unless verified via `filings`, `news`, or another authoritative source; label
  unverified hypotheses plainly as unconfirmed.
- **Transparent gap reporting:** When a dataset is unavailable due to missing
  credentials or optional extras, note the gap plainly and mention the setup
  command rather than estimating values.
- **Objective framing:** Present verifiable metrics, catalysts, and risk
  factors without giving personalized buy/sell directives.

## 6. On-Demand References

Read these files only when deeper parameter or domain detail is needed:

- [CLI, MCP & Routing Reference](references/cli-and-mcp.md): Full CLI flags,
  all 17 MCP tool signatures, default multi-source routing table, environment
  variables, and troubleshooting tips.
- [US Equity Research Checklist](references/us-research-checklist.md): Practical
  SEC filing triage (10-K/10-Q/8-K), risk diagnostics, and small retail US
  account operational constraints (T+1, PDT, position sizing).

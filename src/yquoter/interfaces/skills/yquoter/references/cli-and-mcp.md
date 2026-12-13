# Yquoter CLI, MCP & Multi-Source Reference

## 1. JSON CLI Reference

Every command accepts `--json` (before or after the subcommand) and `--source <name>`
(`auto`, `sec_edgar`, `alpaca`, `yfinance`, `tushare`, `spider`).

Successful `--json` responses return exit code `0` and echo effective query parameters:
```json
{"status": "ok", "data": "...", "market": "us", "code": "AAPL", "fqt": 1, "adjust": "forward", "klt": 101, "data_source": "yfinance"}
```
Runtime errors return exit code `1` and argument parse errors return exit code `2`, both emitting JSON to `stdout`:
```json
{"status": "error", "error": "DataSourceError: ..."}
```

### Subcommands

```bash
# 1. Inspect available sources, routing default, and LLM providers
yquoter status --json

# 2. Search ticker symbols (SEC EDGAR live search for US + static fallback)
yquoter search "NVIDIA" --market us --limit 5 --json
yquoter search "茅台" --market cn --json

# 3. Historical OHLCV K-line bars
yquoter history us AAPL --start 2026-01-01 --end 2026-10-31 \
  --klt 101 --fqt 1 --compact --limit 30 --tail --json

# 4. Real-time quote snapshot (single or multiple tickers)
yquoter quote us AAPL MSFT NVDA --compact --json
yquoter quote cn 600519,000858 --compact --json

# 5. Company profile metadata
yquoter profile us NVDA --json

# 6. Valuation factors (PE, PB, PS, market cap)
yquoter factors cn 600519 --date 2026-10-30 --json

# 7. Financial statements (LRB=income, ZCFZB=balance, XJLLB=cashflow, CWBB=combined)
yquoter financials us AAPL --type LRB --limit 4 --json
yquoter financials cn 600519 --type CWBB --end-day 2025-12-31 --limit 4 --json

# 8. Regulatory filings (official SEC EDGAR 10-K / 10-Q / 8-K / 20-F / S-1)
yquoter filings us AAPL --forms 10-K,10-Q,8-K --limit 10 --json

# 9. Recent company news headlines
yquoter news us AAPL --limit 10 --json

# 10. Technical indicators: ma | rsi | boll | rv | vol_ratio | drawdown
yquoter indicator ma us AAPL --n 20 --start 2026-01-01 --limit 5 --json
yquoter indicator rsi us AAPL --n 14 --limit 5 --json
yquoter indicator boll us AAPL --n 20 --limit 5 --json
yquoter indicator rv us AAPL --n 20 --limit 5 --json
yquoter indicator vol_ratio us AAPL --n 20 --limit 5 --json
yquoter indicator drawdown us AAPL --start 2026-01-01 --json

# 11. Markdown or HTML stock report (optional LLM commentary)
yquoter report us AAPL --start 2026-01-01 --lang en --format markdown --chart svg --json

# 12. Manage bundled cross-agent SKILL.md installation
yquoter skill path --json
yquoter skill check --json
yquoter skill install --target all --scope user --force
yquoter skill uninstall --target all --scope user
```

---

## 2. MCP Server Tools (17 Tools)

Start server (requires `pip install yquoter[server]`):
`yquoter-server` or `python -m yquoter.mcp_server`

| Tool | Key Arguments | Purpose |
|:-----|:--------------|:--------|
| `yquoter_status` | *(none)* | Default mode, registered sources, availability hints, LLM providers |
| `stock_search` | `query`, `market?`, `limit=10`, `source?` | Live ticker search + static fallback |
| `stock_history` | `market`, `code`, `start_date?`, `end_date?`, `klt=101`, `compact=True`, `limit=0`, `source?` | Historical OHLCV K-lines |
| `stock_realtime` | `market`, `code`, `compact=True`, `source?` | Single-stock quote snapshot |
| `stock_realtime_batch` | `market`, `codes` (CSV), `compact=True`, `source?` | Multi-stock quote snapshot |
| `stock_profile` | `market`, `code`, `source?` | Company metadata, SIC/industry, CIK |
| `stock_factors` | `market`, `code`, `trade_date`, `compact=True`, `source?` | Valuation multiples (PE/PB/PS) |
| `stock_financials` | `market`, `code`, `end_day=""`, `report_type="LRB"`, `limit=4`, `source?` | Financial statements (SEC XBRL for US, Eastmoney for CN) |
| `stock_filings` | `market`, `code`, `form_types?`, `limit=10`, `source?` | SEC regulatory filings + clickable URLs |
| `stock_news` | `market`, `code`, `limit=10`, `source?` | Recent headlines and links |
| `stock_ma` | `market`, `code`, `start_date?`, `end_date?`, `n=20`, `limit=10`, `source?` | Moving Average |
| `stock_rsi` | `market`, `code`, `start_date?`, `end_date?`, `n=14`, `limit=10`, `source?` | Relative Strength Index |
| `stock_bollinger` | `market`, `code`, `start_date?`, `end_date?`, `n=20`, `limit=10`, `source?` | Bollinger Bands (`upper`, `mid`, `lower`) |
| `stock_volatility` | `market`, `code`, `start_date?`, `end_date?`, `n=20`, `limit=10`, `source?` | Rolling log-return volatility |
| `stock_max_drawdown` | `market`, `code`, `start_date?`, `end_date?`, `source?` | Max drawdown, peak/trough dates, recovery |
| `stock_report` | `market`, `code`, `start?`, `end?`, `language="cn"`, `llm_provider?`, `output_format="markdown"`, `chart_backend="auto"`, `source?` | Full stock report with chart |
| `ai_analyze` | `user_prompt`, `system_prompt?`, `provider_name?`, `temperature=0.3` | Free-form financial LLM gateway query |

---

## 3. Default Multi-Source Routing (`auto` Mode)

Yquoter skips unconfigured or uninstalled sources automatically and falls back
down the priority list for each `(market, data_type)`:

| Market | Data Type | Priority Chain |
|:-------|:----------|:---------------|
| `us` | `history`, `realtime` | `alpaca` -> `yfinance` -> `spider` |
| `us` | `profile` | `yfinance` -> `sec_edgar` -> `spider` |
| `us` | `financials` | `sec_edgar` -> `yfinance` |
| `us` | `filings` | `sec_edgar` |
| `us` | `search` | `sec_edgar` -> `yfinance` |
| `us` | `factors`, `news` | `yfinance` |
| `hk` | `history`, `realtime`, `profile` | `yfinance` -> `spider` |
| `hk` | `factors`, `financials`, `news`, `search` | `yfinance` |
| `cn` | `history` | `tushare` -> `yfinance` -> `spider` |
| `cn` | `realtime` | `tushare` -> `spider` |
| `cn` | `profile`, `factors`, `financials` | `spider` -> `yfinance` |
| `cn` | `news`, `search` | `yfinance` |

---

## 4. Environment Variables & Optional Extras

| Feature | Package / Env Variable | Notes |
|:--------|:-----------------------|:------|
| Official US SEC EDGAR | Built-in; optional `SEC_EDGAR_USER_AGENT="AppName contact@domain.com"` | Always available; set custom User-Agent per SEC fair-access policy |
| Compliant US Market Data | `ALPACA_API_KEY`, `ALPACA_SECRET_KEY`, optional `ALPACA_DATA_FEED=iex` | Official Alpaca Market Data v2 bars & snapshots |
| Broad US/HK/CN Coverage | `pip install yquoter[yfinance]` | Adds `yfinance` for prices, valuation factors, and news |
| Licensed CN A-Share Data | `pip install yquoter[tushare]` + `TUSHARE_TOKEN` | Official TuShare Pro API |
| MCP Server | `pip install yquoter[server]` | Enables `yquoter-server` |
| AI Report Commentary | `DEEPSEEK_API_KEY`, `OPENAI_API_KEY`, `CLAUDE_API_KEY`, `GEMINI_API_KEY`, `QWEN_API_KEY`, or `KIMI_API_KEY` | Auto-detected by `LLMGateway` |

---

## 5. Troubleshooting

- **NYSE / AMEX tickers with built-in `spider`:** Eastmoney defaults unprefixed
  US codes to NASDAQ (`105.`). If neither `alpaca` nor `yfinance` is enabled,
  pass explicit exchange prefix such as `NYSE:JPM` or `AMEX:SPY` when routing
  US price queries through `spider`. Plain `JPM` works directly with `alpaca`,
  `yfinance`, and `sec_edgar`.
- **`factors` or `news` returns no source for `us`/`hk`:** Install the optional
  extra via `pip install yquoter[yfinance]`.
- **SEC EDGAR rate limiting:** Built-in token bucket caps requests at 8 req/s
  (below SEC's 10 req/s ceiling) and caches the SEC ticker map locally.

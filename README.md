# Yquoter

[![PyPI](https://img.shields.io/pypi/v/yquoter.svg?style=flat&logo=pypi&label=PyPI)](https://pypi.org/project/yquoter/)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat&logo=python&logoColor=white)](https://www.python.org/)
[![Yquoter CI](https://github.com/YottaAlpha/Yquoter/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/YottaAlpha/Yquoter/actions/workflows/ci.yml)
[![Join Discord](https://img.shields.io/badge/Discord-Join_Community-5865F2?style=flat&logo=discord&logoColor=white)](https://discord.gg/UpyzsF2Kj4)
[![License](https://img.shields.io/github/license/YottaAlpha/Yquoter?style=flat)](./LICENSE)

![Yquoter Social Banner](assets/yquoter_banner.png)

---

> ## Disclaimer
>
> **Yquoter is an open-source financial data tool framework for individual
> developers and learners.**
>
> - **The built-in spider is for personal, educational, non-commercial use only.**
>   It scrapes publicly accessible web interfaces and provides **no warranty**
>   of timeliness, accuracy, completeness, or availability.
> - **This project does NOT purchase, hold, or resell any financial data license.**
>   It is not a substitute for legitimate commercial data channels (Tushare
>   Pro, Wind, Bloomberg, etc.).
> - **The data-source plugin architecture is the core design.** Users are
>   expected to bring their own data sources (paid APIs, internal databases,
>   licensed third-party data) by implementing the
>   [`DataSource` ABC](docs/plugin_guide.md). Yquoter serves only as the
>   unified interface layer.
> - **Use at your own risk.** You are solely responsible for complying with
>   the terms of service of any data source you connect, the legality of the
>   data you use, and any consequences of your investment decisions.
> - This project is **not affiliated with** East Money, Tushare, or any other
>   data platform.

---

## Documentation

- [**AI Agent Integration Guide**](docs/skill_guide.md) — JSON CLI, cross-agent `SKILL.md` (Claude Code / Codex / Antigravity), and MCP setup
- [**Plugin Development Guide**](docs/plugin_guide.md) — create and publish custom data sources
- [**Contributing Guide**](CONTRIBUTING.md) — development setup, code style, pull requests
- [**Changelog**](CHANGELOG.md) — version history and release notes
- [**Parameters Reference**](PARAMETERS.md) — detailed parameter descriptions

---

## Features

Yquoter provides a unified interface for fetching and analyzing financial data
across **CN (A-shares)**, **HK (H-shares)**, and **US** markets.

| Category | Capability |
|:---------|:-----------|
| **Multi-source routing** | Automatic `(market, data_type)` smart routing with compliant official APIs first (`sec_edgar`, `alpaca`, `tushare`, `yfinance`, `spider`) and transparent fallback |
| **Market & filing data** | Historical OHLCV, real-time quotes, company profiles, valuation factors (PE/PB/PS), SEC EDGAR 10-K/10-Q/8-K filings, XBRL & CN financial statements, news, and symbol search |
| **Technical indicators** | MA, RSI, Bollinger Bands, rolling volatility, volume ratio, maximum drawdown |
| **AI analysis** | Multi-provider LLM gateway (DeepSeek, OpenAI, Claude, Qwen, Kimi, Gemini) with automatic fallback |
| **Reporting** | Markdown/HTML reports with pluggable chart backends (matplotlib/SVG/Plotly), summary statistics, and optional AI commentary |
| **CLI & Agent Skill** | Machine-readable `yquoter --json` CLI and bundled cross-agent `SKILL.md` (`yquoter skill install`) for Claude Code, OpenAI Codex, Antigravity, and Cursor |
| **MCP server** | 17-tool MCP-compatible server with data-source provenance for AI agent integration |
| **Plugin system** | `DataSource` ABC — swap or extend the data backend without touching core code |
| **Caching** | Two-level cache (L1 in-memory LRU + L2 file-based CSV) with per-type TTL, source isolation, and thread safety |

---

## Project Info

| | |
|:--|:--|
| **Organization** | [YottaAlpha](https://github.com/YottaAlpha) |
| **Version** | 0.5.0 |
| **Python** | >= 3.10 |
| **License** | Apache 2.0 |
| **Lead** | [@Yodeesy](https://github.com/Yodeesy) |
| **Contributors** | [@Sukice](https://github.com/Sukice), [@encounter666741](https://github.com/encounter666741), [@Gaeulczy](https://github.com/Gaeulczy) |

Yquoter was co-founded in 2025 by four students from SYSU and SCUT (v0.1.0),
and is now maintained as the core multi-market data foundation under the
[**YottaAlpha**](https://github.com/YottaAlpha) open-source organization.

---

## Installation

```bash
pip install yquoter            # Core: auto router, SEC EDGAR, Alpaca, spider, CLI, Skill, caching & indicators
pip install yquoter[yfinance]  # Add Yahoo Finance (US/HK/CN quotes, valuation factors & news)
pip install yquoter[tushare]   # Add TuShare Pro data source (requires TUSHARE_TOKEN)
pip install yquoter[chart]     # Add K-line chart rendering (matplotlib + mplfinance)
pip install yquoter[plotly]    # Add interactive Plotly chart rendering
pip install yquoter[server]    # Add MCP server (yquoter-server command)
pip install yquoter[all]       # All of the above — full production install
pip install yquoter[dev]       # Development tools (pytest, pytest-cov, pytest-asyncio)
```

---

## Quick Start

```python
from yquoter import Stock, search_symbols

# Resolve a ticker (SEC EDGAR live search for US + local fallback)
matches = search_symbols("NVIDIA", market="us")

# Create a stock object (default: "auto" smart multi-source routing)
nvda = Stock("us", "NVDA")
us_history = nvda.get_history(start_date="2026-10-01", end_date="2026-10-31")
filings    = nvda.get_filings(form_types=["10-K", "10-Q"], limit=5)   # SEC EDGAR
financials = nvda.get_financials(report_type="LRB", limit=4)          # SEC XBRL

# Cross-market CN / HK usage with the exact same interface
s = Stock("cn", "600519")
history  = s.get_history(start_date="2026-01-01", end_date="2026-05-10")
realtime = s.get_realtime()
profile  = s.get_profile()
factors  = s.get_factors(trade_date="2026-05-09")

# Technical indicators
ma   = s.get_ma(n=20)
rsi  = s.get_rsi(n=14)
boll = s.get_boll(n=20)

# Generate a full Markdown report (default)
report = s.get_report(start="2026-01-01", end="2026-05-10", language="en")

# HTML report with interactive Plotly chart
from yquoter import ReportConfig
report = s.get_report(
    start="2026-01-01", end="2026-05-10",
    config=ReportConfig(output_format="html", chart_backend="plotly"),
)

# With AI analysis (requires DEEPSEEK_API_KEY or similar env var)
report = s.get_report(language="en", llm_provider="deepseek")

# Standalone chart rendering
from yquoter import render_chart, prepare_chart_data
df_plot, _ = prepare_chart_data(history, code="600519")
chart = render_chart(df_plot, "600519", backend="svg", fmt="markdown")
```

**[📘 Full tutorial (Jupyter Notebook)](./examples/basic_usage.ipynb)**

---

## Core API

### Stock class (recommended)

The `Stock` class is the primary API. All methods return `pd.DataFrame` unless
noted otherwise.

| Method | Description | Key Parameters |
|:-------|:------------|:---------------|
| `get_history` | Historical OHLCV K-line data | `start_date`, `end_date`, `klt`, `fqt` |
| `get_realtime` | Real-time quote snapshot | `fields` (optional) |
| `get_profile` | Company name, industry, listing date | — |
| `get_factors` | Valuation factors (PE, PB, PS, etc.) | `trade_date` |
| `get_financials` | Financial statements (SEC EDGAR XBRL / CN) | `end_day`, `report_type`, `limit` |
| `get_filings` | Regulatory filings (SEC 10-K, 10-Q, 8-K) | `form_types`, `limit` |
| `get_news` | Recent company news headlines | `limit` |
| `get_ma` | N-period moving average | `start_date`, `end_date`, `n` |
| `get_rsi` | N-period RSI | `start_date`, `end_date`, `n` |
| `get_boll` | N-period Bollinger Bands | `start_date`, `end_date`, `n` |
| `get_rv` | N-period rolling volatility | `start_date`, `end_date`, `n` |
| `get_vol_ratio` | Volume ratio vs. N-period average | `start_date`, `end_date`, `n` |
| `get_max_drawdown` | Max drawdown with recovery metrics | `start_date`, `end_date` |
| `get_report` | Markdown/HTML report with optional AI | `start`, `end`, `language`, `llm_provider`, `config` |

For full parameter details, see the [Parameters Reference](./PARAMETERS.md).

### Multi-source routing & switching data sources

By default, Yquoter runs in `"auto"` mode, picking the highest-priority
available source per `(market, data_type)` (for example `alpaca -> yfinance -> spider`
for US prices, `sec_edgar` for US filings/XBRL financials, and
`tushare -> yfinance -> spider` for CN history) with transparent fallback.

```python
from yquoter import Stock, init_tushare, list_sources_status, set_source_route

# Inspect which sources are active and what env vars/extras unlock others
print(list_sources_status())

# Customize routing priority for a specific (market, data_type)
set_source_route("us", "history", ["alpaca", "yfinance", "spider"])

# Or lock a Stock instance to an explicit source
init_tushare("your_token")
s_cn = Stock("cn", "600519", loader="tushare")
s_us = Stock("us", "AAPL", loader="sec_edgar")

# Use a custom DataSource instance
from yquoter import DataSource

class MySource(DataSource):
    @property
    def name(self) -> str:
        return "my_source"
    # implement get_history, get_realtime, ...
    ...

s_custom = Stock("cn", "600519", loader=MySource())
```

### Legacy functions (deprecated since v0.3.0)

Module-level `get_stock_history`, `get_stock_realtime`, `get_stock_financials`,
`get_ma_n`, `get_boll_n`, `generate_stock_report`, etc. are still available for
backward compatibility but emit `DeprecationWarning`. Prefer the `Stock` class.

### Utilities

| Function | Description |
|:---------|:------------|
| `init_cache_manager` | Configure L1/L2 cache TTLs and entry limits |
| `register_source` | Register a custom data source plugin |
| `register_renderer` | Register a custom chart renderer |
| `set_default_source` | Change the default data source (default: `"auto"`) |
| `set_source_route` | Customize per-`(market, data_type)` source priority chain |
| `get_router` | Access the global `SourceRouter` instance |
| `list_sources_status` | Inspect registered sources and availability hints |
| `discover_plugins` | Discover third-party `yquoter.data_sources` entry points |
| `search_symbols` | Search tickers by symbol prefix or company name |
| `init_tushare` | Initialize Tushare with an API token |
| `enable_file_logging` | Opt in to file logging under `~/.yquoter/logs` |
| `get_llm_gateway` | Get the LLM gateway instance |
| `ReportConfig` | Dataclass for report output format, chart backend, etc. |
| `render_chart` | Render a candlestick chart with selectable backend |
| `prepare_chart_data` | Preprocess OHLCV data for chart rendering |
| `get_newest_df_path` | Get the path of the newest cached data file |

---

## LLM Gateway

Yquoter includes a multi-provider AI analysis gateway with automatic provider
detection and priority-based fallback. Configure via environment variables:

| Provider | Env Variable | Default Model | Override Env |
|:---------|:-------------|:--------------|:-------------|
| DeepSeek | `DEEPSEEK_API_KEY` | `deepseek-chat` | `DEEPSEEK_MODEL`, `DEEPSEEK_API_BASE` |
| OpenAI | `OPENAI_API_KEY` | `gpt-4.1-mini` | `OPENAI_MODEL`, `OPENAI_API_BASE` |
| Qwen | `QWEN_API_KEY` | `qwen-plus` | `QWEN_MODEL`, `QWEN_API_BASE` |
| Kimi | `KIMI_API_KEY` | `moonshot-v1-8k` | `KIMI_MODEL`, `KIMI_API_BASE` |
| Claude | `CLAUDE_API_KEY` | `claude-haiku-4-5` | `CLAUDE_MODEL`, `CLAUDE_API_BASE` |
| Gemini | `GEMINI_API_KEY` | `gemini-2.5-flash` | `GEMINI_MODEL`, `GEMINI_API_BASE` |

```python
from yquoter import get_llm_gateway

gateway = get_llm_gateway()
print(gateway.is_available())     # True if any key is set
print(gateway.list_providers())   # List active providers

result = gateway.analyze(
    system_prompt="You are a financial analyst.",
    user_prompt="Analyze the recent price trend...",
    provider_name="deepseek",     # optional; auto-fallback if omitted
)
```

---

## Plugin System

The data-source layer is built on the `DataSource` abstract base class. To plug
in a custom data backend, subclass `DataSource` and implement the methods for
the data types you support.

```python
from yquoter import DataSource, Stock, register_source
import pandas as pd

class MySource(DataSource):
    name = "my_source"

    def get_history(self, market, code, start, end, **kwargs) -> pd.DataFrame:
        # Fetch from your own API / database
        ...

    def get_realtime(self, market, code, **kwargs) -> pd.DataFrame:
        ...

# Register and use
register_source("my_source", MySource())
s = Stock("cn", "600519", loader="my_source")
```

See the [Plugin Development Guide](docs/plugin_guide.md) for the full protocol
(async methods, capability flags, entry-point discovery, and publishing).

---

## CLI & Cross-Agent Skill

Yquoter ships with a dual-mode CLI (human tables by default, strict JSON
envelope with `--json`) and a bundled cross-agent `SKILL.md` compatible with
**Claude Code**, **OpenAI Codex**, **Antigravity**, and **Cursor**:

```bash
# Install the cross-agent skill into ~/.agents/skills/yquoter and ~/.claude/skills/yquoter
yquoter skill install --target all --scope user

# Or install directly from GitHub via the Agent Skills CLI (no npm package required)
npx skills add YottaAlpha/Yquoter

# Machine-readable JSON CLI for scripts and terminal-capable agents
yquoter status --json
yquoter search "NVIDIA" --market us --json
yquoter filings us AAPL --forms 10-K,10-Q --limit 5 --json
yquoter history cn 600519 --start 2026-10-01 --end 2026-10-31 --compact --limit 10 --tail --json
```

See the [AI Agent Integration Guide](docs/skill_guide.md) for full details.

---

## MCP Server

Yquoter can run as an MCP-compatible server exposing 17 tools to AI agents:

```json
{
  "mcpServers": {
    "yquoter": {
      "command": "yquoter-server"
    }
  }
}
```

```bash
pip install yquoter[server]
yquoter-server   # or: python -m yquoter.mcp_server
```

**Tools**: `stock_search`, `yquoter_status`, `stock_history`, `stock_realtime`,
`stock_realtime_batch`, `stock_profile`, `stock_factors`, `stock_financials`,
`stock_filings`, `stock_news`, `stock_ma`, `stock_rsi`, `stock_bollinger`,
`stock_volatility`, `stock_max_drawdown`, `stock_report`, `ai_analyze`.

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup, code style,
testing requirements, and pull request workflow.

For plugin development, see the [Plugin Development Guide](docs/plugin_guide.md).

---

## License

This project is licensed under the **Apache License 2.0**. See the
[LICENSE](./LICENSE) file for details.

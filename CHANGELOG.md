# Changelog

All notable changes to Yquoter are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/),
and this project adheres to [Semantic Versioning](https://semver.org/).

---

## [0.5.0] — 2026-12-13

### Added
- **5-layer unidirectional DAG architecture**: reorganized `src/yquoter/` into
  `core/`, `sources/`, `analytics/`, `llm/`, `reporting/`, and `interfaces/`
  with AST-enforced dependency guardrails (`tests/test_architecture.py`).
- **Multi-source smart routing (`SourceRouter`)**: declarative `(market, data_type)`
  priority chains with automatic availability checks and transparent fallback
  (`"auto"` default mode; customizable via `set_source_route()`).
- **Official & compliant data source plugins**:
  - `SecEdgarDataSource` (`sec_edgar`): zero-dependency official US SEC EDGAR
    symbol search, company profile, 10-K/10-Q/8-K filings with URLs, and XBRL
    financial statements (built-in 8 req/s rate limit and local ticker cache).
  - `AlpacaDataSource` (`alpaca`): zero-dependency Alpaca Market Data v2 bars
    and batch snapshots (activated via `ALPACA_API_KEY` / `ALPACA_SECRET_KEY`).
  - `YFinanceDataSource` (`yfinance`): optional `pip install yquoter[yfinance]`
    adapter covering US/HK/CN history, quotes, profiles, valuation factors,
    financials, and news.
- **Expanded SDK & 17-tool MCP server**: added `Stock.get_filings()`,
  `Stock.get_news()`, `search_symbols()`, MCP tools `stock_filings` and
  `stock_news`, `data_source` provenance metadata across responses, and dual
  `mcp >= 2.0` (`MCPServer`) / `mcp 1.x` (`FastMCP`) compatibility.
- **JSON CLI (`yquoter` & `python -m yquoter`)**: dual-mode CLI supporting
  `status`, `search`, `history`, `quote`, `profile`, `factors`, `financials`,
  `filings`, `news`, `indicator`, `report`, and `skill` management commands
  with `--json` machine envelopes on `stdout` and logs strictly on `stderr`.
- **Cross-agent `SKILL.md` package**: authored `skills/yquoter/SKILL.md` and
  on-demand references (`cli-and-mcp.md`, `us-research-checklist.md`), bundled
  in wheels with one-command `yquoter skill install --target agents|claude|codex|all`.
- **AI Agent Integration Guide**: added `docs/skill_guide.md`.

### Changed
- Minimum Python version raised to **Python 3.10+** (aligned with GitHub Actions
  Ubuntu 26.04 matrix: Python 3.10–3.13).
- Default data source changed from `"spider"` to `"auto"` smart multi-source
  routing; explicit source selection remains fully backward-compatible.
- Cache and log paths default to `~/.yquoter/` with zero import-time cwd side
  effects and Windows-safe path segment sanitization (`NYSE:JPM`).

### Fixed
- Fixed environment variable precedence (`os.environ > .env > defaults`) in
  `core/config.py` and L2 CSV dtype preservation for leading-zero stock codes.
- Fixed real vendor API base URLs and `*_MODEL` overrides in `llm/gateway.py`,
  genuine Chinese prompts in `llm/prompts.py`, market currency formatting and
  Markdown-to-HTML rendering in `reporting/engine.py`, and Eastmoney US
  `NYSE:` / `AMEX:` / `106.` prefix handling.

---

## [0.4.2] — 2026-05-13

### Added
- **Chart renderer plugin system**: new ``chart_renderer.py`` module with
  pluggable ``ChartRenderer`` protocol, string-keyed registry, and
  auto-resolution logic.
- **Three built-in chart backends**:
  - ``MatplotlibRenderer``: high-quality PNG via mplfinance (optional).
  - ``SvgRenderer``: zero-dependency pure-Python SVG output (always available).
  - ``PlotlyRenderer``: interactive HTML with hover/zoom/pan, plus static
    PNG via kaleido (optional).
- **``ReportConfig`` dataclass**: ``output_format`` (markdown/html),
  ``chart_backend`` (auto/matplotlib/svg/plotly), ``output_dir``,
  ``llm_provider``.  Backward-compatible — ``get_report()`` without config
  works identically.
- **Public API**: ``render_chart()`` for standalone chart rendering,
  ``prepare_chart_data()`` for OHLCV preprocessing, ``register_renderer()``
  for custom chart backend plugins.
- **HTML report output**: ``output_format="html"`` produces a self-contained
  HTML document with embedded charts.
- **``plotly`` extra**: ``pip install yquoter[plotly]`` adds interactive
  chart support.

### Changed
- ``get_report()`` and ``generate_stock_report()`` now accept an optional
  ``config: ReportConfig`` parameter.
- ``_get_plot_as_base64()`` and ``_render_candlestick_svg()`` removed from
  ``reporting.py``; chart rendering delegated to ``chart_renderer``.
- ``docs/plugin_guide.md`` expanded with Chart Renderer Plugins section.

---

## [0.4.1] — 2026-05-11

### Fixed
- **Cache key source isolation** (P0): cache keys now include the source name,
  preventing cross-source cache poisoning when switching between data sources.
  L2 file paths are prefixed with the source name (`.cache/{source}/{market}/...`).
- **`register_source` accepts DataSource instances**: the function now supports
  both `register_source(name, DataSource())` and the legacy
  `register_source(name, func_type, func)` forms.
- **Indicators respect the plugin system**: all indicator functions now accept
  a `source` parameter and pass it through to the data-fetch layer, so custom
  data sources are used for indicator calculations.
- **MCP Server async dispatch**: data tools now call async dispatch functions
  directly instead of wrapping sync calls in a thread pool, eliminating the
  double async wrapping (async handler → thread pool → asyncio.run_until_complete
  → async spider).
- **Stock resolves source once**: `Stock.__init__` now resolves the data source
  immediately and caches the `DataSource` instance, instead of re-resolving on
  every method call.

### Changed
- MCP Server tools accept an optional `source` parameter for data source selection.
- Updated `examples/plugin_example.py` to use `register_source(name, DataSource())` form.

---

## [0.4.0] — 2026-05-09

### Added
- **MCP Tool layer**: 12 tools via `yquoter[server]` (`mcp>=1.27`)
  - Data query: stock_history, stock_realtime, stock_profile, stock_factors, stock_financials
  - Technical indicators: stock_ma, stock_rsi, stock_bollinger, stock_volatility, stock_max_drawdown
  - AI + report: stock_report, ai_analyze
- Async thread-pool dispatch for spider event-loop safety
- Logging redirected to stderr for clean MCP stdio communication

### Added (previous unreleased items)
- CHANGELOG.md, CONTRIBUTING.md, and plugin developer guide
- Full type annotations across modules (97.8% coverage)

---

## [0.3.3] — 2026-05-09

### Added
- **Test infrastructure**: 93 pytest tests across 7 test files, all
  network-independent (MockDataSource pattern)
- **CI pipeline**: pytest + coverage alongside flake8 in GitHub Actions
- **Plugin discovery**: ``discover_plugins()`` via ``importlib.metadata``
  ``entry_points``; auto-registers third-party DataSources on import
- **Spider entry point**: ``pyproject.toml`` declares ``spider`` plugin

### Fixed
- ``calc_indicator()`` in ``indicators.py`` now correctly handles
  ``real_start`` when both ``df`` and ``start``/``end`` are provided
- CI workflow order: pytest now runs after ``pip install -e .``

---

## [0.3.2] — 2026-05-08

### Added
- **DataSource plugin architecture**: ``DataSource`` ABC in
  ``plugin_base.py`` with 5 sync + 4 async methods, capability
  properties (``supported_types``, ``supports_batch_realtime``)
- **SpiderDataSource**: wraps all Eastmoney spider functions as a
  DataSource plugin
- **TushareDataSource**: wraps TuShare Pro API as a DataSource plugin
  (history + realtime only)
- **DynamicDataSource**: backward-compatible adapter for legacy
  ``register_source()`` callables
- **Multi-level cache**: L1 in-memory LRU with per-data-type TTL and
  entry limits; L2 file cache with TTL expiry (backward-compatible with
  existing CSV files)
- **Cache for async path**: ``_aget_stock_*`` now share L1+L2 cache,
  making report re-generation 10x faster
- **Thread safety**: all cache operations protected by
  ``threading.Lock``

### Fixed
- ``TushareDataSource.get_history()`` now maps ``trade_date`` to
  ``date`` for Yquoter column standardisation
- ``get_stock_realtime_tushare()``: ``datetime.now()`` → ``datetime.datetime.now()``
- ``reporting.py`` async path: ``source`` parameter now correctly
  forwarded to ``asyncio.gather`` calls (was silently ignored)
- Built-in source override protection: ``register_source("spider", ...)``
  creates ``spider_custom`` instead of modifying the built-in source

---

## [0.3.1] — 2025-??

### Added
- **Async concurrent architecture**: ``asyncio.gather`` for report
  generation (up to 2.5x speedup)
- **LLM Gateway**: multi-provider AI analysis supporting DeepSeek,
  OpenAI, Claude, Qwen, Kimi, Gemini with automatic fallback
- **Multi-market support**: unified interface for CN, HK, US
- ``Stock.get_report(language, llm_provider)`` for AI-powered reports

---

## [0.3.0] — 2025-??

### Added
- **Object-oriented design**: ``Stock`` class as primary API
- Chained-style API: ``Stock("cn", "600519").get_history()``
- Backward-compatibility wrappers in ``compat.py`` (deprecated)

---

## [0.2.0] — 2025-??

### Added
- Technical indicators (MA, RSI, BOLL, RV, max drawdown, volume ratio)
- File-based LRU cache for K-line history
- ``register_source`` / ``set_default_source`` API
- Tushare integration (optional)

---

## [0.1.0] — 2025

### Added
- Initial release
- Basic stock history fetching
- Eastmoney spider data source
- CN market support

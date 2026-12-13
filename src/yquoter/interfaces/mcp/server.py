# yquoter/interfaces/mcp/server.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""MCP (Model Context Protocol) server exposing 17 Yquoter tools to AI agents.

All tools route strictly through Yquoter's unified multi-source dispatcher and
SDK layers, include data-source provenance in responses, and emit logs only to
``sys.stderr`` so stdout stays reserved for JSON-RPC stdio traffic.
"""

import asyncio
import json
import logging
import sys
from typing import Optional

from yquoter.core.logger import setup_logging
from yquoter.interfaces.sdk import Stock
from yquoter.llm.gateway import get_llm_gateway
from yquoter.reporting.engine import ReportConfig
from yquoter.sources.dispatcher import (
    _aget_stock_factors,
    _aget_stock_filings,
    _aget_stock_financials,
    _aget_stock_history,
    _aget_stock_news,
    _aget_stock_profile,
    _aget_stock_realtime,
    _asearch_symbols,
)
from yquoter.sources.registry import (
    _SOURCE_REGISTRY,
    get_default_source,
    list_sources_status,
)

# Keep stdout completely clean for MCP JSON-RPC stdio transport.
logging.basicConfig(
    stream=sys.stderr,
    format="%(asctime)s [%(levelname)s] %(name)s:%(message)s",
    level=logging.WARNING,
    force=True,
)
setup_logging(level=logging.WARNING)

_COMPACT_HISTORY = [
    "date", "open", "high", "low", "close", "vol", "change%", "turnover%",
]
_COMPACT_REALTIME = [
    "code", "name", "latest", "close", "change%", "vol", "amount",
    "pe", "pb", "total_mv", "circ_mv",
]
_COMPACT_PROFILE = [
    "CODE", "NAME", "INDUSTRY", "MAIN_BUSINESS", "LISTING_DATE", "CIK", "EXCHANGE",
]
_COMPACT_FACTORS = [
    "TRADE_DATE", "SECURITY_CODE",
    "PE_TTM", "PE_FWD", "PB_MRQ", "PS_TTM", "PCF_OCF_TTM", "PEG_CAR", "MARKET_CAP",
]

# Offline fallback index for quick CN/HK/US resolution when live search is unused.
_STOCK_INDEX: list[dict] = [
    {"code": "600519", "name": "贵州茅台", "market": "cn"},
    {"code": "000858", "name": "五粮液", "market": "cn"},
    {"code": "600036", "name": "招商银行", "market": "cn"},
    {"code": "601318", "name": "中国平安", "market": "cn"},
    {"code": "000333", "name": "美的集团", "market": "cn"},
    {"code": "002415", "name": "海康威视", "market": "cn"},
    {"code": "300750", "name": "宁德时代", "market": "cn"},
    {"code": "600900", "name": "长江电力", "market": "cn"},
    {"code": "601857", "name": "中国石油", "market": "cn"},
    {"code": "600276", "name": "恒瑞医药", "market": "cn"},
    {"code": "000651", "name": "格力电器", "market": "cn"},
    {"code": "002594", "name": "比亚迪", "market": "cn"},
    {"code": "688981", "name": "中芯国际", "market": "cn"},
    {"code": "601166", "name": "兴业银行", "market": "cn"},
    {"code": "600030", "name": "中信证券", "market": "cn"},
    {"code": "000001", "name": "平安银行", "market": "cn"},
    {"code": "601398", "name": "工商银行", "market": "cn"},
    {"code": "601288", "name": "农业银行", "market": "cn"},
    {"code": "600585", "name": "海螺水泥", "market": "cn"},
    {"code": "002714", "name": "牧原股份", "market": "cn"},
    {"code": "603259", "name": "药明康德", "market": "cn"},
    {"code": "601899", "name": "紫金矿业", "market": "cn"},
    {"code": "600809", "name": "山西汾酒", "market": "cn"},
    {"code": "000568", "name": "泸州老窖", "market": "cn"},
    {"code": "300059", "name": "东方财富", "market": "cn"},
    {"code": "688111", "name": "金山办公", "market": "cn"},
    {"code": "600050", "name": "中国联通", "market": "cn"},
    {"code": "00700", "name": "腾讯控股", "market": "hk"},
    {"code": "09988", "name": "阿里巴巴", "market": "hk"},
    {"code": "03690", "name": "美团", "market": "hk"},
    {"code": "09618", "name": "京东集团", "market": "hk"},
    {"code": "01810", "name": "小米集团", "market": "hk"},
    {"code": "AAPL", "name": "Apple Inc.", "market": "us"},
    {"code": "MSFT", "name": "Microsoft Corporation", "market": "us"},
    {"code": "GOOGL", "name": "Alphabet Inc.", "market": "us"},
    {"code": "AMZN", "name": "Amazon.com Inc.", "market": "us"},
    {"code": "NVDA", "name": "NVIDIA Corporation", "market": "us"},
    {"code": "TSLA", "name": "Tesla Inc.", "market": "us"},
    {"code": "META", "name": "Meta Platforms Inc.", "market": "us"},
]


def _ok(data: list | dict | str, **extra) -> str:
    body = {"status": "ok", "data": data}
    body.update({k: v for k, v in extra.items() if v is not None})
    return json.dumps(body, default=str, ensure_ascii=False)


def _err(exc: Exception) -> str:
    return json.dumps({"status": "error", "error": f"{type(exc).__name__}: {exc}"})


def _compact_df(df, columns: list[str], limit: int = 0):
    available = [c for c in columns if c in df.columns]
    subset = df[available] if available else df
    if limit and len(subset) > limit:
        subset = subset.head(limit)
    return subset


def _stock(market: str, code: str, source: Optional[str] = None) -> Stock:
    return Stock(market=market, code=code, loader=source)


# ----------------------------------------------------------------------
# Tool handler implementations (directly testable without MCP transport)
# ----------------------------------------------------------------------


async def stock_search(
    query: str,
    market: Optional[str] = None,
    limit: int = 10,
    source: Optional[str] = None,
) -> str:
    """Search symbols via live DataSource plugins with local fallback index."""
    # Prefer live symbol search (e.g., SEC EDGAR for US) when explicitly requested
    # or for US/unspecified queries, falling back gracefully to static index.
    if source is not None or market in (None, "us"):
        try:
            df = await _asearch_symbols(query=query, market=market, limit=limit, source=source)
            if df is not None and not df.empty:
                records = json.loads(df.to_json(orient="records", default_handler=str))
                return _ok(
                    records,
                    count=len(records),
                    data_source=df.attrs.get("source"),
                )
        except Exception:
            if source is not None:
                # If caller explicitly asked for a source, surface empty fallback below.
                pass

    q = query.lower().strip()
    results = [
        entry
        for entry in _STOCK_INDEX
        if (not market or entry["market"] == market.lower())
        and (q in entry["code"].lower() or q in entry["name"].lower())
    ][:limit]
    if not results:
        results = [{"hint": f"No matches for '{query}'. Try a code prefix or company name."}]
    return _ok(results, count=len(results), data_source="static_index")


async def yquoter_status() -> str:
    """Report active data sources, readiness status, and LLM providers."""
    gw = await asyncio.to_thread(get_llm_gateway)
    return _ok({
        "default_source": get_default_source(),
        "available_sources": sorted(_SOURCE_REGISTRY.keys()),
        "sources_detail": list_sources_status(),
        "llm_available": gw.is_available(),
        "llm_providers": list(gw.list_providers()) if gw.is_available() else [],
    })


async def stock_history(
    market: str,
    code: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    klt: int = 101,
    compact: bool = True,
    limit: int = 0,
    source: Optional[str] = None,
) -> str:
    """Fetch historical K-line data."""
    try:
        df = await _aget_stock_history(
            market, code, start=start_date, end=end_date, klt=klt, source=source
        )
        total = len(df) if df is not None else 0
        if df is None or df.empty:
            return _ok([], total=0, hint="No history data returned.")
        data_source = df.attrs.get("source")
        if compact:
            df = _compact_df(df, _COMPACT_HISTORY, limit)
        elif limit:
            df = df.head(limit)
        records = json.loads(df.to_json(orient="records", date_format="iso", default_handler=str))
        return _ok(
            records,
            market=market,
            code=code,
            klt=klt,
            fqt=1,
            adjust="forward",
            total=total,
            returned=len(records),
            data_source=data_source,
        )
    except Exception as exc:
        return _err(exc)


async def stock_realtime(
    market: str,
    code: str,
    compact: bool = True,
    source: Optional[str] = None,
) -> str:
    """Fetch real-time quotes for a single stock."""
    try:
        df = await _aget_stock_realtime(market, code, source=source)
        if df is None or df.empty:
            return _ok([], total=0, hint="No data returned; market may be closed or code invalid.")
        data_source = df.attrs.get("source")
        if compact:
            df = _compact_df(df, _COMPACT_REALTIME)
        records = json.loads(df.to_json(orient="records", date_format="iso", default_handler=str))
        return _ok(records, total=len(records), data_source=data_source)
    except Exception as exc:
        return _err(exc)


async def stock_realtime_batch(
    market: str,
    codes: str,
    compact: bool = True,
    source: Optional[str] = None,
) -> str:
    """Fetch real-time quotes for multiple comma-separated symbols via dispatcher."""
    try:
        code_list = [c.strip() for c in codes.split(",") if c.strip()]
        if not code_list:
            return _err(ValueError("No valid codes provided."))
        df = await _aget_stock_realtime(market, code_list, source=source)
        if df is None or df.empty:
            return _ok([], total=0, hint="No data returned; market may be closed or codes invalid.")
        data_source = df.attrs.get("source")
        if compact:
            df = _compact_df(df, _COMPACT_REALTIME)
        records = json.loads(df.to_json(orient="records", date_format="iso", default_handler=str))
        return _ok(records, total=len(records), data_source=data_source)
    except Exception as exc:
        return _err(exc)


async def stock_profile(market: str, code: str, source: Optional[str] = None) -> str:
    """Fetch company profile metadata."""
    try:
        df = await _aget_stock_profile(market, code, source=source)
        if df is None or df.empty:
            return _ok([], total=0, hint="No profile data returned.")
        data_source = df.attrs.get("source")
        df = _compact_df(df, _COMPACT_PROFILE)
        records = json.loads(df.to_json(orient="records", date_format="iso", default_handler=str))
        return _ok(records, data_source=data_source)
    except Exception as exc:
        return _err(exc)


async def stock_factors(
    market: str,
    code: str,
    trade_date: str,
    compact: bool = True,
    source: Optional[str] = None,
) -> str:
    """Fetch valuation factor metrics for a trading date."""
    try:
        df = await _aget_stock_factors(market, code, trade_date=trade_date, source=source)
        if df is None or df.empty:
            return _ok([], total=0, hint=f"No factor data for {trade_date}. May be a non-trading day.")
        data_source = df.attrs.get("source")
        if compact:
            df = _compact_df(df, _COMPACT_FACTORS)
        records = json.loads(df.to_json(orient="records", date_format="iso", default_handler=str))
        return _ok(records, data_source=data_source)
    except Exception as exc:
        return _err(exc)


async def stock_financials(
    market: str,
    code: str,
    end_day: str = "",
    report_type: str = "LRB",
    limit: int = 4,
    source: Optional[str] = None,
) -> str:
    """Fetch financial statements (Eastmoney for CN, SEC EDGAR / yfinance for US)."""
    try:
        df = await _aget_stock_financials(
            market, code, end_day=end_day, report_type=report_type, limit=limit, source=source
        )
        if df is None or df.empty:
            return _ok([], total=0, hint="No financial data returned.")
        data_source = df.attrs.get("source")
        records = json.loads(df.to_json(orient="records", date_format="iso", default_handler=str))
        return _ok(records, total=len(records), data_source=data_source)
    except Exception as exc:
        return _err(exc)


async def stock_filings(
    market: str,
    code: str,
    form_types: Optional[str] = None,
    limit: int = 10,
    source: Optional[str] = None,
) -> str:
    """Fetch regulatory filings (e.g., SEC 10-K, 10-Q, 8-K for US equities).

    Args:
        market: Market code (e.g., ``"us"``).
        code: Stock ticker symbol.
        form_types: Optional comma-separated form filter (e.g., ``"10-K,10-Q,8-K"``).
        limit: Maximum number of filings to return.
        source: Optional data source override.
    """
    try:
        forms = [f.strip().upper() for f in form_types.split(",") if f.strip()] if form_types else None
        df = await _aget_stock_filings(
            market, code, form_types=forms, limit=limit, source=source
        )
        if df is None or df.empty:
            return _ok([], total=0, hint="No regulatory filings found.")
        data_source = df.attrs.get("source")
        records = json.loads(df.to_json(orient="records", date_format="iso", default_handler=str))
        return _ok(records, total=len(records), data_source=data_source)
    except Exception as exc:
        return _err(exc)


async def stock_news(
    market: str,
    code: str,
    limit: int = 10,
    source: Optional[str] = None,
) -> str:
    """Fetch recent news headlines and URLs for a stock."""
    try:
        df = await _aget_stock_news(market, code, limit=limit, source=source)
        if df is None or df.empty:
            return _ok([], total=0, hint="No news items returned.")
        data_source = df.attrs.get("source")
        records = json.loads(df.to_json(orient="records", date_format="iso", default_handler=str))
        return _ok(records, total=len(records), data_source=data_source)
    except Exception as exc:
        return _err(exc)


async def stock_ma(
    market: str,
    code: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    n: int = 20,
    limit: int = 10,
    source: Optional[str] = None,
) -> str:
    """Calculate N-period Moving Average."""
    try:
        df = await asyncio.to_thread(
            _stock(market, code, source=source).get_ma,
            start_date=start_date, end_date=end_date, n=n,
        )
        total = len(df)
        ma_col = f"MA{n}"
        cols = [c for c in ("date", "close", ma_col) if c in df.columns]
        subset = df[cols].tail(limit) if limit else df[cols]
        records = json.loads(subset.to_json(orient="records", date_format="iso", default_handler=str))
        return _ok(records, total=total, returned=len(records), indicator=ma_col)
    except Exception as exc:
        return _err(exc)


async def stock_rsi(
    market: str,
    code: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    n: int = 14,
    limit: int = 10,
    source: Optional[str] = None,
) -> str:
    """Calculate N-period RSI."""
    try:
        df = await asyncio.to_thread(
            _stock(market, code, source=source).get_rsi,
            start_date=start_date, end_date=end_date, n=n,
        )
        total = len(df)
        rsi_col = f"RSI{n}"
        cols = [c for c in ("date", "close", rsi_col) if c in df.columns]
        subset = df[cols].tail(limit) if limit else df[cols]
        records = json.loads(subset.to_json(orient="records", date_format="iso", default_handler=str))
        return _ok(records, total=total, returned=len(records), indicator=rsi_col)
    except Exception as exc:
        return _err(exc)


async def stock_bollinger(
    market: str,
    code: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    n: int = 20,
    limit: int = 10,
    source: Optional[str] = None,
) -> str:
    """Calculate N-period Bollinger Bands."""
    try:
        df = await asyncio.to_thread(
            _stock(market, code, source=source).get_boll,
            start_date=start_date, end_date=end_date, n=n,
        )
        total = len(df)
        cols = [c for c in ("date", "close", "upper", "mid", "lower") if c in df.columns]
        subset = df[cols].tail(limit) if limit else df[cols]
        records = json.loads(subset.to_json(orient="records", date_format="iso", default_handler=str))
        return _ok(records, total=total, returned=len(records), indicator=f"BOLL{n}")
    except Exception as exc:
        return _err(exc)


async def stock_volatility(
    market: str,
    code: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    n: int = 20,
    limit: int = 10,
    source: Optional[str] = None,
) -> str:
    """Calculate N-period rolling volatility."""
    try:
        df = await asyncio.to_thread(
            _stock(market, code, source=source).get_rv,
            start_date=start_date, end_date=end_date, n=n,
        )
        total = len(df)
        rv_col = f"RV{n}"
        cols = [c for c in ("date", "close", rv_col) if c in df.columns]
        subset = df[cols].tail(limit) if limit else df[cols]
        records = json.loads(subset.to_json(orient="records", date_format="iso", default_handler=str))
        return _ok(records, total=total, returned=len(records), indicator=rv_col)
    except Exception as exc:
        return _err(exc)


async def stock_max_drawdown(
    market: str,
    code: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    source: Optional[str] = None,
) -> str:
    """Calculate maximum drawdown and recovery metrics."""
    try:
        result = await asyncio.to_thread(
            _stock(market, code, source=source).get_max_drawdown,
            start_date=start_date, end_date=end_date,
        )
        return _ok(result)
    except Exception as exc:
        return _err(exc)


async def stock_report(
    market: str,
    code: str,
    start: Optional[str] = None,
    end: Optional[str] = None,
    language: str = "cn",
    llm_provider: Optional[str] = None,
    output_format: str = "markdown",
    chart_backend: str = "auto",
    source: Optional[str] = None,
) -> str:
    """Generate a Markdown or HTML stock analysis report."""
    try:
        cfg = ReportConfig(
            language=language,
            output_format=output_format,
            chart_backend=chart_backend,
            llm_provider=llm_provider,
        )
        report = await asyncio.to_thread(
            _stock(market, code, source=source).get_report,
            start=start, end=end, config=cfg,
        )
        return _ok(report, format=output_format)
    except Exception as exc:
        return _err(exc)


async def ai_analyze(
    user_prompt: str,
    system_prompt: Optional[str] = None,
    provider_name: Optional[str] = None,
    temperature: float = 0.3,
) -> str:
    """Run AI analysis via the multi-provider LLM gateway."""
    try:
        gateway = await asyncio.to_thread(get_llm_gateway)
        if not gateway.is_available():
            return _err(
                RuntimeError("No LLM provider configured. Set DEEPSEEK_API_KEY or similar env var.")
            )
        result = await asyncio.to_thread(
            gateway.analyze,
            system_prompt=system_prompt or "You are a financial analyst.",
            user_prompt=user_prompt,
            provider_name=provider_name,
            temperature=temperature,
        )
        return _ok(result or "(empty response)")
    except Exception as exc:
        return _err(exc)


def create_mcp_server():
    """Instantiate and register all 17 Yquoter tools on an MCP server.

    Supports both ``mcp >= 2.0`` (``MCPServer``) and ``mcp 1.x`` (``FastMCP``).
    """
    try:
        from mcp.server.mcpserver import MCPServer as _ServerCls
    except ModuleNotFoundError:
        from mcp.server.fastmcp import FastMCP as _ServerCls

    server = _ServerCls(
        "Yquoter",
        instructions=(
            "Cross-market financial data & analysis toolkit supporting CN, HK, and US stocks "
            "with automatic multi-source routing (SEC EDGAR, Alpaca, yfinance, Tushare, spider). "
            "Use stock_search to look up codes by name or code fragment."
        ),
    )
    tool_specs = [
        (stock_search, "Search stock codes by company name, ticker prefix, or market."),
        (yquoter_status, "Report active data sources, readiness hints, and LLM provider status."),
        (stock_history, "Fetch historical OHLCV K-line data across CN/HK/US markets."),
        (stock_realtime, "Fetch real-time quote snapshot for a single stock."),
        (stock_realtime_batch, "Fetch real-time quotes for multiple comma-separated symbols."),
        (stock_profile, "Fetch company profile: name, industry, listing date, description."),
        (stock_factors, "Fetch valuation factors (PE, PB, PS, market cap) for a trading date."),
        (stock_financials, "Fetch financial statements (SEC EDGAR XBRL for US, Eastmoney for CN)."),
        (stock_filings, "Fetch regulatory filings such as SEC 10-K, 10-Q, and 8-K with URLs."),
        (stock_news, "Fetch recent stock news headlines, publishers, and links."),
        (stock_ma, "Calculate N-period Moving Average."),
        (stock_rsi, "Calculate N-period Relative Strength Index (RSI)."),
        (stock_bollinger, "Calculate N-period Bollinger Bands."),
        (stock_volatility, "Calculate N-period rolling volatility of log returns."),
        (stock_max_drawdown, "Calculate maximum drawdown and recovery metrics."),
        (stock_report, "Generate a Markdown or HTML stock report with chart and optional AI."),
        (ai_analyze, "Run AI analysis via the configured multi-provider LLM gateway."),
    ]
    for fn, desc in tool_specs:
        server.tool(description=desc)(fn)
    return server


def main() -> None:
    """Run the Yquoter MCP server over stdio transport."""
    create_mcp_server().run(transport="stdio")


if __name__ == "__main__":
    main()

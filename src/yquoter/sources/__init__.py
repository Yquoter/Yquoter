# yquoter/sources/__init__.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Data source plugin abstraction, registry, multi-source router, and built-in plugins."""

from yquoter.sources.alpaca import AlpacaDataSource
from yquoter.sources.base import DataSource
from yquoter.sources.dispatcher import (
    _aget_stock_factors,
    _aget_stock_filings,
    _aget_stock_financials,
    _aget_stock_history,
    _aget_stock_news,
    _aget_stock_profile,
    _aget_stock_realtime,
    _asearch_symbols,
    _get_stock_factors,
    _get_stock_filings,
    _get_stock_financials,
    _get_stock_history,
    _get_stock_news,
    _get_stock_profile,
    _get_stock_realtime,
    _search_symbols,
)
from yquoter.sources.registry import (
    DynamicDataSource,
    _DEFAULT_SOURCE,
    _SOURCE_REGISTRY,
    _UNAVAILABLE_SOURCES,
    _resolve_source,
    discover_plugins,
    get_default_source,
    list_sources_status,
    register_builtin_source,
    register_source,
    set_default_source,
)
from yquoter.sources.router import (
    DEFAULT_ROUTES,
    SourceRouter,
    get_router,
    resolve_candidates,
    set_source_route,
)
from yquoter.sources.sec_edgar import SecEdgarDataSource
from yquoter.sources.spider import SpiderDataSource
from yquoter.sources.yfinance import YFinanceDataSource

# Register built-in sources once on package load (one-way import; zero network I/O).
for _builtin in (
    SpiderDataSource(),
    SecEdgarDataSource(),
    AlpacaDataSource(),
    YFinanceDataSource(),
):
    if _builtin.name not in _SOURCE_REGISTRY:
        register_builtin_source(_builtin)

__all__ = [
    "DataSource",
    "DynamicDataSource",
    "SpiderDataSource",
    "SecEdgarDataSource",
    "AlpacaDataSource",
    "YFinanceDataSource",
    "SourceRouter",
    "DEFAULT_ROUTES",
    "get_router",
    "set_source_route",
    "resolve_candidates",
    "discover_plugins",
    "get_default_source",
    "list_sources_status",
    "register_builtin_source",
    "register_source",
    "set_default_source",
]

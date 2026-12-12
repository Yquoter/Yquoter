# yquoter/__init__.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Yquoter: A unified financial data interface and analysis toolkit for CN/HK/US markets."""

import logging
from typing import Optional

__version__ = "0.4.2"
__author__ = "Yquoter Team"
__email__ = "yodeeshi@gmail.com"

from yquoter.core.config import get_newest_df_path
from yquoter.core.exceptions import TuShareNotImportableError
from yquoter.core.logger import enable_file_logging, get_logger, setup_logging

# Configure stderr logging with zero disk side effects on package import.
setup_logging(level=logging.WARNING)
logger = get_logger(__name__)

from yquoter.interfaces.compat import (
    generate_stock_report,
    get_boll_n,
    get_ma_n,
    get_max_drawdown,
    get_rsi_n,
    get_rv_n,
    get_stock_factors,
    get_stock_financials,
    get_stock_history,
    get_stock_profile,
    get_stock_realtime,
    get_vol_ratio,
)
from yquoter.interfaces.sdk import Stock, search_symbols
from yquoter.llm.gateway import (
    LLMError,
    LLMGateway,
    LLMNotAvailableError,
    LLMResponseError,
    get_llm_gateway,
    normalize_provider_name,
)
from yquoter.reporting.engine import ReportConfig, prepare_chart_data, render_chart
from yquoter.reporting.renderers import register_renderer
from yquoter.sources import (
    DataSource,
    SourceRouter,
    discover_plugins,
    get_router,
    list_sources_status,
    register_source,
    set_default_source,
    set_source_route,
)


def init_cache_manager(
    max_entries: int = 50,
    l1_ttl: Optional[dict[str, int]] = None,
    l1_max_entries: Optional[dict[str, int]] = None,
    l2_ttl: Optional[dict[str, int]] = None,
) -> None:
    """Initialize or reconfigure the multi-level L1/L2 cache manager."""
    from yquoter.core.cache import get_manager, set_max_cache_entries

    set_max_cache_entries(max_entries)
    get_manager().initialize(
        l1_ttl=l1_ttl,
        l1_max_entries=l1_max_entries,
        l2_ttl=l2_ttl,
    )


def init_tushare(token: Optional[str] = None) -> None:
    """Initialize and register the optional TuShare Pro data source."""
    try:
        from yquoter.sources.tushare import init_tushare as _ts_init

        _ts_init(token)
    except TuShareNotImportableError:
        logger.error(
            "Tushare library not found. Install it with: pip install yquoter[tushare]"
        )
        raise


# Discover installed third-party DataSource entry points (in-memory only).
try:
    discover_plugins()
except Exception as exc:
    logger.warning("Plugin discovery failed: %s", exc)


__all__ = [
    "register_source",
    "set_default_source",
    "set_source_route",
    "get_router",
    "SourceRouter",
    "list_sources_status",
    "discover_plugins",
    "init_tushare",
    "init_cache_manager",
    "enable_file_logging",
    "Stock",
    "search_symbols",
    "DataSource",
    # LLM
    "get_llm_gateway",
    "LLMGateway",
    "LLMError",
    "LLMNotAvailableError",
    "LLMResponseError",
    "normalize_provider_name",
    # Reporting
    "ReportConfig",
    "render_chart",
    "prepare_chart_data",
    "register_renderer",
    # Legacy compat API
    "get_stock_history",
    "get_stock_realtime",
    "get_stock_factors",
    "get_stock_profile",
    "get_stock_financials",
    "get_ma_n",
    "get_boll_n",
    "get_max_drawdown",
    "get_vol_ratio",
    "get_newest_df_path",
    "get_rsi_n",
    "get_rv_n",
    "generate_stock_report",
]

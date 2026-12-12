# yquoter/mcp_server.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Backward-compatible runnable entrypoint for ``python -m yquoter.mcp_server``."""

from yquoter.interfaces.mcp.server import (
    ai_analyze,
    create_mcp_server,
    main,
    stock_bollinger,
    stock_factors,
    stock_filings,
    stock_financials,
    stock_history,
    stock_ma,
    stock_max_drawdown,
    stock_news,
    stock_profile,
    stock_realtime,
    stock_realtime_batch,
    stock_report,
    stock_rsi,
    stock_search,
    stock_volatility,
    yquoter_status,
)

__all__ = [
    "create_mcp_server",
    "main",
    "stock_search",
    "yquoter_status",
    "stock_history",
    "stock_realtime",
    "stock_realtime_batch",
    "stock_profile",
    "stock_factors",
    "stock_financials",
    "stock_filings",
    "stock_news",
    "stock_ma",
    "stock_rsi",
    "stock_bollinger",
    "stock_volatility",
    "stock_max_drawdown",
    "stock_report",
    "ai_analyze",
]

if __name__ == "__main__":
    main()

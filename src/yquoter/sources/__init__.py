# yquoter/sources/__init__.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Data source plugin abstraction, registry, dispatch, and built-in plugins."""

from yquoter.sources.base import DataSource
from yquoter.sources.dispatcher import (
    _aget_stock_factors,
    _aget_stock_financials,
    _aget_stock_history,
    _aget_stock_profile,
    _aget_stock_realtime,
    _get_stock_factors,
    _get_stock_financials,
    _get_stock_history,
    _get_stock_profile,
    _get_stock_realtime,
)
from yquoter.sources.registry import (
    DynamicDataSource,
    _DEFAULT_SOURCE,
    _SOURCE_REGISTRY,
    _UNAVAILABLE_SOURCES,
    _resolve_source,
    discover_plugins,
    get_default_source,
    register_builtin_source,
    register_source,
    set_default_source,
)
from yquoter.sources.spider import SpiderDataSource

# Register the built-in spider source once on package load (one-way import:
# sources.__init__ -> spider & registry; registry itself stays decoupled).
if "spider" not in _SOURCE_REGISTRY:
    register_builtin_source(SpiderDataSource())

__all__ = [
    "DataSource",
    "DynamicDataSource",
    "SpiderDataSource",
    "discover_plugins",
    "get_default_source",
    "register_builtin_source",
    "register_source",
    "set_default_source",
]

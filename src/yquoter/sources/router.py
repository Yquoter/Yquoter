# yquoter/sources/router.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Market- and data-type-aware multi-source routing and fallback engine.

Replaces single-source hardcoding with declarative priority chains per
``(market, data_type)``. Unconfigured or uninstalled optional sources are
transparently skipped during automatic routing, while explicit source requests
bypass the router to prevent unexpected drift.
"""

from typing import Dict, List, Optional, Tuple, Union

from yquoter.core.exceptions import DataSourceError
from yquoter.core.logger import get_logger
from yquoter.sources.base import DataSource
from yquoter.sources.registry import (
    _SOURCE_REGISTRY,
    _resolve_source,
    get_default_source,
)

logger = get_logger(__name__)

# Default priority order per (market, data_type).
# Compliant official APIs lead whenever configured; free/fallback sources follow.
DEFAULT_ROUTES: Dict[Tuple[str, str], List[str]] = {
    # --- US Equities ---
    ("us", "history"): ["alpaca", "yfinance", "spider"],
    ("us", "realtime"): ["alpaca", "yfinance", "spider"],
    ("us", "profile"): ["yfinance", "sec_edgar", "spider"],
    ("us", "factors"): ["yfinance"],
    ("us", "financials"): ["sec_edgar", "yfinance"],
    ("us", "filings"): ["sec_edgar"],
    ("us", "news"): ["yfinance"],
    ("us", "search"): ["sec_edgar", "yfinance"],
    # --- Hong Kong Equities ---
    ("hk", "history"): ["yfinance", "spider"],
    ("hk", "realtime"): ["yfinance", "spider"],
    ("hk", "profile"): ["yfinance", "spider"],
    ("hk", "factors"): ["yfinance"],
    ("hk", "financials"): ["yfinance"],
    ("hk", "news"): ["yfinance"],
    ("hk", "search"): ["yfinance"],
    # --- China A-Shares ---
    ("cn", "history"): ["tushare", "yfinance", "spider"],
    ("cn", "realtime"): ["tushare", "spider"],
    ("cn", "profile"): ["spider", "yfinance"],
    ("cn", "factors"): ["spider", "yfinance"],
    ("cn", "financials"): ["spider", "yfinance"],
    ("cn", "news"): ["yfinance"],
    ("cn", "search"): ["yfinance"],
    # --- Wildcard / cross-market search ---
    ("*", "search"): ["sec_edgar", "yfinance"],
}


class SourceRouter:
    """Priority-ordered data source router supporting custom per-market rules."""

    def __init__(self, routes: Optional[Dict[Tuple[str, str], List[str]]] = None) -> None:
        self._routes: Dict[Tuple[str, str], List[str]] = {
            k: list(v) for k, v in (routes if routes is not None else DEFAULT_ROUTES).items()
        }

    def set_route(self, market: str, data_type: str, source_names: List[str]) -> None:
        """Override the priority chain for a ``(market, data_type)`` pair."""
        self._routes[(market.lower(), data_type.lower())] = [s.lower() for s in source_names]

    def get_route(self, market: str, data_type: str) -> List[str]:
        """Return configured priority names for ``(market, data_type)``."""
        m = (market or "*").lower()
        dt = data_type.lower()
        if (m, dt) in self._routes:
            return list(self._routes[(m, dt)])
        if ("*", dt) in self._routes:
            return list(self._routes[("*", dt)])
        return []

    def reset_routes(self) -> None:
        """Restore the built-in default route table."""
        self._routes = {k: list(v) for k, v in DEFAULT_ROUTES.items()}

    def resolve(self, market: Optional[str], data_type: str) -> List[DataSource]:
        """Return all currently available DataSource candidates in priority order.

        Candidates are filtered by registry presence, capability support
        (``data_type in src.supported_types``), market support, and runtime
        availability (``src.is_available()``). Any additional available custom
        registered plugins matching the capability are appended as fallbacks.
        """
        m = (market or "*").lower()
        dt = data_type.lower()
        ordered_names = self.get_route(m, dt)

        candidates: List[DataSource] = []
        seen: set[str] = set()

        def _consider(name: str) -> None:
            if name in seen or name not in _SOURCE_REGISTRY:
                return
            src = _SOURCE_REGISTRY[name]
            if dt not in src.supported_types:
                return
            if m != "*" and m not in src.supported_markets:
                return
            if not src.is_available():
                logger.debug("Skipping unavailable source '%s' for %s/%s", name, m, dt)
                return
            seen.add(name)
            candidates.append(src)

        for name in ordered_names:
            _consider(name)

        # Append any custom third-party plugins not explicitly listed in routes.
        for name in sorted(_SOURCE_REGISTRY.keys()):
            _consider(name)

        return candidates


_router = SourceRouter()


def get_router() -> SourceRouter:
    """Return the module-level :class:`SourceRouter` singleton."""
    return _router


def set_source_route(market: str, data_type: str, sources: List[str]) -> None:
    """Configure custom data source priority order for ``(market, data_type)``."""
    _router.set_route(market, data_type, sources)


def resolve_candidates(
    market: Optional[str],
    data_type: str,
    source: Optional[Union[str, DataSource]] = None,
) -> List[DataSource]:
    """Resolve one or more candidate :class:`DataSource` instances for a request.

    Resolution rules:
        - Explicit :class:`DataSource` instance -> ``[source]`` (strict lock).
        - Explicit non-``"auto"`` string name -> ``[_resolve_source(source)]``
          (strict lock, validates capability and availability).
        - ``"auto"`` or ``None`` when global default is ``"auto"`` ->
          priority list from :func:`get_router`.
        - ``None`` when global default was pinned via ``set_default_source`` ->
          strict lock to that pinned default.

    Raises:
        DataSourceError: If no capable, available source can satisfy the request.
    """
    effective = get_default_source() if source is None else source

    if isinstance(effective, str) and effective.lower() == "auto":
        candidates = _router.resolve(market, data_type)
        if not candidates:
            hints = [
                f"{name}: {_SOURCE_REGISTRY[name].initialization_hint}"
                for name in _router.get_route(market or "*", data_type)
                if name in _SOURCE_REGISTRY and _SOURCE_REGISTRY[name].initialization_hint
            ]
            hint_msg = f" Hints: {'; '.join(hints)}" if hints else ""
            raise DataSourceError(
                f"No available data source supports '{data_type}' for market "
                f"'{market or '*'}'.{hint_msg}"
            )
        return candidates

    src = _resolve_source(effective)
    if data_type not in src.supported_types:
        raise DataSourceError(
            f"Data source '{src.name}' does not support {data_type} data."
        )
    if not src.is_available():
        hint = f" {src.initialization_hint}" if src.initialization_hint else ""
        raise DataSourceError(
            f"Data source '{src.name}' is not available/configured.{hint}"
        )
    return [src]

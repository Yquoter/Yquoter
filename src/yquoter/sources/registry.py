# yquoter/sources/registry.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Data source plugin registry, discovery, and source resolution.

This module intentionally has zero imports of concrete data sources so plugin
registration flows strictly one-way into the registry without circular imports.
"""

from importlib.metadata import entry_points
import inspect
from typing import Any, Callable, Dict, Optional, Union

import pandas as pd

from yquoter.core.exceptions import DataSourceError, ParameterError
from yquoter.core.logger import get_logger
from yquoter.core.utils import _is_interactive_session
from yquoter.sources.base import DataSource

logger = get_logger(__name__)

# Global registry mapping lowercase source names to DataSource instances.
_SOURCE_REGISTRY: Dict[str, DataSource] = {}

# Default data source mode: "auto" enables market-aware SourceRouter fallback.
_DEFAULT_SOURCE: str = "auto"

# Recognized sources that require explicit initialization before registration.
_UNAVAILABLE_SOURCES: Dict[str, str] = {
    "tushare": "Use yquoter.init_tushare(token) to enable the Tushare data source.",
}


class DynamicDataSource(DataSource):
    """Adapter wrapping legacy ``register_source(name, func_type, func)`` callables."""

    def __init__(self, name: str) -> None:
        self._name = name
        self._functions: Dict[str, Callable] = {}

    @property
    def name(self) -> str:
        return self._name

    @property
    def supported_types(self) -> set:
        return set(self._functions.keys())

    def set_function(
        self,
        func_type: str,
        func: Callable,
        overwrite_callback: Optional[Callable[[str, str, str, str], bool]] = None,
    ) -> None:
        """Register a callable for *func_type*, optionally prompting on overwrite."""
        if overwrite_callback and func_type in self._functions:
            old = self._functions[func_type].__name__
            new = func.__name__
            if not overwrite_callback(self._name, func_type, old, new):
                return
        self._functions[func_type] = func

    @staticmethod
    def _call_with_filter(func: Callable, **kwargs) -> Any:
        sig = inspect.signature(func)
        if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
            return func(**kwargs)
        filtered = {k: v for k, v in kwargs.items() if k in sig.parameters}
        return func(**filtered)

    def _dispatch(self, func_type: str, **kwargs) -> pd.DataFrame:
        if func_type not in self._functions:
            raise DataSourceError(
                f"Dynamic source '{self._name}' does not have a '{func_type}' function registered."
            )
        return self._call_with_filter(self._functions[func_type], **kwargs)

    def get_history(self, market, code, start, end, klt=101, fqt=1, fields="basic", **kwargs) -> pd.DataFrame:
        return self._dispatch(
            "history", market=market, code=code, start=start, end=end,
            klt=klt, fqt=fqt, fields=fields, **kwargs,
        )

    def get_realtime(self, market, code, fields=None, **kwargs) -> pd.DataFrame:
        return self._dispatch("realtime", market=market, code=code, fields=fields, **kwargs)

    def get_financials(self, market, code, end_day="", report_type="CWBB", limit=12, **kwargs) -> pd.DataFrame:
        return self._dispatch(
            "financials", market=market, code=code, end_day=end_day,
            report_type=report_type, limit=limit, **kwargs,
        )

    def get_profile(self, market, code, **kwargs) -> pd.DataFrame:
        return self._dispatch("profile", market=market, code=code, **kwargs)

    def get_factors(self, market, code, trade_date, **kwargs) -> pd.DataFrame:
        return self._dispatch("factors", market=market, code=code, trade_date=trade_date, **kwargs)

    def get_filings(self, market, code, form_types=None, limit=10, **kwargs) -> pd.DataFrame:
        return self._dispatch("filings", market=market, code=code, form_types=form_types, limit=limit, **kwargs)

    def get_news(self, market, code, limit=20, **kwargs) -> pd.DataFrame:
        return self._dispatch("news", market=market, code=code, limit=limit, **kwargs)

    def search_symbols(self, query, market=None, limit=10, **kwargs) -> pd.DataFrame:
        return self._dispatch("search", query=query, market=market, limit=limit, **kwargs)


def register_builtin_source(instance: DataSource) -> None:
    """Register an internal built-in :class:`DataSource` directly by its name."""
    name = instance.name.lower()
    _UNAVAILABLE_SOURCES.pop(name, None)
    _SOURCE_REGISTRY[name] = instance
    logger.debug("Registered built-in data source: %s", name)


def discover_plugins() -> int:
    """Auto-discover third-party DataSource plugins via ``yquoter.data_sources`` entry points."""
    eps = entry_points(group="yquoter.data_sources")
    discovered = 0
    for ep in eps:
        key = ep.name.lower()
        if key not in _SOURCE_REGISTRY:
            try:
                cls = ep.load()
                _SOURCE_REGISTRY[key] = cls()
                discovered += 1
                logger.info("Discovered data source plugin: %s", key)
            except Exception as exc:
                logger.warning("Failed to load plugin '%s': %s", key, exc)
    return discovered


def _overwrite_prompt(source_name: str, func_type: str, old_name: str, new_name: str) -> bool:
    if not _is_interactive_session():
        return False
    try:
        answer = input(f"Overwrite source '{source_name}' function type '{func_type}'? [y/N]: ").lower()
        return answer == "y"
    except EOFError:
        return False


def register_source(
    source_name: str,
    func_type_or_source: Optional[Union[str, DataSource]] = None,
    func: Optional[Callable] = None,
):
    """Register a custom :class:`DataSource` instance or legacy per-type callable."""
    if isinstance(func_type_or_source, DataSource):
        if func is not None:
            raise ParameterError(
                "register_source accepts (name, DataSource) or (name, func_type, func), not both."
            )
        target_name = source_name.lower()
        instance = func_type_or_source
        if target_name in _SOURCE_REGISTRY and not isinstance(
            _SOURCE_REGISTRY[target_name], DynamicDataSource
        ):
            target_name = f"{target_name}_custom"
            logger.warning("'%s' is a built-in source; registering as '%s' instead.", source_name, target_name)
        _SOURCE_REGISTRY[target_name] = instance
        return instance

    normalized_name = source_name.lower()
    func_type = (func_type_or_source or "").lower()

    def decorator(f: Callable) -> Callable:
        actual_name = normalized_name
        if normalized_name in _SOURCE_REGISTRY and not isinstance(
            _SOURCE_REGISTRY[normalized_name], DynamicDataSource
        ):
            actual_name = f"{normalized_name}_custom"
            logger.warning("'%s' is a built-in source; registering as '%s' instead.", normalized_name, actual_name)
        if actual_name not in _SOURCE_REGISTRY:
            _SOURCE_REGISTRY[actual_name] = DynamicDataSource(actual_name)
        elif not isinstance(_SOURCE_REGISTRY[actual_name], DynamicDataSource):
            raise DataSourceError(f"Cannot register functions for built-in source '{actual_name}'.")
        _SOURCE_REGISTRY[actual_name].set_function(func_type, f, overwrite_callback=_overwrite_prompt)
        return f

    if func is not None:
        return decorator(func)
    return decorator


def get_default_source() -> str:
    """Return the active default source name (``"auto"`` or a registered source)."""
    return _DEFAULT_SOURCE


def set_default_source(name: str) -> None:
    """Set the global default data source (``"auto"`` or a registered source name)."""
    global _DEFAULT_SOURCE
    key = name.lower()
    if key == "auto" or key in _SOURCE_REGISTRY:
        _DEFAULT_SOURCE = key
        logger.info("Default data source set to: %s", key)
        return

    avail = sorted(_SOURCE_REGISTRY.keys())
    msg = f"Unknown data source: '{key}'; available: {['auto'] + avail}."
    if key in _UNAVAILABLE_SOURCES:
        msg += f" {_UNAVAILABLE_SOURCES[key]}"
    raise DataSourceError(msg)


def list_sources_status() -> Dict[str, Dict[str, Any]]:
    """Return diagnostic metadata for every registered source."""
    return {
        name: {
            "available": src.is_available(),
            "supported_types": sorted(src.supported_types),
            "supported_markets": sorted(src.supported_markets),
            "hint": None if src.is_available() else src.initialization_hint,
        }
        for name, src in sorted(_SOURCE_REGISTRY.items())
    }


def _resolve_source(source: Optional[Union[str, DataSource]] = None) -> DataSource:
    """Resolve a concrete :class:`DataSource` instance by name or object."""
    if source is None:
        source = _DEFAULT_SOURCE

    if isinstance(source, DataSource):
        return source

    if isinstance(source, str):
        key = source.lower()
        if key == "auto":
            # Fallback to spider if someone explicitly resolves "auto" to a single instance.
            if "spider" in _SOURCE_REGISTRY:
                return _SOURCE_REGISTRY["spider"]
            for candidate in _SOURCE_REGISTRY.values():
                if candidate.is_available():
                    return candidate
            raise DataSourceError("No available data sources registered.")
        if key in _SOURCE_REGISTRY:
            return _SOURCE_REGISTRY[key]
        avail = sorted(_SOURCE_REGISTRY.keys())
        msg = f"Unknown data source: '{source}'; available sources: {avail}."
        if key in _UNAVAILABLE_SOURCES:
            msg += f" {_UNAVAILABLE_SOURCES[key]}"
        raise DataSourceError(msg)

    raise DataSourceError(f"Invalid source type: {type(source).__name__}")

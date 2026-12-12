# yquoter/core/cache.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Multi-level cache system (L1 in-memory LRU + L2 persistent CSV).

Architecture::

    cache_get(key, data_type)
      |
      +--> L1 (in-memory OrderedDict + TTL)
      |      hit -> return df.copy()
      |      miss -> continue
      |
      +--> L2 (CSV file + TTL)  [skipped for realtime]
      |      hit -> promote to L1, return
      |      miss -> return None
      |
      +--> caller fetches from DataSource, calls cache_set()

Identifier columns such as stock codes and date strings are explicitly read back
as ``str`` from L2 CSV files to prevent pandas from stripping leading zeros
(e.g., ``"000001"`` or ``"00700"`` becoming integers).
"""

from collections import OrderedDict
import os
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from yquoter.core.config import get_cache_root, modify_df_path
from yquoter.core.exceptions import (
    CacheDirectoryError,
    CacheSaveError,
    ParameterError,
)
from yquoter.core.logger import get_logger

logger = get_logger(__name__)

# Columns whose string representation (especially leading zeros) must survive
# L2 CSV serialization round-trips.
_STRING_ID_COLUMNS: Dict[str, Any] = {
    "code": str,
    "CODE": str,
    "SECURITY_CODE": str,
    "ts_code": str,
    "cik": str,
    "CIK": str,
    "accession_number": str,
    "form_type": str,
    "date": str,
    "filing_date": str,
    "report_date": str,
    "published_at": str,
    "TRADE_DATE": str,
    "REPORT_DATE": str,
    "REPORTDATE": str,
    "LISTING_DATE": str,
}

# Per-data-type L1 cache limits and TTL (seconds).
_DEFAULT_L1_CONFIG: Dict[str, Dict[str, int]] = {
    "history": {"max": 100, "ttl": 3600},
    "profile": {"max": 20, "ttl": 86400},
    "factors": {"max": 20, "ttl": 3600},
    "financials": {"max": 10, "ttl": 86400},
    "filings": {"max": 30, "ttl": 3600},
    "news": {"max": 20, "ttl": 300},
    "search": {"max": 50, "ttl": 3600},
    "realtime": {"max": 5, "ttl": 30},
}

# Per-data-type L2 file TTL (seconds). Volatile types (realtime/news/search) are L1-only.
_DEFAULT_L2_TTL: Dict[str, int] = {
    "history": 86400,
    "profile": 604800,
    "factors": 86400,
    "financials": 604800,
    "filings": 86400,
}


_UNSAFE_PATH_CHARS = re.compile(r'[<>:"/\\|?*]+')


def _safe_path_segment(value: str) -> str:
    """Sanitize a cache key component so it is valid as a filename/dir on all OSes."""
    return _UNSAFE_PATH_CHARS.sub("_", str(value)).strip(" .") or "_"


def _read_csv_preserving_ids(path: str) -> pd.DataFrame:
    """Read an L2 CSV cache file while preserving string identifier columns."""
    return pd.read_csv(path, dtype=_STRING_ID_COLUMNS)


class _L1Cache:
    """Per-data-type thread-safe in-memory LRU cache with TTL."""

    def __init__(self, max_entries: int, default_ttl: float) -> None:
        self._max = max_entries
        self._ttl = default_ttl
        self._store: OrderedDict[Tuple, Tuple[float, pd.DataFrame]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: Tuple) -> Optional[pd.DataFrame]:
        """Return a defensive copy on hit, or ``None`` on miss/expiry."""
        with self._lock:
            if key not in self._store:
                return None
            ts, df = self._store[key]
            if time.monotonic() - ts > self._ttl:
                del self._store[key]
                logger.debug("L1 TTL expired for key=%s", key)
                return None
            self._store.move_to_end(key)
            return df.copy()

    def set(self, key: Tuple, df: pd.DataFrame) -> None:
        """Insert or update an entry and evict the LRU item if over capacity."""
        with self._lock:
            if key in self._store:
                self._store.move_to_end(key)
            self._store[key] = (time.monotonic(), df.copy())
            while len(self._store) > self._max:
                evicted_key, _ = self._store.popitem(last=False)
                logger.debug("L1 LRU evicted key=%s", evicted_key)

    def invalidate(self, key: Optional[Tuple] = None) -> None:
        """Remove a single key or clear the entire L1 bucket."""
        with self._lock:
            if key is None:
                self._store.clear()
            else:
                self._store.pop(key, None)

    @property
    def size(self) -> int:
        """Return current entry count."""
        with self._lock:
            return len(self._store)

    def __repr__(self) -> str:
        return f"_L1Cache(max={self._max}, ttl={self._ttl}s, size={self.size})"


class CacheManager:
    """Singleton manager coordinating L1 memory caches and L2 disk persistence."""

    def __init__(self) -> None:
        self._initialized = False
        self._l1_caches: Dict[str, _L1Cache] = {}
        self._l1_config: Dict[str, Dict[str, int]] = {}
        self._l2_ttl: Dict[str, int] = {}
        self._lock = threading.Lock()

    def _ensure_initialized(self) -> None:
        """Lazily initialize default L1/L2 configuration on first cache access."""
        if not self._initialized:
            self.initialize()

    def initialize(
        self,
        l1_config: Optional[Dict[str, Dict[str, int]]] = None,
        l1_ttl: Optional[Dict[str, int]] = None,
        l1_max_entries: Optional[Dict[str, int]] = None,
        l2_ttl: Optional[Dict[str, int]] = None,
    ) -> None:
        """Initialize or reconfigure the cache manager.

        Args:
            l1_config: Full L1 config mapping overriding defaults.
            l1_ttl: Partial per-type L1 TTL overrides in seconds.
            l1_max_entries: Partial per-type L1 entry-limit overrides.
            l2_ttl: Partial per-type L2 file TTL overrides in seconds.
        """
        with self._lock:
            if l1_config is not None:
                self._l1_config = {k: dict(v) for k, v in l1_config.items()}
            else:
                self._l1_config = {k: dict(v) for k, v in _DEFAULT_L1_CONFIG.items()}

            if l1_ttl:
                for dtype, ttl in l1_ttl.items():
                    if dtype in self._l1_config:
                        self._l1_config[dtype]["ttl"] = ttl
            if l1_max_entries:
                for dtype, mx in l1_max_entries.items():
                    if dtype in self._l1_config:
                        self._l1_config[dtype]["max"] = mx

            self._l1_caches = {
                dtype: _L1Cache(max_entries=cfg["max"], default_ttl=cfg["ttl"])
                for dtype, cfg in self._l1_config.items()
            }

            self._l2_ttl = dict(_DEFAULT_L2_TTL)
            if l2_ttl:
                self._l2_ttl.update(l2_ttl)

            init_cache()
            self._initialized = True
            logger.debug(
                "CacheManager initialized: %d L1 caches, %d L2 types",
                len(self._l1_caches),
                len(self._l2_ttl),
            )

    def _l1(self, data_type: str) -> Optional[_L1Cache]:
        self._ensure_initialized()
        return self._l1_caches.get(data_type)

    def l1_get(self, data_type: str, key: Tuple) -> Optional[pd.DataFrame]:
        cache = self._l1(data_type)
        return cache.get(key) if cache is not None else None

    def l1_set(self, data_type: str, key: Tuple, df: pd.DataFrame) -> None:
        cache = self._l1(data_type)
        if cache is not None:
            cache.set(key, df)

    def l1_invalidate(
        self,
        data_type: Optional[str] = None,
        key: Optional[Tuple] = None,
    ) -> None:
        self._ensure_initialized()
        if data_type is None:
            for cache in self._l1_caches.values():
                cache.invalidate()
            return
        cache = self._l1(data_type)
        if cache is not None:
            cache.invalidate(key=key)

    def get_l2_path(self, data_type: str, key: Tuple) -> Optional[str]:
        """Resolve a structured cache key to a source-isolated L2 CSV path."""
        if data_type in ("realtime", "news", "search") or not key or len(key) < 2:
            return None

        root = get_cache_root()
        disc = key[0]
        source = _safe_path_segment(key[1])

        if disc == "history" and len(key) >= 8:
            _, _, market, code, start, end, klt_str, fqt_str = key[:8]
            folder = os.path.join(
                root, source, _safe_path_segment(market.lower()), _safe_path_segment(code)
            )
            return os.path.join(folder, f"{start}_{end}_klt{klt_str}_fqt{fqt_str}.csv")

        if disc == "profile" and len(key) >= 4:
            _, _, market, code = key[:4]
            folder = os.path.join(
                root, source, _safe_path_segment(market.lower()), _safe_path_segment(code)
            )
            return os.path.join(folder, "profile.csv")

        if disc == "factors" and len(key) >= 5:
            _, _, market, code, trade_date = key[:5]
            folder = os.path.join(
                root, source, _safe_path_segment(market.lower()), _safe_path_segment(code)
            )
            return os.path.join(folder, f"factors_{trade_date}.csv")

        if disc == "financials" and len(key) >= 6:
            _, _, market, code, end_day, report_type = key[:6]
            limit = key[6] if len(key) > 6 else "12"
            folder = os.path.join(
                root, source, _safe_path_segment(market.lower()), _safe_path_segment(code)
            )
            return os.path.join(folder, f"financials_{end_day}_{report_type}_{limit}.csv")

        if disc == "filings" and len(key) >= 6:
            _, _, market, code, forms_key, limit = key[:6]
            folder = os.path.join(
                root, source, _safe_path_segment(market.lower()), _safe_path_segment(code)
            )
            forms_part = _safe_path_segment("_".join(forms_key) if isinstance(forms_key, tuple) else str(forms_key))
            return os.path.join(folder, f"filings_{forms_part}_{limit}.csv")

        return None

    def _l2_ttl_for(self, data_type: str) -> int:
        self._ensure_initialized()
        return self._l2_ttl.get(data_type, 86400)

    def l2_get(self, data_type: str, key: Tuple) -> Optional[pd.DataFrame]:
        """Attempt L2 lookup, honoring TTL expiry and promoting hits to L1."""
        l2_path = self.get_l2_path(data_type, key)
        if l2_path is None or not os.path.isfile(l2_path):
            return None

        ttl = self._l2_ttl_for(data_type)
        file_age = time.time() - os.path.getmtime(l2_path)
        if file_age > ttl:
            logger.debug("L2 TTL expired for %s (age=%.1fs > ttl=%ds)", l2_path, file_age, ttl)
            try:
                os.remove(l2_path)
            except OSError:
                pass
            _remove_from_file_list(l2_path)
            return None

        try:
            df = _read_csv_preserving_ids(l2_path)
            if df.empty:
                return None
        except Exception as exc:
            logger.warning("L2 load failed for %s: %s", l2_path, exc)
            return None

        self.l1_set(data_type, key, df)
        modify_df_path(l2_path)
        return df

    def l2_set(self, data_type: str, key: Tuple, df: pd.DataFrame) -> None:
        """Persist a DataFrame to L2 CSV storage."""
        if data_type in ("realtime", "news", "search"):
            return
        l2_path = self.get_l2_path(data_type, key)
        if l2_path is None:
            return

        folder = os.path.dirname(l2_path)
        try:
            os.makedirs(folder, exist_ok=True)
        except Exception as exc:
            raise CacheDirectoryError(f"Failed to create cache directory: {folder}") from exc

        try:
            df.to_csv(l2_path, index=False)
        except Exception as exc:
            raise CacheSaveError(f"Failed to save cache file: {l2_path}") from exc

        _add_cache_file_list(l2_path)
        modify_df_path(l2_path)

    def get(self, data_type: str, key: Tuple) -> Optional[pd.DataFrame]:
        """Try L1 then L2, returning ``None`` on complete miss."""
        df = self.l1_get(data_type, key)
        if df is not None:
            return df
        return self.l2_get(data_type, key)

    def set(self, data_type: str, key: Tuple, df: pd.DataFrame) -> None:
        """Write to L1 and (unless realtime) L2."""
        if df is None or df.empty:
            return
        self.l1_set(data_type, key, df)
        self.l2_set(data_type, key, df)

    def invalidate(
        self,
        data_type: Optional[str] = None,
        key: Optional[Tuple] = None,
    ) -> None:
        """Invalidate L1 and, when *key* is provided, delete the L2 file."""
        self.l1_invalidate(data_type=data_type, key=key)
        if data_type is not None and key is not None:
            l2_path = self.get_l2_path(data_type, key)
            if l2_path and os.path.isfile(l2_path):
                try:
                    os.remove(l2_path)
                except OSError:
                    pass
                _remove_from_file_list(l2_path)


_manager: Optional[CacheManager] = None
_manager_lock = threading.Lock()


def get_manager() -> CacheManager:
    """Return the module-level :class:`CacheManager` singleton."""
    global _manager
    if _manager is None:
        with _manager_lock:
            if _manager is None:
                _manager = CacheManager()
    return _manager


def make_cache_key(data_type: str, source: str = "", **params: Any) -> Tuple:
    """Build a deterministic, hashable, source-isolated cache key."""
    return (data_type, source) + tuple(
        tuple(sorted(v)) if isinstance(v, (list, set)) else v
        for v in params.values()
    )


def cache_get(key: Tuple, data_type: str) -> Optional[pd.DataFrame]:
    """Retrieve a cached DataFrame from L1 or L2."""
    return get_manager().get(data_type, key)


def cache_set(key: Tuple, data_type: str, df: pd.DataFrame) -> None:
    """Store a non-empty DataFrame into L1 and L2 caches."""
    get_manager().set(data_type, key, df)


def cache_invalidate(
    data_type: Optional[str] = None,
    key: Optional[Tuple] = None,
) -> None:
    """Invalidate L1 (and optionally L2) cached entries."""
    get_manager().invalidate(data_type=data_type, key=key)


# ----------------------------------------------------------------------
# Legacy L2-only file tracker (maintained for backward compatibility)
# ----------------------------------------------------------------------

_cache_file_list: List[Tuple[float, str]] = []
_cache_file_list_lock = threading.Lock()
_MAX_CACHE_ENTRIES = 50


def init_cache() -> None:
    """Scan the configured cache root and populate the L2 eviction tracker."""
    global _cache_file_list
    cache_root = get_cache_root()

    with _cache_file_list_lock:
        _cache_file_list = []
        if os.path.isdir(cache_root):
            for root, _dirs, files in os.walk(cache_root):
                for file in files:
                    if file.endswith(".csv"):
                        path = os.path.join(root, file)
                        if os.path.exists(path):
                            _cache_file_list.append((os.path.getmtime(path), path))
            _cache_file_list.sort(key=lambda item: item[0])
            _cleanup_old_cache()


def _add_cache_file_list(path: str) -> None:
    if not os.path.exists(path):
        return
    mtime = os.path.getmtime(path)
    with _cache_file_list_lock:
        for i, (_, existing_path) in enumerate(_cache_file_list):
            if existing_path == path:
                _cache_file_list[i] = (mtime, path)
                break
        else:
            _cache_file_list.append((mtime, path))
        _cache_file_list.sort(key=lambda item: item[0])
        _cleanup_old_cache()


def _remove_from_file_list(path: str) -> None:
    with _cache_file_list_lock:
        for i, (_, p) in enumerate(_cache_file_list):
            if p == path:
                _cache_file_list.pop(i)
                return


def _cleanup_old_cache() -> None:
    if len(_cache_file_list) <= _MAX_CACHE_ENTRIES:
        return
    files_to_delete = len(_cache_file_list) - _MAX_CACHE_ENTRIES
    for _ in range(files_to_delete):
        if not _cache_file_list:
            break
        _, oldest_path = _cache_file_list.pop(0)
        try:
            if os.path.exists(oldest_path):
                os.remove(oldest_path)
        except OSError as exc:
            logger.error("L2 eviction failed for %s: %s", oldest_path, exc)


def set_max_cache_entries(max_entries: int) -> None:
    """Set the maximum number of L2 cache files retained on disk."""
    global _MAX_CACHE_ENTRIES
    if max_entries < 1:
        raise ParameterError("max_entries must be greater than 0")
    _MAX_CACHE_ENTRIES = max_entries
    with _cache_file_list_lock:
        _cleanup_old_cache()


def get_cache_path(
    market: str,
    code: str,
    start: str,
    end: str,
    klt: int,
    fqt: int,
    cache_root: Optional[str] = None,
) -> str:
    """Generate a legacy history CSV cache file path."""
    root = cache_root or get_cache_root()
    start_fmt = start.replace("-", "")
    end_fmt = end.replace("-", "")
    folder = os.path.join(root, _safe_path_segment(market.lower()), _safe_path_segment(code))
    try:
        os.makedirs(folder, exist_ok=True)
    except Exception as exc:
        raise CacheDirectoryError(f"Failed to create cache directory: {folder}") from exc
    return os.path.join(folder, f"{start_fmt}_{end_fmt}_klt{klt}_fqt{fqt}.csv")


def cache_exists(path: str) -> bool:
    """Return True if *path* is an existing cache file."""
    return os.path.isfile(path)


def load_cache(path: str) -> Optional[pd.DataFrame]:
    """Load a cached DataFrame from CSV, preserving string ID columns."""
    if not cache_exists(path):
        return None
    try:
        df = _read_csv_preserving_ids(path)
        return df if not df.empty else None
    except Exception as exc:
        logger.warning("Failed to load cache %s: %s", path, exc)
        return None


def save_cache(path: str, df: pd.DataFrame) -> None:
    """Persist a DataFrame to CSV and register it with the L2 tracker."""
    try:
        df.to_csv(path, index=False)
        modify_df_path(path)
        _add_cache_file_list(path)
    except Exception as exc:
        raise CacheSaveError(f"Failed to save cache file: {path}") from exc

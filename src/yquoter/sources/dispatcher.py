# yquoter/sources/dispatcher.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Unified synchronous and asynchronous data dispatch layer with caching."""

from datetime import datetime, timedelta
from typing import List, Optional, Union

import pandas as pd

from yquoter.core.cache import cache_get, cache_set, make_cache_key
from yquoter.core.config import FREQ_TO_KLT
from yquoter.core.exceptions import DataFetchError, DataSourceError, ParameterError
from yquoter.core.logger import get_logger
from yquoter.core.utils import _validate_dataframe, parse_date_str
from yquoter.sources.base import DataSource
from yquoter.sources.registry import _resolve_source

logger = get_logger(__name__)


def _normalize_date_range(start: Optional[str], end: Optional[str]) -> tuple[str, str]:
    """Normalize optional start/end date arguments into ``YYYYMMDD`` strings."""
    if start is None and end is None:
        start_s = (datetime.now() - timedelta(days=30)).strftime("%Y%m%d")
        end_s = datetime.now().strftime("%Y%m%d")
    elif start is None and end is not None:
        end_s = parse_date_str(end)
        start_s = (datetime.strptime(end_s, "%Y%m%d") - timedelta(days=30)).strftime("%Y%m%d")
    elif end is None and start is not None:
        start_s = parse_date_str(start)
        end_s = datetime.now().strftime("%Y%m%d")
    else:
        assert start is not None and end is not None
        start_s = parse_date_str(start)
        end_s = parse_date_str(end)
    return start_s, end_s


def _normalize_klt(klt: Union[str, int]) -> int:
    """Normalize timeframe alias or integer code into an integer ``klt``."""
    if isinstance(klt, str):
        key = klt.lower()
        if key not in FREQ_TO_KLT:
            raise ParameterError(f"Unknown frequency: {klt}; available: {list(FREQ_TO_KLT)}")
        return FREQ_TO_KLT[key]
    return klt


# ======================================================================
# Synchronous dispatch
# ======================================================================


def _get_stock_history(
    market: str,
    code: str,
    start: Optional[str] = None,
    end: Optional[str] = None,
    klt: Union[str, int] = 101,
    fqt: int = 1,
    fields: str = "basic",
    source: Optional[Union[str, DataSource]] = None,
    **kwargs,
) -> pd.DataFrame:
    """Fetch historical OHLCV stock data with L1+L2 caching."""
    market = market.lower()
    start_s, end_s = _normalize_date_range(start, end)
    src = _resolve_source(source)

    if "history" not in src.supported_types:
        raise DataSourceError(f"Data source '{src.name}' does not support history data.")

    klt_int = _normalize_klt(klt) if klt is not None else 101
    cache_key = make_cache_key(
        "history",
        source=src.name,
        market=market,
        code=code,
        start=start_s,
        end=end_s,
        klt=str(klt_int),
        fqt=str(fqt),
    )
    cached = cache_get(cache_key, "history")
    if cached is not None:
        return _validate_dataframe(cached, fields)

    try:
        df = src.get_history(
            market=market,
            code=code,
            start=start_s,
            end=end_s,
            klt=klt_int,
            fqt=fqt,
            fields=fields,
            **kwargs,
        )
    except Exception as exc:
        logger.error("Failed to fetch history from '%s': %s", src.name, exc)
        raise DataFetchError(f"Failed to fetch history data from source '{src.name}'") from exc

    if df is not None and not df.empty:
        cache_set(cache_key, "history", df)
    return _validate_dataframe(df, fields)


def _get_stock_realtime(
    market: str,
    code: Union[str, List[str]],
    fields: Optional[Union[str, List[str]]] = None,
    source: Optional[Union[str, DataSource]] = None,
    **kwargs,
) -> pd.DataFrame:
    """Fetch real-time quotes with L1 caching and batch-vs-single dispatch."""
    market = market.lower()
    codes = [code] if isinstance(code, str) else list(code)
    field_list = [fields] if isinstance(fields, str) else (list(fields) if fields else None)

    src = _resolve_source(source)
    if "realtime" not in src.supported_types:
        raise DataSourceError(f"Data source '{src.name}' does not support realtime data.")

    cache_key = make_cache_key(
        "realtime",
        source=src.name,
        market=market,
        code=tuple(sorted(codes)),
        fields=tuple(sorted(field_list)) if field_list else (),
    )
    cached = cache_get(cache_key, "realtime")
    if cached is not None:
        return cached

    all_results: List[pd.DataFrame] = []
    if src.supports_batch_realtime:
        try:
            df = src.get_realtime(market=market, code=codes, fields=field_list, **kwargs)
            if df is not None and not df.empty:
                all_results.append(df)
        except Exception as exc:
            logger.error("Batch realtime query from '%s' failed: %s", src.name, exc)
            raise DataFetchError(f"Failed to fetch realtime data from source '{src.name}'") from exc
    else:
        for single_code in codes:
            try:
                df = src.get_realtime(market=market, code=single_code, fields=field_list, **kwargs)
                if df is not None and not df.empty:
                    all_results.append(df)
            except Exception as exc:
                logger.error("Realtime fetch for '%s' from '%s' failed: %s", single_code, src.name, exc)

    if not all_results:
        return pd.DataFrame()

    result_df = pd.concat(all_results, ignore_index=True)
    if not result_df.empty:
        cache_set(cache_key, "realtime", result_df)
    return result_df


def _get_stock_financials(
    market: str,
    code: str,
    end_day: str,
    report_type: str = "CWBB",
    limit: int = 12,
    source: Optional[Union[str, DataSource]] = None,
    **kwargs,
) -> pd.DataFrame:
    """Fetch financial statements with L1+L2 caching."""
    market = market.lower()
    end_day_norm = parse_date_str(end_day)
    src = _resolve_source(source)

    if "financials" not in src.supported_types:
        raise DataSourceError(f"Data source '{src.name}' does not support financials data.")

    cache_key = make_cache_key(
        "financials",
        source=src.name,
        market=market,
        code=code,
        end_day=end_day_norm,
        report_type=report_type,
        limit=str(limit),
    )
    cached = cache_get(cache_key, "financials")
    if cached is not None:
        return cached

    try:
        df = src.get_financials(
            market=market,
            code=code,
            end_day=end_day_norm,
            report_type=report_type,
            limit=limit,
            **kwargs,
        )
    except Exception as exc:
        logger.error("Failed to fetch financials from '%s': %s", src.name, exc)
        raise DataFetchError(f"Failed to fetch financials from source '{src.name}'") from exc

    if df is not None and not df.empty:
        cache_set(cache_key, "financials", df)
    return df


def _get_stock_profile(
    market: str,
    code: str,
    source: Optional[Union[str, DataSource]] = None,
    **kwargs,
) -> pd.DataFrame:
    """Fetch company profile metadata with L1+L2 caching."""
    market = market.lower()
    src = _resolve_source(source)

    if "profile" not in src.supported_types:
        raise DataSourceError(f"Data source '{src.name}' does not support profile data.")

    cache_key = make_cache_key("profile", source=src.name, market=market, code=code)
    cached = cache_get(cache_key, "profile")
    if cached is not None:
        return cached

    try:
        df = src.get_profile(market=market, code=code, **kwargs)
    except Exception as exc:
        logger.error("Failed to fetch profile from '%s': %s", src.name, exc)
        raise DataFetchError(f"Failed to fetch profile from source '{src.name}'") from exc

    if df is not None and not df.empty:
        cache_set(cache_key, "profile", df)
    return df


def _get_stock_factors(
    market: str,
    code: str,
    trade_date: str,
    source: Optional[Union[str, DataSource]] = None,
    **kwargs,
) -> pd.DataFrame:
    """Fetch valuation factor metrics with L1+L2 caching."""
    market = market.lower()
    trade_date_norm = parse_date_str(trade_date)
    src = _resolve_source(source)

    if "factors" not in src.supported_types:
        raise DataSourceError(f"Data source '{src.name}' does not support factors data.")

    cache_key = make_cache_key(
        "factors", source=src.name, market=market, code=code, trade_date=trade_date_norm
    )
    cached = cache_get(cache_key, "factors")
    if cached is not None:
        return cached

    try:
        df = src.get_factors(market=market, code=code, trade_date=trade_date_norm, **kwargs)
    except Exception as exc:
        logger.error("Failed to fetch factors from '%s': %s", src.name, exc)
        raise DataFetchError(f"Failed to fetch factors from source '{src.name}'") from exc

    if df is not None and not df.empty:
        cache_set(cache_key, "factors", df)
    return df


# ======================================================================
# Asynchronous dispatch
# ======================================================================


async def _aget_stock_history(
    market: str,
    code: str,
    start: Optional[str] = None,
    end: Optional[str] = None,
    klt: Union[str, int] = 101,
    fqt: int = 1,
    source: Optional[Union[str, DataSource]] = None,
) -> pd.DataFrame:
    """Async variant of :func:`_get_stock_history` with L1+L2 caching."""
    market = market.lower()
    start_s, end_s = _normalize_date_range(start, end)
    klt_int = _normalize_klt(klt) if klt is not None else 101
    src = _resolve_source(source)

    if "history" not in src.supported_types:
        raise DataSourceError(f"Data source '{src.name}' does not support history data.")

    cache_key = make_cache_key(
        "history",
        source=src.name,
        market=market,
        code=code,
        start=start_s,
        end=end_s,
        klt=str(klt_int),
        fqt=str(fqt),
    )
    cached = cache_get(cache_key, "history")
    if cached is not None:
        return cached

    df = await src.get_history_async(
        market=market, code=code, start=start_s, end=end_s, klt=klt_int, fqt=fqt
    )
    if df is not None and not df.empty:
        cache_set(cache_key, "history", df)
    return df


async def _aget_stock_realtime(
    market: str,
    code: Union[str, List[str]],
    fields: Optional[Union[str, List[str]]] = None,
    source: Optional[Union[str, DataSource]] = None,
) -> pd.DataFrame:
    """Async variant of :func:`_get_stock_realtime` supporting single or batch codes."""
    market = market.lower()
    codes = [code] if isinstance(code, str) else list(code)
    field_list = [fields] if isinstance(fields, str) else (list(fields) if fields else None)
    src = _resolve_source(source)

    if "realtime" not in src.supported_types:
        raise DataSourceError(f"Data source '{src.name}' does not support realtime data.")

    cache_key = make_cache_key(
        "realtime",
        source=src.name,
        market=market,
        code=tuple(sorted(codes)),
        fields=tuple(sorted(field_list)) if field_list else (),
    )
    cached = cache_get(cache_key, "realtime")
    if cached is not None:
        return cached

    if src.supports_batch_realtime:
        payload_code: Union[str, List[str]] = codes if len(codes) > 1 else codes[0]
        df = await src.get_realtime_async(market=market, code=payload_code, fields=field_list)
        result_df = df if df is not None else pd.DataFrame()
    else:
        frames: List[pd.DataFrame] = []
        for single in codes:
            try:
                part = await src.get_realtime_async(
                    market=market, code=single, fields=field_list
                )
                if part is not None and not part.empty:
                    frames.append(part)
            except Exception as exc:
                logger.error("Async realtime fetch for '%s' failed: %s", single, exc)
        result_df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

    if not result_df.empty:
        cache_set(cache_key, "realtime", result_df)
    return result_df


async def _aget_stock_profile(
    market: str,
    code: str,
    source: Optional[Union[str, DataSource]] = None,
) -> pd.DataFrame:
    """Async variant of :func:`_get_stock_profile` with L1+L2 caching."""
    market = market.lower()
    src = _resolve_source(source)

    if "profile" not in src.supported_types:
        raise DataSourceError(f"Data source '{src.name}' does not support profile data.")

    cache_key = make_cache_key("profile", source=src.name, market=market, code=code)
    cached = cache_get(cache_key, "profile")
    if cached is not None:
        return cached

    df = await src.get_profile_async(market=market, code=code)
    if df is not None and not df.empty:
        cache_set(cache_key, "profile", df)
    return df


async def _aget_stock_factors(
    market: str,
    code: str,
    trade_date: str,
    source: Optional[Union[str, DataSource]] = None,
) -> pd.DataFrame:
    """Async variant of :func:`_get_stock_factors` with L1+L2 caching."""
    market = market.lower()
    trade_date_norm = parse_date_str(trade_date)
    src = _resolve_source(source)

    if "factors" not in src.supported_types:
        raise DataSourceError(f"Data source '{src.name}' does not support factors data.")

    cache_key = make_cache_key(
        "factors", source=src.name, market=market, code=code, trade_date=trade_date_norm
    )
    cached = cache_get(cache_key, "factors")
    if cached is not None:
        return cached

    df = await src.get_factors_async(market=market, code=code, trade_date=trade_date_norm)
    if df is not None and not df.empty:
        cache_set(cache_key, "factors", df)
    return df


async def _aget_stock_financials(
    market: str,
    code: str,
    end_day: str,
    report_type: str = "CWBB",
    limit: int = 12,
    source: Optional[Union[str, DataSource]] = None,
    **kwargs,
) -> pd.DataFrame:
    """Async variant of :func:`_get_stock_financials` with L1+L2 caching."""
    market = market.lower()
    end_day_norm = parse_date_str(end_day)
    src = _resolve_source(source)

    if "financials" not in src.supported_types:
        raise DataSourceError(f"Data source '{src.name}' does not support financials data.")

    cache_key = make_cache_key(
        "financials",
        source=src.name,
        market=market,
        code=code,
        end_day=end_day_norm,
        report_type=report_type,
        limit=str(limit),
    )
    cached = cache_get(cache_key, "financials")
    if cached is not None:
        return cached

    df = await src.get_financials_async(
        market=market,
        code=code,
        end_day=end_day_norm,
        report_type=report_type,
        limit=limit,
        **kwargs,
    )
    if df is not None and not df.empty:
        cache_set(cache_key, "financials", df)
    return df

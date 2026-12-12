# yquoter/sources/dispatcher.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Unified sync/async dispatch layer with multi-source routing, fallback, and caching."""

from datetime import datetime, timedelta
from typing import List, Optional, Union

import pandas as pd

from yquoter.core.cache import cache_get, cache_set, make_cache_key
from yquoter.core.config import FREQ_TO_KLT
from yquoter.core.exceptions import DataFetchError, ParameterError
from yquoter.core.logger import get_logger
from yquoter.core.schemas import (
    FILINGS_COLUMNS,
    NEWS_COLUMNS,
    SEARCH_COLUMNS,
    attach_provenance,
    normalize_columns,
)
from yquoter.core.utils import _validate_dataframe, parse_date_str
from yquoter.sources.base import DataSource
from yquoter.sources.router import resolve_candidates

logger = get_logger(__name__)


def _normalize_date_range(start: Optional[str], end: Optional[str]) -> tuple[str, str]:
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
    """Fetch historical OHLCV data with routing, fallback, caching, and validation."""
    market = market.lower()
    start_s, end_s = _normalize_date_range(start, end)
    klt_int = _normalize_klt(klt) if klt is not None else 101
    candidates = resolve_candidates(market, "history", source)

    errors: List[str] = []
    for src in candidates:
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
            validated = _validate_dataframe(cached, fields)
            return attach_provenance(validated, source=src.name, market=market, data_type="history")

        try:
            df = src.get_history(
                market=market, code=code, start=start_s, end=end_s,
                klt=klt_int, fqt=fqt, fields=fields, **kwargs,
            )
            if df is None or df.empty:
                errors.append(f"{src.name}: empty result")
                if len(candidates) > 1:
                    logger.warning("Source '%s' returned empty history for %s:%s; trying fallback.", src.name, market, code)
                    continue
                return _validate_dataframe(df, fields)

            validated = _validate_dataframe(df, fields)
            cache_set(cache_key, "history", df)
            return attach_provenance(validated, source=src.name, market=market, data_type="history")
        except Exception as exc:
            errors.append(f"{src.name}: {exc}")
            logger.warning("Source '%s' failed history for %s:%s: %s", src.name, market, code, exc)
            if len(candidates) == 1:
                raise DataFetchError(f"Failed to fetch history data from source '{src.name}'") from exc

    raise DataFetchError(f"All history sources failed for {market}:{code}: {'; '.join(errors)}")


def _get_stock_realtime(
    market: str,
    code: Union[str, List[str]],
    fields: Optional[Union[str, List[str]]] = None,
    source: Optional[Union[str, DataSource]] = None,
    **kwargs,
) -> pd.DataFrame:
    """Fetch real-time quotes with routing, fallback, and L1 caching."""
    market = market.lower()
    codes = [code] if isinstance(code, str) else list(code)
    field_list = [fields] if isinstance(fields, str) else (list(fields) if fields else None)
    candidates = resolve_candidates(market, "realtime", source)

    errors: List[str] = []
    for src in candidates:
        cache_key = make_cache_key(
            "realtime",
            source=src.name,
            market=market,
            code=tuple(sorted(codes)),
            fields=tuple(sorted(field_list)) if field_list else (),
        )
        cached = cache_get(cache_key, "realtime")
        if cached is not None:
            return attach_provenance(cached, source=src.name, market=market, data_type="realtime")

        all_results: List[pd.DataFrame] = []
        try:
            if src.supports_batch_realtime:
                df = src.get_realtime(market=market, code=codes, fields=field_list, **kwargs)
                if df is not None and not df.empty:
                    all_results.append(df)
            else:
                for single_code in codes:
                    try:
                        df = src.get_realtime(
                            market=market, code=single_code, fields=field_list, **kwargs
                        )
                        if df is not None and not df.empty:
                            all_results.append(df)
                    except Exception as single_exc:
                        logger.warning(
                            "Realtime fetch for '%s' from '%s' failed: %s",
                            single_code, src.name, single_exc,
                        )
        except Exception as exc:
            errors.append(f"{src.name}: {exc}")
            logger.warning("Source '%s' failed realtime for %s: %s", src.name, market, exc)
            if len(candidates) == 1:
                raise DataFetchError(f"Failed to fetch realtime data from source '{src.name}'") from exc
            continue

        if all_results:
            result_df = pd.concat(all_results, ignore_index=True)
            cache_set(cache_key, "realtime", result_df)
            return attach_provenance(result_df, source=src.name, market=market, data_type="realtime")
        errors.append(f"{src.name}: empty result")

    return pd.DataFrame()


def _get_stock_financials(
    market: str,
    code: str,
    end_day: str = "",
    report_type: str = "CWBB",
    limit: int = 12,
    source: Optional[Union[str, DataSource]] = None,
    **kwargs,
) -> pd.DataFrame:
    """Fetch financial statements with routing, fallback, and L1+L2 caching."""
    market = market.lower()
    end_day_norm = parse_date_str(end_day) if end_day else ""
    candidates = resolve_candidates(market, "financials", source)

    for src in candidates:
        cache_key = make_cache_key(
            "financials",
            source=src.name,
            market=market,
            code=code,
            end_day=end_day_norm or "latest",
            report_type=report_type,
            limit=str(limit),
        )
        cached = cache_get(cache_key, "financials")
        if cached is not None:
            return attach_provenance(cached, source=src.name, market=market, data_type="financials")

        try:
            df = src.get_financials(
                market=market, code=code, end_day=end_day_norm,
                report_type=report_type, limit=limit, **kwargs,
            )
            if df is not None and not df.empty:
                cache_set(cache_key, "financials", df)
                return attach_provenance(df, source=src.name, market=market, data_type="financials")
        except Exception as exc:
            logger.warning("Source '%s' failed financials for %s:%s: %s", src.name, market, code, exc)
            if len(candidates) == 1:
                raise DataFetchError(f"Failed to fetch financials from source '{src.name}'") from exc

    return pd.DataFrame()


def _get_stock_profile(
    market: str,
    code: str,
    source: Optional[Union[str, DataSource]] = None,
    **kwargs,
) -> pd.DataFrame:
    """Fetch company profile metadata with routing, fallback, and L1+L2 caching."""
    market = market.lower()
    candidates = resolve_candidates(market, "profile", source)

    for src in candidates:
        cache_key = make_cache_key("profile", source=src.name, market=market, code=code)
        cached = cache_get(cache_key, "profile")
        if cached is not None:
            return attach_provenance(cached, source=src.name, market=market, data_type="profile")

        try:
            df = src.get_profile(market=market, code=code, **kwargs)
            if df is not None and not df.empty:
                cache_set(cache_key, "profile", df)
                return attach_provenance(df, source=src.name, market=market, data_type="profile")
        except Exception as exc:
            logger.warning("Source '%s' failed profile for %s:%s: %s", src.name, market, code, exc)
            if len(candidates) == 1:
                raise DataFetchError(f"Failed to fetch profile from source '{src.name}'") from exc

    return pd.DataFrame()


def _get_stock_factors(
    market: str,
    code: str,
    trade_date: str,
    source: Optional[Union[str, DataSource]] = None,
    **kwargs,
) -> pd.DataFrame:
    """Fetch valuation factor metrics with routing, fallback, and L1+L2 caching."""
    market = market.lower()
    trade_date_norm = parse_date_str(trade_date)
    candidates = resolve_candidates(market, "factors", source)

    for src in candidates:
        cache_key = make_cache_key(
            "factors", source=src.name, market=market, code=code, trade_date=trade_date_norm
        )
        cached = cache_get(cache_key, "factors")
        if cached is not None:
            return attach_provenance(cached, source=src.name, market=market, data_type="factors")

        try:
            df = src.get_factors(market=market, code=code, trade_date=trade_date_norm, **kwargs)
            if df is not None and not df.empty:
                cache_set(cache_key, "factors", df)
                return attach_provenance(df, source=src.name, market=market, data_type="factors")
        except Exception as exc:
            logger.warning("Source '%s' failed factors for %s:%s: %s", src.name, market, code, exc)
            if len(candidates) == 1:
                raise DataFetchError(f"Failed to fetch factors from source '{src.name}'") from exc

    return pd.DataFrame()


def _get_stock_filings(
    market: str,
    code: str,
    form_types: Optional[List[str]] = None,
    limit: int = 10,
    source: Optional[Union[str, DataSource]] = None,
    **kwargs,
) -> pd.DataFrame:
    """Fetch regulatory filings (e.g., SEC 10-K/10-Q/8-K) with L1+L2 caching."""
    market = market.lower()
    forms_tuple = tuple(sorted(f.upper() for f in form_types)) if form_types else ("ALL",)
    candidates = resolve_candidates(market, "filings", source)

    for src in candidates:
        cache_key = make_cache_key(
            "filings", source=src.name, market=market, code=code,
            forms=forms_tuple, limit=str(limit),
        )
        cached = cache_get(cache_key, "filings")
        if cached is not None:
            return attach_provenance(cached, source=src.name, market=market, data_type="filings")

        try:
            df = src.get_filings(
                market=market, code=code, form_types=form_types, limit=limit, **kwargs
            )
            if df is not None and not df.empty:
                norm = normalize_columns(df, FILINGS_COLUMNS)
                cache_set(cache_key, "filings", norm)
                return attach_provenance(norm, source=src.name, market=market, data_type="filings")
        except Exception as exc:
            logger.warning("Source '%s' failed filings for %s:%s: %s", src.name, market, code, exc)
            if len(candidates) == 1:
                raise DataFetchError(f"Failed to fetch filings from source '{src.name}'") from exc

    return pd.DataFrame(columns=FILINGS_COLUMNS)


def _get_stock_news(
    market: str,
    code: str,
    limit: int = 20,
    source: Optional[Union[str, DataSource]] = None,
    **kwargs,
) -> pd.DataFrame:
    """Fetch recent stock news items with L1 caching."""
    market = market.lower()
    candidates = resolve_candidates(market, "news", source)

    for src in candidates:
        cache_key = make_cache_key(
            "news", source=src.name, market=market, code=code, limit=str(limit)
        )
        cached = cache_get(cache_key, "news")
        if cached is not None:
            return attach_provenance(cached, source=src.name, market=market, data_type="news")

        try:
            df = src.get_news(market=market, code=code, limit=limit, **kwargs)
            if df is not None and not df.empty:
                norm = normalize_columns(df, NEWS_COLUMNS)
                cache_set(cache_key, "news", norm)
                return attach_provenance(norm, source=src.name, market=market, data_type="news")
        except Exception as exc:
            logger.warning("Source '%s' failed news for %s:%s: %s", src.name, market, code, exc)
            if len(candidates) == 1:
                raise DataFetchError(f"Failed to fetch news from source '{src.name}'") from exc

    return pd.DataFrame(columns=NEWS_COLUMNS)


def _search_symbols(
    query: str,
    market: Optional[str] = None,
    limit: int = 10,
    source: Optional[Union[str, DataSource]] = None,
    **kwargs,
) -> pd.DataFrame:
    """Search symbols across configured sources with L1 caching."""
    market_norm = market.lower() if market else None
    candidates = resolve_candidates(market_norm, "search", source)

    for src in candidates:
        cache_key = make_cache_key(
            "search", source=src.name, market=market_norm or "*",
            query=query.strip().lower(), limit=str(limit),
        )
        cached = cache_get(cache_key, "search")
        if cached is not None:
            return attach_provenance(cached, source=src.name, market=market_norm or "*", data_type="search")

        try:
            df = src.search_symbols(query=query, market=market_norm, limit=limit, **kwargs)
            if df is not None and not df.empty:
                norm = normalize_columns(df, SEARCH_COLUMNS)
                cache_set(cache_key, "search", norm)
                return attach_provenance(norm, source=src.name, market=market_norm or "*", data_type="search")
        except Exception as exc:
            logger.warning("Source '%s' failed symbol search for '%s': %s", src.name, query, exc)
            if len(candidates) == 1:
                raise DataFetchError(f"Failed to search symbols from source '{src.name}'") from exc

    return pd.DataFrame(columns=SEARCH_COLUMNS)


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
    market = market.lower()
    start_s, end_s = _normalize_date_range(start, end)
    klt_int = _normalize_klt(klt) if klt is not None else 101
    candidates = resolve_candidates(market, "history", source)

    errors: List[str] = []
    for src in candidates:
        cache_key = make_cache_key(
            "history", source=src.name, market=market, code=code,
            start=start_s, end=end_s, klt=str(klt_int), fqt=str(fqt),
        )
        cached = cache_get(cache_key, "history")
        if cached is not None:
            return attach_provenance(cached, source=src.name, market=market, data_type="history")

        try:
            df = await src.get_history_async(
                market=market, code=code, start=start_s, end=end_s, klt=klt_int, fqt=fqt
            )
            if df is not None and not df.empty:
                cache_set(cache_key, "history", df)
                return attach_provenance(df, source=src.name, market=market, data_type="history")
            errors.append(f"{src.name}: empty result")
        except Exception as exc:
            errors.append(f"{src.name}: {exc}")
            logger.warning("Async source '%s' failed history for %s:%s: %s", src.name, market, code, exc)
            if len(candidates) == 1:
                raise

    return pd.DataFrame()


async def _aget_stock_realtime(
    market: str,
    code: Union[str, List[str]],
    fields: Optional[Union[str, List[str]]] = None,
    source: Optional[Union[str, DataSource]] = None,
) -> pd.DataFrame:
    market = market.lower()
    codes = [code] if isinstance(code, str) else list(code)
    field_list = [fields] if isinstance(fields, str) else (list(fields) if fields else None)
    candidates = resolve_candidates(market, "realtime", source)

    for src in candidates:
        cache_key = make_cache_key(
            "realtime", source=src.name, market=market,
            code=tuple(sorted(codes)), fields=tuple(sorted(field_list)) if field_list else (),
        )
        cached = cache_get(cache_key, "realtime")
        if cached is not None:
            return attach_provenance(cached, source=src.name, market=market, data_type="realtime")

        try:
            if src.supports_batch_realtime:
                payload: Union[str, List[str]] = codes if len(codes) > 1 else codes[0]
                df = await src.get_realtime_async(market=market, code=payload, fields=field_list)
                result_df = df if df is not None else pd.DataFrame()
            else:
                frames = []
                for single in codes:
                    try:
                        part = await src.get_realtime_async(
                            market=market, code=single, fields=field_list
                        )
                        if part is not None and not part.empty:
                            frames.append(part)
                    except Exception as single_exc:
                        logger.warning("Async realtime for '%s' failed: %s", single, single_exc)
                result_df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

            if not result_df.empty:
                cache_set(cache_key, "realtime", result_df)
                return attach_provenance(result_df, source=src.name, market=market, data_type="realtime")
        except Exception as exc:
            logger.warning("Async source '%s' failed realtime for %s: %s", src.name, market, exc)
            if len(candidates) == 1:
                raise

    return pd.DataFrame()


async def _aget_stock_profile(
    market: str,
    code: str,
    source: Optional[Union[str, DataSource]] = None,
) -> pd.DataFrame:
    market = market.lower()
    candidates = resolve_candidates(market, "profile", source)
    for src in candidates:
        cache_key = make_cache_key("profile", source=src.name, market=market, code=code)
        cached = cache_get(cache_key, "profile")
        if cached is not None:
            return attach_provenance(cached, source=src.name, market=market, data_type="profile")
        try:
            df = await src.get_profile_async(market=market, code=code)
            if df is not None and not df.empty:
                cache_set(cache_key, "profile", df)
                return attach_provenance(df, source=src.name, market=market, data_type="profile")
        except Exception as exc:
            logger.warning("Async source '%s' failed profile for %s:%s: %s", src.name, market, code, exc)
            if len(candidates) == 1:
                raise
    return pd.DataFrame()


async def _aget_stock_factors(
    market: str,
    code: str,
    trade_date: str,
    source: Optional[Union[str, DataSource]] = None,
) -> pd.DataFrame:
    market = market.lower()
    trade_date_norm = parse_date_str(trade_date)
    candidates = resolve_candidates(market, "factors", source)
    for src in candidates:
        cache_key = make_cache_key(
            "factors", source=src.name, market=market, code=code, trade_date=trade_date_norm
        )
        cached = cache_get(cache_key, "factors")
        if cached is not None:
            return attach_provenance(cached, source=src.name, market=market, data_type="factors")
        try:
            df = await src.get_factors_async(market=market, code=code, trade_date=trade_date_norm)
            if df is not None and not df.empty:
                cache_set(cache_key, "factors", df)
                return attach_provenance(df, source=src.name, market=market, data_type="factors")
        except Exception as exc:
            logger.warning("Async source '%s' failed factors for %s:%s: %s", src.name, market, code, exc)
            if len(candidates) == 1:
                raise
    return pd.DataFrame()


async def _aget_stock_financials(
    market: str,
    code: str,
    end_day: str = "",
    report_type: str = "CWBB",
    limit: int = 12,
    source: Optional[Union[str, DataSource]] = None,
    **kwargs,
) -> pd.DataFrame:
    market = market.lower()
    end_day_norm = parse_date_str(end_day) if end_day else ""
    candidates = resolve_candidates(market, "financials", source)
    for src in candidates:
        cache_key = make_cache_key(
            "financials", source=src.name, market=market, code=code,
            end_day=end_day_norm or "latest", report_type=report_type, limit=str(limit),
        )
        cached = cache_get(cache_key, "financials")
        if cached is not None:
            return attach_provenance(cached, source=src.name, market=market, data_type="financials")
        try:
            df = await src.get_financials_async(
                market=market, code=code, end_day=end_day_norm,
                report_type=report_type, limit=limit, **kwargs,
            )
            if df is not None and not df.empty:
                cache_set(cache_key, "financials", df)
                return attach_provenance(df, source=src.name, market=market, data_type="financials")
        except Exception as exc:
            logger.warning("Async source '%s' failed financials for %s:%s: %s", src.name, market, code, exc)
            if len(candidates) == 1:
                raise
    return pd.DataFrame()


async def _aget_stock_filings(
    market: str,
    code: str,
    form_types: Optional[List[str]] = None,
    limit: int = 10,
    source: Optional[Union[str, DataSource]] = None,
    **kwargs,
) -> pd.DataFrame:
    market = market.lower()
    forms_tuple = tuple(sorted(f.upper() for f in form_types)) if form_types else ("ALL",)
    candidates = resolve_candidates(market, "filings", source)
    for src in candidates:
        cache_key = make_cache_key(
            "filings", source=src.name, market=market, code=code,
            forms=forms_tuple, limit=str(limit),
        )
        cached = cache_get(cache_key, "filings")
        if cached is not None:
            return attach_provenance(cached, source=src.name, market=market, data_type="filings")
        try:
            df = await src.get_filings_async(
                market=market, code=code, form_types=form_types, limit=limit, **kwargs
            )
            if df is not None and not df.empty:
                norm = normalize_columns(df, FILINGS_COLUMNS)
                cache_set(cache_key, "filings", norm)
                return attach_provenance(norm, source=src.name, market=market, data_type="filings")
        except Exception as exc:
            logger.warning("Async source '%s' failed filings for %s:%s: %s", src.name, market, code, exc)
            if len(candidates) == 1:
                raise
    return pd.DataFrame(columns=FILINGS_COLUMNS)


async def _aget_stock_news(
    market: str,
    code: str,
    limit: int = 20,
    source: Optional[Union[str, DataSource]] = None,
    **kwargs,
) -> pd.DataFrame:
    market = market.lower()
    candidates = resolve_candidates(market, "news", source)
    for src in candidates:
        cache_key = make_cache_key(
            "news", source=src.name, market=market, code=code, limit=str(limit)
        )
        cached = cache_get(cache_key, "news")
        if cached is not None:
            return attach_provenance(cached, source=src.name, market=market, data_type="news")
        try:
            df = await src.get_news_async(market=market, code=code, limit=limit, **kwargs)
            if df is not None and not df.empty:
                norm = normalize_columns(df, NEWS_COLUMNS)
                cache_set(cache_key, "news", norm)
                return attach_provenance(norm, source=src.name, market=market, data_type="news")
        except Exception as exc:
            logger.warning("Async source '%s' failed news for %s:%s: %s", src.name, market, code, exc)
            if len(candidates) == 1:
                raise
    return pd.DataFrame(columns=NEWS_COLUMNS)


async def _asearch_symbols(
    query: str,
    market: Optional[str] = None,
    limit: int = 10,
    source: Optional[Union[str, DataSource]] = None,
    **kwargs,
) -> pd.DataFrame:
    market_norm = market.lower() if market else None
    candidates = resolve_candidates(market_norm, "search", source)
    for src in candidates:
        cache_key = make_cache_key(
            "search", source=src.name, market=market_norm or "*",
            query=query.strip().lower(), limit=str(limit),
        )
        cached = cache_get(cache_key, "search")
        if cached is not None:
            return attach_provenance(cached, source=src.name, market=market_norm or "*", data_type="search")
        try:
            df = await src.search_symbols_async(query=query, market=market_norm, limit=limit, **kwargs)
            if df is not None and not df.empty:
                norm = normalize_columns(df, SEARCH_COLUMNS)
                cache_set(cache_key, "search", norm)
                return attach_provenance(norm, source=src.name, market=market_norm or "*", data_type="search")
        except Exception as exc:
            logger.warning("Async source '%s' failed symbol search for '%s': %s", src.name, query, exc)
            if len(candidates) == 1:
                raise
    return pd.DataFrame(columns=SEARCH_COLUMNS)

# yquoter/sources/spider/client.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Async HTTP crawling helpers used by the built-in Eastmoney spider source."""

import asyncio
from datetime import datetime, timedelta
from typing import Callable, Dict, List, Tuple

import httpx
import pandas as pd

from yquoter.core.config import EASTMONEY_REALTIME_MAPPING
from yquoter.core.logger import get_logger
from yquoter.core.runtime import ensure_event_loop, retry_async_get, run_async

logger = get_logger(__name__)

_ASYNC_HEADERS: Dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Referer": "https://quote.eastmoney.com/",
}


def get_request_headers(datasource: str) -> Dict[str, str]:
    """Return HTTP headers with an appropriate Referer for *datasource*."""
    headers = {
        "User-Agent": _ASYNC_HEADERS["User-Agent"],
        "Accept": _ASYNC_HEADERS["Accept"],
        "Accept-Encoding": _ASYNC_HEADERS["Accept-Encoding"],
        "Connection": _ASYNC_HEADERS["Connection"],
    }
    ref_map = {
        "eastmoney": "https://quote.eastmoney.com/",
        "easymoney": "https://quote.eastmoney.com/",
        "easymoney_basic": "https://quote.eastmoney.com/",
        "xueqiu": "https://xueqiu.com/",
        "sina": "https://finance.sina.com.cn/",
    }
    ref = ref_map.get(datasource.lower())
    if ref:
        headers["Referer"] = ref
    return headers


def crawl_kline_segments(
    start_date: str,
    end_date: str,
    make_url: Callable[[str, str], str],
    parse_kline: Callable[[Dict], List[List[str]]],
    sleep_seconds: float = 1.03,
    segment_days: int = 365,
) -> pd.DataFrame:
    """Sync front-end for segmented historical K-line crawling."""
    return run_async(
        async_crawl_kline_segments(
            start_date, end_date, make_url, parse_kline, sleep_seconds, segment_days
        )
    )


def crawl_realtime_data(
    make_url: Callable[[], str],
    parse_realtime_data: Callable[[Dict], List[List[str]]],
    url_fields: List[str],
    user_fields: List[str],
) -> pd.DataFrame:
    """Sync front-end for real-time quote crawling."""
    return run_async(
        async_crawl_realtime_data(make_url, parse_realtime_data, url_fields, user_fields)
    )


def crawl_structured_data(
    make_url: Callable[[], str],
    parse_data: Callable[[Dict], List[List]],
    final_columns: List[str],
    datasource: str,
    sleep_seconds: float = 0.5,
) -> pd.DataFrame:
    """Sync front-end for structured JSON endpoint crawling."""
    return run_async(
        async_crawl_structured_data(make_url, parse_data, final_columns, datasource, sleep_seconds)
    )


async def async_crawl_kline_segments(
    start_date: str,
    end_date: str,
    make_url: Callable[[str, str], str],
    parse_kline: Callable[[Dict], List[List[str]]],
    sleep_seconds: float = 1.03,
    segment_days: int = 365,
) -> pd.DataFrame:
    """Fetch K-line date segments concurrently under a semaphore."""
    start_dt = datetime.strptime(start_date, "%Y%m%d")
    end_dt = datetime.strptime(end_date, "%Y%m%d")
    segments: List[Tuple[str, str]] = []
    cur = start_dt
    while cur <= end_dt:
        seg_end = min(cur + timedelta(days=segment_days), end_dt)
        segments.append((cur.strftime("%Y%m%d"), seg_end.strftime("%Y%m%d")))
        cur = seg_end + timedelta(days=1)

    _, client, semaphore = ensure_event_loop()

    async def _fetch_one(beg: str, end: str) -> List[List[str]]:
        async with semaphore:
            url = make_url(beg, end)
            resp = await retry_async_get(client, url, _ASYNC_HEADERS)
            resp.raise_for_status()
            rows = parse_kline(resp.json())
            await asyncio.sleep(sleep_seconds)
            return rows or []

    all_segments = await asyncio.gather(
        *(_fetch_one(beg, end) for beg, end in segments),
        return_exceptions=True,
    )

    all_data: List[List[str]] = []
    for result in all_segments:
        if isinstance(result, Exception):
            logger.error("K-line segment fetch failed: %s", result)
            continue
        all_data.extend(result)

    if not all_data:
        logger.warning("K-line async crawl completed with no data.")
        return pd.DataFrame()

    df = pd.DataFrame(
        all_data,
        columns=[
            "date",
            "open",
            "high",
            "low",
            "close",
            "vol",
            "amount",
            "change%",
            "turnover%",
            "change",
            "amplitude%",
        ],
    )
    for col in df.columns[1:]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


async def async_crawl_realtime_data(
    make_url: Callable[[], str],
    parse_realtime_data: Callable[[Dict], List[List[str]]],
    url_fields: List[str],
    user_fields: List[str],
) -> pd.DataFrame:
    """Fetch real-time quotes asynchronously."""
    _, client, semaphore = ensure_event_loop()
    rows: List[List[str]] = []
    url = make_url()

    try:
        async with semaphore:
            resp = await retry_async_get(client, url, _ASYNC_HEADERS)
            resp.raise_for_status()
            parsed = parse_realtime_data(resp.json())
            if parsed:
                rows = parsed
    except Exception as exc:
        logger.error("Error fetching real-time data: %s", exc)

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows, columns=url_fields)
    df.rename(columns=EASTMONEY_REALTIME_MAPPING, inplace=True)
    return df[user_fields]


async def async_crawl_structured_data(
    make_url: Callable[[], str],
    parse_data: Callable[[Dict], List[List]],
    final_columns: List[str],
    datasource: str,
    sleep_seconds: float = 0.5,
) -> pd.DataFrame:
    """Fetch structured JSON payloads (profiles, factors, financials)."""
    _, client, semaphore = ensure_event_loop()
    headers = get_request_headers(datasource)
    all_data: List[List] = []

    await asyncio.sleep(sleep_seconds)
    url = make_url()

    try:
        async with semaphore:
            resp = await retry_async_get(client, url, headers)
            resp.raise_for_status()
            rows = parse_data(resp.json())
        if rows:
            all_data.extend(rows)
    except httpx.HTTPStatusError as exc:
        logger.error("HTTP error from %s: %s", datasource, exc)
    except Exception as exc:
        logger.error("Request/parsing error from %s: %s", datasource, exc)

    if not all_data:
        return pd.DataFrame(columns=final_columns)

    df = pd.DataFrame(all_data, columns=final_columns)
    for col in df.columns:
        if df[col].dtype == object:
            # Avoid silently converting code/date identifier columns to numeric.
            if col.upper() in ("CODE", "SECURITY_CODE", "TRADE_DATE", "REPORT_DATE", "REPORTDATE", "LISTING_DATE"):
                continue
            converted = pd.to_numeric(df[col], errors="coerce")
            if converted.notna().any():
                df[col] = converted
    return df

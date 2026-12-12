# yquoter/sources/tushare.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""TuShare Pro API DataSource implementation."""

import datetime
from typing import List, Optional

import pandas as pd

from yquoter.core.config import (
    REALTIME_STANDARD_FIELDS,
    TUSHARE_REALTIME_MAPPING,
    get_tushare_token,
)
from yquoter.core.exceptions import (
    CodeFormatError,
    ConfigError,
    DataFetchError,
    TuShareAPIError,
    TuShareNotImportableError,
)
from yquoter.core.logger import get_logger
from yquoter.core.utils import convert_code_to_tushare, filter_fields
from yquoter.sources.base import DataSource
from yquoter.sources.registry import register_builtin_source

logger = get_logger(__name__)

_pro = None
_ts_module = None


def _check_tushare_token(ts_module, token: str) -> bool:
    """Validate a TuShare token against a lightweight daily query."""
    try:
        ts_module.set_token(token)
        pro = ts_module.pro_api(token)
        df = pro.daily(ts_code="000001.SZ", start_date="20180701", end_date="20180718")
        if df is not None:
            return True
        logger.warning("TuShare API returned None during token validation.")
        return False
    except Exception as exc:
        raise TuShareAPIError(f"Tushare Token verification failed: {exc}") from exc


def init_tushare(token: Optional[str] = None) -> None:
    """Initialize, validate, and register the TuShare Pro data source."""
    try:
        import tushare as ts
    except ImportError as exc:
        raise TuShareNotImportableError(
            "Tushare library not found. Install with: pip install yquoter[tushare]"
        ) from exc

    resolved_token = token or get_tushare_token()
    if not resolved_token:
        raise ConfigError(
            "TuShare Token not provided. Pass token or set TUSHARE_TOKEN in environment/.env."
        )

    if _check_tushare_token(ts, resolved_token):
        global _pro, _ts_module
        _ts_module = ts
        _pro = ts.pro_api(resolved_token)
        register_builtin_source(TushareDataSource())
        logger.info("TuShare data source successfully registered.")


def get_pro():
    """Return the initialized TuShare ``pro_api`` client."""
    if _pro is None:
        raise ConfigError(
            "TuShare not initialized. Please call init_tushare() before fetching data."
        )
    return _pro


def _fetch_tushare(
    market: str, code: str, start: str, end: str, klt: int = 101, fqt: int = 1
) -> pd.DataFrame:
    pro = get_pro()
    if _ts_module is None:
        raise ConfigError("Tushare module object not found (internal state error).")

    ts_code = convert_code_to_tushare(code, market)
    freq = {101: "D", 102: "W", 103: "M"}.get(klt, "D")
    adj = {0: None, 1: "qfq", 2: "hfq"}.get(fqt, None)

    if market == "cn":
        return _ts_module.pro_bar(
            ts_code=ts_code, start_date=start, end_date=end, freq=freq, adj=adj, asset="E"
        )
    if market == "hk":
        return pro.hk_daily(ts_code=ts_code, start_date=start, end_date=end)
    if market == "us":
        return pro.us_daily(ts_code=ts_code, start_date=start, end_date=end)
    raise CodeFormatError(f"Unsupported market: {market}")


def get_stock_history_tushare(
    market: str, code: str, start: str, end: str, klt: int = 101, fqt: int = 1
) -> pd.DataFrame:
    """Fetch standardized historical OHLCV data from TuShare Pro."""
    try:
        df = _fetch_tushare(market, code, start, end, klt=klt, fqt=fqt)
    except DataFetchError as exc:
        logger.error("TuShare API failed for %s:%s: %s", market, code, exc)
        return pd.DataFrame()

    if df is None or df.empty:
        return pd.DataFrame()

    df.sort_values(df.columns[1], inplace=True)
    df.reset_index(drop=True, inplace=True)
    if "trade_date" in df.columns:
        df.rename(columns={"trade_date": "date"}, inplace=True)

    standard_cols = ["date", "open", "high", "low", "close", "vol", "amount"]
    available = [c for c in standard_cols if c in df.columns]
    return df[available] if available else df


def get_stock_realtime_tushare(
    market: str, code: str, field: Optional[List[str]] = None
) -> pd.DataFrame:
    """Fetch real-time A-share quotes from TuShare Pro."""
    pro = get_pro()
    ts_code = convert_code_to_tushare(code, market)
    df = pd.DataFrame()

    if market == "cn":
        try:
            df = pro.rt_k(ts_code=ts_code)
        except DataFetchError as exc:
            logger.error("TuShare realtime API failed for %s:%s: %s", market, code, exc)
    elif market in ("hk", "us"):
        logger.warning("Realtime data for '%s' is not implemented via TuShare.", market)
    else:
        raise CodeFormatError(f"Unsupported market: {market}")

    df.rename(columns=TUSHARE_REALTIME_MAPPING, inplace=True)
    fields_to_filter = field if field is not None else list(REALTIME_STANDARD_FIELDS)
    if df.empty:
        return pd.DataFrame(columns=fields_to_filter)

    current_date = datetime.datetime.now().strftime("%Y%m%d %H:%M")
    loc = 0
    if "code" in df.columns:
        loc = df.columns.get_loc("code") + 1
    elif "name" in df.columns:
        loc = df.columns.get_loc("name") + 1
    df.insert(loc=loc, column="datetime", value=current_date)
    return filter_fields(df, fields_to_filter)


class TushareDataSource(DataSource):
    """DataSource plugin wrapping the TuShare Pro API."""

    name = "tushare"
    supported_types = {"history", "realtime"}
    supported_markets = {"cn", "hk", "us"}
    supports_batch_realtime = False

    def is_available(self) -> bool:
        return _pro is not None

    @property
    def initialization_hint(self) -> str:
        return "Use yquoter.init_tushare(token) to enable the Tushare data source."

    def get_history(self, market, code, start, end, klt=101, fqt=1, **kwargs) -> pd.DataFrame:
        return get_stock_history_tushare(market, code, start, end, klt=klt, fqt=fqt)

    def get_realtime(self, market, code, fields=None, **kwargs) -> pd.DataFrame:
        return get_stock_realtime_tushare(market, code, field=fields)

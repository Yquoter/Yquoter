# yquoter/analytics/indicators.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Technical indicator calculations built on top of standardized OHLCV data."""

from datetime import datetime, timedelta
from typing import Callable, Optional, Union

import numpy as np
import pandas as pd

from yquoter.core.config import get_newest_df_path
from yquoter.core.exceptions import DataFetchError
from yquoter.core.logger import get_logger
from yquoter.core.utils import load_file_to_df, parse_date_str
from yquoter.sources.dispatcher import _get_stock_history

logger = get_logger(__name__)


def _filter_from_start(df: pd.DataFrame, real_start: Optional[str]) -> pd.DataFrame:
    """Filter *df* to rows on or after *real_start* using datetime comparison."""
    if real_start is None:
        return df
    cutoff = pd.to_datetime(real_start)
    return df[df["date"] >= cutoff]


def calc_indicator(
    df: Optional[Union[pd.DataFrame, str]] = None,
    market: Optional[str] = None,
    code: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    pre_days: int = 5,
    loader: Optional[Callable] = None,
    source=None,
    indicator_func: Optional[Callable] = None,
    **kwargs,
):
    """Generic indicator execution pipeline with warm-up window fetching.

    Accepts a preloaded DataFrame, a file path, or fetches OHLCV data
    automatically through the unified data source dispatcher.

    Args:
        df: Preloaded DataFrame or file path. If ``None``, fetches data.
        market: Market identifier (required when ``df`` is ``None``).
        code: Stock symbol (required when ``df`` is ``None``).
        start: Start date string.
        end: End date string.
        pre_days: Extra lookback days fetched prior to ``start`` for rolling
            indicator warm-up.
        loader: Optional custom data loader callable.
        source: Data source name or instance forwarded to the loader.
        indicator_func: Callable implementing the indicator computation.
        **kwargs: Additional keyword arguments passed to ``indicator_func``.

    Returns:
        Indicator result (``pd.DataFrame`` or ``dict``).
    """
    real_start: Optional[str] = None

    if df is None and market is None and code is None and start is None and end is None:
        path = get_newest_df_path()
        if "klt101" not in path:
            raise ValueError(
                "Indicator calculation could not be performed because klt!=101 in the latest df"
            )
        df = load_file_to_df(path)
        if not df.empty and "date" in df.columns:
            real_start = df["date"].iloc[0].strftime("%Y%m%d")

    if isinstance(df, str):
        df = load_file_to_df(df)
        if not df.empty and "date" in df.columns:
            real_start = df["date"].iloc[0].strftime("%Y%m%d")

    if df is None:
        if end is None:
            end = datetime.today().strftime("%Y%m%d")
        if start is None:
            real_start = (datetime.today() - timedelta(days=90)).strftime("%Y%m%d")
        else:
            real_start = parse_date_str(start, "%Y%m%d")
        input_start = datetime.strptime(real_start, "%Y%m%d") - timedelta(days=20 + pre_days)

        active_loader = loader or _get_stock_history
        df = active_loader(
            market,
            code,
            input_start.strftime("%Y%m%d"),
            end,
            source=source,
            fields="full",
        )
        if df is None or df.empty:
            raise DataFetchError(
                f"Failed to load data for {market}:{code} from "
                f"{input_start.strftime('%Y%m%d')} to {end}"
            )

    data = df.copy()
    data["date"] = pd.to_datetime(data["date"])
    data = data.sort_values("date").reset_index(drop=True)

    if real_start is None and start is not None:
        real_start = parse_date_str(start, "%Y%m%d")

    assert indicator_func is not None
    result = indicator_func(data, real_start, **kwargs)
    if isinstance(result, pd.DataFrame) and "date" in result.columns:
        result["date"] = pd.to_datetime(result["date"]).dt.strftime("%Y%m%d")
    return result


def _get_ma_n(
    market: Optional[str] = None,
    code: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    n: int = 5,
    df: Optional[pd.DataFrame] = None,
    source=None,
) -> pd.DataFrame:
    """Calculate N-period simple Moving Average (``MA{n}``)."""

    def _calc_ma(data: pd.DataFrame, real_start: Optional[str] = None, n: int = 5) -> pd.DataFrame:
        df_result = data.copy()
        df_result[f"MA{n}"] = df_result["close"].rolling(window=n, min_periods=1).mean().round(2)
        df_result = _filter_from_start(df_result, real_start)
        return df_result.reset_index(drop=True)

    return calc_indicator(
        df=df, market=market, code=code, start=start, end=end,
        pre_days=n, source=source, indicator_func=_calc_ma, n=n,
    )


def _get_rsi_n(
    market: Optional[str] = None,
    code: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    n: int = 5,
    df: Optional[pd.DataFrame] = None,
    source=None,
) -> pd.DataFrame:
    """Calculate N-period Relative Strength Index (``RSI{n}``)."""

    def _calc_rsi(data: pd.DataFrame, real_start: Optional[str] = None, n: int = 5) -> pd.DataFrame:
        work = data.copy()
        change = work["close"].diff()
        gain = change.where(change > 0, 0)
        loss = -change.where(change < 0, 0)
        avg_gain = gain.rolling(window=n, min_periods=1).mean()
        avg_loss = loss.rolling(window=n, min_periods=1).mean()
        rs = avg_gain / avg_loss.replace(0, 0.0001)
        rsi_col = f"RSI{n}"
        work[rsi_col] = (100 - (100 / (1 + rs))).round(2)
        result = _filter_from_start(work[["date", rsi_col]], real_start).copy()
        return result.reset_index(drop=True)

    return calc_indicator(
        df=df, market=market, code=code, start=start, end=end,
        pre_days=n, source=source, indicator_func=_calc_rsi, n=n,
    )


def _get_boll_n(
    market: Optional[str] = None,
    code: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    n: int = 20,
    df: Optional[pd.DataFrame] = None,
    source=None,
) -> pd.DataFrame:
    """Calculate N-period Bollinger Bands (``upper``, ``mid``, ``lower``)."""

    def _calc_boll(data: pd.DataFrame, real_start: Optional[str] = None, n: int = 20) -> pd.DataFrame:
        work = data.copy()
        ma_values = work["close"].rolling(window=n, min_periods=1).mean().round(2)
        std_values = work["close"].rolling(window=n, min_periods=1).std().round(2)
        work["upper"] = (ma_values + 2 * std_values).round(2)
        work["lower"] = (ma_values - 2 * std_values).round(2)
        work["mid"] = ma_values
        filtered = _filter_from_start(work, real_start)
        return filtered[["date", "upper", "mid", "lower"]].copy().reset_index(drop=True)

    return calc_indicator(
        df=df, market=market, code=code, start=start, end=end,
        pre_days=n, source=source, indicator_func=_calc_boll, n=n,
    )


def _get_vol_ratio(
    market: Optional[str] = None,
    code: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    n: int = 20,
    df: Optional[pd.DataFrame] = None,
    source=None,
) -> pd.DataFrame:
    """Calculate volume ratio against the N-period rolling average volume."""

    def _calc_vol_ratio(
        data: pd.DataFrame, real_start: Optional[str] = None, n: int = 20
    ) -> pd.DataFrame:
        work = data.copy()
        result_col = f"vol_ratio{n}"
        avg_vol = work["vol"].rolling(window=n, min_periods=1).mean().round(2)
        work[result_col] = (work["vol"] / avg_vol).round(2)
        result = _filter_from_start(work[["date", result_col]], real_start).copy()
        return result.reset_index(drop=True)

    return calc_indicator(
        df=df, market=market, code=code, start=start, end=end,
        pre_days=n, source=source, indicator_func=_calc_vol_ratio, n=n,
    )


def _get_max_drawdown(
    market: Optional[str] = None,
    code: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    n: int = 5,
    df: Optional[pd.DataFrame] = None,
    source=None,
) -> dict:
    """Calculate maximum drawdown and recovery metrics over the period."""

    def _calc_max_drawdown(
        data: pd.DataFrame, real_start: Optional[str] = None, n: int = 5
    ) -> dict:
        work = _filter_from_start(data, real_start).copy().reset_index(drop=True)
        work["cum_max"] = work["close"].cummax()
        work["drawdown"] = work["close"] - work["cum_max"]
        max_drawdown = work["drawdown"].min()
        trough_idx = work["drawdown"].idxmin()
        peak_idx = work.loc[:trough_idx, "cum_max"].idxmax()

        post_trough_df = work.loc[trough_idx:]
        recovery_candidates = post_trough_df[post_trough_df["close"] >= work["close"][peak_idx]]
        recovery_success = False
        recovery_days = None
        recovery_date = None
        if not recovery_candidates.empty:
            recovery_success = True
            recovery_row = recovery_candidates.loc[recovery_candidates["date"].idxmin()]
            recovery_days = (recovery_row["date"] - work["date"][trough_idx]).days
            recovery_date = recovery_row["date"]

        return {
            "max_drawdown": float(max_drawdown),
            "max_drawdown_peak_date": str(work["date"][peak_idx].date()),
            "max_drawdown_peak_price": float(work["close"][peak_idx]),
            "max_drawdown_trough_date": str(work["date"][trough_idx].date()),
            "max_drawdown_trough_price": float(work["close"][trough_idx]),
            "recovery_success": bool(recovery_success),
            "recovery_days": int(recovery_days) if recovery_days is not None else None,
            "recovery_date": str(recovery_date.date()) if recovery_date is not None else None,
        }

    return calc_indicator(
        df=df, market=market, code=code, start=start, end=end,
        pre_days=n, source=source, indicator_func=_calc_max_drawdown, n=n,
    )


def _get_rv_n(
    market: Optional[str] = None,
    code: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    n: int = 5,
    df: Optional[pd.DataFrame] = None,
    source=None,
) -> pd.DataFrame:
    """Calculate N-period rolling volatility (``RV{n}``) from log returns."""

    def _calc_rv(data: pd.DataFrame, real_start: Optional[str] = None, n: int = 5) -> pd.DataFrame:
        work = data.copy()
        work["log_change"] = np.log(work["close"] / work["close"].shift(1))
        rv_col = f"RV{n}"
        work[rv_col] = work["log_change"].rolling(window=n, min_periods=1).std() * np.sqrt(n)
        result = _filter_from_start(work[["date", rv_col]], real_start).copy()
        return result.reset_index(drop=True)

    return calc_indicator(
        df=df, market=market, code=code, start=start, end=end,
        pre_days=n, source=source, indicator_func=_calc_rv, n=n,
    )

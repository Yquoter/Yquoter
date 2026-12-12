# yquoter/interfaces/compat.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Deprecated module-level function wrappers preserved for backward compatibility."""

from functools import wraps
from typing import Any, Callable, Optional, TypeVar, Union
import warnings

import pandas as pd

from yquoter.analytics.indicators import (
    _get_boll_n,
    _get_ma_n,
    _get_max_drawdown,
    _get_rsi_n,
    _get_rv_n,
    _get_vol_ratio,
)
from yquoter.reporting.engine import _generate_stock_report
from yquoter.sources.dispatcher import (
    _get_stock_factors,
    _get_stock_financials,
    _get_stock_history,
    _get_stock_profile,
    _get_stock_realtime,
)

F = TypeVar("F", bound=Callable[..., Any])


def deprecated(new_api: str, version: str = "0.3.0") -> Callable[[F], F]:
    """Mark a legacy callable as deprecated in favor of *new_api*."""

    def decorator(func: F) -> F:
        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            warnings.warn(
                f"Function '{func.__module__}.{func.__qualname__}' is deprecated "
                f"since version {version}. Please use '{new_api}' instead.",
                category=DeprecationWarning,
                stacklevel=2,
            )
            return func(*args, **kwargs)

        return wrapper  # type: ignore[return-value]

    return decorator


@deprecated(new_api="Stock.get_history()", version="0.3.0")
def get_stock_history(
    market: str,
    code: str,
    start: Optional[str] = None,
    end: Optional[str] = None,
    klt: Union[str, int] = 101,
    fqt: int = 1,
    fields: str = "basic",
    source: Optional[str] = None,
    **kwargs,
) -> pd.DataFrame:
    return _get_stock_history(market, code, start, end, klt, fqt, fields, source, **kwargs)


@deprecated(new_api="Stock.get_realtime()", version="0.3.0")
def get_stock_realtime(
    market: str,
    code: Union[str, list[str]],
    fields: Optional[Union[str, list[str]]] = None,
    source: Optional[str] = None,
    **kwargs,
) -> pd.DataFrame:
    return _get_stock_realtime(market, code, fields, source, **kwargs)


@deprecated(new_api="Stock.get_profile()", version="0.3.0")
def get_stock_profile(
    market: str,
    code: str,
    source: Optional[str] = None,
    **kwargs,
) -> pd.DataFrame:
    return _get_stock_profile(market, code, source, **kwargs)


@deprecated(new_api="Stock.get_factors()", version="0.3.0")
def get_stock_factors(
    market: str,
    code: str,
    trade_date: str,
    source: Optional[str] = None,
    **kwargs,
) -> pd.DataFrame:
    return _get_stock_factors(market, code, trade_date, source, **kwargs)


@deprecated(new_api="Stock.get_financials()", version="0.3.0")
def get_stock_financials(
    market: str,
    code: str,
    end_day: str,
    report_type: str = "CWBB",
    limit: int = 12,
    source: Optional[str] = None,
    **kwargs,
) -> pd.DataFrame:
    return _get_stock_financials(market, code, end_day, report_type, limit, source, **kwargs)


@deprecated(new_api="Stock.get_ma()", version="0.3.0")
def get_ma_n(
    market: Optional[str] = None,
    code: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    n: int = 5,
    df: Optional[pd.DataFrame] = None,
) -> pd.DataFrame:
    return _get_ma_n(market, code, start, end, n, df)


@deprecated(new_api="Stock.get_boll()", version="0.3.0")
def get_boll_n(
    market: Optional[str] = None,
    code: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    n: int = 20,
    df: Optional[pd.DataFrame] = None,
) -> pd.DataFrame:
    return _get_boll_n(market, code, start, end, n, df)


@deprecated(new_api="Stock.get_vol_ratio()", version="0.3.0")
def get_vol_ratio(
    market: Optional[str] = None,
    code: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    n: int = 20,
    df: Optional[pd.DataFrame] = None,
) -> pd.DataFrame:
    return _get_vol_ratio(market, code, start, end, n, df)


@deprecated(new_api="Stock.get_max_drawdown()", version="0.3.0")
def get_max_drawdown(
    market: Optional[str] = None,
    code: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    n: int = 5,
    df: Optional[pd.DataFrame] = None,
) -> dict:
    return _get_max_drawdown(market, code, start, end, n, df)


@deprecated(new_api="Stock.get_rsi()", version="0.3.0")
def get_rsi_n(
    market: Optional[str] = None,
    code: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    n: int = 5,
    df: Optional[pd.DataFrame] = None,
) -> pd.DataFrame:
    return _get_rsi_n(market, code, start, end, n, df)


@deprecated(new_api="Stock.get_rv()", version="0.3.0")
def get_rv_n(
    market: Optional[str] = None,
    code: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    n: int = 5,
    df: Optional[pd.DataFrame] = None,
) -> pd.DataFrame:
    return _get_rv_n(market, code, start, end, n, df)


@deprecated(new_api="Stock.get_report()", version="0.3.0")
def generate_stock_report(
    market: Optional[str] = None,
    code: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    source: Optional[str] = None,
    language: str = "en",
    output_dir: Optional[str] = None,
    llm_provider: Optional[str] = None,
) -> str:
    return _generate_stock_report(
        market,
        code,
        start,
        end,
        source,
        language,
        output_dir,
        llm_provider=llm_provider,
    )

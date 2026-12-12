# yquoter/interfaces/sdk.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Object-oriented Python SDK entry point (:class:`Stock`)."""

from __future__ import annotations

from typing import Literal, Optional, TYPE_CHECKING, Union

import pandas as pd

from yquoter.analytics.indicators import (
    _get_boll_n,
    _get_ma_n,
    _get_max_drawdown,
    _get_rsi_n,
    _get_rv_n,
    _get_vol_ratio,
)
from yquoter.core.logger import get_logger
from yquoter.reporting.engine import _generate_stock_report
from yquoter.sources.base import DataSource
from yquoter.sources.dispatcher import (
    _get_stock_factors,
    _get_stock_financials,
    _get_stock_history,
    _get_stock_profile,
    _get_stock_realtime,
)
from yquoter.sources.registry import _resolve_source

if TYPE_CHECKING:
    from yquoter.reporting.engine import ReportConfig

logger = get_logger(__name__)


class Stock:
    """Primary object-oriented interface for fetching stock data and analytics.

    Attributes:
        market: Normalized lowercase market identifier (e.g., ``"cn"``, ``"hk"``, ``"us"``).
        code: Stock ticker symbol.
        loader: Resolved name of the bound data source.
    """

    def __init__(
        self,
        market: str,
        code: str,
        loader: Optional[Union[str, DataSource]] = None,
    ) -> None:
        self.market = market.lower()
        self.code = code
        src = _resolve_source(loader)
        self.loader = src.name
        self._source_instance = src

    def __repr__(self) -> str:
        return f"Stock(market={self.market}, code={self.code})"

    def get_history(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        klt: Union[str, int] = 101,
        fqt: int = 1,
        fields: Literal["basic", "full"] = "basic",
    ) -> pd.DataFrame:
        """Fetch historical OHLCV K-line data."""
        return _get_stock_history(
            market=self.market,
            code=self.code,
            start=start_date,
            end=end_date,
            klt=klt,
            fqt=fqt,
            fields=fields,
            source=self._source_instance or self.loader,
        )

    def get_realtime(self, fields: Optional[Union[str, list[str]]] = None) -> pd.DataFrame:
        """Fetch real-time quote snapshot."""
        return _get_stock_realtime(
            market=self.market,
            code=self.code,
            fields=fields,
            source=self._source_instance or self.loader,
        )

    def get_profile(self) -> pd.DataFrame:
        """Fetch company profile metadata."""
        return _get_stock_profile(
            market=self.market,
            code=self.code,
            source=self._source_instance or self.loader,
        )

    def get_factors(self, trade_date: str) -> pd.DataFrame:
        """Fetch valuation factors for *trade_date*."""
        return _get_stock_factors(
            market=self.market,
            code=self.code,
            trade_date=trade_date,
            source=self._source_instance or self.loader,
        )

    def get_financials(
        self,
        end_day: str,
        report_type: Literal["CWBB", "LRB", "ZCFZB", "XJLLB", "YJBB"] = "CWBB",
        limit: int = 12,
    ) -> pd.DataFrame:
        """Fetch financial statements."""
        return _get_stock_financials(
            market=self.market,
            code=self.code,
            end_day=end_day,
            report_type=report_type,
            limit=limit,
            source=self._source_instance or self.loader,
        )

    def get_ma(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        n: int = 5,
    ) -> pd.DataFrame:
        """Calculate N-period Moving Average (MA)."""
        return _get_ma_n(
            market=self.market,
            code=self.code,
            start=start_date,
            end=end_date,
            n=n,
            source=self._source_instance or self.loader,
        )

    def get_rv(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        n: int = 5,
    ) -> pd.DataFrame:
        """Calculate N-period rolling volatility (RV)."""
        return _get_rv_n(
            market=self.market,
            code=self.code,
            start=start_date,
            end=end_date,
            n=n,
            source=self._source_instance or self.loader,
        )

    def get_rsi(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        n: int = 5,
    ) -> pd.DataFrame:
        """Calculate N-period Relative Strength Index (RSI)."""
        return _get_rsi_n(
            market=self.market,
            code=self.code,
            start=start_date,
            end=end_date,
            n=n,
            source=self._source_instance or self.loader,
        )

    def get_boll(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        n: int = 20,
    ) -> pd.DataFrame:
        """Calculate N-period Bollinger Bands."""
        return _get_boll_n(
            market=self.market,
            code=self.code,
            start=start_date,
            end=end_date,
            n=n,
            source=self._source_instance or self.loader,
        )

    def get_vol_ratio(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        n: int = 20,
    ) -> pd.DataFrame:
        """Calculate volume ratio relative to N-period average volume."""
        return _get_vol_ratio(
            market=self.market,
            code=self.code,
            start=start_date,
            end=end_date,
            n=n,
            source=self._source_instance or self.loader,
        )

    def get_max_drawdown(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        n: int = 5,
    ) -> dict:
        """Calculate maximum drawdown and recovery metrics."""
        return _get_max_drawdown(
            market=self.market,
            code=self.code,
            start=start_date,
            end=end_date,
            n=n,
            source=self._source_instance or self.loader,
        )

    def get_report(
        self,
        start: Optional[str] = None,
        end: Optional[str] = None,
        language: Literal["cn", "en"] = "en",
        output_dir: Optional[str] = None,
        llm_provider: Optional[str] = None,
        config: Optional[ReportConfig] = None,
    ) -> str:
        """Generate a comprehensive Markdown or HTML stock report."""
        if config is not None:
            return _generate_stock_report(
                market=self.market,
                code=self.code,
                start=start,
                end=end,
                source=self._source_instance or self.loader,
                config=config,
            )
        return _generate_stock_report(
            market=self.market,
            code=self.code,
            start=start,
            end=end,
            source=self._source_instance or self.loader,
            language=language,
            output_dir=output_dir,
            llm_provider=llm_provider,
        )

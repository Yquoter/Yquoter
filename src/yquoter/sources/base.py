# yquoter/sources/base.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Abstract base class for all built-in and third-party Yquoter data sources."""

from abc import ABC, abstractmethod
import asyncio
from typing import List, Optional, Set, Union

import pandas as pd

from yquoter.core.exceptions import DataSourceError


class DataSource(ABC):
    """Abstract base class for Yquoter data source plugins.

    Plugins declare supported capabilities via :attr:`supported_types` and
    override the corresponding synchronous (and optionally native async)
    retrieval methods. Default async methods delegate to the synchronous
    methods via ``asyncio.get_running_loop().run_in_executor``.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Unique lowercase identifier for this source (e.g., ``"sec_edgar"``)."""

    @property
    def supported_types(self) -> Set[str]:
        """Set of data types implemented by this source.

        Valid values: ``"history"``, ``"realtime"``, ``"financials"``,
        ``"profile"``, ``"factors"``, ``"filings"``, ``"news"``, ``"search"``.
        """
        return set()

    @property
    def supported_markets(self) -> Set[str]:
        """Set of markets supported by this source (e.g., ``{"cn", "hk", "us"}``)."""
        return {"cn", "hk", "us"}

    @property
    def supports_batch_realtime(self) -> bool:
        """Return True if :meth:`get_realtime` accepts a list of symbols."""
        return True

    @property
    def initialization_hint(self) -> Optional[str]:
        """Optional setup message shown when a recognized source is inactive."""
        return None

    def is_available(self) -> bool:
        """Return True when required optional packages and credentials are ready.

        Sources that require optional libraries (e.g., ``yfinance``) or API
        credentials (e.g., Alpaca, TuShare) override this method so
        :class:`~yquoter.sources.router.SourceRouter` can transparently skip
        unconfigured providers during automatic routing.
        """
        return True

    # ------------------------------------------------------------------
    # Synchronous API
    # ------------------------------------------------------------------

    def get_history(
        self,
        market: str,
        code: str,
        start: str,
        end: str,
        klt: int = 101,
        fqt: int = 1,
        fields: str = "basic",
        **kwargs,
    ) -> pd.DataFrame:
        """Fetch historical OHLCV K-line data."""
        raise DataSourceError(f"Data source '{self.name}' does not support history data.")

    def get_realtime(
        self,
        market: str,
        code: Union[str, List[str]],
        fields: Optional[Union[str, List[str]]] = None,
        **kwargs,
    ) -> pd.DataFrame:
        """Fetch real-time quotes for one or multiple stock symbols."""
        raise DataSourceError(f"Data source '{self.name}' does not support realtime data.")

    def get_financials(
        self,
        market: str,
        code: str,
        end_day: str = "",
        report_type: str = "CWBB",
        limit: int = 12,
        **kwargs,
    ) -> pd.DataFrame:
        """Fetch financial statements."""
        raise DataSourceError(f"Data source '{self.name}' does not support financials data.")

    def get_profile(
        self,
        market: str,
        code: str,
        **kwargs,
    ) -> pd.DataFrame:
        """Fetch company profile metadata."""
        raise DataSourceError(f"Data source '{self.name}' does not support profile data.")

    def get_factors(
        self,
        market: str,
        code: str,
        trade_date: str,
        **kwargs,
    ) -> pd.DataFrame:
        """Fetch valuation or fundamental factors for a trading date."""
        raise DataSourceError(f"Data source '{self.name}' does not support factors data.")

    def get_filings(
        self,
        market: str,
        code: str,
        form_types: Optional[List[str]] = None,
        limit: int = 10,
        **kwargs,
    ) -> pd.DataFrame:
        """Fetch regulatory filings metadata (e.g., SEC 10-K, 10-Q, 8-K)."""
        raise DataSourceError(f"Data source '{self.name}' does not support filings data.")

    def get_news(
        self,
        market: str,
        code: str,
        limit: int = 20,
        **kwargs,
    ) -> pd.DataFrame:
        """Fetch recent company news items."""
        raise DataSourceError(f"Data source '{self.name}' does not support news data.")

    def search_symbols(
        self,
        query: str,
        market: Optional[str] = None,
        limit: int = 10,
        **kwargs,
    ) -> pd.DataFrame:
        """Search tradable symbols by ticker prefix or company name."""
        raise DataSourceError(f"Data source '{self.name}' does not support symbol search.")

    # ------------------------------------------------------------------
    # Asynchronous API (override for native async I/O)
    # ------------------------------------------------------------------

    async def get_history_async(
        self,
        market: str,
        code: str,
        start: str,
        end: str,
        klt: int = 101,
        fqt: int = 1,
        fields: str = "basic",
        **kwargs,
    ) -> pd.DataFrame:
        """Async variant of :meth:`get_history`."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.get_history(
                market, code, start, end, klt=klt, fqt=fqt, fields=fields, **kwargs
            ),
        )

    async def get_realtime_async(
        self,
        market: str,
        code: Union[str, List[str]],
        fields: Optional[Union[str, List[str]]] = None,
        **kwargs,
    ) -> pd.DataFrame:
        """Async variant of :meth:`get_realtime`."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.get_realtime(market, code, fields=fields, **kwargs),
        )

    async def get_profile_async(
        self,
        market: str,
        code: str,
        **kwargs,
    ) -> pd.DataFrame:
        """Async variant of :meth:`get_profile`."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.get_profile(market, code, **kwargs),
        )

    async def get_factors_async(
        self,
        market: str,
        code: str,
        trade_date: str,
        **kwargs,
    ) -> pd.DataFrame:
        """Async variant of :meth:`get_factors`."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.get_factors(market, code, trade_date, **kwargs),
        )

    async def get_financials_async(
        self,
        market: str,
        code: str,
        end_day: str = "",
        report_type: str = "CWBB",
        limit: int = 12,
        **kwargs,
    ) -> pd.DataFrame:
        """Async variant of :meth:`get_financials`."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.get_financials(
                market, code, end_day, report_type=report_type, limit=limit, **kwargs
            ),
        )

    async def get_filings_async(
        self,
        market: str,
        code: str,
        form_types: Optional[List[str]] = None,
        limit: int = 10,
        **kwargs,
    ) -> pd.DataFrame:
        """Async variant of :meth:`get_filings`."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.get_filings(market, code, form_types=form_types, limit=limit, **kwargs),
        )

    async def get_news_async(
        self,
        market: str,
        code: str,
        limit: int = 20,
        **kwargs,
    ) -> pd.DataFrame:
        """Async variant of :meth:`get_news`."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.get_news(market, code, limit=limit, **kwargs),
        )

    async def search_symbols_async(
        self,
        query: str,
        market: Optional[str] = None,
        limit: int = 10,
        **kwargs,
    ) -> pd.DataFrame:
        """Async variant of :meth:`search_symbols`."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.search_symbols(query, market=market, limit=limit, **kwargs),
        )

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(name='{self.name}')"

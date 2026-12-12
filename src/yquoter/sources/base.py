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
        """Unique lowercase identifier for this source (e.g., ``"spider"``)."""

    @property
    def supported_types(self) -> Set[str]:
        """Set of data types implemented by this source.

        Valid values include ``"history"``, ``"realtime"``, ``"financials"``,
        ``"profile"``, and ``"factors"``.
        """
        return set()

    @property
    def supports_batch_realtime(self) -> bool:
        """Return True if :meth:`get_realtime` accepts a list of symbols."""
        return True

    @property
    def initialization_hint(self) -> Optional[str]:
        """Optional setup message shown when a recognized source is inactive."""
        return None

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
        raise DataSourceError(
            f"Data source '{self.name}' does not support history data."
        )

    def get_realtime(
        self,
        market: str,
        code: Union[str, List[str]],
        fields: Optional[Union[str, List[str]]] = None,
        **kwargs,
    ) -> pd.DataFrame:
        """Fetch real-time quotes for one or multiple stock symbols."""
        raise DataSourceError(
            f"Data source '{self.name}' does not support realtime data."
        )

    def get_financials(
        self,
        market: str,
        code: str,
        end_day: str,
        report_type: str = "CWBB",
        limit: int = 12,
        **kwargs,
    ) -> pd.DataFrame:
        """Fetch financial statements."""
        raise DataSourceError(
            f"Data source '{self.name}' does not support financials data."
        )

    def get_profile(
        self,
        market: str,
        code: str,
        **kwargs,
    ) -> pd.DataFrame:
        """Fetch company profile metadata."""
        raise DataSourceError(
            f"Data source '{self.name}' does not support profile data."
        )

    def get_factors(
        self,
        market: str,
        code: str,
        trade_date: str,
        **kwargs,
    ) -> pd.DataFrame:
        """Fetch valuation or fundamental factors for a trading date."""
        raise DataSourceError(
            f"Data source '{self.name}' does not support factors data."
        )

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
        end_day: str,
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

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(name='{self.name}')"

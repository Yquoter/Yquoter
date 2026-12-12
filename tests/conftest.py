"""Shared test fixtures for the Yquoter offline test suite.

All tests run strictly without network access and isolate filesystem caches,
logs, router overrides, and default source settings per test.
"""

from typing import List, Optional, Set, Union

import pandas as pd
import pytest

from yquoter.core.cache import get_manager
from yquoter.core.config import reset_config
from yquoter.sources.base import DataSource
from yquoter.sources.registry import get_default_source, set_default_source
from yquoter.sources.router import get_router


class MockDataSource(DataSource):
    """Synthetic DataSource returning deterministic DataFrames without networking."""

    def __init__(
        self,
        name: str = "mock",
        supported_types: Optional[Set[str]] = None,
        supported_markets: Optional[Set[str]] = None,
        supports_batch_realtime: bool = True,
        available: bool = True,
    ) -> None:
        self._name = name
        self._supported = supported_types or {
            "history", "realtime", "financials", "profile", "factors",
            "filings", "news", "search",
        }
        self._markets = supported_markets or {"cn", "hk", "us"}
        self._batch_rt = supports_batch_realtime
        self._available = available

    @property
    def name(self) -> str:
        return self._name

    @property
    def supported_types(self) -> Set[str]:
        return self._supported

    @property
    def supported_markets(self) -> Set[str]:
        return self._markets

    @property
    def supports_batch_realtime(self) -> bool:
        return self._batch_rt

    def is_available(self) -> bool:
        return self._available

    @staticmethod
    def _history_df() -> pd.DataFrame:
        return pd.DataFrame({
            "date": ["20260501", "20260502", "20260503"],
            "open": [1360.0, 1370.0, 1365.0],
            "high": [1380.0, 1385.0, 1375.0],
            "low": [1355.0, 1360.0, 1358.0],
            "close": [1375.0, 1365.0, 1370.0],
            "vol": [50000, 45000, 48000],
            "amount": [68750000, 61425000, 65760000],
        })

    @staticmethod
    def _realtime_df(code: Optional[Union[str, List[str]]] = None) -> pd.DataFrame:
        if isinstance(code, list):
            return pd.DataFrame([
                {"code": c, "close": 100.0, "vol": 1000, "datetime": "20260501 10:00"}
                for c in code
            ])
        return pd.DataFrame({
            "code": [code or "MOCK"],
            "close": [100.0],
            "vol": [1000],
            "open": [99.0],
            "high": [101.0],
            "low": [98.0],
        })

    @staticmethod
    def _profile_df() -> pd.DataFrame:
        return pd.DataFrame({
            "CODE": ["MOCK"],
            "NAME": ["Mock Company Ltd."],
            "INDUSTRY": ["Technology"],
            "MAIN_BUSINESS": ["Mocking data for tests"],
            "LISTING_DATE": ["2020-01-01"],
        })

    @staticmethod
    def _factors_df() -> pd.DataFrame:
        return pd.DataFrame({
            "TRADE_DATE": ["20260501"],
            "SECURITY_CODE": ["MOCK"],
            "PE_TTM": [15.0],
            "PB_MRQ": [2.0],
            "PS_TTM": [3.0],
        })

    @staticmethod
    def _financials_df() -> pd.DataFrame:
        return pd.DataFrame({
            "REPORT_DATE": ["20251231"],
            "SECURITY_CODE": ["MOCK"],
            "TOTAL_OPERATE_INCOME": [1000000.0],
        })

    @staticmethod
    def _filings_df() -> pd.DataFrame:
        return pd.DataFrame({
            "filing_date": ["2026-05-01"],
            "report_date": ["2026-03-31"],
            "form_type": ["10-Q"],
            "accession_number": ["0000320193-26-000001"],
            "title": ["Form 10-Q"],
            "url": ["https://www.sec.gov/Archives/edgar/data/320193/mock.htm"],
        })

    @staticmethod
    def _news_df() -> pd.DataFrame:
        return pd.DataFrame({
            "published_at": ["2026-05-01T12:00:00Z"],
            "title": ["Mock Corp beats Q1 estimates"],
            "source": ["MockWire"],
            "url": ["https://example.com/news/1"],
            "summary": ["Strong quarterly earnings."],
        })

    @staticmethod
    def _search_df(query: str = "MOCK", market: Optional[str] = None) -> pd.DataFrame:
        return pd.DataFrame({
            "market": [market or "us"],
            "code": [query.upper()],
            "name": [f"{query.upper()} Corp."],
            "exchange": ["US"],
            "asset_type": ["equity"],
        })

    def get_history(self, market, code, start, end, klt=101, fqt=1, **kwargs):
        return self._history_df()

    def get_realtime(self, market, code, fields=None, **kwargs):
        return self._realtime_df(code)

    def get_profile(self, market, code, **kwargs):
        return self._profile_df()

    def get_factors(self, market, code, trade_date, **kwargs):
        return self._factors_df()

    def get_financials(self, market, code, end_day="", report_type="CWBB", limit=12, **kwargs):
        return self._financials_df()

    def get_filings(self, market, code, form_types=None, limit=10, **kwargs):
        return self._filings_df()

    def get_news(self, market, code, limit=20, **kwargs):
        return self._news_df()

    def search_symbols(self, query, market=None, limit=10, **kwargs):
        return self._search_df(query, market)

    async def get_history_async(self, market, code, start, end, klt=101, fqt=1, **kwargs):
        return self._history_df()

    async def get_realtime_async(self, market, code, fields=None, **kwargs):
        return self._realtime_df(code)

    async def get_profile_async(self, market, code, **kwargs):
        return self._profile_df()

    async def get_factors_async(self, market, code, trade_date, **kwargs):
        return self._factors_df()

    async def get_filings_async(self, market, code, form_types=None, limit=10, **kwargs):
        return self._filings_df()

    async def get_news_async(self, market, code, limit=20, **kwargs):
        return self._news_df()

    async def search_symbols_async(self, query, market=None, limit=10, **kwargs):
        return self._search_df(query, market)


@pytest.fixture
def mock_source() -> MockDataSource:
    return MockDataSource()


@pytest.fixture
def sample_history_df() -> pd.DataFrame:
    return MockDataSource._history_df()


@pytest.fixture
def sample_profile_df() -> pd.DataFrame:
    return MockDataSource._profile_df()


@pytest.fixture
def sample_factors_df() -> pd.DataFrame:
    return MockDataSource._factors_df()


@pytest.fixture
def sample_financials_df() -> pd.DataFrame:
    return MockDataSource._financials_df()


@pytest.fixture
def l2_cache_dir(tmp_path, monkeypatch) -> str:
    cache_root = str(tmp_path / ".cache")
    monkeypatch.setenv("CACHE_ROOT", cache_root)
    reset_config()
    get_manager().initialize()
    return cache_root


@pytest.fixture(autouse=True)
def _isolate_test_environment(tmp_path, monkeypatch):
    """Isolate cache, log, router, and default source state per test."""
    monkeypatch.setenv("CACHE_ROOT", str(tmp_path / "cache"))
    monkeypatch.setenv("LOG_ROOT", str(tmp_path / "logs"))
    orig_default = get_default_source()
    reset_config()
    get_router().reset_routes()
    get_manager().initialize()
    yield
    set_default_source(orig_default)
    get_router().reset_routes()
    reset_config()

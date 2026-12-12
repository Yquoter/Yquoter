"""Shared test fixtures for the Yquoter offline test suite.

All tests run strictly without network access and isolate filesystem caches
and logs inside pytest's ``tmp_path`` so the repository working tree stays clean.
"""

from typing import List, Optional, Set, Union

import pandas as pd
import pytest

from yquoter.core.cache import get_manager
from yquoter.core.config import reset_config
from yquoter.sources.base import DataSource


class MockDataSource(DataSource):
    """Synthetic DataSource returning deterministic DataFrames without networking."""

    def __init__(
        self,
        name: str = "mock",
        supported_types: Optional[Set[str]] = None,
        supports_batch_realtime: bool = True,
    ) -> None:
        self._name = name
        self._supported = supported_types or {
            "history", "realtime", "financials", "profile", "factors",
        }
        self._batch_rt = supports_batch_realtime

    @property
    def name(self) -> str:
        return self._name

    @property
    def supported_types(self) -> Set[str]:
        return self._supported

    @property
    def supports_batch_realtime(self) -> bool:
        return self._batch_rt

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

    def get_history(self, market, code, start, end, klt=101, fqt=1, **kwargs):
        return self._history_df()

    def get_realtime(self, market, code, fields=None, **kwargs):
        return self._realtime_df(code)

    def get_profile(self, market, code, **kwargs):
        return self._profile_df()

    def get_factors(self, market, code, trade_date, **kwargs):
        return self._factors_df()

    def get_financials(self, market, code, end_day, report_type="CWBB", limit=12, **kwargs):
        return self._financials_df()

    async def get_history_async(self, market, code, start, end, klt=101, fqt=1, **kwargs):
        return self._history_df()

    async def get_realtime_async(self, market, code, fields=None, **kwargs):
        return self._realtime_df(code)

    async def get_profile_async(self, market, code, **kwargs):
        return self._profile_df()

    async def get_factors_async(self, market, code, trade_date, **kwargs):
        return self._factors_df()


@pytest.fixture
def mock_source() -> MockDataSource:
    """Return a MockDataSource supporting all five core data types."""
    return MockDataSource()


@pytest.fixture
def sample_history_df() -> pd.DataFrame:
    """Return a standard 3-row history DataFrame."""
    return MockDataSource._history_df()


@pytest.fixture
def sample_profile_df() -> pd.DataFrame:
    """Return a standard 1-row profile DataFrame."""
    return MockDataSource._profile_df()


@pytest.fixture
def sample_factors_df() -> pd.DataFrame:
    """Return a standard 1-row factors DataFrame."""
    return MockDataSource._factors_df()


@pytest.fixture
def sample_financials_df() -> pd.DataFrame:
    """Return a standard 1-row financials DataFrame."""
    return MockDataSource._financials_df()


@pytest.fixture
def l2_cache_dir(tmp_path, monkeypatch) -> str:
    """Provide an isolated temporary directory for L2 disk caching."""
    cache_root = str(tmp_path / ".cache")
    monkeypatch.setenv("CACHE_ROOT", cache_root)
    reset_config()
    get_manager().initialize()
    return cache_root


@pytest.fixture(autouse=True)
def _isolate_test_environment(tmp_path, monkeypatch):
    """Isolate L1/L2 cache and log paths per test to keep workspace clean."""
    monkeypatch.setenv("CACHE_ROOT", str(tmp_path / "cache"))
    monkeypatch.setenv("LOG_ROOT", str(tmp_path / "logs"))
    reset_config()
    get_manager().initialize()
    yield
    reset_config()

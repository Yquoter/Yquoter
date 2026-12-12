"""Universal DataSource contract tests for all built-in and mock plugins.

Every DataSource implementation must satisfy these baseline invariants so
SourceRouter and downstream quant/agent consumers can treat sources uniformly.
"""

import pytest

from tests.conftest import MockDataSource
from yquoter.core.exceptions import DataSourceError
from yquoter.core.schemas import VALID_DATA_TYPES
from yquoter.sources.alpaca import AlpacaDataSource
from yquoter.sources.sec_edgar import SecEdgarDataSource
from yquoter.sources.spider import SpiderDataSource
from yquoter.sources.tushare import TushareDataSource
from yquoter.sources.yfinance import YFinanceDataSource

ALL_SOURCES = [
    SpiderDataSource(),
    SecEdgarDataSource(),
    AlpacaDataSource(),
    YFinanceDataSource(),
    TushareDataSource(),
    MockDataSource(),
]

METHOD_BY_TYPE = {
    "history": lambda ds: ds.get_history("us", "AAPL", "20260501", "20260502"),
    "realtime": lambda ds: ds.get_realtime("us", "AAPL"),
    "profile": lambda ds: ds.get_profile("us", "AAPL"),
    "factors": lambda ds: ds.get_factors("us", "AAPL", "20260501"),
    "financials": lambda ds: ds.get_financials("us", "AAPL", "20260331"),
    "filings": lambda ds: ds.get_filings("us", "AAPL"),
    "news": lambda ds: ds.get_news("us", "AAPL"),
    "search": lambda ds: ds.search_symbols("AAPL", market="us"),
}


@pytest.mark.parametrize("ds", ALL_SOURCES, ids=lambda ds: ds.name)
class TestDataSourceContract:
    def test_identity_is_lowercase_nonempty(self, ds):
        assert isinstance(ds.name, str) and ds.name
        assert ds.name == ds.name.lower()

    def test_supported_types_are_valid_schema_types(self, ds):
        assert ds.supported_types
        assert ds.supported_types.issubset(VALID_DATA_TYPES)

    def test_supported_markets_nonempty_lowercase(self, ds):
        assert ds.supported_markets
        assert all(m == m.lower() for m in ds.supported_markets)

    def test_is_available_returns_bool(self, ds):
        assert isinstance(ds.is_available(), bool)

    def test_unsupported_types_raise_datasource_error(self, ds):
        unsupported = VALID_DATA_TYPES - ds.supported_types
        for dtype in unsupported:
            with pytest.raises(DataSourceError):
                METHOD_BY_TYPE[dtype](ds)

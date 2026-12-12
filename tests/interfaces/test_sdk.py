"""Tests for interfaces/sdk.py (Stock class and search_symbols helper)."""

import pandas as pd
import pytest

from tests.conftest import MockDataSource
from yquoter import ReportConfig, Stock, search_symbols
from yquoter.core.exceptions import DataSourceError
from yquoter.sources.registry import _SOURCE_REGISTRY, get_default_source, set_default_source


class TestStockInit:
    def test_default_loader_uses_auto_routing(self):
        s = Stock("cn", "600519")
        assert s.market == "cn"
        assert s.code == "600519"
        assert s.loader == "auto"
        assert s._source_instance is None

    def test_explicit_string_loader_locks_source(self):
        s = Stock("cn", "600519", loader="spider")
        assert s.loader == "spider"
        assert s._source_instance is not None
        assert s._source_instance.name == "spider"

    def test_with_datasource_instance(self):
        mock = MockDataSource()
        s = Stock("cn", "MOCK", loader=mock)
        assert s.loader == "mock"
        assert s._source_instance is mock

    def test_with_registered_mock_source(self):
        mock = MockDataSource(name="test_stock")
        _SOURCE_REGISTRY["test_stock"] = mock
        try:
            s = Stock("cn", "MOCK", loader="test_stock")
            assert s.loader == "test_stock"
            assert s._source_instance is mock
        finally:
            _SOURCE_REGISTRY.pop("test_stock", None)

    def test_invalid_loaders_raise(self):
        with pytest.raises(DataSourceError):
            Stock("cn", "X", loader="nonexistent")
        with pytest.raises(DataSourceError):
            Stock("cn", "X", loader=42)  # type: ignore[arg-type]


class TestStockMethods:
    @pytest.fixture(autouse=True)
    def _setup(self):
        _SOURCE_REGISTRY["test_stock"] = MockDataSource(name="test_stock")
        orig = get_default_source()
        set_default_source("test_stock")
        yield
        set_default_source(orig)
        _SOURCE_REGISTRY.pop("test_stock", None)

    def test_data_methods(self):
        s = Stock("us", "MOCK", loader="test_stock")
        assert not s.get_history(start_date="20260501", end_date="20260502").empty
        assert isinstance(s.get_realtime(), pd.DataFrame)
        assert "NAME" in s.get_profile().columns
        assert not s.get_factors(trade_date="20260501").empty
        assert not s.get_financials(end_day="20251231").empty
        assert not s.get_filings(form_types=["10-Q"]).empty
        assert not s.get_news(limit=5).empty
        assert not search_symbols("AAPL", market="us", source="test_stock").empty

    def test_get_report_with_isolated_output(self, tmp_path):
        s = Stock("cn", "MOCK", loader="test_stock")
        report = s.get_report(
            start="20260501",
            end="20260503",
            config=ReportConfig(output_dir=str(tmp_path)),
        )
        assert isinstance(report, str)
        assert len(report) > 50

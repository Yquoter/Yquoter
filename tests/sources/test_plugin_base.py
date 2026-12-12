"""Tests for DataSource ABC and built-in plugins (fully offline)."""

import pandas as pd
import pytest

from yquoter.core.config import REALTIME_STANDARD_FIELDS
from yquoter.core.exceptions import DataSourceError
from yquoter.sources.base import DataSource
from yquoter.sources.spider.source import (
    SpiderDataSource,
    _prepare_realtime_request,
    get_secid_of_eastmoney,
)
from yquoter.sources.tushare import TushareDataSource


class TestDataSourceABC:
    def test_abstract_class_cannot_be_instantiated(self):
        with pytest.raises(TypeError):
            DataSource()  # type: ignore[abstract]

    def test_default_methods_raise(self):
        class Minimal(DataSource):
            @property
            def name(self):
                return "minimal"

        ds = Minimal()
        with pytest.raises(DataSourceError, match="does not support"):
            ds.get_history("cn", "X", "20250101", "20250102")


class TestMockDataSource:
    def test_all_methods_return_dataframe(self, mock_source):
        df_h = mock_source.get_history("cn", "MOCK", "20250101", "20250102")
        assert isinstance(df_h, pd.DataFrame)
        assert len(df_h) == 3

        df_rt = mock_source.get_realtime("cn", "MOCK")
        assert isinstance(df_rt, pd.DataFrame)
        assert not df_rt.empty

    def test_supported_types(self, mock_source):
        assert {"history", "realtime"}.issubset(mock_source.supported_types)

    def test_batch_realtime_default(self, mock_source):
        assert mock_source.supports_batch_realtime is True


class TestSpiderDataSource:
    def test_identity_and_capabilities(self):
        ds = SpiderDataSource()
        assert ds.name == "spider"
        assert ds.supported_types == {
            "history", "realtime", "financials", "profile", "factors",
        }
        assert ds.supports_batch_realtime is True

    def test_secid_generation_supports_markets_and_us_exchanges(self):
        assert get_secid_of_eastmoney("cn", "600519") == "1.600519"
        assert get_secid_of_eastmoney("cn", "000001") == "0.000001"
        assert get_secid_of_eastmoney("hk", "700") == "116.00700"
        assert get_secid_of_eastmoney("us", "aapl") == "105.AAPL"
        assert get_secid_of_eastmoney("us", "NYSE:JPM") == "106.JPM"
        assert get_secid_of_eastmoney("us", "AMEX:SPY") == "107.SPY"
        assert get_secid_of_eastmoney("us", "106.BRK.B") == "106.BRK.B"

    def test_realtime_request_does_not_mutate_global_standard_fields(self):
        snapshot = list(REALTIME_STANDARD_FIELDS)
        _prepare_realtime_request("cn", "600519", fields=None)
        _prepare_realtime_request("us", "AAPL", fields=["open"])
        assert REALTIME_STANDARD_FIELDS == snapshot

    def test_get_history_delegates_without_network(self, monkeypatch):
        sample = pd.DataFrame({"date": ["20260501"], "close": [100.0]})
        monkeypatch.setattr(
            "yquoter.sources.spider.source.crawl_kline_segments",
            lambda *args, **kwargs: sample,
        )
        df = SpiderDataSource().get_history("cn", "600519", "20260501", "20260502")
        assert isinstance(df, pd.DataFrame)
        assert len(df) == 1

    def test_get_profile_delegates_without_network(self, monkeypatch):
        sample = pd.DataFrame({
            "CODE": ["SH600519"],
            "NAME": ["Moutai"],
            "LISTING_DATE": ["2001-08-27"],
            "MAIN_BUSINESS": ["Liquor"],
            "INDUSTRY": ["Consumer"],
        })
        monkeypatch.setattr(
            "yquoter.sources.spider.source.crawl_structured_data",
            lambda *args, **kwargs: sample,
        )
        df = SpiderDataSource().get_profile("cn", "600519")
        assert isinstance(df, pd.DataFrame)
        assert list(df.columns) == ["CODE", "NAME", "INDUSTRY", "MAIN_BUSINESS", "LISTING_DATE"]


class TestTushareDataSource:
    def test_identity_and_capabilities(self):
        ds = TushareDataSource()
        assert ds.name == "tushare"
        assert ds.supported_types == {"history", "realtime"}
        assert ds.supports_batch_realtime is False
        assert ds.initialization_hint is not None
        assert "init_tushare" in ds.initialization_hint

    def test_unsupported_type_raises(self):
        with pytest.raises(DataSourceError):
            TushareDataSource().get_profile("cn", "600519")

    def test_get_history_raises_without_init(self):
        with pytest.raises(Exception):
            TushareDataSource().get_history("cn", "600519", "20260501", "20260502")

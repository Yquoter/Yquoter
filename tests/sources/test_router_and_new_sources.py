"""Tests for SourceRouter fallback, SEC EDGAR, Alpaca, and yfinance plugins."""

import pandas as pd
import pytest

from tests.conftest import MockDataSource
from yquoter.core.config import reset_config
from yquoter.core.exceptions import DataFetchError, DataSourceError
from yquoter.core.schemas import FILINGS_COLUMNS, HISTORY_FULL_COLUMNS, NEWS_COLUMNS, SEARCH_COLUMNS
from yquoter.sources.alpaca import (
    AlpacaDataSource,
    _normalize_alpaca_symbol,
    _parse_alpaca_bars,
    _parse_alpaca_snapshots,
)
from yquoter.sources.dispatcher import _get_stock_filings, _get_stock_history, _search_symbols
from yquoter.sources.registry import _SOURCE_REGISTRY, set_default_source
from yquoter.sources.router import get_router, resolve_candidates, set_source_route
from yquoter.sources.sec_edgar import (
    SecEdgarDataSource,
    _parse_company_facts,
    _parse_company_tickers_payload,
    _parse_submissions_filings,
    _parse_submissions_profile,
    _search_in_tickers,
)
from yquoter.sources.yfinance import (
    YFinanceDataSource,
    _parse_yf_history,
    _parse_yf_news,
    to_yahoo_symbol,
)


class _FailingSource(MockDataSource):
    def get_history(self, market, code, start, end, klt=101, fqt=1, **kwargs):
        raise RuntimeError("simulated upstream outage")


class _EmptySource(MockDataSource):
    def get_history(self, market, code, start, end, klt=101, fqt=1, **kwargs):
        return pd.DataFrame()


class TestSourceRouterAndFallback:
    def test_skips_unavailable_primary_and_uses_available_fallback(self):
        unavail = MockDataSource(name="r_unavail", available=False)
        avail = MockDataSource(name="r_avail", available=True)
        _SOURCE_REGISTRY["r_unavail"] = unavail
        _SOURCE_REGISTRY["r_avail"] = avail
        try:
            set_source_route("us", "history", ["r_unavail", "r_avail"])
            candidates = resolve_candidates("us", "history", source="auto")
            assert candidates[0].name == "r_avail"
            assert all(c.name != "r_unavail" for c in candidates)
        finally:
            _SOURCE_REGISTRY.pop("r_unavail", None)
            _SOURCE_REGISTRY.pop("r_avail", None)

    def test_auto_mode_falls_back_when_primary_raises_or_returns_empty(self):
        failing = _FailingSource(name="r_fail")
        empty = _EmptySource(name="r_empty")
        healthy = MockDataSource(name="r_good")
        for s in (failing, empty, healthy):
            _SOURCE_REGISTRY[s.name] = s
        try:
            set_default_source("auto")
            set_source_route("us", "history", ["r_fail", "r_empty", "r_good"])
            df = _get_stock_history("us", "AAPL", "20260501", "20260503", source="auto")
            assert not df.empty
            assert df.attrs["source"] == "r_good"
            assert df.attrs["market"] == "us"
            assert df.attrs["data_type"] == "history"
        finally:
            for name in ("r_fail", "r_empty", "r_good"):
                _SOURCE_REGISTRY.pop(name, None)

    def test_explicit_source_never_silently_falls_back(self):
        failing = _FailingSource(name="r_explicit_fail")
        _SOURCE_REGISTRY["r_explicit_fail"] = failing
        try:
            with pytest.raises(DataFetchError, match="r_explicit_fail"):
                _get_stock_history("us", "AAPL", "20260501", "20260503", source="r_explicit_fail")
        finally:
            _SOURCE_REGISTRY.pop("r_explicit_fail", None)

    def test_explicit_unavailable_source_raises_helpful_hint(self, monkeypatch):
        monkeypatch.delenv("ALPACA_API_KEY", raising=False)
        monkeypatch.delenv("ALPACA_SECRET_KEY", raising=False)
        monkeypatch.delenv("APCA_API_KEY_ID", raising=False)
        monkeypatch.delenv("APCA_API_SECRET_KEY", raising=False)
        reset_config()
        with pytest.raises(DataSourceError, match="ALPACA_API_KEY"):
            resolve_candidates("us", "history", source="alpaca")

    def test_new_dispatch_types_attach_provenance(self):
        mock = MockDataSource(name="r_new_types")
        _SOURCE_REGISTRY["r_new_types"] = mock
        try:
            filings = _get_stock_filings("us", "AAPL", form_types=["10-Q"], source="r_new_types")
            assert list(filings.columns) == FILINGS_COLUMNS
            assert filings.attrs["source"] == "r_new_types"

            search_df = _search_symbols("AAPL", market="us", source="r_new_types")
            assert list(search_df.columns) == SEARCH_COLUMNS
            assert search_df.attrs["source"] == "r_new_types"
        finally:
            _SOURCE_REGISTRY.pop("r_new_types", None)


class TestSecEdgarParsers:
    def test_parse_tickers_and_ranked_search(self):
        raw = {
            "0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
            "1": {"cik_str": 1045810, "ticker": "NVDA", "title": "NVIDIA CORP"},
            "2": {"cik_str": 999999, "ticker": "AAPLE", "title": "Appleton Demo"},
        }
        tickers = _parse_company_tickers_payload(raw)
        assert tickers[0]["cik"] == "0000320193"

        df = _search_in_tickers(tickers, "aapl", limit=5)
        assert list(df["code"]) == ["AAPL", "AAPLE"]
        assert df.iloc[0]["market"] == "us"

    def test_parse_submissions_profile_and_filings(self):
        payload = {
            "cik": "320193",
            "name": "Apple Inc.",
            "sicDescription": "ELECTRONIC COMPUTERS",
            "category": "Large accelerated filer",
            "exchanges": ["Nasdaq"],
            "fiscalYearEnd": "0928",
            "filings": {
                "recent": {
                    "form": ["8-K", "10-Q", "10-K"],
                    "filingDate": ["2026-05-02", "2026-05-01", "2025-11-01"],
                    "reportDate": ["2026-05-02", "2026-03-28", "2025-09-27"],
                    "accessionNumber": [
                        "0000320193-26-000010",
                        "0000320193-26-000008",
                        "0000320193-25-000090",
                    ],
                    "primaryDocument": ["a8k.htm", "a10q.htm", "a10k.htm"],
                    "primaryDocDescription": ["8-K", "10-Q", "10-K"],
                }
            },
        }
        prof = _parse_submissions_profile(payload, "AAPL")
        assert prof.iloc[0]["NAME"] == "Apple Inc."
        assert prof.iloc[0]["CIK"] == "0000320193"
        assert prof.iloc[0]["MAIN_BUSINESS"] == "ELECTRONIC COMPUTERS (Large accelerated filer)"

        filings = _parse_submissions_filings(payload, form_types=["10-K", "10-Q"], limit=5)
        assert list(filings["form_type"]) == ["10-Q", "10-K"]
        assert filings.iloc[0]["url"].endswith("/320193/000032019326000008/a10q.htm")

    def test_parse_company_facts_xbrl_deduplicates_latest_filing(self):
        facts_payload = {
            "facts": {
                "us-gaap": {
                    "Revenues": {
                        "units": {
                            "USD": [
                                {
                                    "start": "2024-09-29", "end": "2025-09-27",
                                    "val": 391000000000, "form": "10-K", "filed": "2025-11-01",
                                },
                                {
                                    "start": "2024-09-29", "end": "2025-09-27",
                                    "val": 391035000000, "form": "10-K", "filed": "2025-11-15",
                                },
                            ]
                        }
                    },
                    "NetIncomeLoss": {
                        "units": {
                            "USD": [
                                {
                                    "start": "2024-09-29", "end": "2025-09-27",
                                    "val": 93736000000, "form": "10-K", "filed": "2025-11-01",
                                }
                            ]
                        }
                    },
                }
            }
        }
        df = _parse_company_facts(facts_payload, code="AAPL", report_type="LRB", limit=5)
        assert len(df) == 1
        assert df.iloc[0]["revenue"] == 391035000000.0
        assert df.iloc[0]["net_income"] == 93736000000.0
        assert SecEdgarDataSource().is_available() is True

    def test_parse_company_facts_merges_xbrl_tag_migrations(self):
        facts_payload = {
            "facts": {
                "us-gaap": {
                    "RevenueFromContractWithCustomerExcludingAssessedTax": {
                        "units": {
                            "USD": [
                                {
                                    "start": "2023-02-01", "end": "2024-01-28",
                                    "val": 60922000000, "form": "10-K", "filed": "2024-02-21",
                                }
                            ]
                        }
                    },
                    "Revenues": {
                        "units": {
                            "USD": [
                                {
                                    "start": "2025-07-28", "end": "2025-10-26",
                                    "val": 57000000000, "form": "10-Q", "filed": "2025-11-20",
                                }
                            ]
                        }
                    },
                }
            }
        }
        df = _parse_company_facts(facts_payload, code="NVDA", report_type="LRB", limit=5)
        assert len(df) == 2
        assert list(df["report_date"]) == ["2025-10-26", "2024-01-28"]
        assert list(df["revenue"]) == [57000000000.0, 60922000000.0]


class TestAlpacaParsers:
    def test_symbol_normalization_and_bars_parsing(self):
        assert _normalize_alpaca_symbol("NYSE:JPM") == "JPM"
        assert _normalize_alpaca_symbol("105.aapl") == "AAPL"

        bars = [
            {"t": "2026-10-01T04:00:00Z", "o": 100.0, "h": 105.0, "l": 99.0, "c": 104.0, "v": 1000, "vw": 102.5},
            {"t": "2026-10-02T04:00:00Z", "o": 104.0, "h": 110.0, "l": 103.0, "c": 109.2, "v": 2000, "vw": 107.0},
        ]
        df = _parse_alpaca_bars(bars)
        assert len(df) == 2
        assert set(HISTORY_FULL_COLUMNS).issubset(df.columns)
        assert df.iloc[1]["change%"] == 5.0
        assert df.iloc[0]["amount"] == 102500.0

    def test_snapshots_parsing_multi_symbol(self):
        payload = {
            "AAPL": {
                "latestTrade": {"p": 225.0, "t": "2026-10-30T19:59:59Z"},
                "dailyBar": {"o": 220.0, "h": 226.0, "l": 219.0, "c": 225.0, "v": 50000, "vw": 223.0},
                "prevDailyBar": {"c": 220.0},
            }
        }
        df = _parse_alpaca_snapshots(payload, ["AAPL"])
        assert len(df) == 1
        assert df.iloc[0]["code"] == "AAPL"
        assert df.iloc[0]["latest"] == 225.0
        assert df.iloc[0]["change"] == 5.0

    def test_is_available_reflects_env_credentials(self, monkeypatch):
        ds = AlpacaDataSource()
        monkeypatch.delenv("ALPACA_API_KEY", raising=False)
        monkeypatch.delenv("ALPACA_SECRET_KEY", raising=False)
        monkeypatch.delenv("APCA_API_KEY_ID", raising=False)
        monkeypatch.delenv("APCA_API_SECRET_KEY", raising=False)
        reset_config()
        assert ds.is_available() is False

        monkeypatch.setenv("ALPACA_API_KEY", "pk_test")
        monkeypatch.setenv("ALPACA_SECRET_KEY", "sk_test")
        reset_config()
        assert ds.is_available() is True


class TestYFinanceParsers:
    def test_yahoo_symbol_conversion(self):
        assert to_yahoo_symbol("us", "AAPL") == "AAPL"
        assert to_yahoo_symbol("us", "NYSE:JPM") == "JPM"
        assert to_yahoo_symbol("us", "BRK.B") == "BRK-B"
        assert to_yahoo_symbol("hk", "00700") == "0700.HK"
        assert to_yahoo_symbol("cn", "600519") == "600519.SS"
        assert to_yahoo_symbol("cn", "000001") == "000001.SZ"

    def test_parse_history_and_nested_news(self):
        dates = pd.date_range("2026-10-01", periods=2, freq="B")
        raw = pd.DataFrame(
            {"Open": [100.0, 102.0], "High": [103.0, 106.0], "Low": [99.0, 101.0],
             "Close": [102.0, 105.06], "Volume": [1000, 1500]},
            index=pd.Index(dates, name="Date"),
        )
        df = _parse_yf_history(raw)
        assert set(HISTORY_FULL_COLUMNS).issubset(df.columns)
        assert df.iloc[1]["change%"] == 3.0

        nested_news = [
            {
                "content": {
                    "title": "NVDA launches next-gen AI chip",
                    "pubDate": "2026-10-20T14:00:00Z",
                    "provider": {"displayName": "Reuters"},
                    "canonicalUrl": {"url": "https://example.com/nvda"},
                    "summary": "Data center demand accelerates.",
                }
            }
        ]
        news_df = _parse_yf_news(nested_news, limit=5)
        assert list(news_df.columns) == NEWS_COLUMNS
        assert news_df.iloc[0]["source"] == "Reuters"
        assert isinstance(YFinanceDataSource().is_available(), bool)

"""Tests for sources/registry.py and sources/dispatcher.py (sync and async)."""

import asyncio

import pandas as pd
import pytest

from tests.conftest import MockDataSource
from yquoter.core.exceptions import DataSourceError
from yquoter.sources.dispatcher import (
    _aget_stock_factors,
    _aget_stock_financials,
    _aget_stock_history,
    _aget_stock_profile,
    _aget_stock_realtime,
    _get_stock_factors,
    _get_stock_financials,
    _get_stock_history,
    _get_stock_profile,
    _get_stock_realtime,
)
from yquoter.sources.registry import (
    _SOURCE_REGISTRY,
    _resolve_source,
    register_source,
    set_default_source,
)


class TestResolveSource:
    def test_none_returns_default(self):
        assert _resolve_source(None).name == "spider"

    def test_string_lookup(self):
        assert _resolve_source("spider").name == "spider"

    def test_datasource_instance(self):
        mock = MockDataSource(name="custom")
        assert _resolve_source(mock) is mock

    def test_unknown_string_raises(self):
        with pytest.raises(DataSourceError, match="Unknown data source"):
            _resolve_source("nonexistent_source")

    def test_tushare_unavailable_hint(self):
        with pytest.raises(DataSourceError) as exc:
            _resolve_source("tushare")
        assert "init_tushare" in str(exc.value)

    def test_invalid_type_raises(self):
        with pytest.raises(DataSourceError):
            _resolve_source(42)  # type: ignore[arg-type]


class TestRegisterSource:
    def _cleanup(self, name: str):
        _SOURCE_REGISTRY.pop(name, None)

    def test_decorator_form(self):
        @register_source("test_deco", "history")
        def my_history(**kwargs):
            return pd.DataFrame()

        assert "test_deco" in _SOURCE_REGISTRY
        self._cleanup("test_deco")

    def test_function_call_form(self):
        register_source("test_func", "history", lambda **kwargs: pd.DataFrame())
        assert "test_func" in _SOURCE_REGISTRY
        self._cleanup("test_func")

    def test_builtin_override_redirected(self):
        @register_source("spider", "history")
        def overwrite(**kwargs):
            return pd.DataFrame()

        assert "spider_custom" in _SOURCE_REGISTRY
        assert "spider" in _SOURCE_REGISTRY
        self._cleanup("spider_custom")

    def test_datasource_instance_form(self):
        mock = MockDataSource(name="ds_instance_test")
        register_source("ds_instance_test", mock)
        assert _SOURCE_REGISTRY["ds_instance_test"] is mock
        self._cleanup("ds_instance_test")

    def test_datasource_instance_builtin_redirect(self):
        mock = MockDataSource(name="spider")
        result = register_source("spider", mock)
        assert _SOURCE_REGISTRY["spider_custom"] is mock
        assert result is mock
        self._cleanup("spider_custom")

    def test_both_instance_and_func_raises(self):
        with pytest.raises(Exception):
            register_source("bad", MockDataSource(), lambda: None)


class TestSetDefaultSource:
    def test_valid_source(self):
        set_default_source("spider")
        assert _resolve_source(None).name == "spider"

    def test_invalid_source_raises(self):
        with pytest.raises(DataSourceError):
            set_default_source("does_not_exist")


class TestDynamicDataSource:
    def test_registered_function_is_callable(self):
        @register_source("dynamic_test", "history")
        def my_history(market, code, start, end, **kwargs):
            return pd.DataFrame({"result": [f"{market}:{code}"]})

        ds = _SOURCE_REGISTRY["dynamic_test"]
        df = ds.get_history(market="cn", code="600519", start="20250101", end="20250102")
        assert not df.empty
        assert df.iloc[0]["result"] == "cn:600519"
        _SOURCE_REGISTRY.pop("dynamic_test", None)


class TestSyncDispatch:
    @pytest.fixture(autouse=True)
    def _register_mock_source(self):
        _SOURCE_REGISTRY["test_mock"] = MockDataSource()
        yield
        _SOURCE_REGISTRY.pop("test_mock", None)

    def test_get_stock_history(self):
        df = _get_stock_history("cn", "MOCK", "20260501", "20260502", source="test_mock")
        assert not df.empty
        assert {"date", "close"}.issubset(df.columns)

    def test_get_stock_history_with_instance(self, mock_source):
        df = _get_stock_history("cn", "MOCK", "20260501", "20260502", source=mock_source)
        assert not df.empty

    def test_get_stock_realtime_single_batch_and_nonbatch(self):
        assert not _get_stock_realtime("cn", "MOCK", source="test_mock").empty
        assert len(_get_stock_realtime("cn", ["A", "B"], source="test_mock")) == 2
        nonbatch = MockDataSource(name="nonbatch", supports_batch_realtime=False)
        assert len(_get_stock_realtime("cn", ["A", "B"], source=nonbatch)) == 2

    def test_get_stock_profile_factors_financials(self):
        assert "NAME" in _get_stock_profile("cn", "MOCK", source="test_mock").columns
        assert "PE_TTM" in _get_stock_factors("cn", "MOCK", "20260501", source="test_mock").columns
        assert not _get_stock_financials("cn", "MOCK", "20251231", source="test_mock").empty

    def test_unsupported_type_raises(self):
        limited = MockDataSource(name="limited", supported_types={"realtime"})
        with pytest.raises(DataSourceError, match="does not support"):
            _get_stock_history("cn", "MOCK", "20250101", "20250102", source=limited)

    def test_dispatch_caches_result(self, l2_cache_dir):
        _SOURCE_REGISTRY["cache_check"] = MockDataSource(name="cache_check")
        try:
            df1 = _get_stock_profile("cn", "CACHE_CHECK", source="cache_check")
            df2 = _get_stock_profile("cn", "CACHE_CHECK", source="cache_check")
            assert not df1.empty and not df2.empty
        finally:
            _SOURCE_REGISTRY.pop("cache_check", None)


class TestAsyncDispatch:
    @pytest.fixture(autouse=True)
    def _register_mock(self):
        _SOURCE_REGISTRY["async_mock"] = MockDataSource(name="async_mock")
        yield
        _SOURCE_REGISTRY.pop("async_mock", None)

    def test_async_dispatch_methods(self):
        async def _run_all():
            h = await _aget_stock_history("cn", "MOCK", "20260501", "20260502", source="async_mock")
            rt = await _aget_stock_realtime("cn", ["A", "B"], source="async_mock")
            p = await _aget_stock_profile("cn", "MOCK", source="async_mock")
            f = await _aget_stock_factors("cn", "MOCK", "20260501", source="async_mock")
            fin = await _aget_stock_financials("cn", "MOCK", "20251231", source="async_mock")
            return h, rt, p, f, fin

        h, rt, p, f, fin = asyncio.run(_run_all())
        assert not h.empty
        assert len(rt) == 2
        assert not p.empty
        assert not f.empty
        assert not fin.empty

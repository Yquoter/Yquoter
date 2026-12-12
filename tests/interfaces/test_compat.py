"""Tests for interfaces/compat.py backward-compatibility wrappers."""

import pytest

from tests.conftest import MockDataSource
from yquoter.interfaces.compat import (
    generate_stock_report,
    get_ma_n,
    get_stock_factors,
    get_stock_financials,
    get_stock_history,
    get_stock_profile,
    get_stock_realtime,
)
from yquoter.sources.registry import _SOURCE_REGISTRY


@pytest.fixture(autouse=True)
def _register_mock():
    _SOURCE_REGISTRY["compat_mock"] = MockDataSource()
    yield
    _SOURCE_REGISTRY.pop("compat_mock", None)


class TestDeprecationWarning:
    def test_data_wrappers_emit_deprecation_warning(self):
        with pytest.warns(DeprecationWarning):
            assert not get_stock_history("cn", "MOCK", start="20260501", end="20260502", source="compat_mock").empty
        with pytest.warns(DeprecationWarning):
            assert not get_stock_realtime("cn", "MOCK", source="compat_mock").empty
        with pytest.warns(DeprecationWarning):
            assert not get_stock_profile("cn", "MOCK", source="compat_mock").empty
        with pytest.warns(DeprecationWarning):
            assert not get_stock_factors("cn", "MOCK", trade_date="20260501", source="compat_mock").empty
        with pytest.warns(DeprecationWarning):
            assert not get_stock_financials("cn", "MOCK", end_day="20251231", source="compat_mock").empty

    def test_indicator_and_report_wrappers_emit_deprecation_warning(self, tmp_path):
        with pytest.warns(DeprecationWarning):
            assert not get_ma_n(df=MockDataSource._history_df(), n=5).empty
        with pytest.warns(DeprecationWarning):
            report = generate_stock_report(
                market="cn",
                code="MOCK",
                start="20260501",
                end="20260503",
                source="compat_mock",
                output_dir=str(tmp_path),
            )
            assert isinstance(report, str)

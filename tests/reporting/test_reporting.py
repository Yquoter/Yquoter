"""Tests for reporting/engine.py (Markdown, HTML conversion, market currencies)."""

import os

import pandas as pd
import pytest

from tests.conftest import MockDataSource
from yquoter.reporting.engine import (
    ReportConfig,
    _generate_stock_report,
    prepare_chart_data,
    render_chart,
)
from yquoter.sources.registry import _SOURCE_REGISTRY


@pytest.fixture(autouse=True)
def _register_mock():
    _SOURCE_REGISTRY["report_mock"] = MockDataSource()
    yield
    _SOURCE_REGISTRY.pop("report_mock", None)


class TestReport:
    def test_report_markdown_cn_currency(self, tmp_path):
        report = _generate_stock_report(
            market="cn",
            code="MOCK",
            start="20260501",
            end="20260503",
            source="report_mock",
            language="en",
            output_dir=str(tmp_path),
        )
        assert "##" in report
        assert "¥100.00" in report
        assert "$100.00" not in report

    def test_report_markdown_us_and_hk_currency(self, tmp_path):
        us_report = _generate_stock_report(
            market="us", code="AAPL", start="20260501", end="20260503",
            source="report_mock", output_dir=str(tmp_path),
        )
        hk_report = _generate_stock_report(
            market="hk", code="00700", start="20260501", end="20260503",
            source="report_mock", output_dir=str(tmp_path),
        )
        assert "$100.00" in us_report
        assert "HK$100.00" in hk_report

    def test_report_chinese(self, tmp_path):
        report = _generate_stock_report(
            market="cn", code="MOCK", start="20260501", end="20260503",
            source="report_mock", language="cn", output_dir=str(tmp_path),
        )
        assert len(report) > 100

    def test_report_with_llm_provider_skips_gracefully(self, tmp_path):
        report = _generate_stock_report(
            market="cn", code="MOCK", start="20260501", end="20260503",
            source="report_mock", llm_provider="deepseek", output_dir=str(tmp_path),
        )
        assert isinstance(report, str)

    def test_report_html_renders_html_tags_not_raw_markdown(self, tmp_path):
        report = _generate_stock_report(
            market="cn",
            code="MOCK",
            start="20260501",
            end="20260503",
            source="report_mock",
            config=ReportConfig(output_format="html", chart_backend="svg", output_dir=str(tmp_path)),
        )
        assert "<!DOCTYPE html>" in report
        assert "<svg" in report
        assert "<h1>" in report
        assert "<table>" in report
        assert "<h2>" in report
        assert "## " not in report

    def test_report_saves_to_custom_output_dir(self, tmp_path):
        out_dir = tmp_path / "reports"
        _generate_stock_report(
            market="cn", code="MOCK", start="20260501", end="20260503",
            source="report_mock", config=ReportConfig(output_dir=str(out_dir)),
        )
        files = os.listdir(out_dir)
        assert len(files) == 1 and files[0].endswith(".md")


class TestRenderChart:
    @pytest.fixture
    def chart_df(self):
        dates = pd.date_range("2026-05-01", periods=5, freq="B")
        return pd.DataFrame(
            {"Open": [100, 102, 101, 103, 102], "High": [105, 106, 104, 107, 105],
             "Low": [99, 100, 100, 102, 101], "Close": [102, 101, 103, 102, 104],
             "Volume": [1000, 1200, 1100, 1300, 1150]},
            index=dates,
        )

    def test_render_chart_variants(self, chart_df):
        assert render_chart(chart_df, "TEST", title="T", ylabel="Y").startswith("data:image/")
        assert render_chart(
            chart_df, "TEST", backend="svg", fmt="markdown", title="T", ylabel="Y"
        ).startswith("data:image/svg+xml;base64,")
        assert render_chart(
            chart_df, "TEST", backend="svg", fmt="html", title="T", ylabel="Y"
        ).startswith("<svg")
        assert render_chart(chart_df, "TEST", backend="nonexistent_xyz") is None

    def test_prepare_chart_data(self):
        df_plot, err = prepare_chart_data(MockDataSource._history_df(), "TEST")
        assert err is None
        assert df_plot is not None
        assert {"Open", "MA20"}.issubset(df_plot.columns)

"""Tests for reporting/renderers.py."""

import pandas as pd
import pytest

from yquoter.reporting.renderers import (
    MatplotlibRenderer,
    PlotlyRenderer,
    SvgRenderer,
    _RENDERER_REGISTRY,
    _resolve_backend,
    get_renderer,
    register_renderer,
)


@pytest.fixture
def chart_df():
    dates = pd.date_range("2026-05-01", periods=5, freq="B")
    return pd.DataFrame(
        {
            "Open": [100, 102, 101, 103, 102],
            "High": [105, 106, 104, 107, 105],
            "Low": [99, 100, 100, 102, 101],
            "Close": [102, 101, 103, 102, 104],
            "Volume": [1000, 1200, 1100, 1300, 1150],
            "MA20": [101, 101.5, 102, 102.5, 103],
        },
        index=dates,
    )


class TestRegistry:
    def test_register_and_get(self):
        class DummyRenderer:
            name = "dummy_test"

            def render(self, df, code, title, ylabel):
                return b"png_data"

            def render_interactive(self, df, code, title, ylabel):
                raise NotImplementedError

            @staticmethod
            def is_available():
                return True

        r = DummyRenderer()
        register_renderer(r)
        assert get_renderer("dummy_test") is r
        _RENDERER_REGISTRY.pop("dummy_test", None)

    def test_get_unknown_raises_keyerror(self):
        with pytest.raises(KeyError):
            get_renderer("nonexistent_renderer_xyz")

    def test_register_overwrites(self):
        class R1:
            name = "overwrite_test"
            def render(self, df, code, title, ylabel): return b"v1"
            def render_interactive(self, df, code, title, ylabel): raise NotImplementedError
            @staticmethod
            def is_available(): return True

        class R2:
            name = "overwrite_test"
            def render(self, df, code, title, ylabel): return b"v2"
            def render_interactive(self, df, code, title, ylabel): raise NotImplementedError
            @staticmethod
            def is_available(): return True

        register_renderer(R1())
        register_renderer(R2())
        assert get_renderer("overwrite_test").render(None, "", "", "") == b"v2"
        _RENDERER_REGISTRY.pop("overwrite_test", None)


class TestSvgRenderer:
    def test_is_available(self):
        assert SvgRenderer.is_available()

    def test_render_bytes_and_interactive_svg(self, chart_df):
        r = SvgRenderer()
        b = r.render(chart_df, "600519", "K-Line Chart", "Price")
        assert b.startswith(b"<svg")
        assert b"600519" in b
        s = r.render_interactive(chart_df, "TEST", "Test Chart", "Price")
        assert s.startswith("<svg")

    def test_render_empty_df(self):
        df = pd.DataFrame({"Open": [], "High": [], "Low": [], "Close": [], "Volume": []})
        assert SvgRenderer().render(df, "T", "T", "Y") == b""

    def test_render_without_ma20(self):
        dates = pd.date_range("2026-05-01", periods=3, freq="B")
        df = pd.DataFrame(
            {"Open": [100, 101, 102], "High": [105, 106, 104], "Low": [99, 100, 100],
             "Close": [101, 102, 103], "Volume": [1000, 1100, 1200]},
            index=dates,
        )
        assert b"<svg" in SvgRenderer().render(df, "T", "T", "Y")


class TestOptionalRenderers:
    @pytest.mark.skipif(not MatplotlibRenderer.is_available(), reason="matplotlib not installed")
    def test_matplotlib_render(self, chart_df):
        result = MatplotlibRenderer().render(chart_df, "TEST", "Test Chart", "Price")
        assert isinstance(result, bytes) and len(result) > 100

    def test_matplotlib_interactive_raises(self, chart_df):
        with pytest.raises(NotImplementedError):
            MatplotlibRenderer().render_interactive(chart_df, "T", "T", "Y")

    @pytest.mark.skipif(not PlotlyRenderer.is_available(), reason="plotly not installed")
    def test_plotly_render_interactive(self, chart_df):
        result = PlotlyRenderer().render_interactive(chart_df, "TEST", "Test Chart", "Price")
        assert "plotly" in result.lower() or "<div" in result


class TestAutoResolutionAndExports:
    def test_auto_resolution(self):
        assert _resolve_backend("auto", "markdown") in ("matplotlib", "svg")
        assert _resolve_backend("auto", "html") in ("plotly", "svg")
        assert _resolve_backend("svg", "markdown") == "svg"

    def test_unknown_backend_raises(self):
        with pytest.raises(RuntimeError, match="Unknown chart backend"):
            _resolve_backend("nonexistent_xyz", "markdown")

    def test_matplotlib_html_raises(self):
        if "matplotlib" in _RENDERER_REGISTRY:
            with pytest.raises(RuntimeError, match="does not support interactive"):
                _resolve_backend("matplotlib", "html")

    def test_public_all_exports(self):
        from yquoter.reporting.renderers import __all__
        assert "register_renderer" in __all__
        assert "get_renderer" in __all__
        assert "_RENDERER_REGISTRY" not in __all__

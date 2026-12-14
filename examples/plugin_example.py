#!/usr/bin/env python3
"""Plugin system example: create, register, and route custom DataSources.

Demonstrates all extension mechanisms in Yquoter v0.5.0 (runs fully offline):

1. Direct DataSource instance passed to Stock
2. Manual registration + custom SourceRouter priority via set_source_route()
3. Decorator-style function registration (legacy compatibility)
4. Entry-point auto-discovery for third-party packages
5. Custom ChartRenderer plugin

Run:
    python examples/plugin_example.py
"""

from typing import List, Optional, Set, Union

import pandas as pd

from yquoter import (
    DataSource,
    ReportConfig,
    Stock,
    get_router,
    register_renderer,
    register_source,
    render_chart,
    set_default_source,
    set_source_route,
)
from yquoter.reporting.renderers import _RENDERER_REGISTRY
from yquoter.sources.registry import _SOURCE_REGISTRY, get_default_source


# ---------------------------------------------------------------------------
# Step 1: Define a custom DataSource implementing the v0.5.0 protocol
# ---------------------------------------------------------------------------

class MySimpleSource(DataSource):
    """A minimal synthetic data source demonstrating the DataSource ABC."""

    @property
    def name(self) -> str:
        return "my_simple"

    @property
    def supported_types(self) -> Set[str]:
        return {"history", "realtime", "profile"}

    @property
    def supported_markets(self) -> Set[str]:
        return {"cn", "us"}

    def is_available(self) -> bool:
        return True

    def get_history(
        self,
        market: str,
        code: str,
        start: Optional[str],
        end: Optional[str],
        klt: Union[str, int] = 101,
        fqt: int = 1,
        fields: str = "basic",
        **kwargs,
    ) -> pd.DataFrame:
        return pd.DataFrame({
            "date": ["20260501", "20260502", "20260503"],
            "open": [100.0, 101.0, 99.5],
            "high": [102.0, 103.0, 101.0],
            "low": [99.0, 100.0, 98.5],
            "close": [101.0, 99.5, 100.5],
            "vol": [10000, 12000, 9500],
            "amount": [1010000, 1194000, 954750],
        })

    def get_realtime(
        self,
        market: str,
        code: Union[str, List[str]],
        fields: Optional[Union[str, List[str]]] = None,
        **kwargs,
    ) -> pd.DataFrame:
        codes = code if isinstance(code, list) else [code]
        return pd.DataFrame({
            "code": codes,
            "name": ["MyStock"] * len(codes),
            "open": [100.0] * len(codes),
            "high": [102.0] * len(codes),
            "low": [99.0] * len(codes),
            "close": [101.0] * len(codes),
            "vol": [10000] * len(codes),
            "amount": [1010000] * len(codes),
        })

    def get_profile(self, market: str, code: str, **kwargs) -> pd.DataFrame:
        return pd.DataFrame({
            "CODE": [code],
            "NAME": ["My Custom Stock"],
            "INDUSTRY": ["Technology"],
            "MAIN_BUSINESS": ["Demonstrating Yquoter plugin system."],
            "LISTING_DATE": ["2025-01-01"],
        })


orig_default = get_default_source()

# ---------------------------------------------------------------------------
# Usage 1: Direct instance (no registration needed)
# ---------------------------------------------------------------------------

print("=" * 60)
print("1. Direct DataSource instance")
print("=" * 60)

s = Stock("cn", "999999", loader=MySimpleSource())
print(f"Stock: {s!r}")
print(f"Profile:\n{s.get_profile().to_string(index=False)}\n")
print(f"History:\n{s.get_history(start_date='2026-05-01').to_string(index=False)}\n")
print(f"Realtime:\n{s.get_realtime().to_string(index=False)}\n")


# ---------------------------------------------------------------------------
# Usage 2: Manual registration + SourceRouter priority customization
# ---------------------------------------------------------------------------

print("=" * 60)
print("2. Register a DataSource and customize auto routing")
print("=" * 60)

register_source("my_source", MySimpleSource())
s2 = Stock("cn", "000001", loader="my_source")
print(f"Available sources: {sorted(_SOURCE_REGISTRY.keys())}")
print(f"Realtime via 'my_source':\n{s2.get_realtime().to_string(index=False)}\n")

# Prioritize 'my_source' in "auto" mode for ("us", "history").
set_source_route("us", "history", ["my_source", "alpaca", "yfinance", "spider"])
s_auto = Stock("us", "DEMO")
hist_auto = s_auto.get_history(start_date="2026-05-01")
print(f"Auto-routed US history source: {hist_auto.attrs.get('source')}")
print(hist_auto.to_string(index=False))
print()

# Explicit global default override (then restore original default, e.g. 'auto').
set_default_source("my_source")
s3 = Stock("cn", "600036", loader=None)
print(f"Default source temporarily set to: {s3.loader}")
set_default_source(orig_default)
print(f"Restored default source: {get_default_source()}\n")


# ---------------------------------------------------------------------------
# Usage 3: Decorator-style function registration (legacy compat)
# ---------------------------------------------------------------------------

print("=" * 60)
print("3. Decorator-style registration (legacy compat)")
print("=" * 60)


@register_source("custom_realtime", "realtime")
def my_realtime_func(market, code, fields=None, **kwargs):
    return pd.DataFrame({
        "code": [code],
        "name": ["DecoratedSource"],
        "close": [99.99],
        "vol": [5000],
        "amount": [500000],
    })


s4 = Stock("cn", "600519", loader="custom_realtime")
print(f"Realtime via decorator:\n{s4.get_realtime().to_string(index=False)}\n")


# ---------------------------------------------------------------------------
# Usage 4: Entry-point discovery (recommended for published plugins)
# ---------------------------------------------------------------------------

print("=" * 60)
print("4. Entry-point discovery (recommended for packages)")
print("=" * 60)
print("Add to your package's pyproject.toml:")
print()
print('    [project.entry-points."yquoter.data_sources"]')
print('    my_source = "my_package:MySimpleSource"')
print()
print("After pip install, Yquoter auto-discovers the source on import.\n")


# ---------------------------------------------------------------------------
# Usage 5: Custom Chart Renderer Plugin
# ---------------------------------------------------------------------------

print("=" * 60)
print("5. Custom Chart Renderer Plugin")
print("=" * 60)


class MyCustomRenderer:
    """A minimal chart renderer returning a plain-text summary as bytes."""

    name = "my_text"
    _supports_interactive = False

    def render(self, df, code, title, ylabel):
        text = f"Chart for {code}: {title}\n"
        text += f"Records: {len(df)}, Range: {df['Low'].min():.2f} - {df['High'].max():.2f}\n"
        return text.encode("utf-8")

    def render_interactive(self, df, code, title, ylabel):
        raise NotImplementedError("MyCustomRenderer does not support interactive output")

    @staticmethod
    def is_available():
        return True


register_renderer(MyCustomRenderer())
print(f"Registered renderers: {sorted(_RENDERER_REGISTRY.keys())}")

dates = pd.date_range("2026-05-01", periods=5, freq="B")
demo_df = pd.DataFrame(
    {
        "Open": [100, 102, 101, 103, 102],
        "High": [105, 106, 104, 107, 105],
        "Low": [99, 100, 100, 102, 101],
        "Close": [102, 101, 103, 102, 104],
        "Volume": [1000, 1200, 1100, 1300, 1150],
    },
    index=dates,
)

chart = render_chart(demo_df, "DEMO", backend="svg", fmt="html", title="Demo Chart")
print(f"SVG chart (first 80 chars): {chart[:80]}...")

report = s.get_report(
    start="2026-05-01",
    end="2026-05-03",
    config=ReportConfig(output_format="html", chart_backend="svg"),
)
print(f"HTML report: {len(report)} chars, contains <!DOCTYPE html>: {'<!DOCTYPE html>' in report}")


# ---------------------------------------------------------------------------
# Cleanup demo registrations & routes
# ---------------------------------------------------------------------------

for reg_name in ("my_source", "custom_realtime"):
    _SOURCE_REGISTRY.pop(reg_name, None)
_RENDERER_REGISTRY.pop("my_text", None)
get_router().reset_routes()

print()
print("=" * 60)
print("Plugin example complete.")
print("=" * 60)

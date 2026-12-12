# yquoter/reporting/renderers.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Pluggable chart rendering backends for Yquoter reports.

Provides the :class:`ChartRenderer` protocol, a string-keyed registry, and
built-in renderers for Matplotlib/mplfinance, zero-dependency pure-Python SVG,
and interactive Plotly.
"""

from __future__ import annotations

from io import BytesIO
import math
from typing import Dict, Protocol

import pandas as pd

from yquoter.core.logger import get_logger

__all__ = ["ChartRenderer", "register_renderer", "get_renderer"]

logger = get_logger(__name__)


class ChartRenderer(Protocol):
    """Protocol implemented by chart rendering backends."""

    name: str

    def render(self, df: pd.DataFrame, code: str, title: str, ylabel: str) -> bytes:
        """Render a static chart image as PNG or SVG bytes."""
        ...

    def render_interactive(
        self, df: pd.DataFrame, code: str, title: str, ylabel: str
    ) -> str:
        """Render an HTML fragment (``<div>`` with JS or inline ``<svg>``)."""
        ...

    @staticmethod
    def is_available() -> bool:
        """Return True if the backend's optional dependencies are importable."""
        ...


_RENDERER_REGISTRY: Dict[str, ChartRenderer] = {}


def register_renderer(renderer: ChartRenderer) -> None:
    """Register a chart renderer backend by its ``name`` attribute."""
    _RENDERER_REGISTRY[renderer.name] = renderer
    logger.info("Chart renderer registered: %s", renderer.name)


def get_renderer(name: str) -> ChartRenderer:
    """Look up a registered chart renderer by *name*."""
    return _RENDERER_REGISTRY[name]


def _supports_interactive(renderer: ChartRenderer) -> bool:
    return bool(getattr(renderer, "_supports_interactive", False))


def _resolve_backend(requested: str, fmt: str) -> str:
    """Resolve a requested backend (or ``"auto"``) for target format *fmt*."""
    if requested != "auto":
        if requested not in _RENDERER_REGISTRY:
            raise RuntimeError(
                f"Unknown chart backend: '{requested}'. "
                f"Available: {sorted(_RENDERER_REGISTRY.keys())}"
            )
        renderer = _RENDERER_REGISTRY[requested]
        if fmt == "html" and not _supports_interactive(renderer):
            raise RuntimeError(
                f"Backend '{requested}' does not support interactive HTML output. "
                f"Choose 'plotly' or 'svg'."
            )
        return requested

    order = ["matplotlib", "svg"] if fmt == "markdown" else ["plotly", "svg"]
    for name in order:
        if name in _RENDERER_REGISTRY and _RENDERER_REGISTRY[name].is_available():
            return name

    raise RuntimeError(
        "No chart backend is available. Install matplotlib "
        "(pip install yquoter[chart]) or plotly (pip install yquoter[plotly])."
    )


def _svg_tag(name: str, attrib=None, text=None, **extra) -> str:
    attrs = {}
    if attrib:
        attrs.update(attrib)
    attrs.update(extra)
    parts = [f"<{name}"]
    for k, v in attrs.items():
        parts.append(f' {k}="{v}"')
    if text is not None:
        parts.append(f">{text}</{name}>")
    else:
        parts.append("/>")
    return "".join(parts)


class MatplotlibRenderer:
    """Static candlestick chart renderer using matplotlib + mplfinance."""

    name = "matplotlib"
    _supports_interactive = False

    @staticmethod
    def is_available() -> bool:
        try:
            import matplotlib.pyplot as plt  # noqa: F401
            import mplfinance as mpf  # noqa: F401
            return True
        except ImportError:
            return False

    def render(self, df: pd.DataFrame, code: str, title: str, ylabel: str) -> bytes:
        import matplotlib.pyplot as plt
        import mplfinance as mpf

        plt.rcParams["font.sans-serif"] = [
            "Microsoft YaHei",
            "SimHei",
            "Arial Unicode MS",
            "Noto Sans CJK SC",
            "WenQuanYi Zen Hei",
            "sans-serif",
        ]
        plt.rcParams["axes.unicode_minus"] = False

        style = mpf.make_mpf_style(
            base_mpf_style="yahoo",
            gridstyle="-",
            rc={"font.family": ["SimHei", "Microsoft YaHei", "Arial Unicode MS", "sans-serif"]},
        )

        add_plots = []
        if "MA20" in df.columns:
            add_plots.append(mpf.make_addplot(df["MA20"], color="b", secondary_y=False))

        fig, _axes = mpf.plot(
            df,
            type="candle",
            style=style,
            title=title,
            ylabel=ylabel,
            volume=True,
            addplot=add_plots,
            figratio=(16, 9),
            figscale=0.8,
            returnfig=True,
        )

        buf = BytesIO()
        fig.savefig(buf, format="png", bbox_inches="tight", dpi=100)
        plt.close(fig)
        buf.seek(0)
        return buf.read()

    def render_interactive(
        self, df: pd.DataFrame, code: str, title: str, ylabel: str
    ) -> str:
        raise NotImplementedError("Matplotlib does not support interactive HTML output.")


class SvgRenderer:
    """Zero-dependency pure-Python SVG candlestick renderer (always available)."""

    name = "svg"
    _supports_interactive = True

    @staticmethod
    def is_available() -> bool:
        return True

    def render(self, df: pd.DataFrame, code: str, title: str, ylabel: str) -> bytes:
        return self._build_svg(df, code, title, ylabel).encode("utf-8")

    def render_interactive(
        self, df: pd.DataFrame, code: str, title: str, ylabel: str
    ) -> str:
        return self._build_svg(df, code, title, ylabel)

    def _build_svg(
        self,
        df: pd.DataFrame,
        code: str,
        title: str = "",
        ylabel: str = "",
        width: int = 800,
        height: int = 520,
    ) -> str:
        n = len(df)
        if n == 0:
            return ""

        pad_left, pad_right, pad_top, pad_bottom = 70, 20, 30, 25
        volume_ratio, gap = 0.28, 10

        price_bottom = (
            height - pad_bottom - int((height - pad_top - pad_bottom - gap) * volume_ratio) - gap
        )
        price_top = pad_top
        price_h = price_bottom - price_top
        vol_top = price_bottom + gap
        vol_bottom = height - pad_bottom
        vol_h = vol_bottom - vol_top
        plot_width = width - pad_left - pad_right
        if plot_width < 10 or price_h < 20 or vol_h < 10:
            return ""

        candle_w = max(1, min(int(plot_width / n * 0.8), int(plot_width / n)))

        price_high = float(df["High"].max())
        price_low = float(df["Low"].min())
        price_range = price_high - price_low
        if price_range <= 0:
            price_range = price_high * 0.02 or 1.0
        price_low -= price_range * 0.05
        price_high += price_range * 0.05
        price_range = price_high - price_low

        def _price_y(v: float) -> float:
            return price_bottom - (v - price_low) / price_range * price_h

        vol_max = float(df["Volume"].max())
        if vol_max <= 0:
            vol_max = 1.0

        def _vol_y(v: float) -> float:
            return vol_bottom - (v / vol_max) * vol_h

        xs = [pad_left + int(plot_width * (i + 0.5) / n) for i in range(n)]
        lines: list[str] = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            f'width="{width}" height="{height}">',
            f'<rect width="{width}" height="{height}" fill="#1a1a2e"/>',
        ]

        grid_count = 5
        for i in range(grid_count + 1):
            y = price_top + int(price_h * i / grid_count)
            lines.append(
                _svg_tag(
                    "line",
                    x1=str(pad_left), y1=str(y),
                    x2=str(width - pad_right), y2=str(y),
                    stroke="#2a2a4a", **{"stroke-width": "0.5"},
                )
            )

        lines.append(
            _svg_tag(
                "text",
                x=str(width // 2), y="20", fill="#e0e0e0",
                **{
                    "font-size": "13",
                    "font-family": "sans-serif",
                    "text-anchor": "middle",
                    "font-weight": "bold",
                },
                text=f"{code} {title}".strip(),
            )
        )
        lines.append(
            _svg_tag(
                "text",
                x="12", y=str(price_top + price_h // 2), fill="#888",
                **{
                    "font-size": "10",
                    "font-family": "sans-serif",
                    "text-anchor": "middle",
                    "transform": f"rotate(-90, 12, {price_top + price_h // 2})",
                },
                text=ylabel,
            )
        )

        for i in range(grid_count, -1, -1):
            p = price_low + price_range * i / grid_count
            y = price_top + int(price_h * (grid_count - i) / grid_count)
            lines.append(
                _svg_tag(
                    "text",
                    x=str(pad_left - 6), y=str(y + 4), fill="#888",
                    **{"font-size": "9", "font-family": "sans-serif", "text-anchor": "end"},
                    text=f"{p:.2f}",
                )
            )

        for i in range(3):
            v = vol_max * i / 2
            y = vol_bottom - int(vol_h * i / 2)
            label = f"{v / 1e6:.1f}M" if v >= 1e6 else (f"{v / 1e3:.1f}K" if v >= 1e3 else f"{v:.0f}")
            lines.append(
                _svg_tag(
                    "text",
                    x=str(pad_left - 6), y=str(y + 4), fill="#888",
                    **{"font-size": "9", "font-family": "sans-serif", "text-anchor": "end"},
                    text=label,
                )
            )

        for i in range(n):
            row = df.iloc[i]
            o, h, low, c = float(row["Open"]), float(row["High"]), float(row["Low"]), float(row["Close"])
            x = xs[i]
            color = "#26a69a" if c >= o else "#ef5350"
            body_top = _price_y(max(o, c))
            body_bot = _price_y(min(o, c))
            body_h = max(1.0, body_bot - body_top)

            lines.append(
                _svg_tag(
                    "line",
                    x1=str(x), y1=str(_price_y(h)),
                    x2=str(x), y2=str(_price_y(low)),
                    stroke=color, **{"stroke-width": "1"},
                )
            )
            if body_h <= 1:
                lines.append(
                    _svg_tag(
                        "line",
                        x1=str(x - candle_w // 2), y1=str(_price_y(c)),
                        x2=str(x + candle_w // 2), y2=str(_price_y(c)),
                        stroke=color, **{"stroke-width": "1"},
                    )
                )
            else:
                lines.append(
                    _svg_tag(
                        "rect",
                        x=str(x - candle_w // 2), y=str(body_top),
                        width=str(candle_w), height=str(body_h), fill=color,
                    )
                )

        if "MA20" in df.columns:
            ma_points = []
            for i in range(n):
                v = df.iloc[i].get("MA20")
                if v is None or (isinstance(v, float) and math.isnan(v)):
                    continue
                ma_points.append(f"{xs[i]},{_price_y(float(v)):.1f}")
            if len(ma_points) >= 2:
                lines.append(
                    _svg_tag(
                        "polyline",
                        points=" ".join(ma_points),
                        fill="none", stroke="#42a5f5", **{"stroke-width": "1.2"},
                    )
                )

        for i in range(n):
            row = df.iloc[i]
            color = "#26a69a" if float(row["Close"]) >= float(row["Open"]) else "#ef5350"
            bar_h = max(1.0, vol_bottom - _vol_y(float(row["Volume"])))
            y = vol_bottom - bar_h
            bar_w = max(1, candle_w)
            lines.append(
                _svg_tag(
                    "rect",
                    x=str(xs[i] - bar_w // 2), y=str(y),
                    width=str(bar_w), height=str(bar_h),
                    fill=color, opacity="0.7",
                )
            )

        lines.append(
            _svg_tag(
                "line",
                x1=str(pad_left), y1=str(price_bottom),
                x2=str(width - pad_right), y2=str(price_bottom),
                stroke="#444", **{"stroke-width": "1"},
            )
        )

        tick_count = min(6, n)
        step = max(1, n // tick_count)
        for i in range(0, n, step):
            idx = min(i, n - 1)
            ts = df.index[idx]
            date_str = ts.strftime("%m-%d") if hasattr(ts, "strftime") else str(ts)[:5]
            lines.append(
                _svg_tag(
                    "text",
                    x=str(xs[idx]), y=str(height - 8), fill="#888",
                    **{"font-size": "8", "font-family": "sans-serif", "text-anchor": "middle"},
                    text=date_str,
                )
            )

        lines.append("</svg>")
        return "\n".join(lines)


class PlotlyRenderer:
    """Interactive HTML & kaleido PNG candlestick renderer using Plotly."""

    name = "plotly"
    _supports_interactive = True

    @staticmethod
    def is_available() -> bool:
        try:
            import plotly.graph_objects as go  # noqa: F401
            return True
        except ImportError:
            return False

    def _build_figure(self, df: pd.DataFrame, code: str, title: str, ylabel: str):
        import plotly.graph_objects as go
        from plotly.subplots import make_subplots

        fig = make_subplots(
            rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.03, row_heights=[0.7, 0.3]
        )
        fig.add_trace(
            go.Candlestick(
                x=df.index, open=df["Open"], high=df["High"], low=df["Low"], close=df["Close"],
                name=code,
            ),
            row=1, col=1,
        )
        if "MA20" in df.columns:
            fig.add_trace(
                go.Scatter(
                    x=df.index, y=df["MA20"], mode="lines", name="MA20",
                    line=dict(color="blue", width=1),
                ),
                row=1, col=1,
            )
        fig.add_trace(
            go.Bar(
                x=df.index, y=df["Volume"], name="Volume",
                marker=dict(color="rgba(128,128,128,0.5)"),
            ),
            row=2, col=1,
        )
        fig.update_layout(
            title=title,
            yaxis_title=ylabel,
            xaxis_rangeslider_visible=False,
            template="plotly_dark",
            height=520,
        )
        return fig

    def render(self, df: pd.DataFrame, code: str, title: str, ylabel: str) -> bytes:
        fig = self._build_figure(df, code, title, ylabel)
        try:
            return fig.to_image(format="png", scale=2)
        except ValueError as exc:
            raise RuntimeError(
                "Plotly static image export requires kaleido. Install with: pip install kaleido"
            ) from exc

    def render_interactive(
        self, df: pd.DataFrame, code: str, title: str, ylabel: str
    ) -> str:
        fig = self._build_figure(df, code, title, ylabel)
        return fig.to_html(full_html=False, include_plotlyjs="cdn")


def _register_builtin_renderers() -> None:
    for renderer in (MatplotlibRenderer(), SvgRenderer(), PlotlyRenderer()):
        if renderer.name not in _RENDERER_REGISTRY and renderer.is_available():
            _RENDERER_REGISTRY[renderer.name] = renderer


_register_builtin_renderers()

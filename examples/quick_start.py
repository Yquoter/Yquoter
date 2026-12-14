#!/usr/bin/env python3
"""Quick-start script for the Yquoter v0.5.0 Stock API.

Demonstrates multi-source routing ("auto" default), US SEC EDGAR filings and
XBRL financials, cross-market CN/HK/US queries, technical indicators, chart
rendering, and report generation in a single runnable script.

Run:
    python examples/quick_start.py
"""

import pandas as pd
from yquoter import (
    ReportConfig,
    Stock,
    get_llm_gateway,
    list_sources_status,
    prepare_chart_data,
    render_chart,
    search_symbols,
)

pd.set_option("display.max_columns", 10)
pd.set_option("display.width", 120)


def _select_cols(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """Select only columns present in *df* so examples stay resilient across sources."""
    available = [c for c in cols if c in df.columns]
    return df[available] if available else df


# ---------------------------------------------------------------------------
# 1. Inspect active data sources & search symbols
# ---------------------------------------------------------------------------

print("Active data sources:")
for name, info in list_sources_status().items():
    state = "available" if info["available"] else "unconfigured"
    print(f"  - {name:10s} [{state}] markets={info['supported_markets']}")
print()

matches = search_symbols("NVIDIA", market="us", limit=3)
print("Symbol search ('NVIDIA', market='us'):")
print(_select_cols(matches, ["market", "code", "name", "cik"]).to_string(index=False))
print()

# ---------------------------------------------------------------------------
# 2. US equities: official SEC EDGAR filings & XBRL financials
# ---------------------------------------------------------------------------

nvda = Stock("us", "NVDA")
print(f"Stock: {nvda!r} (loader={nvda.loader})")

filings = nvda.get_filings(form_types=["10-K", "10-Q"], limit=3)
print("\nNVDA latest SEC filings:")
print(_select_cols(filings, ["filing_date", "report_date", "form_type", "url"]).to_string(index=False))

us_fin = nvda.get_financials(report_type="LRB", limit=2)
print("\nNVDA SEC XBRL income statement:")
print(_select_cols(us_fin, ["report_date", "form_type", "revenue", "net_income", "eps_diluted"]).to_string(index=False))
print()

# ---------------------------------------------------------------------------
# 3. China A-shares: profile, quote, history & indicators
# ---------------------------------------------------------------------------

moutai = Stock("cn", "600519")
print(f"Stock: {moutai!r}")

profile = moutai.get_profile()
print("\nProfile:")
print(_select_cols(profile, ["NAME", "INDUSTRY", "LISTING_DATE"]).to_string(index=False))

realtime = moutai.get_realtime()
print("\nReal-time snapshot:")
print(_select_cols(realtime, ["code", "name", "latest", "open", "high", "low", "close", "vol"]).to_string(index=False))

history = moutai.get_history(start_date="2026-10-01", end_date="2026-10-31")
print(f"\nHistory ({history.attrs.get('source', 'auto')}): {len(history)} records")
print(_select_cols(history, ["date", "open", "high", "low", "close", "vol"]).tail(3).to_string(index=False))

ma20 = moutai.get_ma(start_date="2026-10-01", end_date="2026-10-31", n=20)
rsi14 = moutai.get_rsi(start_date="2026-10-01", end_date="2026-10-31", n=14)
boll = moutai.get_boll(start_date="2026-10-01", end_date="2026-10-31", n=20)
dd = moutai.get_max_drawdown(start_date="2026-01-01", end_date="2026-10-31")
dd_pct = dd["max_drawdown"] / dd["max_drawdown_peak_price"] if dd["max_drawdown_peak_price"] else 0.0

print(f"\nMA20 (last):  {ma20['MA20'].iloc[-1]:.2f}")
print(f"RSI14 (last): {rsi14['RSI14'].iloc[-1]:.1f}")
print(
    f"Bollinger (last): upper={boll['upper'].iloc[-1]:.2f}, "
    f"mid={boll['mid'].iloc[-1]:.2f}, lower={boll['lower'].iloc[-1]:.2f}"
)
print(
    f"Max drawdown: {dd['max_drawdown']:.2f} ({dd_pct:.2%}) "
    f"[{dd['max_drawdown_peak_date']} -> {dd['max_drawdown_trough_date']}]"
)
print()

# ---------------------------------------------------------------------------
# 4. Hong Kong & US price snapshots
# ---------------------------------------------------------------------------

tencent = Stock("hk", "00700")
hk_hist = tencent.get_history(start_date="2026-10-01", end_date="2026-10-31")
print(f"HK 00700 latest Oct close ({hk_hist.attrs.get('source', 'auto')}): {hk_hist['close'].iloc[-1]:.2f}")

us_hist = nvda.get_history(start_date="2026-10-01", end_date="2026-10-31")
print(f"US NVDA  latest Oct close ({us_hist.attrs.get('source', 'auto')}): {us_hist['close'].iloc[-1]:.2f}")
print()

# ---------------------------------------------------------------------------
# 5. LLM Gateway status
# ---------------------------------------------------------------------------

gateway = get_llm_gateway()
print(f"LLM available: {gateway.is_available()}")
if gateway.is_available():
    print(f"Providers: {gateway.list_providers()}")
else:
    print("Set DEEPSEEK_API_KEY or similar env var to enable AI analysis.")
print()

# ---------------------------------------------------------------------------
# 6. Reports & standalone chart rendering
# ---------------------------------------------------------------------------

report = moutai.get_report(start="2026-10-01", end="2026-10-31", language="en")
print(f"Report (default Markdown): {len(report)} characters")

report_html = moutai.get_report(
    start="2026-10-01",
    end="2026-10-31",
    config=ReportConfig(output_format="html", chart_backend="svg"),
)
print(f"Report (HTML + SVG): {len(report_html)} characters, has <svg>: {'<svg' in report_html}")

df_plot, err = prepare_chart_data(history, code="600519")
if df_plot is not None:
    chart_uri = render_chart(df_plot, "600519", backend="svg", fmt="markdown")
    print(f"Chart URI (first 50 chars): {chart_uri[:50]}...")

print()
print("Done. See README.md, docs/plugin_guide.md, and docs/skill_guide.md for more.")

# yquoter/reporting/engine.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Stock analysis report generation engine (Markdown and self-contained HTML)."""

import asyncio
import base64
from dataclasses import dataclass
from datetime import datetime, timedelta
import html as _html
import os
import re
from typing import Dict, List, Optional

import pandas as pd

from yquoter.analytics.indicators import _get_ma_n
from yquoter.core.config import LOCALIZATION
from yquoter.core.exceptions import ParameterError
from yquoter.core.logger import get_logger
from yquoter.core.runtime import run_async
from yquoter.reporting.renderers import _resolve_backend, get_renderer
from yquoter.sources.dispatcher import (
    _aget_stock_factors,
    _aget_stock_history,
    _aget_stock_profile,
    _aget_stock_realtime,
)

logger = get_logger(__name__)

_CURRENCY_SYMBOL: Dict[str, str] = {
    "cn": "¥",
    "hk": "HK$",
    "us": "$",
}


def prepare_chart_data(df_history: pd.DataFrame, code: str):
    """Validate and preprocess raw OHLCV history DataFrame for chart rendering."""
    if df_history.empty:
        return None, f"Empty DataFrame for stock {code}"

    df_plot = df_history.copy()
    try:
        df_plot = _get_ma_n(n=20, df=df_plot)
    except Exception as exc:
        logger.warning("Failed to calculate MA20 for stock %s: %s", code, exc)

    try:
        if "date" in df_plot.columns:
            df_plot["date"] = pd.to_datetime(df_plot["date"], errors="coerce")
            df_plot.set_index("date", inplace=True)
        elif not isinstance(df_plot.index, pd.DatetimeIndex):
            return None, f"Invalid datetime index for stock {code}"

        df_plot.rename(
            columns={"open": "Open", "high": "High", "low": "Low", "close": "Close", "vol": "Volume"},
            inplace=True,
        )
        if not all(col in df_plot.columns for col in ("Open", "High", "Low", "Close")):
            return None, f"Missing OHLC columns for stock {code}"
    except Exception as exc:
        return None, f"Data preparation failed for stock {code}: {exc}"

    return df_plot, None


def render_chart(
    df: pd.DataFrame,
    code: str,
    *,
    backend: str = "auto",
    fmt: str = "markdown",
    title: str = "",
    ylabel: str = "Price",
) -> Optional[str]:
    """Render a candlestick chart using the selected or auto-resolved backend."""
    try:
        name = _resolve_backend(backend, fmt)
        renderer = get_renderer(name)
    except (RuntimeError, KeyError) as exc:
        logger.error("Chart renderer resolution failed: %s", exc)
        return None

    try:
        if fmt == "markdown":
            img_bytes = renderer.render(df, code, title, ylabel)
            mime = "image/svg+xml" if (name == "svg" or getattr(renderer, "name", "") == "svg") else "image/png"
            b64 = base64.b64encode(img_bytes).decode("utf-8")
            return f"data:{mime};base64,{b64}"
        try:
            return renderer.render_interactive(df, code, title, ylabel)
        except NotImplementedError:
            return renderer.render(df, code, title, ylabel).decode("utf-8")
    except Exception as exc:
        logger.error("Chart rendering failed (backend=%s, fmt=%s): %s", name, fmt, exc)
        return None


@dataclass
class ReportConfig:
    """Configuration options controlling stock report generation."""

    language: str = "en"
    output_format: str = "markdown"
    chart_backend: str = "auto"
    output_dir: Optional[str] = None
    llm_provider: Optional[str] = None


def _generate_stock_report(
    market: str,
    code: str,
    start: Optional[str] = None,
    end: Optional[str] = None,
    source: Optional[str] = None,
    language: str = "en",
    output_dir: Optional[str] = None,
    llm_provider: Optional[str] = None,
    config: Optional[ReportConfig] = None,
) -> str:
    """Sync front-end for stock report generation (bridges to async gather)."""
    effective_config = (
        config
        if config is not None
        else ReportConfig(
            language=language,
            output_format="markdown",
            chart_backend="auto",
            output_dir=output_dir,
            llm_provider=llm_provider,
        )
    )
    return run_async(
        _async_generate_stock_report(
            market=market,
            code=code,
            start=start,
            end=end,
            source=source,
            config=effective_config,
        )
    )


def _format_price(val, market: str) -> str:
    currency = _CURRENCY_SYMBOL.get(market.lower(), "")
    try:
        num = float(val)
        return f"{currency}{num:.2f}"
    except (TypeError, ValueError):
        return str(val) if val is not None else "N/A"


def _format_vol(val) -> str:
    try:
        return f"{float(val):,.0f}"
    except (TypeError, ValueError):
        return str(val) if val is not None else "N/A"


async def _async_generate_stock_report(
    market: str,
    code: str,
    start: Optional[str] = None,
    end: Optional[str] = None,
    source: Optional[str] = None,
    config: ReportConfig = ReportConfig(),
) -> str:
    """Fetch required datasets concurrently and assemble a Markdown or HTML report."""
    if not market or not code:
        raise ParameterError("Both market and code parameters are required")

    language = config.language
    output_dir = config.output_dir
    llm_provider = config.llm_provider
    output_format = config.output_format
    chart_backend = config.chart_backend

    today = datetime.now()
    if start is None and end is None:
        start = (today - timedelta(days=30)).strftime("%Y%m%d")
        end = today.strftime("%Y%m%d")
    elif start is None:
        try:
            end_date = datetime.strptime(end, "%Y%m%d")
        except ValueError:
            end_date = today
        start = (end_date - timedelta(days=30)).strftime("%Y%m%d")
    elif end is None:
        end = today.strftime("%Y%m%d")

    lang_key = "cn" if language.lower() == "cn" else "en"
    L = LOCALIZATION.get(lang_key, LOCALIZATION["en"])
    trade_date = end.replace("-", "")[:8]

    async def _delayed(coro, delay: float):
        await asyncio.sleep(delay)
        return await coro

    results = await asyncio.gather(
        _aget_stock_history(market=market, code=code, start=start, end=end, source=source),
        _delayed(_aget_stock_realtime(market=market, code=code, source=source), 0.3),
        _delayed(_aget_stock_profile(market=market, code=code, source=source), 0.6),
        _delayed(_aget_stock_factors(market=market, code=code, trade_date=trade_date, source=source), 0.9),
        return_exceptions=True,
    )

    df_history = results[0] if not isinstance(results[0], Exception) else None
    df_realtime = results[1] if not isinstance(results[1], Exception) else None
    profile = results[2] if not isinstance(results[2], Exception) else None
    df_factors = results[3] if not isinstance(results[3], Exception) else None

    for idx, res in enumerate(results):
        if isinstance(res, Exception):
            logger.warning("Report data task %d failed (continuing): %s", idx, res)

    report_sections: List[str] = [
        f"# {code} ({market.upper()}) {L['title_report']}",
        f"### {L['header_generated']}: {today.strftime('%Y-%m-%d %H:%M:%S')}",
        f"### {L['header_history']}: {start} - {end}\n",
        f"## {L['title_profile']}",
    ]

    if profile is not None and not profile.empty:
        p = profile.iloc[0]
        description = p.get("description", p.get("MAIN_BUSINESS", L["no_description"]))
        report_sections.extend([
            f"**{L['label_name']}:** {p.get('name', p.get('NAME', 'N/A'))}",
            f"**{L['label_industry']}:** {p.get('industry', p.get('INDUSTRY', 'N/A'))}",
            f"**{L['label_list_date']}:** {p.get('list_date', p.get('LISTING_DATE', 'N/A'))}",
            f"**{L['label_desc']}:** \n> {description}\n",
        ])
    else:
        report_sections.append(L["missing_profile"] + "\n")

    report_sections.append(f"## {L['title_realtime']}")
    if df_realtime is not None and not df_realtime.empty:
        data = df_realtime.iloc[0]
        latest_val = data.get("close", data.get("latest", "N/A"))
        report_sections.extend([
            "| Metric | Value |",
            "| :--- | :--- |",
            f"| {L['label_latest_price']} | {_format_price(latest_val, market)} |",
            f"| {L['label_open']} | {_format_price(data.get('open', 'N/A'), market)} |",
            f"| {L['label_high']} | {_format_price(data.get('high', 'N/A'), market)} |",
            f"| {L['label_low']} | {_format_price(data.get('low', 'N/A'), market)} |",
            f"| {L['label_volume']} | {_format_vol(data.get('vol', 'N/A'))} |\n",
        ])
    else:
        report_sections.append(L["missing_realtime"] + "\n")

    plot_title = f"{code} {L['title_chart']}"
    plot_ylabel = f"{L['price_unit']} "
    if df_history is not None and not df_history.empty:
        df_plot, _ = prepare_chart_data(df_history, code)
        chart_str = (
            render_chart(
                df_plot,
                code,
                backend=chart_backend,
                fmt=output_format,
                title=plot_title,
                ylabel=plot_ylabel,
            )
            if df_plot is not None
            else None
        )
        if chart_str:
            if output_format == "html":
                report_sections.extend([f"<h2>{L['title_chart']}</h2>", chart_str])
            else:
                report_sections.extend([
                    f"## {L['title_chart']}",
                    f"![{code} K-Line Chart]({chart_str})\n",
                ])
        else:
            report_sections.append(f"## {L['chart_unavailable']}\n{L['chart_note']}\n")
    else:
        report_sections.append(f"## {L['chart_unavailable']}\n{L['chart_note']}\n")

    report_sections.append(f"## {L['title_summary']}")
    if df_history is not None and not df_history.empty:
        try:
            summary = df_history.select_dtypes(include=["number"]).describe().transpose()
            report_sections.append(summary.to_markdown())
        except Exception as exc:
            logger.error("Summary statistics failed: %s", exc)
            report_sections.append(L["missing_history"])
    else:
        report_sections.append(L["missing_history"])

    if llm_provider:
        try:
            from yquoter.llm.gateway import LLMGateway, LLMNotAvailableError
            from yquoter.llm.prompts import get_analysis_prompt, prepare_analysis_context

            gateway = LLMGateway()
            if gateway.is_available():
                indicators: Dict[str, str] = {}
                if df_history is not None and not df_history.empty:
                    dh = df_history["close"].astype(float)
                    if len(dh) >= 5:
                        indicators["ma"] = f"{dh.rolling(5).mean().iloc[-1]:.2f}"
                    if len(dh) >= 14:
                        delta = dh.diff()
                        gain = delta.where(delta > 0, 0).rolling(14).mean()
                        loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
                        rs = gain / loss.replace(0, float("nan"))
                        rsi = 100 - (100 / (1 + rs))
                        indicators["rsi"] = f"{rsi.iloc[-1]:.1f}"
                    if len(dh) >= 20 and "vol" in df_history.columns:
                        vol_series = df_history["vol"].astype(float)
                        ratio = vol_series / vol_series.rolling(20).mean()
                        indicators["volume_ratio"] = f"{ratio.iloc[-1]:.2f}"

                if df_factors is not None and not df_factors.empty:
                    f_row = df_factors.iloc[0]
                    for col in ("PE_TTM", "PB_MRQ"):
                        if col in df_factors.columns:
                            indicators[col] = str(f_row.get(col, "N/A"))

                context = prepare_analysis_context(
                    market=market,
                    code=code,
                    df_history=df_history if df_history is not None else pd.DataFrame(),
                    df_realtime=df_realtime if df_realtime is not None else pd.DataFrame(),
                    profile=profile if profile is not None else pd.DataFrame(),
                    language=language,
                    additional_indicators=indicators or None,
                )
                sys_prompt, user_tmpl = get_analysis_prompt(language=language)
                analysis = gateway.analyze(
                    system_prompt=sys_prompt,
                    user_prompt=user_tmpl.format(**context),
                    provider_name=llm_provider,
                    temperature=0.3,
                    max_tokens=2048,
                )
                if analysis:
                    report_sections.extend([
                        f"\n## {L.get('title_ai_analysis', 'AI Smart Analysis')}\n",
                        analysis,
                        f"\n---\n*{L.get('ai_disclaimer', 'AI-generated for reference only.')}*",
                    ])
        except (ImportError, LLMNotAvailableError) as exc:
            logger.warning("AI analysis unavailable (llm_provider='%s'): %s", llm_provider, exc)
        except Exception as exc:
            logger.warning("AI analysis failed (non-critical): %s", exc)

    if output_format == "html":
        final_report = _wrap_html_report(report_sections, code, market.upper())
        ext = ".html"
    else:
        final_report = "\n".join(report_sections)
        ext = ".md"

    target_dir = output_dir or os.path.join(os.getcwd(), "out")
    try:
        os.makedirs(target_dir, exist_ok=True)
        filename = f"{code}_report_{today.strftime('%Y%m%d_%H%M%S')}{ext}"
        file_path = os.path.join(target_dir, filename)
        with open(file_path, "w", encoding="utf-8") as fh:
            fh.write(final_report)
        logger.info("Report saved to: %s", file_path)
    except Exception as exc:
        logger.error("Failed to save report: %s", exc)

    return final_report


def _inline_md_to_html(text: str) -> str:
    escaped = _html.escape(text)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"\*(.+?)\*", r"<em>\1</em>", escaped)
    return escaped


def _markdown_to_html_fragment(sections: List[str]) -> str:
    """Convert report sections (Markdown + raw HTML/SVG chart blocks) to HTML."""
    out: List[str] = []
    table_lines: List[str] = []

    def _flush_table() -> None:
        if not table_lines:
            return
        rows = [
            [cell.strip() for cell in line.strip().strip("|").split("|")]
            for line in table_lines
        ]
        # Filter out Markdown alignment separator rows (e.g., :---: | :---).
        data_rows = [
            row for row in rows
            if not all(re.fullmatch(r":?-+:?", cell.replace(" ", "")) for cell in row if cell)
        ]
        if data_rows:
            out.append("<table>")
            header = data_rows[0]
            out.append("<thead><tr>" + "".join(f"<th>{_inline_md_to_html(c)}</th>" for c in header) + "</tr></thead>")
            if len(data_rows) > 1:
                out.append("<tbody>")
                for row in data_rows[1:]:
                    out.append("<tr>" + "".join(f"<td>{_inline_md_to_html(c)}</td>" for c in row) + "</tr>")
                out.append("</tbody>")
            out.append("</table>")
        table_lines.clear()

    for section in sections:
        stripped = section.strip()
        # Pass pre-rendered HTML/SVG chart blocks through untouched.
        if stripped.startswith(("<svg", "<div", "<h2", "<script")):
            _flush_table()
            out.append(section)
            continue

        for raw_line in section.splitlines():
            line = raw_line.strip()
            if not line:
                _flush_table()
                continue
            if line.startswith("|") and line.endswith("|"):
                table_lines.append(line)
                continue
            _flush_table()
            if line.startswith("### "):
                out.append(f"<h3>{_inline_md_to_html(line[4:])}</h3>")
            elif line.startswith("## "):
                out.append(f"<h2>{_inline_md_to_html(line[3:])}</h2>")
            elif line.startswith("# "):
                out.append(f"<h1>{_inline_md_to_html(line[2:])}</h1>")
            elif line.startswith("> "):
                out.append(f"<blockquote>{_inline_md_to_html(line[2:])}</blockquote>")
            elif line == "---":
                out.append("<hr/>")
            else:
                out.append(f"<p>{_inline_md_to_html(line)}</p>")

    _flush_table()
    return "\n".join(out)


def _wrap_html_report(sections: List[str], code: str, market: str) -> str:
    """Wrap converted report sections in a self-contained dark-theme HTML page."""
    body = _markdown_to_html_fragment(sections)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_html.escape(code)} ({_html.escape(market)}) Stock Report</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
         max-width: 960px; margin: 0 auto; padding: 20px; background: #1a1a2e;
         color: #e0e0e0; line-height: 1.6; }}
  h1, h2, h3 {{ color: #ffffff; }}
  blockquote {{ border-left: 3px solid #42a5f5; margin: 10px 0; padding: 6px 14px; background: #22223b; }}
  table {{ border-collapse: collapse; width: 100%; margin: 12px 0; }}
  th, td {{ border: 1px solid #444; padding: 8px; text-align: left; }}
  th {{ background: #2a2a4a; }}
  a {{ color: #42a5f5; }}
</style>
</head>
<body>
{body}
</body>
</html>"""

# yquoter/interfaces/cli.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Agent-friendly and human-friendly Command-Line Interface for Yquoter.

Supports dual output modes:
- Default human mode: formatted tables and readable summaries.
- Machine mode (``--json``): strict JSON envelope on ``stdout`` matching the
  MCP tool contract, while all diagnostic logging goes strictly to ``stderr``.

Also provides ``yquoter skill install`` to deploy the bundled cross-agent
``SKILL.md`` package into Claude Code, OpenAI Codex, or ``.agents/skills/``.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
import shutil
import sys
from typing import Any, Dict, List, Optional, Sequence

import pandas as pd

from yquoter.core.logger import setup_logging
from yquoter.interfaces.sdk import Stock
from yquoter.llm.gateway import get_llm_gateway
from yquoter.reporting.engine import ReportConfig
from yquoter.sources.dispatcher import (
    _get_stock_factors,
    _get_stock_filings,
    _get_stock_financials,
    _get_stock_history,
    _get_stock_news,
    _get_stock_profile,
    _get_stock_realtime,
    _search_symbols,
)
from yquoter.sources.registry import (
    _SOURCE_REGISTRY,
    get_default_source,
    list_sources_status,
)

# Compact column subsets to keep agent shell output token-efficient.
_COMPACT_HISTORY = [
    "date", "open", "high", "low", "close", "vol", "change%", "turnover%",
]
_COMPACT_REALTIME = [
    "code", "name", "latest", "close", "change%", "vol", "amount",
    "pe", "pb", "total_mv",
]

# Offline fallback index mirroring MCP server for zero-network CN/HK lookup.
_STATIC_INDEX: List[Dict[str, str]] = [
    {"market": "cn", "code": "600519", "name": "贵州茅台", "exchange": "SSE", "asset_type": "equity"},
    {"market": "cn", "code": "000858", "name": "五粮液", "exchange": "SZSE", "asset_type": "equity"},
    {"market": "cn", "code": "600036", "name": "招商银行", "exchange": "SSE", "asset_type": "equity"},
    {"market": "cn", "code": "601318", "name": "中国平安", "exchange": "SSE", "asset_type": "equity"},
    {"market": "cn", "code": "300750", "name": "宁德时代", "exchange": "SZSE", "asset_type": "equity"},
    {"market": "cn", "code": "002594", "name": "比亚迪", "exchange": "SZSE", "asset_type": "equity"},
    {"market": "cn", "code": "000001", "name": "平安银行", "exchange": "SZSE", "asset_type": "equity"},
    {"market": "cn", "code": "688981", "name": "中芯国际", "exchange": "SSE", "asset_type": "equity"},
    {"market": "hk", "code": "00700", "name": "腾讯控股", "exchange": "HKEX", "asset_type": "equity"},
    {"market": "hk", "code": "09988", "name": "阿里巴巴", "exchange": "HKEX", "asset_type": "equity"},
    {"market": "hk", "code": "03690", "name": "美团", "exchange": "HKEX", "asset_type": "equity"},
    {"market": "hk", "code": "01810", "name": "小米集团", "exchange": "HKEX", "asset_type": "equity"},
    {"market": "us", "code": "AAPL", "name": "Apple Inc.", "exchange": "NASDAQ", "asset_type": "equity"},
    {"market": "us", "code": "MSFT", "name": "Microsoft Corporation", "exchange": "NASDAQ", "asset_type": "equity"},
    {"market": "us", "code": "NVDA", "name": "NVIDIA Corporation", "exchange": "NASDAQ", "asset_type": "equity"},
    {"market": "us", "code": "GOOGL", "name": "Alphabet Inc.", "exchange": "NASDAQ", "asset_type": "equity"},
    {"market": "us", "code": "AMZN", "name": "Amazon.com Inc.", "exchange": "NASDAQ", "asset_type": "equity"},
    {"market": "us", "code": "META", "name": "Meta Platforms Inc.", "exchange": "NASDAQ", "asset_type": "equity"},
    {"market": "us", "code": "TSLA", "name": "Tesla Inc.", "exchange": "NASDAQ", "asset_type": "equity"},
]


# ----------------------------------------------------------------------
# Skill asset resolution & installation helpers
# ----------------------------------------------------------------------


def get_bundled_skill_dir() -> Path:
    """Locate the packaged ``yquoter`` Agent Skill directory.

    Prefers the package-bundled copy inside ``yquoter/interfaces/skills/yquoter``
    (always present in wheels installed from PyPI), falling back to the
    repository root ``skills/yquoter`` during editable development.

    Raises:
        FileNotFoundError: If no bundled ``SKILL.md`` can be located.
    """
    pkg_dir = Path(__file__).resolve().parent / "skills" / "yquoter"
    if (pkg_dir / "SKILL.md").is_file():
        return pkg_dir

    repo_dir = Path(__file__).resolve().parents[3] / "skills" / "yquoter"
    if (repo_dir / "SKILL.md").is_file():
        return repo_dir

    raise FileNotFoundError(
        "Bundled Yquoter skill directory not found. Reinstall yquoter package."
    )


def resolve_skill_destinations(
    target: str = "agents",
    scope: str = "user",
    dest: Optional[str] = None,
    *,
    home_dir: Optional[Path] = None,
    cwd: Optional[Path] = None,
) -> List[Path]:
    """Compute installation target directories for Claude Code / Codex / Agents.

    Args:
        target: Target ecosystem: ``"agents"`` (universal OpenAI Codex /
            Antigravity / OpenCode standard), ``"claude"`` (Claude Code),
            ``"codex"`` (legacy ``~/.codex/skills``), or ``"all"``
            (both ``agents`` and ``claude``).
        scope: ``"user"`` (home directory) or ``"project"`` (working directory).
        dest: Explicit custom installation directory (overrides *target*/*scope*).
        home_dir: Optional home directory override for deterministic testing.
        cwd: Optional working directory override for deterministic testing.

    Returns:
        List of target ``.../yquoter`` skill directories.
    """
    if dest:
        return [Path(dest).expanduser().resolve()]

    base = (home_dir or Path.home()) if scope == "user" else (cwd or Path.cwd())
    t = target.lower()

    if t == "agents":
        return [base / ".agents" / "skills" / "yquoter"]
    if t == "claude":
        return [base / ".claude" / "skills" / "yquoter"]
    if t == "codex":
        # Codex reads ~/.agents/skills and ~/.codex/skills; project scope uses .agents/skills.
        if scope == "user":
            return [base / ".codex" / "skills" / "yquoter"]
        return [base / ".agents" / "skills" / "yquoter"]
    if t == "all":
        return [
            base / ".agents" / "skills" / "yquoter",
            base / ".claude" / "skills" / "yquoter",
        ]
    raise ValueError(f"Unknown skill target: '{target}'. Expected agents, claude, codex, or all.")


def install_skill(
    target: str = "agents",
    scope: str = "user",
    dest: Optional[str] = None,
    force: bool = False,
    *,
    home_dir: Optional[Path] = None,
    cwd: Optional[Path] = None,
) -> List[str]:
    """Copy the bundled Yquoter skill files to one or more agent skill paths."""
    src_dir = get_bundled_skill_dir()
    destinations = resolve_skill_destinations(
        target=target, scope=scope, dest=dest, home_dir=home_dir, cwd=cwd
    )
    installed: List[str] = []

    for dst in destinations:
        if dst.exists():
            if not force:
                raise FileExistsError(
                    f"Skill already installed at '{dst}'. Pass --force to overwrite."
                )
            shutil.rmtree(dst)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src_dir, dst)
        installed.append(str(dst))

    return installed


def uninstall_skill(
    target: str = "agents",
    scope: str = "user",
    dest: Optional[str] = None,
    *,
    home_dir: Optional[Path] = None,
    cwd: Optional[Path] = None,
) -> List[str]:
    """Remove installed Yquoter skill directories if present."""
    destinations = resolve_skill_destinations(
        target=target, scope=scope, dest=dest, home_dir=home_dir, cwd=cwd
    )
    removed: List[str] = []
    for dst in destinations:
        if dst.exists():
            shutil.rmtree(dst)
            removed.append(str(dst))
    return removed


# ----------------------------------------------------------------------
# Output formatting helpers
# ----------------------------------------------------------------------


def _df_to_records(df: pd.DataFrame) -> List[Dict[str, Any]]:
    if df is None or df.empty:
        return []
    return json.loads(df.to_json(orient="records", date_format="iso", default_handler=str))


def _apply_compact_and_limit(
    df: pd.DataFrame,
    compact_cols: Optional[List[str]] = None,
    compact: bool = False,
    limit: int = 0,
    tail: bool = False,
) -> pd.DataFrame:
    out = df
    if compact and compact_cols:
        avail = [c for c in compact_cols if c in out.columns]
        if avail:
            out = out[avail]
    if limit and len(out) > limit:
        out = out.tail(limit) if tail else out.head(limit)
    return out


def _emit_ok(data: Any, *, as_json: bool, **extra: Any) -> int:
    if as_json:
        envelope: Dict[str, Any] = {"status": "ok", "data": data}
        envelope.update({k: v for k, v in extra.items() if v is not None})
        print(json.dumps(envelope, default=str, ensure_ascii=False))
        return 0

    if isinstance(data, str):
        print(data)
        return 0
    if isinstance(data, list):
        if not data:
            hint = extra.get("hint") or "(no records)"
            print(hint)
            return 0
        df = pd.DataFrame(data)
        print(df.to_string(index=False))
        meta_parts = [f"{k}={v}" for k, v in extra.items() if v is not None and k != "hint"]
        if meta_parts:
            print(f"\n[{', '.join(meta_parts)}]")
        return 0
    if isinstance(data, dict):
        print(json.dumps(data, indent=2, default=str, ensure_ascii=False))
        return 0
    print(data)
    return 0


def _emit_error(exc: Exception, *, as_json: bool) -> int:
    if as_json:
        print(json.dumps({"status": "error", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
    else:
        print(f"Error ({type(exc).__name__}): {exc}", file=sys.stderr)
    return 1


# ----------------------------------------------------------------------
# Command handlers
# ----------------------------------------------------------------------


def _cmd_status(args: argparse.Namespace) -> int:
    gw = get_llm_gateway()
    payload = {
        "default_source": get_default_source(),
        "available_sources": sorted(_SOURCE_REGISTRY.keys()),
        "sources_detail": list_sources_status(),
        "llm_available": gw.is_available(),
        "llm_providers": list(gw.list_providers()) if gw.is_available() else [],
    }
    return _emit_ok(payload, as_json=args.json)


def _get_version() -> str:
    """Return the installed Yquoter version string."""
    import yquoter

    return getattr(yquoter, "__version__", "0.0.0")


def _cmd_search(args: argparse.Namespace) -> int:
    try:
        df = _search_symbols(
            query=args.query, market=args.market, limit=args.limit, source=args.source
        )
        if df is not None and not df.empty:
            records = _df_to_records(df)
            return _emit_ok(
                records,
                as_json=args.json,
                count=len(records),
                data_source=df.attrs.get("source"),
            )
    except Exception:
        if args.source is not None:
            raise

    q = args.query.lower().strip()
    matches = [
        entry
        for entry in _STATIC_INDEX
        if (not args.market or entry["market"] == args.market.lower())
        and (q in entry["code"].lower() or q in entry["name"].lower())
    ][: args.limit]
    return _emit_ok(
        matches,
        as_json=args.json,
        count=len(matches),
        data_source="static_index",
        hint=None if matches else f"No matches for '{args.query}'.",
    )


# Human-readable labels for price adjustment codes echoed in JSON envelopes.
_FQT_LABELS: Dict[int, str] = {
    0: "unadjusted",
    1: "forward",
    2: "backward",
}


class _CliArgumentError(ValueError):
    """Raised when CLI argument parsing fails so JSON mode can emit structured errors."""


class _YquoterArgumentParser(argparse.ArgumentParser):
    """ArgumentParser subclass raising ``_CliArgumentError`` instead of raw sys.exit."""

    def error(self, message: str) -> None:
        raise _CliArgumentError(message)


def _cmd_history(args: argparse.Namespace) -> int:
    klt_val: Any = int(args.klt) if str(args.klt).isdigit() else args.klt
    adjust = _FQT_LABELS.get(args.fqt, str(args.fqt))
    df = _get_stock_history(
        market=args.market,
        code=args.code,
        start=args.start,
        end=args.end,
        klt=klt_val,
        fqt=args.fqt,
        fields=args.fields,
        source=args.source,
    )
    if df is None or df.empty:
        return _emit_ok(
            [],
            as_json=args.json,
            market=args.market,
            code=args.code,
            fqt=args.fqt,
            adjust=adjust,
            klt=klt_val,
            total=0,
            returned=0,
            hint="No history data returned.",
        )
    total = len(df)
    data_source = df.attrs.get("source")
    view = _apply_compact_and_limit(
        df, _COMPACT_HISTORY, compact=args.compact, limit=args.limit, tail=args.tail
    )
    records = _df_to_records(view)
    return _emit_ok(
        records,
        as_json=args.json,
        market=args.market,
        code=args.code,
        fqt=args.fqt,
        adjust=adjust,
        klt=klt_val,
        total=total,
        returned=len(records),
        data_source=data_source,
    )


def _cmd_quote(args: argparse.Namespace) -> int:
    codes: List[str] = []
    for raw in args.codes:
        codes.extend(part.strip() for part in raw.split(",") if part.strip())
    if not codes:
        raise ValueError("At least one stock code is required.")

    field_list = (
        [f.strip() for f in args.fields.split(",") if f.strip()] if args.fields else None
    )
    df = _get_stock_realtime(
        market=args.market,
        code=codes if len(codes) > 1 else codes[0],
        fields=field_list,
        source=args.source,
    )
    if df is None or df.empty:
        return _emit_ok(
            [], as_json=args.json, market=args.market, codes=codes, total=0,
            hint="No realtime quote data returned.",
        )
    data_source = df.attrs.get("source")
    view = _apply_compact_and_limit(df, _COMPACT_REALTIME, compact=args.compact)
    records = _df_to_records(view)
    return _emit_ok(
        records,
        as_json=args.json,
        market=args.market,
        codes=codes,
        total=len(records),
        data_source=data_source,
    )


def _cmd_profile(args: argparse.Namespace) -> int:
    df = _get_stock_profile(market=args.market, code=args.code, source=args.source)
    if df is None or df.empty:
        return _emit_ok(
            [], as_json=args.json, market=args.market, code=args.code, total=0,
            hint="No profile data returned.",
        )
    return _emit_ok(
        _df_to_records(df),
        as_json=args.json,
        market=args.market,
        code=args.code,
        data_source=df.attrs.get("source"),
    )


def _cmd_factors(args: argparse.Namespace) -> int:
    df = _get_stock_factors(
        market=args.market, code=args.code, trade_date=args.date, source=args.source
    )
    if df is None or df.empty:
        return _emit_ok(
            [], as_json=args.json, market=args.market, code=args.code, trade_date=args.date,
            total=0, hint=f"No factor data for {args.date}.",
        )
    return _emit_ok(
        _df_to_records(df),
        as_json=args.json,
        market=args.market,
        code=args.code,
        trade_date=args.date,
        data_source=df.attrs.get("source"),
    )


def _cmd_financials(args: argparse.Namespace) -> int:
    df = _get_stock_financials(
        market=args.market,
        code=args.code,
        end_day=args.end_day or "",
        report_type=args.report_type,
        limit=args.limit,
        source=args.source,
    )
    if df is None or df.empty:
        return _emit_ok(
            [], as_json=args.json, market=args.market, code=args.code,
            report_type=args.report_type, total=0, hint="No financial data returned.",
        )
    records = _df_to_records(df)
    return _emit_ok(
        records,
        as_json=args.json,
        market=args.market,
        code=args.code,
        report_type=args.report_type,
        total=len(records),
        data_source=df.attrs.get("source"),
    )


def _cmd_filings(args: argparse.Namespace) -> int:
    forms = [f.strip().upper() for f in args.forms.split(",") if f.strip()] if args.forms else None
    df = _get_stock_filings(
        market=args.market,
        code=args.code,
        form_types=forms,
        limit=args.limit,
        source=args.source,
    )
    if df is None or df.empty:
        return _emit_ok(
            [], as_json=args.json, market=args.market, code=args.code,
            forms=forms, total=0, hint="No regulatory filings found.",
        )
    records = _df_to_records(df)
    return _emit_ok(
        records,
        as_json=args.json,
        market=args.market,
        code=args.code,
        forms=forms,
        total=len(records),
        data_source=df.attrs.get("source"),
    )


def _cmd_news(args: argparse.Namespace) -> int:
    df = _get_stock_news(
        market=args.market, code=args.code, limit=args.limit, source=args.source
    )
    if df is None or df.empty:
        return _emit_ok(
            [], as_json=args.json, market=args.market, code=args.code,
            total=0, hint="No news items returned.",
        )
    records = _df_to_records(df)
    return _emit_ok(
        records,
        as_json=args.json,
        market=args.market,
        code=args.code,
        total=len(records),
        data_source=df.attrs.get("source"),
    )


def _cmd_indicator(args: argparse.Namespace) -> int:
    stock = Stock(market=args.market, code=args.code, loader=args.source)
    kind = args.kind.lower()

    if kind == "drawdown":
        result = stock.get_max_drawdown(start_date=args.start, end_date=args.end)
        return _emit_ok(
            result,
            as_json=args.json,
            market=args.market,
            code=args.code,
            indicator="max_drawdown",
        )

    method_map = {
        "ma": (stock.get_ma, f"MA{args.n}"),
        "rsi": (stock.get_rsi, f"RSI{args.n}"),
        "boll": (stock.get_boll, f"BOLL{args.n}"),
        "rv": (stock.get_rv, f"RV{args.n}"),
        "vol_ratio": (stock.get_vol_ratio, f"vol_ratio{args.n}"),
    }
    fn, label = method_map[kind]
    df = fn(start_date=args.start, end_date=args.end, n=args.n)
    if df is None or df.empty:
        return _emit_ok(
            [],
            as_json=args.json,
            market=args.market,
            code=args.code,
            n=args.n,
            total=0,
            returned=0,
            indicator=label,
        )
    total = len(df)
    view = df.tail(args.limit) if args.limit else df
    records = _df_to_records(view)
    return _emit_ok(
        records,
        as_json=args.json,
        market=args.market,
        code=args.code,
        n=args.n,
        total=total,
        returned=len(records),
        indicator=label,
    )


def _cmd_report(args: argparse.Namespace) -> int:
    stock = Stock(market=args.market, code=args.code, loader=args.source)
    cfg = ReportConfig(
        language=args.lang,
        output_format=args.format,
        chart_backend=args.chart,
        output_dir=args.output_dir,
        llm_provider=args.llm,
    )
    content = stock.get_report(start=args.start, end=args.end, config=cfg)
    return _emit_ok(
        content,
        as_json=args.json,
        market=args.market,
        code=args.code,
        language=args.lang,
        format=args.format,
        chart_backend=args.chart,
    )


def _cmd_skill(args: argparse.Namespace) -> int:
    action = args.skill_action
    if action == "path":
        skill_dir = get_bundled_skill_dir()
        return _emit_ok(
            {"skill_dir": str(skill_dir), "skill_md": str(skill_dir / "SKILL.md")},
            as_json=args.json,
        )

    if action == "install":
        installed = install_skill(
            target=args.target,
            scope=args.scope,
            dest=args.dest,
            force=args.force,
        )
        return _emit_ok({"installed": installed}, as_json=args.json)

    if action == "uninstall":
        removed = uninstall_skill(target=args.target, scope=args.scope, dest=args.dest)
        return _emit_ok({"removed": removed}, as_json=args.json)

    if action == "check":
        bundled = get_bundled_skill_dir()
        refs_dir = bundled / "references"
        ref_files = sorted(p.name for p in refs_dir.glob("*.md")) if refs_dir.is_dir() else []
        locations = {}
        for t in ("agents", "claude", "codex"):
            for s in ("user", "project"):
                dst = resolve_skill_destinations(target=t, scope=s)[0]
                locations[f"{t}:{s}"] = {
                    "path": str(dst),
                    "installed": (dst / "SKILL.md").is_file(),
                }
        return _emit_ok(
            {
                "bundled_dir": str(bundled),
                "has_skill_md": (bundled / "SKILL.md").is_file(),
                "references": ref_files,
                "installations": locations,
            },
            as_json=args.json,
        )

    raise ValueError(f"Unsupported skill action: {action}")


# ----------------------------------------------------------------------
# Argument parser construction
# ----------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    """Construct the root CLI argument parser."""
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Emit compact machine-readable JSON on stdout (ideal for AI agents).",
    )
    common.add_argument(
        "--source",
        default=argparse.SUPPRESS,
        help="Override data source (auto, sec_edgar, alpaca, yfinance, tushare, spider).",
    )

    parser = _YquoterArgumentParser(
        prog="yquoter",
        description="Unified cross-market financial data CLI for humans and AI agents (CN/HK/US).",
    )
    parser.add_argument("-V", "--version", action="version", version=f"yquoter {_get_version()}")
    parser.add_argument("--json", action="store_true", default=False, help="Emit JSON output on stdout.")
    parser.add_argument("--source", default=None, help="Override data source.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # status
    p_status = subparsers.add_parser("status", parents=[common], help="Inspect active sources and LLM status.")
    p_status.set_defaults(func=_cmd_status)

    # search
    p_search = subparsers.add_parser("search", parents=[common], help="Search stock tickers by name or prefix.")
    p_search.add_argument("query", help="Ticker prefix or company name keyword.")
    p_search.add_argument("--market", choices=["us", "cn", "hk"], default=None, help="Optional market filter.")
    p_search.add_argument("--limit", type=int, default=10, help="Maximum matches to return.")
    p_search.set_defaults(func=_cmd_search)

    # history
    p_hist = subparsers.add_parser("history", parents=[common], help="Fetch historical OHLCV K-line bars.")
    p_hist.add_argument("market", help="Market code: us, cn, hk.")
    p_hist.add_argument("code", help="Ticker symbol (e.g. AAPL, NYSE:JPM, 600519, 00700).")
    p_hist.add_argument("--start", default=None, help="Start date (YYYY-MM-DD or YYYYMMDD).")
    p_hist.add_argument("--end", default=None, help="End date (YYYY-MM-DD or YYYYMMDD).")
    p_hist.add_argument("--klt", default="101", help="Timeframe: 101/d, 102/w, 103/m.")
    p_hist.add_argument("--fqt", type=int, default=1, help="Adjustment: 1=forward, 0=raw, 2=split/back.")
    p_hist.add_argument("--fields", choices=["basic", "full"], default="basic", help="Column set.")
    p_hist.add_argument("--compact", action="store_true", help="Restrict to compact key columns.")
    p_hist.add_argument("--limit", type=int, default=0, help="Cap returned row count.")
    p_hist.add_argument("--tail", action="store_true", help="When --limit is set, return most recent rows.")
    p_hist.set_defaults(func=_cmd_history)

    # quote
    p_quote = subparsers.add_parser("quote", parents=[common], help="Fetch real-time quote snapshot(s).")
    p_quote.add_argument("market", help="Market code: us, cn, hk.")
    p_quote.add_argument("codes", nargs="+", help="One or more ticker symbols (space or comma separated).")
    p_quote.add_argument("--fields", default=None, help="Optional comma-separated fields.")
    p_quote.add_argument("--compact", action="store_true", help="Restrict to compact quote columns.")
    p_quote.set_defaults(func=_cmd_quote)

    # profile
    p_prof = subparsers.add_parser("profile", parents=[common], help="Fetch company profile metadata.")
    p_prof.add_argument("market", help="Market code: us, cn, hk.")
    p_prof.add_argument("code", help="Ticker symbol.")
    p_prof.set_defaults(func=_cmd_profile)

    # factors
    p_fac = subparsers.add_parser("factors", parents=[common], help="Fetch valuation factors (PE/PB/PS).")
    p_fac.add_argument("market", help="Market code: us, cn, hk.")
    p_fac.add_argument("code", help="Ticker symbol.")
    p_fac.add_argument("--date", required=True, help="Trading date (YYYY-MM-DD or YYYYMMDD).")
    p_fac.set_defaults(func=_cmd_factors)

    # financials
    p_fin = subparsers.add_parser("financials", parents=[common], help="Fetch financial statements.")
    p_fin.add_argument("market", help="Market code: us, cn, hk.")
    p_fin.add_argument("code", help="Ticker symbol.")
    p_fin.add_argument("--end-day", default="", help="Optional report period cutoff date.")
    p_fin.add_argument(
        "--type",
        dest="report_type",
        choices=["CWBB", "LRB", "ZCFZB", "XJLLB", "YJBB"],
        default="LRB",
        help="Statement type: LRB (income), ZCFZB (balance), XJLLB (cashflow), CWBB (combined).",
    )
    p_fin.add_argument("--limit", type=int, default=4, help="Maximum reporting periods.")
    p_fin.set_defaults(func=_cmd_financials)

    # filings
    p_fil = subparsers.add_parser(
        "filings", parents=[common], help="Fetch regulatory filings (e.g. SEC 10-K/10-Q/8-K)."
    )
    p_fil.add_argument("market", help="Market code (e.g. us).")
    p_fil.add_argument("code", help="Ticker symbol.")
    p_fil.add_argument("--forms", default=None, help="Comma-separated form filter (e.g. 10-K,10-Q,8-K).")
    p_fil.add_argument("--limit", type=int, default=10, help="Maximum filings to return.")
    p_fil.set_defaults(func=_cmd_filings)

    # news
    p_news = subparsers.add_parser("news", parents=[common], help="Fetch recent company news headlines.")
    p_news.add_argument("market", help="Market code: us, cn, hk.")
    p_news.add_argument("code", help="Ticker symbol.")
    p_news.add_argument("--limit", type=int, default=10, help="Maximum news items.")
    p_news.set_defaults(func=_cmd_news)

    # indicator
    p_ind = subparsers.add_parser("indicator", parents=[common], help="Compute technical indicators.")
    p_ind.add_argument(
        "kind",
        choices=["ma", "rsi", "boll", "rv", "vol_ratio", "drawdown"],
        help="Indicator type.",
    )
    p_ind.add_argument("market", help="Market code: us, cn, hk.")
    p_ind.add_argument("code", help="Ticker symbol.")
    p_ind.add_argument("--n", type=int, default=20, help="Lookback window size.")
    p_ind.add_argument("--start", default=None, help="Start date.")
    p_ind.add_argument("--end", default=None, help="End date.")
    p_ind.add_argument("--limit", type=int, default=10, help="Return latest N rows (0 = all).")
    p_ind.set_defaults(func=_cmd_indicator)

    # report
    p_rep = subparsers.add_parser("report", parents=[common], help="Generate a Markdown or HTML analysis report.")
    p_rep.add_argument("market", help="Market code: us, cn, hk.")
    p_rep.add_argument("code", help="Ticker symbol.")
    p_rep.add_argument("--start", default=None, help="Start date.")
    p_rep.add_argument("--end", default=None, help="End date.")
    p_rep.add_argument("--lang", choices=["en", "cn"], default="en", help="Report language.")
    p_rep.add_argument("--format", choices=["markdown", "html"], default="markdown", help="Output format.")
    p_rep.add_argument("--chart", default="auto", help="Chart backend: auto, svg, matplotlib, plotly.")
    p_rep.add_argument("--llm", default=None, help="Optional LLM provider for AI commentary.")
    p_rep.add_argument("--output-dir", default=None, help="Directory to save generated report file.")
    p_rep.set_defaults(func=_cmd_report)

    # skill
    p_skill = subparsers.add_parser("skill", parents=[common], help="Manage the cross-agent Yquoter SKILL.md package.")
    skill_sub = p_skill.add_subparsers(dest="skill_action", required=True)

    p_sk_path = skill_sub.add_parser("path", parents=[common], help="Show bundled skill directory path.")
    p_sk_path.set_defaults(func=_cmd_skill)

    p_sk_check = skill_sub.add_parser("check", parents=[common], help="Verify bundled skill and local installations.")
    p_sk_check.set_defaults(func=_cmd_skill)

    p_sk_install = skill_sub.add_parser(
        "install", parents=[common], help="Install Yquoter skill into Claude Code / Codex / .agents."
    )
    p_sk_install.add_argument(
        "--target",
        choices=["agents", "claude", "codex", "all"],
        default="agents",
        help="Target agent ecosystem (default: agents -> ~/.agents/skills/yquoter).",
    )
    p_sk_install.add_argument(
        "--scope",
        choices=["user", "project"],
        default="user",
        help="Install globally for user or locally in current project.",
    )
    p_sk_install.add_argument("--dest", default=None, help="Explicit custom destination directory.")
    p_sk_install.add_argument("--force", action="store_true", help="Overwrite an existing installation.")
    p_sk_install.set_defaults(func=_cmd_skill)

    p_sk_uninstall = skill_sub.add_parser("uninstall", parents=[common], help="Remove an installed Yquoter skill.")
    p_sk_uninstall.add_argument(
        "--target",
        choices=["agents", "claude", "codex", "all"],
        default="agents",
        help="Target agent ecosystem to remove from.",
    )
    p_sk_uninstall.add_argument("--scope", choices=["user", "project"], default="user")
    p_sk_uninstall.add_argument("--dest", default=None, help="Explicit custom destination directory.")
    p_sk_uninstall.set_defaults(func=_cmd_skill)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entry point returning a POSIX process exit code."""
    setup_logging(level=logging.WARNING)
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    wants_json = "--json" in raw_argv
    parser = build_parser()
    try:
        args = parser.parse_args(raw_argv)
    except _CliArgumentError as exc:
        if wants_json:
            print(json.dumps({"status": "error", "error": f"ArgumentError: {exc}"}, ensure_ascii=False))
        else:
            print(f"yquoter: error: {exc}", file=sys.stderr)
        return 2
    try:
        return args.func(args)
    except Exception as exc:
        return _emit_error(exc, as_json=bool(getattr(args, "json", False)))


if __name__ == "__main__":
    raise SystemExit(main())

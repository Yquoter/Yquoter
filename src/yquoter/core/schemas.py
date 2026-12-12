# yquoter/core/schemas.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Standardized DataFrame schemas, provenance tagging, and OHLCV enrichment.

Every data source plugin returns DataFrames adhering to these column contracts
so downstream analytics, reporting, MCP tools, and future quant engines remain
completely decoupled from vendor-specific field names.
"""

from datetime import datetime, timezone
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

# Canonical column definitions per data type.
HISTORY_BASIC_COLUMNS: List[str] = [
    "date",
    "open",
    "high",
    "low",
    "close",
    "vol",
    "amount",
]

HISTORY_FULL_COLUMNS: List[str] = [
    "date",
    "open",
    "high",
    "low",
    "close",
    "vol",
    "amount",
    "change%",
    "turnover%",
    "change",
    "amplitude%",
]

SEARCH_COLUMNS: List[str] = [
    "market",
    "code",
    "name",
    "exchange",
    "asset_type",
]

FILINGS_COLUMNS: List[str] = [
    "filing_date",
    "report_date",
    "form_type",
    "accession_number",
    "title",
    "url",
]

NEWS_COLUMNS: List[str] = [
    "published_at",
    "title",
    "source",
    "url",
    "summary",
]

# All valid capability identifiers for DataSource.supported_types.
VALID_DATA_TYPES = frozenset({
    "history",
    "realtime",
    "profile",
    "factors",
    "financials",
    "filings",
    "news",
    "search",
})


def attach_provenance(
    df: pd.DataFrame,
    *,
    source: str,
    market: Optional[str] = None,
    data_type: Optional[str] = None,
    extra: Optional[Dict[str, str]] = None,
) -> pd.DataFrame:
    """Attach lightweight data-lineage metadata onto ``df.attrs``.

    Args:
        df: Result DataFrame returned by a data source.
        source: Name of the data source that produced *df*.
        market: Market identifier (e.g., ``"us"``, ``"cn"``).
        data_type: Logical data category (e.g., ``"history"``, ``"filings"``).
        extra: Optional additional key-value metadata.

    Returns:
        The same DataFrame with populated ``attrs``.
    """
    df.attrs["source"] = source
    if market is not None:
        df.attrs["market"] = market
    if data_type is not None:
        df.attrs["data_type"] = data_type
    df.attrs["fetched_at"] = datetime.now(timezone.utc).isoformat()
    if extra:
        df.attrs.update(extra)
    return df


def ensure_full_ohlcv_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Derive missing extended OHLCV columns from core price/volume columns.

    Data sources such as Alpaca and Yahoo Finance provide core OHLCV bars
    without precomputed ``amount``, ``change``, ``change%``, ``amplitude%``,
    or ``turnover%`` columns. Computing deterministic derived metrics ensures
    ``fields="full"`` and technical indicators work uniformly across sources.

    Args:
        df: DataFrame containing at least ``date``, ``open``, ``high``,
            ``low``, ``close``, and ``vol``.

    Returns:
        Copy of *df* containing all :data:`HISTORY_FULL_COLUMNS`.
    """
    if df is None or df.empty:
        return pd.DataFrame(columns=HISTORY_FULL_COLUMNS)

    out = df.copy()
    for col in ("open", "high", "low", "close", "vol"):
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")

    if "amount" not in out.columns:
        out["amount"] = (out["close"] * out["vol"]).round(2)
    else:
        out["amount"] = pd.to_numeric(out["amount"], errors="coerce")

    prev_close = out["close"].shift(1)
    if "change" not in out.columns:
        out["change"] = (out["close"] - prev_close).round(4)
    if "change%" not in out.columns:
        out["change%"] = np.where(
            prev_close.notna() & (prev_close != 0),
            ((out["close"] - prev_close) / prev_close * 100.0).round(2),
            np.nan,
        )
    if "amplitude%" not in out.columns:
        denom = prev_close.where(prev_close.notna() & (prev_close != 0), out["open"])
        out["amplitude%"] = np.where(
            denom.notna() & (denom != 0),
            ((out["high"] - out["low"]) / denom * 100.0).round(2),
            np.nan,
        )
    if "turnover%" not in out.columns:
        out["turnover%"] = np.nan

    return out


def normalize_columns(df: pd.DataFrame, expected_columns: List[str]) -> pd.DataFrame:
    """Ensure *df* contains at least *expected_columns* in canonical leading order."""
    if df is None or df.empty:
        return pd.DataFrame(columns=expected_columns)
    out = df.copy()
    for col in expected_columns:
        if col not in out.columns:
            out[col] = ""
    extra = [c for c in out.columns if c not in expected_columns]
    return out[expected_columns + extra]

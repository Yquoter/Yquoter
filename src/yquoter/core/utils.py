# yquoter/core/utils.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Pure helper utilities for validation, stock codes, dates, and file loading."""

from datetime import datetime
import os
import re
import sys
from typing import List

import pandas as pd

from yquoter.core.config import (
    HISTORY_STANDARD_FIELDS_BASIC,
    HISTORY_STANDARD_FIELDS_FULL,
)
from yquoter.core.exceptions import CodeFormatError, DataFormatError, DateFormatError
from yquoter.core.logger import get_logger

logger = get_logger(__name__)


def _validate_dataframe(df: pd.DataFrame, fields: str) -> pd.DataFrame:
    """Validate DataFrame structure against required standard history columns.

    Args:
        df: DataFrame to validate.
        fields: Validation mode, either ``"basic"`` or ``"full"``.

    Returns:
        DataFrame restricted to the required standard columns.

    Raises:
        DataFormatError: If the DataFrame is empty or missing required columns.
    """
    if df is None or df.empty:
        raise DataFormatError(
            "Data source returned empty data or parsing failed; validation cannot proceed."
        )

    if fields == "full":
        required_columns = HISTORY_STANDARD_FIELDS_FULL
    elif fields == "basic":
        required_columns = HISTORY_STANDARD_FIELDS_BASIC
    else:
        raise DataFormatError(f"Unsupported fields scope: '{fields}'. Expected 'basic' or 'full'.")

    missing = [col for col in required_columns if col not in df.columns]
    if missing:
        logger.error("Missing required columns: %s", missing)
        raise DataFormatError(
            f"Data source returned invalid format: Missing columns {missing}; "
            f"required columns are {required_columns}"
        )

    return df[required_columns]


def normalize_code(code: str) -> str:
    """Strip surrounding whitespace and convert a stock code to uppercase."""
    return code.strip().upper()


def has_market_suffix(code: str) -> bool:
    """Return True if *code* already carries an exchange suffix such as ``.SH``."""
    return bool(re.match(r"^[\w\d]+\.([A-Z]{2,3})$", code))


def convert_code_to_tushare(code: str, market: str) -> str:
    """Convert a stock code to TuShare's suffixed format (e.g., ``600000.SH``).

    Args:
        code: Original stock ticker symbol.
        market: Market identifier (``"cn"``, ``"hk"``, or ``"us"``).

    Returns:
        TuShare-formatted symbol.

    Raises:
        CodeFormatError: If the code format or market is unsupported.
    """
    market_norm = market.strip().lower()
    code_norm = normalize_code(code)
    if has_market_suffix(code_norm):
        return code_norm

    if market_norm == "cn":
        if code_norm.startswith("6"):
            return f"{code_norm}.SH"
        if code_norm.startswith(("0", "3")):
            return f"{code_norm}.SZ"
        if code_norm.startswith(("4", "8", "9")):
            return f"{code_norm}.BJ"
        raise CodeFormatError(f"Unrecognized A-share code format: {code_norm}")

    if market_norm == "hk":
        return f"{code_norm.zfill(5)}.HK"

    if market_norm == "us":
        return f"{code_norm}.US"

    raise CodeFormatError(f"Unknown market type: {market}")


def parse_date_str(date_str: str, fmt_out: str = "%Y%m%d") -> str:
    """Parse common date strings and reformat into ``fmt_out``.

    Supported inputs: ``YYYY-MM-DD``, ``YYYY/MM/DD``, ``YYYYMMDD``,
    and ``YYYY-MM-DD HH:MM:SS``.

    Args:
        date_str: Raw date string.
        fmt_out: Desired output format. Defaults to ``"%Y%m%d"``.

    Returns:
        Reformatted date string.

    Raises:
        DateFormatError: If *date_str* matches none of the supported formats.
    """
    cleaned = date_str.strip()
    fmts_in = ("%Y-%m-%d", "%Y/%m/%d", "%Y%m%d", "%Y-%m-%d %H:%M:%S")
    for fmt in fmts_in:
        try:
            return datetime.strptime(cleaned, fmt).strftime(fmt_out)
        except ValueError:
            continue
    logger.error("Unrecognized date format: %s", date_str)
    raise DateFormatError(f"Unrecognized date format: {date_str}")


def load_file_to_df(path: str, **kwargs) -> pd.DataFrame:
    """Load a tabular stock history file into a validated DataFrame.

    Supports ``.csv``, ``.xls``, ``.xlsx``, ``.json``, and ``.parquet``.

    Args:
        path: Path to the data file.
        **kwargs: Forwarded to the underlying pandas reader.

    Returns:
        Validated DataFrame with parsed datetime ``date`` column.

    Raises:
        FileNotFoundError: If *path* does not exist.
        ValueError: If the file extension is unsupported.
    """
    if not os.path.exists(path):
        logger.error("File not found: %s", path)
        raise FileNotFoundError(f"File not found: {path}")

    ext = os.path.splitext(path)[-1].lower()
    if ext == ".csv":
        df = pd.read_csv(path, **kwargs)
    elif ext in (".xls", ".xlsx"):
        df = pd.read_excel(path, **kwargs)
    elif ext == ".json":
        df = pd.read_json(path, **kwargs)
    elif ext == ".parquet":
        df = pd.read_parquet(path, **kwargs)
    else:
        raise ValueError(f"Unsupported file format: {ext}")

    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df = df.dropna(subset=["date"]).reset_index(drop=True)

    return _validate_dataframe(df, fields="full")


def filter_fields(df: pd.DataFrame, fields: List[str]) -> pd.DataFrame:
    """Filter a DataFrame to retain only existing requested columns."""
    if not fields:
        return df
    available = [col for col in fields if col in df.columns]
    missing = [col for col in fields if col not in df.columns]
    if missing:
        logger.debug("Requested fields missing from DataFrame: %s", missing)
    return df[available]


def _is_interactive_session() -> bool:
    """Return True if attached to an interactive TTY outside CI."""
    return sys.stdin.isatty() and not os.environ.get("CI")

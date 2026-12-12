# yquoter/sources/yfinance.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Optional Yahoo Finance (``yfinance``) multi-market data source plugin.

Provides zero-key coverage across US, HK, and CN markets for historical OHLCV,
real-time quotes, company profiles, valuation factors, financial statements,
and stock news. Install via ``pip install yquoter[yfinance]``.
"""

from datetime import datetime, timedelta, timezone
import importlib.util
from typing import Any, Dict, List, Optional, Union

import pandas as pd

from yquoter.core.exceptions import DataSourceError
from yquoter.core.logger import get_logger
from yquoter.core.schemas import NEWS_COLUMNS, ensure_full_ohlcv_columns
from yquoter.sources.base import DataSource

logger = get_logger(__name__)

_KLT_TO_YF_INTERVAL: Dict[int, str] = {
    101: "1d",
    102: "1wk",
    103: "1mo",
}


def to_yahoo_symbol(market: str, code: str) -> str:
    """Convert Yquoter ``(market, code)`` to Yahoo Finance ticker format.

    Examples:
        - ``("us", "AAPL")`` -> ``"AAPL"``
        - ``("us", "NYSE:JPM")`` -> ``"JPM"``
        - ``("us", "BRK.B")`` -> ``"BRK-B"``
        - ``("hk", "00700")`` -> ``"0700.HK"``
        - ``("cn", "600519")`` -> ``"600519.SS"``
        - ``("cn", "000001")`` -> ``"000001.SZ"``
    """
    m = market.strip().lower()
    raw = code.strip().upper()
    if ":" in raw:
        raw = raw.split(":", 1)[1]
    if "." in raw and raw.split(".", 1)[0] in ("105", "106", "107"):
        raw = raw.split(".", 1)[1]

    if m == "us":
        return raw.replace(".", "-")

    if m == "hk":
        digits = raw.replace(".HK", "").lstrip("0")
        padded = digits.zfill(4) if digits else "0000"
        return f"{padded}.HK"

    if m == "cn":
        if raw.endswith((".SS", ".SZ")):
            return raw
        if raw.endswith(".SH"):
            return f"{raw[:-3]}.SS"
        if raw.startswith(("6", "9")):
            return f"{raw}.SS"
        return f"{raw}.SZ"

    return raw


def _format_iso_date(date_str: str) -> str:
    clean = date_str.replace("-", "").strip()
    if len(clean) == 8 and clean.isdigit():
        return f"{clean[:4]}-{clean[4:6]}-{clean[6:8]}"
    return date_str


def _parse_yf_history(raw_df: pd.DataFrame) -> pd.DataFrame:
    """Normalize a yfinance ``history()`` DataFrame to Yquoter full OHLCV schema."""
    if raw_df is None or raw_df.empty:
        return pd.DataFrame()
    df = raw_df.copy()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [col[0] for col in df.columns]
    df = df.reset_index()

    date_col = "Date" if "Date" in df.columns else ("Datetime" if "Datetime" in df.columns else df.columns[0])
    df["date"] = pd.to_datetime(df[date_col]).dt.strftime("%Y-%m-%d")

    renamed = pd.DataFrame({
        "date": df["date"],
        "open": df.get("Open"),
        "high": df.get("High"),
        "low": df.get("Low"),
        "close": df.get("Close"),
        "vol": df.get("Volume", 0),
    })
    return ensure_full_ohlcv_columns(renamed)


def _parse_yf_news(raw_items: Any, limit: int = 20) -> pd.DataFrame:
    """Normalize yfinance ``ticker.news`` items across v0.2.x legacy & nested formats."""
    if not isinstance(raw_items, list) or not raw_items:
        return pd.DataFrame(columns=NEWS_COLUMNS)

    rows: List[Dict[str, str]] = []
    for item in raw_items[:limit]:
        if not isinstance(item, dict):
            continue
        # yfinance >= 0.2.50 nests fields under item["content"].
        content = item.get("content") if isinstance(item.get("content"), dict) else item
        title = str(content.get("title", "")).strip()
        if not title:
            continue

        pub_raw = content.get("pubDate") or content.get("providerPublishTime") or ""
        if isinstance(pub_raw, (int, float)):
            published_at = datetime.fromtimestamp(pub_raw, tz=timezone.utc).isoformat()
        else:
            published_at = str(pub_raw)

        provider = content.get("provider")
        if isinstance(provider, dict):
            source_name = str(provider.get("displayName", ""))
        else:
            source_name = str(content.get("publisher", ""))

        canon_url = content.get("canonicalUrl")
        if isinstance(canon_url, dict):
            url = str(canon_url.get("url", ""))
        else:
            url = str(content.get("link") or content.get("url") or "")

        summary = str(content.get("summary") or content.get("description") or "").strip()
        rows.append({
            "published_at": published_at,
            "title": title,
            "source": source_name,
            "url": url,
            "summary": summary,
        })

    return pd.DataFrame(rows, columns=NEWS_COLUMNS) if rows else pd.DataFrame(columns=NEWS_COLUMNS)


class YFinanceDataSource(DataSource):
    """Multi-market DataSource plugin backed by the optional ``yfinance`` library."""

    name = "yfinance"
    supported_types = {"history", "realtime", "profile", "factors", "financials", "news"}
    supported_markets = {"cn", "hk", "us"}
    supports_batch_realtime = False

    @property
    def initialization_hint(self) -> str:
        return "Install optional dependency with: pip install yquoter[yfinance]"

    def is_available(self) -> bool:
        return importlib.util.find_spec("yfinance") is not None

    def _import_yf(self):
        try:
            import yfinance as yf
            return yf
        except ImportError as exc:
            raise DataSourceError(
                f"yfinance is not installed. {self.initialization_hint}"
            ) from exc

    def get_history(
        self,
        market: str,
        code: str,
        start: str,
        end: str,
        klt: int = 101,
        fqt: int = 1,
        fields: str = "basic",
        **kwargs,
    ) -> pd.DataFrame:
        yf = self._import_yf()
        symbol = to_yahoo_symbol(market, code)
        interval = _KLT_TO_YF_INTERVAL.get(klt, "1d")

        # yfinance treats end date as exclusive; add 1 day so caller's end date is inclusive.
        start_iso = _format_iso_date(start)
        end_iso = _format_iso_date(end)
        try:
            end_exclusive = (datetime.strptime(end_iso, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
        except ValueError:
            end_exclusive = end_iso

        ticker = yf.Ticker(symbol)
        raw = ticker.history(
            start=start_iso,
            end=end_exclusive,
            interval=interval,
            auto_adjust=(fqt == 1),
        )
        return _parse_yf_history(raw)

    def get_realtime(
        self,
        market: str,
        code: Union[str, List[str]],
        fields: Optional[Union[str, List[str]]] = None,
        **kwargs,
    ) -> pd.DataFrame:
        yf = self._import_yf()
        single = code[0] if isinstance(code, list) else code
        symbol = to_yahoo_symbol(market, single)
        ticker = yf.Ticker(symbol)
        fast = getattr(ticker, "fast_info", None)
        info = ticker.info or {}

        latest = (
            getattr(fast, "last_price", None)
            if fast is not None
            else None
        ) or info.get("currentPrice") or info.get("regularMarketPrice")
        pre_close = (
            getattr(fast, "previous_close", None)
            if fast is not None
            else None
        ) or info.get("previousClose")
        open_p = (getattr(fast, "open", None) if fast is not None else None) or info.get("open")
        high_p = (getattr(fast, "day_high", None) if fast is not None else None) or info.get("dayHigh")
        low_p = (getattr(fast, "day_low", None) if fast is not None else None) or info.get("dayLow")
        vol = (getattr(fast, "last_volume", None) if fast is not None else None) or info.get("volume", 0)

        if latest is None and open_p is None:
            return pd.DataFrame()

        change = round(float(latest) - float(pre_close), 4) if (latest is not None and pre_close) else None
        change_pct = round(change / float(pre_close) * 100.0, 2) if (change is not None and pre_close) else None

        df = pd.DataFrame([{
            "code": single,
            "name": info.get("shortName") or info.get("longName") or single,
            "datetime": datetime.now().strftime("%Y%m%d %H:%M"),
            "latest": latest,
            "close": latest,
            "pre_close": pre_close,
            "open": open_p,
            "high": high_p,
            "low": low_p,
            "vol": vol,
            "amount": round(float(latest) * float(vol), 2) if (latest and vol) else 0.0,
            "change": change,
            "change%": change_pct,
            "pe": info.get("trailingPE"),
            "pb": info.get("priceToBook"),
            "total_mv": info.get("marketCap"),
        }])
        if fields:
            req = [fields] if isinstance(fields, str) else list(fields)
            avail = [c for c in req if c in df.columns]
            if avail:
                return df[avail]
        return df

    def get_profile(self, market: str, code: str, **kwargs) -> pd.DataFrame:
        yf = self._import_yf()
        info = yf.Ticker(to_yahoo_symbol(market, code)).info or {}
        if not info:
            return pd.DataFrame()
        return pd.DataFrame([{
            "CODE": code,
            "NAME": info.get("longName") or info.get("shortName") or code,
            "INDUSTRY": info.get("industry") or info.get("sector") or "",
            "MAIN_BUSINESS": info.get("longBusinessSummary") or "",
            "LISTING_DATE": "",
            "SECTOR": info.get("sector") or "",
            "COUNTRY": info.get("country") or "",
            "CURRENCY": info.get("currency") or "",
        }])

    def get_factors(self, market: str, code: str, trade_date: str, **kwargs) -> pd.DataFrame:
        yf = self._import_yf()
        info = yf.Ticker(to_yahoo_symbol(market, code)).info or {}
        if not info:
            return pd.DataFrame()
        return pd.DataFrame([{
            "TRADE_DATE": trade_date,
            "SECURITY_CODE": code,
            "PE_TTM": info.get("trailingPE"),
            "PE_FWD": info.get("forwardPE"),
            "PB_MRQ": info.get("priceToBook"),
            "PS_TTM": info.get("priceToSalesTrailing12Months"),
            "PEG_CAR": info.get("pegRatio"),
            "MARKET_CAP": info.get("marketCap"),
            "DIVIDEND_YIELD": info.get("dividendYield"),
            "BETA": info.get("beta"),
        }])

    def get_financials(
        self,
        market: str,
        code: str,
        end_day: str = "",
        report_type: str = "CWBB",
        limit: int = 12,
        **kwargs,
    ) -> pd.DataFrame:
        yf = self._import_yf()
        ticker = yf.Ticker(to_yahoo_symbol(market, code))
        rt = report_type.upper()
        if rt == "ZCFZB":
            raw = ticker.balance_sheet
        elif rt == "XJLLB":
            raw = ticker.cashflow
        else:
            raw = ticker.income_stmt

        if raw is None or raw.empty:
            return pd.DataFrame()

        # yfinance tables have metrics as rows and period timestamps as columns.
        transposed = raw.transpose().reset_index()
        transposed.rename(columns={transposed.columns[0]: "report_date"}, inplace=True)
        transposed["report_date"] = pd.to_datetime(transposed["report_date"]).dt.strftime("%Y-%m-%d")
        transposed.insert(1, "code", code)
        transposed = transposed.sort_values("report_date", ascending=False).head(limit).reset_index(drop=True)
        return transposed

    def get_news(self, market: str, code: str, limit: int = 20, **kwargs) -> pd.DataFrame:
        yf = self._import_yf()
        ticker = yf.Ticker(to_yahoo_symbol(market, code))
        return _parse_yf_news(getattr(ticker, "news", []), limit=limit)

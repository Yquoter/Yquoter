# yquoter/sources/alpaca.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Official Alpaca Market Data v2 plugin for US equities (zero extra dependencies).

Requires free or paid Alpaca API credentials via environment variables or ``.env``:
``ALPACA_API_KEY`` (or ``APCA_API_KEY_ID``) and ``ALPACA_SECRET_KEY``
(or ``APCA_API_SECRET_KEY``). Defaults to the free ``iex`` data feed; override
via ``ALPACA_DATA_FEED=sip`` for paid subscriptions.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional, Union
from urllib.parse import urlencode

import pandas as pd

from yquoter.core.config import get_env_setting
from yquoter.core.exceptions import ConfigError
from yquoter.core.logger import get_logger
from yquoter.core.runtime import (
    TokenBucketRateLimiter,
    ensure_event_loop,
    retry_async_get,
    run_async,
)
from yquoter.core.schemas import ensure_full_ohlcv_columns
from yquoter.sources.base import DataSource

logger = get_logger(__name__)

_DEFAULT_DATA_BASE = "https://data.alpaca.markets"
# Free Alpaca market data tier allows 200 req/min (~3.3 req/s).
_ALPACA_RATE_LIMITER = TokenBucketRateLimiter(rate_per_second=3.0, capacity=5.0)

_KLT_TO_TIMEFRAME: Dict[int, str] = {
    101: "1Day",
    102: "1Week",
    103: "1Month",
}

_FQT_TO_ADJUSTMENT: Dict[int, str] = {
    0: "raw",
    1: "all",
    2: "split",
}


def _normalize_alpaca_symbol(code: str) -> str:
    """Normalize a US symbol for Alpaca (e.g., strip ``NYSE:`` prefix)."""
    sym = code.strip().upper()
    if ":" in sym:
        sym = sym.split(":", 1)[1]
    if "." in sym and sym.split(".", 1)[0] in ("105", "106", "107"):
        sym = sym.split(".", 1)[1]
    return sym


def _format_iso_date(date_str: str) -> str:
    clean = date_str.replace("-", "").strip()
    if len(clean) == 8 and clean.isdigit():
        return f"{clean[:4]}-{clean[4:6]}-{clean[6:8]}"
    return date_str


def _get_alpaca_credentials() -> tuple[Optional[str], Optional[str]]:
    key = get_env_setting("ALPACA_API_KEY") or get_env_setting("APCA_API_KEY_ID")
    secret = get_env_setting("ALPACA_SECRET_KEY") or get_env_setting("APCA_API_SECRET_KEY")
    return key, secret


def _parse_alpaca_bars(bars: List[Dict[str, Any]]) -> pd.DataFrame:
    """Convert raw Alpaca v2 bar objects into standardized OHLCV DataFrame."""
    if not bars:
        return pd.DataFrame()
    rows = []
    for bar in bars:
        if not isinstance(bar, dict):
            continue
        ts = str(bar.get("t", ""))[:10]
        close = float(bar.get("c", 0.0))
        vol = float(bar.get("v", 0.0))
        vwap = bar.get("vw")
        amount = round(float(vwap) * vol, 2) if vwap is not None else round(close * vol, 2)
        rows.append({
            "date": ts,
            "open": float(bar.get("o", 0.0)),
            "high": float(bar.get("h", 0.0)),
            "low": float(bar.get("l", 0.0)),
            "close": close,
            "vol": vol,
            "amount": amount,
        })
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows).sort_values("date").reset_index(drop=True)
    return ensure_full_ohlcv_columns(df)


def _parse_alpaca_snapshots(payload: Dict[str, Any], requested_symbols: List[str]) -> pd.DataFrame:
    """Convert Alpaca v2 multi-symbol snapshots payload into standardized quotes."""
    if not isinstance(payload, dict):
        return pd.DataFrame()

    # Single-symbol endpoint returns snapshot dict directly; multi-symbol returns {sym: snap}.
    if len(requested_symbols) == 1 and "latestTrade" in payload:
        snapshots = {requested_symbols[0]: payload}
    else:
        snapshots = payload

    rows = []
    now_str = datetime.now().strftime("%Y%m%d %H:%M")
    for sym in requested_symbols:
        snap = snapshots.get(sym)
        if not isinstance(snap, dict):
            continue
        latest_trade = snap.get("latestTrade") or {}
        daily_bar = snap.get("dailyBar") or {}
        prev_bar = snap.get("prevDailyBar") or {}

        latest = latest_trade.get("p") or daily_bar.get("c")
        prev_close = prev_bar.get("c")
        open_p = daily_bar.get("o")
        high_p = daily_bar.get("h")
        low_p = daily_bar.get("l")
        vol = daily_bar.get("v", 0)
        vwap = daily_bar.get("vw")
        amount = round(float(vwap) * float(vol), 2) if (vwap and vol) else (
            round(float(latest) * float(vol), 2) if (latest and vol) else 0.0
        )

        change = round(float(latest) - float(prev_close), 4) if (latest is not None and prev_close) else None
        change_pct = round(change / float(prev_close) * 100.0, 2) if (change is not None and prev_close) else None

        rows.append({
            "code": sym,
            "name": sym,
            "datetime": str(latest_trade.get("t", now_str))[:19],
            "latest": latest,
            "close": latest,
            "pre_close": prev_close,
            "open": open_p,
            "high": high_p,
            "low": low_p,
            "vol": vol,
            "amount": amount,
            "change": change,
            "change%": change_pct,
        })

    return pd.DataFrame(rows)


class AlpacaDataSource(DataSource):
    """Official Alpaca Market Data v2 plugin for US stock bars and snapshots."""

    name = "alpaca"
    supported_types = {"history", "realtime"}
    supported_markets = {"us"}
    supports_batch_realtime = True

    @property
    def initialization_hint(self) -> str:
        return (
            "Set ALPACA_API_KEY and ALPACA_SECRET_KEY environment variables "
            "(or in .env) to enable Alpaca US market data."
        )

    def is_available(self) -> bool:
        key, secret = _get_alpaca_credentials()
        return bool(key and secret)

    def _build_headers(self) -> Dict[str, str]:
        key, secret = _get_alpaca_credentials()
        if not key or not secret:
            raise ConfigError(self.initialization_hint)
        return {
            "APCA-API-KEY-ID": key,
            "APCA-API-SECRET-KEY": secret,
            "Accept": "application/json",
        }

    def _data_base(self) -> str:
        return (get_env_setting("ALPACA_DATA_BASE", _DEFAULT_DATA_BASE) or _DEFAULT_DATA_BASE).rstrip("/")

    def _data_feed(self) -> str:
        return get_env_setting("ALPACA_DATA_FEED", "iex") or "iex"

    async def get_history_async(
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
        if market.lower() != "us":
            return pd.DataFrame()

        headers = self._build_headers()
        symbol = _normalize_alpaca_symbol(code)
        timeframe = _KLT_TO_TIMEFRAME.get(klt, "1Day")
        adjustment = _FQT_TO_ADJUSTMENT.get(fqt, "all")
        base_url = f"{self._data_base()}/v2/stocks/{symbol}/bars"

        _, client, _ = ensure_event_loop()
        all_bars: List[Dict[str, Any]] = []
        page_token: Optional[str] = None

        while True:
            params: Dict[str, Any] = {
                "timeframe": timeframe,
                "start": _format_iso_date(start),
                "end": _format_iso_date(end),
                "adjustment": adjustment,
                "feed": self._data_feed(),
                "limit": 10000,
            }
            if page_token:
                params["page_token"] = page_token
            url = f"{base_url}?{urlencode(params)}"
            resp = await retry_async_get(
                client,
                url,
                headers=headers,
                max_retries=3,
                base_delay=0.5,
                rate_limiter=_ALPACA_RATE_LIMITER,
            )
            resp.raise_for_status()
            data = resp.json()
            bars = data.get("bars") or []
            all_bars.extend(bars)
            page_token = data.get("next_page_token")
            if not page_token:
                break

        return _parse_alpaca_bars(all_bars)

    async def get_realtime_async(
        self,
        market: str,
        code: Union[str, List[str]],
        fields: Optional[Union[str, List[str]]] = None,
        **kwargs,
    ) -> pd.DataFrame:
        if market.lower() != "us":
            return pd.DataFrame()

        headers = self._build_headers()
        raw_codes = [code] if isinstance(code, str) else list(code)
        symbols = [_normalize_alpaca_symbol(c) for c in raw_codes if c and c.strip()]
        if not symbols:
            return pd.DataFrame()

        params = urlencode({"symbols": ",".join(symbols), "feed": self._data_feed()})
        url = f"{self._data_base()}/v2/stocks/snapshots?{params}"

        _, client, _ = ensure_event_loop()
        resp = await retry_async_get(
            client,
            url,
            headers=headers,
            max_retries=3,
            base_delay=0.5,
            rate_limiter=_ALPACA_RATE_LIMITER,
        )
        resp.raise_for_status()
        df = _parse_alpaca_snapshots(resp.json(), symbols)
        if fields and not df.empty:
            req = [fields] if isinstance(fields, str) else list(fields)
            avail = [c for c in req if c in df.columns]
            if avail:
                return df[avail]
        return df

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
        return run_async(
            self.get_history_async(market, code, start, end, klt=klt, fqt=fqt, fields=fields, **kwargs)
        )

    def get_realtime(
        self,
        market: str,
        code: Union[str, List[str]],
        fields: Optional[Union[str, List[str]]] = None,
        **kwargs,
    ) -> pd.DataFrame:
        return run_async(self.get_realtime_async(market, code, fields=fields, **kwargs))

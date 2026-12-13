# yquoter/sources/sec_edgar.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Official US SEC EDGAR data source plugin (zero extra dependencies).

Fetches authoritative US public company symbol tables, company profiles,
regulatory filings (10-K / 10-Q / 8-K / Form 4), and XBRL structured financial
statements directly from ``sec.gov`` / ``data.sec.gov``.

Complies with SEC EDGAR fair access policies via a descriptive ``User-Agent``
header (configurable via ``SEC_EDGAR_USER_AGENT``) and a token-bucket ceiling
below SEC's 10 requests/second limit.
"""

import json
import os
import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pandas as pd

from yquoter.core.config import get_cache_root, get_env_setting
from yquoter.core.exceptions import DataFetchError
from yquoter.core.logger import get_logger
from yquoter.core.runtime import (
    TokenBucketRateLimiter,
    ensure_event_loop,
    retry_async_get,
    run_async,
)
from yquoter.core.schemas import FILINGS_COLUMNS, SEARCH_COLUMNS
from yquoter.sources.base import DataSource

logger = get_logger(__name__)

_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
_COMPANY_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
_ARCHIVES_BASE = "https://www.sec.gov/Archives/edgar/data"

_DEFAULT_USER_AGENT = "Yquoter/0.5 (yodeeshi@gmail.com)"
_TICKERS_DISK_TTL_SECONDS = 7 * 86400
_TICKERS_MEM_TTL_SECONDS = 86400

# SEC enforces a strict 10 req/s ceiling; stay safely below at 8 req/s.
_SEC_RATE_LIMITER = TokenBucketRateLimiter(rate_per_second=8.0, capacity=4.0)

# In-memory cache of SEC ticker rows: list of {"cik": str, "ticker": str, "title": str}.
_tickers_lock = threading.Lock()
_tickers_cache: Optional[Tuple[float, List[Dict[str, str]]]] = None

# XBRL concept fallback lists per standardized financial metric.
_INCOME_TAGS: Dict[str, List[str]] = {
    "revenue": [
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
        "SalesRevenueGoodsNet",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
    ],
    "operating_income": ["OperatingIncomeLoss"],
    "net_income": ["NetIncomeLoss", "ProfitLoss"],
    "eps_basic": ["EarningsPerShareBasic"],
    "eps_diluted": ["EarningsPerShareDiluted"],
}

_BALANCE_TAGS: Dict[str, List[str]] = {
    "total_assets": ["Assets"],
    "total_liabilities": ["Liabilities", "LiabilitiesCurrent"],
    "stockholders_equity": [
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    ],
    "cash_and_equivalents": [
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsAndShortTermInvestments",
    ],
}

_CASHFLOW_TAGS: Dict[str, List[str]] = {
    "operating_cash_flow": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": [
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
    ],
}

_REPORT_TAG_GROUPS: Dict[str, Dict[str, List[str]]] = {
    "LRB": _INCOME_TAGS,
    "ZCFZB": _BALANCE_TAGS,
    "XJLLB": _CASHFLOW_TAGS,
    "CWBB": {**_INCOME_TAGS, **_BALANCE_TAGS, **_CASHFLOW_TAGS},
    "YJBB": {**_INCOME_TAGS, **_BALANCE_TAGS, **_CASHFLOW_TAGS},
}


def _get_sec_headers() -> Dict[str, str]:
    ua = get_env_setting("SEC_EDGAR_USER_AGENT", _DEFAULT_USER_AGENT) or _DEFAULT_USER_AGENT
    return {
        "User-Agent": ua,
        "Accept": "application/json",
        "Accept-Encoding": "gzip, deflate",
    }


def _normalize_us_ticker(code: str) -> str:
    """Normalize a US symbol (stripping optional exchange prefix like ``NYSE:``)."""
    cleaned = code.strip().upper()
    if ":" in cleaned:
        cleaned = cleaned.split(":", 1)[1]
    if "." in cleaned and cleaned.split(".", 1)[0] in ("105", "106", "107"):
        cleaned = cleaned.split(".", 1)[1]
    return cleaned


def _parse_company_tickers_payload(payload: Any) -> List[Dict[str, str]]:
    """Parse SEC ``company_tickers.json`` payload into a normalized list."""
    if not isinstance(payload, dict):
        return []
    rows: List[Dict[str, str]] = []
    for item in payload.values():
        if not isinstance(item, dict):
            continue
        ticker = str(item.get("ticker", "")).strip().upper()
        title = str(item.get("title", "")).strip()
        cik_raw = item.get("cik_str")
        if not ticker or cik_raw is None:
            continue
        rows.append({
            "cik": str(int(cik_raw)).zfill(10),
            "ticker": ticker,
            "title": title,
        })
    return rows


def _parse_submissions_profile(payload: Dict[str, Any], code: str) -> pd.DataFrame:
    """Parse SEC submissions JSON into a standardized 1-row profile DataFrame."""
    if not isinstance(payload, dict) or not payload.get("name"):
        return pd.DataFrame()
    cik = str(payload.get("cik", "")).zfill(10)
    exchanges = payload.get("exchanges") or []
    exchange = exchanges[0] if isinstance(exchanges, list) and exchanges else ""
    sic_desc = payload.get("sicDescription", "") or ""
    category = payload.get("category", "") or ""
    desc = f"{sic_desc} ({category})" if (sic_desc and category) else (sic_desc or category)
    return pd.DataFrame([{
        "CODE": _normalize_us_ticker(code),
        "NAME": payload.get("name", ""),
        "INDUSTRY": sic_desc,
        "MAIN_BUSINESS": desc,
        "LISTING_DATE": "",
        "CIK": cik,
        "EXCHANGE": exchange,
        "FISCAL_YEAR_END": payload.get("fiscalYearEnd", "") or "",
    }])


def _parse_submissions_filings(
    payload: Dict[str, Any],
    form_types: Optional[Sequence[str]] = None,
    limit: int = 10,
) -> pd.DataFrame:
    """Parse SEC submissions JSON into a standardized filings DataFrame."""
    if not isinstance(payload, dict):
        return pd.DataFrame(columns=FILINGS_COLUMNS)

    cik_raw = str(payload.get("cik", "")).lstrip("0") or "0"
    recent = payload.get("filings", {}).get("recent", {})
    if not isinstance(recent, dict):
        return pd.DataFrame(columns=FILINGS_COLUMNS)

    forms = recent.get("form", [])
    filing_dates = recent.get("filingDate", [])
    report_dates = recent.get("reportDate", [])
    accessions = recent.get("accessionNumber", [])
    primary_docs = recent.get("primaryDocument", [])
    descriptions = recent.get("primaryDocDescription", [])

    allowed_forms = {f.strip().upper() for f in form_types} if form_types else None
    rows: List[Dict[str, str]] = []
    total = min(len(forms), len(filing_dates), len(accessions))

    for i in range(total):
        form = str(forms[i]).strip().upper()
        if allowed_forms and form not in allowed_forms:
            continue
        accession = str(accessions[i]).strip()
        accession_nodash = accession.replace("-", "")
        primary_doc = str(primary_docs[i]).strip() if i < len(primary_docs) else ""
        url = (
            f"{_ARCHIVES_BASE}/{cik_raw}/{accession_nodash}/{primary_doc}"
            if primary_doc
            else f"{_ARCHIVES_BASE}/{cik_raw}/{accession_nodash}/"
        )
        title = str(descriptions[i]).strip() if i < len(descriptions) and descriptions[i] else form
        rows.append({
            "filing_date": str(filing_dates[i]),
            "report_date": str(report_dates[i]) if i < len(report_dates) and report_dates[i] else "",
            "form_type": form,
            "accession_number": accession,
            "title": title,
            "url": url,
        })
        if len(rows) >= limit:
            break

    return pd.DataFrame(rows, columns=FILINGS_COLUMNS) if rows else pd.DataFrame(columns=FILINGS_COLUMNS)


def _extract_xbrl_series(
    facts_root: Dict[str, Any],
    candidate_tags: List[str],
    allowed_forms: Tuple[str, ...] = ("10-K", "10-Q"),
) -> Dict[Tuple[str, str], Tuple[str, float]]:
    """Extract ``(report_date, form_type) -> (filed_date, val)`` from SEC XBRL facts.

    Iterates through namespaces and *candidate_tags* in priority order, merging
    periods so companies that migrated XBRL tags across fiscal years (e.g.
    between ``RevenueFromContractWithCustomerExcludingAssessedTax`` and
    ``Revenues``) retain complete recent and historical coverage without gaps.
    """
    namespaces = [facts_root.get("us-gaap") or {}, facts_root.get("ifrs-full") or {}]
    merged: Dict[Tuple[str, str], Tuple[str, float]] = {}

    for ns in namespaces:
        if not isinstance(ns, dict):
            continue
        for tag in candidate_tags:
            concept = ns.get(tag)
            if not isinstance(concept, dict):
                continue
            units = concept.get("units") or {}
            # Prefer USD / USD-per-shares units; fall back to first available unit.
            unit_entries = (
                units.get("USD")
                or units.get("USD/shares")
                or next(iter(units.values()), [])
            )
            if not unit_entries:
                continue

            best_by_period: Dict[Tuple[str, str], Tuple[str, float]] = {}
            for entry in unit_entries:
                if not isinstance(entry, dict):
                    continue
                form = str(entry.get("form", "")).upper()
                if form not in allowed_forms:
                    continue
                end_date = str(entry.get("end", ""))[:10]
                filed = str(entry.get("filed", ""))[:10]
                val = entry.get("val")
                if not end_date or val is None:
                    continue
                # For duration items in 10-K, prefer full-year (~330-380d) over single-quarter
                # slices that happen to share the same fiscal year-end date.
                start_date = str(entry.get("start", ""))[:10]
                if form == "10-K" and start_date:
                    try:
                        days = (pd.Timestamp(end_date) - pd.Timestamp(start_date)).days
                        if days < 300:
                            continue
                    except Exception:
                        pass
                key = (end_date, form)
                prev = best_by_period.get(key)
                if prev is None or filed >= prev[0]:
                    best_by_period[key] = (filed, float(val))

            for key, item in best_by_period.items():
                merged.setdefault(key, item)

    return merged


def _parse_company_facts(
    payload: Dict[str, Any],
    code: str,
    report_type: str = "CWBB",
    end_day: str = "",
    limit: int = 12,
) -> pd.DataFrame:
    """Parse SEC XBRL companyfacts JSON into a standardized financial DataFrame."""
    facts = payload.get("facts") if isinstance(payload, dict) else None
    if not isinstance(facts, dict):
        return pd.DataFrame()

    tag_group = _REPORT_TAG_GROUPS.get(report_type.upper(), _REPORT_TAG_GROUPS["CWBB"])
    extracted: Dict[str, Dict[Tuple[str, str], Tuple[str, float]]] = {}
    all_periods: set[Tuple[str, str]] = set()

    for metric_name, tags in tag_group.items():
        series = _extract_xbrl_series(facts, tags)
        if series:
            extracted[metric_name] = series
            all_periods.update(series.keys())

    if not all_periods:
        return pd.DataFrame()

    cutoff_iso = ""
    if end_day:
        clean = end_day.replace("-", "")
        if len(clean) == 8 and clean.isdigit():
            cutoff_iso = f"{clean[:4]}-{clean[4:6]}-{clean[6:8]}"

    sorted_periods = sorted(
        (p for p in all_periods if not cutoff_iso or p[0] <= cutoff_iso),
        key=lambda item: (item[0], item[1]),
        reverse=True,
    )[:limit]

    rows: List[Dict[str, Any]] = []
    ticker = _normalize_us_ticker(code)
    for report_date, form_type in sorted_periods:
        row: Dict[str, Any] = {
            "report_date": report_date,
            "code": ticker,
            "form_type": form_type,
        }
        for metric_name in tag_group:
            val_tuple = extracted.get(metric_name, {}).get((report_date, form_type))
            row[metric_name] = val_tuple[1] if val_tuple is not None else None
        rows.append(row)

    return pd.DataFrame(rows)


def _search_in_tickers(
    tickers: List[Dict[str, str]], query: str, limit: int = 10
) -> pd.DataFrame:
    """Search SEC ticker entries, prioritizing exact ticker and prefix matches."""
    q = query.strip().upper()
    if not q:
        return pd.DataFrame(columns=SEARCH_COLUMNS)

    exact: List[Dict[str, str]] = []
    prefix: List[Dict[str, str]] = []
    contains: List[Dict[str, str]] = []

    for item in tickers:
        ticker = item["ticker"]
        title_upper = item["title"].upper()
        if ticker == q:
            exact.append(item)
        elif ticker.startswith(q):
            prefix.append(item)
        elif q in ticker or q in title_upper:
            contains.append(item)

    matched = (exact + prefix + contains)[:limit]
    if not matched:
        return pd.DataFrame(columns=SEARCH_COLUMNS)

    return pd.DataFrame([
        {
            "market": "us",
            "code": item["ticker"],
            "name": item["title"],
            "exchange": "US",
            "asset_type": "equity",
            "cik": item["cik"],
        }
        for item in matched
    ])


class SecEdgarDataSource(DataSource):
    """Official US SEC EDGAR data source plugin.

    Provides free, rate-limited, compliant access to US stock ticker search,
    company profiles, regulatory filings (10-K/10-Q/8-K), and XBRL financials.
    """

    name = "sec_edgar"
    supported_types = {"search", "profile", "filings", "financials"}
    supported_markets = {"us"}
    supports_batch_realtime = False

    def _tickers_disk_path(self) -> str:
        return os.path.join(get_cache_root(), "sec_edgar", "company_tickers.json")

    async def _fetch_json_async(self, url: str) -> Dict[str, Any]:
        _, client, _ = ensure_event_loop()
        resp = await retry_async_get(
            client,
            url,
            headers=_get_sec_headers(),
            max_retries=3,
            base_delay=0.5,
            rate_limiter=_SEC_RATE_LIMITER,
        )
        resp.raise_for_status()
        return resp.json()

    async def _get_tickers_async(self) -> List[Dict[str, str]]:
        global _tickers_cache
        now = time.time()

        with _tickers_lock:
            if _tickers_cache is not None and (now - _tickers_cache[0]) < _TICKERS_MEM_TTL_SECONDS:
                return _tickers_cache[1]

        disk_path = self._tickers_disk_path()
        if os.path.isfile(disk_path):
            try:
                if (now - os.path.getmtime(disk_path)) < _TICKERS_DISK_TTL_SECONDS:
                    with open(disk_path, "r", encoding="utf-8") as fh:
                        rows = _parse_company_tickers_payload(json.load(fh))
                    if rows:
                        with _tickers_lock:
                            _tickers_cache = (now, rows)
                        return rows
            except Exception as exc:
                logger.warning("Failed reading cached SEC tickers file: %s", exc)

        payload = await self._fetch_json_async(_TICKERS_URL)
        rows = _parse_company_tickers_payload(payload)
        if rows:
            with _tickers_lock:
                _tickers_cache = (now, rows)
            try:
                os.makedirs(os.path.dirname(disk_path), exist_ok=True)
                with open(disk_path, "w", encoding="utf-8") as fh:
                    json.dump(payload, fh)
            except OSError as exc:
                logger.debug("Could not persist SEC tickers cache: %s", exc)
        return rows

    async def _resolve_cik_async(self, code: str) -> str:
        ticker = _normalize_us_ticker(code)
        if ticker.isdigit():
            return ticker.zfill(10)

        tickers = await self._get_tickers_async()
        # Match both dot and hyphen share-class variants (e.g., BRK.B vs BRK-B).
        candidates = {ticker, ticker.replace(".", "-"), ticker.replace("-", ".")}
        for row in tickers:
            if row["ticker"] in candidates:
                return row["cik"]
        raise DataFetchError(f"SEC EDGAR CIK not found for US ticker '{code}'.")

    # -- async implementations -------------------------------------------

    async def search_symbols_async(
        self, query: str, market: Optional[str] = None, limit: int = 10, **kwargs
    ) -> pd.DataFrame:
        if market and market.lower() != "us":
            return pd.DataFrame(columns=SEARCH_COLUMNS)
        tickers = await self._get_tickers_async()
        return _search_in_tickers(tickers, query, limit=limit)

    async def get_profile_async(self, market: str, code: str, **kwargs) -> pd.DataFrame:
        if market.lower() != "us":
            return pd.DataFrame()
        cik = await self._resolve_cik_async(code)
        payload = await self._fetch_json_async(_SUBMISSIONS_URL.format(cik=cik))
        return _parse_submissions_profile(payload, code)

    async def get_filings_async(
        self,
        market: str,
        code: str,
        form_types: Optional[List[str]] = None,
        limit: int = 10,
        **kwargs,
    ) -> pd.DataFrame:
        if market.lower() != "us":
            return pd.DataFrame(columns=FILINGS_COLUMNS)
        cik = await self._resolve_cik_async(code)
        payload = await self._fetch_json_async(_SUBMISSIONS_URL.format(cik=cik))
        return _parse_submissions_filings(payload, form_types=form_types, limit=limit)

    async def get_financials_async(
        self,
        market: str,
        code: str,
        end_day: str = "",
        report_type: str = "CWBB",
        limit: int = 12,
        **kwargs,
    ) -> pd.DataFrame:
        if market.lower() != "us":
            return pd.DataFrame()
        cik = await self._resolve_cik_async(code)
        payload = await self._fetch_json_async(_COMPANY_FACTS_URL.format(cik=cik))
        return _parse_company_facts(
            payload, code=code, report_type=report_type, end_day=end_day, limit=limit
        )

    # -- sync front-ends -------------------------------------------------

    def search_symbols(
        self, query: str, market: Optional[str] = None, limit: int = 10, **kwargs
    ) -> pd.DataFrame:
        return run_async(self.search_symbols_async(query, market=market, limit=limit, **kwargs))

    def get_profile(self, market: str, code: str, **kwargs) -> pd.DataFrame:
        return run_async(self.get_profile_async(market, code, **kwargs))

    def get_filings(
        self,
        market: str,
        code: str,
        form_types: Optional[List[str]] = None,
        limit: int = 10,
        **kwargs,
    ) -> pd.DataFrame:
        return run_async(
            self.get_filings_async(market, code, form_types=form_types, limit=limit, **kwargs)
        )

    def get_financials(
        self,
        market: str,
        code: str,
        end_day: str = "",
        report_type: str = "CWBB",
        limit: int = 12,
        **kwargs,
    ) -> pd.DataFrame:
        return run_async(
            self.get_financials_async(
                market, code, end_day=end_day, report_type=report_type, limit=limit, **kwargs
            )
        )

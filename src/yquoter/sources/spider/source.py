# yquoter/sources/spider/source.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Built-in Eastmoney web spider DataSource implementation.

Provided strictly for personal/educational fallback usage. Sync and async
paths share URL builders and JSON parsers to eliminate code duplication.
"""

from datetime import datetime
import time
from typing import Dict, List, Optional, Union

import pandas as pd

from yquoter.core.config import (
    EASTMONEY_KLINE_MAPPING,
    EASTMONEY_REALTIME_MAPPING,
    EASYMONEY_FINANCIALS_MAPPING,
    REALTIME_STANDARD_FIELDS,
)
from yquoter.core.exceptions import CodeFormatError
from yquoter.core.logger import get_logger
from yquoter.sources.base import DataSource
from yquoter.sources.spider.client import (
    async_crawl_kline_segments,
    async_crawl_realtime_data,
    async_crawl_structured_data,
    crawl_kline_segments,
    crawl_realtime_data,
    crawl_structured_data,
)

logger = get_logger(__name__)

# Reverse mapping: user-friendly field name -> Eastmoney internal field code.
_EASTMONEY_FIELD_BY_NAME: Dict[str, str] = {
    v: k for k, v in EASTMONEY_REALTIME_MAPPING.items()
}

_KLINE_STANDARD_ORDER: List[str] = [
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

_KLINE_FIELD_CODES: List[str] = [
    "f51", "f52", "f53", "f54", "f55", "f56", "f57", "f58", "f59", "f60", "f61",
]

_US_EXCHANGE_SECID_PREFIX: Dict[str, str] = {
    "NASDAQ": "105",
    "NYSE": "106",
    "AMEX": "107",
}


def get_secid_of_eastmoney(market: str, code: str) -> str:
    """Build an Eastmoney ``secid`` identifier from *market* and *code*.

    For US equities, callers may optionally pass an explicit Eastmoney prefix
    (e.g., ``"106.JPM"``) or exchange qualifier (e.g., ``"NYSE:JPM"`` or
    ``"AMEX:SPY"``). Unqualified US tickers default to ``105.<TICKER>``.

    Raises:
        CodeFormatError: If an A-share code prefix cannot be recognized.
        ValueError: If *market* is unknown.
    """
    market_norm = market.lower().strip()
    code_clean = code.strip()

    if market_norm == "cn":
        if code_clean.startswith(("600", "601", "603", "605", "688", "689")):
            return f"1.{code_clean}"
        if code_clean.startswith(("000", "001", "002", "003", "300", "301")):
            return f"0.{code_clean}"
        if code_clean.startswith(("4", "8", "9")):
            return f"0.{code_clean}"
        raise CodeFormatError("Unrecognized A-share code; cannot determine exchange")

    if market_norm == "hk":
        return f"116.{code_clean.zfill(5)}"

    if market_norm == "us":
        if "." in code_clean and code_clean.split(".", 1)[0] in ("105", "106", "107"):
            prefix, sym = code_clean.split(".", 1)
            return f"{prefix}.{sym.upper()}"
        if ":" in code_clean:
            exch, sym = code_clean.split(":", 1)
            prefix = _US_EXCHANGE_SECID_PREFIX.get(exch.upper(), "105")
            return f"{prefix}.{sym.upper()}"
        return f"105.{code_clean.upper()}"

    raise ValueError(f"Unknown market: {market}")


def map_fields_of_eastmoney(fields: List[str]) -> List[str]:
    """Map standard Yquoter realtime field names to Eastmoney field codes."""
    result: List[str] = []
    for field in fields:
        if field in _EASTMONEY_FIELD_BY_NAME:
            result.append(_EASTMONEY_FIELD_BY_NAME[field])
        else:
            raise ValueError(f"Invalid field: {field}")
    return result


# ----------------------------------------------------------------------
# Shared URL & parser builders
# ----------------------------------------------------------------------


def _build_kline_callbacks(secid: str, klt: int, fqt: int):
    def make_url(beg: str, end_: str) -> str:
        ts = int(time.time() * 1000)
        return (
            f"https://push2his.eastmoney.com/api/qt/stock/kline/get"
            f"?secid={secid}"
            f"&ut=fa5fd1943c7b386f1734de82599f7dc"
            f"&fields1=f1,f2,f3,f4,f5,f6"
            f"&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61"
            f"&klt={klt}&fqt={fqt}&beg={beg}&end={end_}&lmt=10000&_={ts}"
        )

    def parse_kline(json_data: dict) -> List[List[str]]:
        if not isinstance(json_data, dict):
            return []
        data = json_data.get("data") or {}
        klines = data.get("klines", []) if isinstance(data, dict) else []
        rows: List[List[str]] = []
        for line in klines:
            parts = line.split(",")
            row_dict = {}
            for i, fcode in enumerate(_KLINE_FIELD_CODES):
                if i < len(parts):
                    standard_name = EASTMONEY_KLINE_MAPPING.get(fcode, fcode)
                    row_dict[standard_name] = parts[i]
            rows.append([row_dict.get(col, "") for col in _KLINE_STANDARD_ORDER])
        return rows

    return make_url, parse_kline


def _prepare_realtime_request(
    market: str,
    code: Union[str, List[str]],
    fields: Optional[Union[str, List[str]]],
):
    codes = [code] if isinstance(code, str) else list(code)
    if not codes:
        raise ValueError("Code(s) can't be empty.")

    # Always copy REALTIME_STANDARD_FIELDS so global config is never mutated.
    if not fields:
        req_fields = list(REALTIME_STANDARD_FIELDS)
    elif isinstance(fields, str):
        req_fields = [fields]
    else:
        req_fields = list(fields)

    if "code" not in req_fields:
        req_fields.insert(0, "code")
    if "name" not in req_fields:
        req_fields.insert(1, "name")
    if "datetime" not in req_fields:
        req_fields.insert(2, "datetime")

    url_fields = map_fields_of_eastmoney(req_fields)
    url_fields.sort(key=lambda field: int(field[1:]))
    secids = [get_secid_of_eastmoney(market, c) for c in codes]

    def make_realtime_url() -> str:
        ts = int(time.time() * 1000)
        return (
            f"https://push2.eastmoney.com/api/qt/ulist.np/get"
            f"?OSVersion=14.3&appVersion=6.3.8"
            f"&fields={','.join(url_fields)}&fltt=2&plat=Iphone&product=EFund"
            f"&secids={','.join(secids)}&serverVersion=6.3.6&version=6.3.8&_={ts}"
        )

    def parse_realtime_data(json_data: dict) -> List[List]:
        if not isinstance(json_data, dict):
            return []
        data = json_data.get("data") or {}
        diff = data.get("diff", []) if isinstance(data, dict) else []
        result = []
        now_str = datetime.now().strftime("%Y%m%d %H:%M")
        for item in diff:
            if not isinstance(item, dict):
                continue
            row = [item.get(f) for f in url_fields if f != "f999"]
            if "f999" in url_fields:
                row.append(now_str)
            result.append(row)
        return result

    return make_realtime_url, parse_realtime_data, url_fields, req_fields


def _build_profile_callbacks(market: str, code: str):
    if market == "hk":
        full_code = f"{code}.HK"
    elif market == "cn":
        full_code = f"SH{code}" if code.startswith(("6", "9")) else f"SZ{code}"
    elif market == "us":
        full_code = f"{code}.O"
    else:
        raise ValueError(f"Invalid market '{market}'")

    def make_url_basic() -> str:
        if market == "cn":
            return (
                f"https://emweb.securities.eastmoney.com/PC_HSF10/CompanySurvey/PageAjax"
                f"?code={full_code}&type=web"
            )
        if market == "hk":
            params = [
                "reportName=RPT_HKF10_INFO_ORGPROFILE;RPT_HKF10_INFO_SECURITYINFO",
                "columns=SECUCODE,SECURITY_CODE,ORG_NAME,ORG_EN_ABBR,BELONG_INDUSTRY,"
                "FOUND_DATE,CHAIRMAN,SECRETARY,ACCOUNT_FIRM,REG_ADDRESS,ADDRESS,"
                "YEAR_SETTLE_DAY,EMP_NUM,ORG_TEL,ORG_FAX,ORG_EMAIL,ORG_WEB,ORG_PROFILE,"
                "REG_PLACE,@SECUCODE;@SECUCODE,LISTING_DATE",
                f'filter=(SECUCODE="{full_code}")',
                "pageNumber=1",
                "pageSize=200",
                "source=F10",
                "client=PC",
            ]
            return f"https://datacenter.eastmoney.com/securities/api/data/v1/get?{'&'.join(params)}"
        params = [
            "reportName=RPT_USF10_INFO_SECURITYINFO;RPT_USF10_INFO_ORGPROFILE",
            "columns=SECUCODE,SECURITY_CODE,SECURITY_TYPE,LISTING_DATE,TRADE_MARKET,"
            "ISSUE_PRICE,ISSUE_NUM,@SECUCODE;@SECUCODE,ORG_NAME,ORG_EN_ABBR,"
            "BELONG_INDUSTRY,FOUND_DATE,CHAIRMAN,ADDRESS,ORG_WEB,ORG_PROFILE",
            f'filter=(SECUCODE="{full_code}")',
            "pageNumber=1",
            "pageSize=200",
            "source=SECURITIES",
            "client=PC",
        ]
        return f"https://datacenter.eastmoney.com/securities/api/data/v1/get?{'&'.join(params)}"

    def parse_basic(json_data: dict) -> List[List]:
        if not isinstance(json_data, dict):
            return []
        if market == "cn":
            jbzl = json_data.get("jbzl")
            fxxg = json_data.get("fxxg")
            if not isinstance(jbzl, list) or not jbzl or not isinstance(fxxg, list) or not fxxg:
                return []
            info, data = jbzl[0], fxxg[0]
            return [[
                info.get("SECUCODE", full_code),
                info.get("ORG_NAME"),
                str(data.get("LISTING_DATE", ""))[:10],
                info.get("BUSINESS_SCOPE"),
                info.get("EM2016"),
            ]]
        result = json_data.get("result")
        datas = result.get("data", []) if isinstance(result, dict) else []
        if not datas or not isinstance(datas[0], dict):
            return []
        data = datas[0]
        name_field = "ORG_NAME" if market == "hk" else "ORG_EN_ABBR"
        return [[
            data.get("SECUCODE", full_code),
            data.get(name_field),
            str(data.get("LISTING_DATE", ""))[:10],
            data.get("ORG_PROFILE"),
            data.get("BELONG_INDUSTRY"),
        ]]

    basic_cols = ["CODE", "NAME", "LISTING_DATE", "MAIN_BUSINESS", "INDUSTRY"]
    final_cols = ["CODE", "NAME", "INDUSTRY", "MAIN_BUSINESS", "LISTING_DATE"]
    return make_url_basic, parse_basic, basic_cols, final_cols


def _build_factors_callbacks(code: str, trade_date: str):
    date_iso = time.strftime("%Y-%m-%d", time.strptime(trade_date, "%Y%m%d"))

    def make_factors_url() -> str:
        params = [
            "sortColumns=SECURITY_CODE",
            "sortTypes=1",
            "reportName=RPT_VALUEANALYSIS_DET",
            "columns=ALL",
            "source=WEB",
            "client=WEB",
            f'filter=(TRADE_DATE%3D%27{date_iso}%27)((SECURITY_CODE%3D"{code}"))',
        ]
        return f"https://datacenter-web.eastmoney.com/api/data/v1/get?{'&'.join(params)}"

    factor_cols = [
        "TRADE_DATE",
        "SECURITY_CODE",
        "PE_TTM",
        "PE_LAR",
        "PB_MRQ",
        "PEG_CAR",
        "PS_TTM",
        "PCF_OCF_TTM",
        "PCF_OCF_LAR",
    ]

    def parse_factors(json_data: dict) -> List[List]:
        if not isinstance(json_data, dict):
            return []
        result = json_data.get("result")
        datas = result.get("data", []) if isinstance(result, dict) else []
        for item in datas:
            if isinstance(item, dict) and item.get("SECURITY_CODE") == code:
                return [[
                    trade_date,
                    code,
                    item.get("PE_TTM"),
                    item.get("PE_LAR"),
                    item.get("PB_MRQ"),
                    item.get("PEG_CAR"),
                    item.get("PS_TTM"),
                    item.get("PCF_OCF_TTM"),
                    item.get("PCF_OCF_LAR"),
                ]]
        return []

    return make_factors_url, parse_factors, factor_cols


def _build_financials_callbacks(code: str, report_type: str, limit: int):
    key = report_type.upper()
    report_info = EASYMONEY_FINANCIALS_MAPPING.get(key, EASYMONEY_FINANCIALS_MAPPING["CWBB"])
    output_cols = report_info.get("output_cols", ["REPORT_DATE", "SECURITY_CODE"])

    def make_financials_url() -> str:
        ts = int(time.time() * 1000)
        return (
            f"https://datacenter-web.eastmoney.com/api/data/v1/get"
            f"?reportName={report_info['report_name']}"
            f"&columns={report_info['columns']}"
            f'&filter=(SECURITY_CODE="{code}")'
            f"&sortTypes=-1&sortFills={report_info['sort_fill']}"
            f"&pageNumber=1&pageSize={limit}&_={ts}"
        )

    def parse_financials(json_data: dict) -> List[List]:
        if not isinstance(json_data, dict):
            return []
        result = json_data.get("result") or {}
        data = result.get("data", []) if isinstance(result, dict) else []
        rows = []
        for item in data:
            if isinstance(item, dict):
                rows.append([item.get(col, "") if col in item else 0.0 for col in output_cols])
        return rows

    return make_financials_url, parse_financials, output_cols


# ----------------------------------------------------------------------
# Public sync & async spider functions
# ----------------------------------------------------------------------


def get_stock_history_spider(
    market: str, code: str, start: str, end: str, klt: int = 101, fqt: int = 1
) -> pd.DataFrame:
    secid = get_secid_of_eastmoney(market, code)
    make_url, parse_kline = _build_kline_callbacks(secid, klt, fqt)
    return crawl_kline_segments(start, end, make_url, parse_kline)


async def async_get_stock_history_spider(
    market: str, code: str, start: str, end: str, klt: int = 101, fqt: int = 1
) -> pd.DataFrame:
    secid = get_secid_of_eastmoney(market, code)
    make_url, parse_kline = _build_kline_callbacks(secid, klt, fqt)
    return await async_crawl_kline_segments(start, end, make_url, parse_kline)


def get_stock_realtime_spider(
    market: str, code: Union[str, List[str]], fields: Optional[Union[str, List[str]]] = None
) -> pd.DataFrame:
    make_url, parse_rt, url_fields, req_fields = _prepare_realtime_request(market, code, fields)
    return crawl_realtime_data(make_url, parse_rt, url_fields, req_fields)


async def async_get_stock_realtime_spider(
    market: str, code: Union[str, List[str]], fields: Optional[Union[str, List[str]]] = None
) -> pd.DataFrame:
    make_url, parse_rt, url_fields, req_fields = _prepare_realtime_request(market, code, fields)
    return await async_crawl_realtime_data(make_url, parse_rt, url_fields, req_fields)


def get_stock_financials_spider(
    market: str, code: str, end_day: str, report_type: str = "CWBB", limit: int = 12
) -> pd.DataFrame:
    if market != "cn":
        logger.warning("Financials for market '%s' are not supported by spider.", market)
        return pd.DataFrame()
    make_url, parse_fn, output_cols = _build_financials_callbacks(code, report_type, limit)
    return crawl_structured_data(make_url, parse_fn, output_cols, datasource="easymoney")


async def async_get_stock_financials_spider(
    market: str, code: str, end_day: str, report_type: str = "CWBB", limit: int = 12
) -> pd.DataFrame:
    if market != "cn":
        logger.warning("Financials for market '%s' are not supported by spider.", market)
        return pd.DataFrame()
    make_url, parse_fn, output_cols = _build_financials_callbacks(code, report_type, limit)
    return await async_crawl_structured_data(make_url, parse_fn, output_cols, datasource="easymoney")


def get_stock_profile_spider(market: str, code: str) -> pd.DataFrame:
    make_url, parse_fn, basic_cols, final_cols = _build_profile_callbacks(market, code)
    df = crawl_structured_data(make_url, parse_fn, basic_cols, "easymoney_basic")
    return pd.DataFrame() if df.empty else df.reindex(columns=final_cols).fillna("")


async def async_get_stock_profile_spider(market: str, code: str) -> pd.DataFrame:
    make_url, parse_fn, basic_cols, final_cols = _build_profile_callbacks(market, code)
    df = await async_crawl_structured_data(make_url, parse_fn, basic_cols, "easymoney_basic")
    return pd.DataFrame() if df.empty else df.reindex(columns=final_cols).fillna("")


def get_stock_factors_spider(market: str, code: str, trade_date: str) -> pd.DataFrame:
    if market != "cn":
        logger.warning("Factors for market '%s' are not supported by spider.", market)
        return pd.DataFrame()
    make_url, parse_fn, factor_cols = _build_factors_callbacks(code, trade_date)
    return crawl_structured_data(make_url, parse_fn, factor_cols, datasource="easymoney")


async def async_get_stock_factors_spider(market: str, code: str, trade_date: str) -> pd.DataFrame:
    if market != "cn":
        logger.warning("Factors for market '%s' are not supported by spider.", market)
        return pd.DataFrame()
    make_url, parse_fn, factor_cols = _build_factors_callbacks(code, trade_date)
    return await async_crawl_structured_data(make_url, parse_fn, factor_cols, datasource="easymoney")


# ----------------------------------------------------------------------
# DataSource plugin wrapper
# ----------------------------------------------------------------------


class SpiderDataSource(DataSource):
    """Built-in Eastmoney spider plugin supporting all five core data types."""

    name = "spider"
    supported_types = {"history", "realtime", "financials", "profile", "factors"}
    supports_batch_realtime = True

    def get_history(self, market, code, start, end, klt=101, fqt=1, **kwargs) -> pd.DataFrame:
        return get_stock_history_spider(market, code, start, end, klt, fqt)

    async def get_history_async(self, market, code, start, end, klt=101, fqt=1, **kwargs) -> pd.DataFrame:
        return await async_get_stock_history_spider(market, code, start, end, klt, fqt)

    def get_realtime(self, market, code, fields=None, **kwargs) -> pd.DataFrame:
        return get_stock_realtime_spider(market, code, fields)

    async def get_realtime_async(self, market, code, fields=None, **kwargs) -> pd.DataFrame:
        return await async_get_stock_realtime_spider(market, code, fields)

    def get_financials(self, market, code, end_day, report_type="CWBB", limit=12, **kwargs) -> pd.DataFrame:
        return get_stock_financials_spider(market, code, end_day, report_type, limit)

    async def get_financials_async(self, market, code, end_day, report_type="CWBB", limit=12, **kwargs) -> pd.DataFrame:
        return await async_get_stock_financials_spider(market, code, end_day, report_type, limit)

    def get_profile(self, market, code, **kwargs) -> pd.DataFrame:
        return get_stock_profile_spider(market, code)

    async def get_profile_async(self, market, code, **kwargs) -> pd.DataFrame:
        return await async_get_stock_profile_spider(market, code)

    def get_factors(self, market, code, trade_date, **kwargs) -> pd.DataFrame:
        return get_stock_factors_spider(market, code, trade_date)

    async def get_factors_async(self, market, code, trade_date, **kwargs) -> pd.DataFrame:
        return await async_get_stock_factors_spider(market, code, trade_date)

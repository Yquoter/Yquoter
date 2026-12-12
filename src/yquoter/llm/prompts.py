# yquoter/llm/prompts.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Bilingual (Chinese/English) financial analysis prompts and context builders."""

from typing import Dict, Optional

import pandas as pd

MARKET_ANALYSIS_SYSTEM_CN = """你是一名专业的金融数据分析师。请严格基于用户提供的股票历史行情、公司基本面、实时报价和技术指标，输出客观、中立、数据驱动的市场分析。

分析准则：
1. 保持客观中立，不给出具体的买入/卖出操作建议。
2. 严禁编造输入中不存在的数据；若数据缺失或不足，请明确说明局限性。
3. 使用清晰的 Markdown 排版输出。
4. 在文末附带免责声明。

格式要求：
- 使用 ## 作为二级标题。
- 使用 **加粗** 突出核心指标与关键数据。
- 使用 Markdown 表格清晰展示对比数据。
"""

MARKET_ANALYSIS_SYSTEM_EN = """You are a professional financial data analyst. Provide objective, data-driven market analysis grounded strictly in the provided historical prices, company profile, real-time quotes, and technical indicators.

Analysis guidelines:
1. Stay objective and neutral. Do not give specific buy/sell recommendations.
2. Never fabricate figures absent from the input; explicitly note data gaps.
3. Output cleanly formatted Markdown.
4. Include a disclaimer at the end of the analysis.

Format requirements:
- Use ## for section headers.
- Use **bold** for key data points.
- Use Markdown tables to present metrics clearly.
"""

MARKET_ANALYSIS_TEMPLATE_CN = """请基于以下数据，分析股票 **{code}**（{market_name}）：

---

## 公司概况

| 字段 | 内容 |
| :--- | :--- |
| **公司名称** | {company_name} |
| **所属行业** | {industry} |
| **上市日期** | {list_date} |
| **主营业务** | {description} |

---

## 实时行情

| 指标 | 数值 |
| :--- | :--- |
| **最新价** | {latest_price} |
| **今开盘** | {open_price} |
| **最高价** | {high_price} |
| **最低价** | {low_price} |
| **成交量** | {volume} |

---

## 近期历史行情（{date_range}）

```
{market_data_preview}
```

---

## 技术与估值指标摘要

| 指标 | 数值 |
| :--- | :--- |
| **{ma_desc}** | {ma_value} |
| **{rsi_desc}** | {rsi_value} |
{additional_indicators}

---

请从以下维度展开分析：

### 1. 走势与波动表现
总结 {date_range} 期间的趋势方向、区间涨跌与波动特征。

### 2. 技术面信号
结合均线、RSI、量能与估值因子，客观解读当前技术状态。

### 3. 核心风险与关注点
指出当前阶段的主要风险因素、潜在催化剂及后续应重点跟踪的指标。

---

*免责声明：本分析由 AI 自动生成，仅供参考学习，不构成任何投资建议。*
"""

MARKET_ANALYSIS_TEMPLATE_EN = """Please analyze the stock **{code}** ({market_name}) based on the following data.

---

## Company Overview

| Metric | Value |
| :--- | :--- |
| **Company Name** | {company_name} |
| **Industry** | {industry} |
| **Listing Date** | {list_date} |
| **Description** | {description} |

---

## Real-time Quote

| Metric | Value |
| :--- | :--- |
| **Latest Price** | {latest_price} |
| **Open** | {open_price} |
| **High** | {high_price} |
| **Low** | {low_price} |
| **Volume** | {volume} |

---

## Recent Market Data ({date_range})

```
{market_data_preview}
```

---

## Technical Indicators Summary

| Indicator | Value |
| :--- | :--- |
| **{ma_desc}** | {ma_value} |
| **{rsi_desc}** | {rsi_value} |
{additional_indicators}

---

Please analyze the following aspects:

### 1. Performance Summary
Summarize trend direction and volatility characteristics during {date_range}.

### 2. Technical Analysis
Provide technical insights based on moving averages, RSI, volume patterns, and valuation factors.

### 3. Risks and Key Watchpoints
Identify key risk factors, potential catalysts, and metrics worth monitoring.

---

*Disclaimer: This analysis is AI-generated for reference and educational purposes only. It does not constitute investment advice.*
"""


def _market_name(market: str) -> str:
    names = {
        "cn": "China A-Share / A股",
        "hk": "Hong Kong / 港股",
        "us": "US Stock / 美股",
    }
    return names.get(market.lower(), market.upper())


def prepare_analysis_context(
    market: str,
    code: str,
    df_history: pd.DataFrame,
    df_realtime: pd.DataFrame,
    profile: pd.DataFrame,
    language: str = "cn",
    additional_indicators: Optional[Dict[str, str]] = None,
) -> Dict[str, str]:
    """Convert market DataFrames into a flat string context for prompt rendering."""
    company_name = industry = list_date = description = "N/A"
    if not profile.empty:
        p = profile.iloc[0]
        company_name = str(p.get("name", p.get("NAME", p.get("ORG_NAME", "N/A"))))
        industry = str(p.get("industry", p.get("INDUSTRY", p.get("BELONG_INDUSTRY", "N/A"))))
        list_date = str(p.get("list_date", p.get("LISTING_DATE", "N/A")))[:10]
        description = str(
            p.get("description", p.get("MAIN_BUSINESS", p.get("ORG_PROFILE", "N/A")))
        )[:300]

    latest_price = open_price = high_price = low_price = volume = "N/A"
    if not df_realtime.empty:
        r = df_realtime.iloc[0]
        latest_price = str(r.get("close", r.get("latest", "N/A")))
        open_price = str(r.get("open", "N/A"))
        high_price = str(r.get("high", "N/A"))
        low_price = str(r.get("low", "N/A"))
        volume = str(r.get("vol", r.get("volume", "N/A")))

    date_range = "N/A"
    market_data_preview = "No data available."
    if not df_history.empty and isinstance(df_history, pd.DataFrame):
        if "date" in df_history.columns:
            start_s = str(df_history["date"].iloc[0])[:10]
            end_s = str(df_history["date"].iloc[-1])[:10]
            date_range = f"{start_s} ~ {end_s}"

        preview_cols = [
            col for col in ("date", "open", "high", "low", "close", "vol", "change%")
            if col in df_history.columns
        ]
        if preview_cols:
            market_data_preview = df_history[preview_cols].tail(10).to_string(index=False)

    ma_value = "N/A"
    rsi_value = "N/A"
    extra_lines = []
    if additional_indicators:
        ma_value = additional_indicators.get("ma", "N/A")
        rsi_value = additional_indicators.get("rsi", "N/A")
        for key, value in additional_indicators.items():
            if key not in ("ma", "rsi"):
                label = key.upper() if language == "en" else key
                extra_lines.append(f"| **{label}** | {value} |")

    return {
        "code": code,
        "market_name": _market_name(market),
        "company_name": company_name,
        "industry": industry,
        "list_date": list_date,
        "description": description,
        "latest_price": latest_price,
        "open_price": open_price,
        "high_price": high_price,
        "low_price": low_price,
        "volume": volume,
        "date_range": "recent period" if date_range == "N/A" else date_range,
        "market_data_preview": market_data_preview,
        "ma_desc": "MA5",
        "ma_value": ma_value,
        "rsi_desc": "RSI14",
        "rsi_value": rsi_value,
        "additional_indicators": "\n".join(extra_lines),
    }


def get_analysis_prompt(language: str = "cn") -> tuple[str, str]:
    """Return the ``(system_prompt, user_template)`` pair for *language*."""
    if language.lower() == "cn":
        return MARKET_ANALYSIS_SYSTEM_CN, MARKET_ANALYSIS_TEMPLATE_CN
    return MARKET_ANALYSIS_SYSTEM_EN, MARKET_ANALYSIS_TEMPLATE_EN

# US Equity Due-Diligence & Risk Checklist

Load this checklist when performing deep research on US equities or evaluating
strategy candidates for a small live retail account.

## 1. Official SEC Filings Triage (`sec_edgar`)

Always pull primary filings before trusting secondary summaries:

```bash
yquoter filings us <TICKER> --forms 10-K,10-Q,8-K --limit 10 --json
yquoter financials us <TICKER> --type LRB --limit 4 --json
yquoter financials us <TICKER> --type ZCFZB --limit 4 --json
yquoter financials us <TICKER> --type XJLLB --limit 4 --json
```

Verify and cite:
- **Latest `10-K` / `10-Q`:** Report period end date, filing date, revenue and
  net income trajectory, operating cash flow vs net income quality, cash &
  short-term investments vs total liabilities/debt.
- **Recent `8-K` filings (last 90 days):** Flag material events such as earnings
  releases (Item 2.02), guidance changes, M&A/divestitures, debt issuances,
  share offerings/dilution, or executive/auditor changes.
- **Document links:** Include the direct SEC EDGAR `url` from `yquoter filings`
  for every cited filing so the user can audit primary text.

## 2. Quantitative Trend & Risk Diagnostics

```bash
yquoter history us <TICKER> --start <YYYY-MM-DD> --compact --limit 60 --tail --json
yquoter indicator ma us <TICKER> --n 20 --limit 5 --json
yquoter indicator rsi us <TICKER> --n 14 --limit 5 --json
yquoter indicator boll us <TICKER> --n 20 --limit 5 --json
yquoter indicator rv us <TICKER> --n 20 --limit 5 --json
yquoter indicator drawdown us <TICKER> --start <YYYY-MM-DD> --json
```

Evaluate objectively:
- **Trend structure:** Price relative to MA20 / MA50 and Bollinger band position.
- **Momentum regime:** RSI14 (>70 overextended, <30 oversold; distinguish trend
  continuation from mean reversion).
- **Realized volatility (`RV20`):** High-volatility regimes require smaller
  position sizing to keep portfolio risk constant.
- **Historical tail risk (`drawdown`):** Report peak date, trough date,
  maximum peak-to-trough percentage drawdown, and whether price has recovered.

## 3. Catalyst & Liquidity Sanity Checks

- **Upcoming earnings / binary events:** Check recent `news` and quarterly
  cadence from `filings` so earnings-gap risk is explicitly flagged.
- **Liquidity:** Check average daily dollar volume (`close * vol`) from recent
  `history` bars; flag thinly traded stocks where bid-ask spread and slippage
  erode edge.

## 4. Small Retail US Account Operational Constraints

When the user asks to contextualize findings for a small US equity account
(for example under USD 25,000):

- **Pattern Day Trader (PDT) rule:** US margin accounts under USD 25,000 are
  restricted to fewer than 4 day trades per 5 rolling business days. Cash
  accounts avoid PDT but must wait for **T+1 settlement** to avoid Good Faith
  Violations (GFVs). Low-to-medium frequency swing or multi-day rebalancing
  aligns naturally with both constraints.
- **Friction & minimum ticket size:** Small positions suffer disproportionate
  percentage drag from spreads, SEC/FINRA fees, FX conversion, or fixed
  per-ticket minimums. Prefer liquid stocks/ETFs and avoid high-turnover churn.
- **Concentration & risk cap:** Frame risk in explicit portfolio-drawdown terms
  (for example single-name volatility contribution and maximum acceptable loss
  per trade) rather than nominal share counts.

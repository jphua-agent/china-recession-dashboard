# China Macroeconomic & Recession Forecasting Dashboard (1976–Present)

An automated, interactive 50-year China macroeconomic monitor and 12-month growth-recession forecasting dashboard powered by Python, Apache ECharts, and GitHub Pages.

**Live Dashboard:** https://jphua-agent.github.io/china-recession-dashboard/

## Overview

Because headline Chinese real GDP is heavily smoothed, this dashboard tracks **6 leading macroeconomic pillars** across **50 years of historical data (1976–present)** and combines them into:

1. **Composite Macro Stress Index (0–100):** Rolling 10-year Z-scores blended with structural thresholds (e.g. PMI = 50, PPI = 0%, OECD CLI = 100, Property YoY = 0%), weighted across Credit (25%), Property (25%), Business Activity (20%), Deflation & Prices (10%), Trade & FX (10%), and Sentiment & Markets (10%).
2. **12-Month Growth-Recession Probability Model:** An L2-regularized logistic regression with economic monotonicity constraints trained on monthly pillar scores (1993–present) to predict the probability of a growth downturn within the next 12 months.
3. **50-Year Structural Macro View:** Real GDP growth vs. GDP deflator, nominal scale ($T), broad money leverage (M2/GDP), investment share, trade openness, and net FDI inflows since 1976.
4. **Interactive Scenario Stress-Test Lab:** Adjust any macro pillar in the browser to simulate recession probabilities live using the Python-fitted model coefficients.

## Two-Tier Free Data Pipeline

- **Tier 1 (High-Reliability International Backbone — No API Key Required):**
  - **FRED (BIS / OECD / IMF / Fed Board):** OECD CLI (`CHNLOLITOAASTSAM`), Manufacturing Confidence (`CHNBSCICP02STSAM`), Consumer Confidence (`CSCICP02CNM460S`), BIS Private & Household Credit (`CRDQCNAPABIS`, `QCNPAM770A`, `CRDQCNAHABIS`), BIS Residential Property Prices (`QCNR628BIS`, `QCNN368BIS`), Merchandise Imports & Exports (`XTIMVA01CNM667S`, `XTEXVA01CNM667S`), USD/CNY (`DEXCHUS`), Global Copper (`PCOPPUSDM`), China Share Prices (`SPASTT01CNM661N`).
  - **World Bank WDI API (1976–Present):** Real GDP growth, GDP deflator, nominal GDP, annual CPI, gross capital formation, broad money M2 (% GDP), trade openness, and net FDI.
- **Tier 2 (China-Native Enrichment via AkShare with Cache Fallback):**
  - PBOC M1 & M2 Money Supply (M1–M2 scissors spread), Total Social Financing (TSF), NBS Official PMI, Caixin Manufacturing & Services PMI, NBS Monthly PPI & CPI, ChinaBond 10Y/2Y CGB Yields, and 70-City Tier-1 Home Prices.
  - Per-series JSON snapshots are cached in `docs/data/cache/` so temporary overseas throttling never breaks a scheduled refresh.

## Automated Friday Schedule

The workflow in [`.github/workflows/update-dashboard.yml`](.github/workflows/update-dashboard.yml) runs automatically **every Friday at 14:00 UTC (22:00 Beijing Time)** and can also be triggered manually via `workflow_dispatch`. It refreshes all sources, recomputes the forecasting model, updates `docs/data/dashboard_data.json`, and commits changes to `main`, which GitHub Pages serves directly from `/docs`.

## Running Locally

```bash
pip install -r requirements.txt
python scripts/update_dashboard.py
python -m http.server 8000 --directory docs
```

Then open `http://localhost:8000`.

"""Configuration for China Macroeconomic & Recession Forecasting Pipeline."""

from __future__ import annotations

START_YEAR = 1976

# Six macro pillars and their composite weights (sum to 1.0)
PILLARS = [
    {
        "id": "credit",
        "name": "Credit & Liquidity",
        "short": "Credit",
        "weight": 0.25,
        "lead_months": "6–12m",
        "description": "Private credit impulse, household borrowing, and M1–M2 corporate liquidity scissors.",
    },
    {
        "id": "property",
        "name": "Property Sector",
        "short": "Property",
        "weight": 0.25,
        "lead_months": "6–12m",
        "description": "National real & nominal residential prices (BIS) and Tier-1 existing home momentum.",
    },
    {
        "id": "activity",
        "name": "Business Activity",
        "short": "Activity",
        "weight": 0.20,
        "lead_months": "1–6m",
        "description": "OECD Composite Leading Indicator, manufacturing confidence, and NBS vs. Caixin PMIs.",
    },
    {
        "id": "deflation",
        "name": "Deflation & Prices",
        "short": "Prices",
        "weight": 0.10,
        "lead_months": "1–3m",
        "description": "Factory-gate PPI inflation, consumer CPI, and economy-wide GDP deflator.",
    },
    {
        "id": "trade_fx",
        "name": "External Trade & FX",
        "short": "Trade & FX",
        "weight": 0.10,
        "lead_months": "1–3m",
        "description": "Merchandise import momentum, export performance, and USD/CNY exchange pressure.",
    },
    {
        "id": "markets",
        "name": "Sentiment & Markets",
        "short": "Markets",
        "weight": 0.10,
        "lead_months": "1–6m",
        "description": "Consumer confidence, 10Y China Government Bond yield, equities, and global copper.",
    },
]

# Historical China growth-recession / severe macro downturn episodes (50-year span)
# Used for chart shading and calibrating the 12-month growth-recession probability model.
HISTORICAL_DOWNTURNS = [
    {
        "label": "1989–90 Austerity Slowdown",
        "short": "1989–90",
        "start": "1989-01-01",
        "end": "1990-12-01",
        "summary": "Credit tightening & austerity drove real GDP growth down from 11.2% to 3.9%.",
    },
    {
        "label": "1997–99 Asian Financial Crisis & Deflation",
        "short": "1997–99",
        "start": "1997-07-01",
        "end": "1999-12-01",
        "summary": "Regional export slump, SOE restructuring layoffs, and multi-year price deflation.",
    },
    {
        "label": "2008–09 Global Financial Crisis",
        "short": "2008–09",
        "start": "2008-06-01",
        "end": "2009-06-01",
        "summary": "Export collapse and sharp industrial slowdown before the RMB 4T stimulus.",
    },
    {
        "label": "2015–16 Capital Outflow & Industrial Deflation",
        "short": "2015–16",
        "start": "2015-01-01",
        "end": "2016-06-01",
        "summary": "Deep PPI deflation, equity crash, CNY devaluation shock, and capital flight.",
    },
    {
        "label": "2020 COVID-19 Shock",
        "short": "2020",
        "start": "2020-01-01",
        "end": "2020-06-01",
        "summary": "Nationwide lockdowns caused China's first modern quarterly GDP contraction.",
    },
    {
        "label": "2022–24 Property Deleveraging & Deflation",
        "short": "2022–24",
        "start": "2022-03-01",
        "end": "2024-09-01",
        "summary": "Developer defaults, falling home prices, zero-COVID disruptions, and negative GDP deflator.",
    },
]

# Tier 1: FRED direct CSV series (zero API key, rock-solid uptime)
FRED_SERIES = {
    "oecd_cli": {
        "fred_id": "CHNLOLITOAASTSAM",
        "name": "OECD Composite Leading Indicator (CLI)",
        "pillar": "activity",
        "unit": "Index (100 = trend)",
        "freq": "Monthly",
        "source": "FRED / OECD",
        "stress_direction": -1,  # lower = more stress
        "threshold": 100.0,
        "description": "Amplitude-adjusted composite leading indicator; values below 100 signal below-trend growth.",
    },
    "mfg_confidence": {
        "fred_id": "CHNBSCICP02STSAM",
        "name": "Manufacturing Business Confidence",
        "pillar": "activity",
        "unit": "Balance (%)",
        "freq": "Monthly",
        "source": "FRED / OECD",
        "stress_direction": -1,
        "threshold": 0.0,
        "description": "OECD business tendency survey for Chinese manufacturing sentiment.",
    },
    "consumer_conf": {
        "fred_id": "CSCICP02CNM460S",
        "name": "Composite Consumer Confidence",
        "pillar": "markets",
        "unit": "Index (100 = neutral)",
        "freq": "Monthly",
        "source": "FRED / OECD",
        "stress_direction": -1,
        "threshold": 100.0,
        "description": "Household sentiment covering income expectations and willingness to spend.",
    },
    "bis_private_credit_rmb": {
        "fred_id": "CRDQCNAPABIS",
        "name": "Private Non-Financial Credit (RMB Bn)",
        "pillar": "credit",
        "unit": "RMB Billions",
        "freq": "Quarterly",
        "source": "FRED / BIS",
        "stress_direction": 0,  # used for Credit Impulse derivation
        "threshold": None,
        "description": "Total break-adjusted credit to the Chinese private non-financial sector.",
    },
    "bis_private_credit_gdp": {
        "fred_id": "QCNPAM770A",
        "name": "Private Non-Financial Credit (% of GDP)",
        "pillar": "credit",
        "unit": "% of GDP",
        "freq": "Quarterly",
        "source": "FRED / BIS",
        "stress_direction": 0,  # level & impulse derived
        "threshold": None,
        "description": "Private non-financial debt relative to nominal GDP (BIS).",
    },
    "bis_household_credit_rmb": {
        "fred_id": "CRDQCNAHABIS",
        "name": "Household Credit (RMB Bn)",
        "pillar": "credit",
        "unit": "RMB Billions",
        "freq": "Quarterly",
        "source": "FRED / BIS",
        "stress_direction": 0,  # YoY growth derived
        "threshold": None,
        "description": "Total credit to Chinese households (mortgage and consumer borrowing proxy).",
    },
    "bis_real_house_price": {
        "fred_id": "QCNR628BIS",
        "name": "Real Residential Property Price Index",
        "pillar": "property",
        "unit": "Index (2010 = 100)",
        "freq": "Quarterly",
        "source": "FRED / BIS",
        "stress_direction": 0,
        "threshold": 100.0,
        "description": "Inflation-adjusted national residential property price index (BIS).",
    },
    "bis_nom_house_price_yoy": {
        "fred_id": "QCNN368BIS",
        "name": "Residential Property Prices (YoY %)",
        "pillar": "property",
        "unit": "% YoY",
        "freq": "Quarterly",
        "source": "FRED / BIS",
        "stress_direction": -1,
        "threshold": 0.0,
        "description": "Annual percentage change in Chinese residential property prices (BIS).",
    },
    "imports_usd": {
        "fred_id": "XTIMVA01CNM667S",
        "name": "Merchandise Imports (USD, SA)",
        "pillar": "trade_fx",
        "unit": "USD Billions",
        "freq": "Monthly",
        "source": "FRED / OECD",
        "stress_direction": 0,  # YoY & 3m/3m derived
        "threshold": None,
        "description": "Seasonally adjusted monthly merchandise imports (domestic demand proxy).",
    },
    "exports_usd": {
        "fred_id": "XTEXVA01CNM667S",
        "name": "Merchandise Exports (USD, SA)",
        "pillar": "trade_fx",
        "unit": "USD Billions",
        "freq": "Monthly",
        "source": "FRED / OECD",
        "stress_direction": 0,
        "threshold": None,
        "description": "Seasonally adjusted monthly merchandise exports.",
    },
    "usdcny": {
        "fred_id": "DEXCHUS",
        "name": "USD / CNY Spot Exchange Rate",
        "pillar": "trade_fx",
        "unit": "CNY per USD",
        "freq": "Daily (Monthly avg)",
        "source": "FRED / Fed Board",
        "stress_direction": 1,  # rapid CNY depreciation = higher stress
        "threshold": 7.0,
        "description": "Yuan per U.S. dollar spot rate; rapid weakening signals capital outflow stress.",
    },
    "copper_price": {
        "fred_id": "PCOPPUSDM",
        "name": "Global Copper Price (Dr. Copper)",
        "pillar": "markets",
        "unit": "USD / Metric Ton",
        "freq": "Monthly",
        "source": "FRED / IMF",
        "stress_direction": 0,  # YoY derived
        "threshold": None,
        "description": "Global copper benchmark tightly coupled to Chinese industrial & construction demand.",
    },
    "china_equities": {
        "fred_id": "SPASTT01CNM661N",
        "name": "China Total Share Price Index",
        "pillar": "markets",
        "unit": "Index (2015 = 100)",
        "freq": "Monthly",
        "source": "FRED / OECD",
        "stress_direction": 0,  # YoY / drawdown derived
        "threshold": None,
        "description": "Broad Chinese equity benchmark index (OECD MEI).",
    },
}

# Tier 1: World Bank 50-Year Annual Structural Indicators (1976–present)
WORLD_BANK_SERIES = {
    "wb_real_gdp_growth": {
        "indicator": "NY.GDP.MKTP.KD.ZG",
        "name": "Real GDP Growth (Annual %)",
        "unit": "%",
        "source": "World Bank WDI",
    },
    "wb_gdp_deflator": {
        "indicator": "NY.GDP.DEFL.KD.ZG",
        "name": "GDP Deflator Inflation (%)",
        "unit": "%",
        "source": "World Bank WDI",
    },
    "wb_nominal_gdp_usd": {
        "indicator": "NY.GDP.MKTP.CD",
        "name": "Nominal GDP (USD Trillions)",
        "unit": "USD Trillions",
        "scale": 1e-12,
        "source": "World Bank WDI",
    },
    "wb_cpi_annual": {
        "indicator": "FP.CPI.TOTL.ZG",
        "name": "Annual CPI Inflation (%)",
        "unit": "%",
        "source": "World Bank WDI",
    },
    "wb_investment_gdp": {
        "indicator": "NE.GDI.TOTL.ZS",
        "name": "Gross Capital Formation (% of GDP)",
        "unit": "% of GDP",
        "source": "World Bank WDI",
    },
    "wb_broad_money_gdp": {
        "indicator": "FM.LBL.BMNY.GD.ZS",
        "name": "Broad Money M2 (% of GDP)",
        "unit": "% of GDP",
        "source": "World Bank WDI",
    },
    "wb_fdi_gdp": {
        "indicator": "BX.KLT.DINV.WD.GD.ZS",
        "name": "Net FDI Inflows (% of GDP)",
        "unit": "% of GDP",
        "source": "World Bank WDI",
    },
    "wb_trade_gdp": {
        "indicator": "NE.TRD.GNFS.ZS",
        "name": "Total Trade (% of GDP)",
        "unit": "% of GDP",
        "source": "World Bank WDI",
    },
}

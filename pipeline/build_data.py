"""Orchestrate ETL fetch, forecasting model, and JSON export for GitHub Pages."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from pipeline.config import HISTORICAL_DOWNTURNS, PILLARS, START_YEAR
from pipeline.fetchers import fetch_all_akshare, fetch_all_fred, fetch_world_bank
from pipeline.model import build_macro_model


def _next_friday_utc(now: datetime) -> str:
    """Compute the next scheduled Friday 14:00 UTC auto-update timestamp."""
    days_ahead = (4 - now.weekday()) % 7  # Friday == 4
    candidate = now.replace(hour=14, minute=0, second=0, microsecond=0) + timedelta(days=days_ahead)
    if candidate <= now:
        candidate += timedelta(days=7)
    return candidate.strftime("%Y-%m-%dT%H:%M:%SZ")


def _pack_series(s: pd.Series | None, decimals: int = 2) -> list[list[Any]]:
    if s is None or len(s.dropna()) == 0:
        return []
    clean = s.dropna().sort_index()
    return [[idx.strftime("%Y-%m"), round(float(val), decimals)] for idx, val in clean.items()]


def _latest_meta(s: pd.Series | None, decimals: int = 2) -> dict[str, Any]:
    if s is None or len(s.dropna()) == 0:
        return {"value": None, "date": None, "prev_3m": None, "delta": None}
    clean = s.dropna().sort_index()
    cur = float(clean.iloc[-1])
    prev = float(clean.iloc[-4]) if len(clean) >= 4 else float(clean.iloc[0])
    return {
        "value": round(cur, decimals),
        "date": clean.index[-1].strftime("%Y-%m"),
        "prev_3m": round(prev, decimals),
        "delta": round(cur - prev, decimals),
    }


def run_pipeline(repo_root: Path) -> Path:
    """Execute end-to-end ETL + forecasting model and write docs/data/dashboard_data.json."""
    out_dir = repo_root / "docs" / "data"
    cache_dir = out_dir / "cache"
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)

    print("Fetching Tier 1: FRED series...")
    fred_series, fred_audit = fetch_all_fred(cache_dir)

    print("Fetching Tier 1: World Bank 50-year structural series...")
    wb_annual, wb_audit = fetch_world_bank(cache_dir)

    print("Fetching Tier 2: AkShare China-native series...")
    ak_series, ak_audit = fetch_all_akshare(cache_dir)

    raw_monthly = {**fred_series, **ak_series}
    audit_log = fred_audit + ak_audit + wb_audit

    print("Running 6-pillar stress model and 12-month recession forecast...")
    model_out = build_macro_model(raw_monthly, wb_annual)
    all_series = model_out["all_series"]
    pillar_df = model_out["pillar_df"]
    forecast = model_out["forecast"]

    now_utc = datetime.now(timezone.utc)
    beijing_tz = timezone(timedelta(hours=8))
    now_bj = now_utc.astimezone(beijing_tz)

    live_count = sum(1 for row in audit_log if row["status"] == "live")
    cached_count = sum(1 for row in audit_log if row["status"] == "cached")
    total_count = len(audit_log)

    # Curated indicator definitions for the 6-pillar interactive explorer
    indicator_charts = {
        "credit": [
            {
                "id": "credit_impulse_bis",
                "title": "China Credit Impulse (BIS Private Credit)",
                "subtitle": "YoY change in 4Q credit flow (% of GDP) — 6–12m lead",
                "unit": "pp of GDP",
                "source": "FRED / BIS (CRDQCNAPABIS, QCNPAM770A)",
                "threshold": 0.0,
                "threshold_label": "Neutral Impulse (0)",
                "series": [
                    {
                        "name": "Credit Impulse",
                        "color": "#1E3A5F",
                        "type": "area",
                        "data": _pack_series(all_series.get("credit_impulse_bis"), 2),
                    }
                ],
                "latest": _latest_meta(all_series.get("credit_impulse_bis"), 2),
            },
            {
                "id": "m1_m2_scissors",
                "title": "M1 vs. M2 Money Supply & Liquidity Scissors",
                "subtitle": "Negative M1–M2 spread signals corporate cash hoarding",
                "unit": "% YoY / pp",
                "source": "AkShare / PBOC (macro_china_money_supply_em)",
                "threshold": 0.0,
                "threshold_label": "Zero Line",
                "series": [
                    {
                        "name": "M1 YoY %",
                        "color": "#B83227",
                        "type": "line",
                        "data": _pack_series(all_series.get("m1_yoy"), 2),
                    },
                    {
                        "name": "M2 YoY %",
                        "color": "#1E3A5F",
                        "type": "line",
                        "data": _pack_series(all_series.get("m2_yoy"), 2),
                    },
                    {
                        "name": "M1 − M2 Scissors (pp)",
                        "color": "#C87D1A",
                        "type": "bar",
                        "data": _pack_series(all_series.get("m1_m2_scissors"), 2),
                    },
                ],
                "latest": _latest_meta(all_series.get("m1_m2_scissors"), 2),
            },
            {
                "id": "household_credit_yoy",
                "title": "Household Credit Growth (Mortgage Proxy)",
                "subtitle": "Slowing household borrowing reflects mortgage demand contraction",
                "unit": "% YoY",
                "source": "FRED / BIS (CRDQCNAHABIS)",
                "threshold": 5.0,
                "threshold_label": "5% Threshold",
                "series": [
                    {
                        "name": "Household Credit YoY %",
                        "color": "#1F6E5C",
                        "type": "area",
                        "data": _pack_series(all_series.get("household_credit_yoy"), 2),
                    }
                ],
                "latest": _latest_meta(all_series.get("household_credit_yoy"), 2),
            },
            {
                "id": "tsf_12m_yoy",
                "title": "Total Social Financing (TSF) 12M Flow Momentum",
                "subtitle": "Rolling 12-month aggregate financing flow YoY % (PBOC)",
                "unit": "% YoY",
                "source": "AkShare / PBOC (macro_china_social_financing)",
                "threshold": 0.0,
                "threshold_label": "Zero Flow Growth (0%)",
                "series": [
                    {
                        "name": "TSF 12M Flow YoY %",
                        "color": "#7A4924",
                        "type": "bar",
                        "data": _pack_series(all_series.get("tsf_12m_yoy"), 2),
                    }
                ],
                "latest": _latest_meta(all_series.get("tsf_12m_yoy"), 2),
            },
        ],
        "property": [
            {
                "id": "bis_nom_house_price_yoy",
                "title": "National Residential Property Prices (YoY %)",
                "subtitle": "Sustained contraction erodes household wealth & local fiscal base",
                "unit": "% YoY",
                "source": "FRED / BIS (QCNN368BIS)",
                "threshold": 0.0,
                "threshold_label": "Zero Growth (0%)",
                "series": [
                    {
                        "name": "Nominal Property YoY %",
                        "color": "#B83227",
                        "type": "bar",
                        "data": _pack_series(all_series.get("bis_nom_house_price_yoy"), 2),
                    },
                    {
                        "name": "Real Property YoY %",
                        "color": "#1E3A5F",
                        "type": "line",
                        "data": _pack_series(all_series.get("bis_real_house_yoy"), 2),
                    },
                ],
                "latest": _latest_meta(all_series.get("bis_nom_house_price_yoy"), 2),
            },
            {
                "id": "tier1_existing_house_yoy",
                "title": "Tier-1 Existing vs. New Home Prices (Beijing & Shanghai)",
                "subtitle": "Secondary-market prices clear more freely than primary caps",
                "unit": "% YoY",
                "source": "AkShare / NBS 70-City (macro_china_new_house_price)",
                "threshold": 0.0,
                "threshold_label": "Zero Growth (0%)",
                "series": [
                    {
                        "name": "Tier-1 Existing Homes YoY %",
                        "color": "#B83227",
                        "type": "line",
                        "data": _pack_series(all_series.get("tier1_existing_house_yoy"), 2),
                    },
                    {
                        "name": "Tier-1 New Homes YoY %",
                        "color": "#1E3A5F",
                        "type": "line",
                        "data": _pack_series(all_series.get("tier1_new_house_yoy"), 2),
                    },
                ],
                "latest": _latest_meta(all_series.get("tier1_existing_house_yoy"), 2),
            },
            {
                "id": "bis_real_house_price",
                "title": "Real Residential Property Price Index (2010 = 100)",
                "subtitle": "Cumulative inflation-adjusted drawdown from peak",
                "unit": "Index",
                "source": "FRED / BIS (QCNR628BIS)",
                "threshold": 100.0,
                "threshold_label": "2010 Base (100)",
                "series": [
                    {
                        "name": "Real Property Index",
                        "color": "#7A4924",
                        "type": "area",
                        "data": _pack_series(all_series.get("bis_real_house_price"), 2),
                    }
                ],
                "latest": _latest_meta(all_series.get("bis_real_house_price"), 2),
            },
        ],
        "activity": [
            {
                "id": "oecd_cli",
                "title": "OECD Composite Leading Indicator (CLI)",
                "subtitle": "Amplitude-adjusted; readings below 100 signal below-trend expansion",
                "unit": "Index",
                "source": "FRED / OECD (CHNLOLITOAASTSAM)",
                "threshold": 100.0,
                "threshold_label": "Long-Term Trend (100)",
                "series": [
                    {
                        "name": "OECD CLI",
                        "color": "#1E3A5F",
                        "type": "area",
                        "data": _pack_series(all_series.get("oecd_cli"), 2),
                    }
                ],
                "latest": _latest_meta(all_series.get("oecd_cli"), 2),
            },
            {
                "id": "pmi_divergence",
                "title": "Official NBS vs. Caixin Manufacturing PMI",
                "subtitle": "Below 50 = contraction; divergence exposes SOE vs. private SME split",
                "unit": "Index",
                "source": "AkShare / NBS & Caixin",
                "threshold": 50.0,
                "threshold_label": "Expansion / Contraction (50)",
                "series": [
                    {
                        "name": "NBS Official Mfg PMI",
                        "color": "#1E3A5F",
                        "type": "line",
                        "data": _pack_series(all_series.get("nbs_pmi_mfg"), 1),
                    },
                    {
                        "name": "Caixin Mfg PMI",
                        "color": "#C87D1A",
                        "type": "line",
                        "data": _pack_series(all_series.get("caixin_pmi_mfg"), 1),
                    },
                    {
                        "name": "NBS Non-Mfg PMI",
                        "color": "#1F6E5C",
                        "type": "line",
                        "data": _pack_series(all_series.get("nbs_pmi_nonmfg"), 1),
                    },
                ],
                "latest": _latest_meta(all_series.get("nbs_pmi_mfg"), 1),
            },
            {
                "id": "mfg_confidence",
                "title": "OECD Manufacturing Business Confidence",
                "subtitle": "Balance indicator from business tendency surveys (2000–present)",
                "unit": "Balance (%)",
                "source": "FRED / OECD (CHNBSCICP02STSAM)",
                "threshold": 0.0,
                "threshold_label": "Neutral Balance (0)",
                "series": [
                    {
                        "name": "Manufacturing Confidence",
                        "color": "#1F6E5C",
                        "type": "bar",
                        "data": _pack_series(all_series.get("mfg_confidence"), 2),
                    }
                ],
                "latest": _latest_meta(all_series.get("mfg_confidence"), 2),
            },
        ],
        "deflation": [
            {
                "id": "ppi_cpi",
                "title": "Factory-Gate PPI vs. Consumer CPI Inflation (YoY %)",
                "subtitle": "Persistent negative PPI compresses industrial margins & raises real debt",
                "unit": "% YoY",
                "source": "AkShare / NBS (macro_china_ppi, macro_china_cpi)",
                "threshold": 0.0,
                "threshold_label": "Deflation Line (0%)",
                "series": [
                    {
                        "name": "PPI YoY %",
                        "color": "#B83227",
                        "type": "area",
                        "data": _pack_series(all_series.get("ppi_yoy"), 2),
                    },
                    {
                        "name": "CPI YoY %",
                        "color": "#1E3A5F",
                        "type": "line",
                        "data": _pack_series(all_series.get("cpi_yoy"), 2),
                    },
                ],
                "latest": _latest_meta(all_series.get("ppi_yoy"), 2),
            },
        ],
        "trade_fx": [
            {
                "id": "trade_yoy",
                "title": "Merchandise Imports vs. Exports Growth (3M Avg YoY %)",
                "subtitle": "Weak import growth signals soft domestic demand even amid export surpluses",
                "unit": "% YoY",
                "source": "FRED / OECD (XTIMVA01CNM667S, XTEXVA01CNM667S)",
                "threshold": 0.0,
                "threshold_label": "Zero Growth (0%)",
                "series": [
                    {
                        "name": "Imports YoY % (Domestic Demand)",
                        "color": "#B83227",
                        "type": "line",
                        "data": _pack_series(all_series.get("imports_yoy"), 2),
                    },
                    {
                        "name": "Exports YoY %",
                        "color": "#1E3A5F",
                        "type": "line",
                        "data": _pack_series(all_series.get("exports_yoy"), 2),
                    },
                ],
                "latest": _latest_meta(all_series.get("imports_yoy"), 2),
            },
            {
                "id": "usdcny",
                "title": "USD / CNY Spot Exchange Rate (1981–Present)",
                "subtitle": "45+ years of yuan regime shifts and capital outflow pressure",
                "unit": "CNY / USD",
                "source": "FRED / Fed Board (DEXCHUS)",
                "threshold": 7.0,
                "threshold_label": "Psychological 7.00 Level",
                "series": [
                    {
                        "name": "USD/CNY",
                        "color": "#7A4924",
                        "type": "line",
                        "data": _pack_series(all_series.get("usdcny"), 3),
                    }
                ],
                "latest": _latest_meta(all_series.get("usdcny"), 3),
            },
        ],
        "markets": [
            {
                "id": "consumer_conf",
                "title": "OECD Composite Consumer Confidence (1990–Present)",
                "subtitle": "Depressed household sentiment fuels precautionary saving",
                "unit": "Index",
                "source": "FRED / OECD (CSCICP02CNM460S)",
                "threshold": 100.0,
                "threshold_label": "Neutral (100)",
                "series": [
                    {
                        "name": "Consumer Confidence",
                        "color": "#B83227",
                        "type": "area",
                        "data": _pack_series(all_series.get("consumer_conf"), 2),
                    }
                ],
                "latest": _latest_meta(all_series.get("consumer_conf"), 2),
            },
            {
                "id": "cgb_10y",
                "title": "10-Year China Government Bond (CGB) Yield & 10Y–2Y Spread",
                "subtitle": "Falling sovereign yields price in deflation & weak private credit demand",
                "unit": "% / pp",
                "source": "AkShare / ChinaBond (bond_zh_us_yield_em)",
                "threshold": 2.0,
                "threshold_label": "2.0% Yield Marker",
                "series": [
                    {
                        "name": "10Y CGB Yield (%)",
                        "color": "#1E3A5F",
                        "type": "line",
                        "data": _pack_series(all_series.get("cgb_10y"), 3),
                    },
                    {
                        "name": "10Y–2Y Spread (pp)",
                        "color": "#C87D1A",
                        "type": "bar",
                        "data": _pack_series(all_series.get("cgb_10y2y_spread"), 3),
                    },
                ],
                "latest": _latest_meta(all_series.get("cgb_10y"), 3),
            },
            {
                "id": "equities_copper",
                "title": "China Share Price Index vs. Global Copper (YoY %)",
                "subtitle": "Market-based industrial cycle barometer ('Dr. Copper')",
                "unit": "% YoY",
                "source": "FRED / OECD & IMF (SPASTT01CNM661N, PCOPPUSDM)",
                "threshold": 0.0,
                "threshold_label": "Zero Growth (0%)",
                "series": [
                    {
                        "name": "China Equities YoY %",
                        "color": "#1E3A5F",
                        "type": "line",
                        "data": _pack_series(all_series.get("equities_yoy"), 2),
                    },
                    {
                        "name": "Global Copper YoY %",
                        "color": "#C87D1A",
                        "type": "line",
                        "data": _pack_series(all_series.get("copper_yoy"), 2),
                    },
                ],
                "latest": _latest_meta(all_series.get("equities_yoy"), 2),
            },
        ],
    }

    # Build 50-year structural annual payload (1976–present)
    years_50 = model_out["years_50"]
    structural_50y = {
        "years": years_50,
        "real_gdp_growth": [wb_annual["wb_real_gdp_growth"].get(y) for y in years_50],
        "gdp_deflator": [wb_annual["wb_gdp_deflator"].get(y) for y in years_50],
        "nominal_gdp_usd_t": [wb_annual["wb_nominal_gdp_usd"].get(y) for y in years_50],
        "cpi_annual": [wb_annual["wb_cpi_annual"].get(y) for y in years_50],
        "investment_gdp": [wb_annual["wb_investment_gdp"].get(y) for y in years_50],
        "broad_money_gdp": [wb_annual["wb_broad_money_gdp"].get(y) for y in years_50],
        "fdi_gdp": [wb_annual["wb_fdi_gdp"].get(y) for y in years_50],
        "trade_gdp": [wb_annual["wb_trade_gdp"].get(y) for y in years_50],
        "annual_stress_index": [model_out["annual_stress"].get(y) for y in years_50],
    }

    payload = {
        "metadata": {
            "generated_at_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "generated_at_beijing": now_bj.strftime("%Y-%m-%d %H:%M CST"),
            "next_scheduled_update_utc": _next_friday_utc(now_utc),
            "schedule_description": "Automated every Friday at 14:00 UTC (22:00 Beijing) via GitHub Actions",
            "horizon_start_year": START_YEAR,
            "horizon_end_year": years_50[-1],
            "as_of_month": model_out["as_of_month"],
            "sources_summary": {
                "live": live_count,
                "cached": cached_count,
                "total": total_count,
            },
        },
        "headline": {
            "recession_prob_12m": forecast["latest_prob"],
            "recession_prob_delta_3m": forecast["delta_3m"],
            "regime": forecast["regime"],
            "composite_stress": model_out["composite_latest"],
            "composite_delta_3m": model_out["composite_delta_3m"],
            "latest_real_gdp_pct": next(
                (v for v in reversed(structural_50y["real_gdp_growth"]) if v is not None), None
            ),
            "latest_gdp_deflator_pct": next(
                (v for v in reversed(structural_50y["gdp_deflator"]) if v is not None), None
            ),
            "latest_nbs_pmi": _latest_meta(all_series.get("nbs_pmi_mfg"), 1),
            "latest_caixin_pmi": _latest_meta(all_series.get("caixin_pmi_mfg"), 1),
            "latest_property_yoy": _latest_meta(all_series.get("bis_nom_house_price_yoy"), 2),
            "latest_cgb_10y": _latest_meta(all_series.get("cgb_10y"), 2),
            "latest_oecd_cli": _latest_meta(all_series.get("oecd_cli"), 2),
        },
        "pillars": model_out["pillar_summary"],
        "historical_downturns": HISTORICAL_DOWNTURNS,
        "timeline": {
            "dates": [d.strftime("%Y-%m") for d in model_out["composite_monthly"].index],
            "composite_stress": [
                round(float(v), 1) if pd.notna(v) else None
                for v in model_out["composite_monthly"].values
            ],
            "recession_prob_12m": [
                round(float(v), 1) if pd.notna(v) else None
                for v in forecast["prob_series"].values
            ],
            "pillar_scores": {
                p["id"]: [
                    round(float(v), 1) if pd.notna(v) else None
                    for v in pillar_df[p["id"]].values
                ]
                for p in PILLARS
            },
        },
        "model": {
            "metrics": forecast["metrics"],
            "coefficients": forecast["coefficients"],
        },
        "indicators": indicator_charts,
        "structural_50y": structural_50y,
        "audit": audit_log,
    }

    output_path = out_dir / "dashboard_data.json"
    output_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")

    print(
        f"Done! Wrote {output_path} ({output_path.stat().st_size / 1024:.1f} KB) | "
        f"12M Recession Prob: {forecast['latest_prob']}% ({forecast['regime']['label']}) | "
        f"Composite Stress: {model_out['composite_latest']}/100 | "
        f"Sources: {live_count} live, {cached_count} cached / {total_count} total | "
        f"Model ROC-AUC: {forecast['metrics']['roc_auc']}"
    )
    return output_path

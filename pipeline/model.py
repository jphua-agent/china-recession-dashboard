"""Derived macro metrics, 6-pillar stress scoring, and 12-month recession probability model."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from pipeline.config import HISTORICAL_DOWNTURNS, PILLARS, START_YEAR


def _norm_cdf(x: np.ndarray | float) -> np.ndarray | float:
    """Fast normal CDF using math.erf (no SciPy dependency)."""
    if isinstance(x, (int, float, np.floating)):
        return 0.5 * (1.0 + math.erf(float(x) / math.sqrt(2.0)))
    arr = np.asarray(x, dtype=float)
    vec_erf = np.vectorize(math.erf)
    return 0.5 * (1.0 + vec_erf(arr / math.sqrt(2.0)))


def _rolling_stress_score(
    s: pd.Series,
    direction: int,
    window: int = 120,
    min_periods: int = 24,
    anchor: float | None = None,
    anchor_scale: float | None = None,
) -> pd.Series:
    """Map an economic indicator into a 0-100 stress score (higher = more recession stress).

    Combines a rolling 10-year Z-score (adapts to China's secular growth shift) with an
    optional structural anchor (e.g., PMI = 50, PPI = 0%, CLI = 100, Property YoY = 0%)
    so absolute contractions always register elevated stress even after prolonged slumps.
    """
    if s is None or len(s.dropna()) < 6:
        return pd.Series(dtype=float)

    s = s.sort_index().astype(float)
    roll_mean = s.rolling(window=window, min_periods=min_periods).mean()
    roll_std = s.rolling(window=window, min_periods=min_periods).std()
    # Backfill early observations with expanding stats
    exp_mean = s.expanding(min_periods=6).mean()
    exp_std = s.expanding(min_periods=6).std()
    mean = roll_mean.fillna(exp_mean)
    std = roll_std.fillna(exp_std).replace(0, np.nan).bfill().fillna(1.0)

    z_rel = ((s - mean) / std).clip(-3.0, 3.0) * direction

    if anchor is not None and anchor_scale is not None and anchor_scale > 0:
        z_abs = ((s - anchor) / anchor_scale).clip(-3.0, 3.0) * direction
        z = 0.55 * z_abs + 0.45 * z_rel
    else:
        z = z_rel

    scores = pd.Series(_norm_cdf(z.values) * 100.0, index=s.index)
    return scores.clip(2.0, 98.0)


def _to_monthly(s: pd.Series, max_ffill: int = 4) -> pd.Series:
    """Reindex a quarterly or monthly series onto a clean month-start index."""
    if s is None or len(s.dropna()) == 0:
        return pd.Series(dtype=float)
    s = s.dropna().sort_index()
    s.index = s.index.to_period("M").to_timestamp()
    s = s.groupby(level=0).last()
    full_idx = pd.date_range(s.index[0], s.index[-1], freq="MS")
    return s.reindex(full_idx).ffill(limit=max_ffill)


def compute_derived_series(raw: dict[str, pd.Series]) -> dict[str, pd.Series]:
    """Compute high-signal leading macro derivatives from raw Tier-1 and Tier-2 feeds."""
    derived: dict[str, pd.Series] = {}

    # 1. BIS Credit Impulse (% of GDP, YoY change in 4Q credit flow / implied nominal GDP)
    cred = raw.get("bis_private_credit_rmb", pd.Series(dtype=float)).dropna().sort_index()
    cred_gdp = raw.get("bis_private_credit_gdp", pd.Series(dtype=float)).dropna().sort_index()
    if len(cred) >= 12 and len(cred_gdp) >= 12:
        df_c = pd.DataFrame({"cred": cred, "pct_gdp": cred_gdp}).dropna()
        df_c["implied_gdp"] = df_c["cred"] / (df_c["pct_gdp"] / 100.0)
        df_c["flow_4q"] = df_c["cred"].diff(4)
        df_c["flow_pct_gdp"] = (df_c["flow_4q"] / df_c["implied_gdp"]) * 100.0
        df_c["credit_impulse"] = df_c["flow_pct_gdp"].diff(4)
        derived["credit_impulse_bis"] = df_c["credit_impulse"].dropna()

    # 2. Household Credit YoY %
    hh = raw.get("bis_household_credit_rmb", pd.Series(dtype=float)).dropna().sort_index()
    if len(hh) >= 6:
        derived["household_credit_yoy"] = (hh.pct_change(4) * 100.0).dropna()

    # 3. M1 - M2 Scissors Gap (pp)
    m1 = raw.get("m1_yoy", pd.Series(dtype=float)).dropna().sort_index()
    m2 = raw.get("m2_yoy", pd.Series(dtype=float)).dropna().sort_index()
    if len(m1) > 0 and len(m2) > 0:
        df_m = pd.DataFrame({"m1": m1, "m2": m2}).dropna()
        derived["m1_m2_scissors"] = (df_m["m1"] - df_m["m2"]).dropna()

    # 4. Monthly TSF Credit Flow YoY Momentum (12M rolling sum YoY %)
    tsf = raw.get("tsf_flow_rmb", pd.Series(dtype=float)).dropna().sort_index()
    if len(tsf) >= 24:
        tsf_12m = tsf.rolling(12).sum()
        derived["tsf_12m_yoy"] = (tsf_12m.pct_change(12) * 100.0).dropna()

    # 5. BIS Real Residential Property YoY %
    real_hp = raw.get("bis_real_house_price", pd.Series(dtype=float)).dropna().sort_index()
    if len(real_hp) >= 6:
        derived["bis_real_house_yoy"] = (real_hp.pct_change(4) * 100.0).dropna()

    # 6. Merchandise Imports & Exports YoY % (3M smoothed to filter Lunar New Year shifts)
    imp = raw.get("imports_usd", pd.Series(dtype=float)).dropna().sort_index()
    exp = raw.get("exports_usd", pd.Series(dtype=float)).dropna().sort_index()
    if len(imp) >= 15:
        imp_3m = imp.rolling(3).mean()
        derived["imports_yoy"] = (imp_3m.pct_change(12) * 100.0).dropna()
    if len(exp) >= 15:
        exp_3m = exp.rolling(3).mean()
        derived["exports_yoy"] = (exp_3m.pct_change(12) * 100.0).dropna()
    if len(imp) > 0 and len(exp) > 0:
        df_t = pd.DataFrame({"exp": exp, "imp": imp}).dropna()
        derived["trade_balance_usd"] = (df_t["exp"] - df_t["imp"]).dropna()

    # 7. USD/CNY 12M % Change (positive = CNY depreciation)
    fx = raw.get("usdcny", pd.Series(dtype=float)).dropna().sort_index()
    if len(fx) >= 13:
        derived["usdcny_yoy"] = (fx.pct_change(12) * 100.0).dropna()

    # 8. Copper 12M % Change & China Equities 12M % Change
    cop = raw.get("copper_price", pd.Series(dtype=float)).dropna().sort_index()
    if len(cop) >= 13:
        derived["copper_yoy"] = (cop.pct_change(12) * 100.0).dropna()

    eq = raw.get("china_equities", pd.Series(dtype=float)).dropna().sort_index()
    if len(eq) >= 13:
        derived["equities_yoy"] = (eq.pct_change(12) * 100.0).dropna()

    # 9. 10Y CGB Yield 12M Change (bp -> pp; sharp yield drops reflect deflation expectations)
    cgb = raw.get("cgb_10y", pd.Series(dtype=float)).dropna().sort_index()
    if len(cgb) >= 13:
        derived["cgb_10y_12m_chg"] = cgb.diff(12).dropna()

    return derived


def _roc_auc(y_true: np.ndarray, y_score: np.ndarray) -> float:
    """Compute ROC-AUC in pure NumPy."""
    pos = y_score[y_true == 1]
    neg = y_score[y_true == 0]
    if len(pos) == 0 or len(neg) == 0:
        return 0.5
    # Mann-Whitney U statistic
    diff = pos[:, None] - neg[None, :]
    auc = (np.sum(diff > 0) + 0.5 * np.sum(diff == 0)) / (len(pos) * len(neg))
    return float(auc)


def fit_recession_model(
    pillar_df: pd.DataFrame,
    oecd_cli: pd.Series,
) -> dict[str, Any]:
    """Fit an interpretable L2-regularized non-negative logistic model for 12M growth recession."""
    pillar_ids = [p["id"] for p in PILLARS]
    weights_prior = np.array([p["weight"] for p in PILLARS], dtype=float)

    # Construct monthly binary target: does a growth-recession occur in [t+1, t+12]?
    dates = pillar_df.index
    in_downturn = pd.Series(0, index=dates, dtype=int)
    for ep in HISTORICAL_DOWNTURNS:
        mask = (dates >= pd.Timestamp(ep["start"])) & (dates <= pd.Timestamp(ep["end"]))
        in_downturn.loc[mask] = 1

    # Also tag objective CLI contraction episodes (< 98.5 for 3+ consecutive months)
    if len(oecd_cli) > 0:
        cli_aligned = oecd_cli.reindex(dates)
        cli_low = (cli_aligned < 98.5).astype(int)
        cli_3m = (cli_low.rolling(3, min_periods=3).sum() >= 3).astype(int)
        in_downturn = ((in_downturn == 1) | (cli_3m == 1)).astype(int)

    # Forward 12-month horizon label (y_t = 1 if downturn in next 1..12 months)
    y_fwd = pd.Series(np.nan, index=dates)
    vals = in_downturn.values
    for i in range(len(vals) - 12):
        y_fwd.iloc[i] = 1.0 if np.any(vals[i + 1 : i + 13] == 1) else 0.0

    # Prepare standardized pillar matrix centered at neutral score 50
    X_full = pd.DataFrame(index=dates)
    for pid in pillar_ids:
        col = pillar_df[pid] if pid in pillar_df.columns else pd.Series(50.0, index=dates)
        X_full[pid] = (col.fillna(50.0) - 50.0) / 20.0

    # Train only from 1993 onwards where multi-pillar monthly coverage is rich, excluding last 12m
    train_mask = (dates >= pd.Timestamp("1993-01-01")) & y_fwd.notna()
    X_train = X_full.loc[train_mask].values
    y_train = y_fwd.loc[train_mask].values

    # Projected gradient ascent for L2-regularized logistic regression with economic prior
    # Ensures every pillar has non-negative beta (higher stress -> higher recession risk)
    n_samples, n_features = X_train.shape
    l2_lambda = 40.0  # Shrinkage toward structural economic prior for balanced attribution
    prior_beta = weights_prior * 3.8  # Scale prior weights to logit sensitivity

    w = prior_beta.copy()
    b = -0.85
    lr = 0.06
    for _ in range(600):
        logits = np.clip(X_train @ w + b, -15.0, 15.0)
        probs = 1.0 / (1.0 + np.exp(-logits))
        err = probs - y_train
        grad_w = (X_train.T @ err) / n_samples + (l2_lambda / n_samples) * (w - prior_beta)
        grad_b = float(np.mean(err))
        w = np.maximum(0.20, w - lr * grad_w)  # Non-negative monotonicity floor
        b = b - lr * grad_b

    # Compute predicted 12M recession probabilities across all dates
    all_logits = np.clip(X_full.values @ w + b, -15.0, 15.0)
    all_probs = (1.0 / (1.0 + np.exp(-all_logits))) * 100.0
    prob_series = pd.Series(all_probs, index=dates)

    # Validation metrics on training set
    train_probs = prob_series.loc[train_mask].values / 100.0
    auc = _roc_auc(y_train, train_probs)
    brier = float(np.mean((train_probs - y_train) ** 2))

    # Latest probability & 3-month change
    latest_prob = float(prob_series.iloc[-1])
    prev_3m_prob = float(prob_series.iloc[-4]) if len(prob_series) >= 4 else latest_prob
    delta_3m = latest_prob - prev_3m_prob

    # Pillar attribution at latest month (logit contribution)
    latest_x = X_full.iloc[-1].values
    contributions = []
    for i, p in enumerate(PILLARS):
        contributions.append(
            {
                "id": p["id"],
                "name": p["name"],
                "short": p["short"],
                "beta": round(float(w[i]), 4),
                "latest_score": round(float(pillar_df[p["id"]].iloc[-1]), 1),
                "logit_contribution": round(float(w[i] * latest_x[i]), 3),
            }
        )

    return {
        "prob_series": prob_series,
        "downturn_flag": in_downturn,
        "latest_prob": round(latest_prob, 1),
        "delta_3m": round(delta_3m, 1),
        "regime": classify_regime(latest_prob),
        "metrics": {
            "roc_auc": round(auc, 3),
            "brier_score": round(brier, 3),
            "train_months": int(n_samples),
            "downturn_base_rate_pct": round(float(np.mean(y_train) * 100.0), 1),
        },
        "coefficients": {
            "intercept": round(float(b), 4),
            "scale_center": 50.0,
            "scale_divisor": 20.0,
            "pillars": contributions,
        },
    }


def classify_regime(prob_pct: float) -> dict[str, str]:
    if prob_pct >= 65.0:
        return {
            "label": "Recession Alert",
            "level": "high",
            "summary": "Multiple leading pillars indicate high probability of a growth recession or persistent deflationary downturn over the next 12 months.",
        }
    if prob_pct >= 45.0:
        return {
            "label": "Elevated Slowdown Risk",
            "level": "elevated",
            "summary": "Broad macro stress across domestic demand and property signals heightened vulnerability to a below-trend growth slump.",
        }
    if prob_pct >= 25.0:
        return {
            "label": "Late-Cycle Watch",
            "level": "moderate",
            "summary": "Mixed signals across credit, property, and external trade warrant close monitoring for further deterioration.",
        }
    return {
        "label": "Expansionary / Benign",
        "level": "low",
        "summary": "Leading credit, activity, and market indicators remain consistent with resilient trend expansion.",
    }


def build_macro_model(
    raw_monthly: dict[str, pd.Series],
    wb_annual: dict[str, dict[int, float]],
) -> dict[str, Any]:
    """Run full 50-year ETL transformation, pillar stress scoring, and forecasting model."""
    derived = compute_derived_series(raw_monthly)
    all_series = {**raw_monthly, **derived}

    # Determine latest available monthly date across core indicators
    latest_dates = [s.index.max() for s in all_series.values() if len(s) > 0]
    end_date = max(latest_dates) if latest_dates else pd.Timestamp("2026-11-01")
    # Unified monthly index from 1986-01 (when BIS/FX monthly data begins) to latest month
    monthly_idx = pd.date_range("1986-01-01", end_date, freq="MS")

    # Component stress specifications: (series_key, pillar, direction, anchor, anchor_scale)
    component_specs = [
        # Pillar 1: Credit & Liquidity
        ("credit_impulse_bis", "credit", -1, 0.0, 6.0),
        ("household_credit_yoy", "credit", -1, 8.0, 8.0),
        ("m1_m2_scissors", "credit", -1, -2.0, 5.0),
        ("tsf_12m_yoy", "credit", -1, 5.0, 12.0),
        # Pillar 2: Property Sector
        ("bis_nom_house_price_yoy", "property", -1, 0.0, 5.0),
        ("bis_real_house_yoy", "property", -1, 0.0, 5.0),
        ("tier1_existing_house_yoy", "property", -1, 0.0, 6.0),
        # Pillar 3: Business Activity
        ("oecd_cli", "activity", -1, 100.0, 1.5),
        ("mfg_confidence", "activity", -1, 0.0, 2.0),
        ("nbs_pmi_mfg", "activity", -1, 50.0, 1.5),
        ("caixin_pmi_mfg", "activity", -1, 50.0, 1.5),
        # Pillar 4: Deflation & Prices
        ("ppi_yoy", "deflation", -1, 0.0, 3.5),
        ("cpi_yoy", "deflation", -1, 1.5, 1.5),
        # Pillar 5: External Trade & FX
        ("imports_yoy", "trade_fx", -1, 4.0, 12.0),
        ("exports_yoy", "trade_fx", -1, 6.0, 12.0),
        ("usdcny_yoy", "trade_fx", 1, 0.0, 4.5),
        # Pillar 6: Sentiment & Markets
        ("consumer_conf", "markets", -1, 100.0, 8.0),
        ("cgb_10y_12m_chg", "markets", -1, 0.0, 0.5),
        ("equities_yoy", "markets", -1, 0.0, 22.0),
        ("copper_yoy", "markets", -1, 0.0, 20.0),
    ]

    # Compute component stress scores on monthly grid
    pillar_buckets: dict[str, list[pd.Series]] = {p["id"]: [] for p in PILLARS}
    for key, pillar_id, direction, anchor, anchor_scale in component_specs:
        s = all_series.get(key)
        if s is None or len(s.dropna()) < 6:
            continue
        # Quarterly series get forward-filled up to 9 months (accounts for BIS publication lag)
        is_quarterly = key in (
            "credit_impulse_bis",
            "household_credit_yoy",
            "bis_nom_house_price_yoy",
            "bis_real_house_yoy",
        )
        s_m = _to_monthly(s, max_ffill=9 if is_quarterly else 4).reindex(monthly_idx)
        # Carry forward last reading up to 9 months at tail so BIS lag doesn't drop pillar
        s_m = s_m.ffill(limit=9 if is_quarterly else 4)
        score = _rolling_stress_score(
            s_m, direction=direction, anchor=anchor, anchor_scale=anchor_scale
        )
        pillar_buckets[pillar_id].append(score)

    # Aggregate pillar scores (mean of available components per month)
    pillar_df = pd.DataFrame(index=monthly_idx)
    for p in PILLARS:
        pid = p["id"]
        if pillar_buckets[pid]:
            comp_df = pd.concat(pillar_buckets[pid], axis=1)
            pillar_df[pid] = comp_df.mean(axis=1)
        else:
            pillar_df[pid] = np.nan

    # Dynamic weighted composite macro stress index (0-100)
    weights_map = {p["id"]: p["weight"] for p in PILLARS}
    comp_vals = []
    for dt, row in pillar_df.iterrows():
        avail = row.dropna()
        if len(avail) == 0:
            comp_vals.append(np.nan)
        else:
            w_sum = sum(weights_map[k] for k in avail.index)
            comp_vals.append(sum(avail[k] * weights_map[k] for k in avail.index) / w_sum)
    composite_monthly = pd.Series(comp_vals, index=monthly_idx).interpolate(limit=2)

    # Fit 12M recession probability forecasting model
    oecd_cli_m = _to_monthly(all_series.get("oecd_cli", pd.Series(dtype=float)), max_ffill=3)
    forecast = fit_recession_model(pillar_df, oecd_cli_m)

    # Build 50-year annual structural dataset (1976 -> latest year)
    current_year = int(end_date.year)
    years_50 = list(range(START_YEAR, current_year + 1))

    # Annualize composite stress & compute 1976-1985 historical proxy from World Bank GDP + Deflator
    wb_gdp = wb_annual.get("wb_real_gdp_growth", {})
    wb_defl = wb_annual.get("wb_gdp_deflator", {})
    annual_stress: dict[int, float | None] = {}
    comp_ann = composite_monthly.resample("YS").mean()
    comp_ann_map = {idx.year: float(v) for idx, v in comp_ann.dropna().items()}

    gdp_series_wb = pd.Series(
        [wb_gdp.get(y, np.nan) for y in years_50],
        index=pd.to_datetime([f"{y}-01-01" for y in years_50]),
    )
    defl_series_wb = pd.Series(
        [wb_defl.get(y, np.nan) for y in years_50],
        index=pd.to_datetime([f"{y}-01-01" for y in years_50]),
    )
    wb_stress_gdp = _rolling_stress_score(gdp_series_wb, direction=-1, window=15, min_periods=5, anchor=6.0, anchor_scale=3.0)
    wb_stress_defl = _rolling_stress_score(defl_series_wb, direction=-1, window=15, min_periods=5, anchor=2.0, anchor_scale=3.0)
    wb_stress_proxy = (0.65 * wb_stress_gdp + 0.35 * wb_stress_defl).dropna()

    for y in years_50:
        if y in comp_ann_map and y >= 1990:
            annual_stress[y] = round(comp_ann_map[y], 1)
        elif pd.Timestamp(f"{y}-01-01") in wb_stress_proxy.index:
            annual_stress[y] = round(float(wb_stress_proxy.loc[pd.Timestamp(f"{y}-01-01")]), 1)
        else:
            annual_stress[y] = None

    # Build latest pillar summary cards
    pillar_summary = []
    for p in PILLARS:
        pid = p["id"]
        s = pillar_df[pid].dropna()
        cur = float(s.iloc[-1]) if len(s) else 50.0
        prev3 = float(s.iloc[-4]) if len(s) >= 4 else cur
        status = (
            "alert" if cur >= 68 else "caution" if cur >= 55 else "neutral" if cur >= 42 else "healthy"
        )
        pillar_summary.append(
            {
                "id": pid,
                "name": p["name"],
                "short": p["short"],
                "weight_pct": int(round(p["weight"] * 100)),
                "lead_months": p["lead_months"],
                "description": p["description"],
                "score": round(cur, 1),
                "delta_3m": round(cur - prev3, 1),
                "status": status,
            }
        )

    latest_composite = float(composite_monthly.dropna().iloc[-1])
    prev3_composite = (
        float(composite_monthly.dropna().iloc[-4])
        if len(composite_monthly.dropna()) >= 4
        else latest_composite
    )

    return {
        "as_of_month": end_date.strftime("%Y-%m"),
        "composite_latest": round(latest_composite, 1),
        "composite_delta_3m": round(latest_composite - prev3_composite, 1),
        "composite_monthly": composite_monthly,
        "pillar_df": pillar_df,
        "pillar_summary": pillar_summary,
        "forecast": forecast,
        "all_series": all_series,
        "years_50": years_50,
        "annual_stress": annual_stress,
    }

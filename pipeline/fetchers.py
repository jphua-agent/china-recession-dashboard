"""Data fetchers for Tier 1 (FRED, World Bank) and Tier 2 (AkShare) with caching."""

from __future__ import annotations

import io
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import requests

from pipeline.config import FRED_SERIES, START_YEAR, WORLD_BANK_SERIES

HTTP_HEADERS = {
    "User-Agent": "ChinaRecessionDashboard/1.0 (Automated Weekly Macro Pipeline)"
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_cn_month(val: Any) -> pd.Timestamp | pd.NaT:
    """Parse Chinese month strings like '2026年10月份' or '202604' into month-start Timestamp."""
    s = str(val).strip()
    m = re.match(r"^(\d{4})年(\d{1,2})月", s)
    if m:
        return pd.Timestamp(year=int(m.group(1)), month=int(m.group(2)), day=1)
    m2 = re.match(r"^(\d{4})(\d{2})$", s)
    if m2:
        return pd.Timestamp(year=int(m2.group(1)), month=int(m2.group(2)), day=1)
    ts = pd.to_datetime(s, errors="coerce")
    if pd.isna(ts):
        return pd.NaT
    return pd.Timestamp(year=ts.year, month=ts.month, day=1)


def _series_to_records(s: pd.Series) -> list[list[Any]]:
    s = s.dropna().sort_index()
    return [[idx.strftime("%Y-%m-%d"), round(float(v), 4)] for idx, v in s.items()]


def _records_to_series(records: list[list[Any]]) -> pd.Series:
    if not records:
        return pd.Series(dtype=float)
    idx = pd.to_datetime([r[0] for r in records])
    vals = [float(r[1]) for r in records]
    return pd.Series(vals, index=idx).sort_index()


def _save_cache(cache_dir: Path, key: str, series_map: dict[str, pd.Series], meta: dict[str, Any]) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "cached_at": _now_iso(),
        "meta": meta,
        "series": {k: _series_to_records(v) for k, v in series_map.items()},
    }
    (cache_dir / f"{key}.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _load_cache(cache_dir: Path, key: str) -> tuple[dict[str, pd.Series], dict[str, Any]] | None:
    path = cache_dir / f"{key}.json"
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        series_map = {k: _records_to_series(v) for k, v in payload.get("series", {}).items()}
        return series_map, payload.get("meta", {})
    except Exception:
        return None


def fetch_fred_series(fred_id: str, retries: int = 3) -> pd.Series:
    """Fetch a single FRED series via direct CSV endpoint (no API key required)."""
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={fred_id}"
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            resp = requests.get(url, timeout=15)
            resp.raise_for_status()
            df = pd.read_csv(io.StringIO(resp.text))
            date_col, val_col = df.columns[0], df.columns[1]
            df[date_col] = pd.to_datetime(df[date_col], errors="coerce")
            df[val_col] = pd.to_numeric(df[val_col], errors="coerce")
            df = df.dropna(subset=[date_col, val_col]).sort_values(date_col)
            s = pd.Series(df[val_col].values, index=df[date_col])
            s = s[s.index >= f"{START_YEAR}-01-01"]
            return s
        except Exception as exc:
            last_err = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"FRED fetch failed for {fred_id}: {last_err}")


def fetch_all_fred(cache_dir: Path) -> tuple[dict[str, pd.Series], list[dict[str, Any]]]:
    """Fetch all Tier-1 FRED series with monthly resampling for daily series and cache fallback."""
    results: dict[str, pd.Series] = {}
    audit: list[dict[str, Any]] = []

    for key, spec in FRED_SERIES.items():
        fred_id = spec["fred_id"]
        status = "live"
        note = ""
        try:
            s = fetch_fred_series(fred_id)
            if key in ("imports_usd", "exports_usd"):
                s = s / 1e9  # Convert USD to USD Billions
            if key == "usdcny":
                # Resample daily FX to month-start average for uniform macro alignment
                s = s.resample("MS").mean().dropna()
            else:
                # Normalize timestamps to month-start
                s.index = s.index.to_period("M").to_timestamp()
                s = s.groupby(level=0).last()
            _save_cache(cache_dir, f"fred_{key}", {key: s}, {"source_id": fred_id})
        except Exception as exc:
            cached = _load_cache(cache_dir, f"fred_{key}")
            if cached and key in cached[0] and len(cached[0][key]) > 0:
                s = cached[0][key]
                status = "cached"
                note = f"Fallback to cached snapshot ({exc})"
            else:
                s = pd.Series(dtype=float)
                status = "unavailable"
                note = str(exc)

        results[key] = s
        audit.append(
            {
                "id": key,
                "name": spec["name"],
                "pillar": spec["pillar"],
                "tier": "Tier 1",
                "source": spec["source"],
                "series_id": fred_id,
                "freq": spec["freq"],
                "status": status,
                "observations": int(len(s)),
                "start_date": s.index[0].strftime("%Y-%m") if len(s) else None,
                "end_date": s.index[-1].strftime("%Y-%m") if len(s) else None,
                "latest_value": round(float(s.iloc[-1]), 3) if len(s) else None,
                "unit": spec["unit"],
                "note": note,
            }
        )
    return results, audit


def fetch_world_bank(cache_dir: Path) -> tuple[dict[str, dict[int, float]], list[dict[str, Any]]]:
    """Fetch 50-year World Bank annual indicators (1976–present)."""
    results: dict[str, dict[int, float]] = {}
    audit: list[dict[str, Any]] = []
    current_year = datetime.now(timezone.utc).year

    for key, spec in WORLD_BANK_SERIES.items():
        code = spec["indicator"]
        scale = spec.get("scale", 1.0)
        status = "live"
        note = ""
        url = (
            f"https://api.worldbank.org/v2/country/CHN/indicator/{code}"
            f"?format=json&per_page=100&date={START_YEAR}:{current_year}"
        )
        year_map: dict[int, float] = {}
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                resp = requests.get(url, timeout=25)
                resp.raise_for_status()
                payload = resp.json()
                rows = payload[1] if isinstance(payload, list) and len(payload) > 1 and payload[1] else []
                for row in rows:
                    if row.get("value") is not None:
                        year_map[int(row["date"])] = round(float(row["value"]) * scale, 4)
                s = pd.Series(
                    [year_map[y] for y in sorted(year_map)],
                    index=pd.to_datetime([f"{y}-01-01" for y in sorted(year_map)]),
                )
                _save_cache(cache_dir, f"wb_{key}", {key: s}, {"source_id": code})
                last_exc = None
                break
            except Exception as exc:
                last_exc = exc
                if attempt + 1 < 3:
                    time.sleep(2.0 * (attempt + 1))

        if last_exc is not None:
            cached = _load_cache(cache_dir, f"wb_{key}")
            if cached and key in cached[0] and len(cached[0][key]) > 0:
                s = cached[0][key]
                year_map = {idx.year: round(float(v), 4) for idx, v in s.items()}
                status = "cached"
                note = f"Fallback to cached snapshot ({last_exc})"
            else:
                status = "unavailable"
                note = str(last_exc)

        results[key] = year_map
        years = sorted(year_map.keys())
        audit.append(
            {
                "id": key,
                "name": spec["name"],
                "pillar": "structural",
                "tier": "Tier 1",
                "source": spec["source"],
                "series_id": code,
                "freq": "Annual (50Y)",
                "status": status,
                "observations": len(years),
                "start_date": str(years[0]) if years else None,
                "end_date": str(years[-1]) if years else None,
                "latest_value": round(year_map[years[-1]], 2) if years else None,
                "unit": spec["unit"],
                "note": note,
            }
        )
    return results, audit


def _run_akshare_extractor(
    cache_dir: Path,
    cache_key: str,
    extractor,
    specs: list[dict[str, Any]],
    retries: int = 2,
) -> tuple[dict[str, pd.Series], list[dict[str, Any]]]:
    """Run an AkShare extractor with retry and automatic per-group cache fallback."""
    status = "live"
    note = ""
    series_map: dict[str, pd.Series] = {}
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            series_map = extractor()
            if not series_map or all(len(v) == 0 for v in series_map.values()):
                raise ValueError("Empty response from AkShare")
            _save_cache(cache_dir, f"ak_{cache_key}", series_map, {"extractor": cache_key})
            last_exc = None
            break
        except Exception as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(2.0)

    if last_exc is not None:
        cached = _load_cache(cache_dir, f"ak_{cache_key}")
        if cached and cached[0]:
            series_map = cached[0]
            status = "cached"
            note = f"Tier-2 cached fallback ({type(last_exc).__name__})"
        else:
            series_map = {sp["id"]: pd.Series(dtype=float) for sp in specs}
            status = "unavailable"
            note = f"{type(last_exc).__name__}: {str(last_exc)[:100]}"

    audit_rows: list[dict[str, Any]] = []
    for sp in specs:
        s = series_map.get(sp["id"], pd.Series(dtype=float)).dropna().sort_index()
        series_map[sp["id"]] = s
        audit_rows.append(
            {
                "id": sp["id"],
                "name": sp["name"],
                "pillar": sp["pillar"],
                "tier": "Tier 2",
                "source": sp["source"],
                "series_id": sp["series_id"],
                "freq": sp["freq"],
                "status": status if len(s) else "unavailable",
                "observations": int(len(s)),
                "start_date": s.index[0].strftime("%Y-%m") if len(s) else None,
                "end_date": s.index[-1].strftime("%Y-%m") if len(s) else None,
                "latest_value": round(float(s.iloc[-1]), 3) if len(s) else None,
                "unit": sp["unit"],
                "note": note,
            }
        )
    return series_map, audit_rows


def fetch_all_akshare(cache_dir: Path) -> tuple[dict[str, pd.Series], list[dict[str, Any]]]:
    """Fetch China-native monthly/daily Tier-2 series via AkShare 1.20+ with cache fallback."""
    try:
        import akshare as ak
    except ImportError:
        ak = None

    all_series: dict[str, pd.Series] = {}
    all_audit: list[dict[str, Any]] = []

    def _extract_money() -> dict[str, pd.Series]:
        df = ak.macro_china_money_supply_em()
        df["dt"] = df["月份"].map(_parse_cn_month)
        df = df.dropna(subset=["dt"]).sort_values("dt")
        m1_yoy = pd.to_numeric(df["货币(M1)-同比增长"], errors="coerce")
        m2_yoy = pd.to_numeric(df["货币和准货币(M2)-同比增长"], errors="coerce")
        s_m1 = pd.Series(m1_yoy.values, index=df["dt"]).dropna().groupby(level=0).last()
        s_m2 = pd.Series(m2_yoy.values, index=df["dt"]).dropna().groupby(level=0).last()
        return {"m1_yoy": s_m1, "m2_yoy": s_m2}

    s_map, aud = _run_akshare_extractor(
        cache_dir,
        "money_supply",
        _extract_money,
        [
            {
                "id": "m1_yoy",
                "name": "M1 Narrow Money Supply (YoY %)",
                "pillar": "credit",
                "source": "AkShare / PBOC",
                "series_id": "macro_china_money_supply_em",
                "freq": "Monthly",
                "unit": "% YoY",
            },
            {
                "id": "m2_yoy",
                "name": "M2 Broad Money Supply (YoY %)",
                "pillar": "credit",
                "source": "AkShare / PBOC",
                "series_id": "macro_china_money_supply_em",
                "freq": "Monthly",
                "unit": "% YoY",
            },
        ],
    )
    all_series.update(s_map)
    all_audit.extend(aud)

    def _extract_tsf() -> dict[str, pd.Series]:
        df = ak.macro_china_social_financing()
        df["dt"] = df["月份"].map(_parse_cn_month)
        df = df.dropna(subset=["dt"]).sort_values("dt")
        vals = pd.to_numeric(df["社会融资规模增量"], errors="coerce") / 10.0  # 亿元 -> RMB Bn
        s = pd.Series(vals.values, index=df["dt"]).dropna().groupby(level=0).last()
        return {"tsf_flow_rmb": s}

    s_map, aud = _run_akshare_extractor(
        cache_dir,
        "tsf",
        _extract_tsf,
        [
            {
                "id": "tsf_flow_rmb",
                "name": "Total Social Financing Monthly Flow",
                "pillar": "credit",
                "source": "AkShare / PBOC",
                "series_id": "macro_china_social_financing",
                "freq": "Monthly",
                "unit": "RMB Billions",
            }
        ],
    )
    all_series.update(s_map)
    all_audit.extend(aud)

    def _extract_nbs_pmi() -> dict[str, pd.Series]:
        df = ak.macro_china_pmi()
        df["dt"] = df["月份"].map(_parse_cn_month)
        df = df.dropna(subset=["dt"]).sort_values("dt")
        mfg = pd.to_numeric(df["制造业-指数"], errors="coerce")
        non_mfg = pd.to_numeric(df["非制造业-指数"], errors="coerce")
        return {
            "nbs_pmi_mfg": pd.Series(mfg.values, index=df["dt"]).dropna().groupby(level=0).last(),
            "nbs_pmi_nonmfg": pd.Series(non_mfg.values, index=df["dt"]).dropna().groupby(level=0).last(),
        }

    s_map, aud = _run_akshare_extractor(
        cache_dir,
        "nbs_pmi",
        _extract_nbs_pmi,
        [
            {
                "id": "nbs_pmi_mfg",
                "name": "NBS Official Manufacturing PMI",
                "pillar": "activity",
                "source": "AkShare / NBS",
                "series_id": "macro_china_pmi",
                "freq": "Monthly",
                "unit": "Index (50 = neutral)",
            },
            {
                "id": "nbs_pmi_nonmfg",
                "name": "NBS Official Non-Manufacturing PMI",
                "pillar": "activity",
                "source": "AkShare / NBS",
                "series_id": "macro_china_pmi",
                "freq": "Monthly",
                "unit": "Index (50 = neutral)",
            },
        ],
    )
    all_series.update(s_map)
    all_audit.extend(aud)

    def _extract_caixin_pmi() -> dict[str, pd.Series]:
        df_m = ak.macro_china_pmi_manufacturing_cx()
        df_m["dt"] = df_m["日期"].map(_parse_cn_month)
        df_m = df_m.dropna(subset=["dt"]).sort_values("dt")
        s_mfg = pd.Series(
            pd.to_numeric(df_m["制造业PMI"], errors="coerce").values, index=df_m["dt"]
        ).dropna().groupby(level=0).last()

        df_s = ak.macro_china_pmi_services_cx()
        df_s["dt"] = df_s["日期"].map(_parse_cn_month)
        df_s = df_s.dropna(subset=["dt"]).sort_values("dt")
        s_srv = pd.Series(
            pd.to_numeric(df_s["服务业PMI"], errors="coerce").values, index=df_s["dt"]
        ).dropna().groupby(level=0).last()
        return {"caixin_pmi_mfg": s_mfg, "caixin_pmi_srv": s_srv}

    s_map, aud = _run_akshare_extractor(
        cache_dir,
        "caixin_pmi",
        _extract_caixin_pmi,
        [
            {
                "id": "caixin_pmi_mfg",
                "name": "Caixin / S&P Manufacturing PMI",
                "pillar": "activity",
                "source": "AkShare / Caixin",
                "series_id": "macro_china_pmi_manufacturing_cx",
                "freq": "Monthly",
                "unit": "Index (50 = neutral)",
            },
            {
                "id": "caixin_pmi_srv",
                "name": "Caixin / S&P Services PMI",
                "pillar": "activity",
                "source": "AkShare / Caixin",
                "series_id": "macro_china_pmi_services_cx",
                "freq": "Monthly",
                "unit": "Index (50 = neutral)",
            },
        ],
    )
    all_series.update(s_map)
    all_audit.extend(aud)

    def _extract_ppi_cpi() -> dict[str, pd.Series]:
        df_p = ak.macro_china_ppi()
        df_p["dt"] = df_p["月份"].map(_parse_cn_month)
        df_p = df_p.dropna(subset=["dt"]).sort_values("dt")
        s_ppi = pd.Series(
            pd.to_numeric(df_p["当月同比增长"], errors="coerce").values, index=df_p["dt"]
        ).dropna().groupby(level=0).last()

        df_c = ak.macro_china_cpi()
        df_c["dt"] = df_c["月份"].map(_parse_cn_month)
        df_c = df_c.dropna(subset=["dt"]).sort_values("dt")
        s_cpi = pd.Series(
            pd.to_numeric(df_c["全国-同比增长"], errors="coerce").values, index=df_c["dt"]
        ).dropna().groupby(level=0).last()
        return {"ppi_yoy": s_ppi, "cpi_yoy": s_cpi}

    s_map, aud = _run_akshare_extractor(
        cache_dir,
        "ppi_cpi",
        _extract_ppi_cpi,
        [
            {
                "id": "ppi_yoy",
                "name": "Producer Price Index (PPI YoY %)",
                "pillar": "deflation",
                "source": "AkShare / NBS",
                "series_id": "macro_china_ppi",
                "freq": "Monthly",
                "unit": "% YoY",
            },
            {
                "id": "cpi_yoy",
                "name": "Consumer Price Index (CPI YoY %)",
                "pillar": "deflation",
                "source": "AkShare / NBS",
                "series_id": "macro_china_cpi",
                "freq": "Monthly",
                "unit": "% YoY",
            },
        ],
    )
    all_series.update(s_map)
    all_audit.extend(aud)

    def _extract_cgb_yield() -> dict[str, pd.Series]:
        df = ak.bond_zh_us_yield_em()
        df["dt"] = pd.to_datetime(df["日期"], errors="coerce")
        df = df.dropna(subset=["dt"]).sort_values("dt")
        y10 = pd.to_numeric(df["中国国债收益率10年"], errors="coerce")
        y2 = pd.to_numeric(df["中国国债收益率2年"], errors="coerce")
        s10 = pd.Series(y10.values, index=df["dt"]).dropna().resample("MS").mean().dropna()
        s2 = pd.Series(y2.values, index=df["dt"]).dropna().resample("MS").mean().dropna()
        spread = (s10 - s2).dropna()
        return {"cgb_10y": s10, "cgb_10y2y_spread": spread}

    s_map, aud = _run_akshare_extractor(
        cache_dir,
        "cgb_yield",
        _extract_cgb_yield,
        [
            {
                "id": "cgb_10y",
                "name": "10-Year China Gov Bond (CGB) Yield",
                "pillar": "markets",
                "source": "AkShare / ChinaBond",
                "series_id": "bond_zh_us_yield_em",
                "freq": "Daily (Monthly avg)",
                "unit": "%",
            },
            {
                "id": "cgb_10y2y_spread",
                "name": "China 10Y–2Y CGB Yield Spread",
                "pillar": "markets",
                "source": "AkShare / ChinaBond",
                "series_id": "bond_zh_us_yield_em",
                "freq": "Daily (Monthly avg)",
                "unit": "pp",
            },
        ],
    )
    all_series.update(s_map)
    all_audit.extend(aud)

    def _extract_tier1_housing() -> dict[str, pd.Series]:
        df = ak.macro_china_new_house_price()
        df["dt"] = df["日期"].map(_parse_cn_month)
        df = df.dropna(subset=["dt"]).sort_values("dt")
        existing_yoy = pd.to_numeric(df["二手住宅价格指数-同比"], errors="coerce") - 100.0
        new_yoy = pd.to_numeric(df["新建商品住宅价格指数-同比"], errors="coerce") - 100.0
        df["ex_yoy"] = existing_yoy
        df["new_yoy"] = new_yoy
        s_ex = df.groupby("dt")["ex_yoy"].mean().dropna()
        s_new = df.groupby("dt")["new_yoy"].mean().dropna()
        return {"tier1_existing_house_yoy": s_ex, "tier1_new_house_yoy": s_new}

    s_map, aud = _run_akshare_extractor(
        cache_dir,
        "tier1_housing",
        _extract_tier1_housing,
        [
            {
                "id": "tier1_existing_house_yoy",
                "name": "Tier-1 Existing Home Prices (Beijing/Shanghai YoY)",
                "pillar": "property",
                "source": "AkShare / NBS 70-City",
                "series_id": "macro_china_new_house_price",
                "freq": "Monthly",
                "unit": "% YoY",
            },
            {
                "id": "tier1_new_house_yoy",
                "name": "Tier-1 New Home Prices (Beijing/Shanghai YoY)",
                "pillar": "property",
                "source": "AkShare / NBS 70-City",
                "series_id": "macro_china_new_house_price",
                "freq": "Monthly",
                "unit": "% YoY",
            },
        ],
    )
    all_series.update(s_map)
    all_audit.extend(aud)

    return all_series, all_audit

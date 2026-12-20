#!/usr/bin/env python3
"""
Market Plumbing Thermometer (Microstructure Fragility Index - MPFI) — v2
FIN 556 (Fall 2026) — Group 8 — Phase A Prototype

Updates in v2:
  1. Native FIN_556_Results schema conversion (points/dollars -> bps) built in.
  2. Strictly causal EXPANDING baseline by default (fixes quiet-day over-ranking
     like Mar 24 > Apr 7 caused by a tight 10-day window).
  3. Zero-variance discrete spike handling (fixes CME Velocity Logic halts
     scoring 0.0 when prior days had zero halts).
  4. Pillar-by-pillar predictive regressions (P1..P5 individually) + Pure-Plumbing
     robustness check (excludes burst rate from P3 and controls for lagged bursts).
  5. Fig 4 significance shading uses day-clustered t-stats (t_cluster) for
     intraday tests.

Usage examples:
  python plumbing.py --data-dir box_results --out-dir plumbing_results_15m
  python plumbing.py --data-dir box_results --bucket-min 5 --out-dir plumbing_results_5m
  python plumbing.py --download-box
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
import warnings
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import optimize, stats

warnings.filterwarnings("ignore", category=RuntimeWarning)

# ---------------------------------------------------------------------------
# Constants & Baseline Reference Laws (from FIN 556 Baseline Report)
# ---------------------------------------------------------------------------
ET = ZoneInfo("America/New_York")
DEFAULT_BOX_RESULTS_FOLDER = "448977465034"

BASELINE_BETA = {
    "QQQ": 0.90,
    "TQQQ": 2.74,
    "SQQQ": -2.75,
}
CORE_INDEX_ETFS = ["QQQ", "TQQQ", "SQQQ"]
PERIPHERAL_ETFS = ["TSLL", "NVDL"]
SECONDARY_ETFS = ["NVDL", "TSLL", "SQQQ"]
ALL_LADDER = ["QQQ", "TQQQ", "SQQQ", "NVDA", "NVDL", "TSLA", "TSLL"]

PILLAR_COLS = [
    "p1_coupling_stress",
    "p2_speed_stress",
    "p3_toxicity_stress",
    "p4_venue_stress",
    "p5_halt_stress",
]
PILLAR_COLS_PURE = [
    "p1_coupling_stress",
    "p2_speed_stress",
    "p3_toxicity_pure",
    "p4_venue_stress",
    "p5_halt_stress",
]
PILLAR_LABELS = {
    "p1_coupling_stress": "P1: Coupling & Pass-Through",
    "p2_speed_stress": "P2: Speed & Peripheral Lag",
    "p3_toxicity_stress": "P3: Toxicity & Cascades",
    "p3_toxicity_pure": "P3-Pure: OFI & Cascades (No Rate)",
    "p4_venue_stress": "P4: IEX Venue Pullback",
    "p5_halt_stress": "P5: Halts & Reversals",
}


# ---------------------------------------------------------------------------
# Optional Box Download Helper (reuses box_pipeline.py without modifying it)
# ---------------------------------------------------------------------------
def download_results_from_box(data_dir: Path, folder_id: str, target_days: Optional[List[str]] = None) -> None:
    """Download missing bursts/reactions/volatility/days CSVs from Box results folder."""
    import box_pipeline as p

    data_dir.mkdir(parents=True, exist_ok=True)
    free_gb = shutil.disk_usage(data_dir).free / (1024 ** 3)
    min_gb = getattr(p, "MIN_FREE_GB", 20)
    if free_gb < min_gb:
        raise RuntimeError(f"Low disk space ({free_gb:.1f} GB free < {min_gb} GB minimum).")

    print(f"[Box] Connecting via box_pipeline.bu.Box() to folder {folder_id}...")
    box = p.bu.Box()

    wanted_re = re.compile(r"^(bursts|reactions)_(\d{8})\.csv$|^volatility\.csv$|^days\.csv$", re.I)
    downloaded = 0
    skipped = 0

    for rel_path, meta in p.walk(box, folder_id):
        name = meta.get("name", "")
        m = wanted_re.match(name)
        if not m:
            continue
        day_str = m.group(2)
        if target_days and day_str and day_str not in target_days:
            continue

        local_path = data_dir / day_str / name if day_str else data_dir / name
        local_path.parent.mkdir(parents=True, exist_ok=True)

        expected_size = int(meta.get("size", -1))
        if local_path.exists() and (expected_size < 0 or local_path.stat().st_size == expected_size):
            skipped += 1
            continue

        print(f"  Downloading {name} -> {local_path}")
        p.download(box, meta, local_path)
        downloaded += 1

    print(f"[Box] Complete: {downloaded} downloaded, {skipped} already local.")


# ---------------------------------------------------------------------------
# File Discovery & Flexible Schema Resolution
# ---------------------------------------------------------------------------
def discover_day_files(data_dir: Path, target_days: Optional[List[str]] = None) -> Dict[str, Dict[str, Path]]:
    """
    Find bursts_<YYYYMMDD>.csv and reactions_<YYYYMMDD>.csv anywhere under data_dir
    (works for nested box_results/YYYYMMDD/... or flat box_results/...).
    """
    if not data_dir.exists():
        raise FileNotFoundError(
            f"Data directory not found: {data_dir.resolve()}\n"
            f"Pass --data-dir <path> or --download-box to fetch from Box."
        )

    day_map: Dict[str, Dict[str, Path]] = {}
    pat = re.compile(r"^(bursts|reactions)_(\d{8})\.csv$", re.I)

    for fp in sorted(data_dir.rglob("*.csv")):
        m = pat.match(fp.name)
        if not m:
            continue
        kind = m.group(1).lower()
        day = m.group(2)
        if target_days and day not in target_days:
            continue
        if day in day_map and kind in day_map[day]:
            prev = str(day_map[day][kind]).lower()
            curr = str(fp).lower()
            if "fixed" in curr and "fixed" not in prev:
                day_map[day][kind] = fp
        else:
            day_map.setdefault(day, {})[kind] = fp

    return {d: files for d, files in sorted(day_map.items()) if "bursts" in files and "reactions" in files}


def find_optional_csv(data_dir: Path, filename: str) -> Optional[Path]:
    direct = data_dir / filename
    if direct.exists():
        return direct
    hits = list(data_dir.rglob(filename))
    return hits[0] if hits else None


def pick_col(df: pd.DataFrame, candidates: List[str], required: bool = False, label: str = "") -> Optional[str]:
    cols_lower = {c.lower(): c for c in df.columns}
    for cand in candidates:
        if cand in df.columns:
            return cand
        if cand.lower() in cols_lower:
            return cols_lower[cand.lower()]
    if required:
        raise KeyError(
            f"Could not locate required column '{label}'. Tried {candidates}.\n"
            f"Available columns: {list(df.columns)}\n"
            f"Run `python plumbing.py --inspect-schema` to verify CSV headers."
        )
    return None


def to_utc_ns(series: pd.Series) -> pd.Series:
    """Convert numeric (ns/us/ms/s) or datetime string timestamps to int64 UTC nanoseconds."""
    if pd.api.types.is_numeric_dtype(series):
        vals = pd.to_numeric(series, errors="coerce")
        med = float(vals.dropna().abs().median()) if vals.notna().any() else 0.0
        if med > 1e17:
            return vals.astype("Int64")
        if med > 1e14:
            return (vals * 1_000).round().astype("Int64")
        if med > 1e11:
            return (vals * 1_000_000).round().astype("Int64")
        if med > 1e8:
            return (vals * 1_000_000_000).round().astype("Int64")
        return vals.astype("Int64")
    dt = pd.to_datetime(series, utc=True, errors="coerce")
    return dt.astype("int64")


def filter_fixed_sample(df: pd.DataFrame) -> pd.DataFrame:
    """Keep fixed-threshold bursts if multiple sample types are combined in one CSV."""
    for col_name in ["sample", "mode", "burst_type", "threshold_type", "set"]:
        c = pick_col(df, [col_name])
        if c is not None:
            vals = df[c].astype(str).str.lower()
            if (vals == "fixed").any():
                return df.loc[vals == "fixed"].copy()
    return df


def inspect_schema(data_dir: Path) -> None:
    day_files = discover_day_files(data_dir)
    if not day_files:
        print(f"No bursts_YYYYMMDD.csv + reactions_YYYYMMDD.csv pairs found under {data_dir}")
        return
    first_day = next(iter(day_files))
    b = pd.read_csv(day_files[first_day]["bursts"], nrows=5)
    r = pd.read_csv(day_files[first_day]["reactions"], nrows=5)
    print(f"Found {len(day_files)} complete trading days under {data_dir}.")
    print(f"Sample day: {first_day}")
    print("\n--- bursts CSV columns ---")
    print(list(b.columns))
    print("\n--- reactions CSV columns ---")
    print(list(r.columns))


# ---------------------------------------------------------------------------
# Day Loader & Canonical Normalizer
# ---------------------------------------------------------------------------
def load_and_normalize_day(day: str, files: Dict[str, Path]) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Returns normalized (bursts_df, reactions_df) for one trading day (09:30-16:00 ET).
    Automatically handles raw FIN_556_Results schema (points/dollars -> bps).
    """
    b_raw = filter_fixed_sample(pd.read_csv(files["bursts"]))
    r_raw = filter_fixed_sample(pd.read_csv(files["reactions"]))

    # Native FIN_556_Results schema conversion (no external prepare_data.py needed)
    if "nq_before" in b_raw.columns:
        b_raw = b_raw.rename(columns={"start": "t0_ns", "nq_before": "nq_price"})
        nq_px_num = pd.to_numeric(b_raw["nq_price"], errors="coerce").replace(0, np.nan)
        for c in ["nq_move_0ms", "nq_move_10ms", "nq_move_100ms"]:
            if c in b_raw.columns:
                b_raw[c] = 1e4 * pd.to_numeric(b_raw[c], errors="coerce") / nq_px_num
        if "nq_move_100ms" in b_raw.columns:
            b_raw["nq_move_bps"] = b_raw["nq_move_100ms"]
        if "price_before" in r_raw.columns:
            r_px_num = pd.to_numeric(r_raw["price_before"], errors="coerce").replace(0, np.nan)
            for c in [c for c in r_raw.columns if c.startswith("move_")]:
                r_raw[c] = 1e4 * pd.to_numeric(r_raw[c], errors="coerce") / r_px_num

    # --- Bursts columns ---
    c_bid = pick_col(b_raw, ["burst_id", "id", "event_id", "idx"])
    c_ts = pick_col(
        b_raw,
        ["t0_ns", "start_ns", "ts_start_ns", "ts_recv_ns", "ts_event_ns", "ts_ns", "trigger_ns", "time_ns", "timestamp"],
        required=True,
        label="burst timestamp",
    )
    c_dir = pick_col(b_raw, ["dir", "direction", "sign", "side"])
    c_nq_bps = pick_col(
        b_raw,
        ["nq_move_bps", "move_bps", "nq_bps", "ret_bps", "burst_bps", "size_bps", "delta_bps"],
    )
    c_nq_pts = pick_col(b_raw, ["move_pts", "nq_move_pts", "pts", "delta_pts", "move", "size_pts"])
    c_nq_px = pick_col(b_raw, ["nq_price", "price_before", "mid_before", "start_px", "nq_start_px", "start_mid", "price"])
    c_nq_100 = pick_col(b_raw, ["nq_move_100ms", "move_100ms", "ret_100ms", "nq_100ms_bps", "hold_100ms"])
    c_qcount = pick_col(b_raw, ["q_count", "quiet_count", "pre_updates", "updates_20ms", "n_quiet"])

    b = pd.DataFrame(index=b_raw.index)
    b["burst_id"] = b_raw[c_bid] if c_bid else np.arange(len(b_raw))
    b["ts_ns"] = to_utc_ns(b_raw[c_ts])

    if c_dir:
        raw_d = b_raw[c_dir]
        if pd.api.types.is_numeric_dtype(raw_d):
            b["dir"] = np.sign(pd.to_numeric(raw_d, errors="coerce")).astype(float)
        else:
            b["dir"] = raw_d.astype(str).str.upper().map(
                {"UP": 1.0, "BUY": 1.0, "B": 1.0, "+": 1.0, "1": 1.0,
                 "DOWN": -1.0, "SELL": -1.0, "S": -1.0, "-": -1.0, "-1": -1.0}
            )
    else:
        b["dir"] = np.nan

    if c_nq_bps:
        b["nq_move_bps"] = pd.to_numeric(b_raw[c_nq_bps], errors="coerce")
    elif c_nq_pts and c_nq_px:
        px = pd.to_numeric(b_raw[c_nq_px], errors="coerce")
        pts = pd.to_numeric(b_raw[c_nq_pts], errors="coerce")
        b["nq_move_bps"] = 10_000.0 * pts / px.replace(0, np.nan)
    elif c_nq_pts:
        b["nq_move_bps"] = 10_000.0 * pd.to_numeric(b_raw[c_nq_pts], errors="coerce") / 20_000.0
    else:
        b["nq_move_bps"] = np.nan

    b["nq_price"] = pd.to_numeric(b_raw[c_nq_px], errors="coerce") if c_nq_px else np.nan
    b["nq_move_100ms"] = pd.to_numeric(b_raw[c_nq_100], errors="coerce") if c_nq_100 else np.nan
    b["q_count"] = pd.to_numeric(b_raw[c_qcount], errors="coerce") if c_qcount else np.nan

    if b["dir"].isna().all() and b["nq_move_bps"].notna().any():
        b["dir"] = np.sign(b["nq_move_bps"])
    elif b["nq_move_bps"].notna().any() and (b["nq_move_bps"].dropna() >= 0).all() and b["dir"].notna().any():
        b["nq_move_bps"] = b["nq_move_bps"] * b["dir"]

    b = b.dropna(subset=["ts_ns"]).sort_values("ts_ns").reset_index(drop=True)
    dt_et = pd.to_datetime(b["ts_ns"].astype("int64"), unit="ns", utc=True).dt.tz_convert(ET)
    b["dt_et"] = dt_et
    mins_from_midnight = dt_et.dt.hour * 60 + dt_et.dt.minute + dt_et.dt.second / 60.0
    rth_mask = (mins_from_midnight >= 570.0) & (mins_from_midnight < 960.0)
    b = b.loc[rth_mask].reset_index(drop=True)

    b["dt_prev_s"] = b["ts_ns"].astype("float64").diff() / 1e9
    b["dt_prev_ms"] = b["dt_prev_s"] * 1_000.0

    # --- Reactions columns ---
    rc_bid = pick_col(r_raw, ["burst_id", "id", "event_id", "idx"], required=True, label="reactions burst_id")
    rc_sym = pick_col(r_raw, ["symbol", "sym", "ticker"], required=True, label="reactions symbol")
    rc_ven = pick_col(r_raw, ["venue", "exchange", "exch", "mic"])
    rc_px = pick_col(r_raw, ["price_before", "mid_before", "px_before"])
    rc_m100 = pick_col(r_raw, ["move_100ms", "move_100", "ret_100ms", "bps_100ms"])
    rc_m250 = pick_col(r_raw, ["move_250ms", "move_250", "ret_250ms"])
    rc_fm = pick_col(r_raw, ["first_move_ms", "first_rxn_ms", "react_ms", "delay_ms"])
    rc_bv05 = pick_col(r_raw, ["buyvol_0to5", "buy_vol_0to5", "bvol_0to5"])
    rc_sv05 = pick_col(r_raw, ["sellvol_0to5", "sell_vol_0to5", "svol_0to5"])
    rc_bv510 = pick_col(r_raw, ["buyvol_5to10", "buy_vol_5to10", "bvol_5to10"])
    rc_sv510 = pick_col(r_raw, ["sellvol_5to10", "sell_vol_5to10", "svol_5to10"])
    rc_b05 = pick_col(r_raw, ["buys_0to5"])
    rc_s05 = pick_col(r_raw, ["sells_0to5"])
    rc_b510 = pick_col(r_raw, ["buys_5to10"])
    rc_s510 = pick_col(r_raw, ["sells_5to10"])

    r = pd.DataFrame(index=r_raw.index)
    r["burst_id"] = r_raw[rc_bid]
    r["symbol"] = r_raw[rc_sym].astype(str).str.upper().str.strip()
    if rc_ven:
        r["venue"] = r_raw[rc_ven].astype(str).str.upper().str.strip().replace(
            {"NASDAQ": "XNAS", "NASD": "XNAS", "IEX": "IEXG"}
        )
    else:
        r["venue"] = "XNAS"

    r["price_before"] = pd.to_numeric(r_raw[rc_px], errors="coerce") if rc_px else np.nan
    r["move_100ms"] = pd.to_numeric(r_raw[rc_m100], errors="coerce") if rc_m100 else np.nan
    r["move_250ms"] = pd.to_numeric(r_raw[rc_m250], errors="coerce") if rc_m250 else np.nan
    r["first_move_ms"] = pd.to_numeric(r_raw[rc_fm], errors="coerce") if rc_fm else np.nan

    if rc_bv05 and rc_sv05:
        bv = pd.to_numeric(r_raw[rc_bv05], errors="coerce").fillna(0.0)
        sv = pd.to_numeric(r_raw[rc_sv05], errors="coerce").fillna(0.0)
        if rc_bv510 and rc_sv510:
            bv = bv + pd.to_numeric(r_raw[rc_bv510], errors="coerce").fillna(0.0)
            sv = sv + pd.to_numeric(r_raw[rc_sv510], errors="coerce").fillna(0.0)
        r["buyvol_0to10"] = bv
        r["sellvol_0to10"] = sv
    elif rc_b05 and rc_s05:
        bv = pd.to_numeric(r_raw[rc_b05], errors="coerce").fillna(0.0)
        sv = pd.to_numeric(r_raw[rc_s05], errors="coerce").fillna(0.0)
        if rc_b510 and rc_s510:
            bv = bv + pd.to_numeric(r_raw[rc_b510], errors="coerce").fillna(0.0)
            sv = sv + pd.to_numeric(r_raw[rc_s510], errors="coerce").fillna(0.0)
        r["buyvol_0to10"] = bv
        r["sellvol_0to10"] = sv
    else:
        r["buyvol_0to10"] = np.nan
        r["sellvol_0to10"] = np.nan

    nq_rxn = r.loc[r["symbol"].str.startswith("NQ")].drop_duplicates(subset=["burst_id"])
    if not nq_rxn.empty:
        nq_map = nq_rxn.set_index("burst_id")
        if b["nq_move_100ms"].isna().all() and nq_map["move_100ms"].notna().any():
            b["nq_move_100ms"] = b["burst_id"].map(nq_map["move_100ms"])
        if b["nq_price"].isna().all() and nq_map["price_before"].notna().any():
            b["nq_price"] = b["burst_id"].map(nq_map["price_before"])

    qqq_xnas = r.loc[(r["symbol"] == "QQQ") & (r["venue"] == "XNAS")].drop_duplicates(subset=["burst_id"])
    if not qqq_xnas.empty:
        b["qqq_price"] = b["burst_id"].map(qqq_xnas.set_index("burst_id")["price_before"])
        b["qqq_move_100ms"] = b["burst_id"].map(qqq_xnas.set_index("burst_id")["move_100ms"])
    else:
        b["qqq_price"] = np.nan
        b["qqq_move_100ms"] = np.nan

    # NQ's own quote/trade updates in the 20 ms before each burst (0 = NQ silent)
    b["nq_pre_updates"] = np.nan
    act_cols = [c for c in (f"act_-{k}" for k in range(1, 21)) if c in r_raw.columns]
    if len(act_cols) == 20:
        nq_act = r_raw.loc[r["symbol"] == "NQ"].drop_duplicates(subset=[rc_bid]).set_index(rc_bid)[act_cols].sum(axis=1)
        b["nq_pre_updates"] = b["burst_id"].map(nq_act)

    valid_ids = set(b["burst_id"].tolist())
    r = r.loc[r["burst_id"].isin(valid_ids)].copy()

    b_meta = b[["burst_id", "ts_ns", "dir", "nq_move_bps"]].drop_duplicates(subset=["burst_id"])
    r = r.merge(b_meta, on="burst_id", how="inner")

    qqq_chk = r.loc[(r["symbol"] == "QQQ") & (r["venue"] == "XNAS"), ["dir", "nq_move_bps", "move_100ms"]].dropna()
    if len(qqq_chk) >= 10:
        corr_raw = np.corrcoef(qqq_chk["nq_move_bps"], qqq_chk["move_100ms"])[0, 1]
        corr_signed = np.corrcoef(qqq_chk["nq_move_bps"], qqq_chk["move_100ms"] * qqq_chk["dir"])[0, 1]
        if np.isfinite(corr_signed) and (not np.isfinite(corr_raw) or corr_signed > corr_raw + 0.25):
            r["move_100ms"] = r["move_100ms"] * r["dir"]
            if b["nq_move_100ms"].notna().any():
                b["nq_move_100ms"] = b["nq_move_100ms"] * b["dir"]
            if b["qqq_move_100ms"].notna().any():
                b["qqq_move_100ms"] = b["qqq_move_100ms"] * b["dir"]

    return b, r


# ---------------------------------------------------------------------------
# Step 1: Five Plumbing Pillar Calculators
# ---------------------------------------------------------------------------
def _fit_passthrough(x: np.ndarray, y: np.ndarray, min_n: int = 5) -> Tuple[float, float]:
    """Return (slope beta, R^2) for y = alpha + beta * x with light outlier winsorization."""
    mask = np.isfinite(x) & np.isfinite(y)
    if mask.sum() < min_n:
        return np.nan, np.nan
    xv = x[mask]
    yv = y[mask]
    if np.std(xv) < 1e-8 or np.std(yv) < 1e-8:
        return np.nan, np.nan

    if len(xv) >= 20:
        lo, hi = np.percentile(yv, [1, 99])
        yv = np.clip(yv, lo, hi)

    dx = xv - xv.mean()
    dy = yv - yv.mean()
    sxx = float(np.dot(dx, dx))
    syy = float(np.dot(dy, dy))
    if sxx <= 1e-12 or syy <= 1e-12:
        return np.nan, np.nan
    sxy = float(np.dot(dx, dy))
    beta = sxy / sxx
    r2 = float(np.clip((sxy * sxy) / (sxx * syy), 0.0, 1.0))
    return beta, r2


def compute_window_metrics(
    b_win: pd.DataFrame,
    r_win: pd.DataFrame,
    b_rate_win: pd.DataFrame,
    has_iex_day: bool,
    min_reg_n: int = 5,
    window_minutes: float = 15.0,
) -> Dict[str, float]:
    out: Dict[str, float] = {}
    n_bursts_rate = len(b_rate_win)
    n_bursts_struct = len(b_win)
    out["n_bursts"] = float(n_bursts_rate)
    out["n_bursts_struct"] = float(n_bursts_struct)
    out["burst_rate_per_min"] = n_bursts_rate / max(window_minutes, 1e-6)

    if n_bursts_struct == 0 or r_win.empty:
        return out

    xnas = r_win.loc[r_win["venue"] == "XNAS"]
    iexg = r_win.loc[r_win["venue"] == "IEXG"]

    # ---- Pillar 1: Cross-Market Coupling & Pass-Through Stress ----
    betas: Dict[str, float] = {}
    r2s: Dict[str, float] = {}
    for sym in CORE_INDEX_ETFS:
        sub = xnas.loc[xnas["symbol"] == sym]
        beta, r2 = _fit_passthrough(
            sub["nq_move_bps"].to_numpy(dtype=float),
            sub["move_100ms"].to_numpy(dtype=float),
            min_n=min_reg_n,
        )
        betas[sym] = beta
        r2s[sym] = r2
        out[f"beta_{sym}"] = beta
        out[f"r2_{sym}"] = r2

    dev_qqq = abs(betas["QQQ"] - BASELINE_BETA["QQQ"]) if np.isfinite(betas["QQQ"]) else np.nan
    dev_tqqq = abs(betas["TQQQ"] - BASELINE_BETA["TQQQ"]) / 3.0 if np.isfinite(betas["TQQQ"]) else np.nan
    dev_sqqq = abs(betas["SQQQ"] - BASELINE_BETA["SQQQ"]) / 3.0 if np.isfinite(betas["SQQQ"]) else np.nan
    devs = [v for v in [dev_qqq, dev_tqqq, dev_sqqq] if np.isfinite(v)]
    out["p1_passthrough_dev"] = float(np.mean(devs)) if devs else np.nan

    valid_r2 = [v for v in r2s.values() if np.isfinite(v)]
    out["p1_uncoupling_1m_r2"] = float(1.0 - np.mean(valid_r2)) if valid_r2 else np.nan

    if np.isfinite(betas["TQQQ"]) and np.isfinite(betas["SQQQ"]):
        out["p1_3x_asymmetry"] = float(abs(betas["TQQQ"] + betas["SQQQ"]) / 3.0)
    else:
        out["p1_3x_asymmetry"] = np.nan

    # ---- Pillar 2: Transmission Latency & Peripheral-ETF Degradation ----
    fm_all = xnas.loc[xnas["symbol"].isin(ALL_LADDER), "first_move_ms"].dropna()
    fm_all = fm_all.loc[(fm_all >= 0) & (fm_all <= 1000)]
    out["p2_median_fm_ms"] = float(fm_all.median()) if len(fm_all) >= 3 else np.nan
    out["p2_p90_fm_ms"] = float(fm_all.quantile(0.90)) if len(fm_all) >= 5 else np.nan

    qqq_fm = xnas.loc[xnas["symbol"] == "QQQ", "first_move_ms"].dropna()
    periph_fm = xnas.loc[xnas["symbol"].isin(PERIPHERAL_ETFS), "first_move_ms"].dropna()
    if len(qqq_fm) >= 3 and len(periph_fm) >= 3:
        out["p2_periph_lag_spread_ms"] = float(periph_fm.median() - qqq_fm.median())
    else:
        out["p2_periph_lag_spread_ms"] = np.nan

    sec_rows = xnas.loc[xnas["symbol"].isin(SECONDARY_ETFS)]
    if len(sec_rows) > 0:
        non_resp = sec_rows["first_move_ms"].isna() | (sec_rows["first_move_ms"] > 100.0)
        out["p2_nonresponse_rate"] = float(non_resp.mean())
    else:
        out["p2_nonresponse_rate"] = np.nan

    # ---- Pillar 3: Order-Flow Toxicity & Burst Contagion ----
    idx_xnas = xnas.loc[xnas["symbol"].isin(CORE_INDEX_ETFS)]
    tot_vol = idx_xnas["buyvol_0to10"] + idx_xnas["sellvol_0to10"]
    valid_vol = tot_vol > 0
    if valid_vol.sum() >= 3:
        ofi = idx_xnas.loc[valid_vol, "dir"] * (
            (idx_xnas.loc[valid_vol, "buyvol_0to10"] - idx_xnas.loc[valid_vol, "sellvol_0to10"])
            / tot_vol.loc[valid_vol]
        )
        out["p3_ofi_0to10"] = float(ofi.mean())
    else:
        out["p3_ofi_0to10"] = np.nan

    if n_bursts_rate > 0:
        cascade = (b_rate_win["dt_prev_ms"] <= 250.0).fillna(False)
        out["p3_cascade_rate"] = float(cascade.mean())
    else:
        out["p3_cascade_rate"] = 0.0
    out["p3_log_burst_rate"] = float(np.log1p(out["burst_rate_per_min"]))

    # ---- Pillar 4: Cross-Venue Liquidity Withdrawal (IEX vs Nasdaq) ----
    if has_iex_day and not iexg.empty:
        iex_idx = iexg.loc[iexg["symbol"].isin(CORE_INDEX_ETFS)]
        if len(iex_idx) > 0:
            unusable = iex_idx["price_before"].isna() | iex_idx["move_100ms"].isna()
            out["p4_iex_withdrawal_rate"] = float(unusable.mean())
        else:
            out["p4_iex_withdrawal_rate"] = np.nan

        x_fm = xnas.loc[xnas["symbol"].isin(CORE_INDEX_ETFS), ["burst_id", "symbol", "first_move_ms"]].dropna()
        i_fm = iexg.loc[iexg["symbol"].isin(CORE_INDEX_ETFS), ["burst_id", "symbol", "first_move_ms"]].dropna()
        matched = x_fm.merge(i_fm, on=["burst_id", "symbol"], suffixes=("_xnas", "_iex"))
        if len(matched) >= 3:
            gap = matched["first_move_ms_iex"] - matched["first_move_ms_xnas"]
            out["p4_venue_delay_gap_ms"] = float(gap.median())
            out["p4_venue_delay_iqr_ms"] = float(gap.quantile(0.75) - gap.quantile(0.25))
        else:
            out["p4_venue_delay_gap_ms"] = np.nan
            out["p4_venue_delay_iqr_ms"] = np.nan
    else:
        out["p4_iex_withdrawal_rate"] = np.nan
        out["p4_venue_delay_gap_ms"] = np.nan
        out["p4_venue_delay_iqr_ms"] = np.nan

    # ---- Pillar 5: Market-Halt & Microstructure Discontinuity Stress ----
    if n_bursts_rate > 0:
        # Same pause definition as Table 16 of the report: 4.99-5.03 s after the previous
        # burst with NQ itself silent (ETFs may keep trading, so q_count is not used).
        is_5s_gap = (b_rate_win["dt_prev_s"] >= 4.99) & (b_rate_win["dt_prev_s"] <= 5.03)
        if b_rate_win["nq_pre_updates"].notna().any():
            is_5s_gap = is_5s_gap & (b_rate_win["nq_pre_updates"].fillna(-1) == 0)
        elif b_rate_win["q_count"].notna().any():
            is_5s_gap = is_5s_gap & (b_rate_win["q_count"].fillna(-1) == 0)
        out["p5_halt_gap_count"] = float(is_5s_gap.sum())
        out["p5_halt_gap_rate"] = float(is_5s_gap.mean())
    else:
        out["p5_halt_gap_count"] = 0.0
        out["p5_halt_gap_rate"] = 0.0

    if b_win["nq_move_100ms"].notna().sum() >= 3:
        hold = (b_win["dir"] * b_win["nq_move_100ms"]).dropna()
        out["p5_reversal_rate"] = float((hold <= 0).mean())
    elif b_win["qqq_move_100ms"].notna().sum() >= 3:
        hold = (b_win["dir"] * b_win["qqq_move_100ms"]).dropna()
        out["p5_reversal_rate"] = float((hold <= 0).mean())
    else:
        out["p5_reversal_rate"] = np.nan

    return out


def compute_price_rv_stats(b_sub: pd.DataFrame) -> Dict[str, float]:
    if b_sub.empty:
        return {"rv_bps": 0.0, "ret_bps": 0.0, "abs_ret_bps": 0.0, "range_bps": 0.0, "ref_price": np.nan}

    px = b_sub["nq_price"].dropna()
    if len(px) < 2:
        px = b_sub["qqq_price"].dropna()

    if len(px) >= 2:
        log_px = np.log(px.to_numpy(dtype=float))
        rets_bps = np.diff(log_px) * 10_000.0
        rv_bps = float(np.sqrt(np.sum(rets_bps ** 2)))
        ret_bps = float((log_px[-1] - log_px[0]) * 10_000.0)
        range_bps = float((log_px.max() - log_px.min()) * 10_000.0)
        ref_px = float(px.iloc[-1])
    else:
        moves = b_sub["nq_move_bps"].dropna().to_numpy(dtype=float)
        if len(moves) > 0:
            rv_bps = float(np.sqrt(np.sum(moves ** 2)))
            ret_bps = float(np.sum(moves))
            cum = np.cumsum(np.concatenate([[0.0], moves]))
            range_bps = float(cum.max() - cum.min())
        else:
            rv_bps = ret_bps = range_bps = 0.0
        ref_px = float(px.iloc[-1]) if len(px) == 1 else np.nan

    return {
        "rv_bps": rv_bps,
        "ret_bps": ret_bps,
        "abs_ret_bps": abs(ret_bps),
        "range_bps": range_bps,
        "ref_price": ref_px,
    }


def process_all_days(
    day_files: Dict[str, Dict[str, Path]],
    data_dir: Path,
    bucket_min: int = 15,
    min_intraday_struct_bursts: int = 15,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    daily_rows: List[Dict[str, object]] = []
    intraday_rows: List[Dict[str, object]] = []

    n_buckets = int(round(390 / bucket_min))
    iex_days_count = 0

    for i, (day, files) in enumerate(day_files.items(), 1):
        print(f"  [{i:2d}/{len(day_files)}] Processing {day}...", end="\r", flush=True)
        b, r = load_and_normalize_day(day, files)
        if b.empty:
            continue

        # IEX usability check: >= 20 valid rows and >= 5% non-NaN (all 58 days pass)
        iex_rows = r.loc[r["venue"] == "IEXG", "price_before"]
        has_iex_day = bool(len(iex_rows) >= 20 and iex_rows.notna().sum() >= 20 and iex_rows.notna().mean() >= 0.05)
        if has_iex_day:
            iex_days_count += 1

        d_row: Dict[str, object] = {"day": day, "date": pd.to_datetime(day, format="%Y%m%d"), "has_iex": has_iex_day}
        d_row.update(compute_window_metrics(b, r, b, has_iex_day=has_iex_day, min_reg_n=10, window_minutes=390.0))
        d_row.update(compute_price_rv_stats(b))
        daily_rows.append(d_row)

        day_open = pd.Timestamp(f"{day[:4]}-{day[4:6]}-{day[6:8]} 09:30:00", tz=ET)
        b_mins = (b["dt_et"] - day_open).dt.total_seconds() / 60.0
        r_grouped = {bid: grp for bid, grp in r.groupby("burst_id", sort=False)}

        for bk in range(n_buckets):
            end_min = (bk + 1) * bucket_min
            start_min = bk * bucket_min
            ts_end = day_open + pd.Timedelta(minutes=end_min)

            b_curr = b.loc[(b_mins >= start_min) & (b_mins < end_min)]

            # Strictly causal backward expansion on quiet buckets (up to 60 min within same day)
            b_struct = b_curr
            if len(b_struct) < min_intraday_struct_bursts:
                lookback_start = max(0.0, end_min - 60.0)
                b_struct = b.loc[(b_mins >= lookback_start) & (b_mins < end_min)]
                if len(b_struct) > 150:
                    b_struct = b_struct.iloc[-150:]

            if not b_struct.empty:
                r_parts = [r_grouped[bid] for bid in b_struct["burst_id"].values if bid in r_grouped]
                r_struct = pd.concat(r_parts, ignore_index=True) if r_parts else r.iloc[0:0]
            else:
                r_struct = r.iloc[0:0]

            row: Dict[str, object] = {
                "day": day,
                "date": pd.to_datetime(day, format="%Y%m%d"),
                "bucket_idx": bk,
                "bucket_end_et": ts_end,
                "minute_of_day": int(570 + end_min),
                "has_iex": has_iex_day,
            }
            row.update(
                compute_window_metrics(
                    b_struct,
                    r_struct,
                    b_curr,
                    has_iex_day=has_iex_day,
                    min_reg_n=5,
                    window_minutes=float(bucket_min),
                )
            )
            row.update(compute_price_rv_stats(b_curr))
            intraday_rows.append(row)

    print(f"\nProcessed {len(daily_rows)} trading days ({len(intraday_rows)} intraday {bucket_min}m buckets; IEX present on {iex_days_count}/{len(daily_rows)} days).")
    daily_df = pd.DataFrame(daily_rows).sort_values("date").reset_index(drop=True)
    intraday_df = pd.DataFrame(intraday_rows).sort_values(["date", "bucket_idx"]).reset_index(drop=True)

    vol_fp = find_optional_csv(data_dir, "volatility.csv")
    if vol_fp is not None:
        try:
            vdf = pd.read_csv(vol_fp)
            c_day = pick_col(vdf, ["day", "date"])
            c_rv = pick_col(vdf, ["rv", "realized_vol", "nq_rv", "vol", "sigma", "rv_bps"])
            if c_day and c_rv:
                vdf["day_key"] = vdf[c_day].astype(str).str.replace("-", "", regex=False).str.slice(0, 8)
                daily_df["ext_rv"] = daily_df["day"].map(vdf.set_index("day_key")[c_rv].to_dict())
        except Exception as exc:
            print(f"[Warn] Could not merge volatility.csv: {exc}")

    return daily_df, intraday_df


# ---------------------------------------------------------------------------
# Step 2: Strictly Causal Standardization, 5 Pillars & MPFI Construction
# ---------------------------------------------------------------------------
def causal_robust_z(series: pd.Series, window: Optional[int], min_periods: int = 5) -> pd.Series:
    """
    Strictly causal robust z-score using ONLY observations strictly before t.
    - If window is None: expanding window [0 : t].
    - Fixes zero-variance discrete events (e.g., halts after 0-halt history):
      if scale <= 1e-8 and vals[i] != med, assigns a discrete +/- 3.5 stress spike.
    """
    vals = series.to_numpy(dtype=float)
    n = len(vals)
    z = np.full(n, np.nan, dtype=float)

    for i in range(n):
        if not np.isfinite(vals[i]):
            continue
        start = 0 if window is None else max(0, i - window)
        hist = vals[start:i]
        hist = hist[np.isfinite(hist)]
        if len(hist) < min_periods:
            continue
        med = float(np.median(hist))
        mad = float(np.median(np.abs(hist - med))) * 1.4826
        scale = mad if mad > 1e-8 else float(np.std(hist))
        if scale <= 1e-8:
            if abs(vals[i] - med) <= 1e-12:
                z[i] = 0.0
            else:
                z[i] = float(np.sign(vals[i] - med) * 3.5)
        else:
            z[i] = float(np.clip((vals[i] - med) / scale, -5.0, 5.0))
    return pd.Series(z, index=series.index)


def causal_ecdf_pct(series: pd.Series, window: Optional[int], min_periods: int = 5) -> pd.Series:
    """Strictly causal empirical CDF percentile (0-100) using only observations before t."""
    vals = series.to_numpy(dtype=float)
    n = len(vals)
    pct = np.full(n, np.nan, dtype=float)
    for i in range(n):
        if not np.isfinite(vals[i]):
            continue
        start = 0 if window is None else max(0, i - window)
        hist = vals[start:i]
        hist = hist[np.isfinite(hist)]
        if len(hist) < min_periods:
            continue
        pct[i] = 100.0 * float(np.mean(hist <= vals[i]))
    return pd.Series(pct, index=series.index)


def causal_rolling_pca_score(pillar_df: pd.DataFrame, window: Optional[int], min_periods: int = 8) -> Tuple[pd.Series, np.ndarray]:
    """Strictly causal expanding/rolling PC1 across the 5 standardized pillars via SVD."""
    X = pillar_df.to_numpy(dtype=float)
    n, k = X.shape
    scores = np.full(n, np.nan, dtype=float)
    last_loadings = np.full(k, np.nan, dtype=float)

    for i in range(n):
        row = X[i]
        if np.isnan(row).sum() >= k - 1:
            continue
        start = 0 if window is None else max(0, i - window)
        hist = X[start:i]
        valid_rows = np.isnan(hist).sum(axis=1) <= (k - 2)
        hist = hist[valid_rows]
        if len(hist) < min_periods:
            continue

        hist_imp = np.where(np.isfinite(hist), hist, 0.0)
        mu = hist_imp.mean(axis=0)
        hist_c = hist_imp - mu
        if np.allclose(hist_c, 0.0):
            continue

        try:
            _, _, vt = np.linalg.svd(hist_c, full_matrices=False)
            v1 = vt[0]
            if np.sum(v1) < 0:
                v1 = -v1
            v1_norm = v1 / max(np.sum(np.abs(v1)), 1e-8)
            row_imp = np.where(np.isfinite(row), row, 0.0)
            scores[i] = float(np.dot(row_imp - mu, v1_norm))
            last_loadings = v1
        except np.linalg.LinAlgError:
            continue

    return pd.Series(scores, index=pillar_df.index), last_loadings


def build_mpfi(df: pd.DataFrame, window: Optional[int], min_periods: int = 5) -> Tuple[pd.DataFrame, np.ndarray]:
    """
    Construct the 5 strictly causal standardized pillars, MPFI-Equal, MPFI-Pure
    (without burst rate), MPFI-PCA, 0-100 causal percentiles, and regime labels.
    """
    out = df.copy()

    pillar_spec = {
        "p1_coupling_stress": ["p1_passthrough_dev", "p1_uncoupling_1m_r2", "p1_3x_asymmetry"],
        "p2_speed_stress": ["p2_median_fm_ms", "p2_periph_lag_spread_ms", "p2_nonresponse_rate"],
        "p3_toxicity_stress": ["p3_ofi_0to10", "p3_cascade_rate", "p3_log_burst_rate"],
        "p3_toxicity_pure": ["p3_ofi_0to10", "p3_cascade_rate"],
        "p4_venue_stress": ["p4_iex_withdrawal_rate", "p4_venue_delay_gap_ms", "p4_venue_delay_iqr_ms"],
        "p5_halt_stress": ["p5_log_halt_count", "p5_reversal_rate"],
    }

    # Score halts by count, not rate: on heavy days a rate is diluted by the burst total.
    out["p5_log_halt_count"] = np.log1p(out["p5_halt_gap_count"])

    z_cache: Dict[str, pd.Series] = {}
    for pillar_name, cols in pillar_spec.items():
        z_parts = []
        for c in cols:
            if c in out.columns:
                if c not in z_cache:
                    z_cache[c] = causal_robust_z(out[c], window=window, min_periods=min_periods)
                    out[f"z_{c}"] = z_cache[c]
                z_parts.append(z_cache[c])
        out[pillar_name] = pd.concat(z_parts, axis=1).mean(axis=1, skipna=True) if z_parts else np.nan

    out["mpfi_equal"] = out[PILLAR_COLS].mean(axis=1, skipna=True)
    out["mpfi_pure"] = out[PILLAR_COLS_PURE].mean(axis=1, skipna=True)
    out["mpfi_pca"], last_loadings = causal_rolling_pca_score(
        out[PILLAR_COLS], window=window, min_periods=max(min_periods, 8)
    )

    out["mpfi_equal_pct"] = causal_ecdf_pct(out["mpfi_equal"], window=None, min_periods=min_periods)
    out["mpfi_pca_pct"] = causal_ecdf_pct(out["mpfi_pca"], window=None, min_periods=min_periods)

    def _regime(p: float) -> str:
        if not np.isfinite(p):
            return "Warmup"
        if p >= 90.0:
            return "Fragile"
        if p >= 70.0:
            return "Strained"
        return "Normal"

    out["regime"] = out["mpfi_equal_pct"].map(_regime)
    return out, last_loadings


# ---------------------------------------------------------------------------
# Step 3: Econometric Inference & Early-Warning Validation (Pure NumPy/SciPy)
# ---------------------------------------------------------------------------
def ols_inference(
    y: np.ndarray,
    X: np.ndarray,
    col_names: List[str],
    cluster_ids: Optional[np.ndarray] = None,
    nw_lags: int = 4,
) -> Dict[str, object]:
    n, k = X.shape
    beta, _, _, _ = np.linalg.lstsq(X, y, rcond=None)
    yhat = X @ beta
    e = y - yhat
    ss_res = float(np.dot(e, e))
    ss_tot = float(np.dot(y - y.mean(), y - y.mean()))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 1e-12 else np.nan
    xtx_inv = np.linalg.pinv(X.T @ X)

    xe = X * e[:, None]
    S_nw = xe.T @ xe
    for lag in range(1, min(nw_lags, n - 1) + 1):
        w = 1.0 - lag / (nw_lags + 1.0)
        gamma = xe[lag:].T @ xe[:-lag]
        S_nw = S_nw + w * (gamma + gamma.T)
    cov_nw = xtx_inv @ S_nw @ xtx_inv * (n / max(n - k, 1))
    se_nw = np.sqrt(np.maximum(np.diag(cov_nw), 1e-18))
    t_nw = beta / se_nw
    p_nw = 2.0 * (1.0 - stats.t.cdf(np.abs(t_nw), df=max(n - k, 1)))

    if cluster_ids is not None:
        uniq = pd.unique(cluster_ids)
        G = len(uniq)
        S_cl = np.zeros((k, k), dtype=float)
        for g in uniq:
            ug = xe[cluster_ids == g].sum(axis=0)
            S_cl += np.outer(ug, ug)
        adj = (G / max(G - 1, 1)) * ((n - 1) / max(n - k, 1))
        cov_cl = adj * (xtx_inv @ S_cl @ xtx_inv)
        se_cl = np.sqrt(np.maximum(np.diag(cov_cl), 1e-18))
        t_cl = beta / se_cl
        p_cl = 2.0 * (1.0 - stats.t.cdf(np.abs(t_cl), df=max(G - 1, 1)))
    else:
        se_cl = t_cl = p_cl = np.full(k, np.nan)

    return {
        "n": n,
        "r2": r2,
        "params": dict(zip(col_names, beta)),
        "t_nw": dict(zip(col_names, t_nw)),
        "p_nw": dict(zip(col_names, p_nw)),
        "t_cl": dict(zip(col_names, t_cl)),
        "p_cl": dict(zip(col_names, p_cl)),
    }


def roc_auc_score_np(y_true: np.ndarray, y_score: np.ndarray) -> float:
    y_true = np.asarray(y_true, dtype=int)
    y_score = np.asarray(y_score, dtype=float)
    pos = y_true == 1
    n_pos, n_neg = int(pos.sum()), int((~pos).sum())
    if n_pos == 0 or n_neg == 0:
        return np.nan
    ranks = stats.rankdata(y_score)
    return float((ranks[pos].sum() - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg))


def pr_auc_score_np(y_true: np.ndarray, y_score: np.ndarray) -> float:
    order = np.argsort(-y_score)
    yt = np.asarray(y_true, dtype=int)[order]
    n_pos = int(yt.sum())
    if n_pos == 0:
        return np.nan
    tp = np.cumsum(yt)
    prec = tp / np.arange(1, len(yt) + 1)
    return float(prec[yt == 1].sum() / n_pos)


def roc_curve_np(y_true: np.ndarray, y_score: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    order = np.argsort(-y_score)
    yt = np.asarray(y_true, dtype=int)[order]
    tps = np.cumsum(yt)
    fps = np.cumsum(1 - yt)
    return np.concatenate([[0.0], fps / max(fps[-1], 1)]), np.concatenate([[0.0], tps / max(tps[-1], 1)])


def fit_l2_logistic(X: np.ndarray, y: np.ndarray, reg: float = 2.0) -> np.ndarray:
    n, k = X.shape

    def loss_and_grad(w: np.ndarray) -> Tuple[float, np.ndarray]:
        z = np.clip(X @ w, -30.0, 30.0)
        p = 1.0 / (1.0 + np.exp(-z))
        w_pen = w.copy()
        w_pen[0] = 0.0
        loss = -np.mean(y * np.log(p + 1e-12) + (1.0 - y) * np.log(1.0 - p + 1e-12)) + 0.5 * (reg / n) * np.dot(w_pen, w_pen)
        grad = (X.T @ (p - y)) / n + (reg / n) * w_pen
        return float(loss), grad

    return optimize.minimize(loss_and_grad, np.zeros(k), jac=True, method="BFGS").x


def run_oos_crash_classification(
    df: pd.DataFrame,
    target_col: str,
    mpfi_col: str = "mpfi_equal",
    min_train_days: int = 12,
) -> Dict[str, object]:
    work = df[["day", "log_rv", "log_rv_1h", "log_bursts", mpfi_col, target_col]].dropna().copy()
    days = list(pd.unique(work["day"]))
    if len(days) <= min_train_days + 2:
        return {"n_oos": 0}

    y_true_all, p_rv_all, p_full_all = [], [], []
    for idx in range(min_train_days, len(days)):
        tr = work.loc[work["day"].isin(set(days[:idx]))]
        te = work.loc[work["day"] == days[idx]]
        if len(tr) < 50 or len(te) == 0:
            continue

        thresh = float(np.quantile(tr[target_col], 0.90))
        y_tr = (tr[target_col].to_numpy() >= thresh).astype(int)
        y_te = (te[target_col].to_numpy() >= thresh).astype(int)
        if y_tr.sum() < 5 or (1 - y_tr).sum() < 5:
            continue

        for feat_cols, store in [
            (["log_rv", "log_rv_1h", "log_bursts"], p_rv_all),
            (["log_rv", "log_rv_1h", "log_bursts", mpfi_col], p_full_all),
        ]:
            X_tr_raw = tr[feat_cols].to_numpy(dtype=float)
            X_te_raw = te[feat_cols].to_numpy(dtype=float)
            mu = X_tr_raw.mean(axis=0)
            sd = np.where(X_tr_raw.std(axis=0) > 1e-8, X_tr_raw.std(axis=0), 1.0)
            X_tr = np.column_stack([np.ones(len(tr)), (X_tr_raw - mu) / sd])
            X_te = np.column_stack([np.ones(len(te)), (X_te_raw - mu) / sd])
            w = fit_l2_logistic(X_tr, y_tr, reg=2.0)
            probs = 1.0 / (1.0 + np.exp(-np.clip(X_te @ w, -30.0, 30.0)))
            store.extend(probs.tolist())
        y_true_all.extend(y_te.tolist())

    if len(y_true_all) < 30:
        return {"n_oos": len(y_true_all)}

    yt = np.asarray(y_true_all, dtype=int)
    p_rv, p_full = np.asarray(p_rv_all, dtype=float), np.asarray(p_full_all, dtype=float)
    return {
        "n_oos": len(yt),
        "auc_rv": roc_auc_score_np(yt, p_rv),
        "auc_full": roc_auc_score_np(yt, p_full),
        "pr_rv": pr_auc_score_np(yt, p_rv),
        "pr_full": pr_auc_score_np(yt, p_full),
        "y_true": yt,
        "p_rv": p_rv,
        "p_full": p_full,
    }


def run_empirical_validation(
    daily_df: pd.DataFrame,
    intraday_df: pd.DataFrame,
    bucket_min: int = 15,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, Dict[str, object]]:
    # 1. Orthogonality Check
    ortho_cols = PILLAR_COLS + ["p3_toxicity_pure", "mpfi_equal", "mpfi_pure", "mpfi_pca"]
    ortho_rows = []
    for cadence, df_c in [("Daily", daily_df), (f"Intraday_{bucket_min}m", intraday_df)]:
        rv_series = np.log1p(df_c["rv_bps"].clip(lower=0))
        for col in ortho_cols:
            sub = pd.DataFrame({"x": df_c[col], "rv": rv_series}).dropna()
            if len(sub) >= 10:
                pr, pp = stats.pearsonr(sub["x"], sub["rv"])
                sr, sp = stats.spearmanr(sub["x"], sub["rv"])
            else:
                pr = pp = sr = sp = np.nan
            ortho_rows.append({
                "cadence": cadence, "metric": col, "n": len(sub),
                "pearson_corr_logRV": pr, "pearson_p": pp,
                "spearman_corr_logRV": sr, "spearman_p": sp,
            })
    ortho_df = pd.DataFrame(ortho_rows)

    # 2. Intraday Early-Warning Regressions (1-step & 2-step ahead, strictly within-day)
    idf = intraday_df.copy()
    idf["log_rv"] = np.log1p(idf["rv_bps"].clip(lower=0))
    idf["log_abs_ret"] = np.log1p(idf["abs_ret_bps"].clip(lower=0))
    idf["log_bursts"] = np.log1p(idf["n_bursts"].clip(lower=0))
    win_1h = max(1, int(round(60 / bucket_min)))
    idf["log_rv_1h"] = idf.groupby("day")["log_rv"].transform(lambda s: s.rolling(win_1h, min_periods=1).mean())

    h1_lbl = f"{bucket_min}m"
    h2_lbl = f"{2 * bucket_min}m"
    for h, h_label in [(1, h1_lbl), (2, h2_lbl)]:
        idf[f"fut_log_rv_{h_label}"] = idf.groupby("day")["log_rv"].shift(-h)
        idf[f"fut_log_abs_ret_{h_label}"] = idf.groupby("day")["log_abs_ret"].shift(-h)
        idf[f"fut_log_bursts_{h_label}"] = idf.groupby("day")["log_bursts"].shift(-h)

    test_rows = []
    for mpfi_col in ["mpfi_equal", "mpfi_pure", "mpfi_pca"]:
        for h_label in [h1_lbl, h2_lbl]:
            for tgt_name, tgt_col in [
                ("Future_logRV", f"fut_log_rv_{h_label}"),
                ("Future_logAbsRet", f"fut_log_abs_ret_{h_label}"),
                ("Future_logBursts", f"fut_log_bursts_{h_label}"),
            ]:
                # Current burst count is always controlled for: MPFI embeds burst
                # activity, which is itself autocorrelated.
                ctrls = ["log_rv", "log_rv_1h", "log_bursts"]
                sub = idf[["day"] + ctrls + [mpfi_col, tgt_col]].dropna()
                if len(sub) < 40:
                    continue
                y = sub[tgt_col].to_numpy(dtype=float)
                clusters = sub["day"].to_numpy()
                X_base = np.column_stack([np.ones(len(sub))] + [sub[c].to_numpy(dtype=float) for c in ctrls])
                X_full = np.column_stack([X_base, sub[mpfi_col].to_numpy(dtype=float)])

                res_base = ols_inference(y, X_base, ["const"] + ctrls, cluster_ids=clusters, nw_lags=4)
                res_full = ols_inference(y, X_full, ["const"] + ctrls + [mpfi_col], cluster_ids=clusters, nw_lags=4)

                test_rows.append({
                    "test_type": f"Intraday_{h_label}",
                    "target": tgt_name,
                    "mpfi_variant": mpfi_col,
                    "n_obs": res_full["n"],
                    "beta_mpfi": res_full["params"][mpfi_col],
                    "t_nw": res_full["t_nw"][mpfi_col],
                    "p_nw": res_full["p_nw"][mpfi_col],
                    "t_cluster": res_full["t_cl"][mpfi_col],
                    "p_cluster": res_full["p_cl"][mpfi_col],
                    "r2_rv_only": res_base["r2"],
                    "r2_rv_plus_mpfi": res_full["r2"],
                    "delta_r2": res_full["r2"] - res_base["r2"],
                })

    # 3. Pillar-by-Pillar Predictive Regressions (1-step ahead, controlling for RV and burst count)
    pillar_rows = []
    for pcol in PILLAR_COLS + ["p3_toxicity_pure"]:
        for tgt_name, tgt_col in [
            (f"Future_logRV_{h1_lbl}", f"fut_log_rv_{h1_lbl}"),
            (f"Future_logBursts_{h1_lbl}", f"fut_log_bursts_{h1_lbl}"),
        ]:
            ctrls = ["log_rv", "log_rv_1h", "log_bursts"]
            sub = idf[["day"] + ctrls + [pcol, tgt_col]].dropna()
            if len(sub) < 40:
                continue
            y = sub[tgt_col].to_numpy(dtype=float)
            clusters = sub["day"].to_numpy()
            X_base = np.column_stack([np.ones(len(sub))] + [sub[c].to_numpy(dtype=float) for c in ctrls])
            X_full = np.column_stack([X_base, sub[pcol].to_numpy(dtype=float)])
            res_base = ols_inference(y, X_base, ["const"] + ctrls, cluster_ids=clusters, nw_lags=4)
            res_full = ols_inference(y, X_full, ["const"] + ctrls + [pcol], cluster_ids=clusters, nw_lags=4)
            pillar_rows.append({
                "pillar": pcol,
                "target": tgt_name,
                "n_obs": res_full["n"],
                "beta": res_full["params"][pcol],
                "t_nw": res_full["t_nw"][pcol],
                "t_cluster": res_full["t_cl"][pcol],
                "p_cluster": res_full["p_cl"][pcol],
                "delta_r2": res_full["r2"] - res_base["r2"],
            })
    pillar_tests_df = pd.DataFrame(pillar_rows)

    # 4. Daily HAR-Style Next-Day Forecasting
    ddf = daily_df.copy()
    ddf["log_rv"] = np.log1p(ddf["rv_bps"].clip(lower=0))
    ddf["log_rv_5d"] = ddf["log_rv"].rolling(5, min_periods=2).mean()
    ddf["log_range"] = np.log1p(ddf["range_bps"].clip(lower=0))
    ddf["fut_log_rv_1d"] = ddf["log_rv"].shift(-1)
    ddf["fut_log_range_1d"] = ddf["log_range"].shift(-1)

    for mpfi_col in ["mpfi_equal", "mpfi_pure", "mpfi_pca"]:
        for tgt_name, tgt_col in [("NextDay_logRV", "fut_log_rv_1d"), ("NextDay_logRange", "fut_log_range_1d")]:
            sub = ddf[["log_rv", "log_rv_5d", mpfi_col, tgt_col]].dropna()
            if len(sub) < 15:
                continue
            y = sub[tgt_col].to_numpy(dtype=float)
            X_base = np.column_stack([np.ones(len(sub)), sub["log_rv"], sub["log_rv_5d"]])
            X_full = np.column_stack([np.ones(len(sub)), sub["log_rv"], sub["log_rv_5d"], sub[mpfi_col]])
            res_base = ols_inference(y, X_base, ["const", "log_rv", "log_rv_5d"], nw_lags=3)
            res_full = ols_inference(y, X_full, ["const", "log_rv", "log_rv_5d", mpfi_col], nw_lags=3)
            test_rows.append({
                "test_type": "Daily_HAR",
                "target": tgt_name,
                "mpfi_variant": mpfi_col,
                "n_obs": res_full["n"],
                "beta_mpfi": res_full["params"][mpfi_col],
                "t_nw": res_full["t_nw"][mpfi_col],
                "p_nw": res_full["p_nw"][mpfi_col],
                "t_cluster": np.nan,
                "p_cluster": np.nan,
                "r2_rv_only": res_base["r2"],
                "r2_rv_plus_mpfi": res_full["r2"],
                "delta_r2": res_full["r2"] - res_base["r2"],
            })

    # 5. OOS Crash/Stress Classification
    oos_h1 = run_oos_crash_classification(idf, f"fut_log_rv_{h1_lbl}", mpfi_col="mpfi_equal")
    oos_h2 = run_oos_crash_classification(idf, f"fut_log_rv_{h2_lbl}", mpfi_col="mpfi_equal")
    for h_label, res in [(h1_lbl, oos_h1), (h2_lbl, oos_h2)]:
        if res.get("n_oos", 0) > 0:
            test_rows.append({
                "test_type": f"OOS_Top10Pct_{h_label}",
                "target": "ROC_AUC_and_PR_AUC",
                "mpfi_variant": "mpfi_equal",
                "n_obs": res["n_oos"],
                "beta_mpfi": res["auc_full"] - res["auc_rv"],
                "t_nw": res["pr_full"] - res["pr_rv"],
                "p_nw": np.nan,
                "t_cluster": np.nan,
                "p_cluster": np.nan,
                "r2_rv_only": res["auc_rv"],
                "r2_rv_plus_mpfi": res["auc_full"],
                "delta_r2": res["auc_full"] - res["auc_rv"],
            })

    tests_df = pd.DataFrame(test_rows)
    return ortho_df, tests_df, pillar_tests_df, {"oos_h1": oos_h1, "oos_h2": oos_h2, "h1_lbl": h1_lbl}


# ---------------------------------------------------------------------------
# Step 4: Publication-Grade Figures
# ---------------------------------------------------------------------------
def plot_all_figures(
    daily_df: pd.DataFrame,
    intraday_df: pd.DataFrame,
    tests_df: pd.DataFrame,
    oos_bundle: Dict[str, object],
    out_dir: Path,
    bucket_min: int = 15,
) -> None:
    plt.rcParams.update({
        "figure.facecolor": "white",
        "axes.grid": True,
        "grid.alpha": 0.25,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "font.size": 10,
    })

    # ---- Figure 1: 58-Day MPFI Timeline ----
    fig, axes = plt.subplots(3, 1, figsize=(12, 8.5), sharex=True, gridspec_kw={"height_ratios": [1.3, 1.0, 0.9]})
    dates = daily_df["date"]

    ax = axes[0]
    ax.axhspan(70, 90, color="#FDE68A", alpha=0.35, label="Strained (70-90)")
    ax.axhspan(90, 100, color="#FCA5A5", alpha=0.35, label="Fragile (>90)")
    ax.plot(dates, daily_df["mpfi_equal_pct"], color="#1D4ED8", lw=2.0, label="MPFI-Equal (Causal Pct)")
    ax.plot(dates, daily_df["mpfi_pca_pct"], color="#7C3AED", lw=1.4, ls="--", alpha=0.85, label="MPFI-PCA (Causal Pct)")
    ax.set_ylabel("MPFI Percentile (0-100)")
    ax.set_ylim(0, 103)
    ax.set_title("Market Plumbing Fragility Index (MPFI) Across Feb-Apr 2025", fontweight="bold")
    ax.legend(loc="upper left", ncol=4, frameon=True, fontsize=8.5)

    for key_day, label in [("20250407", "Apr 7 Tariff Rumor"), ("20250410", "Apr 10")]:
        hit = daily_df.loc[daily_df["day"] == key_day]
        if not hit.empty:
            for a in axes:
                a.axvline(hit["date"].iloc[0], color="#B91C1C", ls=":", lw=1.1, alpha=0.7)
            ax.annotate(label, xy=(hit["date"].iloc[0], 95), xytext=(4, 0),
                        textcoords="offset points", fontsize=8, color="#991B1B", rotation=90, va="top")

    ax = axes[1]
    ax.bar(dates, daily_df["rv_bps"], color="#64748B", alpha=0.75, width=0.7, label="Daily Burst-Path RV (bps)")
    ax.set_ylabel("Realized Vol (bps)")
    ax.legend(loc="upper left", frameon=True, fontsize=8.5)

    ax = axes[2]
    ax.plot(dates, daily_df["ref_price"], color="#0F766E", lw=1.8, label="Reference Price (NQ / QQQ)")
    ax.set_ylabel("Price")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
    ax.legend(loc="upper right", frameon=True, fontsize=8.5)

    fig.tight_layout()
    fig.savefig(out_dir / "fig1_daily_mpfi_timeline.png", dpi=200)
    plt.close(fig)

    # ---- Figure 2: 5-Pillar Heatmap ----
    mat = daily_df[PILLAR_COLS].to_numpy(dtype=float).T
    fig, ax = plt.subplots(figsize=(13, 4.2))
    cmap = plt.cm.RdYlBu_r.copy()
    cmap.set_bad(color="#E5E7EB")
    im = ax.imshow(mat, aspect="auto", cmap=cmap, vmin=-2.5, vmax=3.5, interpolation="nearest")
    ax.set_yticks(range(len(PILLAR_COLS)))
    ax.set_yticklabels([PILLAR_LABELS[c] for c in PILLAR_COLS])
    step = max(1, len(daily_df) // 15)
    xticks = list(range(0, len(daily_df), step))
    ax.set_xticks(xticks)
    ax.set_xticklabels([daily_df["date"].iloc[i].strftime("%b %d") for i in xticks], rotation=35, ha="right")
    ax.set_title("5-Pillar Standardized Plumbing Stress Heatmap (Expanding Causal Baseline)", fontweight="bold")
    cbar = fig.colorbar(im, ax=ax, pad=0.015)
    cbar.set_label("Causal Robust Z-Score (+ = Stress)")
    fig.tight_layout()
    fig.savefig(out_dir / "fig2_pillar_heatmap.png", dpi=200)
    plt.close(fig)

    # ---- Figure 3: Intraday Stress Anatomy ----
    target_cases = [d for d in ["20250407", "20250410"] if d in set(intraday_df["day"])]
    if not target_cases:
        top_days = daily_df.dropna(subset=["mpfi_equal"]).nlargest(2, "mpfi_equal")["day"].tolist()
        target_cases = top_days if top_days else daily_df["day"].tail(1).tolist()

    fig, axes = plt.subplots(len(target_cases), 2, figsize=(13, 4.2 * len(target_cases)), squeeze=False)
    for row_i, case_day in enumerate(target_cases):
        sub = intraday_df.loc[intraday_df["day"] == case_day].copy()
        t_lbl = [ts.strftime("%H:%M") for ts in sub["bucket_end_et"]]
        x_idx = np.arange(len(sub))
        tick_step = max(1, len(sub) // 9)

        axL = axes[row_i, 0]
        axL.plot(x_idx, sub["mpfi_equal_pct"], color="#1D4ED8", lw=2.0, label="MPFI-Equal Pct")
        axL.axhline(90, color="#DC2626", ls="--", lw=1.0, alpha=0.7)
        axL.set_ylim(0, 105)
        axL.set_ylabel("MPFI Percentile", color="#1D4ED8")
        axL.set_title(f"{case_day}: MPFI vs {bucket_min}m Intraday RV", fontweight="bold")
        axR = axL.twinx()
        axR.bar(x_idx, sub["rv_bps"], color="#94A3B8", alpha=0.45, label=f"{bucket_min}m RV (bps)")
        axR.set_ylabel(f"{bucket_min}m RV (bps)", color="#475569")
        axR.spines["top"].set_visible(False)
        axL.set_xticks(x_idx[::tick_step])
        axL.set_xticklabels(t_lbl[::tick_step], rotation=35, ha="right")

        axP = axes[row_i, 1]
        colors = ["#2563EB", "#D97706", "#DC2626", "#7C3AED", "#059669"]
        for c, col in zip(colors, PILLAR_COLS):
            axP.plot(x_idx, sub[col], lw=1.5, label=PILLAR_LABELS[col], color=c)
        axP.axhline(0, color="black", lw=0.8, alpha=0.5)
        axP.set_ylabel("Causal Z-Score")
        axP.set_title(f"{case_day}: Which Plumbing Pipe Cracks First?", fontweight="bold")
        axP.set_xticks(x_idx[::tick_step])
        axP.set_xticklabels(t_lbl[::tick_step], rotation=35, ha="right")
        axP.legend(loc="upper left", fontsize=7.5, ncol=2, frameon=True)

    fig.tight_layout()
    fig.savefig(out_dir / "fig3_intraday_stress_anatomy.png", dpi=200)
    plt.close(fig)

    # ---- Figure 4: Out-of-Sample ROC & Day-Clustered Predictive Incremental R^2 ----
    fig, axes = plt.subplots(1, 2, figsize=(12.5, 4.8))
    h1_lbl = oos_bundle.get("h1_lbl", f"{bucket_min}m")

    ax = axes[0]
    oos_h1 = oos_bundle.get("oos_h1", {})
    if oos_h1.get("n_oos", 0) > 0:
        fpr_rv, tpr_rv = roc_curve_np(oos_h1["y_true"], oos_h1["p_rv"])
        fpr_full, tpr_full = roc_curve_np(oos_h1["y_true"], oos_h1["p_full"])
        ax.plot(fpr_rv, tpr_rv, color="#64748B", lw=2.0, ls="--",
                label=f"RV + Bursts (AUC = {oos_h1['auc_rv']:.3f})")
        ax.plot(fpr_full, tpr_full, color="#1D4ED8", lw=2.2,
                label=f"RV + Bursts + MPFI (AUC = {oos_h1['auc_full']:.3f})")
        ax.plot([0, 1], [0, 1], color="#CBD5E1", lw=1.0, ls=":")
        ax.set_xlabel("False Positive Rate")
        ax.set_ylabel("True Positive Rate")
        ax.set_title(f"OOS Early Warning: Top-10% Next-{h1_lbl} Vol Spike", fontweight="bold")
        ax.legend(loc="lower right", frameon=True)
    else:
        ax.text(0.5, 0.5, "Need more days for OOS ROC", ha="center", va="center")
        ax.set_title("OOS ROC Curve")

    ax = axes[1]
    reg_sub = tests_df.loc[
        (tests_df["mpfi_variant"] == "mpfi_equal") & (~tests_df["test_type"].str.startswith("OOS"))
    ].copy()
    if not reg_sub.empty:
        labels = [f"{r['test_type']}\n{r['target'].replace('Future_', '').replace('NextDay_', '')}"
                  for _, r in reg_sub.iterrows()]
        y_pos = np.arange(len(labels))
        dr2_pct = reg_sub["delta_r2"].to_numpy(dtype=float) * 100.0
        # Use day-clustered t-stat when available (intraday), else NW (daily)
        t_primary = np.where(np.isfinite(reg_sub["t_cluster"]), reg_sub["t_cluster"], reg_sub["t_nw"])
        bar_colors = ["#1D4ED8" if t >= 1.96 else "#DC2626" if t <= -1.96 else "#94A3B8" for t in t_primary]
        ax.barh(y_pos, dr2_pct, color=bar_colors, alpha=0.85)
        ax.set_yticks(y_pos)
        ax.set_yticklabels(labels, fontsize=8)
        ax.set_xlabel("Incremental R² Over Baseline (percentage points)")
        ax.set_title("Predictive Value Added (Blue: t_cl >= 1.96, Red: t_cl <= -1.96)", fontweight="bold")
        for yp, dr, tv in zip(y_pos, dr2_pct, t_primary):
            ax.text(dr + 0.02, yp, f"t={tv:.2f}", va="center", fontsize=8)

    fig.tight_layout()
    fig.savefig(out_dir / "fig4_early_warning_validation.png", dpi=200)
    plt.close(fig)


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description="FIN 556 Market Plumbing Thermometer (MPFI) — v2")
    parser.add_argument("--data-dir", type=Path, default=Path("box_results"),
                        help="Directory containing bursts_<day>.csv and reactions_<day>.csv")
    parser.add_argument("--out-dir", type=Path, default=Path("plumbing_results"),
                        help="Output directory for CSVs and figures")
    parser.add_argument("--download-box", action="store_true",
                        help="Download missing CSVs from Box results folder using box_pipeline.py")
    parser.add_argument("--box-folder", type=str, default=DEFAULT_BOX_RESULTS_FOLDER,
                        help=f"Box results folder ID (default: {DEFAULT_BOX_RESULTS_FOLDER})")
    parser.add_argument("--days", nargs="*", default=None,
                        help="Optional subset of YYYYMMDD trading days")
    parser.add_argument("--bucket-min", type=int, default=15,
                        help="Intraday bucket width in minutes (default: 15; try 5 for high-freq test)")
    parser.add_argument("--trailing-days", type=int, default=0,
                        help="Rolling lookback in trading days (default: 0 = strictly causal EXPANDING window)")
    parser.add_argument("--inspect-schema", action="store_true",
                        help="Print detected CSV columns from the first day and exit")
    args = parser.parse_args()

    if args.download_box:
        download_results_from_box(args.data_dir, args.box_folder, target_days=args.days)

    if args.inspect_schema:
        inspect_schema(args.data_dir)
        return

    day_files = discover_day_files(args.data_dir, target_days=args.days)
    if not day_files:
        print(f"ERROR: No complete (bursts + reactions) day pairs found in {args.data_dir.resolve()}.")
        sys.exit(1)

    print(f"Found {len(day_files)} complete trading days ({min(day_files)} -> {max(day_files)}).")
    daily_raw, intraday_raw = process_all_days(day_files, args.data_dir, bucket_min=args.bucket_min)

    buckets_per_day = int(round(390 / args.bucket_min))
    daily_win = None if args.trailing_days <= 0 else args.trailing_days
    intraday_win = None if args.trailing_days <= 0 else args.trailing_days * buckets_per_day

    daily_mpfi, daily_pca_loadings = build_mpfi(daily_raw, window=daily_win, min_periods=5)
    intraday_mpfi, _ = build_mpfi(intraday_raw, window=intraday_win, min_periods=20)

    ortho_df, tests_df, pillar_tests_df, oos_bundle = run_empirical_validation(
        daily_mpfi, intraday_mpfi, bucket_min=args.bucket_min
    )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    daily_mpfi.to_csv(args.out_dir / "plumbing_daily.csv", index=False)
    intraday_mpfi.to_csv(args.out_dir / "plumbing_intraday.csv", index=False)
    ortho_df.to_csv(args.out_dir / "plumbing_orthogonality.csv", index=False)
    tests_df.to_csv(args.out_dir / "plumbing_predictive_tests.csv", index=False)
    pillar_tests_df.to_csv(args.out_dir / "plumbing_pillar_tests.csv", index=False)

    plot_all_figures(daily_mpfi, intraday_mpfi, tests_df, oos_bundle, args.out_dir, bucket_min=args.bucket_min)

    # Console summary
    win_lbl = "Expanding" if daily_win is None else f"Rolling {args.trailing_days}d"
    print(f"\n================ MPFI v2 SUMMARY ({args.bucket_min}m buckets | {win_lbl}) ================")
    print("Latest Daily PCA Loadings:")
    for col, w in zip(PILLAR_COLS, daily_pca_loadings):
        print(f"  {PILLAR_LABELS[col]:32s}: {w:+.3f}")

    print("\nTop 5 Most Fragile Trading Days (by Causal MPFI-Equal):")
    top5 = daily_mpfi.dropna(subset=["mpfi_equal"]).nlargest(5, "mpfi_equal")[
        ["day", "n_bursts", "rv_bps", "p5_halt_gap_count", "mpfi_equal", "mpfi_equal_pct", "regime"]
    ]
    print(top5.to_string(index=False))

    print(f"\nEarly-Warning Predictive Tests (MPFI-Equal & MPFI-Pure):")
    t_show = tests_df.loc[
        tests_df["mpfi_variant"].isin(["mpfi_equal", "mpfi_pure"]),
        ["test_type", "target", "mpfi_variant", "n_obs", "beta_mpfi", "t_nw", "t_cluster", "r2_rv_only", "r2_rv_plus_mpfi", "delta_r2"]
    ]
    print(t_show.to_string(index=False))

    print("\nPillar-by-Pillar Intraday Predictive Tests (Day-Clustered t-stats):")
    print(pillar_tests_df.to_string(index=False))
    print(f"\nAll CSVs and figures saved to: {args.out_dir.resolve()}")


if __name__ == "__main__":
    main()
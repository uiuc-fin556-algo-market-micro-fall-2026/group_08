#!/usr/bin/env python3
"""shield.py - Defensive Stale-Quote Shield (CQI) built on burst-main (v2: full-sample ready).

Evaluates strictly causal quote-protection shields on Nasdaq passive fills using CME NQ
and local Nasdaq leader signals (reuses box_pipeline.py, burst_events.py, and Box login).

Examples (run inside burst-main):
  # 1-week multi-day walk-forward test (keeps raw Parquets cached for fast tweaks):
  python shield.py --from 2025-03-03 --to 2025-03-07 --keep-raw

  # Full dataset run (skips finished days automatically, deletes raw Parquets after each day):
  python shield.py --all

  # Optional robustness check using capture timestamps instead of exchange timestamps:
  python shield.py --from 2025-03-03 --to 2025-03-07 --keep-raw --ts-col ts_recv_ns --redo

Outputs in shield_results/:
  <day>/summary_<day>.csv     Per-day checkpoint (auto-skipped on resume)
  <day>/sweep_<day>.csv       Per-day wire latency sweep checkpoint
  <day>/ml_<day>.parquet      Compact per-day ML feature/markout cache
  shield_summary.csv          Combined daily summary across all requested days
  shield_latency_sweep.csv    Combined wire latency sweep (4.0..10.0 ms)
  shield_frontier.csv         Out-of-sample rolling walk-forward ML-CQI quantile frontier
  fig_shield_markout_lift.png Equal-weighted multi-day markout lift by symbol
  fig_shield_latency_curve.png Defense value vs. Chicago-to-NJ wire latency
  fig_shield_frontier.png     Out-of-sample Hybrid ML-CQI protection frontier
"""
import argparse
import datetime as dt
import os
import shutil
import sys
import time
import traceback

import numpy as np
import pandas as pd
import pyarrow as pa
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "burst_study"))
import box_pipeline as p
import burst_events as b
import worklog

HERE = p.HERE
CACHE = os.path.join(HERE, "tmp_shield")
OUT = os.path.join(HERE, "shield_results")
NEED = ("cme_l1", "cme_trades", "nasdaq_ticks")
MS = p.MS

# Local NJ leader inside Carteret (from speed-of-adjustment hierarchy)
LOCAL_LEADER = {
    "QQQ": None,     # fastest local equity; no faster NJ equity benchmark
    "TQQQ": "QQQ",
    "SQQQ": "QQQ",
    "NVDA": "QQQ",
    "NVDL": "NVDA",
    "TSLA": "QQQ",
    "TSLL": "TSLA",
}
MARKOUT_HORIZONS = (10, 100, 1000)                  # ms
LATENCY_GRID_MS = (4.0, 4.5, 5.5, 7.0, 10.0)        # ms
TARGET_PULL_PCTS = (0.5, 1.0, 2.0, 4.0, 7.0, 10.0, 15.0, 20.0, 30.0, 40.0, 50.0)
MAX_TRAIN_ROWS = 200_000                            # cap per-fit rows for fast 58-day walk-forward

FEATURE_COLS = [
    "f_nq_ret5", "f_nq_ret20", "f_nq_ofi10", "f_nq_obi",
    "f_ldr_ret5", "f_ldr_ofi5", "f_ldr_obi",
    "f_sym_obi", "f_quiet", "f_nq_x_quiet", "f_spread", "f_is10am",
]


# ------------------------------------------------------------------ Interval Utilities
def merge_intervals(starts, ends, lo=None, hi=None):
    """Merge overlapping [start, end] int64 intervals clipped to [lo, hi]."""
    if len(starts) == 0:
        return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.int64)
    starts = np.asarray(starts, dtype=np.int64)
    ends = np.asarray(ends, dtype=np.int64)
    if lo is not None:
        starts = np.maximum(starts, lo)
    if hi is not None:
        ends = np.minimum(ends, hi)
    ok = ends > starts
    if not np.any(ok):
        return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.int64)
    starts, ends = starts[ok], ends[ok]
    o = np.argsort(starts, kind="stable")
    starts, ends = starts[o], ends[o]
    ms, me = [int(starts[0])], [int(ends[0])]
    for s, e in zip(starts[1:].tolist(), ends[1:].tolist()):
        if s <= me[-1]:
            if e > me[-1]:
                me[-1] = e
        else:
            ms.append(s)
            me.append(e)
    return np.asarray(ms, dtype=np.int64), np.asarray(me, dtype=np.int64)


def union_intervals(iv1, iv2, lo=None, hi=None):
    s = np.concatenate([iv1[0], iv2[0]]) if (len(iv1[0]) or len(iv2[0])) else np.empty(0, np.int64)
    e = np.concatenate([iv1[1], iv2[1]]) if (len(iv1[1]) or len(iv2[1])) else np.empty(0, np.int64)
    return merge_intervals(s, e, lo, hi)


def in_intervals(t, starts, ends):
    """Vectorized check: is each timestamp t inside any merged [starts, ends] interval?"""
    if len(starts) == 0 or len(t) == 0:
        return np.zeros(len(t), dtype=bool)
    idx = np.searchsorted(starts, t, side="right") - 1
    ok = idx >= 0
    out = np.zeros(len(t), dtype=bool)
    out[ok] = t[ok] <= ends[idx[ok]]
    return out


def pct_time_on(ask_iv, bid_iv, t0, t1):
    """Exact % of RTH session a side is pulled (average across Bid and Ask sides)."""
    dur = float(t1 - t0)
    if dur <= 0:
        return 0.0
    ask_on = float(np.sum(ask_iv[1] - ask_iv[0])) if len(ask_iv[0]) else 0.0
    bid_on = float(np.sum(bid_iv[1] - bid_iv[0])) if len(bid_iv[0]) else 0.0
    return 100.0 * 0.5 * (ask_on + bid_on) / dur


# ------------------------------------------------------------------ Data Loading
def fetch_day_files(box, cat, day):
    raw_dir = os.path.join(CACHE, day)
    os.makedirs(raw_dir, exist_ok=True)
    paths = {}
    for k in NEED:
        f = cat[day][k]
        fpath = os.path.join(raw_dir, f"{k}.parquet")
        if os.path.exists(fpath) and os.path.getsize(fpath) == f["size"]:
            print(f"  [cache] {day}/{k}.parquet", flush=True)
        else:
            if shutil.disk_usage(HERE).free < p.MIN_FREE_GB * 1e9:
                raise SystemExit("STOP: low disk space (< 20 GB free)")
            print(f"  [download] {day}/{k}.parquet ({p.bu.human(f['size'])})", flush=True)
            p.download(box, f, fpath)
        paths[k] = fpath
    return raw_dir, paths


def clean_bbo_and_obi(ts, bid, ask, bsz, asz):
    """Build price-change BBO stream and L1 Order-Book Imbalance stream (bid_sz - ask_sz)/(bid_sz + ask_sz)."""
    ok = (bid > 0) & (ask > bid)
    ts, bid, ask = ts[ok], bid[ok], ask[ok]
    bsz = np.nan_to_num(bsz[ok], nan=0.0)
    asz = np.nan_to_num(asz[ok], nan=0.0)
    if len(ts) == 0:
        empty_i, empty_f = np.empty(0, np.int64), np.empty(0, np.float64)
        return (empty_i, empty_f, empty_f, empty_f), (empty_i, empty_f)

    o = np.argsort(ts, kind="stable")
    ts, bid, ask, bsz, asz = ts[o], bid[o], ask[o], bsz[o], asz[o]
    tot = bsz + asz
    obi = np.where(tot > 0, (bsz - asz) / tot, 0.0)

    # Stream 1: Price-only BBO changes (preserves exact BBO tick counts)
    px_chg = np.r_[True, (np.diff(bid) != 0) | (np.diff(ask) != 0)]
    bbo = (ts[px_chg], bid[px_chg], ask[px_chg], 0.5 * (bid[px_chg] + ask[px_chg]))

    # Stream 2: OBI changes (tracks size depletion even before price ticks)
    obi_chg = np.r_[True, px_chg[1:] | (np.abs(np.diff(obi)) > 1e-4)]
    obi_stream = (ts[obi_chg], obi[obi_chg])
    return bbo, obi_stream


def load_day_data(day, paths, symbols, ts_col="ts_event_ns"):
    """Load CME NQ and Nasdaq quote, OBI, and trade streams for one trading day."""
    t0, t1 = p.session(day)
    buf = 5 * 10**9
    eq = pa.compute.equal

    # CME NQ L1 & Trades
    q = p.read(paths["cme_l1"], [ts_col, "symbol", "bid_px_00", "ask_px_00", "bid_sz_00", "ask_sz_00"], ["NQ"])
    nq_ts = p.col(q, ts_col)
    nq_bbo, nq_obi = clean_bbo_and_obi(
        nq_ts,
        p.col(q, "bid_px_00").astype(float),
        p.col(q, "ask_px_00").astype(float),
        p.col(q, "bid_sz_00").astype(float),
        p.col(q, "ask_sz_00").astype(float),
    )
    nt_all, _, _, nm_all = nq_bbo
    m = (nt_all >= t0 - buf) & (nt_all <= t1 + buf)
    nq_t, nq_m = nt_all[m], nm_all[m]
    if len(nq_t):
        keep = np.r_[True, np.diff(nq_m) != 0]
        nq_t, nq_m = nq_t[keep], nq_m[keep]

    mo = (nq_obi[0] >= t0 - buf) & (nq_obi[0] <= t1 + buf)
    nq_obi = (nq_obi[0][mo], nq_obi[1][mo])

    ct = p.read(paths["cme_trades"], [ts_col, "symbol", "size", "aggressor"], ["NQ"])
    ct_ts = p.col(ct, ts_col)
    ct_ag = p.col(ct, "aggressor")
    ct_sd = (ct_ag == "B").astype(np.int8) - (ct_ag == "S").astype(np.int8)
    ct_sz = p.col(ct, "size").astype(float)
    o = np.argsort(ct_ts, kind="stable")
    nq_trd = (ct_ts[o], ct_sd[o], ct_sz[o])

    upd_list = [np.sort(np.concatenate([
        nq_ts[(nq_ts >= t0 - buf) & (nq_ts <= t1)],
        ct_ts[(ct_ts >= t0 - buf) & (ct_ts <= t1)],
    ]))]
    del q, ct

    # Nasdaq ITCH quotes, OBI & trades
    need_syms = set(symbols) | set(p.QUIET_SYMS) | {v for v in LOCAL_LEADER.values() if v}
    nt = p.read(
        paths["nasdaq_ticks"],
        [ts_col, "symbol", "type", "bid_px", "ask_px", "bid_sz", "ask_sz", "price", "size", "aggressor", "kind"],
        need_syms,
    )

    quotes, obis, trades = {}, {}, {}
    for sym in sorted(need_syms):
        x = nt.filter(eq(nt["symbol"], sym))
        ts = p.col(x, ts_col)
        if sym in p.QUIET_SYMS:
            upd_list.append(ts[(ts >= t0 - buf) & (ts <= t1)])
        bbo, obi_s = clean_bbo_and_obi(
            ts,
            p.col(x, "bid_px").astype(float),
            p.col(x, "ask_px").astype(float),
            p.col(x, "bid_sz").astype(float),
            p.col(x, "ask_sz").astype(float),
        )
        quotes[sym] = bbo
        obis[sym] = obi_s

        tx = x.filter(eq(x["type"], "T"))
        tt = p.col(tx, ts_col)
        tpx = p.col(tx, "price").astype(float)
        tsz = p.col(tx, "size").astype(float)
        ag = p.col(tx, "aggressor")
        hid = p.col(tx, "kind") == "P"
        sd = np.where(
            hid,
            p.side_from_price(tt, tpx, (bbo[0], bbo[3])),
            (ag == "B").astype(np.int8) - (ag == "S").astype(np.int8),
        ).astype(np.int8)
        o = np.argsort(tt, kind="stable")
        trades[sym] = (tt[o], sd[o], tpx[o], tsz[o])
    del nt

    all_upd = np.sort(np.concatenate(upd_list))
    return dict(
        day=day, t0=t0, t1=t1, nq=(nq_t, nq_m), nq_obi=nq_obi, nq_trd=nq_trd,
        all_upd=all_upd, quotes=quotes, obis=obis, trades=trades,
    )


# ------------------------------------------------------------------ Signal / Shield Builders
def quiet_counts(all_upd, ref_ts, q_ms=20.0):
    q_ns = int(q_ms * MS)
    return np.searchsorted(all_upd, ref_ts, "left") - np.searchsorted(all_upd, ref_ts - q_ns, "left")


def build_nq_burst_shield(data, sym, W_ms, K, wire_ms, hold_ms, adaptive_quiet=False):
    """Build strictly causal (ask_iv, bid_iv) from CME NQ triggers lagged by wire_ms."""
    nq_t, nq_m = data["nq"]
    t0, t1 = data["t0"], data["t1"]
    sym_sign = int(np.sign(p.LEV[sym]))
    wire_ns, hold_ns = int(wire_ms * MS), int(hold_ms * MS)

    if adaptive_quiet:
        # Asymmetric quiet-adaptive rule: keeps K=2.5 in busy markets, tightens to K=2.0 when quiet
        k_quiet = max(1.0, round(0.80 * K / 0.25) * 0.25)
        trig = b.find_triggers(nq_t, nq_m, W_ms=W_ms, K=k_quiet)
        if len(trig):
            qc = quiet_counts(data["all_upd"], trig["t"].to_numpy() - int(W_ms * MS))
            keep = (qc <= 10) | (np.abs(trig["move"].to_numpy()) >= K - 1e-9)
            trig = trig[keep]
    else:
        trig = b.find_triggers(nq_t, nq_m, W_ms=W_ms, K=K)

    if len(trig) == 0:
        empty = (np.empty(0, np.int64), np.empty(0, np.int64))
        return empty, empty

    act_t = trig["t"].to_numpy(np.int64) + wire_ns
    eff_dir = trig["dir"].to_numpy(np.int8) * sym_sign  # +1 endangers Ask; -1 endangers Bid
    ask_s = act_t[eff_dir > 0]
    bid_s = act_t[eff_dir < 0]
    return (
        merge_intervals(ask_s, ask_s + hold_ns, t0, t1),
        merge_intervals(bid_s, bid_s + hold_ns, t0, t1),
    )


def build_local_domino_shield(data, sym, W_ms, local_ms, hold_ms, local_thresh_map):
    """Pure Carteret NJ shield watching local leader (QQQ / NVDA / TSLA) with no Chicago wire."""
    leader = LOCAL_LEADER.get(sym)
    empty = (np.empty(0, np.int64), np.empty(0, np.int64))
    if leader is None:
        return empty, empty

    t0, t1 = data["t0"], data["t1"]
    lt, _, _, lm = data["quotes"][leader]
    if len(lt) < 2:
        return empty, empty
    keep = np.r_[True, np.diff(lm) != 0]
    lt, lm = lt[keep], lm[keep]

    W_ns = int(W_ms * MS)
    j = np.searchsorted(lt, lt - W_ns, side="right") - 1
    ok = j >= 0
    ret_bps = np.zeros(len(lt), dtype=np.float64)
    ret_bps[ok] = 1e4 * (lm[ok] - lm[j[ok]]) / lm[j[ok]]
    thresh = local_thresh_map.get(leader, 1.0)
    hit = ok & (np.abs(ret_bps) >= thresh)
    if not np.any(hit):
        return empty, empty

    rel_sign = int(np.sign(p.LEV[sym])) * int(np.sign(p.LEV[leader]))
    eff_dir = np.where(ret_bps[hit] > 0, 1, -1) * rel_sign
    act_t = lt[hit] + int(local_ms * MS)
    hold_ns = int(hold_ms * MS)
    ask_s = act_t[eff_dir > 0]
    bid_s = act_t[eff_dir < 0]
    return (
        merge_intervals(ask_s, ask_s + hold_ns, t0, t1),
        merge_intervals(bid_s, bid_s + hold_ns, t0, t1),
    )


# ------------------------------------------------------------------ Trade & BBO Evaluation
def prepare_passive_trades(data, sym):
    """Build per-trade markout ground truth for all signed Nasdaq RTH trades."""
    t0, t1 = data["t0"], data["t1"]
    qt, qb, qa, qm = data["quotes"][sym]
    tt, sd, px, sz = data["trades"][sym]
    ok = (tt >= t0 + 10**9) & (tt <= t1 - 2 * 10**9) & (sd != 0) & (sz > 0)
    tt, sd, px, sz = tt[ok], sd[ok], px[ok], sz[ok]
    if len(tt) == 0 or len(qt) == 0:
        return pd.DataFrame()

    m0 = p.at((qt, qm), tt - 1)
    b0 = p.at((qt, qb), tt - 1)
    a0 = p.at((qt, qa), tt - 1)
    valid = np.isfinite(m0) & (m0 > 0) & np.isfinite(b0) & np.isfinite(a0) & (a0 > b0)
    tt, sd, px, sz, m0, b0, a0 = tt[valid], sd[valid], px[valid], sz[valid], m0[valid], b0[valid], a0[valid]
    if len(tt) == 0:
        return pd.DataFrame()

    df = pd.DataFrame({
        "ts": tt,
        "aggr": sd,
        "px": px,
        "size": sz,
        "mid0": m0,
        "spread_bps": 1e4 * (a0 - b0) / m0,
    })
    for h in MARKOUT_HORIZONS:
        mh = p.at((qt, qm), tt + h * MS)
        df[f"mo_{h}ms"] = 1e4 * (-sd) * (mh - px) / m0
    return df.dropna(subset=[f"mo_{h}ms" for h in MARKOUT_HORIZONS]).reset_index(drop=True)


def bbo_coverage_accuracy(data, sym, ask_iv, bid_iv):
    """IEX-style Coverage (% of adverse BBO ticks predicted) & Accuracy (% of episodes confirmed)."""
    t0, t1 = data["t0"], data["t1"]
    qt, qb, qa, _ = data["quotes"][sym]
    in_rth = (qt >= t0) & (qt <= t1)
    qt, qb, qa = qt[in_rth], qb[in_rth], qa[in_rth]
    if len(qt) < 2:
        return np.nan, np.nan

    ask_chg = np.flatnonzero(np.diff(qa) != 0) + 1
    ask_t, ask_up = qt[ask_chg], qa[ask_chg] > qa[ask_chg - 1]
    bid_chg = np.flatnonzero(np.diff(qb) != 0) + 1
    bid_t, bid_dn = qt[bid_chg], qb[bid_chg] < qb[bid_chg - 1]

    adv_ask_t, adv_bid_t = ask_t[ask_up], bid_t[bid_dn]
    tot_adv = len(adv_ask_t) + len(adv_bid_t)
    if tot_adv == 0:
        coverage = np.nan
    else:
        cov_ask = int(np.sum(in_intervals(adv_ask_t - 1, ask_iv[0], ask_iv[1])))
        cov_bid = int(np.sum(in_intervals(adv_bid_t - 1, bid_iv[0], bid_iv[1])))
        coverage = 100.0 * (cov_ask + cov_bid) / tot_adv

    hits, total_ep = 0, len(ask_iv[0]) + len(bid_iv[0])
    if total_ep == 0:
        accuracy = np.nan
    else:
        if len(ask_iv[0]) and len(ask_t):
            j = np.searchsorted(ask_t, ask_iv[0], side="right")
            ok = j < len(ask_t)
            jj = np.minimum(j, len(ask_t) - 1)
            hits += int(np.sum(ok & (ask_t[jj] <= ask_iv[1]) & ask_up[jj]))
        if len(bid_iv[0]) and len(bid_t):
            j = np.searchsorted(bid_t, bid_iv[0], side="right")
            ok = j < len(bid_t)
            jj = np.minimum(j, len(bid_t) - 1)
            hits += int(np.sum(ok & (bid_t[jj] <= bid_iv[1]) & bid_dn[jj]))
        accuracy = 100.0 * hits / total_ep

    return coverage, accuracy


def score_shield_on_trades(df, blocked, day_on_pct, coverage, accuracy, meta):
    """Volume-weighted execution quality metrics comparing Baseline vs. Shielded (Kept vs. Blocked)."""
    sz = df["size"].to_numpy(dtype=np.float64)
    tot_vol = float(sz.sum())
    mo10 = df["mo_10ms"].to_numpy(dtype=np.float64)
    mo100 = df["mo_100ms"].to_numpy(dtype=np.float64)
    mo1000 = df["mo_1000ms"].to_numpy(dtype=np.float64)

    wmean = lambda v, w: float(np.sum(v * w) / np.sum(w)) if np.sum(w) > 0 else np.nan
    toxic, benign, kept = mo100 < 0, mo100 >= 0, ~blocked

    tox_vol, ben_vol = float(sz[toxic].sum()), float(sz[benign].sum())
    tox_loss_total = float(np.sum(np.abs(mo100[toxic]) * sz[toxic]))
    tox_loss_dodged = float(np.sum(np.abs(mo100[toxic & blocked]) * sz[toxic & blocked]))

    base_mo100 = wmean(mo100, sz)
    kept_mo100 = wmean(mo100[kept], sz[kept])
    blk_mo100 = wmean(mo100[blocked], sz[blocked])

    return dict(
        **meta,
        trades=len(df),
        total_vol=int(tot_vol),
        pct_day_on=round(day_on_pct, 4) if np.isfinite(day_on_pct) else np.nan,
        uptime_pct=round(100.0 - day_on_pct, 4) if np.isfinite(day_on_pct) else np.nan,
        coverage_pct=round(coverage, 2) if np.isfinite(coverage) else np.nan,
        accuracy_pct=round(accuracy, 2) if np.isfinite(accuracy) else np.nan,
        blocked_vol_pct=round(100.0 * float(sz[blocked].sum()) / tot_vol, 2) if tot_vol > 0 else np.nan,
        tox_vol_dodged_pct=round(100.0 * float(sz[toxic & blocked].sum()) / tox_vol, 2) if tox_vol > 0 else np.nan,
        tox_loss_dodged_pct=round(100.0 * tox_loss_dodged / tox_loss_total, 2) if tox_loss_total > 0 else np.nan,
        benign_vol_kept_pct=round(100.0 * float(sz[benign & kept].sum()) / ben_vol, 2) if ben_vol > 0 else np.nan,
        base_mo_10ms=round(wmean(mo10, sz), 3),
        kept_mo_10ms=round(wmean(mo10[kept], sz[kept]), 3),
        base_mo_100ms=round(base_mo100, 3),
        kept_mo_100ms=round(kept_mo100, 3),
        blocked_mo_100ms=round(blk_mo100, 3) if np.isfinite(blk_mo100) else np.nan,
        mo_lift_100ms=round(kept_mo100 - base_mo100, 3) if np.isfinite(kept_mo100) else np.nan,
        base_mo_1000ms=round(wmean(mo1000, sz), 3),
        kept_mo_1000ms=round(wmean(mo1000[kept], sz[kept]), 3),
    )


# ------------------------------------------------------------------ Hybrid ML-CQI Features & Solver
def rolling_ofi(trd_t, trd_sd, trd_sz, query_t, win_ms):
    """Strictly causal order-flow imbalance in (query_t - win_ms, query_t]."""
    if len(trd_t) == 0 or len(query_t) == 0:
        return np.zeros(len(query_t), dtype=np.float64)
    cb = np.r_[0.0, np.cumsum(np.where(trd_sd > 0, trd_sz, 0.0))]
    cs = np.r_[0.0, np.cumsum(np.where(trd_sd < 0, trd_sz, 0.0))]
    hi = np.searchsorted(trd_t, query_t, side="right")
    lo = np.searchsorted(trd_t, query_t - int(win_ms * MS), side="right")
    bv, sv = cb[hi] - cb[lo], cs[hi] - cs[lo]
    tot = bv + sv
    return np.where(tot > 0, (bv - sv) / tot, 0.0)


def build_ml_features(data, sym, df, wire_ms, local_ms):
    """Strictly causal per-trade feature matrix aligned to the passive quote's endangered side."""
    tt = df["ts"].to_numpy(np.int64)
    ag = df["aggr"].to_numpy(np.float64)
    sym_sign = float(np.sign(p.LEV[sym]))
    align_nq = ag * sym_sign

    # Chicago NQ features observed at t - wire_ms
    t_cme = tt - int(wire_ms * MS)
    nq = data["nq"]
    nq_now = p.at(nq, t_cme)
    nq_5 = p.at(nq, t_cme - 5 * MS)
    nq_20 = p.at(nq, t_cme - 20 * MS)
    nq_ret5 = np.clip(np.nan_to_num(1e4 * (nq_now - nq_5) / nq_5) * align_nq, -30, 30)
    nq_ret20 = np.clip(np.nan_to_num(1e4 * (nq_now - nq_20) / nq_20) * align_nq, -50, 50)
    nq_ofi10 = rolling_ofi(*data["nq_trd"], t_cme, 10.0) * align_nq
    nq_obi = np.nan_to_num(p.at(data["nq_obi"], t_cme), nan=0.0) * align_nq

    # Quiet flag before the 5ms CME window (Table 11)
    q_flag = (quiet_counts(data["all_upd"], t_cme - 5 * MS, 20.0) <= 10).astype(np.float64)

    # Local NJ leader features observed at t - local_ms
    t_loc = tt - int(local_ms * MS)
    leader = LOCAL_LEADER.get(sym)
    if leader is not None:
        rel_sign = sym_sign * float(np.sign(p.LEV[leader]))
        align_loc = ag * rel_sign
        lqt, _, _, lqm = data["quotes"][leader]
        lm_now = p.at((lqt, lqm), t_loc)
        lm_5 = p.at((lqt, lqm), t_loc - 5 * MS)
        ldr_ret5 = np.clip(np.nan_to_num(1e4 * (lm_now - lm_5) / lm_5) * align_loc, -30, 30)
        ltt, lsd, _, lsz = data["trades"][leader]
        ldr_ofi5 = rolling_ofi(ltt, lsd, lsz, t_loc, 5.0) * align_loc
        ldr_obi = np.nan_to_num(p.at(data["obis"][leader], t_loc), nan=0.0) * align_loc
    else:
        ldr_ret5 = np.zeros(len(tt), dtype=np.float64)
        ldr_ofi5 = np.zeros(len(tt), dtype=np.float64)
        ldr_obi = np.zeros(len(tt), dtype=np.float64)

    # Symbol's own L1 order-book imbalance strictly before cancel window (t - local_ms)
    sym_obi = np.nan_to_num(p.at(data["obis"][sym], t_loc), nan=0.0) * ag

    # 10:00 ET news minute indicator (Table 11)
    sec_since_open = (tt - data["t0"]) / 1e9
    is_10am = ((sec_since_open >= 1800.0) & (sec_since_open < 1860.0)).astype(np.float64)

    X = np.column_stack([
        nq_ret5, nq_ret20, nq_ofi10, nq_obi,
        ldr_ret5, ldr_ofi5, ldr_obi,
        sym_obi, q_flag, nq_ret5 * q_flag,
        np.clip(df["spread_bps"].to_numpy(float), 0, 50),
        is_10am,
    ])
    return np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32)


def fit_logistic_l2(X, y, l2=1.0, seed=42):
    """Lightweight L2-regularized logistic regression with deterministic subsampling cap."""
    if len(X) > MAX_TRAIN_ROWS:
        rng = np.random.default_rng(seed)
        idx = rng.choice(len(X), size=MAX_TRAIN_ROWS, replace=False)
        X, y = X[idx], y[idx]
    X = X.astype(np.float64, copy=False)
    mu = X.mean(axis=0)
    sd = np.where(X.std(axis=0) > 1e-8, X.std(axis=0), 1.0)
    Xs = (X - mu) / sd
    Xb = np.column_stack([np.ones(len(Xs)), Xs])
    n, d = Xb.shape

    def loss_grad(w):
        z = np.clip(Xb @ w, -30.0, 30.0)
        prob = 1.0 / (1.0 + np.exp(-z))
        reg = 0.5 * l2 * np.sum(w[1:] ** 2) / n
        loss = -np.mean(y * np.log(prob + 1e-12) + (1.0 - y) * np.log(1.0 - prob + 1e-12)) + reg
        grad = (Xb.T @ (prob - y)) / n
        grad[1:] += (l2 / n) * w[1:]
        return loss, grad

    w0 = np.zeros(d)
    try:
        from scipy.optimize import minimize
        res = minimize(loss_grad, w0, jac=True, method="L-BFGS-B", options={"maxiter": 150})
        w = res.x
    except ImportError:
        w = w0
        for _ in range(250):
            _, g = loss_grad(w)
            w -= 0.5 * g
    return dict(w=w, mu=mu, sd=sd)


def predict_logistic(model, X):
    Xs = (X.astype(np.float64, copy=False) - model["mu"]) / model["sd"]
    z = np.clip(model["w"][0] + Xs @ model["w"][1:], -30.0, 30.0)
    return 1.0 / (1.0 + np.exp(-z))


# ------------------------------------------------------------------ Per-Day Processing
def day_paths(day):
    d = os.path.join(OUT, day)
    return (
        d,
        os.path.join(d, f"summary_{day}.csv"),
        os.path.join(d, f"sweep_{day}.csv"),
        os.path.join(d, f"ml_{day}.parquet"),
    )


def run_single_day(day, box, cat, symbols, a, local_thresh_map):
    d_out, sum_p, swp_p, ml_p = day_paths(day)
    if not a.redo and all(os.path.exists(f) for f in (sum_p, swp_p, ml_p)):
        print(f"  [skip] {day} already completed (use --redo to recompute)", flush=True)
        return

    raw_dir, paths = fetch_day_files(box, cat, day)
    t_start = time.time()
    try:
        data = load_day_data(day, paths, symbols, ts_col=a.ts_col)
        summary_rows, sweep_rows, ml_frames = [], [], []

        for sym in symbols:
            df = prepare_passive_trades(data, sym)
            if df.empty:
                continue
            tt = df["ts"].to_numpy(np.int64)
            ag = df["aggr"].to_numpy(np.int8)

            # Build the 4 rule-based shields
            nq_iv = build_nq_burst_shield(data, sym, a.w, a.k, a.wire_ms, a.hold_ms, adaptive_quiet=False)
            ad_iv = build_nq_burst_shield(data, sym, a.w, a.k, a.wire_ms, a.hold_ms, adaptive_quiet=True)
            lc_iv = build_local_domino_shield(data, sym, a.w, a.local_ms, a.hold_ms, local_thresh_map)
            hy_iv = (
                union_intervals(nq_iv[0], lc_iv[0], data["t0"], data["t1"]),
                union_intervals(nq_iv[1], lc_iv[1], data["t0"], data["t1"]),
            )

            for name, (ask_iv, bid_iv) in [
                ("nq_burst", nq_iv),
                ("nq_quiet_adaptive", ad_iv),
                ("local_domino", lc_iv),
                ("hybrid_union", hy_iv),
            ]:
                blk = np.where(ag > 0, in_intervals(tt, *ask_iv), in_intervals(tt, *bid_iv))
                on_pct = pct_time_on(ask_iv, bid_iv, data["t0"], data["t1"])
                cov, acc = bbo_coverage_accuracy(data, sym, ask_iv, bid_iv)
                summary_rows.append(score_shield_on_trades(
                    df, blk, on_pct, cov, acc,
                    dict(day=day, symbol=sym, shield=name, wire_ms=a.wire_ms, hold_ms=a.hold_ms),
                ))

            # Wire latency sensitivity sweep for Chicago NQ burst shield
            for w_lat in LATENCY_GRID_MS:
                ask_iv, bid_iv = build_nq_burst_shield(data, sym, a.w, a.k, w_lat, a.hold_ms, adaptive_quiet=False)
                blk = np.where(ag > 0, in_intervals(tt, *ask_iv), in_intervals(tt, *bid_iv))
                on_pct = pct_time_on(ask_iv, bid_iv, data["t0"], data["t1"])
                cov, acc = bbo_coverage_accuracy(data, sym, ask_iv, bid_iv)
                sweep_rows.append(score_shield_on_trades(
                    df, blk, on_pct, cov, acc,
                    dict(day=day, symbol=sym, shield="nq_burst", wire_ms=w_lat, hold_ms=a.hold_ms),
                ))

            # Compact ML feature cache for OOS walk-forward
            X = build_ml_features(data, sym, df, a.wire_ms, a.local_ms)
            ml_df = pd.DataFrame(X, columns=FEATURE_COLS)
            ml_df.insert(0, "symbol", sym)
            ml_df["size"] = df["size"].to_numpy(np.float32)
            for h in MARKOUT_HORIZONS:
                ml_df[f"mo_{h}ms"] = df[f"mo_{h}ms"].to_numpy(np.float32)
            ml_frames.append(ml_df)

        os.makedirs(d_out, exist_ok=True)
        pd.DataFrame(summary_rows).to_csv(sum_p + ".part", index=False)
        os.replace(sum_p + ".part", sum_p)
        pd.DataFrame(sweep_rows).to_csv(swp_p + ".part", index=False)
        os.replace(swp_p + ".part", swp_p)
        if ml_frames:
            pd.concat(ml_frames, ignore_index=True).to_parquet(ml_p + ".part", index=False, compression="snappy")
            os.replace(ml_p + ".part", ml_p)
        print(f"  done {day} in {time.time() - t_start:.1f}s", flush=True)
    finally:
        if not a.keep_raw:
            shutil.rmtree(raw_dir, ignore_errors=True)


# ------------------------------------------------------------------ Walk-Forward ML Evaluation
def evaluate_ml_walkforward(days, symbols, train_window=5):
    """Rolling walk-forward L2 logistic CQI evaluated at strictly OOS training-set risk quantiles."""
    frontier_rows = []
    for sym in symbols:
        # Pre-check which days have ML cache for this symbol
        valid_days = [d for d in days if os.path.exists(day_paths(d)[3])]
        if not valid_days:
            continue

        if len(valid_days) == 1:
            day = valid_days[0]
            df = pd.read_parquet(day_paths(day)[3], filters=[("symbol", "==", sym)])
            cut = len(df) // 2
            if cut < 200:
                continue
            X_tr = df.iloc[:cut][FEATURE_COLS].to_numpy()
            y_tr = (df.iloc[:cut]["mo_100ms"].to_numpy() < 0).astype(np.float64)
            if len(np.unique(y_tr)) < 2:
                continue
            model = fit_logistic_l2(X_tr, y_tr, seed=int(day))
            p_tr = predict_logistic(model, X_tr)
            df_te = df.iloc[cut:].reset_index(drop=True)
            p_te = predict_logistic(model, df_te[FEATURE_COLS].to_numpy())
            for q in TARGET_PULL_PCTS:
                th = float(np.quantile(p_tr, 1.0 - q / 100.0))
                frontier_rows.append(score_shield_on_trades(
                    df_te, p_te >= th, np.nan, np.nan, np.nan,
                    dict(day=day, symbol=sym, shield="hybrid_ml_cqi_halfday",
                         target_pull_pct=q, prob_thresh=round(th, 4)),
                ))
        else:
            # Multi-day rolling window: train on prior `train_window` days, test strictly OOS on day k
            cache = {}
            for k in range(1, len(valid_days)):
                tr_days = valid_days[max(0, k - train_window):k]
                te_day = valid_days[k]
                # Keep only rolling window + test day in RAM
                keep_set = set(tr_days) | {te_day}
                for old_d in list(cache.keys()):
                    if old_d not in keep_set:
                        del cache[old_d]
                for d in keep_set:
                    if d not in cache:
                        cache[d] = pd.read_parquet(day_paths(d)[3], filters=[("symbol", "==", sym)])

                tr_parts = [cache[d] for d in tr_days if len(cache[d]) > 0]
                df_te = cache[te_day]
                if not tr_parts or len(df_te) < 50:
                    continue
                df_tr = pd.concat(tr_parts, ignore_index=True)
                X_tr = df_tr[FEATURE_COLS].to_numpy()
                y_tr = (df_tr["mo_100ms"].to_numpy() < 0).astype(np.float64)
                if len(np.unique(y_tr)) < 2:
                    continue
                model = fit_logistic_l2(X_tr, y_tr, seed=int(te_day))
                # Estimate quantile cutoffs strictly on training predictions (zero test lookahead)
                sub_tr = X_tr if len(X_tr) <= MAX_TRAIN_ROWS else X_tr[::max(1, len(X_tr) // MAX_TRAIN_ROWS)]
                p_tr = predict_logistic(model, sub_tr)
                p_te = predict_logistic(model, df_te[FEATURE_COLS].to_numpy())
                for q in TARGET_PULL_PCTS:
                    th = float(np.quantile(p_tr, 1.0 - q / 100.0))
                    frontier_rows.append(score_shield_on_trades(
                        df_te, p_te >= th, np.nan, np.nan, np.nan,
                        dict(day=te_day, symbol=sym, shield="hybrid_ml_cqi_wf",
                             target_pull_pct=q, prob_thresh=round(th, 4)),
                    ))
    return pd.DataFrame(frontier_rows)


# ------------------------------------------------------------------ Plotting
def save_plots(summary_df, sweep_df, frontier_df, n_days):
    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
    NAVY, ORANGE, TEAL, SLATE = "#13294B", "#E84A27", "#1BAF7A", "#64748B"
    order = [s for s in ("QQQ", "TQQQ", "SQQQ", "NVDA", "NVDL", "TSLA", "TSLL") if s in set(summary_df.symbol)]
    tag = f"{n_days} day" if n_days == 1 else f"{n_days} days, equal-weighted"

    # 1. Markout Lift Comparison (Baseline vs Kept vs Blocked for Hybrid Union)
    sub = summary_df[summary_df["shield"] == "hybrid_union"].groupby("symbol", as_index=False)[
        ["base_mo_100ms", "kept_mo_100ms", "blocked_mo_100ms"]
    ].mean().set_index("symbol").loc[order].reset_index()
    if len(sub):
        fig, ax = plt.subplots(figsize=(9.2, 4.5))
        x = np.arange(len(sub))
        w = 0.26
        ax.bar(x - w, sub["base_mo_100ms"], w, color=SLATE, label="Baseline (no shield)")
        ax.bar(x, sub["kept_mo_100ms"], w, color=TEAL, label="Kept fills (shielded)")
        ax.bar(x + w, sub["blocked_mo_100ms"], w, color=ORANGE, label="Blocked fills (snipes dodged)")
        ax.axhline(0, color="#94A3B8", lw=0.8)
        ax.set_xticks(x, sub["symbol"])
        ax.set_ylabel("Volume-weighted 100 ms markout (bps)")
        ax.set_title(f"Passive Fill Markout: Baseline vs. Shielded vs. Blocked ({tag})", loc="left", weight="bold", color=NAVY)
        ax.legend(frameon=False, ncol=3, loc="lower left")
        fig.tight_layout()
        fig.savefig(os.path.join(OUT, "fig_shield_markout_lift.png"), dpi=140)
        plt.close(fig)

    # 2. Latency Sensitivity Curve (Chicago NQ vs Local NJ Domino)
    if len(sweep_df):
        fig, ax = plt.subplots(figsize=(9.0, 4.5))
        colors = dict(zip(["QQQ", "TQQQ", "SQQQ", "NVDA", "NVDL", "TSLA", "TSLL"],
                          ["#1BAF7A", "#13294B", "#E84A27", "#7A4FD0", "#C04F9B", "#475569", "#B58A00"]))
        nq_sw = sweep_df[sweep_df["shield"] == "nq_burst"].groupby(["symbol", "wire_ms"], as_index=False)["mo_lift_100ms"].mean()
        loc_sw = summary_df[summary_df["shield"] == "local_domino"].groupby("symbol")["mo_lift_100ms"].mean()
        for sym in order:
            g = nq_sw[nq_sw["symbol"] == sym].sort_values("wire_ms")
            if len(g):
                ax.plot(g["wire_ms"], g["mo_lift_100ms"], "-o", lw=1.8, ms=4.5, color=colors[sym], label=f"{sym} (CME NQ)")
            if sym in loc_sw and np.isfinite(loc_sw[sym]) and LOCAL_LEADER.get(sym) is not None:
                ax.axhline(loc_sw[sym], ls="--", lw=1.0, alpha=0.55, color=colors[sym])
        ax.axvline(3.9, color="#94A3B8", ls=":", lw=1.1)
        ax.text(3.95, ax.get_ylim()[1] * 0.90, "3.9 ms\n(speed of light)", fontsize=7.5, color=SLATE)
        ax.set_xlabel("Chicago-to-New Jersey wire + cancel latency (ms)")
        ax.set_ylabel("100 ms Markout improvement vs. baseline (bps)")
        ax.set_title(f"Defense Value vs. Wire Latency ({tag}; solid = CME NQ, dashed = Local NJ)", loc="left", weight="bold", color=NAVY)
        ax.legend(frameon=False, ncol=4, fontsize=8)
        fig.tight_layout()
        fig.savefig(os.path.join(OUT, "fig_shield_latency_curve.png"), dpi=140)
        plt.close(fig)

    # 3. Hybrid ML-CQI Quantile Protection Frontier
    if len(frontier_df):
        fig, ax = plt.subplots(figsize=(8.8, 4.5))
        n_oos = frontier_df["day"].nunique()
        for sym in [s for s in ("QQQ", "TQQQ", "SQQQ", "NVDL", "TSLL") if s in set(frontier_df["symbol"])]:
            g = frontier_df[frontier_df["symbol"] == sym].groupby("target_pull_pct", as_index=False)[
                ["tox_loss_dodged_pct", "benign_vol_kept_pct"]
            ].mean()
            benign_missed = 100.0 - g["benign_vol_kept_pct"]
            o = np.argsort(benign_missed)
            ax.plot(benign_missed.iloc[o], g["tox_loss_dodged_pct"].iloc[o], "-o", ms=3.5, lw=1.8, label=sym)
        ax.plot([0, 50], [0, 50], ls=":", color="#94A3B8", lw=1.0, label="Random pull (no skill)")
        ax.set_xlim(0, 50)
        ax.set_ylim(0, 100)
        ax.set_xlabel("Benign passive volume missed (%)")
        ax.set_ylabel("Toxic markout loss dodged (%)")
        ax.set_title(f"Out-of-Sample Hybrid ML-CQI Protection Frontier ({n_oos} OOS day{'s' if n_oos != 1 else ''})", loc="left", weight="bold", color=NAVY)
        ax.legend(frameon=False, ncol=3, loc="lower right")
        fig.tight_layout()
        fig.savefig(os.path.join(OUT, "fig_shield_frontier.png"), dpi=140)
        plt.close(fig)


# ------------------------------------------------------------------ Main Runner
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--all", action="store_true", help="Run all ready weekday sessions on Box")
    ap.add_argument("--days", type=lambda x: [p.parse_day(d) for d in x.split(",") if d])
    ap.add_argument("--from", dest="start", type=p.parse_day)
    ap.add_argument("--to", dest="end", type=p.parse_day)
    ap.add_argument("--symbols", default="QQQ,TQQQ,SQQQ,NVDA,NVDL,TSLA,TSLL")
    ap.add_argument("--w", type=float, default=5.0, help="NQ burst window (ms)")
    ap.add_argument("--k", type=float, default=2.5, help="NQ burst threshold (points)")
    ap.add_argument("--wire-ms", type=float, default=4.5, help="CME->NJ microwave + cancel latency (ms)")
    ap.add_argument("--local-ms", type=float, default=0.20, help="Internal NJ leader reaction + cancel latency (ms)")
    ap.add_argument("--local-qqq-bps", type=float, default=1.0, help="Local NJ trigger for QQQ leader (bps)")
    ap.add_argument("--local-stock-bps", type=float, default=4.5, help="Local NJ trigger for NVDA/TSLA leaders (bps)")
    ap.add_argument("--hold-ms", type=float, default=15.0, help="Quote protection hold window (ms)")
    ap.add_argument("--train-window", type=int, default=5, help="Rolling prior days for ML-CQI training")
    ap.add_argument("--ts-col", choices=["ts_event_ns", "ts_recv_ns"], default="ts_event_ns")
    ap.add_argument("--keep-raw", action="store_true", help="Keep downloaded Parquets in tmp_shield/ for fast reruns")
    ap.add_argument("--redo", action="store_true", help="Recompute days even if checkpoints already exist")
    a = ap.parse_args()

    if sum([bool(a.all), bool(a.days), bool(a.start or a.end)]) != 1:
        ap.error("Specify exactly one of: --all, --days, or --from/--to")

    symbols = [s.strip().upper() for s in a.symbols.split(",") if s.strip()]
    local_thresh_map = {"QQQ": a.local_qqq_bps, "NVDA": a.local_stock_bps, "TSLA": a.local_stock_bps}

    worklog.note()
    os.makedirs(OUT, exist_ok=True)
    pa.set_cpu_count(8)

    box = p.bu.Box()
    cat = p.catalog(box)
    all_ready = [
        d for d in sorted(cat)
        if all(k in cat[d] for k in NEED)
        and dt.datetime.strptime(d, "%Y%m%d").weekday() < 5
        and d not in p.HOLIDAYS
    ]
    asked = all_ready if a.all else p.pick_days(a)
    ready = [d for d in asked if d in set(all_ready)]
    missing = [d for d in asked if d not in set(all_ready)]
    if missing:
        print(f"Skipping days missing feeds on Box: {missing}", flush=True)
    if not ready:
        sys.exit("No requested days have cme_l1 + cme_trades + nasdaq_ticks on Box.")

    print(f"Running {len(ready)} trading day(s): {ready[0]} .. {ready[-1]} (ts={a.ts_col}, local_stock={a.local_stock_bps} bps)", flush=True)
    failed = []
    for idx, day in enumerate(ready, 1):
        print(f"\n[{idx}/{len(ready)}] Day {day}", flush=True)
        try:
            run_single_day(day, box, cat, symbols, a, local_thresh_map)
        except Exception as e:
            failed.append(day)
            print(f"  FAILED {day}: {type(e).__name__}: {e}", flush=True)
            traceback.print_exc()

    done_days = [d for d in ready if os.path.exists(day_paths(d)[1]) and os.path.exists(day_paths(d)[2])]
    if not done_days:
        sys.exit("No completed days to aggregate.")

    summary_df = pd.concat([pd.read_csv(day_paths(d)[1], dtype={"day": str}) for d in done_days], ignore_index=True)
    sweep_df = pd.concat([pd.read_csv(day_paths(d)[2], dtype={"day": str}) for d in done_days], ignore_index=True)

    print(f"\nRunning Out-of-Sample Walk-Forward ML-CQI across {len(done_days)} day(s) (train_window={a.train_window})...", flush=True)
    frontier_df = evaluate_ml_walkforward(done_days, symbols, train_window=a.train_window)

    summary_df.to_csv(os.path.join(OUT, "shield_summary.csv"), index=False)
    sweep_df.to_csv(os.path.join(OUT, "shield_latency_sweep.csv"), index=False)
    frontier_df.to_csv(os.path.join(OUT, "shield_frontier.csv"), index=False)
    save_plots(summary_df, sweep_df, frontier_df, len(done_days))

    # Print clean equal-weighted multi-day summary + % of days with positive lift
    pd.set_option("display.width", 220)
    pd.set_option("display.max_columns", 20)
    num_cols = ["pct_day_on", "coverage_pct", "accuracy_pct", "blocked_vol_pct",
                "tox_loss_dodged_pct", "benign_vol_kept_pct", "base_mo_100ms",
                "kept_mo_100ms", "blocked_mo_100ms", "mo_lift_100ms"]
    agg = summary_df.groupby(["symbol", "shield"], as_index=False)[num_cols].mean()
    pos = summary_df.groupby(["symbol", "shield"], as_index=False)["mo_lift_100ms"].apply(
        lambda s: round(100.0 * (s > 0).mean(), 1)
    ).rename(columns={"mo_lift_100ms": "days_pos_pct"})
    agg = agg.merge(pos, on=["symbol", "shield"])

    print(f"\n=== STALE-QUOTE SHIELD SUMMARY ({len(done_days)} days, equal-weighted) ===")
    print(agg.round(3).to_string(index=False))
    if failed:
        print(f"\nWARNING: {len(failed)} day(s) failed: {failed}")
    print(f"\nSaved combined CSVs and figures to: {OUT}")


if __name__ == "__main__":
    main()
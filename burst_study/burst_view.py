#!/usr/bin/env python3
"""burst_view.py - exact quotes around one burst, read from the real CME and Nasdaq files (no estimates, real signs).

  python3 burst_view.py --day 20250303 --time 09:49:32              # the burst(s) starting in that second
  python3 burst_view.py --day 20250303 --id 29 --symbols QQQ,TQQQ --show
Saves views/burst_<day>_<id>.csv (exact bid, ask, mid) and .png (change since just before the burst).
--show also prints the exact prices in your terminal. Exchange data is licensed: do not paste prices into chats or websites.
Raw files are downloaded to tmp_box/ and deleted afterwards."""
import argparse, os, shutil
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
import box_pipeline as p, worklog

T = [0, 1, 2, 3, 5, 10, 20, 50, 100, 250]


def quotes(t, sym, bid, ask):
    x = t.filter(p.pa.compute.equal(t["symbol"], sym)); ts, b, a = p.col(x, "ts_event_ns"), p.col(x, bid).astype(float), p.col(x, ask).astype(float)
    ok = (b > 0) & (a > b); o = np.argsort(ts[ok], kind="stable"); return ts[ok][o], b[ok][o], a[ok][o]


def load(day, syms):
    box = p.bu.Box(); cat = p.catalog(box)[day]; d = os.path.join(p.TMP, f"view_{day}"); os.makedirs(d, exist_ok=True)
    try:
        for k in ("cme_l1", "nasdaq_ticks"): p.download(box, cat[k], f"{d}/{k}")
        n = p.read(f"{d}/cme_l1", ["ts_event_ns", "symbol", "bid_px_00", "ask_px_00"], ["NQ"])
        t = p.read(f"{d}/nasdaq_ticks", ["ts_event_ns", "symbol", "bid_px", "ask_px"], syms)
        return {"NQ": quotes(n, "NQ", "bid_px_00", "ask_px_00"), **{s: quotes(t, s, "bid_px", "ask_px") for s in syms}}
    finally: shutil.rmtree(d, ignore_errors=True)


def table(Q, start, W):
    t = np.r_[start - int(W * p.MS), start + np.array(T) * p.MS]; out = pd.DataFrame({"ms": ["before"] + T})
    for s, (ts, b, a) in Q.items():
        i = np.searchsorted(ts, t, "right") - 1; m = (b[i] + a[i]) / 2
        out[f"{s}_bid"], out[f"{s}_ask"], out[f"{s}_mid"], out[f"{s}_change"] = b[i], a[i], m, m - m[0]
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--day", type=p.parse_day, required=True); ap.add_argument("--time"); ap.add_argument("--id", type=int)
    ap.add_argument("--symbols", default="QQQ"); ap.add_argument("--w", type=float, default=5); ap.add_argument("--show", action="store_true")
    a = ap.parse_args(); worklog.note(); B = pd.read_csv(f"{p.OUT}/{a.day}/bursts_{a.day}.csv"); B = B[B["set"] == "fixed"]
    B = B[B.burst_id == a.id] if a.id is not None else B[B.time_et.str.startswith(a.time or "?")]
    if B.empty: raise SystemExit("no burst there: check the time_et and burst_id columns of the bursts file")
    Q = load(a.day, a.symbols.upper().split(",")); V = os.path.join(p.HERE, "views"); os.makedirs(V, exist_ok=True)
    for r in B.itertuples():
        x = table(Q, r.start, a.w); f = f"{V}/burst_{a.day}_{r.burst_id}"; x.round(4).to_csv(f + ".csv", index=False)
        print(f"\nburst {r.burst_id}, {r.time_et} ET, NQ {'UP' if r.dir > 0 else 'DOWN'}: change since just before the burst (NQ points, others $)")
        print(x[["ms"] + [c for c in x if c.endswith("_change")]].round(3).to_string(index=False))
        if a.show: print(x[["ms"] + [c for c in x if c.endswith(("_bid", "_ask"))]].to_string(index=False))
        lo, hi = r.start - 50 * p.MS, r.start + 250 * p.MS; fig, ax = plt.subplots(len(Q), 1, figsize=(8, 2.6 * len(Q)), sharex=True)
        for k, (s, (ts, b, ak)) in zip(np.atleast_1d(ax), Q.items()):
            i = slice(max(np.searchsorted(ts, lo) - 1, 0), np.searchsorted(ts, hi)); m = (b[i] + ak[i]) / 2
            k.step((ts[i] - r.start) / p.MS, m - x[f"{s}_mid"][0], where="post", color="#2a78d6" if s == "NQ" else "#eb6834", lw=1.5)
            k.axvline(0, color="#52514e", ls=":", lw=1); k.axhline(0, color="#c3c2b7", lw=.8); k.set_xlim(-50, 250); k.set_ylabel("NQ points" if s == "NQ" else f"{s} $")
            k.set_title(f"{s}: change since just before the burst", loc="left", fontsize=9, weight="bold"); k.spines[["top", "right"]].set_visible(False)
        np.atleast_1d(ax)[-1].set_xlabel(f"ms after burst start ({r.time_et[:12]} ET, {a.day})"); fig.tight_layout(); fig.savefig(f + ".png", dpi=110); plt.close(fig)
        print("saved", f + ".csv and .png")
    return Q


if __name__ == "__main__": main()

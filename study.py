#!/usr/bin/env python3
"""study.py - lead-lag study: after a sharp NQ move ("burst"), how do QQQ / TQQQ / SQQQ respond?

Pure price study: every number is a MID-price move in bps. No trades are simulated, and spread, commissions and
fees are not included, so these numbers are NOT trading profit.
Sign: + = the ETF moved the way NQ implies (SQQQ is flipped because it is inverse).

  python3 study.py                     # all ndx_long_<day>.parquet files in ../parse/out_fast
  python3 study.py <parquet files>     # chosen days
  W=7 K=2 python3 study.py             # change the main config (default W=5 ms, K=2.5 points)
Writes results/: days.csv, catchup.csv, quiet.csv, grid.csv
"""
import glob, itertools, os, sys
import numpy as np, pandas as pd
import burst_events as b

MS = 10**6
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results")
W0, K0 = float(os.environ.get("W", 5)), float(os.environ.get("K", 2.5))
GAP = 100                                  # ms, merges triggers into one burst
Q0, M0 = 20, 10                            # quiet = at most M0 updates in the Q0 ms before the move
LAGS = [0, 1, 2, 3, 4, 5, 6, 8, 10, 15, 20, 30, 50, 100, 250]
Ws = [1, 2, 3, 5, 7, 10, 15, 20]
Ks = [1, 1.5, 2, 2.5, 3, 4, 5, 6]
Hs = [5, 10, 50, 100, 250]
LEV = {"NQ": 1, "QQQ": 1, "TQQQ": 3, "SQQQ": -3}
END = max(LAGS + Hs) * MS


def load(f):
    d = pd.read_parquet(f, columns=["ts_event_ns", "symbol", "bid_px", "ask_px"])
    all_t = d.ts_event_ns.to_numpy("int64")
    q = d[(d.bid_px > 0) & (d.ask_px > d.bid_px)].sort_values("ts_event_ns", kind="stable")
    mid = (q.bid_px + q.ask_px) / 2
    S = {}
    for s in LEV:
        m = q.symbol.str.startswith("NQ") if s == "NQ" else q.symbol == s
        S[s] = (q.ts_event_ns[m].to_numpy("int64"), mid[m].to_numpy())
    nq_t, nq_mid, all_t = b.build_streams(*S["NQ"], all_t)
    S["NQ"] = (nq_t, nq_mid)
    return S, all_t


def at(series, t):
    """Last mid at or before t (nan if there is none yet)."""
    i = np.searchsorted(series[0], t, "right") - 1
    return np.where(i >= 0, series[1][np.maximum(i, 0)], np.nan)


def bursts(S, W, K):
    br = b.merge_bursts(b.find_triggers(*S["NQ"], W, K), GAP)
    if br.empty: return np.array([], "int64"), np.array([], int)
    st, dr = br.start.to_numpy("int64"), br.dir.to_numpy()
    ok = st + END <= min(x[0][-1] for x in S.values())      # full window must be inside the data
    return st[ok], dr[ok]


def move(series, t0, t1, sign):
    a = at(series, t0)
    return 1e4 * (at(series, t1) - a) / a * sign


def main():
    files = sys.argv[1:] or sorted(glob.glob(os.path.join(HERE, "../parse/out_fast/ndx_long_2025*.parquet")))
    os.makedirs(OUT, exist_ok=True)
    days, cu, qu, gr = [], [], [], []
    for f in files:
        day = os.path.basename(f).split("_")[-1].split(".")[0]
        S, all_t = load(f)
        nt, nm = S["NQ"]
        st, dr = bursts(S, W0, K0)
        hours = (nt[-1] - nt[0]) / 3.6e12
        days.append(dict(day=day, hours=hours, nq_ret_pct=100 * (nm[-1] / nm[0] - 1), up=(dr > 0).sum(), down=(dr < 0).sum()))
        print(f"{day}: {hours:.1f} h, {len(st)} bursts at W={W0:g} K={K0:g}", flush=True)
        w0 = int(W0 * MS)
        cnt = np.searchsorted(all_t, st - w0, "left") - np.searchsorted(all_t, st - w0 - Q0 * MS, "left")
        for s, lev in LEV.items():
            sg = dr * np.sign(lev)
            for L in LAGS:      # full move, measured from just before the burst (start - W)
                r = move(S[s], st - w0, st + L * MS, sg)
                cu.append(pd.DataFrame(dict(day=day, symbol=s, dir=dr, burst=st, lag_ms=L, bps=r)))
            if s != "NQ":
                qu.append(pd.DataFrame(dict(day=day, symbol=s, dir=dr, quiet=cnt <= M0,
                                            bps=move(S[s], st, st + 100 * MS, sg))))
        for W, K in itertools.product(Ws, Ks):
            st, dr = bursts(S, W, K)
            for s in ("QQQ", "TQQQ", "SQQQ"):
                for H in Hs:    # move that is still to come after the burst is detected
                    r = move(S[s], st, st + H * MS, dr * np.sign(LEV[s]))
                    for dd in (1, -1):
                        x = r[dr == dd]; x = x[~np.isnan(x)]
                        gr.append((day, s, dd, H, W, K, len(x), x.sum(), (x**2).sum(), (x > 0).sum()))
    pd.DataFrame(days).to_csv(f"{OUT}/days.csv", index=False)
    c = pd.concat(cu); g = c.groupby(["day", "symbol", "dir", "lag_ms"]).bps
    g.agg(n="count", s="sum", s2=lambda x: (x**2).sum()).reset_index().to_csv(f"{OUT}/catchup.csv", index=False)
    g = pd.concat(qu).groupby(["day", "symbol", "dir", "quiet"]).bps
    g.agg(n="count", s="sum", s2=lambda x: (x**2).sum()).reset_index().to_csv(f"{OUT}/quiet.csv", index=False)
    pd.DataFrame(gr, columns=["day", "symbol", "dir", "hold_ms", "W", "K", "n", "s", "s2", "pos"]).to_csv(f"{OUT}/grid.csv", index=False)
    print("results ->", OUT)


if __name__ == "__main__":
    import worklog; worklog.note(); main()

#!/usr/bin/env python3
"""iceberg_test.py - looks for iceberg-like fills in NQ and hidden trades in the ETFs on the full tick days we have (Feb 12-14, 2025).

  python iceberg_orders/iceberg_test.py          (about a minute; then run report/build_report.py)

Reads   old_parser/first_version/out_fast/ndx_long_<day>.parquet and box_results/<day>/bursts_<day>.csv
Writes  iceberg_results/*.csv : counts and averages only, no ticks.

An NQ fill = all contracts traded at one price, on one side, with one exchange timestamp.
It is compared with the size shown at that price in the last quote with an EARLIER timestamp.
  over-fill       more contracts traded than were shown
  iceberg-like    an over-fill after which the price level is still the best price (it was refilled, not used up)
near_bursts.csv also compares with the number expected from that day's usual rate for the same shown size (vs_expected), because books are thin in bursts.
The feed files carry no order IDs, so this finds candidates. It cannot prove that one order was behind them.
"""
import glob, os
import numpy as np, pandas as pd, pyarrow.parquet as pq

CODE = os.path.dirname(os.path.abspath(__file__)); HERE = os.path.dirname(CODE); OUT = os.path.join(CODE, "iceberg_results"); os.makedirs(OUT, exist_ok=True)
DAYS, MS, SKIP = ["20250212", "20250213", "20250214"], 10**6, 5 * 10**6        # SKIP: the 5 ms of the move itself
WINDOWS = {"5 s before": (-5000 * MS, -SKIP), "1 s before": (-1000 * MS, -SKIP), "first 100 ms": (0, 100 * MS), "first 1 s": (0, 1000 * MS)}
rng = np.random.default_rng(556)


def fills(day):
    t = pq.read_table(os.path.join(HERE, f"old_parser/first_version/out_fast/ndx_long_{day}.parquet"), filters=[("symbol", "=", "NQH5")],
                      columns=["ts_event_ns", "kind", "bid_px", "bid_sz", "ask_px", "ask_sz", "price", "size", "aggressor"]).to_pandas()
    q, x = t[t.kind != "trade"], t[(t.kind == "trade") & t.aggressor.isin(["B", "S"])]
    g = x.groupby(["ts_event_ns", "aggressor", "price"])["size"].sum().reset_index(); qt, ts = q.ts_event_ns.to_numpy(), g.ts_event_ns.to_numpy()
    i, j = np.searchsorted(qt, ts, "left") - 1, np.searchsorted(qt, ts, "right") - 1; buy = (g.aggressor == "B").to_numpy()
    side = lambda k, c: np.where(buy, q["ask_" + c].to_numpy()[k], q["bid_" + c].to_numpy()[k])
    g["shown"], g["at_best"] = side(i, "sz"), (i >= 0) & np.isclose(g.price, side(i, "px"))
    g["held"] = np.isclose(side(j, "px"), g.price)
    g = g[g.at_best].copy(); g["over"] = g["size"] > g.shown; g["ice"] = g.over & g.held; g["day"] = day
    return g


def ratio_ci(k, n, reps=4000):
    """events / trades with a 95% interval from resampling whole events (bursts or random times)"""
    w = rng.integers(0, len(k), (reps, len(k))); r = k[w].sum(1) / np.maximum(n[w].sum(1), 1)
    return k.sum() / max(n.sum(), 1), *np.percentile(r, [2.5, 97.5]), r


G = {d: fills(d) for d in DAYS}; A = pd.concat(G.values(), ignore_index=True)
A["bucket"] = pd.cut(A.shown, [0, 1, 2, 3, 5, 10, 1e9], labels=False); A["expected"] = A.groupby(["day", "bucket"]).ice.transform("mean")     # usual rate on that day for the same shown size
G = {d: A[A.day == d] for d in DAYS}
grp = np.select([A["size"] < A.shown, A["size"] == A.shown], ["less than shown", "exactly what was shown"], "more than shown")
s = A.groupby(grp).agg(fills=("held", "size"), still_best=("held", "mean")); s.to_csv(os.path.join(OUT, "fill_types.csv"))
o = A[A.ice]
head = dict(fills=len(A), over=int(A.over.sum()), ice=len(o), contracts=int(A["size"].sum()), ice_contracts=int(o["size"].sum()), median_shown=o.shown.median(), median_traded=o["size"].median(),
            max_traded=int(o["size"].max()), max_shown=int(o.shown[o["size"].idxmax()]), sell_side=float((o.aggressor == "S").mean()))
pd.Series(head).to_csv(os.path.join(OUT, "headline.csv"), header=["value"])
pd.DataFrame({d: dict(fills=len(g), over=g.over.sum(), ice=g.ice.sum()) for d, g in G.items()}).T.to_csv(os.path.join(OUT, "by_day.csv"), index_label="day")

ev = {d: pd.read_csv(glob.glob(os.path.join(HERE, "box_results", "**", f"bursts_{d}.csv"), recursive=True)[0]) for d in DAYS}
rows = []
for w, (lo, hi) in WINDOWS.items():
    boot = {}
    for st in ("fixed", "random"):
        k, n, x = [], [], []
        for d in DAYS:
            t = ev[d][ev[d].set == st].start.to_numpy(); g = G[d]; ts = g.ts_event_ns.to_numpy(); c, e = np.r_[0, g.ice.cumsum()], np.r_[0, g.expected.cumsum()]; a, b = np.searchsorted(ts, t + lo), np.searchsorted(ts, t + hi)
            k.append(c[b] - c[a]); n.append(b - a); x.append(e[b] - e[a])
        k, n, x = map(np.concatenate, (k, n, x)); r, l, h, boot[st] = ratio_ci(k, n); wi = rng.integers(0, len(k), (4000, len(k))); al, ah = np.percentile(k[wi].sum(1) / np.maximum(x[wi].sum(1), 1e-9), [2.5, 97.5])
        rows.append(dict(window=w, set=st, events=len(k), with_ice=float((k > 0).mean()), ice=int(k.sum()), fills=int(n.sum()), per_1000=1e3 * r, lo=1e3 * l, hi=1e3 * h, vs_expected=k.sum() / x.sum(), vs_lo=al, vs_hi=ah))
    q = boot["fixed"] - boot["random"]; rows[-2]["diff_lo"], rows[-2]["diff_hi"] = 1e3 * np.percentile(q, [2.5, 97.5])
pd.DataFrame(rows).to_csv(os.path.join(OUT, "near_bursts.csv"), index=False)

rows = []                                                                       # Nasdaq: trades against hidden orders (ITCH type P)
for d in DAYS:
    x = pq.read_table(os.path.join(HERE, f"old_parser/first_version/out_fast/ndx_long_{d}.parquet"), filters=[("kind", "=", "trade"), ("symbol", "in", ["QQQ", "TQQQ", "SQQQ"])],
                      columns=["ts_event_ns", "symbol", "size", "trade_type"]).to_pandas(); x = x[x.trade_type.isin(["E", "C", "P"])]
    for sy, g in x.groupby("symbol"):
        ts, v, p = g.ts_event_ns.to_numpy(), g["size"].to_numpy(), (g.trade_type == "P").to_numpy(); cv, cp = np.r_[0, v.cumsum()], np.r_[0, (v * p).cumsum()]
        rows.append(dict(day=d, symbol=sy, when="whole day", vol=v.sum(), hidden=(v * p).sum()))
        for st in ("fixed", "random"):
            t = ev[d][ev[d].set == st].start.to_numpy(); a, b = np.searchsorted(ts, t), np.searchsorted(ts, t + 100 * MS)
            rows.append(dict(day=d, symbol=sy, when=st, vol=(cv[b] - cv[a]).sum(), hidden=(cp[b] - cp[a]).sum()))
pd.DataFrame(rows).to_csv(os.path.join(OUT, "hidden_etf.csv"), index=False)
print("saved to", OUT)

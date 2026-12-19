#!/usr/bin/env python3
"""burst_delay.py - how long after an NQ burst does each symbol react?

  python3 burst_delay.py [--from 20250303 --to 20250314] [--vol] [--venue XNAS]
Uses every burst of the finished days (box_results/<day>/reactions_<day>.csv), in three size groups. For each symbol:
  first_ms   median time to the first mid-price change in the expected direction
  half_ms    time when the average move reaches 50% of its 100 ms move (90% range from resampling the bursts)
  most_ms    the same for 80%
  right_pct  % of bursts where the symbol had moved in the expected direction after 100 ms
Writes box_results/delay.csv and delay.png. Mid-price moves only, no trading costs."""
import argparse, glob, os, re
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
import reactions, worklog

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--from", dest="a", default="0"); ap.add_argument("--to", dest="b", default="99999999"); ap.add_argument("--vol", action="store_true"); ap.add_argument("--venue", default="XNAS")
o = ap.parse_args(); worklog.note(); V = "_vol" if o.vol else ""; OUT = reactions.OUT; days = reactions.days(o.a, o.b)
if not days: raise SystemExit("no finished days in that range")
R = reactions.load(days, "vol" if o.vol else "fixed"); R["move_first"] = R.nq_move_0ms
R = R[R.venue == o.venue]; R["size"] = R.move_first.abs(); SYM = ["QQQ", "TQQQ", "SQQQ", "NVDA", "NVDL", "TSLA", "TSLL"]
LAG = [int(c[4:-2]) for c in R if c.startswith("bps_") and int(c[4:-2]) <= 100]; C = [f"bps_{k}ms" for k in LAG]
GROUPS = [("all bursts", 0, 1e9), ("under 4 points", 0, 4), ("4 points or more", 4, 1e9)]


def reach(curve, frac):
    """ms when the average curve first reaches frac of its 100 ms value"""
    y = curve / curve[-1] if curve[-1] > 0 else np.full(len(curve), np.nan)
    i = np.argmax(y >= frac)
    if not (y >= frac).any(): return np.nan
    return LAG[0] if i == 0 else float(np.interp(frac, [y[i-1], y[i]], [LAG[i-1], LAG[i]]))


rng = np.random.default_rng(1); rows = []; curves = {}
for name, a, b in GROUPS:
    for s in SYM:
        g = R[(R.symbol == s) & (R["size"] >= a) & (R["size"] < b)]; M = g[C].dropna().to_numpy()
        if len(M) < 10: continue
        m = M.mean(0); boot = [reach(M[rng.integers(0, len(M), len(M))].mean(0), .5) for _ in range(500)]; curves[name, s] = m
        rows.append(dict(group=name, symbol=s, bursts=len(M), first_ms=g.first_move_ms.median(), half_ms=reach(m, .5), half_low=np.nanpercentile(boot, 5),
                         half_high=np.nanpercentile(boot, 95), most_ms=reach(m, .8), bps_100ms=m[-1], right_pct=100 * (M[:, -1] > 0).mean()))
D = pd.DataFrame(rows).round(2); D.to_csv(f"{OUT}/delay{V}.csv", index=False)
pd.set_option("display.width", 200); print(f"{len(days)} days ({days[0]}..{days[-1]}), venue {o.venue}\n"); print(D.to_string(index=False))
fig, ax = plt.subplots(figsize=(8.5, 4.4)); col = dict(zip(SYM, ["#1baf7a", "#2a78d6", "#eb6834", "#7a4fd0", "#c04f9b", "#52514e", "#b58a00"]))
for s in SYM:
    if ("all bursts", s) in curves: m = curves["all bursts", s]; ax.plot(LAG, 100 * m / m[-1], "-o", ms=4, lw=1.8, color=col[s], label=s)
ax.axhline(50, color="#c3c2b7", ls="--", lw=1); ax.set_xscale("symlog", linthresh=10, linscale=1.5); k = [0, 2, 4, 6, 8, 10, 20, 50, 100]; ax.set_xticks(k, k); ax.minorticks_off()
ax.set_xlabel("ms after the NQ burst"); ax.set_ylabel("% of the 100 ms move"); ax.legend(frameon=False); ax.spines[["top", "right"]].set_visible(False)
ax.set_title("How fast each symbol follows an NQ burst (average of all bursts)", loc="left", fontsize=10, weight="bold"); fig.tight_layout(); fig.savefig(f"{OUT}/delay{V}.png", dpi=110)
print(f"\nsaved {OUT}/delay{V}.csv and .png")

#!/usr/bin/env python3
"""box_summary.py - combine box_results/<day>/reactions_<day>.csv over all finished days (or a date range).

  python3 box_summary.py [--from 20250303] [--to 20250314] [--vol]
Writes box_results/summary.csv (summary_vol.csv with --vol): one row per venue, symbol and direction (up / down / both); for each time after the
burst the mean of all bursts (bps, + = expected direction), the number of bursts with a usable quote, and the
share of days whose own mean is positive. Mid-price moves only, no trading costs."""
import argparse, glob, os, re, warnings
import numpy as np, pandas as pd, reactions, worklog

warnings.filterwarnings("ignore", message="Mean of empty slice")
ap = argparse.ArgumentParser(); ap.add_argument("--from", dest="a", default="0"); ap.add_argument("--to", dest="b", default="99999999")
ap.add_argument("--vol", action="store_true", help="use the bursts sized by the previous day's volatility")
o = ap.parse_args(); worklog.note(); V = "_vol" if o.vol else ""; OUT = reactions.OUT; fs = reactions.days(o.a, o.b)
if not fs: raise SystemExit("no finished days in that range")
R = reactions.load(fs, "vol" if o.vol else "fixed"); B = [c for c in R if c.startswith("bps_")]
rows = []
for dname, x in (("up", R[R.dir == 1]), ("down", R[R.dir == -1]), ("both", R)):
    for (v, s), g in x.groupby(["venue", "symbol"]):
        D = g.groupby("day")[B].mean()
        for c in B: rows.append(dict(venue=v, symbol=s, dir=dname, ms=int(c[4:-2]), bursts=g[c].notna().sum(), mean_bps=g[c].mean(),
                                     median_bps=g[c].median(), days=D[c].notna().sum(), days_positive=(D[c] > 0).sum()))
S = pd.DataFrame(rows); S.round(4).to_csv(f"{OUT}/summary{V}.csv", index=False)
b = S[S.dir == "both"]; pd.set_option("display.width", 200)
print(f"{len(fs)} days, {R.drop_duplicates(['day', 'burst_id']).shape[0]} bursts -> {OUT}/summary{V}.csv")
print("mean move (bps), all bursts:"); print(b[b.ms.isin([0, 5, 10, 20, 100])].pivot(index=["venue", "symbol"], columns="ms", values="mean_bps").round(2).to_string())
print("\nusable bursts / days positive at 10 ms:"); print(b[b.ms == 10].set_index(["venue", "symbol"])[["bursts", "days_positive", "days"]].to_string())

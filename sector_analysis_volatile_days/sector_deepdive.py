#!/usr/bin/env python3
"""sector_deepdive.py - which sectors react to NQ bursts first and most, on six volatile and normal days.

  python sector_deepdive.py              steps: data, universe check, then STOP so the groups can be confirmed
  python sector_deepdive.py --confirmed  everything, after the groups have been confirmed
Writes only inside this folder."""
import argparse, glob, os, sys
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pandas as pd
from modules import series as S, universe as U

TAB = os.path.join(S.ROOT, "output", "tables")


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--confirmed", action="store_true"); a = ap.parse_args()
    S.log("start" + (" (groups confirmed)" if a.confirmed else "")); cfg = U.write_config(); names = [s for s in cfg.symbol if s != "NQ"]
    todo = [d for d in U.DAYS if not all(os.path.exists(os.path.join(S.CACHE, f"{k}_{d}.parquet")) for k in ("nq", "quotes"))]
    if not os.path.exists(os.path.join(S.CACHE, f"nq_{U.DROPPED}.parquet")): todo = todo or [None]
    if todo:
        box = S.reader(); cat = S.p.catalog(box)
        for d in U.DAYS:
            miss = [k for k in ("cme_l1", "nasdaq_ticks") if k not in cat.get(d, {})]; S.log(f"{d}: " + ("MISSING " + ", ".join(miss) if miss else "CME and Nasdaq files found"))
            if miss: raise SystemExit(f"{d} has no {miss}")
        for d in filter(None, todo): S.extract(d, names, box, cat)
        S.extract_nq(U.DROPPED, box, cat)
    for d in U.DAYS:
        _, m = S.nq(d); r = 100 * (m[-1] / m[0] - 1); S.log(f"{d} ({U.DAYS[d]}): NQ 09:30-16:00 {r:+.2f}%")
        if U.DAYS[d] == "bull" and r < 0: raise SystemExit(f"STOP: {d} is a bull day but NQ fell between 09:30 and 16:00")
    B = pd.concat([S.bursts(d)[0] for d in U.DAYS], ignore_index=True)
    for d in U.DAYS:
        f = os.path.join(S.PROJECT, "box_results", d, f"bursts_{d}.csv"); x = pd.read_csv(f); x = x[x["set"] == "fixed"]; b = B[B.day == d]
        S.log(f"{d} ({U.DAYS[d]}): {len(b)} bursts ({(b.dir > 0).sum()} up, {(b.dir < 0).sum()} down); same as burst study: {sorted(x.start) == sorted(b.start)}")
    C = U.check(B); C.to_csv(os.path.join(TAB, "universe_check.csv"), index=False)
    bad = sorted(set(C[(C.covered < .99) | (C.updates < 1000)].symbol)); S.log(f"names without valid quotes on all six days: {bad or 'none'}")
    G = cfg[(cfg.sector != "Reference") & ~cfg.symbol.isin(bad)].groupby("sector", sort=False).size(); print(G.to_string()); print("total", G.sum())
    if not a.confirmed: S.log("PAUSE: confirm the groups, then run again with --confirmed"); return
    from modules import bursts_sector as A, leadlag as L, report
    beta = A.betas(); R = A.reactions(beta); T = A.sector_hits(R); S.log("step 1 done: sector reactions")
    P, N = L.run(); V = L.volatility(); S.log("step 2 done: lead-lag and volatility")
    report.build(beta, R, T, P, N, V); S.log("finished")


if __name__ == "__main__": main()

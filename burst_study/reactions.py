"""Read the daily result files (box_results/<day>/) for the summary and chart scripts."""
import os, re
import numpy as np, pandas as pd

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "box_results")
SIGN = {"SQQQ": -1}                       # inverse ETF: expected to move against NQ


def days(lo="0", hi="99999999"):
    lo, hi = lo.replace("-", ""), hi.replace("-", "")
    return [d for d in sorted(os.listdir(OUT)) if re.fullmatch(r"\d{8}", d) and lo <= d <= hi and os.path.exists(f"{OUT}/{d}/reactions_{d}.csv")]


def load(dd, which="fixed"):
    """One set (fixed, vol or random) for the given days, with the burst columns joined. Adds bps_<k>ms: the move in bps,
    + = the direction NQ implies. The move_<k>ms columns keep the real sign, in $."""
    out = []
    for d in dd:
        R = pd.read_csv(f"{OUT}/{d}/reactions_{d}.csv", dtype={"day": str}); B = pd.read_csv(f"{OUT}/{d}/bursts_{d}.csv", dtype={"day": str})
        out.append(R[R["set"] == which].merge(B[["set", "burst_id", "quiet", "nq_move_0ms"]], on=["set", "burst_id"]))
    R = pd.concat(out, ignore_index=True); sg = R.dir * R.symbol.map(SIGN).fillna(1)
    for c in [c for c in R if c.startswith("move_")]: R["bps_" + c[5:]] = 1e4 * R[c] / R.price_before * sg
    return R

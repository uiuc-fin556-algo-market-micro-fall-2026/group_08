"""
NQ burst detector: event streams -> triggers -> bursts -> quiet filter -> direction split.

Inputs (already parsed from the mdp3/itch parsers):
  nq_t, nq_mid : NQ mid-quote *changes* only, epoch ns (int64) and mid in index points
  all_t        : epoch ns of EVERY update across all watched symbols (NQ, MNQ, QQQ, TQQQ, SQQQ, ...)

Defaults: W = 5 ms, K = 1.0 pt (4 ticks), burst gap = 100 ms, Q = 50 ms.
"""
import numpy as np
import pandas as pd

MS = 1_000_000  # ns per ms


# 1) event streams ------------------------------------------------------------
def build_streams(nq_t, nq_mid, all_t):
    nq_t = np.asarray(nq_t, dtype=np.int64)
    nq_mid = np.asarray(nq_mid, dtype=np.float64)
    all_t = np.asarray(all_t, dtype=np.int64)

    o = np.argsort(nq_t, kind="stable")                 # one sorted NQ mid array
    nq_t, nq_mid = nq_t[o], nq_mid[o]
    keep = np.r_[True, np.diff(nq_mid) != 0]            # keep true mid changes only
    nq_t, nq_mid = nq_t[keep], nq_mid[keep]

    all_t = np.sort(all_t)                              # every update, all symbols
    return nq_t, nq_mid, all_t


# 2) trigger on the move ------------------------------------------------------
def find_triggers(nq_t, nq_mid, W_ms=5.0, K=1.0):
    """Flag each NQ mid change whose mid differs from the mid W ago by >= K."""
    W = int(W_ms * MS)
    j = np.searchsorted(nq_t, nq_t - W, side="right") - 1   # last mid at/before t-W
    ok = j >= 0
    move = np.full(nq_t.shape, np.nan)
    move[ok] = nq_mid[ok] - nq_mid[j[ok]]
    hit = ok & (np.abs(move) >= K - 1e-9)
    return pd.DataFrame({
        "t": nq_t[hit],
        "move": move[hit],
        "dir": np.where(move[hit] > 0, 1, -1),
        "mid": nq_mid[hit],
        "mid_ref": nq_mid[j[hit]],
    })


# 3) merge triggers into bursts (per direction) -------------------------------
def merge_bursts(trig, gap_ms=100.0):
    """Triggers within gap_ms of the previous trigger (same direction) join one burst;
    burst start = its first trigger. Up and down are handled separately."""
    gap = int(gap_ms * MS)
    out = []
    for d in (1, -1):
        s = trig[trig["dir"] == d]
        if s.empty:
            continue
        t = s["t"].to_numpy()
        brk = np.flatnonzero(np.diff(t) > gap) + 1
        first = np.r_[0, brk]
        last = np.r_[brk - 1, len(t) - 1]
        mv = s["move"].to_numpy()
        for a, b in zip(first, last):
            seg = mv[a:b + 1]
            out.append({
                "dir": d,
                "start": t[a],
                "end": t[b],
                "n_trig": b - a + 1,
                "move_first": mv[a],
                "move_peak": seg[np.argmax(np.abs(seg))],
                "mid_ref": s["mid_ref"].to_numpy()[a],
            })
    b = pd.DataFrame(out)
    return b.sort_values("start").reset_index(drop=True) if len(b) else b


# 4) quiet filter -------------------------------------------------------------
def quiet_filter(bursts, all_t, W_ms=5.0, Q_ms=50.0, max_updates=5, anchor="move_start"):
    """Count updates (all symbols) in the Q window before the move began.
    anchor='move_start': move began at start - W (the reference point of the first trigger)
    anchor='trigger'   : window ends at the first trigger time itself
    Window is [anchor-Q, anchor). Burst is 'quiet' if count <= max_updates."""
    if bursts.empty:
        return bursts.assign(q_count=[], quiet=[])
    W, Q = int(W_ms * MS), int(Q_ms * MS)
    end = bursts["start"].to_numpy() - (W if anchor == "move_start" else 0)
    cnt = np.searchsorted(all_t, end, "left") - np.searchsorted(all_t, end - Q, "left")
    return bursts.assign(q_count=cnt, quiet=cnt <= max_updates)


# pipeline --------------------------------------------------------------------
def run(nq_t, nq_mid, all_t, W_ms=5.0, K=1.0, gap_ms=100.0, Q_ms=50.0,
        max_updates=5, anchor="move_start"):
    nq_t, nq_mid, all_t = build_streams(nq_t, nq_mid, all_t)
    trig = find_triggers(nq_t, nq_mid, W_ms, K)
    bursts = merge_bursts(trig, gap_ms)
    return quiet_filter(bursts, all_t, W_ms, Q_ms, max_updates, anchor)


def sweep(nq_t, nq_mid, all_t, Ws=(2, 5, 10), Ks=(0.75, 1.0, 1.5), Qs=(20, 50, 100), max_updates=5):
    """Quick sensitivity grid: burst counts by direction and how many pass the quiet filter."""
    rows = []
    for W in Ws:
        for K in Ks:
            for Q in Qs:
                b = run(nq_t, nq_mid, all_t, W, K, 100.0, Q, max_updates)
                for d, name in ((1, "up"), (-1, "down")):
                    s = b[b["dir"] == d] if len(b) else b
                    rows.append({"W_ms": W, "K": K, "Q_ms": Q, "dir": name,
                                 "bursts": len(s), "quiet": int(s["quiet"].sum()) if len(s) else 0})
    return pd.DataFrame(rows)


# self-test on synthetic data -------------------------------------------------
if __name__ == "__main__":
    rng = np.random.default_rng(0)
    T0 = 1_700_000_000 * 10**9
    sec = 10**9
    # sparse background: ~40 updates/s all symbols, NQ mid flat (no sub-K moves)
    bg = np.sort(T0 + rng.integers(0, 10 * sec, 400))
    nq_t = [T0]; nq_mid = [20000.0]
    def jump(t0, pts, n=4):                      # +/-pts over n ms, one mid change per ms
        for k in range(1, n + 1):
            nq_t.append(t0 + k * MS); nq_mid.append(nq_mid[-1] + pts / n)
    jump(T0 + 3 * sec, +1.5)                     # up after quiet        -> quiet
    busy = T0 + 5 * sec - 40 * MS + np.arange(100) * MS // 3   # 100 updates in the 50 ms before
    jump(T0 + 5 * sec, +1.5)                     # up after busy stretch -> filtered out
    jump(T0 + 7 * sec, -3.0)                     # down after quiet      -> quiet
    nq_t = np.array(nq_t); nq_mid = np.array(nq_mid)
    all_t = np.r_[bg, nq_t, busy]
    res = run(nq_t, nq_mid, all_t)
    print(res.assign(start=pd.to_datetime(res["start"], unit="ns")).to_string())
    print(sweep(nq_t, nq_mid, all_t).head(6))

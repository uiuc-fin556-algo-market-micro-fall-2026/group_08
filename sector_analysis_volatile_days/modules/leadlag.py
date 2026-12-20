"""Step 2: sector return series, lead-lag between sectors, NQ and QQQ, and intraday volatility."""
import warnings
import numpy as np, pandas as pd
from . import series as S, universe as U, bursts_sector as A

SER = A.SECT + ["QQQ", "NQ"]; MAXLAG_S = 5


def clock(day, hm): h, m = map(int, hm.split(":")); return S.session(day)[0] + ((h - 9) * 60 + m - 30) * 60 * S.SEC
def hhmm(day, t): m = (t - S.session(day)[0]) // (60 * S.SEC) + 570; return f"{m // 60:02d}:{m % 60:02d}"


def surge(day="20250422"):
    """Start of the sharpest 30-minute NQ rise between 11:00 and 14:00, and its size in %."""
    g = np.arange(clock(day, "11:00"), clock(day, "14:00") + 1, S.SEC); m = A.at(*S.nq(day), g); r = m[1800:] / m[:-1800] - 1; i = int(np.argmax(r)); return int(g[i]), int(g[i + 1800]), 100 * r[i]


def windows():
    """name -> {day: (start, end)}; each event window is repeated at the same clock time on the normal days"""
    a, z, _ = surge(); hm = (hhmm("20250422", a - 1800 * S.SEC), hhmm("20250422", z + 1800 * S.SEC))
    w = {"Full day": {d: S.session(d) for d in U.DAYS}, "09:30-10:30": {d: (clock(d, "09:30"), clock(d, "10:30")) for d in U.DAYS}}
    for d, name, (x, y) in (("20250410", "Apr 10, 12:00-13:30", ("12:00", "13:30")), ("20250410", "Apr 10, 13:00-13:10", ("13:00", "13:10")), ("20250411", "Apr 11, 09:55-10:15", ("09:55", "10:15")), ("20250422", f"Apr 22, {hm[0]}-{hm[1]}", hm)):
        w[name] = {k: (clock(k, x), clock(k, y)) for k in (d, *U.BETA_DAYS)}
    return w


def grid_returns(day, step):
    """Equal-weighted mean log return of each sector on a time grid, in bps. A stock counts in an interval if its quote is at most 20 bps wide
    and 30 s old at both ends."""
    t0, t1 = S.session(day); g = np.arange(t0, t1 + 1, step); out = {}
    for sec in A.SECT:
        num = np.zeros(len(g) - 1); n = np.zeros(len(g) - 1)
        for s in U.SECTORS[sec].split():
            q = S.quotes(day, s); i = np.searchsorted(q["ts"], g, "right") - 1; j = np.maximum(i, 0); ok = (i >= 0) & (q["bps"][j] <= S.MAX_BPS) & (g - q["ts"][j] <= S.STALE_S * S.SEC)
            r = np.diff(np.log(q["mid"][j])) * 1e4; u = ok[1:] & ok[:-1]; num[u] += r[u]; n[u] += 1
        out[sec] = np.where(n > 0, num / np.maximum(n, 1), 0.0)
    q = S.quotes(day, U.REF); out["QQQ"] = np.diff(np.log(A.at(q["ts"], q["mid"], g))) * 1e4; t, m = S.nq(day); out["NQ"] = np.diff(np.log(A.at(t, m, np.maximum(g, t[0])))) * 1e4
    return g, pd.DataFrame(out)[SER]


def xcorr(X, L):
    """C[k + L, i, j] = corr(x_i(t), x_j(t + k)): a peak at k > 0 means that i moves before j."""
    Z = X - X.mean(0); sd = Z.std(0); Z = Z / np.where(sd > 0, sd, np.nan); n = len(Z); return np.stack([Z[: n - k].T @ Z[k:] / n if k >= 0 else Z[-k:].T @ Z[: n + k] / n for k in range(-L, L + 1)])


def lead_stats(C, L, step_ms):
    """Per ordered pair: lag of the highest correlation, and the lead-lag ratio of Huth and Abergel (sum of squared correlations at i-leads lags over i-lags lags)."""
    k = np.arange(-L, L + 1); pos, neg = (C[k > 0] ** 2).sum(0), (C[k < 0] ** 2).sum(0); return k[np.abs(C).argmax(0)] * step_ms, C.max(0), pos / neg, (pos - neg) / (pos + neg)


def run():
    W = windows(); P, N = [], []
    for step, name in ((S.SEC // 10, "100 ms"), (S.SEC, "1 s")):
        L = MAXLAG_S * S.SEC // step; G = {d: grid_returns(d, step) for d in U.DAYS}
        for w, days in W.items():
            for d, (a, z) in days.items():
                g, X = G[d]; u = (g[:-1] >= a) & (g[1:] <= z); pk, c, llr, net = lead_stats(xcorr(X.to_numpy()[u], L), L, step // S.MS)
                for i, x in enumerate(SER):
                    o = np.arange(len(SER)) != i; N.append((name, w, d, U.DAYS[d], x, np.nanmean(net[i, o]), int((net[i, o] > 0).sum())))
                    P += [(name, w, d, U.DAYS[d], x, y, pk[i, j], c[i, j], llr[i, j], net[i, j]) for j, y in enumerate(SER) if i != j]
    P = pd.DataFrame(P, columns=["grid", "window", "day", "regime", "series", "other", "peak_lag_ms", "peak_corr", "lead_lag_ratio", "net_share"]); N = pd.DataFrame(N, columns=["grid", "window", "day", "regime", "series", "net_leadership", "leads_n_of_11"])
    N["rank"] = N.groupby(["grid", "window", "day"]).net_leadership.rank(ascending=False).astype("Int64"); return P, N


def volatility():
    """Realized volatility in 5-minute bins: square root of the sum of squared 1-second returns, in bps."""
    out = []
    for d in U.DAYS:
        g, X = grid_returns(d, S.SEC); b = (g[:-1] - g[0]) // (300 * S.SEC); v = np.sqrt((X ** 2).groupby(b).sum()); v.insert(0, "time_et", [hhmm(d, g[0] + int(k) * 300 * S.SEC) for k in v.index]); v.insert(0, "day", d); out.append(v)
    return pd.concat(out, ignore_index=True)

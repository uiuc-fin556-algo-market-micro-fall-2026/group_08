"""Step 1: how the stocks of each sector react to NQ bursts, compared with random times."""
import os
import numpy as np, pandas as pd
from . import series as S, universe as U

H = 100; HALF_S = S.SEC // 2; MIN_N = {"Financials": 2}; MIN_DEFAULT = 3       # usable stocks a sector needs in a burst
BETA_MIN, BETA_T = 0.10, 3.0                                                  # below this the beta is too close to zero to divide by
SECT = list(U.SECTORS); SEC_OF = {s: k for k, v in U.SECTORS.items() for s in v.split()}; NAMES = [U.REF] + list(SEC_OF)


def at(ts, v, t): i = np.searchsorted(ts, t, "right") - 1; return np.where(i >= 0, v[np.maximum(i, 0)], np.nan)


def controls(day, b, every):
    """One random time per burst: same day, same 30-minute bucket, at least 0.5 s away from every burst, same direction label."""
    rng = np.random.default_rng(int(day)); t0, t1 = S.session(day); lo, hi = every.start.to_numpy() - HALF_S, every.end.to_numpy() + HALF_S; B = 1800 * S.SEC; out = []
    for s in b.start:
        k = (s - t0) // B; a, z = max(t0 + k * B, t0 + S.SEC), min(t0 + (k + 1) * B, t1 - S.SEC); x = np.nan
        for _ in range(2000):
            c = int(rng.integers(a, z))
            if not np.any((c >= lo) & (c <= hi)): x = c; break
        out.append(x)
    r = b[["day", "burst_id", "dir"]].assign(start=out); n = r.start.isna().sum()
    if n: S.log(f"{day}: no random time found for {n} bursts")
    r = r.dropna(); return r.assign(start=r.start.astype("int64"))


def betas():
    """Slope of each stock's 1-second log returns on NQ's, over the two normal days."""
    X, Y = [], {s: [] for s in NAMES}
    for d in U.BETA_DAYS:
        t0, t1 = S.session(d); g = np.arange(t0 + 60 * S.SEC, t1, S.SEC); X.append(np.diff(np.log(at(*S.nq(d), g))))
        for s in NAMES: q = S.quotes(d, s); Y[s].append(np.diff(np.log(at(q["ts"], q["mid"], g))))
    x = np.concatenate(X); dx = x - x.mean(); out = []
    for s in NAMES:
        y = np.concatenate(Y[s]); dy = y - y.mean(); b = dx @ dy / (dx @ dx); e = dy - b * dx; se = np.sqrt(np.sum((dx * e) ** 2)) / (dx @ dx); out.append((s, SEC_OF.get(s, "Reference"), b, se, b / se))
    t = pd.DataFrame(out, columns=["symbol", "sector", "beta", "std_error", "t_stat"]); t["used_for_size"] = (t.beta >= BETA_MIN) & (t.t_stat >= BETA_T); return t


def react(day, s, ev, beta):
    """Reaction of one stock to every event; unusable quotes (wider than 20 bps or older than 30 s just before the event) are left out."""
    q = S.quotes(day, s); ts, mid = q["ts"], q["mid"]; st, d = ev.start.to_numpy(), ev.dir.to_numpy(); ref = st - S.W
    i = np.searchsorted(ts, ref, "right") - 1; ok = (i >= 0); j = np.maximum(i, 0); ok &= (q["bps"][j] <= S.MAX_BPS) & (ref - ts[j] <= S.STALE_S * S.SEC)
    m0, ms = mid[j], at(ts, mid, st); lo, hi = np.searchsorted(ts, st, "right"), np.searchsorted(ts, st + H * S.MS, "right"); f = np.full(len(st), np.nan)
    for k in np.flatnonzero(ok):
        h = (mid[lo[k]:hi[k]] - ms[k]) * d[k] > 1e-9
        if h.any(): f[k] = (ts[lo[k] + h.argmax()] - st[k]) / S.MS
    r = {h: 1e4 * d * (at(ts, mid, st + h * S.MS) / m0 - 1) for h in (10, 100)}
    return pd.DataFrame(dict(kind=ev.kind, burst_id=ev.burst_id, day=day, regime=U.DAYS[day], direction=np.where(d > 0, "up", "down"), symbol=s, sector=SEC_OF.get(s, "Reference"), first_reaction_ms=f, resp_10ms_bps=r[10], resp_100ms_bps=r[100],
                             resp_norm_10ms=r[10] / beta, resp_norm_100ms=r[100] / beta))[ok]


def reactions(B):
    b = B.set_index("symbol"); out = []
    for d in U.DAYS:
        x, every = S.bursts(d); ev = pd.concat([x[["day", "burst_id", "dir", "start"]].assign(kind="burst"), controls(d, x, every).assign(kind="random")], ignore_index=True)
        out += [react(d, s, ev, b.beta[s] if b.used_for_size[s] else np.nan) for s in NAMES]; S.log(f"{d}: reactions of {len(NAMES)} names to {len(x)} bursts and {(ev.kind == 'random').sum()} random times")
    return pd.concat(out, ignore_index=True)


def sector_hits(R):
    """One row per event and sector. hit_ms: when half of the usable stocks have reacted."""
    def half(x): v = np.sort(x.to_numpy()); k = int(np.ceil(len(v) / 2)); return v[k - 1]      # nan sorts last, so nan = fewer than half reacted
    X = R[R.sector != "Reference"]; g = X.groupby(["kind", "day", "burst_id", "direction", "sector"], sort=False)
    T = g.agg(n=("symbol", "size"), hit_ms=("first_reaction_ms", half), breadth=("first_reaction_ms", lambda x: x.notna().mean()), size10=("resp_norm_10ms", "mean"), size100=("resp_norm_100ms", "mean"), raw100=("resp_100ms_bps", "mean")).reset_index()
    T = T[T.n >= T.sector.map(MIN_N).fillna(MIN_DEFAULT)]
    Q = R[R.sector == "Reference"]; Q = pd.DataFrame(dict(kind=Q.kind, day=Q.day, burst_id=Q.burst_id, direction=Q.direction, sector=U.REF, n=1, hit_ms=Q.first_reaction_ms, breadth=Q.first_reaction_ms.notna() * 1., size10=Q.resp_norm_10ms, size100=Q.resp_norm_100ms, raw100=Q.resp_100ms_bps))
    T["rank"] = T.groupby(["kind", "day", "burst_id"]).hit_ms.rank(method="min")
    k = T[["kind", "day", "burst_id", "hit_ms"]].dropna().merge(Q[["kind", "day", "burst_id", "hit_ms"]].dropna(), on=["kind", "day", "burst_id"], suffixes=("", "_q")); n = k[k.hit_ms < k.hit_ms_q].groupby(["kind", "day", "burst_id"]).size()
    Q["rank"] = np.where(Q.hit_ms.notna(), 1 + n.reindex(pd.MultiIndex.from_frame(Q[["kind", "day", "burst_id"]])).fillna(0).to_numpy(), np.nan)   # place among the sectors
    T = pd.concat([T, Q], ignore_index=True); T["regime"] = T.day.map(U.DAYS); return T


def kendall(T, sectors=SECT):
    """Kendall's W with tie correction, per day. Events in which every sector is usable and at least two are hit; sectors that are not hit share the last places."""
    out = []
    for (kind, day), x in T[T.sector.isin(sectors)].groupby(["kind", "day"]):
        a = x.pivot(index="burst_id", columns="sector", values="hit_ms").reindex(columns=sectors); n = x.pivot(index="burst_id", columns="sector", values="n").reindex(columns=sectors)
        a = a[n.notna().all(axis=1) & (a.notna().sum(axis=1) >= 2)]; m, k = a.shape
        if m < 5: out.append((kind, day, m, np.nan)); continue
        r = a.fillna(1e9).rank(axis=1); s = ((r.sum() - m * (k + 1) / 2) ** 2).sum(); tie = sum((c ** 3 - c).sum() for c in (np.unique(v, return_counts=True)[1] for v in r.to_numpy()))
        out.append((kind, day, m, 12 * s / (m ** 2 * (k ** 3 - k) - m * tie)))
    return pd.DataFrame(out, columns=["kind", "day", "events", "W"])


def by_day(T):
    g = T.groupby(["kind", "regime", "day", "sector"]); t = g.agg(events=("n", "size"), stocks=("n", "mean"), hit_rate=("hit_ms", lambda x: x.notna().mean()), median_hit_ms=("hit_ms", "median"), breadth=("breadth", "mean"), size10=("size10", "mean"), size100=("size100", "mean"), raw100=("raw100", "mean"), first=("rank", lambda x: (x == 1).mean()), mean_rank=("rank", "mean"))
    return t.reset_index()


def positions(T):
    """% of events in each position (1-10) or without a hit, averaged over days with equal weight"""
    def one(x): c = x["rank"].clip(upper=len(SECT)).fillna(0).astype(int).value_counts(normalize=True); return c.reindex(range(len(SECT) + 1), fill_value=0) * 100
    X = T[T.kind == "burst"]; out = {}
    for name, x in {**{r: X[X.regime == r] for r in U.REGIMES}, "up": X[(X.direction == "up") & (X.regime != "normal")], "down": X[(X.direction == "down") & (X.regime != "normal")]}.items():
        out[name] = x.groupby(["day", "sector"]).apply(one, include_groups=False).groupby("sector").mean()
    return out

#!/usr/bin/env python3
"""box_pipeline.py - Box -> burst study -> CSV, one day at a time. Raw files are deleted after each day.

For every date that has CME, IEX and Nasdaq files on Box (folder FIN556_CME, see its README.md):
  1. download the day's 5 files to tmp_box/<day>/ and check size + SHA-1
  2. find NQ bursts (CME), 09:30-16:00 New York time
  3. measure the mid-price response of each ETF/stock on Nasdaq and on IEX
  4. save 2 files in box_results/<day>/:
     bursts_<day>.csv      one row per event: time, direction, NQ move in points (real sign), quiet or busy
     reactions_<day>.csv   one row per event x venue x symbol, all with REAL signs (- = price fell):
         price_before      mid just before the burst (start - W)
         move_0ms ...      price change since then, in $ (NQ: points)
         first_move_ms     first mid change after the burst start in the direction NQ implies (SQQQ: opposite)
         first_trade_ms    first trade after the burst start
         buys_/sells_      trades started by a buyer / seller; trades_ = all (side can be unknown); shares in buyvol_/sellvol_
         act_-20 ... act_39  quote updates + trades in each 1 ms step around the burst start
     The column "set" in both files says which events a row belongs to:
         fixed    bursts of at least K = 2.5 points
         vol      bursts of at least K_vol points, set by the PREVIOUS trading day:
       K_vol = K * (NQ volatility on the previous day) / (NQ volatility on 12-14 Feb, where K=2.5 was chosen)
       volatility = standard deviation of 1-second NQ mid changes in points, 09:30-16:00; K_vol is rounded to
       0.25 points (one NQ tick), minimum 1 point. If the previous day has no complete CME file, the
       last complete day before it is used (see prev_day in days.csv).
         random   baseline: random times without a burst, each within 5 minutes of a fixed burst (same direction label) Values are kept in box_results/volatility.csv
  5. delete tmp_box/<day>/  (local copies only: this script never changes anything on Box)

  python3 box_pipeline.py list                         # which dates are ready, which are missing a feed
  python3 box_pipeline.py run                          # all ready dates (finished dates are skipped)
  python3 box_pipeline.py run --from 2025-03-03 --to 2025-03-14     # a date range, both ends included
  python3 box_pipeline.py run --days 20250303,20250304              # chosen dates
  options: --w 5 --k 2.5   burst = NQ mid moves >= K points within W ms
           --iex-max-width 20       ignore IEX quotes wider than this many bps (IEX is often thin; left blank in the CSV)
           --symbols QQQ,TQQQ,...    --redo   --keep-raw

Login for downloads: BOX_CLIENT_ID and BOX_CLIENT_SECRET in .env (see README), then once: python3 box_upload.py login
Licensed data: prints counts, sizes and times only. No trading costs or profit: all responses are mid-price moves.
"""
import argparse, ctypes, datetime as dt, hashlib, heapq, os, re, shutil, subprocess, sys, time, traceback
from zoneinfo import ZoneInfo
try: import fcntl
except ImportError: fcntl = None      # Windows: no lock, so start only one run at a time

import numpy as np, pandas as pd, pyarrow as pa, pyarrow.compute, pyarrow.parquet as pq

import burst_events as b, box_upload as bu, worklog

CODE = os.path.dirname(os.path.abspath(__file__)); HERE = os.path.dirname(CODE)      # HERE = the project folder (data, logins, logs)
TMP, OUT = os.path.join(HERE, "tmp_box"), os.path.join(HERE, "box_results")
VM_ENV = os.path.expanduser("~/Desktop/gitlab_repos/fin556-pcapkit/.env")      # the login already used on the lab VM
if not os.path.exists(bu.ENV_FILE) and os.path.exists(VM_ENV): bu.ENV_FILE = VM_ENV
ROOT = "448496595859"                   # FIN556_CME
NEED = ("cme_l1", "cme_trades", "iex_levels", "iex_ticks", "nasdaq_ticks")
MS, GAP, Q_MS, Q_MAX = 10**6, 100, 20, 10
WIN = [(-100, 0), (0, 5), (5, 10), (10, 50), (50, 100)]; ACT = (-20, 40); MAX_RANDOM = 1000
LAGS = [0, 1, 2, 3, 4, 5, 6, 8, 10, 15, 20, 30, 50, 100, 250]
LEV = {"QQQ": 1, "TQQQ": 3, "SQQQ": -3, "NVDA": 1, "NVDL": 2, "TSLA": 1, "TSLL": 2}   # only the sign is used
QUIET_SYMS = ("QQQ", "TQQQ", "SQQQ")    # with NQ: the symbols counted by the quiet filter in the first study
MIN_FREE_GB = 20
VOL_REF_DAYS = ("20250212", "20250213", "20250214")   # the days K = 2.5 points was chosen on
HOLIDAYS = {"20250217", "20250418"}                    # US market closed
TICK, K_MIN = 0.25, 1.0
NY = ZoneInfo("America/New_York")


def log(m):
    line = f"{dt.datetime.now():%m-%d %H:%M:%S} {m}"
    print(line, flush=True)
    with open(os.path.join(HERE, "box_pipeline.log"), "a") as f: f.write(line + "\n")
    if " OK: " in m or "FAILED" in m or "K_vol" in m: worklog.note("    " + m.strip())


# ------------------------------------------------------------------ Box (read only)
def items(box, fid):
    out, off = [], 0
    while True:
        r = box.req("GET", f"{bu.API}/folders/{fid}/items", params={"fields": "id,type,name,size,sha1", "limit": 1000, "offset": off})
        bu.check(r, "list folder"); j = r.json(); out += j["entries"]; off += len(j["entries"])
        if off >= j["total_count"] or not j["entries"]: return out


def walk(box, fid):
    """All files below a Box folder, however the subfolders are arranged (hidden folders are skipped)."""
    for i in items(box, fid):
        if i["type"] == "file": yield i
        elif i["type"] == "folder" and not i["name"].startswith("."): yield from walk(box, i["id"])


def catalog(box):
    """{day: {kind: Box file}}"""
    cat, top = {}, {i["name"]: i["id"] for i in items(box, ROOT) if i["type"] == "folder"}
    feeds = {"CME": {"cme_l1": "cme_l1", "cme_trades": "cme_trades"},
             "IEX": {"iex_levels": "iex_levels", "ticks": "iex_ticks"}, "Nasdaq": {"ticks": "nasdaq_ticks"}}
    for feed, names in feeds.items():
        if feed not in top: raise SystemExit(f"Box folder FIN556_CME/{feed} not found: was it renamed?")
        for f in walk(box, top[feed]):
            m = re.fullmatch(r"(\w+?)_(\d{8})\.parquet", f["name"])
            if m and m[1] in names: cat.setdefault(m[2], {}).setdefault(names[m[1]], f)
    return cat


def download(box, f, path):
    for attempt in range(3):
        try:
            h = hashlib.sha1()
            with box.req("GET", f"{bu.API}/files/{f['id']}/content", stream=True) as r, open(path, "wb") as fh:
                bu.check(r, "download")
                for c in r.iter_content(1 << 22): fh.write(c); h.update(c)
            if os.path.getsize(path) != f["size"] or h.hexdigest() != f["sha1"]: raise RuntimeError("size or SHA-1 mismatch")
            return
        except Exception as e:
            if attempt == 2: raise
            log(f"  retry {f['name']}: {e}"); time.sleep(20)


# ------------------------------------------------------------------ readers
def session(day):
    d = dt.datetime.strptime(day, "%Y%m%d")
    return [int(d.replace(hour=h, minute=m, tzinfo=NY).timestamp()) * 10**9 for h, m in ((9, 30), (16, 0))]


def read(path, cols, symbols):
    return pq.read_table(path, columns=cols, filters=[("symbol", "in", list(symbols))])


def col(t, c): return t[c].to_numpy()


def mids(ts, bid, ask):
    ok = (bid > 0) & (ask > bid); ts, m = ts[ok], (bid[ok] + ask[ok]) / 2
    o = np.argsort(ts, kind="stable"); return ts[o], m[o]


def iex_python(n, is_bid, px, sz, flags, idx, bid, ask):
    """The same as iex_bbo.cpp in plain Python: slower, used only when there is no C++ compiler."""
    B, A, hb, ha, k, lb, la = {}, {}, [], [], 0, -1, -1
    for i, (s, p, z, f) in enumerate(zip(is_bid.tolist(), px.tolist(), sz.tolist(), flags.tolist())):
        m, h, v = (B, hb, -p) if s else (A, ha, p)
        if z == 0: m.pop(p, None)
        else:
            if p not in m: heapq.heappush(h, v)
            m[p] = z
        if not f & 1: continue
        while hb and -hb[0] not in B: heapq.heappop(hb)
        while ha and ha[0] not in A: heapq.heappop(ha)
        b_, a_ = (-hb[0] if hb else 0), (ha[0] if ha else 0)
        if b_ != lb or a_ != la: idx[k], bid[k], ask[k] = i, b_, a_; k += 1; lb, la = b_, a_
    return k


def iex_lib():
    try: return iex_cpp()
    except Exception as e: log(f"  no C++ compiler (g++), using the slower Python version: {type(e).__name__}"); return iex_python


def iex_cpp():
    so, src = os.path.join(CODE, "iex_bbo.so"), os.path.join(CODE, "iex_bbo.cpp")
    if not os.path.exists(so) or os.path.getmtime(so) < os.path.getmtime(src):
        subprocess.run(["g++", "-O2", "-shared", "-fPIC", "-o", so, src], check=True)
    L = ctypes.CDLL(so); p = lambda t: np.ctypeslib.ndpointer(t, flags="C")
    L.iex_bbo.restype = ctypes.c_int64
    L.iex_bbo.argtypes = [ctypes.c_int64, p("u1"), p("i8"), p("i8"), p("u1"), p("i8"), p("i8"), p("i8")]
    return L.iex_bbo


def iex_mids(t, fn, max_bps):
    """-> (ts, mid; nan while the quote is one-sided or wider than max_bps), the same without the width limit, share of best-quote changes where the rebuilt book is crossed or locked (should be ~0)"""
    ts = col(t, "ts_event_ns"); n = len(ts)
    if np.any(np.diff(ts) < 0): raise RuntimeError("IEX updates are not in time order")
    i, bd, ak = (np.empty(n, "i8") for _ in range(3))
    k = fn(n, (col(t, "side") == "B").astype("u1"), np.ascontiguousarray(np.rint(col(t, "price") * 1e4), "i8"),
           np.ascontiguousarray(col(t, "size"), "i8"), col(t, "flags").astype("u1"), i, bd, ak)
    i, bd, ak = i[:k], bd[:k], ak[:k]
    m = (bd + ak) / 2e4; ok = (bd > 0) & (ak > bd) & (ak - bd <= max_bps * (ak + bd) / 2e4)
    return (ts[i], np.where(ok, m, np.nan)), (ts[i], np.where((bd > 0) & (ak > bd), m, np.nan)), float(np.mean((bd > 0) & (ak > 0) & (bd >= ak))) if k else 0.0


def at(s, t):
    if not len(s[0]): return np.full(len(t), np.nan)
    i = np.searchsorted(s[0], t, "right") - 1
    return np.where(i >= 0, s[1][np.maximum(i, 0)], np.nan)


# ------------------------------------------------------------------ volatility of the previous day
def nq_vol(day, nq):
    """Standard deviation of 1-second NQ mid changes (points) in the regular session; nan if the day is incomplete."""
    t0, t1 = session(day); g = np.arange(t0, t1 + 1, 10**9)
    n = np.diff(np.searchsorted(nq[0], g))                  # quotes in each second
    if np.mean(n > 0) < 0.9: return np.nan
    return float(np.nanstd(np.diff(at(nq, g[1:]))))


def vol_table():
    p = os.path.join(OUT, "volatility.csv")
    return dict(zip(*pd.read_csv(p, dtype={"day": str})[["day", "nq_vol"]].values.T)) if os.path.exists(p) else {}


def keep_vol(day, v):
    t = vol_table(); t[day] = v
    save(pd.DataFrame(sorted(t.items()), columns=["day", "nq_vol"]), "volatility.csv")


def get_vol(box, cat, day):
    """Volatility of one day, from volatility.csv or that day's CME file on Box. nan if missing or incomplete."""
    t = vol_table()
    if day in t: return float(t[day])
    f = cat.get(day, {}).get("cme_l1")
    if not f: return np.nan
    os.makedirs(TMP, exist_ok=True); path = os.path.join(TMP, f"vol_{day}")
    try:
        download(box, f, path); x = read(path, ["ts_event_ns", "bid_px_00", "ask_px_00"], ["NQ"])
        v = nq_vol(day, mids(col(x, "ts_event_ns"), col(x, "bid_px_00"), col(x, "ask_px_00")))
    finally:
        if os.path.exists(path): os.remove(path)
    keep_vol(day, v); log(f"  NQ volatility of {day}: {v:.3f} points"); return v


def k_from_prev(box, cat, day, K):
    """-> day used, its volatility / reference, K_vol (nan, nan if there is no earlier day)"""
    ref = np.mean([get_vol(box, cat, d) for d in VOL_REF_DAYS]); d = dt.datetime.strptime(day, "%Y%m%d"); skipped = []
    while d > dt.datetime(2025, 2, 3):
        d -= dt.timedelta(1); p = d.strftime("%Y%m%d")
        if d.weekday() > 4 or p in HOLIDAYS: continue
        v = get_vol(box, cat, p)
        if v == v:
            if skipped: log(f"  {day} NOTE: no complete CME data for {', '.join(skipped)}; using {p}")
            return p, v / ref, max(K_MIN, round(K * v / ref / TICK) * TICK)
        skipped.append(p)
    return "first", np.nan, np.nan


# ------------------------------------------------------------------ one day
def side_from_price(ts, px, quote):
    """+1 buyer, -1 seller, 0 unknown (at the mid or no quote): trade price against the mid just before the trade."""
    m = at(quote, ts - 1); return np.where(np.isnan(m), 0, np.sign(np.round(px - np.nan_to_num(m), 6))).astype(int)


def trades(t, side, *cols):
    """-> (ts, side, size) in time order"""
    ts = col(t, "ts_event_ns"); o = np.argsort(ts, kind="stable"); return ts[o], side[o], col(t, "size")[o]


def study(day, d, W, Ks, symbols, fn, t_end=None, iex_max=20):
    """Read the day once. Ks = {"fixed": K, "vol": K_vol}. -> bursts, reactions, info per set, NQ volatility"""
    t0, t1 = session(day); t1 = t_end or t1; eq = pa.compute.equal
    rth = lambda x: x[(x >= t0) & (x < t1)]; mid, act, trd, crossed = {}, {}, {}, {}
    q = read(f"{d}/cme_l1", ["ts_event_ns", "symbol", "bid_px_00", "ask_px_00"], ["NQ"])
    nq = mids(col(q, "ts_event_ns"), col(q, "bid_px_00"), col(q, "ask_px_00"))
    x = read(f"{d}/cme_trades", ["ts_event_ns", "symbol", "size", "aggressor"], ["NQ"]); ag = col(x, "aggressor")
    trd["XCME", "NQ"] = trades(x, (ag == "B").astype(int) - (ag == "S").astype(int))
    act["XCME", "NQ"] = np.sort(np.concatenate([col(q, "ts_event_ns"), col(x, "ts_event_ns")])); upd = [rth(act["XCME", "NQ"])]; del q, x
    s = (nq[0] >= t0) & (nq[0] < t1); nq = (nq[0][s], nq[1][s])
    if not len(nq[0]): raise RuntimeError("no NQ quotes in the regular session")
    vol = nq_vol(day, nq)
    t = read(f"{d}/nasdaq_ticks", ["ts_event_ns", "symbol", "type", "bid_px", "ask_px", "price", "size", "aggressor", "kind"], set(symbols) | set(QUIET_SYMS))
    for sym in dict.fromkeys(list(symbols) + list(QUIET_SYMS)):
        x = t.filter(eq(t["symbol"], sym)); ts = col(x, "ts_event_ns")
        if sym in QUIET_SYMS: upd.append(rth(ts))
        if sym not in symbols: continue
        k = "XNAS", sym; mid[k] = mids(ts, col(x, "bid_px").astype(float), col(x, "ask_px").astype(float)); act[k] = np.sort(ts)
        x = x.filter(eq(x["type"], "T")); ag = col(x, "aggressor"); hid = col(x, "kind") == "P"
        # kind P (hidden order): Nasdaq does not publish the real side, so it is taken from the price
        sd = np.where(hid, side_from_price(col(x, "ts_event_ns"), col(x, "price").astype(float), mid[k]), (ag == "B").astype(int) - (ag == "S").astype(int))
        trd[k] = trades(x, sd)
    t = read(f"{d}/iex_levels", ["ts_event_ns", "symbol", "side", "price", "size", "flags"], symbols)
    u = read(f"{d}/iex_ticks", ["ts_event_ns", "symbol", "type", "price", "size"], symbols); u = u.filter(eq(u["type"], "T"))
    for sym in symbols:
        k = "IEXG", sym; x = t.filter(eq(t["symbol"], sym)); mid[k], wide, crossed[sym] = iex_mids(x, fn, iex_max)
        y = u.filter(eq(u["symbol"], sym)); act[k] = np.sort(np.concatenate([col(x, "ts_event_ns"), col(y, "ts_event_ns")]))
        trd[k] = trades(y, side_from_price(col(y, "ts_event_ns"), col(y, "price").astype(float), wide))
    del t, u
    nt, nm, all_t = b.build_streams(*nq, np.concatenate(upd)); mid = {("XCME", "NQ"): (nt, nm), **mid}
    ev = {}; busy = []
    for name, K in Ks.items():
        br = b.merge_bursts(b.find_triggers(nt, nm, W, K), GAP)
        if len(br):
            busy.append(br[["start", "end"]]); br = br[(br.start + max(LAGS) * MS <= t1) & (br.start - 100 * MS >= t0)]
        ev[name] = pd.DataFrame(dict(start=br["start"], dir=br["dir"], n_trig=br["n_trig"], K_points=K)) if len(br) else pd.DataFrame(dict(start=[], dir=[], n_trig=[], K_points=[]))
    ev["random"] = random_times(day, ev["fixed"], pd.concat(busy) if busy else None, t0, t1)
    info = {}; E = []
    for name, e in ev.items():
        e = e.astype({"start": "int64", "dir": "int64"}).sort_values("start").reset_index(drop=True); e.insert(0, "set", name); e.insert(1, "burst_id", np.arange(len(e))); E.append(e)
    E = pd.concat(E, ignore_index=True); st = E.start.to_numpy(); ref = st - int(W * MS)
    E["q_count"] = np.searchsorted(all_t, ref, "left") - np.searchsorted(all_t, ref - Q_MS * MS, "left"); E["quiet"] = E.q_count <= Q_MAX
    n0 = at((nt, nm), ref); E["nq_before"] = n0
    for L in (0, 10, 100): E[f"nq_move_{L}ms"] = np.round(at((nt, nm), st + L * MS) - n0, 4)
    E.insert(0, "day", day); E.insert(3, "time_et", pd.to_datetime(st, utc=True).tz_convert("America/New_York").strftime("%H:%M:%S.%f")); E["W_ms"] = W
    for name in ev:
        x = E[E["set"] == name]; info[name] = dict(up=int((x.dir > 0).sum()), down=int((x.dir < 0).sum()), quiet=int(x.quiet.sum()))
    R = pd.concat([react(E, k, mid[k], act[k], trd[k], W) for k in mid], ignore_index=True).sort_values(["set", "burst_id"], kind="stable")
    info["day"] = dict(nq_open=nm[0], nq_close=nm[-1], nq_ret_pct=100 * (nm[-1] / nm[0] - 1), iex_crossed_max_pct=100 * max(crossed.values()),
                       no_quotes=" ".join(f"{v}:{s}" for (v, s), x in mid.items() if not len(x[0])))
    return E, R, info, vol


def random_times(day, fixed, busy, t0, t1):
    """One random time per fixed burst (at most MAX_RANDOM), within 5 minutes of it and at least 0.5 s from any burst."""
    rng = np.random.default_rng(int(day)); f = fixed if len(fixed) <= MAX_RANDOM else fixed.sample(MAX_RANDOM, random_state=int(day)); out = []
    if busy is not None:
        lo, hi = busy.start.to_numpy() - 500 * MS, busy.end.to_numpy() + 500 * MS
    for s, d in zip(f.start, f.dir):
        for _ in range(200):
            x = int(s + rng.integers(-300_000, 300_001) * MS + rng.integers(0, MS))
            if t0 + 1000 * MS <= x <= t1 - 1000 * MS and not np.any((x >= lo) & (x <= hi)): out.append((x, d, 0, np.nan)); break
    return pd.DataFrame(out, columns=["start", "dir", "n_trig", "K_points"])


def react(E, key, mid, act, trd, W):
    """Reaction of one symbol on one venue to every event."""
    venue, sym = key; st, dr = E.start.to_numpy(), E.dir.to_numpy(); m0 = at(mid, st - int(W * MS)); ms = at(mid, st); dec = 4
    r = dict(day=E.day, set=E["set"], burst_id=E.burst_id, dir=dr, venue=venue, symbol=sym, price_before=np.round(m0, dec))
    for L in LAGS: r[f"move_{L}ms"] = np.round(at(mid, st + L * MS) - m0, dec)
    sg = dr * int(np.sign(LEV.get(sym, 1))); first = np.full(len(st), np.nan)
    lo, hi = np.searchsorted(mid[0], st, "right"), np.searchsorted(mid[0], st + max(LAGS) * MS, "right")
    for i in range(len(st)):
        h = np.flatnonzero((mid[1][lo[i]:hi[i]] - ms[i]) * sg[i] > 1e-9)
        if len(h): first[i] = (mid[0][lo[i] + h[0]] - st[i]) / MS
    r["first_move_ms"] = np.round(first, 3)
    tt, sd, sz = trd; i = np.searchsorted(tt, st, "right"); ft = np.where(i < len(tt), (tt[np.minimum(i, len(tt) - 1)] - st) / MS, np.nan) if len(tt) else np.full(len(st), np.nan)
    r["first_trade_ms"] = np.round(np.where(ft <= max(LAGS), ft, np.nan), 3)
    cum = lambda x: np.r_[0, np.cumsum(x)]; cb, cs, vb, vs = cum(sd > 0), cum(sd < 0), cum(np.where(sd > 0, sz, 0)), cum(np.where(sd < 0, sz, 0))
    for a, z in WIN:                                                # window (a, z] ms after the burst start
        i, j = np.searchsorted(tt, st + a * MS, "right"), np.searchsorted(tt, st + z * MS, "right"); w = f"{a}to{z}"
        r[f"buys_{w}"], r[f"sells_{w}"], r[f"trades_{w}"] = cb[j] - cb[i], cs[j] - cs[i], j - i
        r[f"buyvol_{w}"], r[f"sellvol_{w}"] = vb[j] - vb[i], vs[j] - vs[i]
    c = np.searchsorted(act, st[:, None] + np.arange(ACT[0], ACT[1] + 1) * MS, "left"); n = np.diff(c, axis=1)
    for k in range(n.shape[1]): r[f"act_{ACT[0] + k}"] = n[:, k]
    return pd.DataFrame(r)


def save(df, name):
    p = os.path.join(OUT, name); os.makedirs(os.path.dirname(p), exist_ok=True); df.to_csv(p + ".part", index=False); os.replace(p + ".part", p)


def parse_day(x):
    """YYYYMMDD or YYYY-MM-DD -> YYYYMMDD"""
    for f in ("%Y%m%d", "%Y-%m-%d"):
        try: return dt.datetime.strptime(x.strip(), f).strftime("%Y%m%d")
        except ValueError: pass
    raise argparse.ArgumentTypeError(f"bad date {x!r}: use YYYYMMDD or YYYY-MM-DD")


def pick_days(a):
    """Dates asked for (None = no limit given). Weekends inside a range are left out."""
    if a.days: return sorted(set(a.days))
    if not (a.start or a.end): return None
    lo, hi = (dt.datetime.strptime(x, "%Y%m%d") for x in (a.start or "20250201", a.end or "20250430"))
    if lo > hi: sys.exit("--from is after --to")
    return [d.strftime("%Y%m%d") for d in (lo + dt.timedelta(i) for i in range((hi - lo).days + 1)) if d.weekday() < 5]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["list", "run"]); ap.add_argument("--days", type=lambda x: [parse_day(d) for d in x.split(",") if d])
    ap.add_argument("--from", dest="start", type=parse_day); ap.add_argument("--to", dest="end", type=parse_day)
    ap.add_argument("--w", type=float, default=5); ap.add_argument("--k", type=float, default=2.5)
    ap.add_argument("--iex-max-width", type=float, default=20)
    ap.add_argument("--symbols", default=",".join(LEV)); ap.add_argument("--redo", action="store_true"); ap.add_argument("--keep-raw", action="store_true")
    a = ap.parse_args()
    if a.days and (a.start or a.end): ap.error("use --days or --from/--to, not both")
    asked = pick_days(a); symbols = [s for s in a.symbols.upper().split(",") if s]
    unknown = [s for s in symbols if s not in LEV]
    if unknown: sys.exit(f"add {unknown} to LEV first (sign: + moves with NQ, - inverse)")
    box = bu.Box(); cat = catalog(box)
    ready = [d for d in sorted(cat) if all(k in cat[d] for k in NEED)]
    if a.cmd == "list":
        if asked is not None: cat = {d: cat.get(d, {}) for d in asked}; ready = [d for d in ready if d in cat]
        print(f"{len(ready)} dates ready (CME + IEX + Nasdaq):", " ".join(ready)); print("\nnot ready (weekdays):")
        for d in sorted(cat):
            if d not in ready and dt.datetime.strptime(d, "%Y%m%d").weekday() < 5: print(" ", d, "missing:", ", ".join(k for k in NEED if k not in cat[d]))
        return
    lk = open(os.path.join(HERE, ".box_pipeline.lock"), "w")
    try: fcntl and fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError: sys.exit("another box_pipeline run is active")
    os.makedirs(OUT, exist_ok=True); pa.set_cpu_count(8); fn = iex_lib()
    want = ready if asked is None else asked; dpath = os.path.join(OUT, "days.csv"); failed = []
    for d in want:
        if d not in ready: log(f"{d} SKIP: missing {[k for k in NEED if k not in cat.get(d, {})]}")
    want = [d for d in want if d in ready]
    for n, day in enumerate(want, 1):
        old = pd.read_csv(dpath, dtype={"day": str, "prev_day": str}) if os.path.exists(dpath) else pd.DataFrame(columns=["day", "W", "K"])
        prev = old[old.day == day]
        if len(prev) and "k_vol" in prev and pd.notna(prev.prev_day.iloc[0]) and not a.redo:
            if (prev.W.iloc[0], prev.K.iloc[0]) != (a.w, a.k): log(f"{day} SKIP: already done with another W/K; use --redo to replace it")
            continue
        raw = os.path.join(TMP, day); t = time.time()
        try:
            if shutil.disk_usage(HERE).free < MIN_FREE_GB * 1e9: log("STOP: low disk space"); sys.exit(1)
            os.makedirs(raw, exist_ok=True)
            for k in NEED: download(box, cat[day][k], os.path.join(raw, k))
            gb = sum(cat[day][k]["size"] for k in NEED) / 1e9; td = time.time() - t
            pday, ratio, kv = k_from_prev(box, cat, day, a.k); t = time.time() - td
            Ks = {"fixed": a.k, **({"vol": kv} if kv == kv else {})}
            E, R, inf, vol = study(day, raw, a.w, Ks, symbols, fn, iex_max=a.iex_max_width); keep_vol(day, vol)
            save(E, f"{day}/bursts_{day}.csv"); save(R, f"{day}/reactions_{day}.csv")
            info = dict(day=day, W=a.w, K=a.k, **inf["day"], **inf["fixed"], prev_day=pday, vol_ratio=ratio, k_vol=kv, random=len(E[E["set"] == "random"]))
            if "vol" in inf:
                v = inf["vol"]; info.update(up_vol=v["up"], down_vol=v["down"], quiet_vol=v["quiet"])
                log(f"  {day} previous day {pday}: volatility {ratio:.2f}x reference -> K_vol {kv:g} points: {v['up']} up / {v['down']} down, {v['quiet']} quiet")
            else: log(f"  {day} no K_vol: no earlier day with CME data")
            rest = old[old.day != day]; one = pd.DataFrame([info])
            save((pd.concat([rest, one]) if len(rest) else one).sort_values("day"), "days.csv")   # last: marks the day done
            log(f"[{n}/{len(want)}] {day} OK: {gb:.2f} GB in {td:.0f}s, study {time.time()-t-td:.0f}s, {info['up']} up / {info['down']} down bursts, "
                f"{info['quiet']} quiet, IEX crossed max {info['iex_crossed_max_pct']:.2f}%" + (f", no quotes: {info['no_quotes']}" if info["no_quotes"] else ""))
        except Exception as e:
            failed.append(day); log(f"[{n}/{len(want)}] {day} FAILED: {type(e).__name__}: {e}")
            traceback.print_exc()
        finally:
            if not a.keep_raw: shutil.rmtree(raw, ignore_errors=True)
    log(f"finished: {len(want) - len(failed)} ok, failed: {failed or 'none'}")
    sys.exit(bool(failed))


if __name__ == "__main__":
    worklog.note(); main()

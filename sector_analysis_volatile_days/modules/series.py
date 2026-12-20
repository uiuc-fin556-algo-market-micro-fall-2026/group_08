"""Data access. Reuses the burst study's own functions (box_pipeline.py, burst_events.py) without changing anything outside this folder:
its logging is switched off, its temporary folder is moved here, and the Box login is only read, never renewed."""
import os, sys, time
sys.dont_write_bytecode = True                                    # no __pycache__ next to the existing scripts
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); PROJECT = os.path.dirname(ROOT); CACHE = os.path.join(ROOT, "cache")
sys.path.insert(0, os.path.join(PROJECT, "burst_study"))
import numpy as np, pandas as pd, pyarrow as pa, pyarrow.parquet as pq
import worklog; worklog.note = lambda *a, **k: None
import box_pipeline as p, burst_events as be

MS, SEC = 10**6, 10**9; W_MS, K, GAP = 5.0, 2.5, 100; W = int(W_MS * MS); MAX_BPS, STALE_S = 20.0, 30   # W, K, GAP: the burst study's final parameters
LOG = os.path.join(ROOT, "logs", "run_log.txt"); session = p.session; _mem = {}


def log(m):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {m}"; print(line, flush=True)
    with open(LOG, "a") as f: f.write(line + "\n")


p.log = log; p.OUT = p.TMP = CACHE


def upload_login():
    """The project's upload login (.env.upload), renewed with the project's own function. .env.upload is the one existing file that may
    change (approved by the user); the lock file is kept in cache/ so that nothing else appears outside this folder."""
    import builtins
    p.bu.ENV_FILE = os.path.join(PROJECT, ".env.upload")
    p.bu.open = lambda f, *a, **k: builtins.open(os.path.join(CACHE, "login.lock") if str(f).endswith(".lock") else f, *a, **k)


def reader():
    """Box client for reading. Uses the current token in .env if it is still valid (that file is never renewed here), else the upload login."""
    e = p.bu.read_env(); left = float(e.get("BOX_TOKEN_EXPIRES", 0)) - time.time()
    if left > 600: log("Box: reading with the current token of .env"); p.bu.load_token = lambda: e["BOX_TOKEN"]; p.bu.can_refresh = lambda env: False
    else: log("Box: token in .env has expired and is left alone; reading with the upload login"); upload_login()
    return p.bu.Box()


def extract_nq(day, box, cat):
    """NQ mids of the regular session, prepared exactly as in the burst study."""
    fn = os.path.join(CACHE, f"nq_{day}.parquet"); tmp = os.path.join(CACHE, "download_nq.part"); t0, t1 = session(day)
    if os.path.exists(fn): return
    try:
        p.download(box, cat[day]["cme_l1"], tmp); q = p.read(tmp, ["ts_event_ns", "symbol", "bid_px_00", "ask_px_00"], ["NQ"])
        ts, m = p.mids(p.col(q, "ts_event_ns"), p.col(q, "bid_px_00"), p.col(q, "ask_px_00")); s = (ts >= t0) & (ts < t1)
        pq.write_table(pa.table({"ts": ts[s], "mid": m[s]}), fn + ".tmp", compression="zstd"); os.replace(fn + ".tmp", fn)
    finally:
        if os.path.exists(tmp): os.remove(tmp)


def extract(day, symbols, box, cat):
    """Download one day, keep the valid (two-sided, not locked or crossed) quotes of our names from 09:00 to 16:00:01, delete our copy."""
    fq = os.path.join(CACHE, f"quotes_{day}.parquet"); t0, t1 = session(day); tmp = os.path.join(CACHE, "download.part"); lo, hi = t0 - 1800 * SEC, t1 + SEC; tic = time.time()
    extract_nq(day, box, cat)
    if os.path.exists(fq): return
    try:
        p.download(box, cat[day]["nasdaq_ticks"], tmp); f = pq.ParquetFile(tmp); parts = {s: [] for s in symbols}; code = {s: i for i, s in enumerate(symbols)}
        for b in f.iter_batches(columns=["ts_event_ns", "symbol", "type", "bid_px", "ask_px"], batch_size=2_000_000):
            t = b.column("ts_event_ns").to_numpy(); bid, ask = (b.column(c).to_numpy(zero_copy_only=False).astype(float) for c in ("bid_px", "ask_px"))
            sym = b.column("symbol"); sym = sym if pa.types.is_dictionary(sym.type) else sym.dictionary_encode(); c = np.array([code.get(x, -1) for x in sym.dictionary.to_pylist()])[sym.indices.to_numpy()]
            ok = (c >= 0) & (bid > 0) & (ask > bid) & (t >= lo) & (t < hi); t, bid, ask, c = t[ok], bid[ok], ask[ok], c[ok]; o = np.argsort(c, kind="stable"); t, bid, ask, c = t[o], bid[o], ask[o], c[o]
            for i in np.unique(c): a, z = np.searchsorted(c, [i, i + 1]); parts[symbols[i]].append((t[a:z], (bid[a:z] + ask[a:z]) / 2, ((ask[a:z] - bid[a:z]) / (ask[a:z] + bid[a:z]) * 2e4).astype("f4")))
        sc = pa.schema([("symbol", pa.string()), ("ts", pa.int64()), ("mid", pa.float64()), ("bps", pa.float32())])
        with pq.ParquetWriter(fq + ".tmp", sc, compression="zstd") as w:
            for s in symbols:
                if not parts[s]: continue
                x = [np.concatenate(y) for y in zip(*parts[s])]; o = np.argsort(x[0], kind="stable"); w.write_table(pa.table([pa.array([s] * len(o)), *(v[o] for v in x)], schema=sc)); parts[s] = None
        os.replace(fq + ".tmp", fq)
    finally:
        if os.path.exists(tmp): os.remove(tmp)
    log(f"{day}: extracted in {time.time() - tic:.0f} s, {os.path.getsize(fq) / 1e6:.0f} MB kept")


def quotes(day, s):
    """valid quotes of one name: ts, mid, width in bps"""
    if day not in _mem:
        _mem.clear(); f = pq.ParquetFile(os.path.join(CACHE, f"quotes_{day}.parquet")); ix = {}
        for g in range(f.num_row_groups): ix.setdefault(f.metadata.row_group(g).column(0).statistics.min, []).append(g)
        _mem[day] = f, ix
    f, ix = _mem[day]
    if s not in ix: return dict(ts=np.array([], "i8"), mid=np.array([]), bps=np.array([]))
    t = f.read_row_groups(ix[s], columns=["ts", "mid", "bps"]); return {c: t[c].to_numpy() for c in ("ts", "mid", "bps")}


def nq(day): t = pq.read_table(os.path.join(CACHE, f"nq_{day}.parquet")); return t["ts"].to_numpy(), t["mid"].to_numpy()


def bursts(day):
    """The burst study's detector and session rule, unchanged."""
    t0, t1 = session(day); t, m, _ = be.build_streams(*nq(day), np.array([], "i8")); b = be.merge_bursts(be.find_triggers(t, m, W_MS, K), GAP); every = b[["start", "end"]]
    b = b[(b.start + max(p.LAGS) * MS <= t1) & (b.start - 100 * MS >= t0)].reset_index(drop=True); b.insert(0, "day", day); b.insert(1, "burst_id", np.arange(len(b))); return b, every

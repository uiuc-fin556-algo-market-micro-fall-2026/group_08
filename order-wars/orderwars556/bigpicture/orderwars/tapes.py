"""Tapes on disk: one file a symbol a day, five book levels once a second, the same columns for every venue (parsers/tape.hpp writes them).

  data/tapes/<VENUE>/<YYYY-MM-DD>/<SYMBOL>.csv[.gz]         the snapshots (VENUE = CME, NASDAQ, IEX or DEMO)
  data/tapes/<VENUE>/<YYYY-MM-DD>/<SYMBOL>.summary.json     made from it on first use: minute bars, day totals, detected patterns (safe to delete)
  data/events/<YYYY-MM-DD>/<VENUE>_<SYMBOL>.jsonl           what the game page logged while you watched

A key is "VENUE:SYMBOL". A day is the New York calendar date, for CME too. Nothing here uses the network.
"""
import csv
import functools
import glob
import gzip
import json
import os
import re
import shutil
from datetime import datetime
from zoneinfo import ZoneInfo

from . import patterns as P

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("ORDERWARS_DATA") or os.path.join(os.path.dirname(HERE), "data")
NY = ZoneInfo("America/New_York")
VENUES = ("CME", "NASDAQ", "IEX", "DEMO")
SYMBOL = r"[A-Z0-9][A-Z0-9.+=#^*$-]{0,19}"
KEY = re.compile(rf"({'|'.join(VENUES)}):({SYMBOL})")
DAY = re.compile(r"20\d\d-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])")
OPEN, CLOSE, RANGE_END = "09:30", "16:00", "09:45"
SUMMARY_VERSION = 1


def clock(ts):
    return datetime.fromtimestamp(ts, NY).strftime("%H:%M:%S")


def day_of(ts):
    return datetime.fromtimestamp(ts, NY).strftime("%Y-%m-%d")


def split(key):
    m = KEY.fullmatch(key or "")
    if not m:
        raise ValueError("a key looks like NASDAQ:QQQ, CME:NQM5 or IEX:QQQ")
    return m.group(1), m.group(2)


def good_key(key):
    return bool(KEY.fullmatch(key or ""))


def good_day(day):
    return bool(DAY.fullmatch(day or ""))


def in_session(key, hm):
    """Shares: the regular session. Futures trade nearly round the clock, so every recorded minute counts."""
    return key.startswith("CME:") or OPEN <= hm < CLOSE


# ------------------------------------------------------------------ files
def folder(venue, day):
    return os.path.join(DATA, "tapes", venue, day)


def tape_file(key, day):
    venue, sym = split(key)
    if not good_day(day):
        raise ValueError("a day looks like 2025-04-02")
    for ext in (".csv", ".csv.gz"):
        path = os.path.join(folder(venue, day), sym + ext)
        if os.path.exists(path):
            return path
    return None


def days(key):
    """The recorded days of one instrument, newest first."""
    venue, sym = split(key)
    found = {os.path.basename(os.path.dirname(p)) for ext in (".csv", ".csv.gz") for p in glob.glob(os.path.join(DATA, "tapes", venue, "*", glob.escape(sym) + ext))}
    return sorted((d for d in found if good_day(d)), reverse=True)


def instruments():
    """{key: [days, newest first]} for everything on disk."""
    out = {}
    for path in glob.glob(os.path.join(DATA, "tapes", "*", "*", "*.csv*")):
        venue, day = path.split(os.sep)[-3:-1]
        key = f"{venue}:{re.sub(r'[.]csv([.]gz)?$', '', os.path.basename(path))}"
        if good_key(key) and good_day(day):
            out.setdefault(key, set()).add(day)
    return {k: sorted(v, reverse=True) for k, v in sorted(out.items())}


# ------------------------------------------------------------------ reading
def _number(v):
    return float(v) if v not in ("", None) else None


def _read(path):
    """Snapshots in time order: {"ts", "ltp", "volume", "tbq", "tsq", "bids": [(price, size, orders)], "asks": [...]}."""
    opener = gzip.open if path.endswith(".gz") else open
    out = {}
    with opener(path, "rt", newline="") as f:
        rows = csv.reader(f)
        head = next(rows, None) or []
        at = {name: i for i, name in enumerate(head)}
        need = ["ts", "ltp", "volume", "tbq", "tsq"] + [f"{s}{k}{i}" for s in "ba" for k in "pqo" for i in range(1, 6)]
        missing = [c for c in need if c not in at]
        if missing:
            raise ValueError(f"{os.path.basename(path)} is not a tape: no column {missing[0]}")
        where = {s: [(at[f"{s}p{i}"], at[f"{s}q{i}"], at[f"{s}o{i}"]) for i in range(1, 6)] for s in "ba"}
        ts, ltp, vol, tbq, tsq = (at[c] for c in need[:5])
        for r in rows:
            if len(r) != len(head):
                continue                                            # a half-written last line
            side = {s: [(float(r[p]), int(r[q]), int(r[o])) for p, q, o in where[s] if r[p] and int(r[q]) > 0] for s in "ba"}
            t = int(r[ts])
            out[t] = {"ts": t, "ltp": _number(r[ltp]), "volume": int(r[vol] or 0), "tbq": int(r[tbq] or 0), "tsq": int(r[tsq] or 0), "bids": side["b"], "asks": side["a"]}
    return [out[t] for t in sorted(out)]


@functools.lru_cache(maxsize=4)
def _cached(path, stamp, day):
    return [s for s in _read(path) if s["ltp"] and day_of(s["ts"]) == day]


def snapshots(key, day):
    """One recorded day, from the first trade on; [] when there is no tape."""
    path = tape_file(key, day)
    if not path:
        return []
    st = os.stat(path)
    return _cached(path, (st.st_mtime_ns, st.st_size), day)


# ------------------------------------------------------------------ the day's summary, kept beside the tape
def minute_bars(snaps):
    """[[HH:MM, open, high, low, close, volume], ...] from the snapshots' last prices."""
    bars, before = [], None
    for s in snaps:
        hm, px = clock(s["ts"])[:5], s["ltp"]
        traded = 0 if before is None else max(0, s["volume"] - before)
        before = s["volume"]
        if not bars or bars[-1][0] != hm:
            bars.append([hm, px, px, px, px, 0])
        b = bars[-1]
        b[2], b[3], b[4], b[5] = max(b[2], px), min(b[3], px), px, b[5] + traded
    return bars


def find_patterns(snaps):
    """The detectors over a whole day, in overlapping stretches so a long day stays quick."""
    out = []
    for i in range(0, len(snaps), 3000):
        edge = snaps[i]["ts"]
        out += [e for e in P.detect(snaps[max(0, i - 300):i + 3000]) if e["ts"] >= edge]
    return out


def _flow(snaps):
    """Order-flow imbalance at the best prices over the day, from -1 (sellers) to +1 (buyers)."""
    up = down = 0.0
    for a, b in zip(snaps, snaps[1:]):
        if not (a["bids"] and a["asks"] and b["bids"] and b["asks"]):
            continue
        (bp0, bq0, _), (ap0, aq0, _), (bp1, bq1, _), (ap1, aq1, _) = a["bids"][0], a["asks"][0], b["bids"][0], b["asks"][0]
        e = (bq1 if bp1 >= bp0 else 0) - (bq0 if bp1 <= bp0 else 0) - (aq1 if ap1 <= ap0 else 0) + (aq0 if ap1 >= ap0 else 0)
        up, down = up + e, down + abs(e)
    return up / down if down else None


def _tick(snaps):
    """The smallest price step seen between book levels."""
    best = None
    for s in snaps[:: max(1, len(snaps) // 400)]:
        for side in (s["bids"], s["asks"]):
            for x, y in zip(side, side[1:]):
                d = round(abs(x[0] - y[0]), 6)
                if d and (best is None or d < best):
                    best = d
    return best


def summary(key, day):
    """Minute bars, totals and patterns of a recorded day (None without a tape). Worked out once, then read from the file beside the tape."""
    path = tape_file(key, day)
    if not path:
        return None
    st = os.stat(path)
    stamp = [SUMMARY_VERSION, st.st_mtime_ns, st.st_size]
    note = os.path.join(os.path.dirname(path), split(key)[1] + ".summary.json")
    try:
        with open(note) as f:
            got = json.load(f)
        if got.get("stamp") == stamp:
            return got
    except (OSError, ValueError):
        pass
    snaps = snapshots(key, day)
    if not snaps:
        return None
    main = [s for s in snaps if in_session(key, clock(s["ts"])[:5])]
    use = main if len(main) >= 60 else snaps
    bars = minute_bars(snaps)
    totals = [s for s in use if s["tbq"] + s["tsq"]]
    got = {"stamp": stamp, "key": key, "day": day, "rows": len(snaps), "first": snaps[0]["ts"], "last": snaps[-1]["ts"], "open": use[0]["ltp"], "high": max(s["ltp"] for s in use),
           "low": min(s["ltp"] for s in use), "close": use[-1]["ltp"], "volume": snaps[-1]["volume"], "tick": _tick(snaps), "bars": bars,
           "book": round(sum(s["tbq"] / (s["tbq"] + s["tsq"]) for s in totals) / len(totals), 5) if totals else None, "flow": _flow(use), "events": find_patterns(snaps)}
    try:
        with open(note + ".part", "w") as f:
            json.dump(got, f, separators=(",", ":"))
        os.replace(note + ".part", note)
    except OSError:
        pass                                                        # a read-only folder: work it out again next time
    return got


def cover(s):
    """How much of the day a tape holds, in words."""
    a, b = clock(s["first"])[:5], clock(s["last"])[:5]
    return "full order book" if a <= "09:31" and b >= "15:59" else f"order book {a}–{b} only"


def tape(key, day):
    """The recorded day for the game page."""
    snaps = snapshots(key, day)
    if not snaps:
        return {"error": "no tape for this instrument on that day"}
    earlier = [d for d in days(key) if d < day]
    prev = summary(key, earlier[0]) if earlier else None
    rows = [[s["ts"], s["ltp"], s["volume"], s["bids"], s["asks"], s["tbq"], s["tsq"]] for s in snaps]
    return {"key": key, "day": day, "symbol": split(key)[1], "rows": rows, "events": summary(key, day)["events"], "prev_close": prev and prev["close"], "prev_day": prev and prev["day"]}


# ------------------------------------------------------------------ the page's own event log
FILE_CAP, BATCH_CAP, SAME_S, MIN_FREE = 2 * 1024 * 1024, 200, 30, 1024 ** 3
FIELDS = {"ts": (int, float), "type": str, "side": (str, type(None)), "price": (int, float), "size": (int, float, type(None)), "n": (int, type(None)), "text": str, "src": str}


def event_file(key, day):
    venue, sym = split(key)
    if not good_day(day):
        raise ValueError("bad day")
    return os.path.join(DATA, "events", day, f"{venue}_{sym}.jsonl")


def clean(e):
    """The known fields of one event with the right types, or None."""
    if not isinstance(e, dict):
        return None
    out = {}
    for k, t in FIELDS.items():
        v = e.get(k)
        if not isinstance(v, t) or isinstance(v, bool):
            return None
        out[k] = v[:240] if isinstance(v, str) else v
    if not 9e8 < out["ts"] < 4e9 or not re.fullmatch(r"[A-Za-z]{2,20}", out["type"]) or out["side"] not in ("B", "S", None) or out["src"] not in ("live", "depth"):
        return None
    return out


def read_events(path):
    try:
        with open(path, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]
    except (OSError, ValueError):
        return []


def save_events(key, events):
    """Append the events not already stored (same pattern, side and price within 30 seconds is the same one). Returns how many were added."""
    split(key)
    if not isinstance(events, list) or len(events) > BATCH_CAP:
        raise ValueError("a batch is a list of at most 200 events")
    by_day = {}
    for e in filter(None, map(clean, events)):
        by_day.setdefault(day_of(e["ts"]), []).append(e)
    added = 0
    for day, new in by_day.items():
        path = event_file(key, day)
        have, fresh = read_events(path), []
        for e in sorted(new, key=lambda e: e["ts"]):
            if not any(h["type"] == e["type"] and h.get("side") == e["side"] and h.get("price") == e["price"] and abs(h["ts"] - e["ts"]) < SAME_S for h in have + fresh):
                fresh.append(e)
        if not fresh or (os.path.exists(path) and os.path.getsize(path) >= FILE_CAP):
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if shutil.disk_usage(os.path.dirname(path)).free < MIN_FREE:
            raise OSError("under 1 GB free: events are not being saved")
        with open(path, "a", encoding="utf-8") as f:
            f.writelines(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n" for e in fresh)
        added += len(fresh)
    return added


def load_events(key, day=None):
    name = os.path.basename(event_file(key, "2000-01-01"))
    seen = sorted((os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(DATA, "events", "*", glob.escape(name)))), reverse=True)
    day = day or (seen[0] if seen else None)
    return {"days": seen, "day": day, "events": sorted(read_events(event_file(key, day)), key=lambda e: e["ts"]) if day else []}

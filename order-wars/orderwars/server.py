"""Order Wars: a small local web server for the game page and the tapes in data/. Standard library only, this computer only, no network calls, no orders.

  python3 play.py            -> http://127.0.0.1:8812/

  GET /api/search?q=qqq             instruments on disk
  GET /api/info?key=NASDAQ:QQQ      what the instrument has (tick size, unit, which layers are missing and why)
  GET /api/days, /api/tapedays      recorded days;  /api/tape?key=&day=  one day's snapshots and patterns
  GET /api/replay?key=[&day=]       the same days as 1-minute bars
  GET /api/carry, /api/profile, /api/depthview, /api/map        what is drawn around the battle (views.py)
  GET /api/events?key=&day=   POST /api/events                  the page's own event log, the only thing this server writes besides the summaries
"""
import json
import os
import re
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import tapes as T
from . import views as V

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
PORT = int(os.environ.get("ORDERWARS_PORT") or 8812)
TICKS = {"ES": 0.25, "MES": 0.25, "NQ": 0.25, "MNQ": 0.25, "RTY": 0.1, "M2K": 0.1, "YM": 1.0, "MYM": 1.0, "CL": 0.01, "MCL": 0.01, "GC": 0.1, "MGC": 0.1, "SI": 0.005, "HG": 0.0005, "NG": 0.001,
         "ZB": 0.03125, "ZN": 0.015625, "6E": 0.00005, "6J": 0.0000005}
FUTURE = re.compile(r"([A-Z0-9]{1,3}?)([FGHJKMNQUVXZ])(\d{1,2})")
VENUE_NAME = {"CME": "CME Globex", "NASDAQ": "Nasdaq TotalView", "IEX": "IEX DEEP", "DEMO": "invented demo tape"}
_lock, _writes = threading.Lock(), threading.Lock()


def future_root(sym):
    m = FUTURE.fullmatch(sym)
    return m.group(1) if m else sym


def tick_size(key, summary):
    venue, sym = T.split(key)
    if venue == "CME":
        return TICKS.get(future_root(sym)) or summary["tick"] or 0.01
    if venue == "DEMO":
        return summary["tick"] or 0.01
    return 0.01 if summary["close"] >= 1 else 0.0001                 # US shares: a cent, or a hundredth of one under $1


def info(key):
    got = T.days(key)
    last = T.summary(key, got[0]) if got else None
    if not last:
        return {"error": f"No tape for {key} yet. Make one with make_tape.py (see the README)."}
    venue, sym = T.split(key)
    why = {"oi": "option open interest is not part of these feeds"}
    if venue == "IEX":
        why["orders"] = "IEX publishes size per price level but not the number of orders"
    return {"key": key, "name": f"{sym} · {VENUE_NAME[venue]}", "symbol": sym, "exchange": venue, "kind": "fut" if venue == "CME" else "eq", "tick": tick_size(key, last), "lot": 1,
            "unit": "contracts" if venue == "CME" else "shares", "depth": True, "open": False, "history": True, "options": False, "ref": None, "why": why, "future": None, "theme": None, "days": got}


def search(q):
    q = q.strip().upper()
    hits = [k for k in T.instruments() if not q or q in k]
    hits.sort(key=lambda k: (not k.split(":")[1].startswith(q), k))
    return [{"key": k, "name": VENUE_NAME[k.split(":")[0]], "kind": "fut" if k.startswith("CME:") else "eq"} for k in hits[:40]]


def picks():
    groups = {}
    for key, seen in T.instruments().items():
        groups.setdefault(key.split(":")[0], []).append({"key": key, "name": key.split(":")[1], "days": len(seen)})
    return {"groups": [{"title": v, "items": groups[v][:30]} for v in T.VENUES if v in groups]}


def day_list(key):
    out = [(d, T.summary(key, d)) for d in T.days(key)[:60]]
    return {"key": key, "note": "", "days": [{"day": d, "depth": True, "label": T.cover(s)} for d, s in out if s]}


def replay(key, day):
    use = [day] if day else T.days(key)[:10]
    got = {d: s["bars"] for d, s in ((d, T.summary(key, d)) for d in use) if s}
    return {"key": key, "name": T.split(key)[1], "note": "", "days": got} if got else {"error": "no tape for this instrument" + (f" on {day}" if day else "")}


def api(path, q):
    """One read-only request → (reply, status); None for an unknown path."""
    arg = lambda name: q.get(name, [""])[0]
    if path == "/api/search":
        return search(arg("q")[:40]), 200
    if path == "/api/picks":
        return picks(), 200
    key, day = arg("key"), arg("day") or arg("asof")
    per_key = {"/api/info": lambda: info(key), "/api/days": lambda: day_list(key), "/api/tapedays": lambda: {"days": T.days(key)}, "/api/replay": lambda: replay(key, day),
               "/api/events": lambda: T.load_events(key, day or None)}
    per_day = {"/api/tape": lambda: T.tape(key, day), "/api/profile": lambda: V.profiles(key, day), "/api/depthview": lambda: V.depthview(key, day), "/api/map": lambda: V.strategic_map(key, day),
               "/api/carry": lambda: {"carry": V.carry(key, day, int(arg("n")) if arg("n") in ("1", "2", "3", "4", "5") else 2), "strip": V.strip(key, day)}}
    make = per_key.get(path) or per_day.get(path)
    if not make:
        return None
    if not T.good_key(key) or (day and not T.good_day(day)) or (path in per_day and not day):
        return {"error": "bad key or day (a key looks like NASDAQ:QQQ, a day like 2025-04-02)"}, 400
    try:
        with _lock:                                                 # one at a time: a long day is read and summarised once
            return make(), 200
    except (OSError, ValueError) as e:
        return {"error": str(e)[:200]}, 500


def local_host(value):
    """Refuse requests that reached us under another host name (DNS rebinding)."""
    return (value or "").rsplit(":", 1)[0] in ("127.0.0.1", "localhost")


def own_page(origin, host):
    return local_host(host) and origin == f"http://{host}"


def static_ok(path):
    """The page, its scripts and the art bundle; nothing else."""
    return path == "/index.html" or bool(re.fullmatch(r"/assets/[A-Za-z0-9_]+\.js", path))


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def log_message(self, *a):
        pass

    def reply(self, obj, code=200):
        body = json.dumps(obj, separators=(",", ":")).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def do_GET(self):
        if not local_host(self.headers.get("Host")):
            return self.reply({"error": "local use only"}, 403)
        u = urlparse(self.path)
        if u.path.startswith("/api/"):
            return self.reply(*(api(u.path, parse_qs(u.query)) or ({"error": "no such request"}, 404)))
        if u.path == "/":
            self.path = "/index.html"
        elif not static_ok(u.path):
            return self.send_error(404)
        return super().do_GET()

    def do_POST(self):
        if urlparse(self.path).path != "/api/events":
            return self.reply({"error": "read only"}, 405)
        if not own_page(self.headers.get("Origin"), self.headers.get("Host")) or not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self.reply({"error": "local game page only"}, 403)
        length = self.headers.get("Content-Length") or ""
        if not length.isdigit() or not 0 < int(length) <= 65536:
            return self.reply({"error": "bad size"}, 413)
        try:
            body = json.loads(self.rfile.read(int(length)))
            with _writes:
                return self.reply({"saved": T.save_events(body["key"], body["events"])})
        except (ValueError, KeyError, TypeError) as e:
            return self.reply({"error": f"not saved: {str(e)[:120]}"}, 400)
        except OSError as e:
            return self.reply({"error": f"not saved: {str(e)[:120]}"}, 507)

    def do_HEAD(self):
        return self.send_error(405)


def serve(port=PORT):
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)

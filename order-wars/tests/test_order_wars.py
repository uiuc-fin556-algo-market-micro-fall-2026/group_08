"""python3 -m unittest discover tests      (no market data needed: every test uses invented tapes and captures)"""
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="orderwars_test_")
os.environ["ORDERWARS_DATA"] = TMP

from orderwars import demo, patterns, server, tapes as T, views as V  # noqa: E402

T.DATA = TMP
KEY, DAY = "DEMO:SPARK", "2025-04-04"


def setUpModule():
    demo.make()


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def be(n, size):
    return n.to_bytes(size, "big")


class Tapes(unittest.TestCase):
    def test_keys_and_days(self):
        for good in ("NASDAQ:QQQ", "CME:NQM5", "IEX:BRK.B", "DEMO:SPARK"):
            self.assertTrue(T.good_key(good), good)
        for bad in ("", "QQQ", "NSE:X", "NASDAQ:../x", "NASDAQ:a", "NASDAQ:", "IEX:A/B"):
            self.assertFalse(T.good_key(bad), bad)
        self.assertFalse(T.good_day("2025-13-01"))

    def test_day_is_new_york_in_summer_and_winter(self):
        self.assertEqual((T.day_of(1743552600), T.clock(1743552600)), ("2025-04-01", "20:10:00"))      # 2 April 00:10 UTC
        self.assertEqual(T.clock(1738593000), "09:30:00")                                              # 3 February 14:30 UTC

    def test_summary(self):
        s = T.summary(KEY, DAY)
        snaps = T.snapshots(KEY, DAY)
        self.assertEqual(s["rows"], len(snaps))
        self.assertEqual(s["volume"], sum(b[5] for b in s["bars"]) + snaps[0]["volume"])
        self.assertEqual((s["high"], s["low"]), (max(x["ltp"] for x in snaps), min(x["ltp"] for x in snaps)))
        self.assertEqual(len(s["bars"]), 390)
        self.assertEqual(T.cover(s), "full order book")
        self.assertEqual(s["tick"], 0.01)

    def test_half_written_last_line_is_ignored(self):
        path = os.path.join(T.folder("DEMO", "2025-03-31"), "CUT.csv")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(T.tape_file(KEY, DAY)) as f, open(path, "w") as g:
            lines = [next(f) for _ in range(50)]
            g.writelines(lines[:-1] + [lines[-1][:40]])
        self.assertEqual(len(T._read(path)), 48)
        os.remove(path)

    def test_a_file_that_is_not_a_tape_says_so(self):
        path = os.path.join(TMP, "x.csv")
        with open(path, "w") as f:
            f.write("a,b\n1,2\n")
        with self.assertRaises(ValueError):
            T._read(path)

    def test_events_are_saved_once(self):
        e = {"ts": 1743773500, "type": "refill", "side": "B", "price": 480.0, "size": 10, "n": 2, "text": "x", "src": "depth"}
        self.assertEqual(T.save_events(KEY, [e, {**e, "ts": e["ts"] + 5}, {"ts": "bad"}]), 1)
        self.assertEqual(T.save_events(KEY, [e]), 0)
        self.assertEqual(len(T.load_events(KEY, DAY)["events"]), 1)


class Patterns(unittest.TestCase):
    def snap(self, ts, vol=0, bid=100, b2=100):
        return {"ts": ts, "ltp": 10.0, "volume": vol, "bids": [(9.99, bid, 1), (9.98, b2, 1), (9.97, 100, 1)], "asks": [(10.0, 100, 1), (10.01, 100, 1), (10.02, 100, 1)]}

    def test_pull(self):
        quiet = [self.snap(i) for i in range(60)]
        got = patterns.detect(quiet + [self.snap(60, b2=1500), self.snap(61, b2=1500), self.snap(62)])
        self.assertEqual([(e["type"], e["side"], e["size"]) for e in got], [("pull", "bid", 1500)])

    def test_refill(self):
        rows, vol = [self.snap(i) for i in range(60)], 0
        for k in range(3):
            vol += 300
            rows += [self.snap(60 + 4 * k, vol - 300, bid=300), self.snap(61 + 4 * k, vol, bid=20), self.snap(62 + 4 * k, vol, bid=300)]
        self.assertIn("refill", {e["type"] for e in patterns.detect(rows)})

    def test_quiet_book_has_no_patterns(self):
        self.assertEqual(patterns.detect([self.snap(i) for i in range(300)]), [])


class Views(unittest.TestCase):
    def test_carry_uses_earlier_days_only(self):
        got = V.carry(KEY, DAY, 2)
        self.assertTrue(0.35 <= got["buyers_share"] <= 0.65)
        self.assertIn("untested", got["banner"])
        self.assertIn("error", V.carry(KEY, "2025-04-01", 2))

    def test_map_knows_nothing_of_the_day_itself(self):
        m = V.strategic_map(KEY, DAY)
        prior = T.summary(KEY, "2025-04-03")
        self.assertEqual(m["price"], prior["close"])
        self.assertIn((prior["high"], "prior-day high"), [(x["p"], x["label"]) for x in m["levels"]])
        self.assertTrue(all(x.get("estimated") for x in m["levels"] if x["source"] == "stops"))

    def test_profile_keeps_the_volume(self):
        s, p = T.summary(KEY, DAY), V.profiles(KEY, DAY)["session"]
        self.assertAlmostEqual(p["volume"], sum(b[5] for b in s["bars"]), delta=1)
        self.assertTrue(p["val"] <= p["poc"] <= p["vah"])

    def test_depthview(self):
        v = V.depthview(KEY, DAY)
        self.assertTrue(v["cells"] and all(0 <= c[0] < v["cols"] and 0 <= c[1] < v["rows"] for c in v["cells"]))


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = server.serve(0)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def ask(self, path, data=None, **headers):
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, headers=headers)
        try:
            with urllib.request.urlopen(r) as f:
                return f.status, f.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_pages_and_data(self):
        for path in ("/", "/assets/ow_hub.js", "/api/picks", "/api/search?q=spa", f"/api/info?key={KEY}", f"/api/days?key={KEY}", f"/api/tapedays?key={KEY}", f"/api/tape?key={KEY}&day={DAY}",
                     f"/api/replay?key={KEY}&day={DAY}", f"/api/carry?key={KEY}&day={DAY}&n=2", f"/api/profile?key={KEY}&day={DAY}", f"/api/depthview?key={KEY}&day={DAY}", f"/api/map?key={KEY}&asof={DAY}",
                     f"/api/events?key={KEY}&day={DAY}"):
            code, body = self.ask(path)
            self.assertEqual(code, 200, path)
            self.assertNotIn(b'"error":', body[:200] if "carry" not in path else b"", path)

    def test_nothing_else_is_served(self):
        for path in ("/../play.py", "/assets/../../play.py", "/assets/%2e%2e/index.html", "/data/tapes", "/assets/"):
            self.assertEqual(self.ask(path)[0], 404, path)
        self.assertEqual(self.ask("/api/nothing")[0], 404)
        self.assertEqual(self.ask("/api/tape?key=NASDAQ:../x&day=2025-04-04")[0], 400)
        self.assertEqual(self.ask(f"/api/tape?key={KEY}")[0], 400)

    def test_only_this_computer_and_this_page(self):
        self.assertEqual(self.ask("/api/picks", Host="evil.example")[0], 403)
        body = json.dumps({"key": KEY, "events": []}).encode()
        self.assertEqual(self.ask("/api/events", body, **{"Content-Type": "application/json", "Origin": "http://evil.example"})[0], 403)
        self.assertEqual(self.ask("/api/events", body, **{"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{self.port}"})[0], 200)

    def test_tick_sizes(self):
        s = {"tick": 0.5, "close": 100.0}
        self.assertEqual([server.tick_size(k, s) for k in ("CME:NQM5", "CME:MESH25", "CME:CLK5", "CME:ZZZM5", "IEX:QQQ")], [0.25, 0.25, 0.01, 0.5, 0.01])
        self.assertEqual(server.tick_size("NASDAQ:X", {"tick": None, "close": 0.5}), 0.0001)


def built(name):
    return os.path.exists(os.path.join(ROOT, "parsers", name))


class Parsers(unittest.TestCase):
    """Small captures written by hand, so the parsers are checked without market data."""

    def capture(self, packets, name="t.pcap"):
        path = os.path.join(TMP, name)
        with open(path, "wb") as f:
            f.write(struct.pack("<IHHiIII", 0xA1B23C4D, 2, 4, 0, 0, 65535, 1))
            for ts, payload in packets:
                udp = struct.pack(">HHHH", 1, 2, 8 + len(payload), 0) + payload
                frame = b"\0" * 12 + b"\x08\x00" + struct.pack(">BBHHHBBH", 0x45, 0, 20 + len(udp), 0, 0, 64, 17, 0) + b"\0" * 8 + udp
                f.write(struct.pack("<IIII", ts // 10 ** 9, ts % 10 ** 9, len(frame), len(frame)) + frame)
        return path

    def rows(self, args):
        r = self.convert(args)
        self.assertEqual(r.returncode, 0, r.stderr)

    def convert(self, args):
        return subprocess.run([sys.executable, os.path.join(ROOT, "make_tape.py")] + args, capture_output=True, text=True, env={**os.environ, "ORDERWARS_DATA": TMP})

    @unittest.skipUnless(built("itch_tape"), "run parsers/build.sh first")
    def test_nasdaq(self):
        t0, seq, packets = 1743580800 * 10 ** 9, 1, []              # 04:00 in New York

        def send(sec, *msgs):
            nonlocal seq
            packets.append((t0 + int(sec * 1e9), b"SESSION001" + be(seq, 8) + be(len(msgs), 2) + b"".join(be(len(m), 2) + m for m in msgs)))
            seq += len(msgs)

        head = lambda t: t + be(7, 2) + be(0, 2) + be(0, 6)
        add = lambda ref, side, sh, px: head(b"A") + be(ref, 8) + side + be(sh, 4) + b"TEST    " + be(px, 4)
        send(0.1, add(1, b"B", 100, 99900), add(2, b"B", 50, 99900), add(3, b"S", 70, 100100))
        send(1.2, head(b"E") + be(1, 8) + be(40, 4) + be(9, 8))                # 40 of order 1 trade at 9.99
        send(2.3, head(b"D") + be(2, 8), head(b"U") + be(3, 8) + be(4, 8) + be(30, 4) + be(100200, 4))
        send(5.0, add(5, b"B", 10, 99800))
        self.rows(["nasdaq", "--symbols", "TEST", self.capture(packets)])
        got = T._read(T.tape_file("NASDAQ:TEST", "2025-04-02"))
        self.assertEqual([(g["ts"] - 1743580800, g["ltp"], g["volume"], g["bids"], g["asks"]) for g in got],
                         [(1, None, 0, [(9.99, 150, 2)], [(10.01, 70, 1)]), (2, 9.99, 40, [(9.99, 110, 2)], [(10.01, 70, 1)]), (3, 9.99, 40, [(9.99, 60, 1)], [(10.02, 30, 1)]),
                          (6, 9.99, 40, [(9.99, 60, 1), (9.98, 10, 1)], [(10.02, 30, 1)])])
        for name, broken, why in (("gap.pcap", packets[:1] + packets[2:], "1 messages are missing from the middle"), ("late.pcap", packets[3:], "after the 04:00 open")):
            broken = [(ts + (10 ** 9 if name == "late.pcap" else 0), p) for ts, p in broken]
            out = self.convert(["nasdaq", "--symbols", "TEST", self.capture(broken, name)])
            self.assertEqual((out.returncode, why in out.stderr), (1, True), out.stderr)

    @unittest.skipUnless(built("iex_tape"), "run parsers/build.sh first")
    def test_iex(self):
        t0 = 1743600600 * 10 ** 9

        def packet(sec, seq, *msgs):
            ts = t0 + int(sec * 1e9)
            body = b"".join(struct.pack("<H", len(m)) + m for m in (bytes([k]) + b"\1" + struct.pack("<q", ts) + b"TEST    " + struct.pack("<Iq", size, px) + extra for k, size, px, extra in msgs))
            return ts, b"\x01\0\x04\x80\1\0\0\0\1\0\0\0" + struct.pack("<HHqqq", len(body), len(msgs), 0, seq, ts) + body

        level = lambda side, size, px: (ord(side), size, px, b"")
        path = self.capture([packet(0.1, 1, level("8", 100, 99900), level("5", 200, 100100)), packet(1.5, 3, (ord("T"), 25, 99900, b"\0" * 8), level("8", 0, 99900), level("8", 80, 99800))], "i.pcap")
        self.rows(["iex", "--symbols", "TEST", path])
        got = T._read(T.tape_file("IEX:TEST", "2025-04-02"))
        self.assertEqual([(g["ts"] - 1743600600, g["ltp"], g["volume"], g["bids"], g["asks"]) for g in got],
                         [(1, None, 0, [(9.99, 100, 0)], [(10.01, 200, 0)]), (2, 9.99, 25, [(9.98, 80, 0)], [(10.01, 200, 0)])])
        for first, second, why in ((1, 5, "2 messages are missing from the middle"), (4, 6, "the first 3 messages of the day are missing")):
            out = self.convert(["iex", "--symbols", "TEST", self.capture([packet(0.1, first, level("8", 100, 99900), level("5", 200, 100100)), packet(1.5, second, level("8", 80, 99800))], "j.pcap")])
            self.assertEqual((out.returncode, why in out.stderr), (1, True), out.stderr)


class Repo(unittest.TestCase):
    def test_no_data_in_git(self):
        r = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True)
        bad = [f for f in r.stdout.split() if f.startswith(("data/", "out/")) or f.endswith((".csv", ".gz", ".zst", ".pcap", ".parquet", ".jsonl"))]
        self.assertEqual(bad, [])

    def test_demo_is_a_venue_of_its_own(self):
        self.assertEqual({T.split(k)[1] for k in T.instruments() if k.startswith("DEMO:")}, set(demo.NAMES))
        self.assertEqual([d.isoformat() for d in demo.weekdays(2, date(2025, 4, 7))], ["2025-04-04", "2025-04-07"])


if __name__ == "__main__":
    unittest.main()

"""Order-book pattern detectors. Pure functions over a time-ordered list of snapshots
{"ts", "ltp", "volume" (day total), "bids": [(price, qty, orders)] x up to 5, "asks": [...]}. They describe what the visible five levels did; they cannot see orders beyond
them, and a one-second snapshot can miss events in between. Names are descriptions of a footprint, not proof of anyone's intent.
The thresholds are display choices that were tuned on another market, not fitted to CME, Nasdaq or IEX: expect to adjust them.

  refill   (iceberg-like)  a best-price size of at least the typical level is eaten mostly by trades and comes back, REFILL_TIMES times within WINDOW_S
  pull     (spoof-like)    a recently placed large size behind the best price (>= PULL_X typical) vanishes while that side's best price stays put, with little traded and the
                           size not reappearing at another price (a moved order is not a pull)
  absorb                   over ABSORB_S seconds: volume >= ABSORB_X the typical window and >= ABSORB_BOOK x the typical level size, while the last price stays within 2 bps
  vacuum                   one side's visible size stays under VACUUM of its typical level for VACUUM_HOLD snapshots in a row
Each (type, side) is reported at most once per COOLDOWN_S.
"""
from bisect import bisect_left, insort
from collections import deque

WINDOW_S, REFILL_TIMES = 20, 2
PULL_X, PULL_S, PULL_AGE_S = 6.0, 3, 20
ABSORB_X, ABSORB_S, ABSORB_BOOK, ABSORB_BPS = 4.0, 10, 5.0, 2.0
VACUUM, VACUUM_HOLD = 0.25, 5
COOLDOWN_S = 60
LOOKBACK = 120


class Rolling:
    """The median of the last LOOKBACK batches of numbers, kept sorted so a long day stays quick."""

    def __init__(self):
        self.batches, self.sorted = deque(), []

    def add(self, values):
        self.batches.append(values)
        for v in values:
            insort(self.sorted, v)
        if len(self.batches) > LOOKBACK:
            for v in self.batches.popleft():
                del self.sorted[bisect_left(self.sorted, v)]

    def median(self):
        n = len(self.sorted)
        return None if not n else self.sorted[n // 2] if n % 2 else (self.sorted[n // 2 - 1] + self.sorted[n // 2]) / 2


def detect(snaps):
    """All events in `snaps`: [{"ts", "type", "side" ("bid"|"ask"|None), "price", "note"}], using only data up to each event."""
    out, eaten, born, last_said, thin = [], {}, {}, {}, {"bids": 0, "asks": 0}

    def say(ts, kind, side, price, note, **measure):                # measure: the numbers behind the event (size, count n, x = multiple of usual)
        if ts - last_said.get((kind, side), -10 ** 12) >= COOLDOWN_S:
            last_said[(kind, side)] = ts
            out.append({"ts": ts, "type": kind, "side": side, "price": price, "note": note, **measure})

    traded_at = [0] + [max(0, (snaps[i].get("volume") or 0) - (snaps[i - 1].get("volume") or 0)) for i in range(1, len(snaps))]
    start = 0                                                      # first snapshot inside the current absorption window
    windows = 0                                                    # absorption windows seen so far
    sizes, depths, volumes = {s: Rolling() for s in ("bids", "asks")}, {s: Rolling() for s in ("bids", "asks")}, Rolling()
    for i in range(1, len(snaps)):
        a, b = snaps[i - 1], snaps[i]
        for side in ("bids", "asks"):                               # what was usual before this snapshot
            sizes[side].add([q for _, q, _ in a[side] if q])
            depths[side].add([sum(q for _, q, _ in a[side])])
        seen = min(i, LOOKBACK)
        traded = traded_at[i]
        while snaps[start]["ts"] <= b["ts"] - ABSORB_S:
            start += 1
        window_volume = sum(traded_at[start + 1:i + 1])
        for side, name in (("bids", "bid"), ("asks", "ask")):
            if not a[side] or not b[side]:
                continue
            (p0, q0, _), (p1, q1, _) = a[side][0], b[side][0]
            typ = sizes[side].median()
            key = (name, p0)
            st = eaten.get(key)
            if p0 == p1 and typ and q0 >= typ and q1 <= 0.5 * q0 and traded >= 0.5 * (q0 - q1):
                eaten[key] = {"ts": b["ts"], "from": q0, "count": st["count"] if st and b["ts"] - st["ts"] <= WINDOW_S else 0, "armed": True}
            elif p0 == p1 and st and st["armed"] and b["ts"] - st["ts"] <= WINDOW_S and q1 >= 0.8 * st["from"]:
                st["count"] += 1
                st["armed"] = False
                if st["count"] >= REFILL_TIMES:
                    say(b["ts"], "refill", name, p1, f"{name} at {p1:g} eaten and refilled {st['count']} times", n=st["count"], size=st["from"], x=round(st["from"] / typ, 1) if typ else None)
            before = {p: q for p, q, _ in a[side]}
            now = {p: q for p, q, _ in b[side]}
            if typ and seen >= 20:
                for p, q in before.items():
                    if q >= PULL_X * typ:
                        born.setdefault((name, p), a["ts"])
                for rank, (p, q, _) in enumerate(a[side]):
                    if rank == 0 or q < PULL_X * typ or p0 != p1 or b["ts"] - a["ts"] > PULL_S or now.get(p, 0) > 0.2 * q or traded >= 0.25 * q:
                        continue
                    still_visible = p in now or (b[side][-1][0] < p if name == "bid" else b[side][-1][0] > p)
                    moved = any(x not in before and y >= 0.6 * q for x, y in now.items())
                    if still_visible and not moved and a["ts"] - born.get((name, p), a["ts"]) <= PULL_AGE_S:
                        say(b["ts"], "pull", name, p, f"{q:,} on the {name} at {p:g} pulled without trading", size=q, x=round(q / typ, 1))
                for k in [k for k in born if k[0] == name and now.get(k[1], 0) < PULL_X * typ]:
                    del born[k]
                depth = sum(now.values())
                usual = depths[side].median()
                thin[side] = thin[side] + 1 if usual and depth < VACUUM * usual else 0
                if thin[side] == VACUUM_HOLD:
                    say(b["ts"], "vacuum", name, p1, f"{name} size has stayed near {100 * depth / usual:.0f}% of usual", size=depth, x=round(depth / usual, 2))
        typical_window, level = volumes.median(), sizes["bids"].median()
        if windows >= 30 and typical_window and level and window_volume >= ABSORB_X * typical_window and window_volume >= ABSORB_BOOK * level:
            prices = [x["ltp"] for x in snaps[start:i + 1] if x.get("ltp")]
            if len(prices) >= 3 and (max(prices) / min(prices) - 1) * 1e4 <= ABSORB_BPS:
                px = b["ltp"]
                side = "ask" if b["asks"] and px >= b["asks"][0][0] else "bid" if b["bids"] and px <= b["bids"][0][0] else None
                say(b["ts"], "absorb", None if side is None else side, px, f"{window_volume:,} traded in {ABSORB_S}s with the price held near {px:g}", size=window_volume, x=round(window_volume / typical_window, 1))
        windows += 1
        volumes.add([window_volume] if window_volume > 0 else [])
    return out

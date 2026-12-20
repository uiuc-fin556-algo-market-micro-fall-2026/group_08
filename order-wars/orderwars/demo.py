"""Invented tapes, so the game runs with no market data: a random walk with a made-up book, plus scripted icebergs, pulled walls, sweeps and thin patches.
They live under the venue DEMO, so they can never be mistaken for a real market. Nothing in them says anything about real prices."""
import os
import random
from datetime import date, datetime, timedelta

from . import tapes as T

NAMES = {"SPARK": (482.0, 0.01, 300, 60), "ROCKET": (19850.0, 0.25, 6, 3)}       # start price, tick, usual level size, usual trade a second


def weekdays(n, last):
    out, d = [], last
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return out[::-1]


def make_day(sym, day, start, rnd):
    """One 09:30-16:00 session; returns (rows, closing price)."""
    _, tick, usual, trade = NAMES[sym]
    t0 = int(datetime(day.year, day.month, day.day, 9, 30, tzinfo=T.NY).timestamp())
    mid, volume, drift, rows = round(start / tick), 0, 0.0, []
    ltp = mid * tick
    size = lambda: max(1, int(usual * rnd.lognormvariate(0, 0.45)))
    book = {"b": {}, "a": {}}
    ice, wall, thin, sweep = None, None, None, None                  # the script: (side, price, ends)
    for s in range(23400):
        u = s / 23400
        busy = 1.9 - 3.2 * u + 3.0 * u * u                         # busier at the open and the close
        if s % 900 == 0:
            drift = rnd.gauss(0, 0.035)
        if rnd.random() < 1 / 1500 and not ice:
            ice = (rnd.choice("ba"), s + rnd.randint(60, 150))
        if rnd.random() < 1 / 1300 and not wall:
            side = rnd.choice("ba")
            wall = (side, mid - 3 if side == "b" else mid + 4, s + rnd.randint(8, 40))
        if rnd.random() < 1 / 3000 and not thin:
            thin = (rnd.choice("ba"), s + rnd.randint(15, 40))
        sweep = rnd.choice((-1, 1)) if rnd.random() < 1 / 1400 else None
        move = 0
        if sweep:
            move = sweep * rnd.randint(4, 7)
        elif not (ice and s < ice[1]) and rnd.random() < 0.28 * busy:
            move = 1 if rnd.random() < 0.5 + drift else -1
        mid += move
        traded = int(max(0, rnd.gauss(trade, trade * 0.7)) * busy)
        best = {"b": mid, "a": mid + 1}
        new = {"b": {}, "a": {}}
        for side in "ba":
            for i in range(9):
                p = best[side] - i if side == "b" else best[side] + i
                old = book[side].get(p)
                q = size() if old is None else max(1, int(old * 0.85 + size() * 0.15) if rnd.random() < 0.35 else old)
                new[side][p] = q
        if sweep:
            traded += usual * abs(move) * 2
        if ice:
            side, until = ice
            p = best[side]
            full = usual * 3
            new[side][p] = full if s % 4 < 2 else usual // 2
            traded += full if s % 4 == 2 else 0
            ice = None if s >= until else ice
        if wall:
            side, p, until = wall
            if p in new[side] and p != best[side] and s < until:
                new[side][p] = usual * 12
            else:
                if p in new[side]:
                    new[side][p] = max(1, usual // 2)
                wall = None
        if thin:
            side, until = thin
            new[side] = {p: max(1, q // 10) for p, q in new[side].items()}
            if s >= until:
                thin, new[side] = None, {}
                for i in range(9):
                    new[side][best[side] - i if side == "b" else best[side] + i] = size()
        book = new
        if traded:
            up = sweep > 0 if sweep else (ice[0] == "a" if ice else rnd.random() < 0.5 + drift)
            ltp = (best["a"] if up else best["b"]) * tick
            volume += traded
        top = {"b": sorted(book["b"].items(), reverse=True), "a": sorted(book["a"].items())}
        row = [t0 + s + 1, sym, f"{ltp:.10g}", volume, sum(q for _, q in top["b"]), sum(q for _, q in top["a"])]
        for side in "ba":
            for p, q in top[side][:5]:
                row += [f"{p * tick:.10g}", q, max(1, round(q / (usual / 4) * rnd.uniform(0.7, 1.3)))]
        rows.append(row)
    return rows[:-1], ltp                                            # the last one would be stamped 16:00:00


HEADER = ["ts", "symbol", "ltp", "volume", "tbq", "tsq"] + [f"{s}{k}{i}" for s in "ba" for i in range(1, 6) for k in "pqo"]


def make(days=4, last=None, seed=7):
    """Write the demo tapes; returns the files."""
    out = []
    for sym, (price, *_) in NAMES.items():
        rnd = random.Random(f"{seed}-{sym}")
        for day in weekdays(days, last or date(2025, 4, 4)):
            rows, price = make_day(sym, day, price * (1 + rnd.gauss(0, 0.002)), rnd)
            path = os.path.join(T.folder("DEMO", day.isoformat()), sym + ".csv")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                f.write(",".join(HEADER) + "\n")
                f.writelines(",".join(map(str, r)) + "\n" for r in rows)
            out.append(path)
    return out

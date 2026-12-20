"""What the page draws around a tape: who starts ahead from earlier days, volume at price, the recorded book over price and time, and the strategic map.
Display only. The carry-over is a game rule, not a trading signal: nobody has tested it on these markets."""
import math
import statistics
from collections import defaultdict
from datetime import date

from . import tapes as T

WEIGHTS = {"move": 0.4, "close": 0.3, "book": 0.2, "flow": 0.1}
CARRY_CAP, HALF_LIFE_MIN, MAX_N = 0.65, 60, 5
WALL_X, WALL_HOLD_S, WALL_VALUE = 8.0, 10, 25_000                  # a wall: 8x the usual level size, held 10 s; for shares also at least this many dollars


def clip(x, a=-1.0, b=1.0):
    return max(a, min(b, x))


def sessions(key, upto, n, include=False):
    """The last n recorded days before `upto` (or up to and including it), oldest first."""
    use = [d for d in T.days(key) if (d <= upto if include else d < upto)][:n]
    return [s for s in (T.summary(key, d) for d in reversed(use)) if s]


# ------------------------------------------------------------------ carry-over
def day_score(s, prev, atr, usual_volume):
    """One day from -1 (sellers) to +1 (buyers): its move, where it closed in its range, the resting book and the order flow."""
    parts = {"move": clip((s["close"] - prev["close"]) / atr) if atr else 0.0, "close": 2 * (s["close"] - s["low"]) / (s["high"] - s["low"]) - 1 if s["high"] > s["low"] else 0.0}
    if s["book"] is not None:
        parts["book"] = clip(2 * (2 * s["book"] - 1))
    if s["flow"] is not None:
        parts["flow"] = clip(5 * s["flow"])
    score = sum(WEIGHTS[k] * v for k, v in parts.items()) / sum(WEIGHTS[k] for k in parts)
    return clip(score * (clip(s["volume"] / usual_volume, 0.7, 1.3) if usual_volume and s["volume"] else 1.0)), parts


def carry(key, day, n=2):
    """Who starts `day` ahead, from the n recorded days before it."""
    n = int(clip(n or 2, 1, MAX_N))
    hist = sessions(key, day, 21)
    if len(hist) < n + 1:
        return {"error": f"No carry-over: it needs {n + 1} earlier days of tape for this instrument ({len(hist)} found)."}
    ranges = [max(b["high"] - b["low"], abs(b["high"] - a["close"]), abs(b["low"] - a["close"])) for a, b in zip(hist, hist[1:])]
    atr, usual = statistics.mean(ranges[-14:]), statistics.median([s["volume"] for s in hist])
    used = []
    for prev, s in list(zip(hist, hist[1:]))[-n:]:
        score, _ = day_score(s, prev, atr, usual)
        used.append({"day": s["day"], "change_pct": round(100 * (s["close"] / prev["close"] - 1), 2), "score": score, "book": s["book"]})
    signs = [(u["change_pct"] > 0) - (u["change_pct"] < 0) for u in used]
    streak = len(set(signs)) == 1 and signs[0] != 0
    value = clip(statistics.mean(u["score"] for u in used) * (1.0 if streak else 0.5))
    share = 0.5 + (CARRY_CAP - 0.5) * value
    side = "buyers" if share >= 0.51 else "sellers" if share <= 0.49 else None
    if streak:
        words = [f"{n} {'green' if signs[-1] > 0 else 'red'} day{'s' if n > 1 else ''}"]
        if side and (signs[-1] > 0) != (side == "buyers"):
            words.append(f"but the closes and the book favoured {side}")
    else:
        words = ["mixed days (" + ", ".join(f"{u['change_pct']:+.2f}%".replace("-", "−") for u in used) + ")"]
    books = [u["book"] for u in used if u["book"] is not None]
    if books:
        b = statistics.mean(books)
        words.append(f"book {round(100 * max(b, 1 - b))}% {'bids' if b >= 0.5 else 'asks'}")
    head = (f"{side.title()} carry in" if side else "No side carries in") + f" ({n}D lookback)"
    return {"key": key, "day": day, "n": n, "buyers_share": round(share, 4), "side": side, "banner": f"{head}: {', '.join(words)} · game rule, untested", "note": "", "half_life_min": HALF_LIFE_MIN}


def strip(key, day, n=5):
    """The last n recorded days up to `day`: who won and by how much."""
    hist = sessions(key, day, n + 1, include=True)
    out = []
    for prev, s in zip(hist, hist[1:]):
        pct = 100 * (s["close"] / prev["close"] - 1)
        out.append({"day": s["day"], "change_pct": round(pct, 2), "close": s["close"], "winner": "buyers" if pct > 0 else "sellers" if pct < 0 else None, "depth": True})
    return {"days": out, "note": ""}


# ------------------------------------------------------------------ volume at price
def _step(price):
    raw = max(0.01, price * 0.001)
    base = 10 ** math.floor(math.log10(raw))
    return round(next(m * base for m in (1, 2, 2.5, 5, 10) if m * base >= raw), 4)


def profile(bars):
    """Volume at price from minute bars (each bar's volume spread evenly over its range): bins, the most traded price and the 70% value area."""
    bars = [b for b in bars if b[5]]
    if not bars:
        return None
    step = _step(bars[-1][4])
    got = defaultdict(float)
    for b in bars:
        a, z = int(b[3] / step), int(b[2] / step)
        for k in range(a, z + 1):
            got[k] += b[5] / (z - a + 1)
    keys = list(range(min(got), max(got) + 1))
    vol = [got.get(k, 0.0) for k in keys]
    lo = hi = poc = max(range(len(vol)), key=vol.__getitem__)
    inside, total = vol[poc], sum(vol)
    while inside < 0.7 * total and (lo > 0 or hi < len(vol) - 1):
        below, above = vol[lo - 1] if lo else -1, vol[hi + 1] if hi < len(vol) - 1 else -1
        if above >= below:
            hi += 1
            inside += vol[hi]
        else:
            lo -= 1
            inside += vol[lo]
    at = lambda i: round((keys[i] + 0.5) * step, 4)
    return {"step": step, "bins": [[at(i), round(v)] for i, v in enumerate(vol)], "poc": at(poc), "val": round(keys[lo] * step, 4), "vah": round((keys[hi] + 1) * step, 4), "volume": round(total)}


def profiles(key, day):
    hist = sessions(key, day, 5, include=True)
    if not hist or hist[-1]["day"] != day:
        return {"error": "no tape for this instrument on that day"}
    one, five = profile(hist[-1]["bars"]), profile([b for s in hist for b in s["bars"]])
    tag = {"source": "1-minute"}
    return {"day": day, "session": one and {**one, **tag}, "five": five and {**five, **tag, "days": [s["day"] for s in hist]}}


# ------------------------------------------------------------------ the recorded book over price and time
def walls(snaps, shares):
    """Sizes at one price at least WALL_X the usual level size that stay WALL_HOLD_S seconds. Reported once per price."""
    out, since, said, typical = [], {}, set(), 0
    for i, s in enumerate(snaps):
        if i % 30 == 0 and i:
            recent = [q for x in snaps[max(0, i - 120):i] for side in ("bids", "asks") for _, q, _ in x[side]]
            typical = statistics.median(recent) if recent else 0
        if i < 60 or not typical:
            continue
        for side in ("bids", "asks"):
            seen = set()
            for p, q, _ in s[side]:
                if q < WALL_X * typical or (shares and q * p < WALL_VALUE):
                    continue
                seen.add((side, p))
                t0 = since.setdefault((side, p), s["ts"])
                if (side, p) not in said and s["ts"] - t0 >= WALL_HOLD_S:
                    said.add((side, p))
                    out.append({"ts": t0, "side": side[:-1], "price": p, "size": q, "x": round(q / typical, 1)})
            for k in [k for k in since if k[0] == side and k not in seen]:
                del since[k]
    return out


def depthview(key, day, cols=150, rows=60):
    """Heat map of resting size (price × time), the buyers' share of resting size through the day, and where walls appeared or were pulled."""
    every = T.snapshots(key, day)
    if not every:
        return {"error": "no tape for this instrument on that day"}
    snaps = [s for s in every if T.in_session(key, T.clock(s["ts"])[:5])]
    snaps = snaps if len(snaps) >= 60 else every
    if len(snaps) < 60:
        return {"error": "too little of that day was recorded to draw"}
    t0, t1 = snaps[0]["ts"], snaps[-1]["ts"]
    width = max(15, math.ceil((t1 - t0 + 1) / cols))
    n = (t1 - t0) // width + 1
    prices = [s["ltp"] for s in snaps]
    pad = max((max(prices) - min(prices)) * 0.08, prices[-1] * 0.0005)
    lo, hi = min(prices) - pad, max(prices) + pad
    step = (hi - lo) / rows
    sums, count, last, share = defaultdict(float), defaultdict(int), [None] * n, [[] for _ in range(n)]
    for s in snaps:
        c = (s["ts"] - t0) // width
        count[c] += 1
        last[c] = s["ltp"]
        if s["tbq"] + s["tsq"]:
            share[c].append(s["tbq"] / (s["tbq"] + s["tsq"]))
        for side, name in ((0, "bids"), (1, "asks")):
            for p, q, _ in s[name]:
                if lo <= p < hi:
                    sums[(c, int((p - lo) / step), side)] += q
    mean = {k: v / count[k[0]] for k, v in sums.items()}
    ranked = sorted(mean.values())
    top = ranked[int(0.97 * (len(ranked) - 1))] if ranked else 1
    cells = [[c, r, side, max(1, min(9, round(9 * math.sqrt(v / top))))] for (c, r, side), v in sorted(mean.items()) if v >= 0.004 * top]
    inside = lambda e: lo <= e["price"] < hi and t0 <= e["ts"] <= t1
    s = T.summary(key, day)
    big = sorted(filter(inside, walls(snaps, not key.startswith("CME:"))), key=lambda w: -w["size"])[:25]
    pulls = sorted((e for e in s["events"] if e["type"] == "pull" and inside(e)), key=lambda e: -(e.get("size") or 0))[:25]
    return {"key": key, "day": day, "recorded": T.cover(s), "from": t0, "width_s": width, "cols": n, "rows": rows, "low": round(lo, 4), "step": step, "cells": cells, "ltp": last,
            "book": [round(statistics.mean(x), 4) if x else None for x in share], "walls": big, "pulls": [{k: e.get(k) for k in ("ts", "price", "side", "size")} for e in pulls]}


# ------------------------------------------------------------------ the strategic map: slow reference points, from the days before the one replayed
SPAN, SWING, HVN_N, BEYOND = 0.05, 3, 6, 0.001


def level(price, source, label, weight, **extra):
    return {"p": round(float(price), 4), "source": source, "label": label, "w": round(float(weight), 2), **extra}


def round_step(price, frac=0.005):
    raw = price * frac
    p = 10 ** math.floor(math.log10(raw))
    return min((p, 2 * p, 5 * p, 10 * p), key=lambda s: abs(s - raw))


def volume_nodes(bars, price, width=0.001, n=HVN_N):
    """[(price, share of volume)] of the busiest price bands that are local peaks."""
    step, vol = price * width, defaultdict(float)
    for _, _, h, l, c, v in bars:
        vol[round((h + l + c) / 3 / step)] += v
    total = sum(vol.values())
    if not total:
        return []
    peaks = [(k, v) for k, v in vol.items() if v >= vol.get(k - 1, 0) and v >= vol.get(k + 1, 0)]
    return [(k * step, v / total) for k, v in sorted(peaks, key=lambda x: -x[1])[:n]]


def strategic_map(key, day):
    """Levels known before `day` began: earlier highs, lows and closes, swing points, busy prices, round numbers and ESTIMATED stops (no data shows real stops)."""
    today = T.summary(key, day)
    if not today:
        return {"error": "no tape for this instrument on that day"}
    prior = sessions(key, day, 60)
    price = prior[-1]["close"] if prior else today["bars"][0][1]
    out = []
    if prior:
        last = prior[-1]
        out += [level(last["high"], "day", "prior-day high", 6), level(last["low"], "day", "prior-day low", 6), level(last["close"], "day", "previous close", 5)]
        week = lambda d: date.fromisoformat(d).isocalendar()[:2]
        for name, weight, same in (("week", 6.5, week), ("month", 7, lambda d: d[:7])):
            before = [s for s in prior if same(s["day"]) < same(day)]
            rows = [s for s in before if same(s["day"]) == same(before[-1]["day"])]
            if rows:
                out += [level(max(s["high"] for s in rows), "day", f"prior-{name} high", weight), level(min(s["low"] for s in rows), "day", f"prior-{name} low", weight)]
        for i in range(SWING, len(prior) - SWING):
            around = prior[i - SWING:i] + prior[i + 1:i + SWING + 1]
            for name, field, side, beats in (("high", "high", 1, lambda a, b: a > b), ("low", "low", -1, lambda a, b: a < b)):
                p = prior[i][field]
                if all(beats(p, s[field]) for s in around):
                    out += [level(p, "swing", f"swing {name} {prior[i]['day'][5:]}", 5), level(p * (1 + side * BEYOND), "stops", f"estimated stops beyond a swing {name}", 3, estimated=True)]
    nodes = volume_nodes([b for s in prior[-30:] for b in s["bars"]], price)
    top = max((s for _, s in nodes), default=0)
    out += [level(p, "hvn", f"volume node ({100 * share:.0f}% of earlier volume)", 3 + 5 * share / top) for p, share in nodes]
    step = round_step(price)
    for k in range(math.ceil(price * (1 - SPAN) / step), math.floor(price * (1 + SPAN) / step) + 1):
        r = k * step
        out += [level(r, "round", f"round {r:g}", 2.5 if k % 2 == 0 else 1.8), level(r * (1 + (BEYOND if r > price else -BEYOND)), "stops", "estimated stops beyond a round number", 1.5, estimated=True)]
    return {"name": T.split(key)[1], "kind": "stock", "as_of": f"{day}, before the session", "day": day, "price": price, "span": SPAN, "basis": 0.0, "has_options": False, "expiry": None,
            "options": f"{len(prior)} earlier recorded day{'' if len(prior) == 1 else 's'} used", "volume_from": "the instrument itself", "levels": sorted((x for x in out if abs(x["p"] / price - 1) <= SPAN), key=lambda x: x["p"])}

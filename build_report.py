#!/usr/bin/env python3
"""build_report.py - writes NQ_Burst_Study.pdf from results/*.csv (run study.py first). Price study only, no costs.
   PNG_DIR=<dir> python3 build_report.py   # also save each page as a PNG"""
import os, textwrap
import numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.colors import LinearSegmentedColormap
from study import W0, K0, Q0, M0

HERE = os.path.dirname(os.path.abspath(__file__)); R = os.path.join(HERE, "results/")
BLUE, ORANGE, AQUA, INK, INK2, GRID = "#2a78d6", "#eb6834", "#1baf7a", "#0b0b0b", "#52514e", "#e1e0d9"
SEQ = LinearSegmentedColormap.from_list("s", ["#f4f8fd", BLUE])
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#c3c2b7",
                     "xtick.color": INK2, "ytick.color": INK2, "axes.labelcolor": INK2, "axes.titlesize": 10,
                     "axes.titleweight": "bold", "axes.titlelocation": "left"})
days, cu, qu, gr = (pd.read_csv(R + f + ".csv") for f in ("days", "catchup", "quiet", "grid"))
full = set(days.day[days.hours > 6]); FULL = lambda d: d[d.day.isin(full)]


def pool(d, by):
    g = d.groupby(by)[["n", "s", "s2"]].sum(); g["bps"] = g.s / g.n
    g["t"] = g.bps / np.sqrt((g.s2 / g.n - g.bps**2) / (g.n - 1)); return g


C = pool(FULL(cu), ["symbol", "dir", "lag_ms"]); both = pool(FULL(cu), ["symbol", "lag_ms"])
def reach(sym, frac):
    y = both.bps[sym]; y = y / y.iloc[-1]; i = int(np.argmax(y.to_numpy() >= frac)); x = y.index.to_numpy(float)
    return x[i] if i == 0 else np.interp(frac, y.iloc[[i - 1, i]], x[[i - 1, i]])

pages = []
def page(title):
    f = plt.figure(figsize=(8.5, 11)); f.text(.08, .945, title, size=16, weight="bold", color="#1c5cab"); pages.append(f); return f
def para(f, y, text, size=10, **k):
    for p in text.split("\n"):
        w = textwrap.wrap(p, int(96 * 10 / size), subsequent_indent="   " if p.startswith("•") else "") or [""]
        f.text(.08, y, "\n".join(w), size=size, va="top", color=INK, linespacing=1.4, **k); y -= .0198 * size / 10 * len(w) + .007
    return y
def table(f, rect, cols, rows):
    ax = f.add_axes(rect); ax.axis("off"); t = ax.table(rows, colLabels=cols, loc="upper center", cellLoc="center")
    t.auto_set_font_size(False); t.set_fontsize(8.5); t.scale(1, 1.45)
    for (r, _), c in t.get_celld().items():
        c.set_edgecolor(GRID)
        if r == 0: c.set_facecolor("#dce8f7"); c.set_text_props(weight="bold")

u, d = C.bps["TQQQ"][1], C.bps["TQQQ"][-1]; nu, nd = C.n["TQQQ"][1][0], C.n["TQQQ"][-1][0]
f = page("NQ futures → Nasdaq ETFs: burst lead-lag study")
y = para(f, .925, "FIN 556. Data: 12-14 Feb 2025 (full sessions) and 3 Feb 2025 (09:30-10:30 ET only).", 9)
y = para(f, y - .012, "Summary", 13, weight="bold")
y = para(f, y, f"""• NQ moves first. When a burst is detected, TQQQ has moved only {u[0]:+.2f} bps (up bursts) and {d[0]:+.2f} bps (down bursts).
• The ETFs then follow within milliseconds. TQQQ has moved {u[5]:.1f} / {d[5]:.1f} bps after 5 ms, {u[10]:.1f} / {d[10]:.1f} after 10 ms and {u[100]:.1f} / {d[100]:.1f} after 100 ms (up / down).
• TQQQ covers half of its 250 ms move in about {reach('TQQQ', .5):.0f} ms and 90% in about {reach('TQQQ', .9):.0f} ms.
• Up and down bursts both work: the response has the expected sign in QQQ, TQQQ and SQQQ.
• Larger NQ moves (higher K) are followed by larger ETF moves.""")
y = para(f, y - .012, "What is measured", 13, weight="bold")
y = para(f, y, f"""• Burst: the NQ mid-price moves at least K points within W ms. Triggers in the same direction within 100 ms count as one burst, which starts at the first trigger. Main setting: W = {W0:g} ms, K = {K0:g} points.
• Response: the change in each ETF's mid-price, in basis points (bps). Plus means the direction NQ implies; SQQQ is inverse, so its sign is flipped.
• No trades are simulated. Spread, commissions and fees are not included, so these numbers are not trading profit.""")
y = para(f, y - .012, "Data", 13, weight="bold")
table(f, [.08, y - .15, .84, .15], ["Day", "Hours", "NQ change", "Up bursts", "Down bursts"],
      [[pd.to_datetime(str(r.day)).strftime("%d %b %Y"), f"{r.hours:.1f}", f"{r.nq_ret_pct:+.2f}%", int(r.up), int(r.down)] for r in days.itertuples()])
para(f, y - .165, "Pooled results use the three full days only. 3 Feb is shown separately as a check.", 9)

f = page("1. How fast the ETFs catch up")
for i, (dd, nm, n) in enumerate(((1, "Up", nu), (-1, "Down", nd))):
    ax = f.add_axes([.1, .66 - i * .3, .82, .22])
    for s, c, m in (("NQ", INK2, "s"), ("QQQ", AQUA, "^"), ("TQQQ", BLUE, "o"), ("SQQQ", ORANGE, "D")):
        z = C.bps[s][dd]; ax.plot(z.index, z, marker=m, ms=4, lw=1.8, color=c, label=s)
    ax.set_xscale("symlog", linthresh=10, linscale=1.5); tk = [0, 2, 4, 6, 8, 10, 20, 50, 100, 250]; ax.set_xticks(tk, tk); ax.minorticks_off()
    ax.set_xlim(-.3, 280); ax.set_ylim(-.3, 5.8); ax.grid(axis="y", color=GRID, lw=.6); ax.legend(frameon=False, ncol=4, loc="upper left", fontsize=8)
    ax.set_title(f"{nm} bursts (n = {n}): mean move since just before the burst"); ax.set_ylabel("bps, + = expected direction"); ax.set_xlabel("ms after burst start")
para(f, .30, """The NQ move is complete at time 0 by construction. The ETFs barely move for the first 3 ms, then reprice mostly between 4 and 10 ms. That delay is consistent with the Chicago to New Jersey travel time (about 4 ms by microwave).
QQQ ends close to the NQ move. TQQQ and SQQQ end near three times it, as their 3x leverage implies.""")

f = page("2. Effect of burst size (K) and window (W)")
for i, (dd, nm) in enumerate(((1, "Up"), (-1, "Down"))):
    g = pool(FULL(gr[(gr.symbol == "TQQQ") & (gr.dir == dd) & (gr.hold_ms == 100)]), ["W", "K"]); B, N = g.bps.unstack(), g.n.unstack()
    ax = f.add_axes([.1, .62 - i * .34, .82, .26]); ax.imshow(B, cmap=SEQ, vmin=0, vmax=10, aspect="auto")
    ax.set_xticks(range(B.shape[1]), [f"{k:g}" for k in B.columns]); ax.set_yticks(range(len(B)), [f"{w:g}" for w in B.index])
    ax.set_xlabel("K (NQ points)"); ax.set_ylabel("W (ms)"); ax.set_title(f"{nm} bursts: TQQQ move in the 100 ms after detection, bps (number of bursts)")
    for a in range(len(B)):
        for c in range(B.shape[1]): v = B.iat[a, c]; ax.text(c, a, f"{v:.1f} ({N.iat[a, c]})", ha="center", va="center", size=7.5, color="white" if v > 6.5 else INK)
para(f, .22, """Every cell is positive. The response generally grows with K. The effect of W is smaller: up to K = 2, windows of 5 ms or less give a larger response than 15-20 ms windows. The cells on the right rest on few bursts, so their exact values are uncertain.
Neighbouring cells share many of the same bursts, so they are not independent tests.""")

f = page("3. Quiet markets, and consistency by day")
Z = qu[qu.symbol == "TQQQ"].assign(set=np.where(qu[qu.symbol == "TQQQ"].day.isin(full), "Full days", "3 Feb, first hour"))
g = pool(Z, ["set", "dir", "quiet"]); ax = f.add_axes([.1, .64, .82, .24]); lab = []
for i, (s, dd) in enumerate([(s, dd) for s in ("Full days", "3 Feb, first hour") for dd in (1, -1)]):
    lab.append(f"{s}\n{'up' if dd > 0 else 'down'}")
    for j, (qq, c, l) in enumerate(((True, BLUE, "quiet before"), (False, "#b5b3a8", "busy before"))):
        r = g.loc[(s, dd, qq)]; x = i + (j - .5) * .36; ax.bar(x, r.bps, .33, color=c, label=l if i == 0 else None)
        ax.text(x, r.bps + .1, f"{r.bps:.1f}\nn={r.n:.0f}", ha="center", size=7.5)
ax.set_xticks(range(4), lab); ax.set_ylim(0, 8); ax.set_ylabel("bps"); ax.legend(frameon=False, ncol=2, loc="upper right")
ax.set_title("TQQQ move in the 100 ms after detection")
y = para(f, .575, f"""Quiet means at most {M0} updates across all symbols in the {Q0} ms before the move. The response is larger after a quiet market in all four groups. Part of this may be that the NQ moves themselves differ in size, which is not controlled for here.""")
g = pool(cu[(cu.symbol == "TQQQ") & (cu.lag_ms.isin([0, 5, 10, 100]))], ["day", "dir", "lag_ms"]); rows = []
for day in days.day:
    for dd in (1, -1):
        z = g.loc[(day, dd)]; rows.append([pd.to_datetime(str(day)).strftime("%d %b"), "up" if dd > 0 else "down", int(z.n.iloc[0])] + [f"{z.bps[L]:+.2f}" for L in (0, 5, 10, 100)] + [f"{z.t[100]:.1f}"])
para(f, y - .012, "TQQQ move since just before the burst, by day (bps)", 11, weight="bold")
table(f, [.08, y - .27, .84, .235], ["Day", "Direction", "Bursts", "0 ms", "5 ms", "10 ms", "100 ms", "t at 100 ms"], rows)
y = para(f, y - .29, "Limitations", 13, weight="bold")
para(f, y, """• Only three full days plus one hour, and NQ rose on every one of them. Falling days still need to be tested.
• W and K were chosen earlier using these same days, so this is not an out-of-sample test.
• Times compare clocks at two exchanges. A clock offset between them would shift the measured delay.""")

out = os.path.join(HERE, "NQ_Burst_Study.pdf")
with PdfPages(out) as pdf:
    for i, f in enumerate(pages):
        f.text(.92, .03, str(i + 1), size=8, color=INK2); pdf.savefig(f)
        if os.environ.get("PNG_DIR"): f.savefig(os.path.join(os.environ["PNG_DIR"], f"p{i+1}.png"), dpi=75)
print("report ->", out)
import worklog; worklog.note()

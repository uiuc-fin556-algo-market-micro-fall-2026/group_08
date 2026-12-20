#!/usr/bin/env python3
"""build_report.py - builds the final report (PDF, FINAL_REPORT.md and FINAL_REPORT.tex) and every figure in figures/ from the burst results.

  pip install matplotlib pandas numpy pillow reportlab pyarrow
  python iceberg_orders/iceberg_test.py      (only needed once; reads the local tick files and saves totals)
  python report/build_report.py

Reads   box_results/<day>/bursts_<day>.csv and reactions_<day>.csv   (every day folder found is used)
        iceberg_orders/iceberg_results/*.csv, figures/viz_3_ladder.png, figures/viz_4_animation.gif, figures/position_of_first_reaction.gif
        sector_analysis_volatile_days/output/tables/*.csv   (summary tables of the sector analysis, Section 7; written by sector_deepdive.py)
        burst_study/WORK_LOG.txt (burst-count check only), burst_study/burst_events.py (code listing in the appendix)
Writes  figures/*.png, the PDF, FINAL_REPORT.md and FINAL_REPORT.tex, all in report/.
New days are picked up by themselves: add the folder and run the script again.
Numbers in the text are computed below, or quoted from WORK_LOG.txt / README / logs (marked SOURCE in the code).
Event dates and times come from the public sources listed in the report. No raw ticks are read and no data rows are printed.
"""
import datetime as dt, glob, io, math, os, re, sys
import numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import FancyBboxPatch, Rectangle
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, Frame, Image as RLImage, KeepTogether, PageBreak, PageTemplate,
                                Paragraph, Preformatted, Spacer, Table, TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); CODE, ICE_DIR = os.path.join(ROOT, "burst_study"), os.path.join(ROOT, "iceberg_orders", "iceberg_results")
RES, FIG = os.path.join(ROOT, "box_results"), os.path.join(HERE, "figures")
PDF = os.path.join(HERE, "fin556_fall2026_grp08_final_report.pdf")
os.makedirs(FIG, exist_ok=True)

# ------------------------------------------------------------------ settings (same values as box_pipeline.py)
TEAM = ["Dishant Sarvaiya", "Siddharth Verma", "Pradeep Gandhe"]   # names on the cover page
PROFESSOR = "David Lariviere"                    # SOURCE: courses.illinois.edu, FIN 556, Fall 2026 (Lariviere, D)
START, END = dt.date(2025, 2, 3), dt.date(2025, 4, 30)
HOLIDAYS = {"20250217": "Presidents' Day", "20250418": "Good Friday"}
WHY_MISSING = {                                  # SOURCE: WORK_LOG.txt section 2; run_parallel.py for 4 Apr
    "20250404": "The raw CME recording ends at about 06:10 ET, more than three hours before the market opens. Parsing the file again would produce the same partial data.",
    "20250408": "The raw CME folders for these days are empty, so there is no recording to parse.", "20250409": "The raw CME folders for these days are empty, so there is no recording to parse."}
PILOT = ["20250303", "20250304", "20250305", "20250306", "20250307"]
EXAMPLE = ("20250303", 68)                       # the burst shown in viz_4_animation.gif (matched by its delays)
W_MS, K_PTS, GAP_MS, Q_MS, Q_MAX = 5, 2.5, 100, 20, 10
LAGS = [0, 1, 2, 3, 4, 5, 6, 8, 10, 15, 20, 30, 50, 100, 250]
WIN = ["-100to0", "0to5", "5to10", "10to50", "50to100"]
ACT = list(range(-20, 40))
CUT = 100                                        # a symbol "reacts" if its first move comes within CUT ms
SYM = ["QQQ", "TQQQ", "SQQQ", "NVDA", "NVDL", "TSLA", "TSLL"]
WARN = []
EVENTS = [("20250207", "10:00", "Michigan consumer sentiment, preliminary"), ("20250221", "10:00", "Michigan consumer sentiment, final"), ("20250303", "10:00", "ISM manufacturing PMI"),
          ("20250305", "10:00", "ISM services PMI"), ("20250319", "14:00", "FOMC rate decision"), ("20250407", "10:11", "False report of a 90-day tariff pause"),
          ("20250410", "13:02", "30-year Treasury bond auction result"), ("20250416", "13:30", "Speech by Federal Reserve Chair Powell")]
TUNED = ["20250203", "20250212", "20250213", "20250214"]                        # days on which W and K were chosen


def claim(ok, text):
    """The wording of the report relies on this fact. If new data break it, say so instead of printing a wrong sentence."""
    if not ok: WARN.append(text)


# ------------------------------------------------------------------ load
def find_days():
    out = {}
    for b in glob.glob(os.path.join(RES, "**", "bursts_*.csv"), recursive=True):
        m = re.fullmatch(r"bursts_(\d{8})\.csv", os.path.basename(b))
        r = b.replace("bursts_", "reactions_") if m else ""
        if m and os.path.getsize(b) and os.path.exists(r) and os.path.getsize(r): out[m[1]] = (b, r)
    return dict(sorted(out.items()))


FILES = find_days()
if not FILES: sys.exit(f"no bursts_<day>.csv / reactions_<day>.csv pairs found in {RES}")
DAYS = list(FILES)
D8 = lambda d: dt.datetime.strptime(d, "%Y%m%d").date()
nice = lambda d: f"{D8(d):%b} {D8(d).day}"
CAL = [d.strftime("%Y%m%d") for d in (START + dt.timedelta(i) for i in range((END - START).days + 1))
       if d.weekday() < 5 and d.strftime("%Y%m%d") not in HOLIDAYS]
MISSING = [d for d in CAL if d not in FILES]
print(f"{len(DAYS)} of {len(CAL)} trading days present; missing: {' '.join(MISSING) or 'none'}")

cols = (["set", "burst_id", "dir", "venue", "symbol", "price_before", "first_move_ms"] + [f"move_{k}ms" for k in LAGS]
        + [f"{s}vol_{w}" for s in ("buy", "sell") for w in WIN] + [f"act_{k}" for k in ACT])
B, R = [], []
for d, (fb, fr) in FILES.items():
    B.append(pd.read_csv(fb).assign(day=d))
    R.append(pd.read_csv(fr, usecols=cols).assign(day=d))
B, R = pd.concat(B, ignore_index=True), pd.concat(R, ignore_index=True)
R["sg"] = R.dir * np.where(R.symbol == "SQQQ", -1, 1)                       # + = the direction NQ implies
bps = pd.DataFrame({f"b{k}": 1e4 * R[f"move_{k}ms"] / R.price_before * R.sg for k in LAGS})
R = pd.concat([R, bps], axis=1)
BC = [f"b{k}" for k in LAGS]
F = B[B.set == "fixed"].copy(); F["size"] = F.nq_move_0ms.abs()
V = B[B.set == "vol"]
RF, RR = R[R.set == "fixed"], R[R.set == "random"]
NAS, IEX = RF[RF.venue == "XNAS"], RF[RF.venue == "IEXG"]


# ------------------------------------------------------------------ numbers.  "day-equal" = compute per day, then average the days
def day_equal(x, col, how="mean"):
    """per symbol: one number per day, then the mean (or median) over days"""
    g = x.groupby(["symbol", "day"])[col]
    return getattr(getattr(g, how)().groupby("symbol"), how)().reindex(SYM)


def grid(x):
    """{day: 7 symbols x (position 1..7, none)} as shares of events. Ties share the better position."""
    out = {}
    for d, g in x.groupby("day"):
        X = g.pivot(index="burst_id", columns="symbol", values="first_move_ms").reindex(columns=SYM)
        P = X.where(X <= CUT).rank(axis=1, method="min")
        out[d] = np.c_[np.array([[(P[s] == k).mean() for k in range(1, 8)] for s in SYM]), P.isna().mean().to_numpy()]
    return out


def entropy(H):
    """mean over symbols of the entropy (bits) of the position, given that the symbol reacted"""
    t = H[:, :7].sum(1, keepdims=True); p = np.divide(H[:, :7], t, out=np.zeros_like(H[:, :7]), where=t > 0)
    e = -np.where(p > 0, p * np.log2(np.where(p > 0, p, 1)), 0).sum(1)
    return float(e[t[:, 0] > 0].mean())


def half_time(x, sym):
    """ms until each burst's symbol has made half of its 250 ms move (bursts whose 250 ms move has the expected sign)"""
    M = x.loc[x.symbol == sym, BC].to_numpy(); M = M[M[:, -1] > 1e-9]
    if not len(M): return np.array([])
    f = M / M[:, -1:]; i = (f >= .5).argmax(1); r = np.arange(len(M)); L = np.array(LAGS, float); j = np.maximum(i - 1, 0)
    a, b = f[r, j], f[r, i]
    return np.where(i == 0, 0, L[j] + (.5 - a) / np.where(b == a, 1, b - a) * (L[i] - L[j]))


per_day = F.groupby("day").size().reindex(DAYS)
N, N_UP, N_DN = len(F), int((F.dir > 0).sum()), int((F.dir < 0).sum())
med_day = per_day.median(); top = per_day.nlargest(3); lo_day, hi_day = per_day.idxmin(), per_day.idxmax()
vol_day, kvol = V.groupby("day").size(), V.groupby("day").K_points.first()
G = {k: grid(v) for k, v in dict(nas=NAS, iex=IEX, rnd=RR[RR.venue == "XNAS"]).items()}
H = {k: np.mean(list(g.values()), axis=0) for k, g in G.items()}
ENT = {k: entropy(h) for k, h in H.items()}
ent_day = pd.Series({d: entropy(h) for d, h in G["nas"].items()})
first_med = {k: day_equal(x, "first_move_ms", "median") for k, x in dict(nas=NAS, iex=IEX, rnd=RR[RR.venue == "XNAS"]).items()}
first_day = NAS.groupby(["day", "symbol"]).first_move_ms.median().unstack()[SYM]
react = {k: pd.Series(1 - h[:, 7], SYM) for k, h in H.items()}
curve = RF[RF.venue != "IEXG"].groupby(["symbol", "day"])[BC].mean().groupby("symbol").mean(); curve.columns = LAGS
curve_rnd = RR[RR.venue == "XNAS"].groupby(["symbol", "day"])[BC].mean().groupby("symbol").mean(); curve_rnd.columns = LAGS


def reach(s, frac):
    y = (curve.loc[s] / curve.loc[s, 250]).to_numpy(); i = int((y >= frac).argmax())
    return float(LAGS[0] if i == 0 else np.interp(frac, y[[i - 1, i]], [LAGS[i - 1], LAGS[i]]))


hour = F.time_et.str[:2].astype(int) * 60 + F.time_et.str[3:5].astype(int)
F["bin"] = (hour - 570) // 30
tod = 100 * pd.crosstab(F.day, F.bin, normalize="index").reindex(columns=range(13), fill_value=0).mean()
same = RF[RF.venue != "XCME"].pivot(index=["day", "burst_id", "symbol"], columns="venue", values="first_move_ms").dropna()
lag_iex = (same.IEXG - same.XNAS).rename("lag").reset_index()
iex_gap = lag_iex.groupby(["symbol", "day"]).lag.median().groupby("symbol").median().reindex(SYM)
nas_first = (lag_iex.assign(f=lag_iex.lag > 0)).groupby(["symbol", "day"]).f.mean().groupby("symbol").mean().reindex(SYM)
iex_cov = IEX.assign(ok=IEX.price_before.notna()).groupby(["symbol", "day"]).ok.mean().groupby("symbol").mean().reindex(SYM)
imb = {}
for w in WIN:
    z = NAS.assign(i=(NAS[f"buyvol_{w}"] - NAS[f"sellvol_{w}"]) * NAS.sg, t=NAS[f"buyvol_{w}"] + NAS[f"sellvol_{w}"])
    z = z.groupby(["symbol", "day"])[["i", "t"]].sum(); imb[w] = 100 * (z.i / z.t).groupby("symbol").mean().reindex(SYM)
imb = pd.DataFrame(imb)
tq = NAS[NAS.symbol == "TQQQ"].merge(F[["day", "burst_id", "quiet", "size"]], on=["day", "burst_id"])
tq_quiet = tq.groupby(["quiet", "day"]).b100.mean().groupby("quiet").mean()
big = pd.cut(tq["size"], [0, 4, 6, 1e9], right=False, labels=["2.5 to 4", "4 to 6", "6 or more"])
tq_size = tq.groupby(big, observed=True).b100.agg(["mean", "size"])
kept = (np.sign(F.nq_move_100ms) == F.dir).groupby(F.day).mean().mean()
early = (NAS.first_move_ms < 4).groupby([NAS.symbol, NAS.day]).mean().groupby("symbol").mean().reindex(SYM)
half = {s: pd.Series({d: np.median(h) for d, g in NAS[NAS.symbol == s].groupby("day") if len(h := half_time(g, s))}) for s in SYM}
half_med = pd.Series({s: h.median() for s, h in half.items()})

PIL_DAYS = [d for d in PILOT if d in FILES]
pil = NAS[NAS.day.isin(PIL_DAYS)]
pil_first = day_equal(pil, "first_move_ms", "median"); pil_grid = np.mean([G["nas"][d] for d in PIL_DAYS], axis=0)
pil_tq = pil[pil.symbol == "TQQQ"].groupby("day").b100.mean().mean()

# news, pauses, robustness
F["minute"] = F.time_et.str[:5]; by_min = F.groupby(["day", "minute"]).size()
MINS = [f"{m // 60:02d}:{m % 60:02d}" for m in range(570, 960)]
min_share = 100 * by_min.unstack(fill_value=0).reindex(columns=MINS, fill_value=0).div(per_day, axis=0).mean()
ev_rows = []
for d, m, what in EVENTS:
    if d not in FILES: continue
    g = F[(F.day == d) & (F.minute == m)]; b = g.loc[g["size"].idxmax()]; ev_rows.append((d, m, what, len(g), per_day[d] / 390, b["size"] * b.dir))
F = F.sort_values(["day", "start"]); F["since"] = F.groupby("day").start.diff() / 1e9
nqa = RF[RF.symbol == "NQ"].set_index(["day", "burst_id"])[[f"act_{k}" for k in range(-20, 0)]].sum(axis=1).rename("nq_pre"); F = F.merge(nqa, left_on=["day", "burst_id"], right_index=True, how="left")
stop = F[F.since.between(4.99, 5.03) & (F.nq_pre == 0)].sort_values("size", ascending=False).merge(NAS[NAS.symbol == "TQQQ"][["day", "burst_id", "b100"]], on=["day", "burst_id"])
stop["nq100"] = 1e4 * stop.nq_move_100ms * stop.dir / stop.nq_before
top4 = F.nlargest(4, "size"); n_top_stop = int((top4.since.between(4.99, 5.03) & (top4.nq_pre == 0)).sum()); feb7 = F[(F.day == "20250207") & F.time_et.str.startswith("10:00:05.00")]
big10 = F[F["size"] >= 10]


def boot(v, reps=10000):
    """mean over days with a 95% interval from resampling whole days"""
    v = np.asarray(v, float); w = np.random.default_rng(556).integers(0, len(v), (reps, len(v))); return v.mean(), *np.percentile(v[w].mean(1), [2.5, 97.5])


ICE = None
if os.path.exists(os.path.join(ICE_DIR, "near_bursts.csv")):
    rd = lambda f, **k: pd.read_csv(os.path.join(ICE_DIR, f), **k)
    ICE = dict(h=rd("headline.csv", index_col=0).value, t=rd("fill_types.csv", index_col=0), d=rd("by_day.csv", dtype={"day": str}), n=rd("near_bursts.csv").set_index(["window", "set"]), e=rd("hidden_etf.csv", dtype={"day": str}))
    hid = ICE["e"].groupby(["symbol", "when"])[["vol", "hidden"]].sum(); hid = (100 * hid.hidden / hid.vol).unstack()
    claim(ICE["t"].still_best["more than shown"] > .5 and ICE["t"].still_best["exactly what was shown"] < .05, "over-fills leave the price level standing")
    claim(ICE["n"].loc[("first 100 ms", "fixed"), "vs_lo"] > 1 and ICE["n"].loc[("5 s before", "fixed"), "vs_lo"] > 1, "iceberg-like fills are more common around bursts")
    claim(ICE["n"].loc[("5 s before", "random"), "vs_lo"] < 1 < ICE["n"].loc[("5 s before", "random"), "vs_hi"], "random times show the usual rate")
    claim((hid.loc[["QQQ", "TQQQ"], "fixed"] < hid.loc[["QQQ", "TQQQ"], "whole day"]).all(), "hidden share of QQQ and TQQQ is lower after bursts")
else: WARN.append("iceberg_results missing: run iceberg_test.py; the iceberg section is left out")

# sanity checks, all from the result files (and the burst counts written in WORK_LOG.txt)
chk_thr, chk_sign = (F["size"] >= K_PTS - 1e-6).mean(), (np.sign(F.nq_move_0ms) == F.dir).mean()
chk_time = F.time_et.between("09:30:00", "16:00:00").mean()
feb = F[F.day.isin(["20250212", "20250213", "20250214"])]; feb_ud = (int((feb.dir > 0).sum()), int((feb.dir < 0).sum()))
h1 = F[(F.day == "20250203") & (F.time_et < "10:30:00")]; h1_ud = (int((h1.dir > 0).sum()), int((h1.dir < 0).sum()))
logged = {}
if os.path.exists(p := os.path.join(CODE, "WORK_LOG.txt")):
    for m in re.finditer(r"\] (\d{8}) OK: .*? (\d+) up / (\d+) down bursts, (\d+) quiet", open(p, encoding="utf-8").read()):
        logged[m[1]] = tuple(map(int, m.groups()[1:]))                      # the last run of a day wins
mine = {d: (int((g.dir > 0).sum()), int((g.dir < 0).sum()), int(g.quiet.sum())) for d, g in F.groupby("day")}
log_days = [d for d in DAYS if d in logged]; log_ok = sum(logged[d] == mine[d] for d in log_days)
dup = int(B.duplicated(["day", "set", "burst_id"]).sum() + R.duplicated(["day", "set", "burst_id", "venue", "symbol"]).sum())

claim(chk_thr == 1 and chk_sign == 1 and chk_time == 1 and dup == 0 and log_ok == len(log_days), "a sanity check failed")
claim(H["nas"][:, 0].argmax() == 0, "QQQ is most often first on Nasdaq")
claim(react["nas"].idxmin() == "TSLL", "TSLL reacts least often")
claim((first_med["nas"] * 5 < first_med["rnd"]).all(), "first reactions are many times faster than at random times")
claim(abs(ENT["nas"] - ENT["rnd"]) < .25, "burst and random entropy are close")
claim((nas_first > .5).all() and (iex_gap > 0).all(), "Nasdaq moves before IEX")
claim(tq_quiet[True] > tq_quiet[False], "the response is larger after a quiet market")
claim(tq_size["mean"].is_monotonic_increasing, "bigger bursts give bigger responses")
claim(set(top.index) == {"20250407", "20250410", "20250411"}, "the busiest days are Apr 7, 10 and 11")
claim((imb[["0to5", "5to10"]] > 50).all().all() and (imb["-100to0"] < 0).all(), "trades follow NQ after, not before, the burst")
claim(min_share.idxmax() == "10:00", "10:00 is the busiest minute")
claim(all(n > 4 * a for *_, n, a, _ in ev_rows), "every listed event minute is several times busier than the day's average")
claim(len(stop) >= 3 and n_top_stop == 3 and len(feb7) == 1 and (stop.b100 < stop.nq100).all(), "the largest bursts follow a 5-second silence")
claim(tod.idxmax() == 1 and tod[0] > tod[2:12].max(), "the first hour is the busiest")


# ------------------------------------------------------------------ regressions and further statistics
def wls(y, X, w, g):
    """weighted least squares with standard errors clustered by day -> b, se, R2, n"""
    y, X, w = (np.asarray(v, float) for v in (y, X, w)); A = np.linalg.inv((X * w[:, None]).T @ X); b = A @ ((X * w[:, None]).T @ y); e = y - X @ b
    c = pd.DataFrame(X * (w * e)[:, None]).groupby(np.asarray(g)).sum().to_numpy(); G_ = len(c); V_ = A @ (c.T @ c) @ A * G_ / (G_ - 1) * (len(y) - 1) / (len(y) - X.shape[1])
    return b, np.sqrt(np.diag(V_)), 1 - (w * e ** 2).sum() / (w * (y - np.average(y, weights=w)) ** 2).sum(), len(y)


nqm = RF[RF.symbol == "NQ"].set_index(["day", "burst_id"]); nqm = pd.DataFrame({f"nq{k}": 1e4 * nqm[f"move_{k}ms"] / nqm.price_before for k in LAGS}); nqm = nqm.loc[~nqm.index.duplicated()]
PX = NAS.merge(nqm, left_on=["day", "burst_id"], right_index=True); PX["w"] = 1 / PX.groupby(["day", "symbol"]).burst_id.transform("size")
PT = {}                                           # pass-through: move of the symbol at lag k on the NQ move at lag k (real signs), every day with equal weight
for s_ in SYM:
    z = PX[PX.symbol == s_]
    for k in LAGS:
        y, x = 1e4 * z[f"move_{k}ms"] / z.price_before, z[f"nq{k}"]; ok = y.notna() & x.notna(); PT[s_, k] = wls(y[ok], np.c_[np.ones(ok.sum()), x[ok]], z.w[ok], z.day[ok])
PT = pd.DataFrame({k: dict(a=v[0][0], b=v[0][1], se=v[1][1], r2=v[2], n=v[3]) for k, v in PT.items()}).T
day_m = NAS.groupby(["symbol", "day"])[BC].mean(); mv_m, mv_se = day_m.groupby("symbol").mean().reindex(SYM), day_m.groupby("symbol").sem().reindex(SYM)
ud = NAS.groupby(["symbol", "day", "dir"]).b100.mean().unstack(); ud_m = ud.groupby("symbol").mean().reindex(SYM); ud_d = (ud[1] - ud[-1]).groupby("symbol").agg(["mean", "sem"]).reindex(SYM)
DETN = ["Intercept", "Burst size at detection (bps)", "Quiet market", "Upward burst", "First 30 minutes", "10:00 minute", "Last 30 minutes", "Log of bursts on the day"]; DET = {}
for s_ in ("QQQ", "TQQQ"):
    z = NAS[NAS.symbol == s_].merge(F[["day", "burst_id", "size", "nq_before", "quiet", "minute"]], on=["day", "burst_id"]); ok = z.b100.notna(); z = z[ok]; cnt_ = z.day.map(per_day)
    X_ = np.c_[np.ones(len(z)), 1e4 * z["size"] / z.nq_before, z.quiet.astype(int), z.dir > 0, z.minute < "10:00", z.minute == "10:00", z.minute >= "15:30", np.log(cnt_)].astype(float)
    DET[s_] = wls(z.b100, X_, 1 / z.groupby("day").burst_id.transform("size"), z.day)


def order_stats(x):
    """Kendall's W (ties corrected) and mean ranks for events in which all seven symbols react within CUT ms; pairwise share 'row before column'"""
    P = x.pivot(index=["day", "burst_id"], columns="symbol", values="first_move_ms")[SYM]; P = P.where(P <= CUT); rk = P.dropna().rank(axis=1); w = {}
    for d, q in rk.groupby("day"):
        if len(q) < 10: continue
        t = q.apply(lambda v: (v.value_counts() ** 3 - v.value_counts()).sum(), axis=1).sum(); c = q.sum(); n = len(q); w[d] = 12 * ((c - c.mean()) ** 2).sum() / (n ** 2 * (343 - 7) - n * t)
    Q = P.fillna(1e9); M = pd.DataFrame(np.nan, SYM, SYM)
    for a in SYM:
        for b in SYM:
            if a != b: u, v = (Q[a] < Q[b]).groupby("day").sum(), (Q[b] < Q[a]).groupby("day").sum(); M.loc[a, b] = 100 * (u / (u + v)).mean()
    return dict(n=len(rk), W=pd.Series(w), rank=rk.groupby("day").mean().mean(), pair=M)


ORD, ORDR = order_stats(NAS), order_stats(RR[RR.venue == "XNAS"])
gap_prev = F.groupby("day").start.diff() / 1e6; gap_next = -F.groupby("day").start.diff(-1) / 1e6; iso = F[~((gap_prev < 250) | (gap_next < 250))][["day", "burst_id"]]; NI = NAS.merge(iso, on=["day", "burst_id"])
NV = R[(R.set == "vol") & (R.venue == "XNAS")]
def main_stats(x):
    """the headline measures, one value per day"""
    d = lambda s, c, f="mean": getattr(x[x.symbol == s].groupby("day")[c], f)(); P = x.pivot(index=["day", "burst_id"], columns="symbol", values="first_move_ms").reindex(columns=SYM); P = P.where(P <= CUT); k = P.rank(axis=1, method="min")
    return pd.DataFrame({"QQQ move after 100 ms (bps)": d("QQQ", "b100"), "TQQQ move after 10 ms (bps)": d("TQQQ", "b10"), "TQQQ move after 100 ms (bps)": d("TQQQ", "b100"), "QQQ median first reaction (ms)": d("QQQ", "first_move_ms", "median"),
                         "TSLL median first reaction (ms)": d("TSLL", "first_move_ms", "median"), "QQQ reacts first (% of bursts)": 100 * (k.QQQ == 1).groupby("day").mean(), "TQQQ reacts within 100 ms (%)": 100 * P.TQQQ.notna().groupby("day").mean()})
MS_, MSI, MSV = main_stats(NAS), main_stats(NI), main_stats(NV); no4, no3 = [d for d in MS_.index if d not in TUNED], [d for d in MS_.index if d not in top.index]
ms_avg = lambda x: pd.Series({c: x[c].median() if "median" in c else x[c].mean() for c in x})          # medians: middle day; everything else: mean over days
def ms_ci(v, med, reps=10000):
    v = v.dropna().to_numpy(); w = np.random.default_rng(556).integers(0, len(v), (reps, len(v))); return np.percentile(np.median(v[w], axis=1) if med else v[w].mean(1), [2.5, 97.5])
rob_dev = float((ms_avg(MS_.loc[no4]) / ms_avg(MS_) - 1).abs().max())
evm = set((d, m) for d, m, _ in EVENTS); z = NAS[NAS.symbol.isin(["QQQ", "TQQQ"]) & NAS.day.isin([e[0] for e in EVENTS])].merge(F[["day", "burst_id", "minute"]], on=["day", "burst_id"]); z["ev"] = [(a, b) in evm for a, b in zip(z.day, z.minute)]
evr = z.groupby(["symbol", "ev", "day"]).b100.mean().groupby(["symbol", "ev"]).mean()
LIGHT_MS = (lambda a, b, c, d: 2 * 6371 * math.asin(math.sqrt(math.sin(math.radians(c - a) / 2) ** 2 + math.cos(math.radians(a)) * math.cos(math.radians(c)) * math.sin(math.radians(d - b) / 2) ** 2)))(41.80, -88.24, 40.58, -74.23); LIGHT_KM = LIGHT_MS; LIGHT_MS /= 299.792458      # Aurora IL to Carteret NJ, great circle, speed of light
claim(PT.xs(100, level=1).loc["QQQ", "b"] < 1 and 2.5 < PT.loc[("TQQQ", 100), "b"] < 3 and -3 < PT.loc[("SQQQ", 100), "b"] < -2.5, "pass-through is close to but below the stated leverage")
claim((ud_d["mean"].abs() >= 2 * ud_d["sem"]).sum() <= 1 and ud_d["mean"].abs()["TQQQ"] < 2 * ud_d["sem"]["TQQQ"], "at most one significant up/down difference")
claim(all(DET[s_][0][2] / DET[s_][1][2] > 3 and DET[s_][0][5] / DET[s_][1][5] < -3 and DET[s_][0][1] / DET[s_][1][1] > 5 for s_ in DET), "size and quiet raise the response, the 10:00 minute lowers it")
claim(ORD["W"].mean() > .45 and ORD["W"].mean() > ORDR["W"].mean() + .1, "the order is moderately consistent and more so than at random times")
claim((evr.unstack()[True] < evr.unstack()[False]).all(), "the ETF response is smaller in the event minutes")
claim((ms_avg(MSI) >= ms_avg(MS_) * .95)[["QQQ move after 100 ms (bps)", "TQQQ move after 100 ms (bps)"]].all(), "isolated bursts give at least the same response")

claim(rob_dev < .05, "leaving out the tuning days changes the main numbers by less than 5%")

# ------------------------------------------------------------------ figure style
INK, INK2, GRIDC, BLUE, LIGHT, RUST, GREY = "#1a1a1a", "#4d4d4d", "#e6e6e6", "#2f4b6e", "#cfdde8", "#c0562b", "#a9a9a9"
COL = dict(zip(SYM, ["#2f4b6e", "#c0562b", "#5a9bbf", "#2e7d4f", "#d19a2a", "#7a4a8c", "#d4789c"])); COL["NQ"] = INK
have = {f.name for f in font_manager.fontManager.ttflist}; FONT = next(f for f in ("Arial", "Helvetica", "Liberation Sans", "DejaVu Sans") if f in have)
plt.rcParams.update({"font.family": FONT, "font.size": 8.5, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#555555", "axes.linewidth": .8,
                     "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "axes.titlesize": 9, "axes.titleweight": "bold", "axes.titlelocation": "left", "axes.titlecolor": INK,
                     "legend.frameon": False, "text.color": INK, "axes.axisbelow": True, "mathtext.fontset": "stix"})
MAIN = ["pipeline", "coverage", "burst_definition", "bursts_per_day", "time_of_day", "burst_size", "catch_up", "pass_through", "ladder_all_days", "hit_order", "order_by_day", "pilot_vs_all", "minutes", "apr7", "sector_order", "activity", "leadership", "icebergs"]
APPX = ["event_stream", "ladder_provided", "filmstrip_burst", "filmstrip_position"]; ORDER = MAIN + APPX
NUM = {**{k: f"{i + 1}" for i, k in enumerate(MAIN)}, **{k: f"C-{i + 1}" for i, k in enumerate(APPX)}}
fn = lambda k: f"Figure {NUM[k]}"
path = lambda k: os.path.join(FIG, f"fig{int(NUM[k]):02d}_{k}.png" if NUM[k].isdigit() else f"fig{NUM[k].replace('-', '')}_{k}.png")


def save(fig, k): fig.savefig(path(k), dpi=220, facecolor="white", bbox_inches="tight", pad_inches=.04); plt.close(fig)
def ygrid(ax): ax.grid(axis="y", color=GRIDC, lw=.7)
def datebox(x): return [X[d] for d in x]


# 1 pipeline ---------------------------------------------------------
fig, ax = plt.subplots(figsize=(6.8, 2.5)); ax.set(xlim=(-.5, 100.5), ylim=(1.5, 38.5)); ax.axis("off")
def box(x, y, w, h, head, body, fc="white"):
    ax.add_patch(Rectangle((x, y), w, h, fc=fc, ec="#555555", lw=.8)); ax.text(x + w / 2, y + h - 2.4, head, ha="center", va="center", weight="bold", fontsize=7.8); ax.text(x + w / 2, y + (h - 3.4) / 2, body, ha="center", va="center", fontsize=6.9, linespacing=1.25)
def arrow(a, b): ax.annotate("", b, a, arrowprops=dict(arrowstyle="-|>", color="#555555", lw=.8, shrinkA=0, shrinkB=0))
for y, h, t in ((26.5, "CME MDP3", "NQ futures"), (14.5, "Nasdaq ITCH", "ETFs and stocks"), (2.5, "IEX DEEP", "ETFs and stocks")): box(0, y, 18, 9.5, h, t)
for y, h, t in ((26.5, "mdp3_fast3 (C++)", "keeps ES and NQ"), (14.5, "itch_noii (C++)", "rebuilds the order book"), (2.5, "iex_parse.py", "price levels and trades")): box(23, y, 23, 9.5, h, t, fc="#eeeeee")
for y in (31.2, 19.2, 7.2): arrow((18, y), (23, y))
box(51, 12, 14, 14.5, "Parquet", "one folder\nper day,\nstored on Box"); box(70, 12, 13.5, 14.5, "Burst study", "find NQ bursts,\nmeasure the\nreactions", fc="#eeeeee"); box(88.5, 12, 11.5, 14.5, "Results", "2 CSV files\nper day")
for a, b in (((46, 31.2), (51, 22.5)), ((46, 19.2), (51, 19.2)), ((46, 7.2), (51, 16)), ((65, 19.2), (70, 19.2)), ((83.5, 19.2), (88.5, 19.2))): arrow(a, b)
for x, y, t in ((9, 37.4, "Raw captures"), (34.5, 37.4, "Parsers (pcapkit)"), (76.7, 28.2, "Event study")): ax.text(x, y, t, ha="center", fontsize=8, style="italic")
save(fig, "pipeline")

# 2 coverage calendar ------------------------------------------------
weeks = sorted({D8(d) - dt.timedelta(D8(d).weekday()) for d in CAL}); fig, ax = plt.subplots(figsize=(6.8, 1.85))
for i in range((END - START).days + 1):
    x = START + dt.timedelta(i)
    if x.weekday() > 4: continue
    k = x.strftime("%Y%m%d"); c, r = weeks.index(x - dt.timedelta(x.weekday())), x.weekday()
    fc, s = (LIGHT, "") if k in FILES else (("#ececec", "holiday") if k in HOLIDAYS else ("white", "missing"))
    ax.add_patch(Rectangle((c + .04, r + .05), .92, .9, fc=fc, ec=RUST if s == "missing" else "none", lw=1)); ax.text(c + .5, r + (.36 if s else .5), f"{x:%b} {x.day}", ha="center", va="center", fontsize=6.8)
    if s: ax.text(c + .5, r + .7, s, ha="center", va="center", fontsize=5.8, color=RUST if s == "missing" else INK2)
ax.set(xlim=(0, len(weeks)), ylim=(5, 0)); ax.set_yticks(np.arange(5) + .5, ["Mon", "Tue", "Wed", "Thu", "Fri"]); ax.set_xticks([]); ax.tick_params(length=0); ax.spines[:].set_visible(False); save(fig, "coverage")

# 3 burst definition (illustration) ----------------------------------
t = np.arange(-32, 45.01, .25); nq = np.where(t < -4, 0, np.where(t < 0, np.floor((t + 4) / 4 * 10) / 10 * 2.5, 2.5)) + np.where(t > 3, .25, 0); etf = np.where(t > 2, 2.6 * (1 - np.exp(-(t - 2) / 4)), 0)
fig, ax = plt.subplots(figsize=(6.8, 2.5)); ax.axvspan(-25, -5, color="#eeeeee", lw=0); ax.axvspan(-5, 0, color=LIGHT, lw=0)
ax.text(-15.2, 3.25, f"quiet window, Q = {Q_MS} ms\n(at most {Q_MAX} updates)", ha="center", va="center", fontsize=7.5); ax.text(-2.5, 3.25, f"W =\n{W_MS} ms", ha="center", va="center", fontsize=7.5)
ax.step(t, nq, where="post", color=INK, lw=1.7); ax.plot(t, etf, color=RUST, lw=1.7, ls="--"); ax.text(28, 2.95, "NQ mid-price", fontsize=8); ax.text(28, 2.22, "ETF, scaled to NQ", fontsize=8, color=RUST); ax.axvline(0, color=INK2, lw=.8)
ax.annotate("", (-6.3, 2.5), (-6.3, 0), arrowprops=dict(arrowstyle="<->", color=INK, lw=.9)); ax.text(-7, 1.25, f"K = {K_PTS}\npoints", ha="right", va="center", fontsize=8); ax.text(.8, -.42, "time 0: burst start (first trigger)", fontsize=7.5)
ax.set(xlim=(-32, 45), ylim=(-.6, 3.7), xlabel="Milliseconds from burst start", ylabel="Price change (NQ points)"); ygrid(ax); save(fig, "burst_definition")

# 4 bursts per day ----------------------------------------------------
X = {d: i for i, d in enumerate(CAL + [d for d in DAYS if d not in CAL])}; ticks = [d for d in X if D8(d).weekday() == 0 or d == CAL[0]]
def dateaxis(ax): ax.set_xticks([X[d] for d in ticks], [nice(d) for d in ticks], rotation=45, ha="right", fontsize=7.5); ax.set_xlim(-.8, len(X) - .2)
fig, (a, b) = plt.subplots(2, 1, figsize=(6.8, 3.9), sharex=True, gridspec_kw=dict(height_ratios=[2, 1], hspace=.28)); a.bar(datebox(DAYS), per_day, width=.72, color=BLUE, label="Bursts"); a.set_yscale("log"); a.set_ylim(10, 200000); a.axhline(med_day, color=RUST, lw=1.2, ls="--", label=f"Median day ({med_day:.0f})")
for i, d in enumerate(sorted(top.index)): a.text(X[d] + (.1 if i == 1 else .45 if i == 2 else 0), per_day[d] * 1.15, f"{per_day[d]:,}", ha="left" if i == 2 else "center", fontsize=7.2)
a.plot(datebox(MISSING), [12.5] * len(MISSING), "x", color=RUST, ms=5, label="No data"); b.plot(datebox(MISSING), [.7] * len(MISSING), "x", color=RUST, ms=5); a.set_yticks([10, 100, 1000, 10000], ["10", "100", "1,000", "10,000"]); a.minorticks_off(); a.set_ylabel("Bursts (log scale)"); ygrid(a); a.set_title(f"Number of bursts, K = {K_PTS} points"); a.legend(loc="upper left", ncol=3, fontsize=7.5)
b.plot(datebox(kvol.index), kvol, "o", ms=3.5, color=BLUE, label="Volatility-scaled K"); b.axhline(K_PTS, color=INK2, lw=.9, ls=":", label=f"Fixed K = {K_PTS}"); b.legend(loc="upper left", ncol=2, fontsize=7.5); b.set_ylim(0, kvol.max() * 1.15); b.set_ylabel("NQ points"); b.set_title("Volatility-scaled threshold"); ygrid(b); dateaxis(b); save(fig, "bursts_per_day")

# 5 time of day --------------------------------------------------------
fig, ax = plt.subplots(figsize=(6.8, 2.1)); ax.bar(range(13), tod, width=.8, color=BLUE); ax.axhline(100 / 13, color=RUST, lw=1.1, ls="--", label="Even distribution"); ax.legend(fontsize=7.5, loc="upper center")
for i in (0, 1, 12): ax.text(i, tod[i] + .5, f"{tod[i]:.0f}%", ha="center", fontsize=8)
ax.set_xticks(np.arange(14) - .5, [f"{(570 + 30 * i) // 60:02d}:{(570 + 30 * i) % 60:02d}" for i in range(14)], fontsize=7.5); ax.set(xlim=(-.6, 12.6), ylim=(0, tod.max() * 1.18), xlabel="New York time", ylabel="% of the day's bursts"); ygrid(ax); save(fig, "time_of_day")

# 6 size and triggers ---------------------------------------------------
fig, (a, b) = plt.subplots(1, 2, figsize=(6.8, 2.2), gridspec_kw=dict(wspace=.28))
def dayshare(v, edges): return 100 * pd.DataFrame({d: np.histogram(g, edges)[0] / len(g) for d, g in v.groupby(F.day)}).mean(axis=1).to_numpy()
e1 = [2.5, 2.75, 3, 3.5, 4, 5, 6, 8, 1e9]; l1 = ["2.5", "2.75", "3", "3.5", "4", "5", "6", "8+"]; e2 = [1, 2, 3, 5, 9, 17, 33, 1e9]; l2 = ["1", "2", "3\u20134", "5\u20138", "9\u201316", "17\u201332", "33+"]; s1, s2 = dayshare(F["size"], e1), dayshare(F.n_trig, e2)
for ax, s, l, ti, xl in ((a, s1, l1, "Size at detection", "NQ move in points (lower edge of bin)"), (b, s2, l2, "Number of triggers", "Triggers in the burst")):
    ax.bar(range(len(s)), s, width=.8, color=BLUE); ax.set_xticks(range(len(s)), l, fontsize=7.5); ax.set_title(ti); ax.set_xlabel(xl); ax.set_ylabel("% of bursts"); ygrid(ax); ax.set_ylim(0, max(s) * 1.16)
    for i, v in enumerate(s):
        if v >= .5: ax.text(i, v + max(s) * .02, f"{v:.0f}", ha="center", fontsize=7.5)
save(fig, "burst_size")

# 7 catch-up, 8 pass-through ------------------------------------------------
tk = [0, 2, 4, 6, 8, 10, 20, 50, 100, 250]; LS = dict(zip(["NQ"] + SYM, ["-", "-", "-", "--", "-", "--", "-", "--"])); MK = dict(zip(["NQ"] + SYM, "so^Dso^D"))
def laxis(ax, top=1): ax.axvline(LIGHT_MS, ymax=top, color=INK2, lw=.8, ls=":"); ax.set_xscale("symlog", linthresh=10, linscale=1.5); ax.set_xticks(tk, tk, fontsize=7.5); ax.minorticks_off(); ax.set_xlim(-.3, 290); ygrid(ax); ax.set_xlabel("Milliseconds after burst start")
fig, axs = plt.subplots(1, 2, figsize=(6.8, 2.8), sharey=True, gridspec_kw=dict(wspace=.06))
for ax, S_, ti in ((axs[0], ["NQ", "QQQ", "TQQQ", "SQQQ"], "Index products"), (axs[1], ["NVDA", "NVDL", "TSLA", "TSLL"], "Single stocks and 2x ETFs")):
    for s in S_: ax.plot(LAGS, curve.loc[s], marker=MK[s], ls=LS[s], ms=3.4, lw=1.4, color=COL[s], label=s)
    laxis(ax, .58); ax.set_title(ti); ax.legend(fontsize=7.5, loc="upper left")
axs[0].set_ylabel("Mean move in the NQ direction (bps)"); save(fig, "catch_up")
LV = {"QQQ": 1, "TQQQ": 3, "SQQQ": -3}; fig, axs = plt.subplots(1, 2, figsize=(6.8, 2.6), gridspec_kw=dict(wspace=.22))
for s in LV:
    z = PT.loc[s]; y, e = z.b / LV[s], 1.96 * z.se / abs(LV[s]); axs[0].plot(LAGS, y, marker=MK[s], ls=LS[s], ms=3.4, lw=1.4, color=COL[s], label=f"{s} ({LV[s]:+d}x)".replace("-", "\u2212")); axs[0].fill_between(LAGS, y - e, y + e, color=COL[s], alpha=.15, lw=0); axs[1].plot(LAGS, z.r2, marker=MK[s], ls=LS[s], ms=3.4, lw=1.4, color=COL[s], label=s)
axs[0].axhline(1, color=INK2, lw=.8); axs[0].set_title("Beta as a share of stated leverage"); axs[1].set_title("R\u00b2 of the regression"); axs[0].legend(fontsize=7.5, loc="lower right")
for ax in axs: laxis(ax); ax.set_ylim(0, 1.08)
save(fig, "pass_through")

# 9 ladder, all days -----------------------------------------------------------------
fig, ax = plt.subplots(figsize=(6.8, 2.1)); so = half_med.sort_values().index
for i, s in enumerate(so):
    q1, q3 = half[s].quantile([.25, .75]); ax.barh(i, half_med[s], height=.62, color=LIGHT, ec=BLUE, lw=.7); ax.plot([q1, q3], [i, i], color=INK, lw=1.5); ax.text(max(q3, half_med[s]) + .15, i, f"{half_med[s]:.1f} ms", va="center", fontsize=8)
ax.set_yticks(range(7), so); ax.invert_yaxis(); ax.axvline(LIGHT_MS, color=RUST, lw=1.1, ls="--"); ax.set_xlim(0, max(h.quantile(.75) for h in half.values()) * 1.15); ax.set_xlabel("Milliseconds to half of the 250 ms move"); save(fig, "ladder_all_days")

# 10 hit order ---------------------------------------------------------------
fig, axs = plt.subplots(1, 3, figsize=(7, 2.75), gridspec_kw=dict(wspace=.1))
for ax, k, ti in zip(axs, ("nas", "rnd", "iex"), ("Nasdaq, bursts", "Nasdaq, random times", "IEX, bursts")):
    im = ax.imshow(100 * H[k], cmap="Blues", vmin=0, vmax=70, aspect="auto"); ax.axvline(6.5, color="white", lw=2); ax.set_xticks(range(8), [*"1234567", "none"], fontsize=7.5); ax.set_yticks(range(7), SYM if k == "nas" else [""] * 7); ax.tick_params(length=0); ax.spines[:].set_visible(False); ax.set_title(ti, fontsize=8.5); ax.set_xlabel("Position of first reaction", fontsize=8)
    for i in range(7):
        for j in range(8): v = 100 * H[k][i, j]; ax.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=6.8, color="white" if v > 40 else INK)
save(fig, "hit_order")

# 11 by day ---------------------------------------------------------------------
fig, (a, b) = plt.subplots(2, 1, figsize=(6.8, 3.6), sharex=True, gridspec_kw=dict(hspace=.3, height_ratios=[1.35, 1]))
for s, m in (("QQQ", "o"), ("TQQQ", "^"), ("TSLL", "D")): a.plot(datebox(DAYS), first_day.loc[DAYS, s], marker=m, ms=3.3, lw=.6, color=COL[s], label=s)
a.axhline(LIGHT_MS, color=INK2, lw=.8, ls=":"); a.set_ylabel("Milliseconds"); a.set_ylim(0, None); ygrid(a); a.set_title("Median first reaction on Nasdaq"); a.legend(ncol=3, fontsize=7.5, loc="upper left")
b.plot(datebox(ORD["W"].index), ORD["W"], "o", ms=3.5, color=BLUE); b.set_ylabel("Kendall's W"); b.set_title("Consistency of the reaction order"); ygrid(b); b.set_ylim(0, 1); dateaxis(b); save(fig, "order_by_day")

# 12 pilot ------------------------------------------------------------------------
fig, ax = plt.subplots(figsize=(6.8, 2.2)); y = np.arange(7)[::-1]
for i, s in zip(y, SYM): ax.plot([pil_first[s], first_med["nas"][s]], [i, i], color=GREY, lw=1.2, zorder=1)
ax.scatter(pil_first, y, s=30, color=BLUE, label=f"Pilot week ({len(PIL_DAYS)} days)", zorder=3); ax.scatter(first_med["nas"], y, s=30, color=RUST, marker="D", label=f"All {len(DAYS)} days", zorder=2); ax.set_yticks(y, SYM); ax.set_xlim(0, max(first_med["nas"].max(), pil_first.max()) * 1.1); ax.grid(axis="x", color=GRIDC, lw=.7); ax.set_xlabel("Median first reaction on Nasdaq (ms)"); ax.legend(loc="lower left", fontsize=7.8); save(fig, "pilot_vs_all")

# 13 bursts by minute -----------------------------------------------------------------
fig, ax = plt.subplots(figsize=(6.8, 2.1)); ax.bar(range(390), min_share, width=1, color=BLUE); ax.axhline(100 / 390, color=RUST, lw=1, ls="--", label="Even distribution")
for m, dx, ha, t in (("10:00", 5, "left", f"10:00 ({min_share['10:00']:.1f}%)"), ("14:00", 0, "center", "14:00"), ("15:50", -4, "right", "15:50")): ax.text(MINS.index(m) + dx, min_share[m] + (.12 if dx <= 0 else -.35), t, ha=ha, fontsize=8)
ax.legend(fontsize=7.5, loc="upper center"); ax.set_xticks(range(0, 391, 30), [f"{(570 + i) // 60:02d}:{(570 + i) % 60:02d}" for i in range(0, 391, 30)], fontsize=7.5); ax.set(xlim=(-2, 391), ylim=(0, min_share.max() * 1.1), xlabel="New York time", ylabel="% of the day's bursts"); ygrid(ax); save(fig, "minutes")

# 14 April 7 ----------------------------------------------------------------------------
if "20250407" in FILES:
    g = F[(F.day == "20250407") & F.minute.between("10:00", "10:44")]; x = (g.start - g.start.iloc[0]) / 6e10 + float(g.time_et.iloc[0][3:5]) + float(g.time_et.iloc[0][6:8]) / 60
    fig, (a, b) = plt.subplots(2, 1, figsize=(6.8, 3.4), sharex=True, gridspec_kw=dict(height_ratios=[1.7, 1], hspace=.22)); a.plot(x, g.nq_before, color=BLUE, lw=1.2); ygrid(a); ygrid(b)
    cnt = g.groupby("minute").size(); b.bar([int(m[3:]) + .5 for m in cnt.index], cnt, width=.85, color=BLUE); a.set_ylabel("NQ mid-price"); b.set_ylabel("Bursts per minute"); a.yaxis.set_major_formatter(lambda v, _: f"{v:,.0f}")
    for ax in (a, b): ax.axvline(11, color=RUST, lw=1, ls="--"); ax.axvline(33, color=RUST, lw=1, ls="--")
    yl = a.get_ylim(); a.set_ylim(yl[0], yl[1] + .12 * (yl[1] - yl[0])); a.text(10.7, a.get_ylim()[1], "First post\n(10:11)", ha="right", va="top", fontsize=8); a.text(33.4, a.get_ylim()[1], "Denial on CNBC\n(10:33)", va="top", fontsize=8)
    b.set_xlim(0, 45); b.set_xticks(range(0, 46, 5), [f"10:{m:02d}" for m in range(0, 46, 5)]); b.set_xlabel("New York time, April 7, 2025"); save(fig, "apr7")
    a7 = F[(F.day == "20250407") & F.minute.between("10:09", "10:30")]; a7_lo, a7_hi = a7[a7.minute == "10:09"].nq_before.median(), a7.nq_before.max(); a7_t, a7_end = a7.loc[a7.nq_before.idxmax(), "minute"], a7[a7.minute == "10:30"].nq_before.median(); a7_n = len(a7)

# 15-17 sector analysis (Section 7): summary tables only, no tick data ------------------------
SEC = os.path.join(ROOT, "sector_analysis_volatile_days", "output", "tables"); sec = lambda n: pd.read_csv(os.path.join(SEC, n + ".csv"), dtype={"day": str})
SN = {"Semis_Hardware": "Semiconductors, hardware", "Software_IT": "Software and IT", "Communication": "Communication", "Cons_Discretionary": "Consumer discretionary", "Cons_Staples": "Consumer staples", "Health_Care": "Health care", "Industrials": "Industrials", "Utilities": "Utilities", "Financials": "Financials (2 stocks)", "Other": "Other", "QQQ": "QQQ", "NQ": "NQ"}
REG = ["bear", "bull", "normal"]; RC = dict(bear=RUST, bull=BLUE, normal=GREY); s_day = sec("day_summary").set_index("day"); VOLD = [d for d in s_day.index if s_day.regime[d] in ("bear", "bull")]; SIXD = [d for d in s_day.index if s_day.regime[d] != "dropped"]
s_reg = sec("sector_reaction_by_regime").set_index(["kind", "regime", "sector"]); s_dd = sec("sector_reaction_by_day"); s_bd = s_dd[s_dd.kind == "burst"].set_index(["day", "sector"]); SEMI = "Semis_Hardware"; DEF = ["Cons_Staples", "Health_Care", "Industrials", "Utilities", "Other"]
SO = s_bd.breadth.unstack().loc[VOLD].mean().drop("QQQ").sort_values(ascending=False).index.tolist(); MULTI = [x for x in SO if x != "Financials"]; s_pos = {k: sec(f"hit_order_{k}").set_index("sector") for k in REG + ["up", "down"]}
s_act = sec("quote_activity_and_reactions").set_index("symbol"); s_lead = sec("net_leadership_by_day"); s_lead = s_lead[s_lead.grid == "100 ms"]
fig, axs = plt.subplots(1, 3, figsize=(7, 3), gridspec_kw=dict(wspace=.08)); rows_ = SO + ["QQQ"]
for ax, k in zip(axs, REG):
    M = s_pos[k].loc[rows_, [str(i) for i in range(1, 11)] + ["not_hit"]].to_numpy(); ax.imshow(M, cmap="Blues", vmin=0, vmax=75, aspect="auto"); ax.axvline(9.5, color="white", lw=2); ax.axhline(len(SO) - .5, color=INK2, lw=.8); ax.set_xticks(range(11), [*map(str, range(1, 11)), "   none"], fontsize=6.3); ax.set_yticks(range(11), [SN[x] for x in rows_] if k == "bear" else [""] * 11, fontsize=7.6); ax.tick_params(length=0); ax.spines[:].set_visible(False); ax.set_title(f"{k.capitalize()} days", fontsize=8.5); ax.set_xlabel("Position of the sector", fontsize=8)
    for i in range(11):
        for j in range(11):
            if M[i, j] >= .5: ax.text(j, i, f"{M[i, j]:.0f}", ha="center", va="center", fontsize=6.2, color="white" if M[i, j] > 42 else INK)
save(fig, "sector_order")
fig, ax = plt.subplots(figsize=(6.6, 3.1)); tech = ["Software_IT", "Communication", "Cons_Discretionary", "Financials"]
for lab, u, c, m in (("Semiconductors, hardware", s_act.sector == SEMI, BLUE, "o"), ("Software, communication, consumer discretionary, financials", s_act.sector.isin(tech), "#5a9bbf", "s"), ("Staples, health care, industrials, utilities, other", s_act.sector.isin(DEF), RUST, "^")): ax.plot(s_act.updates[u] / 1000, s_act.excess[u], m, color=c, ms=4.6, mec="white", mew=.5, label=lab)
for x, (dx, dy, ha) in {"AMZN": (-6, 2, "right"), "GOOGL": (6, -8, "left"), "PLTR": (6, 2, "left"), "AAPL": (6, -8, "left"), "AMD": (-6, 2, "right"), "MU": (-6, 2, "right"), "INTC": (6, -3, "left"), "WBD": (6, -3, "left"), "MSFT": (-6, 2, "right")}.items(): ax.annotate(x, (s_act.updates[x] / 1000, s_act.excess[x]), xytext=(dx, dy), textcoords="offset points", ha=ha, fontsize=7.3)
k1, k0 = np.polyfit(s_act.lu, s_act.excess, 1); g_ = np.linspace(s_act.lu.min(), s_act.lu.max(), 50); ax.plot(np.exp(g_) / 1000, k0 + k1 * g_, color=INK2, lw=1, ls="--", label="Linear fit"); ax.set_xscale("log"); ax.set_xticks([20, 50, 100, 200, 500, 1000, 2000], ["20", "50", "100", "200", "500", "1,000", "2,000"]); ax.minorticks_off(); ax.set_xlim(right=4500); ax.set_ylim(0, 88); ygrid(ax); ax.set_xlabel("Quote updates per day, thousands (logarithmic scale)"); ax.set_ylabel("Excess reactions (% of bursts)"); ax.legend(fontsize=7.3, loc="upper left"); save(fig, "activity")
fig, (ax, bx) = plt.subplots(1, 2, figsize=(7, 3), gridspec_kw=dict(width_ratios=[1.25, 1], wspace=.3)); ser = ["NQ", "QQQ"] + SO; s_full = s_lead[s_lead.window == "Full day"].groupby(["regime", "series"]).net_leadership.mean()
for i, k in enumerate(REG): ax.plot(s_full[k].reindex(ser), np.arange(12) + (i - 1) * .2, "o", color=RC[k], ms=4.3, label=f"{k.capitalize()} days")
ax.axvline(0, color=INK2, lw=.8); ax.set_yticks(range(12), [SN[x] for x in ser], fontsize=7.6); ax.set_ylim(11.6, -.6); ax.set_xlim(-.6, 1.05); ax.tick_params(axis="y", length=0); ax.grid(axis="x", color=GRIDC, lw=.7); ax.set_xlabel("Net leadership"); ax.set_title("Full trading day"); ax.legend(fontsize=7.3, loc="lower right")
s_ev = s_lead[s_lead.window.str.startswith("Apr") & (s_lead.regime != "normal")].pivot(index="window", columns="series", values="net_leadership"); s_ev = s_ev.sort_index()
for i, (x, c) in enumerate((("NQ", INK), ("QQQ", BLUE), (SEMI, LIGHT))): z = s_ev[x]; bx.bar(np.arange(4) + (i - 1) * .26, z, .23, color=c, ec=BLUE if x == SEMI else c, lw=.6, label="Semiconductors" if x == SEMI else x)
bx.axhline(0, color=INK2, lw=.8); bx.set_xticks(range(4), [w.replace(", ", "\n").replace("-", "\nto ") for w in s_ev.index], fontsize=7); bx.set_ylim(-.2, 1.2); bx.set_yticks([0, .25, .5, .75, 1]); ygrid(bx); bx.set_ylabel("Net leadership"); bx.set_title("Around four events"); bx.legend(fontsize=7.1, loc="upper center", ncol=3, columnspacing=.8, handlelength=1, borderaxespad=.1); save(fig, "leadership")

# 18 icebergs ----------------------------------------------------------------------------
if ICE:
    fig, (a, b) = plt.subplots(1, 2, figsize=(6.8, 2.6), gridspec_kw=dict(width_ratios=[1, 1.35], wspace=.3)); ks = ["less than shown", "exactly what was shown", "more than shown"]; v = 100 * ICE["t"].still_best[ks]
    a.bar(range(3), v, width=.65, color=[LIGHT, LIGHT, BLUE], ec=BLUE, lw=.7); a.set_xticks(range(3), ["Less than\ndisplayed", "Equal to\ndisplayed", "More than\ndisplayed"], fontsize=7.8); a.set_ylim(0, 112); a.set_ylabel("% of fills"); a.set_title("Price level survives the fill"); ygrid(a); a.set_xlabel("Contracts filled")
    for i, z in enumerate(v): a.text(i, z + 2, f"{z:.1f}%" if z < 1 else f"{z:.0f}%", ha="center", fontsize=8)
    ws = ["5 s before", "1 s before", "first 100 ms", "first 1 s"]
    for st_, c, dx, lb in (("fixed", BLUE, -.12, "Bursts"), ("random", RUST, .12, "Random times")):
        for i, w in enumerate(ws):
            q = ICE["n"].loc[(w, st_)]
            if q.fills < 1000: b.text(i + dx + .02, .12, "n/a", fontsize=7, color=INK2, ha="left"); continue
            b.plot([i + dx] * 2, [q.vs_lo, q.vs_hi], color=c, lw=1.5); b.plot(i + dx, q.vs_expected, "o" if st_ == "fixed" else "D", color=c, ms=4.5, label=lb if i == 0 else None); b.text(i + dx + (-.08 if st_ == "fixed" else .08), q.vs_expected, f"{q.vs_expected:.1f}", ha="right" if st_ == "fixed" else "left", va="bottom", fontsize=7.8)
    b.axhline(1, color=INK2, lw=.8, ls=":"); b.set_xticks(range(4), ws, fontsize=7.8); b.set_xlim(-.6, 3.6); b.set_ylim(0, None); b.set_ylabel("Observed / expected"); b.set_title("Iceberg-like fills around bursts"); b.legend(fontsize=7.5, loc="upper left"); ygrid(b); save(fig, "icebergs")

# C-1 event stream ------------------------------------------------------------------------
ROWS = ["NQ"] + SYM; AC = [f"act_{k}" for k in ACT]
def stream(ax, M, title, xlim):
    ax.imshow(M / M.max(axis=1, keepdims=True).clip(1e-9), cmap="Blues", aspect="auto", vmin=0, vmax=1, extent=(-20, 40, 8, 0), interpolation="nearest"); ax.axvline(0, color=RUST, lw=1, ls="--"); ax.set_yticks(np.arange(8) + .5, ROWS); ax.tick_params(length=2); ax.set_xlim(*xlim); ax.set_title(title, fontsize=8.5); ax.set_xlabel("Milliseconds from burst start"); ax.spines[:].set_visible(True)
ev_ok = EXAMPLE[0] in FILES; nav = RF[RF.venue != "IEXG"]; fig = plt.figure(figsize=(6.8, 4.5)); gs = fig.add_gridspec(2, 2, width_ratios=[2.5, 1], hspace=.5, wspace=.2)
if ev_ok:
    e = nav[(nav.day == EXAMPLE[0]) & (nav.burst_id == EXAMPLE[1])].set_index("symbol"); eb = F[(F.day == EXAMPLE[0]) & (F.burst_id == EXAMPLE[1])].iloc[0]; ax = fig.add_subplot(gs[0, 0]); stream(ax, e.loc[ROWS, AC].to_numpy(float), f"Single burst: {nice(EXAMPLE[0])}, {eb.time_et[:8]} ET, NQ {eb.nq_move_0ms:+.2f} points".replace("-", "\u2212"), (-10, 30))
    ax = fig.add_subplot(gs[0, 1]); z = e.loc[SYM, "first_move_ms"].sort_values(); z = z[z <= CUT]; ax.barh(range(len(z)), z, height=.62, color=LIGHT, ec=BLUE, lw=.7); ax.invert_yaxis(); ax.set_yticks(range(len(z)), z.index); ax.axvline(LIGHT_MS, color=INK2, lw=.8, ls=":")
    for i, v in enumerate(z): ax.text(v + .25, i, f"{v:.1f}", va="center", fontsize=7.5)
    ax.set_xlim(0, z.max() * 1.25); ax.set_title("First reaction", fontsize=8.5); ax.set_xlabel("Milliseconds")
avg = nav.groupby(["symbol", "day"])[AC].mean().groupby("symbol").mean().loc[ROWS]; ax = fig.add_subplot(gs[1, 0]); stream(ax, avg.to_numpy(), f"Average of {N:,} bursts, equal weight per day", (-20, 40))
ax = fig.add_subplot(gs[1, 1]); pk = avg.max(axis=1); ax.barh(range(8), pk, height=.62, color=LIGHT, ec=BLUE, lw=.7); ax.invert_yaxis(); ax.set_yticks(range(8), ROWS); ax.set_xlim(0, pk.max() * 1.25); ax.set_title("Peak activity", fontsize=8.5); ax.set_xlabel("Updates and trades per ms")
for i, v in enumerate(pk): ax.text(v + pk.max() * .02, i, f"{v:.0f}", va="center", fontsize=7.5)
save(fig, "event_stream"); pk_ms = avg.idxmax(axis=1).str[4:].astype(int)

# C-2 the provided PNG, C-3 and C-4 GIF key frames ----------------------------------------------
def pil_font(n): return ImageFont.truetype(font_manager.findfont(FONT), n)
def asset(name): return next((p for p in (os.path.join(HERE, name), os.path.join(FIG, name), os.path.join(CODE, name)) if os.path.exists(p)), None)
if asset("viz_3_ladder.png"): Image.open(asset("viz_3_ladder.png")).convert("RGB").save(path("ladder_provided"))


def filmstrip(gif, key, frames, label, ncol=2):
    """key frames of a GIF in a labelled grid"""
    im = Image.open(gif); n = im.n_frames; pick = [f for f in frames if f < n] if max(frames) < n else [round(i * (n - 1) / (len(frames) - 1)) for i in range(len(frames))]
    ink = [f for f in pick if im.seek(f) is None for f in [np.asarray(im.convert("L")) < 250]]; ink = np.any(ink, axis=0); ys, xs = np.flatnonzero(ink.any(1)), np.flatnonzero(ink.any(0)); crop = (max(xs[0] - 8, 0), max(ys[0] - 6, 0), min(xs[-1] + 9, im.width), min(ys[-1] + 7, im.height))
    w, h, bar, pad = (crop[2] - crop[0]) * 2, (crop[3] - crop[1]) * 2, 54, 22; rows = -(-len(pick) // ncol); S_ = Image.new("RGB", (ncol * (w + pad) + pad, rows * (h + bar + pad) + pad), "white"); dr = ImageDraw.Draw(S_)
    for i, f in enumerate(pick): im.seek(f); x, y0 = pad + i % ncol * (w + pad), pad + i // ncol * (h + bar + pad); dr.text((x + 12, y0 + bar / 2), f"({'abcdefgh'[i]}) {label(f)}", fill=INK, font=pil_font(36), anchor="lm"); S_.paste(im.convert("RGB").crop(crop).resize((w, h), Image.LANCZOS), (x, y0 + bar))
    S_.save(path(key))


GIF_A, GIF_B = asset("viz_4_animation.gif"), asset("position_of_first_reaction.gif")
if GIF_A: filmstrip(GIF_A, "filmstrip_burst", [8, 10, 13, 15, 20, 40], lambda f: f"{f - 10:+d} ms".replace("-", "\u2212") if f != 10 else "0 ms (burst start)")
if GIF_B: filmstrip(GIF_B, "filmstrip_position", [0, 3, 8, 16], lambda f: {0: "After 3 events", 3: "After 15 events", 8: "After 80 events", 16: "After 538 events"}.get(f, f"Step {f + 1}"))
for n_, p_ in (("viz_3_ladder.png", "ladder_provided"), ("viz_4_animation.gif", "filmstrip_burst"), ("position_of_first_reaction.gif", "filmstrip_position")):
    if not asset(n_): WARN.append(f"missing input {n_}: its figure is left out"); os.path.exists(path(p_)) and os.remove(path(p_))
for f in glob.glob(os.path.join(FIG, "fig*_*.png")):                              # drop old copies of our own figures whose number has changed
    if os.path.basename(f).split("_", 1)[1][:-4] in NUM and f != path(os.path.basename(f).split("_", 1)[1][:-4]): os.remove(f)

# =================================================================== PDF set-up
from reportlab.pdfbase import pdfdoc


def font_files():
    for d in ("/System/Library/Fonts/Supplemental", "C:/Windows/Fonts", "/usr/share/fonts/truetype/msttcorefonts", "/Library/Fonts"):
        for names in (("Times New Roman", "Times New Roman Bold", "Times New Roman Italic", "Times New Roman Bold Italic"), ("times", "timesbd", "timesi", "timesbi"), ("Times_New_Roman", "Times_New_Roman_Bold", "Times_New_Roman_Italic", "Times_New_Roman_Bold_Italic")):
            f = [os.path.join(d, n + ".ttf") for n in names]
            if all(map(os.path.exists, f)): return f
    f = os.path.join(os.path.dirname(font_manager.findfont("DejaVu Serif")), "DejaVuSerif"); return [f + x + ".ttf" for x in ("", "-Bold", "-Italic", "-BoldItalic")]


for n_, f_ in zip(("T", "TB", "TI", "TBI"), font_files()): pdfmetrics.registerFont(TTFont(n_, f_))
pdfmetrics.registerFontFamily("T", normal="T", bold="TB", italic="TI", boldItalic="TBI")
WIDTH = letter[0] - 2 * inch
st = lambda n, **k: ParagraphStyle(n, **{**dict(fontName="T", fontSize=11, leading=14.6, textColor=colors.black, spaceAfter=7), **k})
BODY, BUL = st("b"), st("bul", bulletFontName="T", bulletFontSize=11, leftIndent=18, bulletIndent=5, spaceAfter=3)
H1 = st("h1", fontName="TB", fontSize=14.5, leading=18, spaceBefore=13, spaceAfter=7); H2 = st("h2", fontName="TB", fontSize=12.5, leading=16, spaceBefore=8, spaceAfter=5); H3 = st("h3", fontName="TB", fontSize=11.3, leading=14.5, spaceBefore=5, spaceAfter=4)
LAB = st("lab", fontSize=10, leading=12.5, spaceBefore=5, spaceAfter=3); NOTE = st("note", fontName="TI", fontSize=8.9, leading=11, spaceBefore=2, spaceAfter=10); REF = st("ref", leftIndent=18, firstLineIndent=-18, spaceAfter=5, fontSize=10.5, leading=13.5)
S = []; placed = []; ntab = [0]; nap = {}; pend = []; neq = [0]; SRC = "Source: authors\u2019 calculations."
def mn(s):
    s = re.sub(r"(?<![\w\u2013])-(?=[\d.])", "\u2212", str(s)); s = re.sub(r"\b(Table|Figure|Section|Appendix|equation) (?=[\dA-E(])", "\\1\u00a0", s)
    return s.replace("<sub>", "<sub rise=2.5 size=8>")
def take(): x = pend[:]; pend.clear(); return x


# ---- the same content as Markdown (FINAL_REPORT.md): every block below adds itself to MD as well
MD = []; GIFS = {"filmstrip_burst": GIF_A, "filmstrip_position": GIF_B}
def mk(t):
    """report markup -> GitHub Markdown"""
    t = mn(t).replace("*", "\\*").replace(" rise=2.5 size=8", "").replace("\u00a0", " ").replace("|", "\\|")
    return re.sub(r"</?i>", "*", re.sub(r"</?b>", "**", t)).replace("&amp;", "&")
slug = lambda t: re.sub(r"[^\w\- ]", "", t.lower()).replace(" ", "-")



# ---- the same content as LaTeX (FINAL_REPORT.tex): every block also adds itself to TX; LBL maps a printed number to its label
TX = []; LBL = {}; APP = [""]
TEX_CH = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}", "\u00a0": "~", "\u2212": r"\ensuremath{-}", "\u2013": "--",
          "\u2019": "'", "\u201c": "``", "\u201d": "''", "\u03b2": r"\ensuremath{\beta}", "\u03c1": r"\ensuremath{\rho}", "\u03c4": r"\ensuremath{\tau}", "\u03c3": r"\ensuremath{\sigma}", "\u00b2": r"\textsuperscript{2}"}
def tx(t):
    """report markup -> LaTeX"""
    t = "".join(TEX_CH.get(c, c) for c in mn(t).replace(" rise=2.5 size=8", "").replace("&amp;", "&"))
    for a, b in (("b", "textbf"), ("i", "textit"), ("sub", "textsubscript")): t = t.replace(f"<{a}>", f"\\{b}{{").replace(f"</{a}>", "}")
    return t


TEX_HEAD = r"""% Final report, FIN 556, Fall 2026, Group 8. Written by build_report.py together with the PDF and FINAL_REPORT.md.
% Overleaf: compile with pdfLaTeX. The images are read from the folder figures/ next to this file.
\documentclass[11pt,letterpaper]{article}
\usepackage[utf8]{inputenc}
\usepackage[T1]{fontenc}
\usepackage[top=1in,bottom=0.95in,left=1in,right=1in,footskip=0.35in]{geometry}
\usepackage{amsmath}
\usepackage{newtxtext,newtxmath}              % Times
\usepackage{graphicx,float,array,booktabs,enumitem,fancyvrb}
\usepackage[table]{xcolor}
\usepackage{titlesec,titletoc,caption,embedfile}
\usepackage[hidelinks]{hyperref}
\hypersetup{pdftitle={@TITLE@},pdfauthor={@AUTHORS@}}

% ---- text: 11 pt, left-aligned, space between paragraphs
\makeatletter
\renewcommand{\normalsize}{\@setfontsize\normalsize{11}{14.6}\abovedisplayskip 5pt plus 2pt\belowdisplayskip 8pt plus 2pt\abovedisplayshortskip 3pt plus 2pt\belowdisplayshortskip 8pt plus 2pt}
\makeatother
\normalsize
\raggedright
\raggedbottom
\setlength{\parindent}{0pt}
\setlength{\parskip}{7pt}
\hyphenpenalty=10000
\clubpenalty=10000
\widowpenalty=10000
\setlist{topsep=0pt,partopsep=0pt,itemsep=3pt,parsep=0pt,leftmargin=18pt}

% ---- headings and contents
\titleformat{\section}{\bfseries\fontsize{14.5}{18}\selectfont}{\thesection.}{0.3em}{}
\titleformat{\subsection}{\bfseries\fontsize{12.5}{16}\selectfont}{\thesubsection}{0.3em}{}
\titleformat{\subsubsection}{\bfseries\fontsize{11.3}{14.5}\selectfont}{}{0pt}{}
\titlespacing*{\section}{0pt}{8pt}{0pt}
\titlespacing*{\subsection}{0pt}{3pt}{-2pt}
\titlespacing*{\subsubsection}{0pt}{0pt}{-3pt}
\setcounter{tocdepth}{2}
\renewcommand{\contentsname}{Contents}
\titlecontents{section}[0pt]{\vspace{1.6pt}\bfseries\fontsize{10.5}{11.7}\selectfont}{\thecontentslabel.\ }{}{\titlerule*[5pt]{.}\contentspage}
\titlecontents{subsection}[18pt]{\fontsize{10.2}{11}\selectfont}{\thecontentslabel\ }{}{\titlerule*[5pt]{.}\contentspage}

% ---- tables and figures: title in 10 pt, note in italics below
\definecolor{headgray}{HTML}{E6E6E6}
\definecolor{ruledark}{HTML}{444444}
\definecolor{rulelight}{HTML}{B0B0B0}
\DeclareCaptionFont{ten}{\fontsize{10}{12.5}\selectfont}
\captionsetup{font=ten,labelfont=bf,labelsep=period,justification=raggedright,singlelinecheck=false}
\captionsetup[table]{position=top,skip=3pt}
\captionsetup[figure]{position=bottom,skip=5pt}
\setlength{\intextsep}{8pt plus 2pt}
\setlength{\aboverulesep}{0pt}
\setlength{\belowrulesep}{0pt}
\setlength{\heavyrulewidth}{0.9pt}
\setlength{\lightrulewidth}{0.7pt}
\arrayrulecolor{ruledark}
\newcommand{\thinrule}{\arrayrulecolor{rulelight}\specialrule{0.35pt}{0pt}{0pt}\arrayrulecolor{ruledark}}
\newcommand{\normaltable}{\fontsize{9.6}{11.4}\selectfont\setlength{\tabcolsep}{4pt}\renewcommand{\arraystretch}{1.4}}
\newcommand{\smalltable}{\fontsize{7.6}{9.0}\selectfont\setlength{\tabcolsep}{2pt}\renewcommand{\arraystretch}{1.27}}
\newcolumntype{L}[1]{>{\raggedright\arraybackslash}p{\dimexpr#1\linewidth-2\tabcolsep\relax}}   % share of the text width
\newcolumntype{R}[1]{>{\raggedleft\arraybackslash}p{\dimexpr#1\linewidth-2\tabcolsep\relax}}
\newcommand{\headstrut}{\rule{0pt}{0.98\baselineskip}}
\newcommand{\hl}[1]{\parbox[b]{\linewidth}{\raggedright\bfseries\headstrut #1\strut}}
\newcommand{\hr}[1]{\parbox[b]{\linewidth}{\raggedleft\bfseries\headstrut #1\strut}}
\newcommand{\tablenote}[1]{\par\vspace{2pt}{\raggedright\itshape\fontsize{8.9}{11}\selectfont #1\par}}
\newcommand{\figurenote}[1]{\par\vspace{1pt}{\raggedright\itshape\fontsize{8.9}{11}\selectfont #1\par}}
\newcommand{\refentry}[1]{{\fontsize{10.5}{13.5}\selectfont\hangindent=18pt\hangafter=1 #1\par}}
\fvset{fontsize=\fontsize{7.7}{9.4}\selectfont}

\begin{document}
% the two animations travel inside the PDF (attachments panel of Acrobat and Firefox)
@ATTACH@

\begin{titlepage}
\centering
\vspace*{150pt}
{\fontsize{13}{17.5}\selectfont FIN 556 Algorithmic Market Microstructure\par}\vspace{5pt}
{\bfseries\fontsize{21}{28}\selectfont @TITLE@\par}\vspace{3pt}
{\fontsize{14}{19}\selectfont Final Report, Fall 2026\par}\vspace{57pt}
{\fontsize{11.5}{15.5}\selectfont Group 8: @AUTHORS@\par Professor: @PROFESSOR@\par Gies College of Business, University of Illinois Urbana-Champaign\par December 2026\par}
\end{titlepage}
\setcounter{page}{2}

{\setlength{\parskip}{0pt}\tableofcontents}
\clearpage

"""
for a_, b_ in (("@TITLE@", "Price Discovery Between Nasdaq-100 Futures and ETFs: Evidence from Price Bursts"), ("@AUTHORS@", ", ".join(TEAM)), ("@PROFESSOR@", PROFESSOR), ("@ATTACH@", "\n".join(f"\\IfFileExists{{figures/{os.path.basename(g)}}}{{\\embedfile[filespec={os.path.basename(g)}]{{figures/{os.path.basename(g)}}}}}{{}}" for g in (GIF_A, GIF_B) if g))): TEX_HEAD = TEX_HEAD.replace(a_, b_)


def label(kind, number, name):
    k = f"{kind}:{re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')}"; LBL[kind, number] = k if k not in LBL.values() else f"{k}-{number.replace('.', '-')}"
    return f"\\label{{{LBL[kind, number]}}}"
def app_part(letter):
    """tables and figures of an appendix are numbered A-1, A-2, ..."""
    if APP[0] == letter: return ""
    APP[0] = letter; return "".join(f"\\setcounter{{{c}}}{{0}}\\renewcommand{{\\the{c}}}{{{letter}-\\arabic{{{c}}}}}\\def\\theH{c}{{{letter}-\\arabic{{{c}}}}}" for c in ("table", "figure")) + "\n"


def tx_head(t, level):
    m = re.match(r"([\d.]+?)\.? (.*)", t); cmd = ("section", "subsection", "subsubsection")[level]
    if m: TX.append(f"\\{cmd}{{{tx(m[2])}}}{label('sec', m[1], m[2])}")
    else: TX.append(("\\clearpage\n" if t == "Appendix" else "") + ("\\phantomsection" if level < 2 else "") + f"\\{cmd}*{{{tx(t)}}}" + (f"\\addcontentsline{{toc}}{{{cmd}}}{{{tx(t)}}}" if level < 2 else ""))


def tx_table(lab, title, head, rows, widths, note, left, small, full):
    n = lab[6:-1]; tot = sum(widths); col = lambda j: f"{'L' if j in left else 'R'}{{{full * widths[j] / tot:.4f}}}"
    L = [app_part(n[0]) if "-" in n else "", "\\begin{table}[H]\n", f"\\caption{{{tx(title)}}}{label('tab', n, title)}\n", "\\smalltable\n" if small else "\\normaltable\n", "\\begin{tabular}{" + "".join(map(col, range(len(head)))) + "}\n\\toprule\n\\rowcolor{headgray}\n",
         " & ".join(f"\\{'hl' if j in left else 'hr'}{{{tx(x)}}}" if x else "" for j, x in enumerate(head)) + " \\\\\n\\midrule\n", " \\\\ \\thinrule\n".join(" & ".join(map(tx, x)) for x in rows), " \\\\\n\\bottomrule\n\\end{tabular}\n", f"\\tablenote{{{tx(note)}}}\n\\end{{table}}"]
    TX.append("".join(L))


def tx_figure(k, title, note, w):
    n = NUM[k]; TX.append((app_part(n[0]) if "-" in n else "") + f"\\begin{{figure}}[H]\n\\includegraphics[width={w:g}\\linewidth]{{figures/{os.path.basename(path(k))}}}\n\\caption{{{tx(title)}}}{label('fig', n, k)}\n\\figurenote{{{tx(note)}}}\n\\end{{figure}}")


def tx_write(f):
    """numbers in the text become references, so they stay right when the LaTeX file is edited"""
    kind = {"Table": "tab", "Figure": "fig", "Section": "sec"}
    ref = lambda m: f"{m[1]}~\\ref{{{LBL[kind[m[1]], m[2]]}}}" if (kind[m[1]], m[2]) in LBL else m[0]
    body = [b if b.startswith("\\begin{Verbatim}") else re.sub(r"equation~\((\d)\)", r"equation~\\eqref{eq:\1}", re.sub(r"\b(Table|Figure|Section)~((?:[A-E]-)?\d+(?:\.\d+)?)", ref, b)) for b in TX]
    with open(f, "w", encoding="utf-8") as o: o.write(TEX_HEAD + re.sub(r"\n\n(\\begin\{equation\}.*?\\end\{equation\})\n\n", r"\n\1\n", "\n\n".join(body), flags=re.S) + "\n\n\\end{document}\n")


class Head(Paragraph):
    def __init__(self, t, s, level): super().__init__(t, s); self.level, self.plain = level, t


def h1(t): tx_head(t, 0); MD.append(f"## {t}"); pend.append(Head(t, H1, 0))
def h2(t): tx_head(t, 1); MD.append(f"### {t}"); pend.append(Head(t, H2, 1))
def h3(t): tx_head(t, 2); MD.append(f"#### {t}"); pend.append(Paragraph(t, H3))
def P(t, s=BODY): TX.append(f"\\refentry{{{tx(t)}}}" if s is REF else tx(t)); MD.append(mk(t)); x = take(); S.append(KeepTogether(x + [Paragraph(mn(t), s)]) if x else Paragraph(mn(t), s))
def items(*xs, num=False): e = "enumerate" if num else "itemize"; TX.append(f"\\begin{{{e}}}\n" + "\n".join(f"\\item {tx(t)}" for t in xs) + f"\n\\end{{{e}}}"); MD.append("\n".join((f"{i}. " if num else "- ") + mk(t) for i, t in enumerate(xs, 1))); L = [Paragraph(mn(t), BUL, bulletText=f"{i}." if num else "\u2022") for i, t in enumerate(xs, 1)]; S.append(KeepTogether(take() + L[:2])); S.extend(L[2:]); S.append(Spacer(1, 5))


def eq(tex):
    """displayed equation with its number"""
    neq[0] += 1; TX.append(f"\\begin{{equation}}\\label{{eq:{neq[0]}}}\n{tex}\n\\end{{equation}}"); MD.append(f"```math\n{tex} \\qquad ({neq[0]})\n```"); fig = plt.figure(figsize=(.1, .1)); fig.text(0, 0, f"${tex}$", fontsize=11.5); b = io.BytesIO(); fig.savefig(b, dpi=300, bbox_inches="tight", pad_inches=.02, facecolor="white"); plt.close(fig); b.seek(0); w, h = Image.open(b).size; b.seek(0)
    t = Table([["", RLImage(b, w * 72 / 300, h * 72 / 300), Paragraph(f"({neq[0]})", st("e", alignment=2, spaceAfter=0))]], colWidths=[WIDTH * .07, WIDTH * .86, WIDTH * .07]); t.setStyle(TableStyle([("ALIGN", (1, 0), (1, 0), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)])); S.append(t)


def figure(k, title, note, w=1.0):
    if not os.path.exists(path(k)): return
    tx_figure(k, title, note, w); g = GIFS.get(k); nt = re.sub(r"selected frames from the animation (\S+), which is attached to this PDF file\.", r"animation, file \1.", note)
    MD.append(f"![{title}]({os.path.relpath(g or path(k), HERE).replace(os.sep, '/')})\n\n**{fn(k)}.** {title}\n\n*{mk(nt)}*"); placed.append(k); iw, ih = Image.open(path(k)).size; W = WIDTH * w
    S.append(KeepTogether(take() + [Spacer(1, 3), RLImage(path(k), W, W * ih / iw), Paragraph(f"<b>{fn(k)}.</b> {title}", LAB), Paragraph(mn(note), NOTE)]))


def tbl(title, head, rows, widths, note, left=(0,), app=None, small=False, full=1.0):
    """grey header, thin rules, title above, note below. left = text columns; all others are right-aligned"""
    if app: nap[app] = nap.get(app, 0) + 1; lab = f"Table {app}-{nap[app]}."
    else: ntab[0] += 1; lab = f"Table {ntab[0]}."
    tx_table(lab, title, head, rows, widths, note, left, small, full); row = lambda c: "| " + " | ".join(mk(x) for x in c) + " |"
    MD.append(f"**{lab}** {title}\n\n" + "\n".join([row(head), "|" + "|".join(":--" if j in left else "--:" for j in range(len(head))) + "|"] + [row(x) for x in rows]) + f"\n\n*{mk(note)}*")
    fs = 7.6 if small else 9.6; c = {(b, r): st(f"c{b}{r}{small}", fontName="TB" if b else "T", fontSize=fs, leading=fs * 1.19, spaceAfter=0, alignment=2 if r else 0) for b in (0, 1) for r in (0, 1)}
    data = [[Paragraph(x, c[1, j not in left]) for j, x in enumerate(head)]] + [[Paragraph(mn(x), c[0, j not in left]) for j, x in enumerate(r)] for r in rows]; p = 1.2 if small else 2.4
    t = Table(data, colWidths=[WIDTH * full * w / sum(widths) for w in widths], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e6e6e6")), ("LINEABOVE", (0, 0), (-1, 0), .9, colors.HexColor("#444444")), ("LINEBELOW", (0, 0), (-1, 0), .7, colors.HexColor("#444444")), ("LINEBELOW", (0, 1), (-1, -2), .35, colors.HexColor("#b0b0b0")), ("LINEBELOW", (0, -1), (-1, -1), .9, colors.HexColor("#444444")),
                           ("VALIGN", (0, 0), (-1, 0), "BOTTOM"), ("VALIGN", (0, 1), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), p), ("BOTTOMPADDING", (0, 0), (-1, -1), p), ("LEFTPADDING", (0, 0), (-1, -1), 2 if small else 4), ("RIGHTPADDING", (0, 0), (-1, -1), 2 if small else 4)]))
    S.append(KeepTogether(take() + [Paragraph(f"<b>{lab}</b> {title}", LAB), t, Paragraph(mn(note), NOTE)]))


def code(src): TX.append(f"\\begin{{Verbatim}}\n{src.strip()}\n\\end{{Verbatim}}"); MD.append(f"```python\n{src.strip()}\n```"); S.extend(take()); S.append(Preformatted(src, ParagraphStyle("code", fontName="Courier", fontSize=7.7, leading=9.4, spaceAfter=8)))


pc = lambda x, n=0: f"{100 * x:.{n}f}%"
fm, fr, half_tq = first_med["nas"], first_med["rnd"], reach("TQQQ", .5); C = curve.loc; B100 = PT.xs(100, level=1); B10 = PT.xs(10, level=1); B250 = PT.xs(250, level=1); dt_ = lambda s, i: DET[s][0][i] / DET[s][1][i]
miss_txt = ", ".join(nice(d) for d in MISSING[:-1]) + (" and " if len(MISSING) > 1 else "") + (nice(MISSING[-1]) if MISSING else "none"); # sector analysis: numbers used in the text
sb = lambda k, x, c, kind="burst": s_reg.loc[(kind, k, x), c]; sp_ = lambda k, x, c="breadth", kind="burst": f"{100 * sb(k, x, c, kind):.0f}%"; s_n = int(s_day.bursts.sum()); s_t = sec("breadth_difference_tests").set_index(["day", "sector"]); s_r = sec("quote_activity_regressions").set_index(["model", "variable"]); co = lambda m_, x: s_r.coefficient[m_, x]; tt = lambda m_, x: s_r.t_stat[m_, x]
s_w = sec("kendall_w_by_day"); s_wb, s_wr = s_w[s_w.kind == "burst"].set_index("day"), s_w[s_w.kind == "random"].set_index("day"); s_rho = s_reg.loc[("burst", "bear")].breadth[SO].rank().corr(s_reg.loc[("burst", "bull")].breadth[SO].rank()); s_gap = sec("auction_gap").iloc[0]; s_raw = s_bd.raw100.unstack(); s_early = sec("early_share_by_day").set_index(["day", "sector"]).share_of_100ms_move_after_10ms.unstack().loc[VOLD].mean()
s_st = sec("stock_reaction_times_by_day"); s_med = s_st[s_st.sector != "Reference"].groupby(["regime", "sector", "symbol"]).median_ms.mean().dropna(); fast = lambda k, x: s_med[k, x].sort_values().index[:3].tolist(); s_upd = s_act.groupby("sector").updates.median(); s_rob = sec("robustness_stocks_usable_all_days").set_index(["day", "sector"]).breadth.unstack(); s_cfg = pd.read_csv(os.path.join(ROOT, "sector_analysis_volatile_days", "config", "sectors.csv")); s_full1 = s_lead[s_lead.window == "Full day"].set_index(["day", "series"]).net_leadership
AUC = next(w for w in s_ev.index if "13:00" in w); tmin = min(s_t.t_stat[d, x] for d in SIXD for x in MULTI if x != SEMI); dlo, dhi = (g(s_t.semis_minus_sector_pp[d, x] for d in SIXD for x in MULTI if x != SEMI) for g in (min, max)); FAST = ["GOOGL", "PLTR", "AMZN", "AAPL", "AMD"]; s_fast = [s_med[k, s_act.sector[x], x] for k in ("bear", "bull") for x in FAST]
claim(all(day_[MULTI].idxmax() == SEMI for q in (s_bd.breadth.unstack(), s_bd.first_without_financials.unstack(), s_raw, s_rob) for _, day_ in q.loc[SIXD].iterrows()) and tmin > 3, "semiconductors lead the multi-stock sectors on every day")
claim(all(F[F.day == d].shape[0] == int(s_day.bursts[d]) for d in SIXD), "the sector analysis uses the same bursts as the main study")
claim(all(sb("bull", x, "raw100") > sb("bear", x, "raw100") for x in SO) and s_raw[SEMI].idxmax() == "20250422" and s_rho > .9, "bear and bull days: same order, larger size on bull days because of April 22")
claim(tt(1, "semis") > 3 and tt(3, "semis") < 2.6 and abs(tt(4, "semis")) < 1.5 and abs(tt(5, "semis")) < 1.5 and tt(4, "defensive") < -3 and tt(5, "defensive") < -3 and min(tt(2, "lu"), tt(4, "lu"), tt(5, "lu_feb")) > 5, "quote activity explains the semiconductor effect, but not the lower response of defensive sectors")
claim(all(s_full1[d].idxmax() == "NQ" for d in SIXD) and all(s_full1[d].drop("NQ").idxmax() == "QQQ" for d in VOLD) and s_ev.loc[AUC, "NQ"] < .05 and s_ev.loc[AUC].idxmax() == "QQQ" and (s_ev.drop(AUC).idxmax(axis=1) == "NQ").all(), "NQ leads except around the auction of April 10")
claim(all(sb(k, x, "hit_rate") < .3 for k in ("bear", "bull") for x in DEF) and all(fast(k, "Cons_Discretionary")[0] == "AMZN" and fast(k, "Software_IT")[:2] == ["PLTR", "MSFT"] and set(fast(k, SEMI)) == {"AMD", "AAPL", "MU"} for k in REG) and all(fast(k, "Communication")[0] == "GOOGL" for k in ("bear", "bull")), "leading stocks and rarely hit sectors as described in Section 7.3")
claim(all(np.mean([sb(k, x, "size100") for k in ("bear", "bull")]) > np.mean([sb(k, SEMI, "size100") for k in ("bear", "bull")]) for x in ("Communication", "Cons_Discretionary")), "beta-adjusted size")
claim(s_upd["Cons_Staples"] > .7 * s_upd[SEMI], "staples are quoted almost as actively as semiconductors")
words = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]; wd = lambda n: words[n] if n < 10 else str(n)
if ICE: ih, in_, it_ = ICE["h"], ICE["n"], ICE["t"].still_best; q100, q1s, q5s, r5s = in_.loc[("first 100 ms", "fixed")], in_.loc[("first 1 s", "fixed")], in_.loc[("5 s before", "fixed")], in_.loc[("5 s before", "random")]

# =================================================================== cover and contents
CT = lambda size, **k: st(f"ct{size}{k}", fontSize=size, leading=size * 1.35, alignment=TA_CENTER, **k)
S += [Spacer(1, 150), Paragraph("FIN 556 Algorithmic Market Microstructure", CT(13, spaceAfter=12)), Paragraph("Price Discovery Between Nasdaq-100 Futures and ETFs: Evidence from Price Bursts", CT(21, fontName="TB", spaceAfter=10)), Paragraph("Final Report, Fall 2026", CT(14, spaceAfter=64)),
      Paragraph("Group 8" + (f": {', '.join(TEAM)}" if TEAM else ""), CT(11.5, spaceAfter=7)), Paragraph(f"Professor: {PROFESSOR}", CT(11.5, spaceAfter=7)), Paragraph("Gies College of Business, University of Illinois Urbana-Champaign", CT(11.5, spaceAfter=7)), Paragraph("December 2026", CT(11.5)), PageBreak()]
MD += ["# Price Discovery Between Nasdaq-100 Futures and ETFs: Evidence from Price Bursts", f"FIN 556 Algorithmic Market Microstructure, Final Report, Fall 2026\n\nGroup 8: {', '.join(TEAM)}\n\nProfessor: {PROFESSOR}\n\nGies College of Business, University of Illinois Urbana-Champaign, December 2026", f"PDF version: [{os.path.basename(PDF)}]({os.path.basename(PDF)})", "## Contents", "TOC"]
toc = TableOfContents(); toc.dotsMinLevel = 0; toc.tableStyle = TableStyle([("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]); toc.levelStyles = [st("t0", fontName="TB", fontSize=10.5, leading=11.7, spaceBefore=1.6, spaceAfter=0), st("t1", fontSize=10.2, leading=11, leftIndent=18, spaceAfter=0)]
S += [Paragraph("Contents", H1), toc, PageBreak()]

# =================================================================== 1
h1("1. Executive Summary")
P(f"This report studies how quickly, and in what order, Nasdaq-100 related securities respond to sudden price moves in the E-mini Nasdaq-100 futures contract (NQ). We define a burst as an NQ mid-price move of at least {K_PTS} index points within {W_MS} milliseconds. Using exchange feed data from CME, Nasdaq and IEX, we identify {N:,} bursts on {len(DAYS)} trading days between February 3 and April 30, 2025, and measure the response of QQQ, TQQQ, SQQQ, NVDA, NVDL, TSLA and TSLL over the following 250 milliseconds. The main results are compared with the same measurements at randomly selected times.")
P(f"<b>Speed and size of the response.</b> NQ leads. At the moment a burst is detected, TQQQ has moved {C['TQQQ', 0]:.2f} basis points (bps) on average; ten milliseconds later it has moved {C['TQQQ', 10]:.1f} bps, or {100 * C['TQQQ', 10] / C['TQQQ', 250]:.0f}% of its 250-millisecond move. After 100 milliseconds, one basis point in NQ corresponds to {B100.b['QQQ']:.2f} bps in QQQ, {B100.b['TQQQ']:.2f} bps in TQQQ and {B100.b['SQQQ']:.2f} bps in SQQQ, about 90% of each fund\u2019s stated leverage.")
P(f"<b>Order of the response.</b> The securities tend to react in a certain order, but the sequence is not fixed. QQQ is first in {pc(H['nas'][0, 0])} of bursts and TSLL in {pc(H['nas'][6, 0])}. When all seven securities react, Kendall\u2019s coefficient of concordance averages {ORD['W'].mean():.2f}, on a scale where zero means no agreement and one means an identical order every time.")
P(f"<b>News and trading pauses.</b> The minute beginning at 10:00, when many U.S. economic indicators are released, contains {min_share['10:00']:.1f}% of an average day\u2019s bursts, {min_share['10:00'] * 3.9:.0f} times an even share. {wd(n_top_stop).capitalize()} of the four largest bursts begin almost exactly five seconds after the previous burst and after a complete absence of NQ updates, a pattern consistent with the reopening of NQ after a short exchange pause.")
P(f"<b>Sector responses.</b> On six selected days we extend the analysis to 99 further stocks. Semiconductor and hardware stocks respond first and most widely, on bear, bull and normal days alike. Quote activity alone explains {100 * s_r.r2[2, 'lu']:.0f}% of the differences between stocks and accounts for most of the lead of semiconductors. Stocks in traditional sectors, such as consumer staples and health care, respond less often than their activity suggests.")
if ICE: P(f"<b>Iceberg orders.</b> In a second extension, we tested whether bursts coincide with large orders that display only part of their size. On the three days with full tick data available locally, iceberg-like fills are {q100.vs_expected:.1f} times as frequent as expected in the first 100 milliseconds of a burst, and {q5s.vs_expected:.1f} times as frequent in the five seconds before it.")
tbl("Summary of Main Findings", ["Question", "Finding", "Section"], [
    ["Does NQ lead the ETFs?", f"Yes. QQQ reacts after {fm['QQQ']:.1f} ms (median), against {fr['QQQ']:.0f} ms at random times", "5.3, 5.5"],
    ["Do the ETFs adjust fully?", f"Largely. Pass-through is {B100.b['QQQ']:.2f} for QQQ and {B100.b['TQQQ']:.2f} for TQQQ", "5.4"],
    ["When is the response larger?", "After larger bursts and in quiet markets; smaller at 10:00 news", "5.6"],
    ["Is there a fixed order?", f"No, but a moderate tendency (Kendall\u2019s W = {ORD['W'].mean():.2f})", "5.7"],
    ["Which exchange moves first?", f"Nasdaq, in {pc(nas_first.min())}\u2013{pc(nas_first.max())} of bursts, usually by less than 1 ms for index ETFs", "5.8"],
    ["Are bursts related to news?", f"Yes. The 10:00 minute alone holds {min_share['10:00']:.1f}% of daily bursts", "6"]] + [["Which sectors respond first?", "Semiconductors and hardware, mainly because of high quote activity", "7"]] + ([["Are icebergs involved?", "In some bursts. Evidence is suggestive, based on three days", "8"]] if ICE else []), [1.85, 4.45, .65], f"Note: ms = milliseconds. Pass-through is the change in bps after 100 ms per 1 bp change in NQ. {SRC}", left=(0, 1, 2))
P("This is an event study of mid-prices. Bid-ask spreads, fees and order execution are not modeled, and none of the results should be read as trading profits.")

# =================================================================== 2
h1("2. Introduction")
h2("2.1 Motivation")
P("The Nasdaq-100 index can be traded in several forms at the same time. NQ futures trade on CME Globex in Aurora, Illinois. The exchange-traded funds that follow the same index, QQQ and its leveraged versions TQQQ and SQQQ, trade on equity exchanges in New Jersey. Because these instruments are claims on the same portfolio, their prices must agree over any horizon that matters to a long-term investor. Over a few milliseconds they need not agree. Information that reaches one market first has to travel about 1,200 kilometers before it can affect the other.")
P("The period between the first move and the last adjustment is short, but it is where price discovery takes place. It determines which market sets the price, how exposed a market maker in the slower market is to being traded against at an old price, and how much value there is in being fast. We examine this period directly by isolating moments when NQ moves sharply and tracking every related security around them.")
h2("2.2 Related Literature")
P("Our work builds on four strands of research. The first is price discovery across linked index products. Hasbrouck (2003) shows that for the S&amp;P 500 and Nasdaq-100, most price discovery occurs in the E-mini futures market rather than in the ETFs. We take this as the reason to define events in NQ and measure responses elsewhere.")
P(f"The second is the speed of arbitrage. Budish, Cramton and Shim (2015) document that the correlation between S&amp;P 500 futures and the matching ETF breaks down at high frequency, and that the median duration of the resulting arbitrage opportunities fell from about 97 milliseconds in 2005 to about 7 milliseconds in 2011. Our estimate that TQQQ completes half of its adjustment about {half_tq:.0f} milliseconds after a burst, in 2025, is a different measure but of a similar order of magnitude.")
P("The third is the physical link between Chicago and New York. Laughlin, Aguirre and Grundfest (2014) use futures and equity data to trace the decline in communication time between the two areas as microwave networks replaced fiber. Communication time sets a lower bound on any genuine reaction, which we use throughout to interpret our delays.")
P("The fourth strand concerns lead and lag between individual stocks. Lo and MacKinlay (1990) show that the returns of large stocks tend to lead those of smaller ones, and Hou (2007) finds that this effect arises mainly within industries. At high frequency, Huth and Abergel (2014) report that the most liquid assets tend to lead. These studies suggest two competing explanations for the order in which stocks respond, industry and trading activity, which we compare in Section 7. For the second extension, Frey and Sand\u00e5s (2017) study the effect of iceberg orders in limit order books.")
h2("2.3 Development of the Research Question")
P("We began with a simple question: when the index moves suddenly, do traders hit related symbols in the same order each time? There are two extremes. With a fixed order, a heatmap of symbols and reaction positions would show a sharp diagonal. With a random order, it would be flat. Our aim was to find out where actual market data falls between the two.")
P("Our first approach was an arbitrage strategy. When NQ jumped, the algorithm bought the ETF that had not yet adjusted. The price gap closed within a few milliseconds, so the estimated profit depended almost entirely on assumptions about our own latency, the spread and fees, and revealed little about the market. We therefore removed the trading layer and kept the measurement, which turned the project into an event study.")
P("Three changes to the data and method followed from early tests. We moved from a table sampled every 100 milliseconds to one row per update, because a five-millisecond move is invisible at the coarser resolution. We excluded IEX quotes wider than 20 bps, since thin quotes generated price changes that were not real. We also corrected the direction of Nasdaq trades against hidden orders. Nasdaq does not publish the true side of these trades and our parser had recorded all of them as sells; we now infer the side by comparing the trade price with the prevailing mid-price.")
h2("2.4 Research Questions")
items("How quickly do the ETFs and stocks respond to an NQ burst, and how much of the NQ move do they reflect?", "What determines the size of the response?", "Do the securities respond in a consistent order, and which exchange moves first?", "When do bursts occur, and how are they related to economic news?", "How does an NQ shock spread across sectors, and is the order explained by industry or by trading activity?", *(["Do large hidden orders appear around bursts?"] if ICE else []), num=True)

# =================================================================== 3
h1("3. Data")
h2("3.1 Securities and Sources")
P("We use the direct feeds of three exchanges: CME MDP 3.0 for NQ, Nasdaq TotalView-ITCH and IEX DEEP. These feeds record every change in the order book with nanosecond timestamps, which is necessary for an analysis at the millisecond level. Table 2 lists the securities and the reason for including each one. Section 7 adds 99 further Nasdaq stocks on six selected days.")
tbl("Securities in the Sample", ["Symbol", "Description", "Exposure", "Role in the study"], [["NQ", "E-mini Nasdaq-100 futures (CME)", "Index", "Defines the bursts"], ["QQQ", "Invesco QQQ Trust", "1x index", "Unleveraged benchmark"], ["TQQQ", "ProShares UltraPro QQQ", "3x index", "Tests whether response scales with leverage"], ["SQQQ", "ProShares UltraPro Short QQQ", "\u22123x index", "Tests symmetry; expected sign is reversed"],
    ["NVDA", "NVIDIA common stock", "Constituent", "Transmission to a large index member"], ["NVDL", "2x daily NVDA ETF", "2x NVDA", "Second step from stock to leveraged ETF"], ["TSLA", "Tesla common stock", "Constituent", "Transmission to a large index member"], ["TSLL", "2x daily TSLA ETF", "2x TSLA", "Second step from stock to leveraged ETF"]], [.8, 2.6, 1.1, 2.9], "Note: ETFs and stocks are measured separately on Nasdaq and on IEX. NQ is the front contract: the March 2025 contract through March 14 and the June 2025 contract from March 17.", left=(0, 1, 2, 3))
h2("3.2 Processing the Exchange Feeds")
P("The raw data consists of network packet captures. Each feed is decoded, filtered to the required symbols and written to Parquet files, one folder per trading day, stored on Illinois Box. The Nasdaq files are parsed on a local computer and streamed directly from Box, which leaves the course\u2019s virtual machine free for the larger CME and IEX captures. The event study then loads one day at a time and saves two result files: one row per burst, and one row per burst, exchange and security.")
figure("pipeline", "Data Processing Pipeline", "Note: the local copy of the raw files is deleted after the result files for a day have been saved. Source: authors.")
P("The parsers went through two generations. The first was written in Python and then converted to single-threaded C++ programs for four symbols. The second, pcapkit, is the group\u2019s current toolkit and separates reading, book building, merging and writing into different threads. The original C++ programs are kept as a reference: an optimized version is accepted only if its output is identical byte for byte. Table 3 summarizes the main differences.")
tbl("Comparison of the Two Parser Generations", ["", "First generation (old_parse)", "Current toolkit (pcapkit)"], [          # SOURCE: pcapkit README and source headers, old_parse
    ["Language", "Python, then C++ with one thread per feed", "Multi-threaded C++ for CME and Nasdaq; Python (PyPy) for IEX"], ["Filtering", "By symbol, after a separate unpacking step", "CME packets are filtered by multicast channel before decoding (NQ is on channel 318); Nasdaq messages for other symbols are dropped undecoded"], ["Intermediate files", "Full CSV files, merged afterwards", "None; rows are piped directly into Parquet"],
    ["Output", "One merged file per day", "Separate tables for quotes and trades, depth, auction imbalance, cross prints and attributed orders (MPID)"], ["Symbols", "NQ, QQQ, TQQQ, SQQQ", "148 Nasdaq symbols, including all Nasdaq-100 securities; NQ and other contracts on its channel"], ["Restart", "Reuses parsed files still on disk", "Skips finished days and repeats incomplete ones"], ["Parallel work", "One thread per feed", "Up to 8 days at once, with up to 32 threads per CME parser"]], [1.15, 2.3, 3.5],
    "Source: project code and run logs; pcapkit documentation.", left=(0, 1, 2))
T1, T8, ND, SY1, SY2 = 2395, 2688, 8, 59, 148                                   # SOURCE: the team's timing comparison of pcapkit on the lab VM (screenshot, Nov 2026); 2,395 s = "~40 min" in the pcapkit README
P(f"The toolkit itself was also improved. Following feedback from Professor Lariviere, we revised pcapkit in November 2026. CME packets are now filtered by multicast channel before any decoding takes place. The first version kept only about three processor cores busy; the revised one works on up to {ND} days in parallel and uses up to 32 threads for each CME parser. We also added firm identifiers for attributed Nasdaq orders, the CME sending time, all Nasdaq-100 securities and the faster PyPy interpreter for IEX.")
tbl("Processing Time Before and After the Revision of pcapkit", ["", "First version", "Revised version"], [["Days processed together", "1", f"{ND}"], ["Total time", f"{T1:,} s ({T1 / 60:.0f} minutes)", f"{T8:,} s ({T8 / 60:.0f} minutes)"], ["Average time per day", f"{T1 / 60:.0f} minutes", f"{T8 / ND / 60:.1f} minutes"], ["Symbols", f"{SY1}", f"{SY2}"], ["CME contracts", "NQ", "NQ and others on its channel"], ["Throughput relative to first version", "1.0", f"{T1 * ND / T8:.1f}"]], [2.4, 2, 2],
    f"Note: the average for the revised version assumes that all {ND} days in the group were completed. Source: timings recorded by the group.")
P(f"The revised version processes a trading day every {T8 / ND / 60:.1f} minutes on average instead of every {T1 / 60:.0f}, about {T1 * ND / T8:.0f} times the throughput, while covering {SY2 / SY1:.1f} times as many symbols. The gain comes mainly from parallel work across days. A single day does not finish {T1 * ND / T8:.0f} times faster, because its CME order book has to be built in sequence. The CME files used in this study were produced with a later, simplified runner that keeps only ES and NQ and runs at low priority on the shared machine. It needs about 30 to 75 minutes per day.")
h2("3.3 Sample Period and Coverage")
P(f"The sample runs from February 3 to April 30, 2025, a period of {len(CAL)} trading days. It covers a mostly calm February, a volatile first half of March and the tariff-related selloff of early April. We search for bursts during regular equity trading hours, 09:30 to 16:00 New York time. Complete data is available for {len(DAYS)} days.")
if MISSING: P((f"The other {wd(len(MISSING))}, {miss_txt}, have no usable CME data. The gap lies in the original recordings and not in our processing: the raw folders for April 8 and April 9 are empty, and the recording for April 4 stops before the market opens. Nasdaq and IEX data exist for these days, but without NQ no bursts can be defined. We exclude them and do not interpolate any values. Because the missing days fall between April 4 and April 9, the most volatile part of the selloff is only partly represented." if {"20250404", "20250408", "20250409"} == set(MISSING) else f"The following days have no usable data and are excluded without interpolation: {miss_txt}."))
figure("coverage", "Data Coverage by Trading Day", "Note: shaded days are included in the sample. Source: authors.")
if MISSING:
    why = {}
    for d in MISSING: why.setdefault(WHY_MISSING.get(d, "Result files not available"), []).append(nice(d))
    tbl("Missing Trading Days", ["Day", "Reason"], [[" and ".join(v), k[0].upper() + k[1:]] for k, v in why.items()], [1.4, 4], "Source: project work log.", left=(0, 1))

# =================================================================== 4
h1("4. Methodology")
h2("4.1 Burst Detection")
P("Let <i>m</i>(<i>t</i>) be the NQ mid-price, the average of the best bid and best ask, at time <i>t</i>. Each time the mid-price changes, we compare it with its value <i>W</i> milliseconds earlier. The change is a trigger if")
eq(r"|\,m(t)-m(t-W)\,| \;\geq\; K")
P(f"with <i>W</i> = {W_MS} milliseconds and <i>K</i> = {K_PTS} index points, equal to ten price ticks. Triggers in the same direction that occur within {GAP_MS} milliseconds of one another are merged into a single burst, so that one large move is not counted several times. The burst starts at its first trigger, which we call time zero. Upward and downward bursts are processed separately. {fn('burst_definition')} illustrates the definition.")
P(f"Each burst also receives a label for market conditions. We count the updates of NQ, QQQ, TQQQ and SQQQ in the {Q_MS} milliseconds before the move began. A burst is quiet if there were at most {Q_MAX} updates and busy otherwise. The label is used for comparison only; busy bursts remain in the sample.")
P("A threshold of 2.5 points is demanding on a calm day and routine on a volatile one. As an alternative, we scale the threshold by the volatility of the previous trading day:")
eq(r"K_d^{\,vol} \;=\; 2.5 \times \dfrac{\sigma_{d-1}}{\sigma_{ref}}")
P(f"where \u03c3 is the standard deviation of one-second NQ mid-price changes during regular trading hours and the reference value is the average for February 12\u201314. The threshold is rounded to the nearest 0.25 points and uses only information available before the day begins. It ranges from {kvol.min():g} to {kvol.max():g} points. The fixed threshold is our main specification, and the scaled version serves as a robustness check.")
h2("4.2 Parameter Selection")
P(f"We began with a threshold of one point, which selected a large number of small moves. A grid search on February 3 showed the strongest ETF responses for windows of two to seven milliseconds and thresholds of two to three points, which led to the final values. We then confirmed them on the full sessions of February 12\u201314, where the rule finds {feb_ud[0]} upward and {feb_ud[1]} downward bursts with similar responses in both directions. Since these four days influenced the choice of parameters, Section 5.10 repeats the main results without them.")
figure("burst_definition", "Definition of a Burst", "Note: illustration with stylized prices. NQ has already moved by K points at time zero. Source: authors.")
tbl("Event Study Parameters", ["Parameter", "Meaning", "Value", "Rationale"], [["W", "Window for the NQ move", f"{W_MS} ms", "Captures sudden moves and excludes gradual drift"], ["K", "Minimum NQ move", f"{K_PTS} points", "Ten ticks; well above ordinary quote changes"], ["Gap", "Maximum time between merged triggers", f"{GAP_MS} ms", "Counts one large move once"], ["Q", "Quiet window before the move", f"{Q_MS} ms", "Measures activity just before the burst"], ["M", "Maximum updates in a quiet window", f"{Q_MAX}", "Separates quiet from busy markets"]], [.9, 2.5, .95, 2.9], "Source: authors.", left=(0, 1, 2, 3))
h2("4.3 Measuring the Response")
P("For security <i>i</i> and burst <i>b</i> starting at <i>t<sub>b</sub></i>, the response at horizon <i>h</i> is the mid-price change from just before the burst, in basis points:")
eq(r"r_{i,b}(h) \;=\; 10^4 \times s_i\, d_b \times \dfrac{p_i(t_b+h)-p_i(t_b-W)}{p_i(t_b-W)}")
P("where <i>d<sub>b</sub></i> is +1 for an upward and \u22121 for a downward burst, and <i>s<sub>i</sub></i> is \u22121 for SQQQ and +1 for all other securities. A positive value therefore always means a move in the direction implied by NQ. We measure the response at 15 horizons between 0 and 250 milliseconds. The first reaction is the time from the burst start to the first mid-price change in the implied direction.")
P("To relate the response to the size of the NQ move, we estimate the pass-through regression")
eq(r"R_{i,b}(h) \;=\; \alpha_i(h) + \beta_i(h)\,R_{NQ,b}(h) + \varepsilon_{i,b}(h)")
P(f"where <i>R</i> denotes the actual price change in bps, without the direction multipliers. If an ETF reflected the NQ move completely, \u03b2 would equal its leverage: 1 for QQQ, 3 for TQQQ and \u22123 for SQQQ.")
P(f"For the reaction order, we rank the seven securities by their first reaction on each burst. A security that does not react within {CUT} milliseconds is assigned to a separate category, and ties share the better rank. Two statistics describe how systematic the order is. The first is the entropy of the positions,")
eq(r"E_i \;=\; -\sum_{k=1}^{7} p_{i,k}\,\log_2 p_{i,k}")
P(f"where <i>p<sub>i,k</sub></i> is the share of bursts in which security <i>i</i> reacts in position <i>k</i>. Entropy is zero when the position never changes and {np.log2(7):.2f} bits when all positions are equally likely. The second is Kendall\u2019s coefficient of concordance <i>W</i>, adjusted for ties, which measures the agreement between the complete rankings of different bursts and lies between zero and one.")
h2("4.4 Control Sample and Statistical Inference")
P("Active securities change price frequently, so some will appear to react quickly by chance. We therefore repeat each measurement at random times. For every burst, up to a limit of 1,000 per day, we draw one time within five minutes of the burst and at least half a second away from any other burst. The control sample shares the time of day and general market conditions of the bursts but not the NQ move.")
P(f"Bursts are very unevenly distributed across days: {pc(top.sum() / N)} of them occur on only three days in April. Pooling all observations would let these days determine the results. Unless stated otherwise, we calculate each statistic separately for every day and then average across days, or report the median day for reaction times. Regressions weight observations so that each day has the same total weight, and standard errors are clustered by day. Confidence intervals for averages are obtained by resampling whole days with replacement 10,000 times.")
h2("4.5 Data Validation")
P("The checks in Table " + str(ntab[0] + 1) + " are repeated each time the report is generated. The detection rule, the burst counts and an independent earlier run of the first hour of February 3 all agree. The average TQQQ response at random times is close to zero, which indicates that the measurement itself does not create a spurious response.")
tbl("Validation Checks", ["Check", "Result"], [[f"Bursts that meet the {K_PTS}-point threshold in the stated direction and trading hours", f"{pc(min(chk_thr, chk_sign, chk_time))} of {N:,}"], ["Duplicate observations", f"{dup}"], ["Days on which burst counts match the processing log", f"{log_ok} of {len(log_days)}"], ["First hour of February 3, upward / downward bursts (original study: 157 / 134)", f"{h1_ud[0]} / {h1_ud[1]}"],
    ["Mean TQQQ response after 100 ms, random times", f"{curve_rnd.loc['TQQQ', 100]:+.2f} bps"], ["Mean TQQQ response after 100 ms, bursts", f"{curve.loc['TQQQ', 100]:+.2f} bps"], ["Bursts where NQ remains beyond its starting price after 100 ms", pc(kept)]], [4.6, 1.6], SRC)

# =================================================================== 5
h1("5. Results")
h2("5.1 Frequency and Timing of Bursts")
P(f"We identify {N:,} bursts, of which {N_UP:,} are upward and {N_DN:,} downward. The median day has {med_day:.0f}. The range is wide, from {per_day.min()} on {nice(lo_day)} to {per_day.max():,} on {nice(hi_day)}. A fixed threshold responds strongly to volatility, as the upper panel of {fn('bursts_per_day')} shows, and the near balance between upward and downward bursts holds even during the April selloff.")
P(f"Scaling the threshold makes the daily counts more even, from {vol_day.min()} to {vol_day.max():,} with a median of {vol_day.median():.0f}. The adjustment reacts with a delay of one day, however. After the extreme session of {nice(hi_day)}, the threshold rose to {kvol.max():g} points and only {vol_day[kvol.idxmax()]} bursts qualified on {nice(kvol.idxmax())}, although that day was itself very active under the fixed rule.")
figure("bursts_per_day", "Bursts per Day and the Volatility-Scaled Threshold", f"Note: upper panel uses a logarithmic scale. The scaled threshold is not defined on {nice(CAL[0])}, the first day of the sample. {SRC}", .84)
P(f"Within the day, bursts are concentrated near the open. The first hour contains {tod[0] + tod[1]:.0f}% of the bursts in {100 * 2 / 13:.0f}% of the session. The busiest half hour is 10:00 to 10:30, ahead of the opening half hour, and a second, smaller peak occurs in the last 30 minutes. Section 6 shows that a single minute accounts for much of the 10:00 peak.")
figure("time_of_day", "Distribution of Bursts over the Trading Day", f"Note: average share of each day\u2019s bursts per half hour, with equal weight per day. {SRC}")
h2("5.2 Size and Length of Bursts")
P(f"Most bursts only just exceed the threshold. At detection, {s1[0] + s1[1]:.0f}% are smaller than three points, and only {s1[6] + s1[7]:.0f}% reach six points or more. The largest is {F['size'].max():.2f} points; Section 6.3 discusses this case. About {s2[0]:.0f}% of bursts consist of a single trigger, meaning that NQ jumped by the full amount and did not continue at the same pace, while {s2[3] + s2[4] + s2[5] + s2[6]:.0f}% contain five or more.")
figure("burst_size", "Size and Length of Bursts", f"Note: averages over days. Length is expressed in triggers because the result files do not store the end time of a burst. {SRC}")
h2("5.3 Price Response")
P(f"{fn('catch_up')} shows the central result. When the burst is detected, NQ has moved {C['NQ', 0]:.1f} bps while the ETFs and stocks have barely moved. Little happens for about four milliseconds. Prices then adjust rapidly, and most of the response is complete after 10 to 20 milliseconds. NQ itself does not revert: {pc(kept)} of bursts remain beyond their starting price after 100 milliseconds, so it is the ETFs that adjust toward NQ.")
figure("catch_up", "Average Price Response to an NQ Burst on Nasdaq", f"Note: mean response in the direction implied by NQ; the sign of SQQQ is reversed. The dotted line marks {LIGHT_MS:.1f} ms, the travel time of light from Aurora, Illinois, to Carteret, New Jersey. The horizontal axis is linear up to 10 ms and logarithmic beyond. {SRC}")
tbl("Mean Price Response by Horizon (bps)", ["Symbol", "0 ms", "2 ms", "4 ms", "6 ms", "10 ms", "100 ms", "250 ms", "t-stat., 100 ms"], [[s] + [f"{mv_m.loc[s, f'b{k}']:.2f}" for k in (0, 2, 4, 6, 10, 100, 250)] + [f"{mv_m.loc[s, 'b100'] / mv_se.loc[s, 'b100']:.1f}"] for s in SYM], [1, 1, 1, 1, 1, 1, 1, 1, 1.35], f"Note: averages of daily means for {len(DAYS)} days. The t-statistic uses the variation of the daily means. {SRC}")
P(f"The ranking by size follows leverage. After 250 milliseconds QQQ has moved {C['QQQ', 250]:.2f} bps, and TQQQ and SQQQ {C['TQQQ', 250]:.2f} and {C['SQQQ', 250]:.2f} bps, close to three times as much. The single-stock ETFs continue to adjust for longer. TSLL moves from {C['TSLL', 10]:.2f} bps after 10 milliseconds to {C['TSLL', 250]:.2f} after 250, so only {100 * C['TSLL', 10] / C['TSLL', 250]:.0f}% of its response is complete at the point where TQQQ has reached {100 * C['TQQQ', 10] / C['TQQQ', 250]:.0f}%.")
ud_t = ud_d["mean"] / ud_d["sem"]; ud_sig = [s for s in SYM if abs(ud_t[s]) >= 2]
P(f"The response depends little on direction. For TQQQ, upward bursts produce {ud_m.loc['TQQQ', 1]:.2f} bps and downward bursts {ud_m.loc['TQQQ', -1]:.2f} bps after 100 milliseconds, and the difference is not statistically significant. " + ("The same holds for the other six securities" if not ud_sig else f"The same holds for the other securities except {' and '.join(ud_sig)}, where the difference is just significant at the 5% level (t = {ud_t[ud_sig[0]]:.1f}). With seven securities tested, one result of this size can easily occur by chance") + " (Appendix B, Table B-2).")
h2("5.4 Pass-Through and Leverage")
P("Average responses do not show whether larger NQ moves lead to proportionally larger ETF moves. Table " + str(ntab[0] + 1) + " reports the pass-through regression of equation (4), which relates the two burst by burst.")
tbl("Pass-Through of NQ Moves", ["Symbol", "\u03b2, 10 ms", "Std. error", "R\u00b2", "\u03b2, 100 ms", "Std. error", "R\u00b2", "Leverage", "Share of leverage"], [[s, f"{B10.b[s]:.2f}", f"({B10.se[s]:.3f})", f"{B10.r2[s]:.2f}", f"{B100.b[s]:.2f}", f"({B100.se[s]:.3f})", f"{B100.r2[s]:.2f}", {"QQQ": "1", "TQQQ": "3", "SQQQ": "-3"}.get(s, "n/a"), pc(B100.b[s] / LV[s]) if s in LV else "n/a"] for s in SYM], [.95, 1, 1, .7, 1.1, 1, .7, 1.05, 1.15], f"Note: weighted least squares with equal weight per day; standard errors clustered by day in parentheses; {N:,} bursts. Intercepts are close to zero and not shown. {SRC}")
P(f"After 100 milliseconds, the coefficients are {B100.b['QQQ']:.2f} for QQQ, {B100.b['TQQQ']:.2f} for TQQQ and {B100.b['SQQQ']:.2f} for SQQQ. Expressed as a share of stated leverage, the three funds are nearly identical at {pc(B100.b['QQQ'] / 1)}, {pc(B100.b['TQQQ'] / 3)} and {pc(B100.b['SQQQ'] / -3)}. Differences between funds with the same index but very different leverage and direction would point to fund-specific frictions, and we find none of economic importance. {fn('pass_through')} shows that the three lines move together at every horizon.")
figure("pass_through", "Pass-Through by Horizon for the Index ETFs", f"Note: left panel divides the coefficient by the stated leverage of the fund; shaded areas are 95% confidence intervals. The dotted line marks {LIGHT_MS:.1f} ms. {SRC}")
P(f"Pass-through is statistically below one, and remains at {pc(B250.b['QQQ'])} for QQQ after 250 milliseconds. Two explanations are plausible. By construction, we select moments when the NQ mid-price has just jumped, so some of the move reflects temporary pressure in the futures book that ETF traders do not fully follow. In addition, the NQ move is measured with noise, which biases the coefficient toward zero. The R\u00b2 of {B100.r2['QQQ']:.2f} for QQQ shows that, despite the short horizon, NQ explains most of the variation in the ETF response.")
P(f"The results for single stocks are also consistent with economic intuition. NVDA and TSLA move about {B100.b['NVDA']:.2f} and {B100.b['TSLA']:.2f} bps for each basis point in NQ, as expected for stocks with above-average sensitivity to the index. Their leveraged ETFs have coefficients of {B100.b['NVDL']:.2f} and {B100.b['TSLL']:.2f}, or {B100.b['NVDL'] / B100.b['NVDA']:.1f} and {B100.b['TSLL'] / B100.b['TSLA']:.1f} times the coefficient of the underlying stock, close to their stated 2x leverage.")
h2("5.5 Speed of Adjustment")
P(f"Table {ntab[0] + 1} reports how often and how fast each security reacts. QQQ reacts within 100 milliseconds in {pc(react['nas']['QQQ'])} of bursts, compared with {pc(react['rnd']['QQQ'])} at random times, and its median first reaction takes {fm['QQQ']:.1f} milliseconds instead of {fr['QQQ']:.0f}. For every security, reactions after bursts are at least {(fr / fm).min():.0f} times faster than at random times.")
tbl("First Reaction on Nasdaq", ["Symbol", "Reacts within 100 ms, bursts", "Reacts within 100 ms, random", "Median first reaction, bursts", "Median first reaction, random"], [[s, pc(react["nas"][s]), pc(react["rnd"][s]), f"{fm[s]:.1f} ms", f"{fr[s]:.0f} ms"] for s in SYM], [.9, 1.5, 1.5, 1.5, 1.5], f"Note: the first reaction is the first mid-price change in the implied direction. Medians are calculated per day from reactions within 250 ms; the table shows the median day. {SRC}")
P(f"The first reaction may be a small quote change. A more demanding measure is the time until a security has completed half of its 250-millisecond move, shown in {fn('ladder_all_days')}. The index ETFs need about {half_med[['QQQ', 'TQQQ', 'SQQQ']].min():.1f} to {half_med[['QQQ', 'TQQQ', 'SQQQ']].max():.1f} milliseconds. NVDA follows at {half_med['NVDA']:.1f}, and TSLL is the slowest at {half_med['TSLL']:.1f}. In both stock pairs, the leveraged ETF lags its own underlying stock, which suggests a second step of transmission from NQ to the stock and from the stock to its ETF.")
P(f"These delays can be compared with a physical limit. The distance between the CME data center in Aurora and the Nasdaq data center in Carteret is about {LIGHT_KM:,.0f} kilometers, which light covers in {LIGHT_MS:.1f} milliseconds. The half-adjustment time of the index ETFs is only about {half_med[['QQQ', 'TQQQ', 'SQQQ']].min() - LIGHT_MS:.0f} millisecond longer. By this measure, distance accounts for most of the delay, and the time that market participants need to process the signal and update their quotes accounts for little.")
figure("ladder_all_days", "Time to Half of the Price Adjustment", f"Note: bars show the median day and lines the interquartile range across days. The dashed line marks {LIGHT_MS:.1f} ms. Only bursts whose 250 ms response has the expected sign are included. {SRC}")
P(f"The first-reaction times need more careful interpretation, since {pc(early['QQQ'])} of QQQ\u2019s first reactions come less than 4 milliseconds after time zero. A signal sent from Aurora at time zero could not have arrived by then. Time zero is the moment at which the {K_PTS}-point threshold is crossed, however, and NQ may have started to move up to {W_MS} milliseconds earlier. Some early reactions also reflect news that reaches both markets independently, and small differences between exchange clocks cannot be excluded.")
h2("5.6 What Determines the Size of the Response")
P(f"We regress the response after 100 milliseconds on characteristics of the burst that are known when it is detected. Table {ntab[0] + 1} shows the results for QQQ and TQQQ.")
star = lambda t: "***" if abs(t) > 2.67 else "**" if abs(t) > 2.0 else "*" if abs(t) > 1.67 else ""
tbl("Determinants of the ETF Response After 100 Milliseconds (bps)", ["Variable", "QQQ coefficient", "t-statistic", "TQQQ coefficient", "t-statistic"], [[n_] + [x for s in ("QQQ", "TQQQ") for x in (f"{DET[s][0][i]:.2f}{star(dt_(s, i))}", f"{dt_(s, i):.1f}")] for i, n_ in enumerate(DETN)] + [["R\u00b2", f"{DET['QQQ'][2]:.2f}", "", f"{DET['TQQQ'][2]:.2f}", ""], ["Observations", f"{DET['QQQ'][3]:,}", "", f"{DET['TQQQ'][3]:,}", ""]], [2.5, 1.3, 1, 1.35, 1],
    f"Note: weighted least squares with equal weight per day and standard errors clustered by day ({len(DAYS)} clusters). ***, ** and * denote significance at the 1%, 5% and 10% level. The base case is a downward, busy burst between 10:01 and 15:30. {SRC}")
P(f"Three results stand out. First, the size of the burst matters: each additional basis point in NQ at detection adds {DET['TQQQ'][0][1]:.2f} bps to the TQQQ response. Second, the response is {DET['TQQQ'][0][2]:.2f} bps larger when the market was quiet beforehand. This supports our reading of quiet bursts as new information, whereas a burst in an already active market is more likely to be partly reflected in ETF prices. In simple averages, TQQQ moves {tq_quiet[True]:.1f} bps after quiet and {tq_quiet[False]:.1f} bps after busy bursts.")
P(f"Third, the response is {abs(DET['TQQQ'][0][5]):.2f} bps smaller for bursts in the 10:00 minute. At scheduled releases, traders in both markets receive the same news at the same time, so ETF prices do not need to wait for NQ. The direction of a burst has no significant effect. The R\u00b2 of {DET['TQQQ'][2]:.2f} is modest, which means that most of the variation between individual bursts cannot be predicted from these characteristics at the time of detection.")
h2("5.7 Order of Reactions")
P(f"{fn('hit_order')} returns to the question that motivated the project. On Nasdaq, QQQ reacts first in {pc(H['nas'][0, 0])} of bursts and TQQQ in {pc(H['nas'][1, 0])}. NVDA and SQQQ usually take the middle positions, followed by TSLA and NVDL, and TSLL is last or does not react within 100 milliseconds in {pc(H['nas'][6, 6] + H['nas'][6, 7])} of cases. The pattern runs along the diagonal but is far from the sharp line that a fixed sequence would produce.")
figure("hit_order", "Position of the First Reaction (% of events)", f"Note: each row sums to approximately 100. \u201cNone\u201d means no reaction within {CUT} ms. Mean entropy of positions: {ENT['nas']:.2f} bits (Nasdaq, bursts), {ENT['rnd']:.2f} (Nasdaq, random times) and {ENT['iex']:.2f} (IEX, bursts), against a maximum of {np.log2(7):.2f}. {SRC}")
P(f"Entropy alone is not sufficient evidence of a systematic order. It is {ENT['nas']:.2f} bits after bursts and {ENT['rnd']:.2f} bits at random times, because securities with frequent quote updates tend to come first in either case. This is an important qualification that we would have missed without the control sample.")
P(f"Comparing complete rankings is more informative. In the {ORD['n']:,} bursts where all seven securities react within 100 milliseconds, Kendall\u2019s <i>W</i> averages {ORD['W'].mean():.2f} across days. At random times it is {ORDR['W'].mean():.2f}, although only {ORDR['n']} random events have seven reactions, so this comparison is less precise. The average ranks run from {ORD['rank'].min():.1f} for {ORD['rank'].idxmin()} to {ORD['rank'].max():.1f} for {ORD['rank'].idxmax()}. Pairwise comparisons in Appendix B show, for example, that QQQ reacts before TQQQ in {ORD['pair'].loc['QQQ', 'TQQQ']:.0f}% and before TSLL in {ORD['pair'].loc['QQQ', 'TSLL']:.0f}% of the bursts in which one clearly precedes the other.")
P("We conclude that the market has a preferred sequence that broadly follows trading activity and proximity to the index, but individual bursts deviate from it often. Seven securities are too few to separate these two influences, so Section 7.4 returns to the question with 99 stocks. Several traders with different strategies and connections are responding at the same time, and a single participant working through a fixed list of symbols would leave a much sharper pattern.")
h2("5.8 Nasdaq and IEX")
P(f"The same securities trade on both equity exchanges in our sample, so each burst allows a direct comparison. Table {ntab[0] + 1} reports how often a security reacts on each exchange and which one moves first.")
tbl("Reactions to the Same Burst on Nasdaq and IEX", ["Symbol", "Usable IEX quote", "Reacts within 100 ms, Nasdaq", "Reacts within 100 ms, IEX", "Median IEX delay", "Nasdaq first"], [[s, pc(iex_cov[s]), pc(react["nas"][s]), pc(react["iex"][s]), f"{iex_gap[s]:.2f} ms", pc(nas_first[s])] for s in SYM], [.8, 1.1, 1.4, 1.4, 1.2, 1], f"Note: a usable quote is no wider than 20 bps just before the burst. The last two columns include only bursts with a reaction on both exchanges. {SRC}")
P(f"When a security reacts on both exchanges, Nasdaq moves first in {pc(nas_first.min())} to {pc(nas_first.max())} of cases. For the index ETFs the median difference is only {iex_gap[['QQQ', 'TQQQ', 'SQQQ']].min():.2f} to {iex_gap[['QQQ', 'TQQQ', 'SQQQ']].max():.2f} milliseconds. Part of this gap is built into the design of IEX, which delays incoming orders by 350 microseconds (SEC, 2024). The measured difference is therefore close to what one would expect even if traders sent their orders to both exchanges simultaneously.")
P(f"IEX results should be given less weight for TSLA and NVDL, where a usable quote existed in only {pc(iex_cov['TSLA'])} and {pc(iex_cov['NVDL'])} of bursts.")
h2("5.9 Order Flow")
P("Prices can adjust because market makers change their quotes or because traders buy and sell at the old ones. To distinguish between the two, we calculate net order flow, defined as buyer-initiated minus seller-initiated volume divided by their sum, with the sign set so that a positive value means trading in the direction implied by NQ.")
tbl("Net Order Flow on Nasdaq Around Bursts", ["Symbol", "\u2212100 to 0 ms", "0 to 5 ms", "5 to 10 ms", "10 to 50 ms", "50 to 100 ms"], [[s] + [f"{imb.loc[s, w]:+.0f}%" for w in WIN] for s in SYM], [1, 1.2, 1, 1, 1.1, 1.1], f"Note: +100% means that all volume was traded in the direction implied by NQ and 0% that it was balanced. {SRC}")
P(f"Order flow turns sharply at the burst. In the 100 milliseconds before, volume leans against the coming move, by {-imb[WIN[0]].max():.0f}% to {-imb[WIN[0]].min():.0f}%. In the first ten milliseconds, net order flow is between {imb[['0to5', '5to10']].min().min():+.0f}% and {imb[['0to5', '5to10']].max().max():+.0f}% in the direction of the burst, and the imbalance fades within 100 milliseconds. The ETFs are thus not only requoted. Aggressive orders trade against resting quotes that have not yet been updated, which is the adverse selection that Budish, Cramton and Shim (2015) describe.")
h2("5.10 Stability and Robustness")
h3("Stability over Time")
early_w, late_w = ORD["W"][[d for d in ORD["W"].index if d < "20250403"]].mean(), ORD["W"][[d for d in ORD["W"].index if "20250403" <= d <= "20250411"]].mean()
P(f"{fn('order_by_day')} plots the reaction time and the consistency of the order for each day. QQQ and TQQQ react at a stable speed and are, if anything, faster on the most active days. TSLL is the exception: its median reaction rose from {first_day.TSLL[[d for d in DAYS if d < '20250301']].median():.1f} milliseconds in February to {first_day.TSLL[[d for d in DAYS if d >= '20250401']].median():.1f} in April. The reaction order was at least as consistent during the selloff, with an average <i>W</i> of {late_w:.2f} between April 3 and April 11 compared with {early_w:.2f} before.")
figure("order_by_day", "Reaction Time and Consistency of the Order by Day", f"Note: Kendall\u2019s W uses bursts in which all seven securities react within {CUT} ms. The dotted line marks {LIGHT_MS:.1f} ms. {SRC}")
h3("Pilot Week Compared with the Full Sample")
P(f"We developed and tested the processing pipeline on the week of March 3 to March 7. With a median of {per_day[PIL_DAYS].median():.0f} bursts per day, that week was {per_day[PIL_DAYS].median() / med_day:.1f} times as active as the median day of the full sample, and first reactions were slightly faster ({fn('pilot_vs_all')}). The main conclusions are the same. In the pilot week, QQQ was first in {pc(pil_grid[0, 0])} of bursts and TQQQ moved {pil_tq:.1f} bps after 100 milliseconds, compared with {pc(H['nas'][0, 0])} and {C['TQQQ', 100]:.1f} bps overall.")
figure("pilot_vs_all", "First Reaction in the Pilot Week and the Full Sample", f"Note: median first reaction per day, then the median across days. {SRC}")
h3("Alternative Samples and Thresholds")
P(f"Table {ntab[0] + 1} repeats the main measures for four alternatives. Excluding the four February days used to select the parameters changes no estimate by more than {math.ceil(100 * rob_dev)}%. Excluding the three most active days has a similarly small effect. We also restrict the sample to isolated bursts, with no other burst starting within 250 milliseconds before or after. These are {pc(len(iso) / N)} of all bursts, and they show a slightly larger response, so overlapping windows do not create our results.")
med_ = lambda c: "median" in c
tbl("Robustness of the Main Results", ["Measure", "Full sample", "95% interval", "Without tuning days", "Without 3 busiest days", "Isolated bursts", "Scaled threshold"], [[c, f"{ms_avg(MS_)[c]:.2f}" if "%" not in c else f"{ms_avg(MS_)[c]:.0f}", " to ".join((f"{q:.2f}" if "%" not in c else f"{q:.0f}") for q in ms_ci(MS_[c], med_(c)))] + [(f"{ms_avg(v)[c]:.2f}" if "%" not in c else f"{ms_avg(v)[c]:.0f}") for v in (MS_.loc[no4], MS_.loc[no3], MSI, MSV)] for c in MS_], [2.75, .8, 1.2, .9, .95, .9, .95], f"Note: reaction times are medians across days, other measures are means across days. Intervals are based on 10,000 resamples of days. {SRC}")
P(f"With the volatility-scaled threshold the responses in bps are larger because the threshold is higher on most days. The timing and order are almost unchanged: QQQ is first in {ms_avg(MSV)['QQQ reacts first (% of bursts)']:.0f}% of bursts with the scaled threshold and {ms_avg(MS_)['QQQ reacts first (% of bursts)']:.0f}% with the fixed one.")

# =================================================================== 6
h1("6. Bursts, News and Trading Pauses")
h2("6.1 Scheduled Announcements")
P(f"{fn('minutes')} shows the distribution of bursts by minute. One minute dominates. The minute beginning at 10:00 contains {min_share['10:00']:.1f}% of an average day\u2019s bursts, while an even distribution would give {100 / 390:.2f}%. The next most active minutes, at 15:50 and 15:54, contain about {min_share[['15:50', '15:54']].mean():.1f}% each and fall in the period when traders prepare for the closing auction.")
figure("minutes", "Distribution of Bursts by Minute", f"Note: average share of each day\u2019s bursts in the 390 minutes of the trading session, with equal weight per day. {SRC}")
P(f"Ten o\u2019clock is the standard release time for several U.S. indicators, including the ISM surveys and the University of Michigan consumer sentiment index. We examined the most active minutes and largest bursts in our sample and compared them with public news records. Table {ntab[0] + 1} lists eight cases in which the timing matches a known event.")
tbl("Burst Activity at Eight News Events", ["Date", "Minute", "Event", "Bursts in minute", "Daily average per minute", "Largest burst (points)"], [[nice(d), m, w, f"{n}", f"{a:.1f}", f"{z:+.2f}"] for d, m, w, n, a, z in ev_rows], [.75, .75, 2.9, .95, 1.15, 1.15], f"Note: events were identified after observing the burst activity, so the table documents coincidence in time and is not a test of causality. Source: authors\u2019 calculations; event times from the sources listed in Appendix E.", left=(0, 1, 2))
P(f"On March 19, {next(n for d, m, w, n, a, z in ev_rows if d == '20250319')} of the day\u2019s {per_day.get('20250319', 0)} bursts occurred in the minute of the Federal Reserve\u2019s rate decision. Activity is therefore not only higher on news days but compressed into a very short time. The response of the ETFs is also different. During the eight event minutes, TQQQ moves {evr['TQQQ', True]:.1f} bps per burst after 100 milliseconds, compared with {evr['TQQQ', False]:.1f} bps in the rest of the same days. This agrees with the regression evidence in Section 5.6 that NQ has less of an informational lead when news is public.")
if "20250407" in FILES:
    h2("6.2 Case Study: April 7, 2025")
    P(f"The most active day in the sample shows how bursts develop around unscheduled news. A report that the administration was considering a 90-day pause in tariffs first appeared on social media at 10:11 and was repeated on television within minutes. The report was false. According to PolitiFact (2025), prices had already started to rise at 10:09, and CNBC reported the White House denial at 10:33.")
    figure("apr7", "NQ Price and Burst Activity on April 7, 2025", "Note: the price is the NQ mid-price immediately before each burst. Source: authors\u2019 calculations; event times from PolitiFact (2025).")
    P(f"NQ rose from about {a7_lo:,.0f} at 10:09 to {a7_hi:,.0f} at {a7_t}, a gain of {100 * (a7_hi / a7_lo - 1):.1f}% in eight minutes, and had returned to about {a7_end:,.0f} by 10:30. Most of the reversal therefore took place before the official denial was reported. In the 22 minutes from 10:09 to 10:30 we count {a7_n:,} bursts, more than {int((per_day < a7_n).sum())} of the {len(DAYS)} days in our sample recorded in a full session. Activity stayed high as the price fell, which shows that bursts reflect disagreement and uncertainty as much as the direction of the market.")
h2("6.3 Trading Pauses in NQ" if "20250407" in FILES else "6.2 Trading Pauses in NQ")
P(f"While reviewing the largest bursts, we found a pattern that we had not anticipated. {wd(n_top_stop).capitalize()} of the four largest begin between 5.00 and 5.01 seconds after the previous burst, and NQ shows no update at all in the {Q_MS} milliseconds before them. The fourth, on February 7, also follows a period of silence and starts five seconds after the 10:00 data release. Table {ntab[0] + 1} lists all bursts with this combination of features.")
tbl("Bursts That Begin Five Seconds After the Previous Burst", ["Date", "Time (ET)", "NQ move (points)", "Seconds since previous burst", "NQ updates in prior 20 ms", "NQ after 100 ms (bps)", "TQQQ after 100 ms (bps)"], [[nice(q.day), q.time_et[:12], f"{q['size'] * q.dir:+.2f}", f"{q.since:.3f}", f"{int(q.nq_pre)}", f"{q.nq100:+.1f}", f"{q.b100:+.1f}"] for _, q in stop.iterrows()], [.75, 1.2, 1, 1.15, 1.1, 1.05, 1.1], f"Note: includes bursts 4.99 to 5.03 seconds after the previous burst with no NQ update in the 20 ms before. The last two columns are in the direction of the NQ move. {SRC}", left=(0, 1))
P("The most likely explanation is CME\u2019s Velocity Logic, a mechanism that briefly halts matching in a contract when its price moves too far in a short time (CME Group, 2025a). Orders accumulate during the pause, and when trading resumes the mid-price jumps to the new level in a single step. Our algorithm records this step as a very large burst.")
P(f"The response of TQQQ supports this interpretation. A fund with three times leverage and the pass-through estimated in Section 5.4 would normally move by at least {math.floor(B100.b['TQQQ'] * stop.nq100.min()):.0f} bps after jumps of this size. Instead it moves between {stop.b100.min():.0f} and {stop.b100.max():+.0f} bps. A probable reason is that the ETF continued to trade while NQ was paused and had already reached the new price. If so, the usual lead of the futures market was temporarily reversed, and price discovery moved to the ETFs. We cannot confirm the pauses from our files, which do not include CME\u2019s trading status messages, but Section 7.5 provides additional evidence for April 10.".replace("between -", "between \u2212"))

# =================================================================== 7
h1("7. Extension: Sector Responses on Volatile Days")
h2("7.1 Motivation and Sample")
P("The preceding sections leave two questions open. Section 5.7 suggests that the reaction order follows trading activity, but seven closely related securities cannot show whether activity or the type of security is responsible. Section 6.3 suggests that price discovery moves to the ETFs when NQ pauses, but rests on four bursts. We address both questions with a much wider set of stocks on a small number of days.")
P(f"The sample consists of the {len(s_act)} other operating companies in our Nasdaq files, assigned to ten sector groups (Appendix B, Table B-5). Semiconductors and hardware form one group of {int((s_act.sector == SEMI).sum())} stocks. Financials contain only two stocks, so their results are illustrative. We select two days for each of three market regimes. Bear and bull days are volatile days on which the Nasdaq Composite fell or rose strongly from close to close, and normal days are quiet days with few bursts. Table {ntab[0] + 1} lists them. The bursts are those of the main study, {s_n:,} in total. The two normal days contribute only {int(s_day.bursts[['20250214', '20250218']].sum())}, and we treat their results as indicative.")
P(f"April 23 was also a strong day for the index, but NQ rose before the open, starting {s_day.open_vs_prior_close['20250423']:.1f}% above its level at 16:00 on the previous day, and then fell {abs(s_day.nq_return['20250423']):.1f}% during trading hours. Its bursts would not represent a rising market, so we use April 22 instead.")
tbl("Days Selected for the Sector Analysis", ["Day", "Regime", "Main events", "Nasdaq Composite", "NQ, 09:30\u201316:00", "Bursts"], [[nice(d), s_day.regime[d].capitalize(), x, c, f"{s_day.nq_return[d]:+.1f}%", f"{int(s_day.bursts[d]):,}"] for d, x, c in (("20250403", "First session after the tariff announcement of April 2", "\u22126.0%"), ("20250410", "Tariff on Chinese goods confirmed at 145%; 30-year Treasury auction", "\u22124.3%"), ("20250411", "White House optimistic about a trade deal with China", "+2.1%"), ("20250422", "Treasury Secretary expects the trade dispute with China to ease", "+2.7%"), ("20250214", "No major release during trading hours", "n/a"), ("20250218", "No major release during trading hours", "n/a"))], [.6, .75, 3.1, 1.05, 1.05, .7], "Note: Nasdaq Composite = change from the previous close, which defines the regime of volatile days. The change in NQ covers regular trading hours only. Source: news reports listed in Appendix E; authors\u2019 calculations.", left=(0, 1, 2))
h2("7.2 Measuring Sector Responses")
P("The first reaction \u03c4 of each stock is defined as in Section 4.3 and measured with Nasdaq quotes. We leave out a stock for a burst if its quote is wider than 20 bps or has not been updated for 30 seconds. Each sector <i>s</i> with <i>n</i> usable stocks is then described by two measures:")
eq(r"\mathrm{Breadth}_{s,b} \;=\; \frac{1}{n}\sum_{i \in s} \mathbf{1}\left[\tau_{i,b} \leq 100\right], \qquad \mathrm{Hit\ time}_{s,b} \;=\; \tau_{(k),b}, \quad k = \lceil n/2 \rceil")
P("Breadth is the share of stocks that react within 100 milliseconds. The hit time is the time, in milliseconds, at which half of them have reacted; if fewer than half react, the sector is not hit. A single active stock therefore cannot make a whole sector appear fast. We require at least three usable stocks per burst, or two for Financials, and rank the sectors within each burst by hit time.")
P("Every burst is paired with one random time in the same half hour. As in the main study, each statistic is calculated per day and then averaged, because April 10 alone contains more than half of the bursts. With six days, resampling whole days is not informative. We therefore test differences between sectors within each day, with standard errors clustered by five-minute interval.")
h2("7.3 Which Sectors Respond First")
P(f"{fn('sector_order')} shows the position of each sector by regime. QQQ moves before every sector in {sp_('bear', 'QQQ', 'first')} of bursts on bear days and {sp_('bull', 'QQQ', 'first')} on bull days. Financials are often first among the sectors, but with two stocks a single reaction is enough. Among the other nine, semiconductors and hardware are first in {sp_('bear', SEMI, 'first_without_financials')} of bursts on bear days, {sp_('bull', SEMI, 'first_without_financials')} on bull days and {sp_('normal', SEMI, 'first_without_financials')} on normal days, more often than any other sector on each of the six days.")
figure("sector_order", "Position of Each Sector After a Burst (% of events)", f"Note: averages over the days of a regime. \u201cNone\u201d means that fewer than half of the stocks react within {CUT} ms. The last row shows where QQQ would stand among the sectors. {SRC}")
P(f"Most bursts do not reach the whole market. Staples, health care, industrials, utilities and the remaining stocks are hit in fewer than 30% of bursts on volatile days. Table {ntab[0] + 1} shows the same gradient in breadth, speed and size. Semiconductors exceed every other sector in breadth, apart from Financials, by {dlo:.0f} to {dhi:.0f} percentage points on each day, and the smallest t-statistic is {tmin:.1f} (Appendix B, Table B-6).")
tbl("Sector Responses by Market Regime", ["Sector"] + [f"{x}, {k}" for x in ("Breadth (%)", "Hit time (ms)", "Size (bps)") for k in REG], [[SN[x]] + [f"{100 * sb(k, x, 'breadth'):.0f} ({100 * sb(k, x, 'breadth', 'random'):.0f})" for k in REG] + [f"{sb(k, x, 'median_hit_ms'):.0f}" for k in REG] + [f"{sb(k, x, 'raw100'):.2f}" for k in REG] for x in SO], [1.75] + [.85] * 3 + [.72] * 6, f"Note: breadth at random times in parentheses. Hit time is the median among bursts in which the sector is hit. Size is the average move after 100 ms in the direction of the burst. {SRC}", small=True)
P(f"<b>Falling and rising markets.</b> The order hardly depends on the regime. The rank correlation of breadth between bear and bull days is {s_rho:.2f}. The direction of the burst matters as little as in Section 5.3: on volatile days semiconductors are hit in {100.001 - s_pos['up'].not_hit[SEMI]:.0f}% of upward and {100 - s_pos['down'].not_hit[SEMI]:.0f}% of downward bursts. Responses are larger on bull days in every sector, but this is mainly due to one day. For semiconductors the size is {s_raw[SEMI]['20250403']:.2f}, {s_raw[SEMI]['20250410']:.2f} and {s_raw[SEMI]['20250411']:.2f} bps on April 3, 10 and 11, and {s_raw[SEMI]['20250422']:.2f} bps on April 22.")
P(f"<b>Size and sensitivity to the index.</b> The large response of semiconductors partly reflects their higher sensitivity to NQ. When the size is divided by each stock\u2019s beta, estimated from one-second returns on the two normal days, communication and consumer discretionary stocks move at least as much. This is the same distinction that Section 5.4 makes for leveraged funds: a larger move is not necessarily a more complete one.")
P(f"<b>Leading stocks.</b> A few names lead within the sectors that respond most. AMD, AAPL and MU are the three fastest semiconductor and hardware stocks in every regime, PLTR and MSFT lead software, AMZN leads consumer discretionary, and GOOGL leads communication on bear and bull days (Appendix B, Table B-7). The fastest of them react after {min(s_fast):.1f} to {max(s_fast):.1f} milliseconds on volatile days, about as fast as QQQ and NVDA in Table 10. AMZN reacts in {s_act.share['AMZN']:.0f}% of bursts, the median stock in {s_act.share.median():.0f}%.")
h2("7.4 Industry or Quote Activity?")
P(f"The leading stocks are also the most actively quoted ones. The median semiconductor stock has about {round(s_upd[SEMI], -3):,.0f} quote updates per volatile day, compared with {round(s_upd['Health_Care'], -3):,.0f} in health care. The sector order could therefore be an activity order in disguise. A simple comparison would be misleading, however, because a busy stock is more likely to move within any 100 milliseconds. We therefore use excess reactions: the share of bursts in which a stock reacts, minus the share of random times at which it does so.")
figure("activity", "Quote Activity and Excess Reactions", f"Note: each point is one of {len(s_act)} stocks, averaged over the four volatile days. {SRC}", .92)
P(f"{fn('activity')} shows a close relation, and Table {ntab[0] + 1} separates the two explanations. On its own, belonging to semiconductors and hardware adds {co(1, 'semis'):.1f} percentage points to excess reactions. Quote activity alone explains {100 * s_r.r2[2, 'lu']:.0f}% of the variation between stocks, and a doubling of activity is associated with {co(2, 'lu') * math.log(2):.1f} additional points. Once activity is included, the semiconductor effect falls to {co(3, 'semis'):.1f} points. It is no longer statistically significant when we also control for traditional sectors, by which we mean staples, health care, industrials, utilities, energy, materials and real estate.")
P(f"Activity on volatile days could itself be a result of the bursts. Column (5) of the table therefore uses activity on the two normal days, when bursts were rare, and leads to the same conclusion. Semiconductors respond first mainly because the group contains many of the most actively quoted stocks.")
cell = lambda m_, x: f"{co(m_, x):.1f} ({tt(m_, x):.1f})" if (m_, x) in s_r.index else ""
tbl("Determinants of Excess Reactions Across Stocks (Percentage Points)", ["Variable", "(1)", "(2)", "(3)", "(4)", "(5)"], [[n_] + [cell(m_, x) for m_ in range(1, 6)] for n_, x in (("Semiconductors, hardware", "semis"), ("Traditional sectors", "defensive"), ("Log of quote updates, volatile days", "lu"), ("Log of quote updates, normal days", "lu_feb"))] + [["R\u00b2"] + [f"{s_r.loc[m_].r2.iloc[0]:.2f}" for m_ in range(1, 6)]], [2.3] + [.95] * 5, f"Note: ordinary least squares with {len(s_act)} stocks and a constant; t-statistics in parentheses, based on heteroskedasticity-robust (HC3) standard errors. Traditional sectors are staples, health care, industrials, utilities and other. {SRC}")
P(f"Industry is not irrelevant, however. At the same level of activity, stocks in traditional sectors have {abs(co(4, 'defensive')):.1f} points fewer excess reactions (t = {tt(4, 'defensive'):.1f}). Consumer staples illustrate the point: the median stock is quoted about {round(s_upd['Cons_Staples'], -3):,.0f} times per day, not far below semiconductors, yet the sector is among the least responsive. These five groups are also the ones with the lowest breadth in Table {ntab[0] - 1}, so the estimate describes a pattern in these days and is not an independent test. A plausible reading is that activity determines how quickly a stock can respond, while its exposure to the news behind the NQ move determines whether it has a reason to.")
h2("7.5 Does NQ Lead Throughout the Day?")
P("Bursts are selected moments in which NQ moves by construction. As a check that does not depend on them, we compare returns over the whole day, sampled every 100 milliseconds, for NQ, QQQ and equal-weighted sector portfolios. Let \u03c1<sub>AB</sub>(<i>l</i>) be the correlation between the return of A and the return of B <i>l</i> intervals later, for delays of up to five seconds. Following the approach of Huth and Abergel (2014), we compare the two directions:")
eq(r"L_{AB} \;=\; \frac{\sum_{l>0}\rho_{AB}^{2}(l)-\sum_{l<0}\rho_{AB}^{2}(l)}{\sum_{l>0}\rho_{AB}^{2}(l)+\sum_{l<0}\rho_{AB}^{2}(l)}")
P("The measure is positive when past returns of A are more closely related to current returns of B than the other way round. Net leadership is the average over all eleven partners, from \u22121 (always follows) to +1 (always leads).")
P(f"NQ has the highest value on all six days, and QQQ is second on the four volatile days. The average for NQ is {s_full['bear', 'NQ']:.2f} on bear days and {s_full['bull', 'NQ']:.2f} on bull days, but only {s_full['normal', 'NQ']:.2f} on normal days. The lead of the futures market is thus clearest when there is much new information. Semiconductors are close to neutral ({s_full['bear', SEMI]:.2f} on bear days), while health care and industrials follow (both {s_full['bear', 'Health_Care']:.2f}).")
claim(f"{s_full['bear', 'Health_Care']:.2f}" == f"{s_full['bear', 'Industrials']:.2f}", "health care and industrials have the same net leadership on bear days")
P(f"The right panel of {fn('leadership')} returns to the trading pause of Section 6.3. In three of four event windows NQ leads as usual. In the ten minutes around the Treasury auction of April 10, its net leadership falls to {s_ev.loc[AUC, 'NQ']:.2f}, while QQQ reaches {s_ev.loc[AUC, 'QQQ']:.2f}. NQ had no quote update for {wd(round(s_gap.seconds_without_nq))} seconds before the largest burst, and QQQ was updated {int(s_gap.qqq_updates):,} times in the same interval. This result uses a different method and different securities from Section 6.3 and points to the same conclusion. It remains a single case, but it supports the view that price discovery moves to the ETF when futures trading stops.")
figure("leadership", "Net Leadership of NQ, QQQ and the Sectors", f"Note: returns over 100 ms. The left panel shows averages over the days of a regime, the right panel the event day only. The April 22 window surrounds the strongest 30-minute rise of that day. {SRC}")

# =================================================================== 8
if ICE:
    h1("8. Extension: Iceberg Orders Around Bursts")
    h2("8.1 Motivation and Approach")
    P("An iceberg order displays only a small part of its total size. When the visible part is executed, another part takes its place. Large traders use such orders to hide their intentions, so their presence could help to explain why some bursts begin or stop where they do. As a second extension, we returned to the tick data to look for them.")
    P(f"The test uses every NQ quote and trade on February 12, 13 and 14, a total of {int(ih.fills):,} fills at the best price. A fill combines all contracts traded at one price, on one side, at the same exchange timestamp. We compare its size with the quantity displayed at that price immediately before. A fill is classified as iceberg-like if it meets two conditions:")
    items("<b>Excess execution.</b> More contracts trade than were displayed.", "<b>Survival of the price level.</b> The price remains the best quote after the fill, which means the level was replenished and not exhausted.", num=True)
    P("A direct comparison of bursts with normal periods would be misleading. Order books are thin during bursts, and it is easier to exceed a small displayed quantity. We therefore calculate the expected number of iceberg-like fills from the rate observed on the same day for fills that faced a similar displayed size, and report the ratio of observed to expected fills. The same calculation is made for random times.")
    h2("8.2 Results")
    P(f"The left panel of {fn('icebergs')} supports the method. When a fill equals the displayed quantity, the price level survives in only {100 * it_['exactly what was shown']:.1f}% of cases, as one would expect when the visible size is exhausted. When a fill exceeds the displayed quantity, the level survives in {pc(it_['more than shown'])}. Without replenishment, this share should be close to zero.")
    figure("icebergs", "Iceberg-Like Fills in NQ", f"Note: left panel shows the share of fills after which the price is still the best quote. Right panel shows the ratio of observed to expected iceberg-like fills with 95% confidence intervals from resampling events; n/a = fewer than 1,000 fills. {SRC}")
    P(f"Iceberg-like fills are rare. We find {int(ih.ice):,}, or {1000 * ih.ice / ih.fills:.1f} per 1,000 fills, and the median case trades {ih.median_traded:.0f} contracts against {ih.median_shown:.0f} displayed. They are concentrated around bursts, however. Table {ntab[0] + 1} shows {q100.vs_expected:.1f} times the expected number in the first 100 milliseconds. The ratio is already {q5s.vs_expected:.1f} in the five seconds before a burst, and at random times it is {r5s.vs_expected:.1f}, not statistically different from one.")
    tbl("Iceberg-Like Fills Around Bursts and Random Times", ["Window", "Sample", "Fills", "Iceberg-like", "Per 1,000 fills", "Observed / expected", "95% interval"], [[w[0].upper() + w[1:], {"fixed": "Bursts", "random": "Random"}[s_], f"{int(in_.loc[(w, s_)].fills):,}", f"{int(in_.loc[(w, s_)].ice)}", f"{in_.loc[(w, s_)].per_1000:.1f}", *((f"{in_.loc[(w, s_)].vs_expected:.1f}", f"{in_.loc[(w, s_)].vs_lo:.1f} to {in_.loc[(w, s_)].vs_hi:.1f}") if in_.loc[(w, s_)].fills >= 1000 else ("n/a", "n/a"))] for w in ("5 s before", "1 s before", "first 100 ms", "first 1 s") for s_ in ("fixed", "random")], [1.2, .9, .9, 1, 1.05, 1.15, 1.1], f"Note: {int(q5s.events)} bursts and {int(r5s.events)} random times. The five milliseconds in which the burst itself forms are excluded from the windows before the burst. {SRC}", left=(0, 1))
    P(f"About {pc(q5s.with_ice)} of bursts have at least one iceberg-like fill in the preceding five seconds, compared with {pc(r5s.with_ice)} of random times. Hidden replenishment may therefore contribute to some bursts, but the large majority occur without any sign of it.")
    P(f"The ETFs show the opposite pattern. Nasdaq identifies trades against hidden orders directly. They account for {hid.loc['QQQ', 'whole day']:.1f}% of QQQ volume over the day but {hid.loc['QQQ', 'fixed']:.1f}% in the 100 milliseconds after a burst, and for {hid.loc['TQQQ', 'whole day']:.1f}% and {hid.loc['TQQQ', 'fixed']:.1f}% of TQQQ volume. After a burst, traders in the ETFs mainly take visible quotes, in line with the order flow results in Section 5.9.")
    h2("8.3 Interpretation")
    P("These fills are candidates and not confirmed icebergs. Our files do not include order identifiers, and several traders who replenish the same price independently would look the same. CME keeps the original order identifier when one of its own iceberg orders is refreshed (CME Group, 2025b), so the raw order messages could provide confirmation. The sample is also limited to three February days. Within these limits, the evidence suggests that hidden liquidity in NQ is more active immediately around price bursts than at other times.")

# =================================================================== 9
n8 = 9 if ICE else 8
h1(f"{n8}. Discussion")
h2(f"{n8}.1 Interpretation")
P("The results describe a market in which NQ usually incorporates information first and related securities follow at close to the maximum physical speed. This agrees with the evidence of Hasbrouck (2003) on index futures, at a time resolution that was not available then. For the index ETFs, the adjustment is fast, nearly complete and proportional to leverage. For single stocks and their leveraged ETFs, it is slower and less predictable, as expected for securities whose prices also depend on company-specific information.")
P("Two situations weaken the lead of NQ. At scheduled announcements, the information is public and all markets respond together. During what appear to be pauses in NQ trading, the ETFs seem to continue without it. The large jumps after these pauses and the lead-lag analysis of April 10 are two separate pieces of evidence for this. The leadership of the futures market thus depends on new information that reaches NQ first and on a futures market that is open to receive it.")
P("The sector analysis explains why the reaction order is a tendency and not a rule. A shock tends to reach the most actively quoted securities first, largely regardless of their industry: QQQ and TQQQ, then stocks such as AMZN, GOOGL and AMD. This agrees with Huth and Abergel (2014), who find that liquid assets lead. Whether a less active stock follows within 100 milliseconds seems to depend also on how relevant the news is for it. If so, the order after a single burst combines a stable influence with one that changes with the news, which would explain why Kendall\u2019s <i>W</i> lies well between zero and one.")
P(f"For a liquidity provider in the ETFs, the practical implication is that quotes are at risk for a few milliseconds after each burst, and that this risk is greatest when the market was previously quiet. For a trader who hopes to profit from the delay, the results are discouraging. The average TQQQ move of {C['TQQQ', 100]:.1f} bps is spread over a period in which the first four milliseconds are lost to distance, and it does not account for the spread or fees.")
h2(f"{n8}.2 Limitations")
P("The study measures quoted mid-prices and does not evaluate the profitability of any strategy. A trader would have to cross the spread, pay fees and compete for a limited quantity at the old price." + (f" The sample covers three months, and {wd(len(MISSING))} trading days during the April selloff are unavailable because the CME recordings are empty or incomplete ({miss_txt}). Our results for extreme conditions therefore rest mainly on April 7, 10 and 11." if MISSING else " The sample covers three months."))
P("Nasdaq and IEX represent only part of the trading in these securities. Activity on NYSE Arca and other venues is not included, and a security may have reacted elsewhere first. The delays also compare timestamps from different exchanges. A constant clock offset between CME and Nasdaq would shift all reaction times by the same amount, although it would not affect the order of reactions within one exchange.")
P("Three further points concern the data itself. In our main CME files, the order book is built from 04:00 ET and not from the start of the session on the previous evening; the best quotes are correct within seconds, and the study uses only these after 09:30. The direction of trades against hidden orders is inferred from the price. Finally, the news events in Section 6 were identified after observing the burst activity, so they illustrate the relationship with news and do not test it.")
P(f"The sector analysis covers six days that were chosen because of what happened on them. Differences between bear and bull days rest on two days each and cannot be separated from the events of those days, and the t-statistics describe the bursts within a day, not other days. The filter on quote width also removes many observations under stress. On April 10 the average health care stock was usable in {100 * s_st[(s_st.day == '20250410') & (s_st.sector == 'Health_Care')].usable_share.mean():.0f}% of bursts.")
h1(f"{n8 + 1}. Conclusion and Future Research")
P(f"We set out to determine how related securities respond when NQ moves suddenly. Across {N:,} bursts, QQQ, TQQQ and SQQQ reflect about 90% of the NQ move, adjusted for leverage, within 100 milliseconds. Half of that adjustment takes about five milliseconds, only slightly more than the time light needs to travel between the two markets. The reaction order shows a clear tendency, led by QQQ and TQQQ, without being fixed. Across 99 further stocks, the order follows quote activity more than industry, although stocks in traditional sectors respond less than their activity suggests. Bursts are concentrated at news releases, and several of the largest appear to occur when NQ reopens after a pause. The findings are stable across days, samples and burst definitions.")
P("Four extensions would be valuable. The first is to study price discovery during trading pauses. CME status messages would identify each pause exactly and allow a direct test of whether the ETFs lead while NQ is closed. The second is to identify icebergs by order identifier, which would make it possible to follow individual refreshed orders and to extend the test to all days.")
P(f"The third is a formal comparison of news and other bursts, based on a complete calendar of economic releases that is fixed in advance. The fourth is to extend the sector analysis to all {len(DAYS)} days, which would allow a formal test of differences between falling and rising markets and show whether the weaker response of traditional sectors depends on the type of news.")

# =================================================================== references, appendices
h1("References")
for t in ["Budish, E., Cramton, P., and Shim, J. (2015). The high-frequency trading arms race: Frequent batch auctions as a market design response. <i>Quarterly Journal of Economics</i>, 130(4), 1547\u20131621.",
          "CME Group (2025a). Velocity Logic. CME Group Client Systems Wiki.", "CME Group (2025b). Market by order (MBO): Frequently asked questions.",
          "Frey, S., and Sand\u00e5s, P. (2017). The impact of iceberg orders in limit order books. <i>Quarterly Journal of Finance</i>, 7(3), 1\u201343.", "Hasbrouck, J. (2003). Intraday price formation in U.S. equity index markets. <i>Journal of Finance</i>, 58(6), 2375\u20132400.",
          "Hou, K. (2007). Industry information diffusion and the lead-lag effect in stock returns. <i>Review of Financial Studies</i>, 20(4), 1113\u20131138.", "Huth, N., and Abergel, F. (2014). High frequency lead/lag relationships: Empirical facts. <i>Journal of Empirical Finance</i>, 26, 41\u201358.",
          "Laughlin, G., Aguirre, A., and Grundfest, J. (2014). Information transmission between financial markets in Chicago and New York. <i>Financial Review</i>, 49(2), 283\u2013312.", "Lo, A. W., and MacKinlay, A. C. (1990). When are contrarian profits due to stock market overreaction? <i>Review of Financial Studies</i>, 3(2), 175\u2013205.", "PolitiFact (2025, April 8). Trump official didn\u2019t confirm a tariff pause, but markets rallied amid false headlines. By M. Czopek.",
          "Securities and Exchange Commission (2024, September 12). Release No. 34-101018, Investors Exchange LLC, File No. SR-IEX-2024-17."]: P(t, REF)
S.append(PageBreak()); h1("Appendix"); h2("Appendix A. Daily Results")
f1, tq100 = first_day.QQQ, NAS[NAS.symbol == "TQQQ"].groupby("day").b100.mean()
rows = [[nice(d), f"{mine[d][0]:,}", f"{mine[d][1]:,}", f"{100 * mine[d][2] / per_day[d]:.0f}%", f"{kvol[d]:g}" if d in kvol else "\u2013", f"{vol_day[d]:,}" if d in vol_day else "\u2013", f"{f1[d]:.1f}", f"{tq100[d]:.1f}"] for d in DAYS]; n2 = -(-len(rows) // 2); hd = ["Day", "Up", "Down", "Quiet", "Scaled K", "Bursts, scaled K", "QQQ (ms)", "TQQQ (bps)"]
tbl("Bursts and Responses by Day", hd + [""] + hd, [rows[i] + [""] + (rows[i + n2] if i + n2 < len(rows) else [""] * 8) for i in range(n2)], [1, 1, 1, .85, .9, 1, .8, .9, .25, 1, 1, 1, .85, .9, 1, .8, .9], f"Note: Up, Down and Quiet refer to bursts with the fixed threshold. QQQ: median first reaction on Nasdaq. TQQQ: mean response after 100 ms. {SRC}", left=(0, 9), app="A", small=True)
h2("Appendix B. Additional Results")
tbl("Mean Response at All Horizons (bps)", ["Symbol"] + [f"{k}" for k in LAGS], [[s] + [f"{mv_m.loc[s, f'b{k}']:.2f}" for k in LAGS] for s in SYM], [1.25] + [1] * 15, f"Note: columns are milliseconds after the burst start. Averages of daily means. {SRC}", app="B", small=True)
tbl("Response to Upward and Downward Bursts After 100 Milliseconds (bps)", ["Symbol", "Upward", "Downward", "Difference", "Standard error", "t-statistic"], [[s, f"{ud_m.loc[s, 1]:.2f}", f"{ud_m.loc[s, -1]:.2f}", f"{ud_d.loc[s, 'mean']:+.2f}", f"{ud_d.loc[s, 'sem']:.2f}", f"{ud_d.loc[s, 'mean'] / ud_d.loc[s, 'sem']:.1f}"] for s in SYM], [1, 1, 1, 1, 1.2, 1], f"Note: differences are calculated per day. {SRC}", app="B")
tbl("Pairwise Reaction Order on Nasdaq (%)", ["Reacts first"] + [f"before {s}" for s in SYM], [[a] + ["\u2013" if a == b else f"{ORD['pair'].loc[a, b]:.0f}" for b in SYM] for a in SYM], [1.15] + [1] * 7, f"Note: share of bursts in which the row security reacts before the column security, among bursts where one precedes the other. A security without a reaction within {CUT} ms is treated as later than one that reacts. {SRC}", app="B")
tbl("Mean Rank of the First Reaction", ["Sample", "Events"] + SYM, [["Bursts", f"{ORD['n']:,}"] + [f"{ORD['rank'][s]:.2f}" for s in SYM], ["Random times", f"{ORDR['n']:,}"] + [f"{ORDR['rank'][s]:.2f}" for s in SYM]], [1.5, 1] + [.9] * 7, f"Note: events in which all seven securities react within {CUT} ms; 1 = first, 7 = last. {SRC}", app="B")
tbl("Sector Groups", ["Group", "Stocks", "Members"], [[SN[x], f"{int((s_cfg.sector == x).sum())}", ", ".join(s_cfg.symbol[s_cfg.sector == x])] for x in SO], [1.75, .6, 4.6], "Note: NVDA and TSLA are part of the main study. Single-stock ETFs are excluded because they follow another security by construction, and GOOG because it is a second share class of Alphabet. Other = energy, materials and real estate. Source: authors\u2019 classification.", left=(0, 2), app="B")
tbl("Breadth of Semiconductors and Hardware Minus Breadth of Other Sectors (Percentage Points)", ["Compared with"] + [f"{nice(d)}, {s_day.regime[d]}" for d in SIXD], [[SN[x]] + [f"{s_t.semis_minus_sector_pp[d, x]:.1f} ({s_t.t_stat[d, x]:.1f})" for d in SIXD] for x in SO if x != SEMI], [1.9] + [.95] * 6, f"Note: differences are paired by burst; t-statistics in parentheses, with standard errors clustered by five-minute interval. {SRC}", app="B")
tbl("Fastest Three Stocks in Each Sector", ["Sector", "Bear days", "Bull days", "Normal days"], [[SN[x]] + [", ".join(fast(k, x)) for k in REG] for x in SO if x != "Financials"], [1.9, 1.7, 1.7, 1.7], f"Note: lowest median first reaction among bursts in which the stock reacts, averaged over the days of a regime. In the slower sectors the differences are small and rest on few reactions. {SRC}", left=(0, 1, 2, 3), app="B")
h2("Appendix C. Event-Level Views")
P(f"The figures in this appendix show activity around individual bursts. In {fn('event_stream')}, each row is scaled to its own busiest millisecond. On average, activity in New Jersey peaks {pk_ms[SYM].min()} to {pk_ms[SYM].max()} milliseconds after the burst start." + (f" In the single burst, two securities show a price change within one millisecond, which is too early to be a response to NQ and illustrates why conclusions should rest on averages over many events." if ev_ok else ""))
figure("event_stream", "Quote and Trade Activity Around a Burst", f"Note: darker cells indicate more updates and trades per millisecond. {SRC}")
figure("ladder_provided", "Time to Half of the Price Adjustment, March 3 Only", "Note: output of our earlier single-day analysis, included for comparison with the full-sample version in Section 5.5. The medians were recomputed from the result files and agree. Source: authors.", .68)
figure("filmstrip_burst", "Development of a Single Burst on March 3", "Note: selected frames from the animation viz_4_animation.gif, which is attached to this PDF file. Source: authors.", .9)
figure("filmstrip_position", "Reaction Order as Events Accumulate over One Day", "Note: selected frames from the animation position_of_first_reaction.gif, which is attached to this PDF file. In each frame, the left heatmap shows bursts and the right heatmap random times. With few events, random times also appear to have a pattern. Source: authors.", .9)
h2("Appendix D. Burst Detection Algorithm")
P("The functions below implement equation (1) and the merging of triggers and are taken from burst_events.py. The default threshold in the code is one point, as in the first version of the study; the final results use K = 2.5. The complete code is available in the project repository.")
src = open(os.path.join(CODE, "burst_events.py"), encoding="utf-8").read() if asset("burst_events.py") else ""; m = re.search(r"(def find_triggers.*?)(?=\n+# 4\) quiet)", src, re.S)
if m: code(re.sub(r"\n{3,}", "\n\n", re.sub(r"\n# 3\).*", "", m[1])))
h2("Appendix E. Data Sources and Reproducibility")
h3("Market data"); items("CME Group: MDP 3.0 market data, E-mini Nasdaq-100 futures (NQ).", "Nasdaq: TotalView-ITCH.", "IEX: DEEP.")
h3("Event times"); items("University of Michigan, Surveys of Consumers: release schedule (10:00 ET). Bloomberg (February 7, 2025) and RT\u00c9 (February 21, 2025) for the release dates.", "Institute for Supply Management: manufacturing PMI (March 3, 2025) and services PMI (March 5, 2025), via Calculated Risk.", "Federal Reserve Board: FOMC statement, March 19, 2025, 2:00 p.m.; Chair Powell, \u201cEconomic Outlook,\u201d April 16, 2025, 1:30 p.m.", "Briefing.com: results of the 30-year Treasury bond auction, April 10, 2025.", "PolitiFact: false report of a tariff pause, April 7, 2025.", "Axios (April 3, 2025), Yahoo Finance (April 10), MT Newswires (April 11), Bloomberg (April 22) and Briefing.com: market events and index changes on the days of the sector analysis.")
h3("Code")
tbl("Project Files", ["Item", "Location"], [["Feed parsers (pcapkit)", "github.com/vermasidd1502/fin556-pcapkit"], ["Event study", "github.com/uiuc-fin556-algo-market-micro-fall-2026/group_08"], ["Burst and reaction results", "FIN_556_Results/, one folder per trading day"], ["Sector analysis", "sector_analysis_volatile_days/"], ["Iceberg test", "iceberg_test.py; totals in iceberg_results/"], ["Figures and report", "build_report.py; images in figures/"]], [2, 4], "Note: the exchange data is licensed and is not included in the repositories, and neither are the result files, which are large and derived from it. All results in this report are calculated by build_report.py from the result files and the summary tables of the sector and iceberg analyses; processing times and event times are quoted from the sources named in the text.", left=(0, 1), app="E")

assert placed == [k for k in ORDER if os.path.exists(path(k))], "figures are placed in a different order than they are numbered"


class Doc(BaseDocTemplate):
    def afterFlowable(self, f):
        if isinstance(f, Head): k = re.sub(r"\W", "", f.plain); self.canv.bookmarkPage(k); self.canv.addOutlineEntry(f.plain, k, f.level, 0); self.notify("TOCEntry", (f.level, f.plain, self.page, k))


def attach(c, files):
    """embed files in the PDF (attachments panel of Acrobat, Firefox and similar viewers)"""
    D = c._doc; names = []
    for f in sorted(files):
        n = os.path.basename(f); data = open(f, "rb").read(); e = pdfdoc.PDFStream(content=data, filters=[]); e.dictionary["Type"] = pdfdoc.PDFName("EmbeddedFile"); e.dictionary["Subtype"] = "/image#2Fgif"
        spec = pdfdoc.PDFDictionary({"Type": pdfdoc.PDFName("Filespec"), "F": pdfdoc.PDFString(n), "UF": pdfdoc.PDFString(n), "EF": pdfdoc.PDFDictionary({"F": D.Reference(e)})}); names += [pdfdoc.PDFString(n), D.Reference(spec)]
    D.Catalog.Names = pdfdoc.PDFDictionary({"EmbeddedFiles": pdfdoc.PDFDictionary({"Names": pdfdoc.PDFArray(names)})})


def footer(c, doc):
    if doc.page == 1: attach(c, [f for f in (GIF_A, GIF_B) if f])
    if doc.page > 1: c.setFont("T", 10); c.drawCentredString(letter[0] / 2, .6 * inch, str(doc.page))


doc = Doc(PDF, pagesize=letter, title="Price Discovery Between Nasdaq-100 Futures and ETFs: Evidence from Price Bursts", author=", ".join(TEAM) or "FIN 556, Group 8")
doc.addPageTemplates(PageTemplate(id="p", frames=[Frame(inch, .95 * inch, WIDTH, letter[1] - 1.95 * inch, 0, 0, 0, 0)], onPage=footer)); doc.multiBuild(S)
MD[MD.index("TOC")] = "\n".join(("  " if x.startswith("### ") else "") + f"- [{x.lstrip('# ')}](#{slug(x.lstrip('# '))})" for x in MD if re.match(r"#{2,3} ", x) and x != "## Contents")
with open(os.path.join(HERE, "FINAL_REPORT.md"), "w", encoding="utf-8") as f: f.write("\n\n".join(MD) + "\n")
tx_write(os.path.join(HERE, "FINAL_REPORT.tex"))
print(f"{len(placed)} figures -> {FIG}\nreport, {doc.page} pages -> {PDF}")
for w in WARN: print("WARNING, check the text:", w)

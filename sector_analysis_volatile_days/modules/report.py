"""Step 3: tables (aggregates only), figures and the PDF. Every number in the text is taken from the tables computed here."""
import os, re
import numpy as np, pandas as pd, matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from PIL import Image
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import BaseDocTemplate, Frame, Image as RLImage, KeepTogether, PageTemplate, Paragraph, Table, TableStyle
from . import series as S, universe as U, bursts_sector as A, leadlag as L

OUT = os.path.join(S.ROOT, "output"); FIG, TAB, PDF = os.path.join(OUT, "figures"), os.path.join(OUT, "tables"), os.path.join(OUT, "sector_deepdive.pdf")
NICE = {"Semis_Hardware": "Semis & hardware", "Software_IT": "Software & IT", "Communication": "Communication", "Cons_Discretionary": "Cons. discretionary", "Cons_Staples": "Cons. staples", "Health_Care": "Health care", "Industrials": "Industrials", "Utilities": "Utilities", "Financials": "Financials*", "Other": "Other", "QQQ": "QQQ", "NQ": "NQ"}
DAY = {"20250403": "Apr 3", "20250410": "Apr 10", "20250411": "Apr 11", "20250422": "Apr 22", "20250214": "Feb 14", "20250218": "Feb 18"}; VOLATILE = [d for d, r in U.DAYS.items() if r != "normal"]
COL = {"bear": "#c0562b", "bull": "#2f4b6e", "normal": "#9a9a9a"}; INK, SOFT, GRID = "#1a1a1a", "#4d4d4d", "#e6e6e6"     # colours of the main report
BLUES = LinearSegmentedColormap.from_list("b", ["#ffffff", "#dde6ee", "#a9bfd2", "#6f8fae", "#2f4b6e", "#1c3049"]); DIV = LinearSegmentedColormap.from_list("d", ["#c0562b", "#f1f1f1", "#2f4b6e"])
plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"], "font.size": 8.5, "axes.edgecolor": "#555555", "axes.linewidth": .8, "axes.labelcolor": INK, "text.color": INK, "axes.axisbelow": True, "mathtext.fontset": "stix", "xtick.color": INK, "ytick.color": INK, "axes.spines.top": False, "axes.spines.right": False, "axes.titlesize": 9, "axes.titleweight": "bold", "axes.titlelocation": "left"})
MULTI = [s for s in A.SECT if s != "Financials"]


def save(fig, n): fig.savefig(os.path.join(FIG, n + ".png"), dpi=200, facecolor="white", bbox_inches="tight", pad_inches=.05); plt.close(fig)
def csv(t, n, dec=4): t.round(dec).to_csv(os.path.join(TAB, n + ".csv"), index=False)


# ------------------------------------------------------------------ tables
def tables(B, R, T, P, N, V):
    D = A.by_day(T); X = T[(T.kind == "burst") & T.sector.isin(MULTI)].copy(); X["r"] = X.groupby(["day", "burst_id"]).hit_ms.rank(method="min"); f = X.groupby(["day", "sector"]).r.apply(lambda v: (v == 1).mean()).rename("first_without_financials").reset_index()
    D = D.merge(f.assign(kind="burst"), on=["kind", "day", "sector"], how="left"); n_beta = B[B.used_for_size].groupby("sector").size().reindex(A.SECT + ["Reference"]).fillna(0)
    thin = [s for s in A.SECT if n_beta[s] < (2 if s == "Financials" else 3)]; D.loc[D.sector.isin(thin), ["size10", "size100"]] = np.nan              # too few usable betas
    num = ["events", "stocks", "hit_rate", "median_hit_ms", "breadth", "size10", "size100", "raw100", "first", "first_without_financials"]
    G = D.groupby(["kind", "regime", "sector"])[num].mean(); G["days"] = D.groupby(["kind", "regime", "sector"]).size(); diff = (G.loc["burst"] - G.loc["random"])[["hit_rate", "median_hit_ms", "breadth", "size10", "size100", "raw100"]].add_suffix("_minus_random")
    W = A.kendall(T).merge(A.kendall(T, MULTI).rename(columns={"events": "events_without_financials", "W": "W_without_financials"}), on=["kind", "day"]); W.insert(1, "regime", W.day.map(U.DAYS))
    x = R[(R.kind == "burst")]; g = x.groupby(["day", "regime", "sector", "symbol"]).first_reaction_ms.agg(usable_bursts="size", reactions="count", median_ms="median").reset_index(); g["reaction_share"] = g.reactions / g.usable_bursts; g.loc[g.reactions < 5, "median_ms"] = np.nan
    nb = pd.Series({d: len(S.bursts(d)[0]) for d in U.DAYS}); g["usable_share"] = g.usable_bursts / g.day.map(nb); ok = g[g.usable_share >= .5].groupby("symbol").size(); keep = [s for s in A.SEC_OF if ok.get(s, 0) == len(U.DAYS)]
    F = A.by_day(A.sector_hits(R[R.symbol.isin(keep + [U.REF])])); F = F[F.kind == "burst"]; pos = A.positions(T)
    ev = T[(T.kind == "burst") & (T.sector != U.REF)].pivot_table(index=["day", "burst_id"], columns="sector", values="breadth"); t0 = pd.concat([S.bursts(d)[0][["day", "burst_id", "start"]] for d in U.DAYS]).set_index(["day", "burst_id"]).start; rows = []
    for d in U.DAYS:                                                                                   # paired by burst, standard errors clustered by 5-minute interval
        for s in A.SECT:
            if s == "Semis_Hardware": continue
            y = (ev.loc[d]["Semis_Hardware"] - ev.loc[d][s]).dropna(); c = (t0.loc[d].reindex(y.index) - S.session(d)[0]) // (300 * S.SEC); u = (y - y.mean()).groupby(c).sum(); n = len(u); se = np.sqrt(n / (n - 1) * (u ** 2).sum()) / len(y); rows.append((d, U.DAYS[d], s, len(y), n, 100 * y.mean(), y.mean() / se))
    paired = pd.DataFrame(rows, columns=["day", "regime", "sector", "bursts", "clusters", "semis_minus_sector_pp", "t_stat"]); m = R[(R.kind == "burst")].groupby(["day", "sector", "burst_id"])[["resp_10ms_bps", "resp_100ms_bps"]].mean().groupby(["day", "sector"]).mean(); early = (m.resp_10ms_bps / m.resp_100ms_bps)
    C = pd.read_csv(os.path.join(TAB, "universe_check.csv"), dtype={"day": str}); q = g[g.sector != "Reference"].merge(C[["day", "symbol", "updates", "median_bps"]], on=["day", "symbol"]); v = q[q.day.isin(VOLATILE)].groupby(["symbol", "sector"]).agg(share=("reaction_share", "mean"), median_ms=("median_ms", "mean"), lu=("updates", lambda x: np.log(x).mean()), ls=("median_bps", lambda x: np.log(x).mean())).reset_index().set_index("symbol")
    v["share"] *= 100; v["updates"] = np.exp(v.lu); v["lu_feb"] = q[q.day.isin(U.BETA_DAYS)].groupby("symbol").updates.apply(lambda x: np.log(x).mean()); v["semis"] = (v.sector == "Semis_Hardware") * 1.; v["defensive"] = v.sector.isin(["Cons_Staples", "Health_Care", "Industrials", "Utilities", "Other"]) * 1.; sp = lambda a, b: a.rank().corr(b.rank()); act = {d: sp(x.updates, x.reaction_share) for d, x in q.groupby("day")}
    hit = R[R.day.isin(VOLATILE)].assign(h=lambda d: 100. * d.first_reaction_ms.notna()).groupby(["symbol", "kind", "day"]).h.mean().groupby(["symbol", "kind"]).mean().unstack(); v["share_random"] = hit.random; v["excess"] = v.share - v.share_random     # reactions beyond those at random times
    def ols(cols):                                                                                     # HC3 standard errors
        X = np.column_stack([np.ones(len(v)), v[cols]]); y = v.excess.to_numpy(); XI = np.linalg.inv(X.T @ X); k = XI @ X.T @ y; e = y - X @ k; w = e / (1 - ((X @ XI) * X).sum(1)); se = np.sqrt(np.diag(XI @ (X.T * w ** 2) @ X @ XI)); return dict(b=dict(zip(cols, k[1:])), t=dict(zip(cols, (k / se)[1:])), r2=1 - e @ e / ((y - y.mean()) @ (y - y.mean())), n=len(y))
    reg = [ols(c) for c in (["semis"], ["lu"], ["lu", "semis"], ["lu", "semis", "defensive"], ["lu_feb", "semis", "defensive"])]; csv(paired, "breadth_difference_tests"); csv(v.reset_index(), "quote_activity_and_reactions"); csv(pd.DataFrame([(i + 1, c, x["b"][c], x["t"][c], x["r2"], x["n"]) for i, x in enumerate(reg) for c in x["b"]], columns=["model", "variable", "coefficient", "t_stat", "r2", "stocks"]), "quote_activity_regressions")
    csv(early.rename("share_of_100ms_move_after_10ms").reset_index(), "early_share_by_day"); days = [*U.DAYS, U.DROPPED]; px = {d: S.nq(d)[1] for d in days}; jump = 100 * (px[U.DROPPED][0] / px["20250422"][-1] - 1)
    csv(pd.DataFrame(dict(day=days, regime=[*U.DAYS.values(), "dropped"], nq_return=[100 * (px[d][-1] / px[d][0] - 1) for d in days], bursts=[len(S.bursts(d)[0]) for d in days[:-1]] + [np.nan], open_vs_prior_close=[np.nan] * len(U.DAYS) + [jump])), "day_summary")
    t = S.nq("20250410")[0]; t = t[(t >= L.clock("20250410", "13:02")) & (t < L.clock("20250410", "13:03"))]; i = int(np.diff(t).argmax()); q = S.quotes("20250410", "QQQ")["ts"]; big = S.bursts("20250410")[0]; big = big.start[big.move_peak.abs().idxmax()]; assert abs(big - t[i + 1]) < 50 * S.MS   # the largest burst starts when NQ quotes resume
    csv(pd.DataFrame(dict(seconds_without_nq=[(t[i + 1] - t[i]) / S.SEC], qqq_updates=[int(((q > t[i]) & (q < t[i + 1])).sum())])), "auction_gap")
    csv(D, "sector_reaction_by_day"); csv(G.reset_index(), "sector_reaction_by_regime"); csv(diff.reset_index(), "burst_minus_random_by_regime"); csv(W, "kendall_w_by_day"); csv(g, "stock_reaction_times_by_day"); csv(B, "stock_betas"); csv(F, "robustness_stocks_usable_all_days")
    for k, t in pos.items(): csv(t.rename(columns={0: "not_hit"}).reset_index(), f"hit_order_{k}", 2)
    csv(P, "leadlag_pairs"); csv(N, "net_leadership_by_day"); csv(N.groupby(["grid", "window", "regime", "series"])[["net_leadership", "leads_n_of_11"]].mean().reset_index(), "net_leadership_by_regime"); csv(V, "volatility_5min_bps", 2)
    R[R.kind == "burst"][["burst_id", "day", "regime", "direction", "symbol", "sector", "first_reaction_ms", "resp_10ms_bps", "resp_100ms_bps", "resp_norm_100ms"]].to_parquet(os.path.join(TAB, "stock_reactions.parquet"), index=False)   # stays on this computer
    return dict(D=D, G=G, diff=diff, W=W, stocks=g, keep=keep, F=F, pos=pos, thin=thin, n_beta=n_beta, paired=paired, early=early, cross=v, act=act, reg=reg)


# ------------------------------------------------------------------ figures
def fig_days():
    fig, ax = plt.subplots(2, 3, figsize=(6.9, 3.3), sharex=True, sharey=True); a0, z0, _ = L.surge(); mark = {"20250403": [("10:00", "ISM services")], "20250410": [("13:02", "30-yr auction")], "20250411": [("10:00", "Michigan survey")], "20250422": [(L.hhmm("20250422", a0), "surge begins")]}
    for x, d in zip(ax.T.flat, U.DAYS):
        g = np.arange(S.session(d)[0] + S.SEC, S.session(d)[1], 10 * S.SEC); m = A.at(*S.nq(d), g); h = 9.5 + (g - S.session(d)[0]) / 3600e9; y = 100 * (m / S.nq(d)[1][0] - 1); x.plot(h, y, color=COL[U.DAYS[d]], lw=1.2); x.axhline(0, color="#c2c2c2", lw=.7); x.set_title(f"{DAY[d]}, {U.DAYS[d]}".replace("-", "\u2212")); x.grid(axis="y", color=GRID, lw=.6)
        for t, name in mark.get(d, []): k = int(t[:2]) + int(t[3:]) / 60; x.axvline(k, color=INK, lw=.8, ls=(0, (3, 2))); x.text(k + .08, 2.75, name, fontsize=7.3, color=INK, va="top")
    for x in ax[1]: x.set_xticks([10, 12, 14, 16], ["10:00", "12:00", "14:00", "16:00"]); x.set_xlabel("New York time")
    for x in ax[:, 0]: x.set_ylabel("NQ, % from 09:30")
    fig.tight_layout(w_pad=1.2); save(fig, "fig01_nq_by_day")


def heat(ax, t, rows, title, first):
    M = t.reindex(rows)[list(range(1, 11)) + [0]].to_numpy(); ax.imshow(M, cmap=BLUES, vmin=0, vmax=75, aspect="auto"); ax.set_title(title); ax.tick_params(length=0); ax.set_xticks(range(11), [*map(str, range(1, 11)), "no hit"], fontsize=7); ax.set_xlabel("Position in the hit order"); ax.set_yticks(range(len(rows)), [NICE[r] for r in rows] if first else [""] * len(rows)); ax.spines[:].set_visible(False)
    for i in range(M.shape[0]):
        for j in range(M.shape[1]):
            if M[i, j] >= .5: ax.text(j, i, f"{M[i, j]:.0f}", ha="center", va="center", fontsize=6.6, color="white" if M[i, j] > 34 else INK)
    ax.axhline(len(rows) - 1.5, color=INK, lw=.9); ax.axvline(9.5, color="white", lw=2.5)


def figures(K, B, P, N, V, order):
    G, D = K["G"], K["D"]; rows = order + [U.REF]; y = np.arange(len(order)); fig_days()
    fig, ax = plt.subplots(1, 3, figsize=(8.6, 3.2)); [heat(a, K["pos"][r], rows, f"{r.capitalize()} days", i == 0) for i, (a, r) in enumerate(zip(ax, U.REGIMES))]; fig.tight_layout(w_pad=.6); save(fig, "fig02_hit_order_by_regime")
    fig, ax = plt.subplots(1, 2, figsize=(6.6, 3.2)); [heat(a, K["pos"][r], rows, f"{'Upward' if r == 'up' else 'Downward'} bursts", i == 0) for i, (a, r) in enumerate(zip(ax, ("up", "down")))]; fig.tight_layout(w_pad=.6); save(fig, "fig03_hit_order_up_down")
    def dots(ax, col, scale=1, secs=order, random=True):
        for i, r in enumerate(U.REGIMES):
            o = (i - 1) * .24; v = G.loc[("burst", r)][col].reindex(secs) * scale; ax.plot(v, np.arange(len(secs)) + o, "o", color=COL[r], ms=5, label=f"{r}, bursts")
            for d in [d for d in U.DAYS if U.DAYS[d] == r]: ax.plot(D[(D.kind == "burst") & (D.day == d)].set_index("sector")[col].reindex(secs) * scale, np.arange(len(secs)) + o, "|", color=COL[r], ms=5, alpha=.8)
            if random: ax.plot(G.loc[("random", r)][col].reindex(secs) * scale, np.arange(len(secs)) + o, "o", mfc="white", mec=COL[r], ms=4, label=f"{r}, random times")
        ax.set_yticks(range(len(secs)), [NICE[s] for s in secs]); ax.set_ylim(len(secs) - .5, -.5); ax.grid(axis="x", color=GRID, lw=.6); ax.tick_params(axis="y", length=0); [ax.axhline(k + .5, color=GRID, lw=.6) for k in range(len(secs) - 1)]; ax.set_axisbelow(True)
    fig, ax = plt.subplots(1, 3, figsize=(8.2, 3.9)); dots(ax[0], "median_hit_ms"); ax[0].set_title("Hit time"); ax[0].set_xlabel("Median ms, when the sector is hit"); dots(ax[1], "raw100"); ax[1].set_title("Size after 100 ms"); ax[1].set_xlabel("Average move, bps"); dots(ax[2], "size100"); ax[2].set_title("Size, beta-adjusted"); ax[2].set_xlabel("Average move divided by beta, bps"); [ax[2].text(.15, i, "too few stocks with a usable beta", va="center", fontsize=6.8, color=SOFT, style="italic") for i, s in enumerate(order) if s in K["thin"]]; ax[2].set_yticklabels([])
    ax[1].set_yticklabels([]); h, l = ax[0].get_legend_handles_labels(); fig.tight_layout(w_pad=1); fig.legend(h, l, ncol=3, loc="lower center", bbox_to_anchor=(.5, -.1), frameon=False, fontsize=8); save(fig, "fig04_hit_time_and_size")
    fig, ax = plt.subplots(1, 2, figsize=(6.9, 3.6)); dots(ax[0], "breadth", 100); ax[0].set_title("Breadth"); ax[0].set_xlabel("% of usable stocks reacting within 100 ms"); dots(ax[1], "hit_rate", 100); ax[1].set_title("Hit rate"); ax[1].set_xlabel("% of bursts in which half the sector reacts"); ax[1].set_yticklabels([]); h, l = ax[0].get_legend_handles_labels(); fig.tight_layout(w_pad=1); fig.legend(h, l, ncol=3, loc="lower center", bbox_to_anchor=(.5, -.11), frameon=False, fontsize=8); save(fig, "fig05_breadth_and_hit_rate")
    g = K["stocks"]; M = g.groupby(["symbol", "regime"]).median_ms.mean().unstack(); sh = g[g.day.isin(VOLATILE)].groupby("symbol").reaction_share.mean() * 100; M["key"] = M[["bear", "bull"]].mean(axis=1); K["lead"] = M.assign(share=sh, sector=pd.Series(A.SEC_OF))
    def leaders(secs, name, shape, size, hr):
        fig, ax = plt.subplots(*shape, figsize=size, gridspec_kw=dict(height_ratios=hr))
        for a, s in zip(np.ravel(ax), secs):
            m = M.loc[[x for x in A.SEC_OF if A.SEC_OF[x] == s]].sort_values("key"); k = np.arange(len(m)); a.hlines(k, 0, 45, color=GRID, lw=.5)
            for r in U.REGIMES: a.plot(m[r].clip(upper=45), k, "o", color=COL[r], ms=4.2, label=f"{r} days")
            a.set_yticks(k, m.index, fontsize=7.4); a.set_ylim(len(m) - .4, -.6); a.set_xlim(0, 51); a.set_xticks([0, 10, 20, 30, 40]); a.set_title(NICE[s]); a.tick_params(axis="y", length=0); a.text(51, -.75, "% react", ha="right", va="bottom", fontsize=6.8, color=SOFT)
            for i, x in enumerate(m.index): a.text(51, i, f"{sh[x]:.0f}", ha="right", va="center", fontsize=6.8, color=SOFT)
        for a in np.atleast_2d(ax)[-1]: a.set_xlabel("Median first reaction, ms")
        h, l = np.ravel(ax)[0].get_legend_handles_labels(); fig.tight_layout(h_pad=.8, w_pad=1); fig.legend(h, l, ncol=3, loc="lower center", bbox_to_anchor=(.5, -.035), frameon=False, fontsize=8); save(fig, name)
    leaders(["Semis_Hardware", "Software_IT", "Communication", "Cons_Discretionary"], "fig06_leaders_growth", (2, 2), (6.9, 6.4), (21, 11)); leaders(["Health_Care", "Industrials", "Cons_Staples", "Utilities", "Financials", "Other"], "figB1_leaders_other", (2, 3), (6.9, 4.2), (11, 7))
    z = K["cross"]; fig, ax = plt.subplots(figsize=(6.6, 3.5)); grp = [("Semiconductors and hardware", z.sector == "Semis_Hardware", "#2f4b6e", "o"), ("Other technology, media, consumer, financials", z.sector.isin(["Software_IT", "Communication", "Cons_Discretionary", "Financials"]), "#5a9bbf", "s"), ("Staples, health care, industrials, utilities, other", z.sector.isin(["Cons_Staples", "Health_Care", "Industrials", "Utilities", "Other"]), "#c0562b", "^")]
    for lab, u, c, m in grp: ax.plot(z.updates[u] / 1000, z.share[u], m, color=c, ms=4.8, alpha=.9, mec="white", mew=.5, label=lab)
    for x, (dx, dy, ha) in {"AMZN": (-6, 2, "right"), "GOOGL": (6, 1, "left"), "PLTR": (4, -10, "left"), "AAPL": (6, -3, "left"), "AMD": (-6, 2, "right"), "INTC": (6, -3, "left"), "WBD": (6, -3, "left"), "MSTR": (-6, 2, "right"), "MNST": (6, -4, "left")}.items(): ax.annotate(x, (z.updates[x] / 1000, z.share[x]), xytext=(dx, dy), textcoords="offset points", ha=ha, fontsize=7.4)
    k = z.lu.to_numpy(); g = np.linspace(k.min(), k.max(), 50); c1, c0 = np.polyfit(k, z.share, 1); ax.plot(np.exp(g) / 1000, c0 + c1 * g, color=INK, lw=1, ls=(0, (4, 3)), label="Linear fit (log scale)"); ax.set_xscale("log"); ax.set_xticks([20, 50, 100, 200, 500, 1000], ["20", "50", "100", "200", "500", "1,000"]); ax.minorticks_off(); ax.set_ylim(0, 102); ax.set_xlim(right=4300); ax.set_xlabel("Quote updates per day, thousands (logarithmic scale)"); ax.set_ylabel("% of bursts with a reaction"); ax.grid(axis="y", color=GRID, lw=.6); ax.legend(frameon=False, fontsize=7.6, loc="upper left"); save(fig, "fig07_quote_activity")
    ser = ["NQ", "QQQ"] + order; p = P[(P.grid == "100 ms") & (P.window == "Full day")]; fig, ax = plt.subplots(1, 3, figsize=(8.4, 3.7))
    for i, (a, r) in enumerate(zip(ax, U.REGIMES)):
        m = p[p.regime == r].groupby(["series", "other"]).net_share.mean().unstack().reindex(index=ser, columns=ser); im = a.imshow(m, cmap=DIV, vmin=-1, vmax=1, aspect="auto"); a.set_title(f"{r.capitalize()} days"); a.set_xticks(range(12), [NICE[s] for s in ser], rotation=60, ha="right", rotation_mode="anchor", fontsize=7); a.set_yticks(range(12), [NICE[s] for s in ser] if i == 0 else [""] * 12); a.tick_params(length=0); a.spines[:].set_visible(False)
    fig.tight_layout(w_pad=.6); c = fig.colorbar(im, ax=ax, shrink=.75, pad=.015); c.set_label("row leads (+) or lags (−)", fontsize=8); c.outline.set_visible(False); save(fig, "fig08_leadlag_heatmaps")
    n = N[(N.grid == "100 ms") & (N.window == "Full day")]; fig, ax = plt.subplots(figsize=(6.7, 3.1)); k = np.arange(12)
    for i, r in enumerate(U.REGIMES): v = n[n.regime == r].groupby("series").net_leadership.mean().reindex(ser); ax.bar(k + (i - 1) * .26, v, .23, color=COL[r], label=f"{r} days")
    ax.axhline(0, color=INK, lw=.8); ax.set_xticks(k, [NICE[s] for s in ser], rotation=35, ha="right", rotation_mode="anchor"); ax.set_ylabel("Net leadership (−1 to +1)"); ax.grid(axis="y", color=GRID, lw=.6); ax.set_axisbelow(True); ax.legend(frameon=False, ncol=3, loc="upper right"); save(fig, "fig09_net_leadership")
    w = N[(N.grid == "100 ms") & (N.window != "Full day") & (N.window != "09:30-10:30")]; names = list(dict.fromkeys(w.window)); fig, ax = plt.subplots(1, 4, figsize=(7.6, 3.4), sharey=True)
    for a, x in zip(ax, names):
        for lab, u, c in (("event day", w.regime != "normal", None), ("normal days, same time", w.regime == "normal", "normal")): q = w[(w.window == x) & u]; v = q.groupby("series").net_leadership.mean().reindex(ser); a.plot(v, range(12), "o", color=COL[c or q.regime.iloc[0]], ms=5)
        a.axvline(0, color="#c2c2c2", lw=.8); a.set_title(x.replace(", ", "\n"), fontsize=8.2); a.set_yticks(range(12), [NICE[s] for s in ser]); a.set_ylim(11.6, -.6); a.set_xlim(-.6, 1); a.grid(axis="x", color=GRID, lw=.6); a.tick_params(axis="y", length=0); a.set_xlabel("Net leadership")
    from matplotlib.lines import Line2D
    fig.tight_layout(w_pad=.8); fig.legend([Line2D([], [], marker="o", ls="", color=COL[r]) for r in U.REGIMES], ["event day (bear)", "event day (bull)", "normal days, same clock time"], ncol=3, loc="lower center", bbox_to_anchor=(.55, -.07), frameon=False, fontsize=8); save(fig, "fig10_event_windows")
    fig, ax = plt.subplots(2, 3, figsize=(8.2, 4.5), sharex=True); z = np.log10(V[L.SER].clip(lower=.5)); lo, hi = np.log10(2), np.log10(100)
    for i, (a, d) in enumerate(zip(ax.T.flat, U.DAYS)): m = z[V.day == d][ser].T; im = a.imshow(m, cmap=BLUES, vmin=lo, vmax=hi, aspect="auto", extent=(9.5, 16, 11.5, -.5)); a.set_title(f"{DAY[d]} ({U.DAYS[d]})"); a.set_yticks(range(12), [NICE[s] for s in ser] if i < 2 else [""] * 12, fontsize=7.3); a.tick_params(length=0); a.set_xticks([10, 12, 14, 16], ["10:00", "12:00", "14:00", "16:00"]); a.spines[:].set_visible(False)
    fig.tight_layout(w_pad=.6); c = fig.colorbar(im, ax=ax, shrink=.75, pad=.015, ticks=np.log10([2, 5, 10, 20, 50, 100])); c.ax.set_yticklabels(["2", "5", "10", "20", "50", "100"]); c.set_label("5-minute volatility, bps (log scale)", fontsize=8); c.outline.set_visible(False); save(fig, "fig11_volatility")


def build(B, R, T, P, N, V):
    for d in (FIG, TAB): os.makedirs(d, exist_ok=True)
    K = tables(B, R, T, P, N, V); v = K["D"][(K["D"].kind == "burst") & K["D"].day.isin(VOLATILE)].groupby("sector").breadth.mean(); order = sorted(A.SECT, key=lambda s: -v[s])
    figures(K, B, P, N, V, order); S.log(f"{len(os.listdir(FIG))} figures, {len([f for f in os.listdir(TAB) if f.endswith('.csv')])} tables"); return K

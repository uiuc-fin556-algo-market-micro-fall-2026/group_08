#!/usr/bin/env python3
"""plot_shield_report.py - Generate 100% data-accurate, report-styled PNGs from shield_results/*.csv."""
import os
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

# Matches the clean sans-serif, left-aligned style of Figures 6 & 8 in your report
plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
    "font.size": 9,
    "axes.titlesize": 10.5,
    "axes.titleweight": "bold",
    "axes.titlelocation": "left",
    "axes.labelsize": 9.5,
    "xtick.labelsize": 8.5,
    "ytick.labelsize": 8.5,
    "legend.fontsize": 8.5,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.edgecolor": "#333333",
    "axes.linewidth": 0.8,
})

OUT = "shield_results"
ORDER = ["QQQ", "TQQQ", "SQQQ", "NVDA", "NVDL", "TSLA", "TSLL"]

# Report palette (deep navy, muted teal, burnt orange, steel blue)
NAVY = "#2B435E"
TEAL = "#2E8B6E"
ORANGE = "#C24E1E"
STEEL = "#5B9BD5"
GRID = "#E5E7EB"

# ------------------------------------------------------------------
# 1. Passive Fill Markout: Baseline vs. Shielded vs. Blocked
# ------------------------------------------------------------------
sum_df = pd.read_csv(os.path.join(OUT, "shield_summary.csv"))
n_days = sum_df["day"].nunique()

sub = (
    sum_df[sum_df["shield"] == "hybrid_union"]
    .groupby("symbol", as_index=False)[["base_mo_100ms", "kept_mo_100ms", "blocked_mo_100ms"]]
    .mean()
    .set_index("symbol")
    .loc[ORDER]
    .reset_index()
)

fig, ax = plt.subplots(figsize=(7.6, 3.6))
x = np.arange(len(sub))
w = 0.25

ax.bar(x - w, sub["base_mo_100ms"], w, color=NAVY, label="Baseline (no shield)")
ax.bar(x, sub["kept_mo_100ms"], w, color=TEAL, label="Kept fills (shielded)")
ax.bar(x + w, sub["blocked_mo_100ms"], w, color=ORANGE, label="Blocked fills (snipes dodged)")

ax.axhline(0, color="#333333", lw=0.8)
ax.set_xticks(x, sub["symbol"])
ax.set_ylabel("Volume-weighted 100 ms markout (bps)")
ax.set_title(f"Passive fill markout: baseline vs. shielded vs. blocked ({n_days} days)")
ax.yaxis.grid(True, color=GRID, lw=0.6)
ax.set_axisbelow(True)
ax.legend(frameon=False, loc="lower left", ncol=3)

fig.tight_layout()
fig.savefig(os.path.join(OUT, "fig_shield_markout_lift_report.png"), dpi=300)
plt.close(fig)

# ------------------------------------------------------------------
# 2. Defense Value vs. Wire Latency (CME NQ vs. Local NJ Domino)
# ------------------------------------------------------------------
swp_df = pd.read_csv(os.path.join(OUT, "shield_latency_sweep.csv"))
colors = {
    "QQQ": TEAL, "TQQQ": NAVY, "SQQQ": ORANGE,
    "NVDA": "#6B5B95", "NVDL": "#B55D8C", "TSLA": "#5C6B73", "TSLL": "#B58A00",
}
markers = {"QQQ": "o", "TQQQ": "s", "SQQQ": "^", "NVDA": "D", "NVDL": "v", "TSLA": "p", "TSLL": "P"}

nq_sw = (
    swp_df[swp_df["shield"] == "nq_burst"]
    .groupby(["symbol", "wire_ms"], as_index=False)["mo_lift_100ms"]
    .mean()
)
loc_sw = (
    sum_df[sum_df["shield"] == "local_domino"]
    .groupby("symbol")["mo_lift_100ms"]
    .mean()
)

fig, ax = plt.subplots(figsize=(7.6, 3.8))
for sym in ORDER:
    g = nq_sw[nq_sw["symbol"] == sym].sort_values("wire_ms")
    if len(g):
        ax.plot(g["wire_ms"], g["mo_lift_100ms"], marker=markers[sym], ms=4.5, lw=1.6,
                color=colors[sym], label=f"{sym} (CME NQ)")
    if sym in loc_sw and np.isfinite(loc_sw[sym]) and sym != "QQQ":
        ax.axhline(loc_sw[sym], ls="--", lw=0.9, alpha=0.65, color=colors[sym])

ax.axvline(3.9, color="#555555", ls=":", lw=1.0)
ax.text(4.02, ax.get_ylim()[1] * 0.94, "3.9 ms (speed of light)", fontsize=8, color="#444444")
ax.set_xlabel("Chicago-to-New Jersey wire + cancel latency (ms)")
ax.set_ylabel("100 ms markout improvement (bps)")
ax.set_title(f"Defense value vs. wire latency (solid = CME NQ; dashed = Local NJ)")
ax.yaxis.grid(True, color=GRID, lw=0.6)
ax.set_axisbelow(True)
ax.legend(frameon=False, loc="upper right", ncol=2, columnspacing=1.0)

fig.tight_layout()
fig.savefig(os.path.join(OUT, "fig_shield_latency_curve_report.png"), dpi=300)
plt.close(fig)

# ------------------------------------------------------------------
# 3. Out-of-Sample Hybrid ML-CQI Protection Frontier
# ------------------------------------------------------------------
fr_df = pd.read_csv(os.path.join(OUT, "shield_frontier.csv"))
n_oos = fr_df["day"].nunique()
fr_syms = ["QQQ", "TQQQ", "SQQQ", "NVDL", "TSLL"]

fig, ax = plt.subplots(figsize=(7.6, 3.8))
for sym in fr_syms:
    if sym not in set(fr_df["symbol"]):
        continue
    g = (
        fr_df[fr_df["symbol"] == sym]
        .groupby("target_pull_pct", as_index=False)[["tox_loss_dodged_pct", "benign_vol_kept_pct"]]
        .mean()
    )
    benign_missed = 100.0 - g["benign_vol_kept_pct"]
    o = np.argsort(benign_missed)
    ax.plot(benign_missed.iloc[o], g["tox_loss_dodged_pct"].iloc[o],
            marker=markers[sym], ms=4.0, lw=1.6, color=colors[sym], label=sym)

ax.plot([0, 50], [0, 50], ls=":", color="#666666", lw=1.0, label="Random pull (no skill)")
ax.set_xlim(0, 45)
ax.set_ylim(0, 65)
ax.set_xlabel("Benign passive volume missed (%)")
ax.set_ylabel("Toxic markout loss dodged (%)")
ax.set_title(f"Out-of-sample Hybrid ML-CQI protection frontier ({n_oos} OOS days)")
ax.yaxis.grid(True, color=GRID, lw=0.6)
ax.set_axisbelow(True)
ax.legend(frameon=False, loc="lower right", ncol=3)

fig.tight_layout()
fig.savefig(os.path.join(OUT, "fig_shield_frontier_report.png"), dpi=300)
plt.close(fig)

print("Saved 3 report-ready 300-DPI PNGs in shield_results/")
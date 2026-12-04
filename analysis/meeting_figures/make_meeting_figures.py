"""Meeting figures for the Texas WBGT project.

Built only from saved result tables (no new modelling):
  notebooks/step3_reference_tables/*.csv  (full September test set, 961,437 forecasts)
  analysis/patterns/tables/t1_night_vs_black.csv
Run from the project root:  python analysis/meeting_figures/make_meeting_figures.py
"""
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
S3 = ROOT / "notebooks" / "step3_reference_tables"
PT = ROOT / "analysis" / "patterns" / "tables"
OUT = Path(__file__).resolve().parent / "charts"
OUT.mkdir(parents=True, exist_ok=True)

XGB, PERS = "#257de0", "#9a9a9a"          # model = blue, baseline = recessive gray
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
ZONE = {"Green": "#2e9e44", "Yellow": "#f2c200", "Orange": "#f47230", "Red": "#d62828", "Black": "#222222"}
SRC = "Source: XGBoost 1-h forecast, full September 2026 test set (n = 961,437), step3_reference_tables"

plt.rcParams.update({
    "font.size": 11, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2,
    "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
    "axes.titleweight": "bold", "axes.titlesize": 13, "legend.frameon": False,
})


def save(fig, name, src=SRC):
    fig.canvas.draw()
    bb = fig.get_tightbbox(fig.canvas.get_renderer())
    fig.text(0.01, bb.y0 / fig.get_figheight() - 0.015, src, fontsize=8, color=INK2, ha="left", va="top")
    fig.savefig(OUT / name, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print("wrote", name)


def hour_label(h):
    return "12a" if h == 0 else "12p" if h == 12 else f"{h}a" if h < 12 else f"{h-12}p"


# 1. Headline: XGBoost vs persistence ------------------------------------------------
ov = pd.read_csv(S3 / "overall_full_september.csv", index_col=0)
fig, axes = plt.subplots(1, 3, figsize=(11, 3.8))
for ax, col, unit, better in zip(axes, ["MAE", "RMSE", "R2"], ["°F", "°F", ""],
                                 ["lower is better", "lower is better", "higher is better"]):
    vals = [ov.loc["Persistence", col], ov.loc["XGBoost", col]]
    bars = ax.bar(["Persistence", "XGBoost"], vals, color=[PERS, XGB], width=0.55)
    for b, v in zip(bars, vals):
        ax.text(b.get_x() + b.get_width() / 2, v, f"{v:.3f}" if col == "R2" else f"{v:.2f}{unit}",
                ha="center", va="bottom", fontsize=11, color=INK)
    ax.set_title(f"{'R²' if col == 'R2' else col}  ({better})", loc="left", fontsize=12)
    ax.margins(y=0.12)
    ax.grid(axis="x", visible=False)
    if col == "R2":
        ax.set_ylim(0.8, 1.0)
red = 1 - ov.loc["XGBoost", "MAE"] / ov.loc["Persistence", "MAE"]
fig.suptitle(f"XGBoost cuts 1-hour WBGT forecast error by {red:.0%} vs persistence", x=0.01, ha="left",
             fontsize=14, fontweight="bold", y=1.04)
fig.tight_layout()
save(fig, "M01_xgb_vs_persistence_overall.png")

# 2. Error by hour of day -------------------------------------------------------------
eh = pd.read_csv(S3 / "error_by_hour.csv")
hcol = "Hour of target (local)"
fig, (a1, a2) = plt.subplots(2, 1, figsize=(11, 7), sharex=True)
for model, c in [("Persistence", PERS), ("XGBoost", XGB)]:
    d = eh[eh.Model == model].sort_values(hcol)
    a1.plot(d[hcol], d.MAE, color=c, lw=2, marker="o", ms=5, label=model)
    a2.plot(d[hcol], d["Bias (mean error)"], color=c, lw=2, marker="o", ms=5, label=model)
a1.set_ylabel("MAE (°F)")
a1.set_title("Forecast error by hour of day (hour being forecast, local time)", loc="left")
a1.legend(loc="upper right")
a2.axhline(0, color=INK2, lw=1)
a2.set_ylabel("Mean error (°F)\n+ = predicts too high")
a2.set_title("Bias by hour: XGBoost overshoots at 7 a.m. and undershoots at 8–9 a.m.", loc="left")
x7 = eh[(eh.Model == "XGBoost") & (eh[hcol] == 7)]["Bias (mean error)"].item()
x8 = eh[(eh.Model == "XGBoost") & (eh[hcol] == 8)]["Bias (mean error)"].item()
a2.annotate(f"7 a.m.: {x7:+.2f}°F", (7, x7), (2.2, 1.5), color=INK, fontsize=10,
            arrowprops=dict(arrowstyle="-", color=INK2))
a2.annotate(f"8 a.m.: {x8:+.2f}°F", (8, x8), (2.6, -1.9), color=INK, fontsize=10,
            arrowprops=dict(arrowstyle="-", color=INK2))
a2.set_xticks(range(24))
a2.set_xticklabels([hour_label(h) for h in range(24)])
a2.set_xlabel("Hour of day")
fig.tight_layout()
save(fig, "M02_error_by_hour.png")

# 3. Threshold detection (recall) -----------------------------------------------------
te = pd.read_csv(S3 / "threshold_exceedance.csv")
te["thr"] = te["Threshold (F)"].str.extract(r"^([\d.]+)").astype(float)
labels = te.drop_duplicates("thr").sort_values("thr")["Threshold (F)"].tolist()
y = np.arange(len(labels))
fig, ax = plt.subplots(figsize=(10, 6))
h = 0.38
for i, (model, c) in enumerate([("Persistence", PERS), ("XGBoost", XGB)]):
    d = te[te.Model == model].set_index("Threshold (F)").loc[labels]
    bars = ax.barh(y + (i - 0.5) * h * -1, d["Recall (caught)"] * 100, height=h, color=c, label=model)
    for b, v in zip(bars, d["Recall (caught)"] * 100):
        ax.text(v + 0.8, b.get_y() + b.get_height() / 2, f"{v:.0f}%", va="center", fontsize=9, color=INK)
ax.set_yticks(y)
ax.set_yticklabels([l.replace(" (", "°F  (") for l in labels])
ax.invert_yaxis()
ax.set_xlim(0, 105)
ax.set_xlabel("Share of actual exceedances the forecast caught (recall, %)")
ax.set_title("Hot hours caught one hour ahead: detection falls at the black thresholds", loc="left")
ax.grid(axis="y", visible=False)
ax.legend(loc="lower right")
save(fig, "M03_threshold_detection_recall.png")

# 3b. Black-hour detection detail: caught / missed / false alarms ----------------------
blk = te[te["Threshold (F)"].str.contains("Black")]
fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=False)
for ax, (thr, d) in zip(axes, blk.groupby("Threshold (F)", sort=False)):
    d = d.set_index("Model").loc[["Persistence", "XGBoost"]]
    caught = d["Actual exceedances"] - d["Missed exceedances"]
    xs = np.arange(3)
    w = 0.38
    for j, (model, c) in enumerate([("Persistence", PERS), ("XGBoost", XGB)]):
        vals = [caught[model], d.loc[model, "Missed exceedances"], d.loc[model, "False alarms"]]
        bars = ax.bar(xs + (j - 0.5) * w, vals, width=w, color=c, label=model)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v, f"{int(v):,}", ha="center", va="bottom", fontsize=8.5)
    ax.set_xticks(xs)
    ax.set_xticklabels(["Caught", "Missed", "False alarms"])
    n = int(d["Actual exceedances"].iloc[0])
    t, cls = thr.split(" (")
    ax.set_title(f"{t}°F ({cls}  ·  {n:,} actual black half-hours", loc="left", fontsize=12)
    ax.grid(axis="x", visible=False)
    ax.set_ylabel("Half-hour forecasts")
axes[0].legend(loc="upper right")
fig.suptitle("Black-flag hours: XGBoost misses fewer and raises fewer false alarms than persistence",
             x=0.01, ha="left", fontsize=13, fontweight="bold", y=1.03)
fig.tight_layout()
save(fig, "M04_black_hour_detection.png")

# 4. Zone agreement ------------------------------------------------------------------
za = pd.read_csv(S3 / "zone_agreement.csv")
cats = [("Exact zone", "#2e9e44"), ("Predicted too LOW (under-warned)", "#d62828"),
        ("Predicted too HIGH (over-warned)", "#f2a600")]
rows = [(s, m) for s in ["Class 3 scenario", "Class 2 scenario"] for m in ["Persistence", "XGBoost"]]
fig, ax = plt.subplots(figsize=(10, 3.8))
for i, (s, m) in enumerate(rows):
    r = za[(za.Scenario == s) & (za.Model == m)].iloc[0]
    left = 0
    for cat, c in cats:
        v = r[cat]
        ax.barh(i, v, left=left, color=c, edgecolor="white", linewidth=2, height=0.7)
        if v > 4:
            ax.text(left + v / 2, i, f"{v:.1f}%", ha="center", va="center",
                    color="white" if c != "#f2a600" else INK, fontsize=10, fontweight="bold")
        left += v
ax.set_yticks(range(len(rows)))
ax.set_yticklabels([f"{s.replace(' scenario','')} · {m}" for s, m in rows])
ax.invert_yaxis()
ax.set_xlim(0, 100)
ax.set_xlabel("% of forecasts")
ax.grid(axis="y", visible=False)
ax.legend([plt.Rectangle((0, 0), 1, 1, color=c) for _, c in cats],
          ["Exact UIL zone", "Too low (under-warned)", "Too high (over-warned)"],
          loc="lower left", bbox_to_anchor=(0, 1.0), ncol=3)
ax.set_title("Getting the UIL heat zone right one hour ahead (threshold scenarios, not real class assignments)",
             loc="left", fontsize=12, pad=34)
save(fig, "M05_zone_agreement.png")

# 5. Confusion matrices (row-normalised), Class 3 scenario ---------------------------
fig, axes = plt.subplots(1, 2, figsize=(11, 4.8))
for ax, m in zip(axes, ["Persistence", "XGBoost"]):
    cm = pd.read_csv(S3 / f"zone_confusion_Class3_{m}.csv", index_col=0)
    pct = cm.div(cm.sum(axis=1), axis=0) * 100
    ax.imshow(pct.values, cmap="Blues", vmin=0, vmax=100)
    for i in range(5):
        for j in range(5):
            v = pct.values[i, j]
            ax.text(j, i, f"{v:.0f}%", ha="center", va="center", fontsize=9,
                    color="white" if v > 55 else INK)
    ax.set_xticks(range(5)); ax.set_xticklabels(cm.columns)
    ax.set_yticks(range(5)); ax.set_yticklabels(cm.index)
    ax.set_xlabel("Predicted zone"); ax.set_ylabel("Actual zone")
    ax.set_title(m, loc="left")
    ax.grid(False)
fig.suptitle("Class 3 scenario: where each actual zone was forecast (row %)", x=0.01, ha="left",
             fontsize=13, fontweight="bold", y=1.02)
fig.tight_layout()
save(fig, "M06_zone_confusion_class3.png")

# 6. Error by actual WBGT range -------------------------------------------------------
er = pd.read_csv(S3 / "error_by_wbgt_range.csv")
rng = er["Actual WBGT range (F)"].drop_duplicates().tolist()
x = np.arange(len(rng)); w = 0.38
fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.2))
for j, (m, c) in enumerate([("Persistence", PERS), ("XGBoost", XGB)]):
    d = er[er.Model == m].set_index("Actual WBGT range (F)").loc[rng]
    a1.bar(x + (j - 0.5) * w, d.MAE, width=w, color=c, label=m)
    a2.bar(x + (j - 0.5) * w, d["% under by >1F"], width=w, color=c, label=m)
for a in (a1, a2):
    a.set_xticks(x); a.set_xticklabels(rng); a.set_xlabel("Actual WBGT (°F)"); a.grid(axis="x", visible=False)
a1.set_ylabel("MAE (°F)"); a1.set_title("Error by how hot it actually was", loc="left"); a1.legend()
a2.set_ylabel("% underpredicted by more than 1°F")
a2.set_title("Under-warning grows at the hot end", loc="left")
xb = er[(er.Model == "XGBoost") & (er["Actual WBGT range (F)"] == ">=92")].iloc[0]
a2.annotate(f"≥92°F: {xb['% under by >1F']:.0f}% under by >1°F\nmean error {xb['Bias (mean error)']:+.2f}°F",
            (len(rng) - 1 + w / 2, xb["% under by >1F"]), (3.0, 44), fontsize=9.5,
            arrowprops=dict(arrowstyle="-", color=INK2))
fig.tight_layout()
save(fig, "M07_error_by_wbgt_range.png")

# 7. Error by region -----------------------------------------------------------------
eg = pd.read_csv(S3 / "error_by_region.csv")
reg = sorted(eg["THSADA Region"].unique())
x = np.arange(len(reg))
fig, ax = plt.subplots(figsize=(10, 4))
for j, (m, c) in enumerate([("Persistence", PERS), ("XGBoost", XGB)]):
    d = eg[eg.Model == m].set_index("THSADA Region").loc[reg]
    bars = ax.bar(x + (j - 0.5) * w, d.MAE, width=w, color=c, label=m)
    if m == "XGBoost":
        for b, v in zip(bars, d.MAE):
            ax.text(b.get_x() + b.get_width() / 2, v, f"{v:.2f}", ha="center", va="bottom", fontsize=9)
nlab = eg[eg.Model == "XGBoost"].set_index("THSADA Region").loc[reg, "n"].astype(int)
ax.set_xticks(x); ax.set_xticklabels([f"Region {r}\nn={n:,}" for r, n in zip(reg, nlab)], fontsize=9)
ax.set_ylabel("MAE (°F)"); ax.grid(axis="x", visible=False); ax.legend(loc="upper right", ncol=2)
ax.set_title("Forecast error by THSADA region (XGBoost beats persistence in every region)", loc="left")
save(fig, "M08_error_by_region.png")

# 8. Per-station: XGBoost vs persistence MAE -----------------------------------------
es = pd.read_csv(S3 / "error_by_station.csv")
fig, ax = plt.subplots(figsize=(6.5, 6.2))
ax.scatter(es.mae_persistence, es.mae_xgb, s=14, color=XGB, alpha=0.6, edgecolor="none")
lim = [0, max(es.mae_persistence.max(), es.mae_xgb.max()) * 1.05]
ax.plot(lim, lim, color=INK2, lw=1, ls="--")
ax.text(lim[1] * 0.97, lim[1] * 0.92, "equal error", ha="right", color=INK2, fontsize=9, rotation=0)
ax.set_xlim(lim); ax.set_ylim(lim)
ax.set_xlabel("Persistence MAE (°F)"); ax.set_ylabel("XGBoost MAE (°F)")
nb = int(es.xgb_beats_persistence.sum())
ax.set_title(f"Per station: XGBoost is better at {nb} of {len(es)} stations", loc="left", fontsize=12)
ax.set_aspect("equal")
save(fig, "M09_station_xgb_vs_persistence.png", src="Source: error_by_station.csv (September test set); points below the line = XGBoost better")

# 9. Warm night -> black afternoon --------------------------------------------------
t1 = pd.read_csv(PT / "t1_night_vs_black.csv")
x = np.arange(len(t1))
fig, ax = plt.subplots(figsize=(10, 4.6))
ax.bar(x - w / 2, t1.p_black2 * 100, width=w, color="#8a8a8a", label="Class 2 black threshold (89.8°F)")
ax.bar(x + w / 2, t1.p_black3 * 100, width=w, color="#222222", label="Class 3 black threshold (92.1°F)")
for i, r in t1.iterrows():
    ax.text(i + w / 2, r.p_black3 * 100, f"{r.p_black3*100:.1f}%", ha="center", va="bottom", fontsize=9)
    ax.text(i - w / 2, r.p_black2 * 100, f"{r.p_black2*100:.0f}%", ha="center", va="bottom", fontsize=9, color=INK2)
ax.set_xticks(x)
ax.set_xticklabels([f"{b}°F\n{d:,} days" for b, d in zip(t1.nbin, t1.days)])
ax.set_xlabel("Overnight minimum WBGT (station-days)")
ax.set_ylabel("% of station-days with a black afternoon")
ax.grid(axis="x", visible=False); ax.legend(loc="upper left")
ax.set_title("Warm nights predict black afternoons (3–5 p.m. hourly mean reaching black)", loc="left")
save(fig, "M10_warm_night_vs_black_afternoon.png",
     src="Source: analysis/patterns/tables/t1_night_vs_black.csv (cleaned, 0–110°F screened data, May–Sep 2026)")

"""Static charts for the IC memo (PNG): the football field, net leverage
against the covenant by case, and EV / revenue against growth for the comps.

Palette: three validated categorical slots (blue, orange, aqua) on a white
surface; text in neutral inks, never in a series colour; hairline solid grid;
2px lines; markers with a white ring; selective direct labels plus a legend
for multi-series charts. Every chart has a table next to it in the memo.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib import font_manager  # noqa: E402

SERIES = ["#2a78d6", "#eb6834", "#1baf7a"]
INK, INK2, MUTED, GRID, SURFACE = "#0b0b0b", "#52514e", "#8a8984", "#e6e6e3", "#ffffff"

FONT = "Arial" if any(f.name == "Arial" for f in font_manager.fontManager.ttflist) else "DejaVu Sans"

plt.rcParams.update({
    "font.family": FONT, "font.size": 9, "axes.edgecolor": GRID, "axes.labelcolor": INK2,
    "xtick.color": INK2, "ytick.color": INK2, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
    "grid.linestyle": "-", "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 200,
    "savefig.facecolor": SURFACE, "axes.facecolor": SURFACE, "legend.frameon": False,
})


def _banner(fig, synthetic: bool):
    if synthetic:
        fig.text(0.99, 0.01, "SYNTHETIC DATA", ha="right", va="bottom", fontsize=8, color="#c00000",
                 fontweight="bold")


def football(rows: list[dict], unaffected: float, offer: float, path: Path, synthetic: bool = False) -> Path:
    rows = [r for r in rows if r["low"] is not None]
    fig, ax = plt.subplots(figsize=(7.2, 3.4))
    y = np.arange(len(rows))[::-1]
    # A range far above the offer (a precedent EBITDA multiple on a target with thin EBITDA, say) would
    # stretch the axis until every other bar is a sliver: clip it at the axis edge and say so in its label.
    ref = max(offer, max(r["high"] for r in rows if r["high"] <= 3 * offer))
    cap = ref * 1.45
    lo = min(min(r["low"] for r in rows), unaffected)
    pad = (cap - lo) * 0.04
    for yi, r in zip(y, rows):
        clipped = r["high"] > cap
        end = cap if clipped else r["high"]
        ax.barh(yi, end - r["low"], left=r["low"], height=0.46, color=SERIES[0], zorder=3)
        label = f"\\${r['low']:,.0f} to \\${r['high']:,.0f}" + (" (off scale)" if clipped else "")   # \$: no mathtext
        ax.text(end + (cap - lo) * 0.012, yi, label, va="center", ha="left", fontsize=8, color=INK2, zorder=5,
                bbox={"facecolor": SURFACE, "edgecolor": "none", "pad": 0.8})
    ax.set_yticks(y, [r["method"] for r in rows], color=INK)
    ax.tick_params(axis="y", length=0)
    ax.set_xlim(lo - pad, cap * 1.62)
    ax.set_xticks([t for t in ax.get_xticks() if t <= cap])
    ax.grid(axis="y", visible=False)
    for x, label, color, ls, ha in ((unaffected, "Unaffected", INK2, (0, (4, 3)), "right"),
                                    (offer, "Offer", INK, "-", "left")):
        ax.axvline(x, color=color, linewidth=1.2, linestyle=ls, zorder=4)
        ax.text(x + (-1 if ha == "right" else 1) * (cap - lo) * 0.008, len(rows) - 0.2, f"{label} ${x:,.2f}",
                ha=ha, va="bottom", fontsize=8, color=color, bbox={"facecolor": SURFACE, "edgecolor": "none", "pad": 1.0})
    ax.set_xlabel("$ per share")
    ax.set_ylim(-0.7, len(rows) + 0.25)
    _banner(fig, synthetic)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return Path(path)


def leverage(cases: dict, covenant: list[float], refi_covenant: list[float], labels: dict[str, str], path: Path,
             synthetic: bool = False) -> Path:
    """cases: key -> list of net leverage for close..year 5."""
    fig, ax = plt.subplots(figsize=(7.2, 3.8))
    years = list(range(len(next(iter(cases.values())))))
    ax.plot(years[1:], covenant, color=MUTED, linewidth=1.5, linestyle=(0, (5, 3)), marker="s", markersize=4,
            label="Covenant (maximum)")
    if list(refi_covenant) != list(covenant):
        ax.plot(years[1:], refi_covenant, color=MUTED, linewidth=1.5, linestyle=(0, (1, 2)), marker="s",
                markersize=4, markerfacecolor=SURFACE, label="Covenant after amendment")
    for (key, values), color in zip(cases.items(), SERIES):
        ax.plot(years, values, color=color, linewidth=2, marker="o", markersize=5, markeredgecolor=SURFACE,
                markeredgewidth=1.5, label=labels[key], zorder=3, solid_capstyle="round")
        ax.annotate(f"{values[-1]:.1f}x", (years[-1], values[-1]), xytext=(6, 0), textcoords="offset points",
                    va="center", fontsize=8, color=INK2)
    ax.set_xticks(years, ["Close"] + [f"Y{y}" for y in years[1:]])
    ax.set_ylabel("Net debt / PF EBITDA (x)")
    ax.set_ylim(0, max(max(covenant), max(refi_covenant), max(max(v) for v in cases.values())) * 1.12)
    ax.set_xlim(-0.3, years[-1] + 0.6)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), fontsize=8, ncol=3)
    _banner(fig, synthetic)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return Path(path)


def comps_scatter(table: pd.DataFrame, reg: dict, target: tuple[str, float, float] | None, path: Path,
                  synthetic: bool = False) -> Path:
    df = table[["revenue_growth", "ev_revenue"]].apply(pd.to_numeric, errors="coerce").dropna()
    fig, ax = plt.subplots(figsize=(7.2, 3.4))
    x, y = df["revenue_growth"] * 100, df["ev_revenue"]
    ax.scatter(x, y, s=34, color=SERIES[0], edgecolor=SURFACE, linewidth=1.2, zorder=3, label="Comparables")
    for tk, xi, yi in zip(df.index, x, y):
        ax.annotate(tk, (xi, yi), xytext=(4, 3), textcoords="offset points", fontsize=7, color=MUTED)
    if reg.get("slope") is not None:
        xs = np.linspace(min(x.min(), 0), x.max() * 1.05, 50)
        ax.plot(xs, reg["intercept"] + reg["slope"] * xs, color=INK2, linewidth=1.2,
                label=f"Fit: R² {reg['r2']:.2f}")
    if target is not None:
        name, tx, ty = target
        ax.scatter([tx * 100], [ty], s=60, color=SERIES[1], edgecolor=SURFACE, linewidth=1.5, zorder=4,
                   label=f"{name} (unaffected)")
        ax.annotate(name, (tx * 100, ty), xytext=(6, -10), textcoords="offset points", fontsize=8, color=INK,
                    fontweight="bold")
    ax.set_xlabel("LTM revenue growth (%)")
    ax.set_ylabel("EV / LTM revenue (x)")
    ax.legend(loc="upper left", fontsize=8)
    _banner(fig, synthetic)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return Path(path)

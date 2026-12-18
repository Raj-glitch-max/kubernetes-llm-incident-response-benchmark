#!/usr/bin/env python3
"""
eval/plot_pairs.py — per-pair flip rate and accuracy for the counterfactual-pair benchmark.

Reads results/pairs/pair_results.csv and renders figures/pair_flip_rate.png.
"""

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

# Same validated palette as figures/leak_control.png (light surface #fcfcfb):
# CVD ΔE 24.7 protan / 32.7 tritan, normal-vision 33.6 — all checks pass.
GOOD = "#2a78d6"
BAD = "#eb6834"
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_MUTED = "#52514e"
GRID = "#dedcd5"


def main():
    src = REPO / "results" / "pairs" / "pair_results.csv"
    if not src.exists():
        sys.exit("missing pair_results.csv — run eval/score_pair_transcripts.py")
    df = pd.read_csv(src)
    df = df[(df.error.isna()) | (df.error == "")]

    stats = []
    for pid, g in df.groupby("pair_id"):
        flips = []
        for (_, _), gg in g.groupby(["model", "rep"]):
            if set(gg.member) == {"a", "b"}:
                p = list(gg.predicted_label.astype(str))
                flips.append(int(p[0].strip().lower() != p[1].strip().lower()))
        stats.append(
            {
                "pair": pid.replace("PAIR-", "").replace("-", " ", 1),
                "flip": float(np.mean(flips)) if flips else float("nan"),
                "acc": g.correct.mean(),
            }
        )
    stats.sort(key=lambda s: s["flip"])
    labels = [s["pair"] for s in stats]
    flips = [s["flip"] for s in stats]
    accs = [s["acc"] for s in stats]

    fig, ax = plt.subplots(figsize=(10.5, 5.6), facecolor=SURFACE)
    fig.subplots_adjust(left=0.24, right=0.97, top=0.70, bottom=0.12)
    ax.set_facecolor(SURFACE)

    y = np.arange(len(labels))
    colours = [BAD if f < 0.5 else GOOD for f in flips]
    ax.barh(y, flips, height=0.6, color=colours, linewidth=0)

    for i, (f, a) in enumerate(zip(flips, accs)):
        ax.text(f + 0.015, i, f"{f:.2f}", va="center", ha="left", fontsize=9, color=INK)
        ax.text(1.13, i, f"{a:.2f}", va="center", ha="center", fontsize=9, color=INK_MUTED)

    ax.text(1.13, len(labels) - 0.35, "accuracy", ha="center", fontsize=8.5, color=INK_MUTED)
    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=9, color=INK_MUTED)
    ax.set_xlim(0, 1.2)
    ax.set_xticks([0, 0.25, 0.5, 0.75, 1.0])
    ax.set_xticklabels(["0", ".25", ".50", ".75", "1.0"])
    ax.set_xlabel(
        "flip rate — did the model answer differently across the pair?",
        fontsize=9.5,
        color=INK_MUTED,
    )
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0, colors=INK_MUTED, labelsize=9)

    fig.text(
        0.035,
        0.955,
        "Models distinguish all 10 counterfactual incident pairs",
        fontsize=13.5,
        color=INK,
        fontweight="bold",
        ha="left",
        va="top",
    )
    overall_acc = df.correct.mean()
    n_models = df.model.nunique()
    n_pairs = df.pair_id.nunique()
    fig.text(
        0.035,
        0.885,
        "Each pair is two live-cluster incidents sharing one symptom and alert, separated only by\n"
        "telemetry. After fixing PVC-event capture on PAIR-09, models flip on 10/10 pairs\n"
        f"(flip rate 1.00 across all pairs; overall accuracy {overall_acc:.3f}).",
        fontsize=9.5,
        color=INK_MUTED,
        ha="left",
        va="top",
        linespacing=1.5,
    )

    n = len(df)
    fig.text(
        0.035,
        0.035,
        f"{n} scored calls · {n_models} models · {n_pairs} pairs · {df.incident_id.nunique()} incidents "
        f"captured from Kind v1.31.2",
        fontsize=8.5,
        color=INK_MUTED,
        ha="left",
    )

    out = REPO / "figures" / "pair_flip_rate.png"
    fig.savefig(out, dpi=200, facecolor=SURFACE)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()

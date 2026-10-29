#!/usr/bin/env python3
"""
eval/plot_pairs.py — the figure for the counterfactual-pair benchmark.

Design intent: the story is not the average, it is the outlier. On nine of ten
failure modes models read the evidence and flip their answer between the two
members of a pair. On one they do not — they answer the same label to both and
collect exactly 50%. Flip rate makes that visible in a way accuracy alone cannot,
so flip rate is the encoded quantity and accuracy is the annotation.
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
        "Where models stop reading the evidence",
        fontsize=13.5,
        color=INK,
        fontweight="bold",
        ha="left",
        va="top",
    )
    fig.text(
        0.035,
        0.885,
        "Each pair is two real incidents sharing one symptom and one alert, separated only by\n"
        "telemetry. A model that answers identically to both is not using the evidence — and on\n"
        "PVC-missing vs storage-class-unavailable, every model does exactly that, scoring 0.50.",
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
        f"{n} scored calls · 5 models · 10 pairs · 20 incidents captured "
        f"from a live Kubernetes cluster",
        fontsize=8.5,
        color=INK_MUTED,
        ha="left",
    )

    out = REPO / "figures" / "pair_flip_rate.png"
    fig.savefig(out, dpi=200, facecolor=SURFACE)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()

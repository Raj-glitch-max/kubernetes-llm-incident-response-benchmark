#!/usr/bin/env python3
"""
eval/plot_leak_control.py — the one figure that carries the paper's primary result.

Reads results/leak_control/leak_control_results.csv and renders figures/leak_control.png.
No API calls. Regenerate any time with: make figure

Design intent: the finding is a 2x2 interaction — accuracy tracks the *label* and is
independent of the *evidence*. The panels are the evidence factor and the colour is the
label factor, so "the two panels look identical, the two colours do not" is legible
before any number is read.
"""

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

# Validated with the dataviz palette validator (light surface #fcfcfb):
# CVD separation ΔE 24.7 protan / 32.7 tritan, normal-vision ΔE 33.6 — all checks pass.
LEAKED = "#eb6834"  # label present in the prompt — the confounded condition
DELEAKED = "#2a78d6"  # label removed — the honest condition
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_MUTED = "#52514e"
GRID = "#dedcd5"

SHORT = {
    "meta/llama-3.1-70b-instruct": "llama-3.1-70b",
    "openai/gpt-oss-20b": "gpt-oss-20b",
    "nvidia/nemotron-3-nano-30b-a3b": "nemotron-3-nano-30b",
}


def main():
    src = REPO / "results" / "leak_control" / "leak_control_results.csv"
    if not src.exists():
        sys.exit(f"missing {src} — run `make leak-control` first")
    df = pd.read_csv(src)
    df = df[(df.error.isna()) | (df.error == "")]
    df = df[df.incident_id == "INC-013"]  # the only cell free of enum and base-rate confounds
    if df.empty:
        sys.exit("no INC-013 rows in leak_control_results.csv")

    models = [m for m in SHORT if m in set(df.model)]
    panels = [
        ("evidence present", "A_leaked", "A_deleaked"),
        ("evidence blanked", "D_leaked", "D_deleaked"),
    ]

    fig, axes = plt.subplots(1, 2, figsize=(10.5, 5.4), sharey=True, facecolor=SURFACE)
    fig.subplots_adjust(left=0.09, right=0.98, top=0.68, bottom=0.15, wspace=0.10)

    width = 0.30
    for ax, (title, cond_leaked, cond_deleaked) in zip(axes, panels):
        ax.set_facecolor(SURFACE)
        for spine in ("top", "right", "left"):
            ax.spines[spine].set_visible(False)
        ax.spines["bottom"].set_color(GRID)
        ax.set_axisbelow(True)
        ax.yaxis.grid(True, color=GRID, linewidth=0.8)
        ax.tick_params(length=0, colors=INK_MUTED, labelsize=9)

        for i, model in enumerate(models):
            sub = df[df.model == model]
            for offset, cond, colour in (
                (-width / 2 - 0.012, cond_leaked, LEAKED),  # 2px-equivalent gap
                (+width / 2 + 0.012, cond_deleaked, DELEAKED),
            ):
                vals = sub[sub.condition == cond].rca_accuracy
                if not len(vals):
                    continue
                mean = vals.mean()
                ax.bar(i + offset, mean, width, color=colour, linewidth=0)
                ax.text(
                    i + offset,
                    mean + 0.035,
                    f"{mean:.2f}",
                    ha="center",
                    va="bottom",
                    fontsize=9,
                    color=INK,
                )

        ax.set_xticks(range(len(models)))
        ax.set_xticklabels([SHORT[m] for m in models], fontsize=9, color=INK_MUTED)
        ax.set_ylim(0, 1.16)
        ax.set_yticks([0, 0.25, 0.5, 0.75, 1.0])
        ax.set_title(title, fontsize=10.5, color=INK, pad=10)

    axes[0].set_ylabel("RCA accuracy", fontsize=10, color=INK_MUTED)
    axes[0].set_yticklabels(["0", ".25", ".50", ".75", "1.0"])

    fig.text(
        0.09,
        0.955,
        "Accuracy tracks the leaked label, not the evidence",
        fontsize=13.5,
        color=INK,
        fontweight="bold",
        ha="left",
        va="top",
    )
    fig.text(
        0.09,
        0.885,
        "INC-013 (NetworkFailure). Telemetry is byte-identical within each panel; only the "
        "ground-truth\nlabel moves. The two panels are the published ablation — and they are "
        "indistinguishable.",
        fontsize=9.5,
        color=INK_MUTED,
        ha="left",
        va="top",
        linespacing=1.5,
    )

    handles = [
        plt.Rectangle((0, 0), 1, 1, color=LEAKED),
        plt.Rectangle((0, 0), 1, 1, color=DELEAKED),
    ]
    fig.legend(
        handles,
        ["ground-truth label in prompt", "label removed"],
        loc="lower center",
        ncol=2,
        frameon=False,
        fontsize=9.5,
        labelcolor=INK_MUTED,
        bbox_to_anchor=(0.54, -0.012),
    )

    out = REPO / "figures" / "leak_control.png"
    fig.savefig(out, dpi=200, facecolor=SURFACE)
    print(f"wrote {out}")

    for model in models:
        sub = df[df.model == model]
        a_l = sub[sub.condition == "A_leaked"].rca_accuracy.mean()
        a_d = sub[sub.condition == "A_deleaked"].rca_accuracy.mean()
        d_l = sub[sub.condition == "D_leaked"].rca_accuracy.mean()
        print(f"  {SHORT[model]:22} published ECS {a_l - d_l:+.2f}   leak effect {a_l - a_d:+.2f}")


if __name__ == "__main__":
    main()

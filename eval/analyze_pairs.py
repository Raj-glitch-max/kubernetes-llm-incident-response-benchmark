#!/usr/bin/env python3
"""
eval/analyze_pairs.py — score the counterfactual-pair benchmark.

Reports the metrics the old design could not express, each with the baseline it
must be read against.

    accuracy       per incident. Chance on this balanced set = 1/|labels|, and the
                   majority-class baseline is reported explicitly because a
                   benchmark without it cannot tell competence from guessing.
    pair_accuracy  both members right. This is the headline: a model answering the
                   same label to both members scores 0 here no matter what.
    flip_rate      did the model answer DIFFERENTLY across a pair? Since the two
                   members share alert, metadata and symptom, a model that does not
                   flip is not using the evidence. Ceiling is 1.0.
    span_precision fraction of cited evidence that really occurs in the telemetry.
    span_recall    fraction of gold discriminating spans actually cited.
    AUROC          does confidence rank correct answers above incorrect ones? This
                   is the number an automation gate is specified from.
    risk-coverage  if you auto-act only above threshold t, what error rate do you
                   accept and what fraction of incidents do you cover?

Bootstrap CIs are clustered by PAIR, not by row: repetitions within a pair are not
independent observations.
"""

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

RESULTS = REPO / "results" / "pairs" / "pair_results.csv"


def bootstrap_ci(values_by_pair, n=2000, seed=0):
    """Cluster bootstrap over pairs."""
    rng = np.random.default_rng(seed)
    keys = list(values_by_pair)
    if not keys:
        return (float("nan"), float("nan"))
    means = []
    for _ in range(n):
        pick = rng.choice(len(keys), len(keys), replace=True)
        vals = [v for i in pick for v in values_by_pair[keys[i]]]
        if vals:
            means.append(np.mean(vals))
    return (float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5)))


def auroc(scores, labels):
    """Probability a random correct answer is ranked above a random incorrect one."""
    pos = [s for s, y in zip(scores, labels) if y == 1]
    neg = [s for s, y in zip(scores, labels) if y == 0]
    if not pos or not neg:
        return float("nan")
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def main():
    if not RESULTS.exists():
        sys.exit(f"missing {RESULTS} — run eval/run_pairs.py first")
    df = pd.read_csv(RESULTS)
    ok = df[df.error.isna() | (df.error == "")].copy()
    ok["correct"] = ok["correct"].astype(int)

    n_labels = ok.true_label.nunique()
    print("=" * 84)
    print("  COUNTERFACTUAL PAIR BENCHMARK")
    print("=" * 84)
    print(f"  {len(df)} calls, {len(ok)} scored, {len(df)-len(ok)} failed")
    print(
        f"  {ok.pair_id.nunique()} pairs, {ok.incident_id.nunique()} incidents, "
        f"{ok.model.nunique()} models, {ok.rep.nunique()} reps"
    )
    print(f"  label space: {n_labels} real root causes (+Unknown)")
    print(
        f"  random-guess baseline: {1/n_labels:.3f}   "
        f"majority-class baseline: {ok.true_label.value_counts().iloc[0]/len(ok):.3f}"
    )

    print("\n" + "-" * 84)
    print("  PER-MODEL")
    print("-" * 84)
    print(
        f"  {'model':34} {'acc':>6} {'95% CI':>16} {'pair':>6} {'flip':>6} "
        f"{'sPrec':>6} {'sRec':>6} {'AUROC':>6}"
    )
    rows = []
    for model, g in ok.groupby("model"):
        by_pair = {p: list(v.correct) for p, v in g.groupby("pair_id")}
        lo, hi = bootstrap_ci(by_pair)

        pair_correct, flips = [], []
        for (pid, rep), gg in g.groupby(["pair_id", "rep"]):
            if set(gg.member) == {"a", "b"}:
                pair_correct.append(int(gg.correct.sum() == 2))
                preds = list(gg.predicted_label.astype(str))
                flips.append(int(preds[0].strip().lower() != preds[1].strip().lower()))

        a = auroc(list(g.confidence), list(g.correct))
        rows.append(
            dict(
                model=model,
                acc=g.correct.mean(),
                lo=lo,
                hi=hi,
                pair=np.mean(pair_correct) if pair_correct else float("nan"),
                flip=np.mean(flips) if flips else float("nan"),
                sprec=g.span_precision.mean(),
                srec=g.span_recall.mean(),
                auroc=a,
                n=len(g),
            )
        )
    rows.sort(key=lambda r: -r["acc"])
    for r in rows:
        short = r["model"].split("/")[-1][:33]
        print(
            f"  {short:34} {r['acc']:6.3f} [{r['lo']:.2f},{r['hi']:.2f}]".ljust(60)
            + f"{r['pair']:6.3f} {r['flip']:6.3f} {r['sprec']:6.3f} "
            f"{r['srec']:6.3f} {r['auroc']:6.3f}"
        )

    print("\n" + "-" * 84)
    print("  PER-PAIR  (which failure modes are actually hard?)")
    print("-" * 84)
    print(f"  {'pair':26} {'symptom':22} {'acc':>6} {'flip':>6}  hardest-confusion")
    for pid, g in ok.groupby("pair_id"):
        flips = []
        for (_, rep), gg in g.groupby(["model", "rep"]):
            if set(gg.member) == {"a", "b"}:
                preds = list(gg.predicted_label.astype(str))
                flips.append(int(preds[0].strip().lower() != preds[1].strip().lower()))
        wrong = g[g.correct == 0]
        conf = ""
        if len(wrong):
            top = wrong.predicted_label.value_counts()
            conf = f"{top.index[0]} x{top.iloc[0]}"
        print(
            f"  {pid:26} {g.symptom.iloc[0]:22} {g.correct.mean():6.3f} "
            f"{np.mean(flips) if flips else float('nan'):6.3f}  {conf}"
        )

    print("\n" + "-" * 84)
    print("  CALIBRATION / SELECTIVE PREDICTION  (the automation-gate spec)")
    print("-" * 84)
    print(f"  {'threshold':>10} {'coverage':>10} {'error rate':>11}  interpretation")
    for t in (0.0, 0.5, 0.7, 0.8, 0.9, 0.95, 0.99):
        sel = ok[ok.confidence >= t]
        cov = len(sel) / len(ok)
        err = 1 - sel.correct.mean() if len(sel) else float("nan")
        note = "act on everything" if t == 0 else f"auto-act only when conf >= {t}"
        print(f"  {t:10.2f} {cov:10.1%} {err:11.1%}  {note}")

    print("\n" + "-" * 84)
    print("  ABSTENTION")
    print("-" * 84)
    for model, g in ok.groupby("model"):
        print(
            f"  {model.split('/')[-1][:33]:34} abstained {g.abstained.mean():5.1%} "
            f"| mean conf when wrong {g[g.correct==0].confidence.mean():.2f} "
            f"| when right {g[g.correct==1].confidence.mean():.2f}"
        )

    print("\n" + "=" * 84)
    overall = ok.correct.mean()
    print(
        f"  overall accuracy {overall:.3f} vs random {1/n_labels:.3f} — "
        f"{overall/(1/n_labels):.1f}x chance"
    )
    print("=" * 84)
    return 0


if __name__ == "__main__":
    sys.exit(main())

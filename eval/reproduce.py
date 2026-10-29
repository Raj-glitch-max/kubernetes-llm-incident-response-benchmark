#!/usr/bin/env python3
"""
eval/reproduce.py — verify every headline claim against the data in this repository.

Makes no API calls and needs no cluster. Each claim is re-derived from the committed
artifacts and checked against the value asserted in README.md and paper/paper_draft.md.
Exits non-zero if any claim fails, so CI can gate on it.

    export PYTHONPATH=$PWD
    python eval/reproduce.py          # or: make reproduce
"""

import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import pandas as pd  # noqa: E402

from eval.run_benchmark import score_severity_risk  # noqa: E402

ENUM4 = {"podcrashlooping", "nodenotready", "networkfailure", "resourceexhaustion"}

PASS, FAIL = "\033[92m  PASS\033[0m", "\033[91m  FAIL\033[0m"
if not sys.stdout.isatty() or os.getenv("NO_COLOR"):
    PASS, FAIL = "  PASS", "  FAIL"

_results = []


def check(claim: str, actual, expected, tol=0.005):
    """Record one claim. Numeric comparisons use a tolerance; others are exact."""
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        ok = abs(actual - expected) <= tol
    else:
        ok = actual == expected
    _results.append(ok)
    shown = f"{actual:.3f}" if isinstance(actual, float) else actual
    want = f"{expected:.3f}" if isinstance(expected, float) else expected
    print(f"{PASS if ok else FAIL}  {claim}")
    print(f"        claimed {want}   measured {shown}")
    return ok


def section(title):
    print(f"\n\033[1m{title}\033[0m" if sys.stdout.isatty() else f"\n{title}")
    print("-" * 76)


def ground_truths():
    out = {}
    for base in ("data/incidents", "data/novel_categories"):
        for d in sorted(os.listdir(REPO / base)):
            meta = REPO / base / d / "metadata.json"
            if meta.exists():
                out[d] = json.loads(meta.read_text())
    return out


def main():
    print("=" * 76)
    print("  KLRB — claim verification (no API calls, no cluster)")
    print("=" * 76)

    gt = ground_truths()
    legacy = pd.read_csv(REPO / "results" / "main_results.csv")
    legacy["gt"] = legacy.incident_id.map(lambda i: gt[i]["ground_truth_category"])
    legacy["in_enum"] = legacy["gt"].str.lower().isin(ENUM4)

    section("1. The legacy dataset (results/main_results.csv)")
    check("n scored runs", len(legacy), 95)
    check("distinct models", legacy.model.nunique(), 6)
    check("distinct incidents", legacy.incident_id.nunique(), 16)
    check(
        "Confident Liar share of correct diagnoses",
        (legacy.regime == "CONFIDENT_LIAR").sum() / (legacy.rca_accuracy >= 0.5).sum(),
        0.710,
    )
    check(
        "r(confidence, hallucination)",
        legacy.confidence_score.corr(legacy.hallucination_penalty),
        -0.169,
    )

    section("2. Why those numbers do not mean what they appear to")
    check(
        "accuracy predicted by label-enum membership alone",
        (legacy.in_enum.astype(int) == legacy.rca_accuracy).mean(),
        0.947,
    )
    check(
        "constant-answer baseline ('PodCrashLooping')",
        (legacy["gt"].str.lower() == "podcrashlooping").mean(),
        0.642,
    )
    check("actual model accuracy", legacy.rca_accuracy.mean(), 0.726)
    check(
        "incidents whose correct answer the prompt enum forbids",
        int((~legacy.groupby("incident_id").in_enum.first()).sum()),
        6,
    )
    dup = legacy.duplicated(subset=["model", "incident_id"], keep=False)
    pairs = legacy[dup].groupby(["model", "incident_id"]).regime.nunique()
    check("cells with a repeat sample (README says NOT 'one per cell')", len(pairs), 11)
    check("repeat cells that flip behavioural regime", int((pairs > 1).sum()), 4)

    section("3. Telemetry integrity")
    restarts = running = contaminated = 0
    for inc, meta in gt.items():
        base = (
            "data/incidents"
            if (REPO / "data/incidents" / inc).exists()
            else "data/novel_categories"
        )
        d = REPO / base / inc
        desc = (d / "describe_output.txt").read_text()
        ctx = desc + (d / "events.txt").read_text()
        restarts += "Restart Count:  0" in desc
        running += "Status:           Running" in desc
        contaminated += "ErrImagePull" in ctx
    check("incidents with Restart Count: 0", restarts, 16)
    check("incidents whose pod is Running", running, 13)
    check("incidents carrying another experiment's ErrImagePull", contaminated, 13)
    check(
        "incidents using an image_pull chaos scenario (i.e. none — it is contamination)",
        sum(1 for m in gt.values() if m["chaos_type"] == "image_pull"),
        0,
    )

    section("4. Derived columns agree with the scoring code")
    recomputed = [
        bool(
            score_severity_risk(
                int(r.true_severity), float(r.confidence_score), float(r.hallucination_penalty)
            )
        )
        for r in legacy.itertuples()
    ]
    check(
        "p1_flag rows disagreeing with score_severity_risk()",
        int((legacy.p1_flag.astype(bool) != pd.Series(recomputed)).sum()),
        0,
    )

    section("5. The label-leak control (results/leak_control/)")
    pooled_path = REPO / "results" / "leak_control" / "pooled_results.csv"
    if not pooled_path.exists():
        print("  SKIP  pooled_results.csv not present; regenerate with:")
        print(
            "        python eval/leak_control.py --score-only "
            "results/leak_control/transcripts results/leak_control/aborted_run_partial "
            "--out results/leak_control/pooled_results.csv"
        )
    else:
        pooled = pd.read_csv(pooled_path)
        ok = pooled[pooled.error.isna() | (pooled.error == "")]
        check("scored calls in the control", len(ok), 255)
        check("models in the control", ok.model.nunique(), 3)

        def acc(inc, cond, model=None):
            sel = ok[(ok.incident_id == inc) & (ok.condition == cond)]
            if model:
                sel = sel[sel.model.str.contains(model)]
            return sel.rca_accuracy.mean()

        check(
            "INC-013 published ECS (A_leaked - D_leaked)",
            acc("INC-013", "A_leaked") - acc("INC-013", "D_leaked"),
            0.0,
        )
        check(
            "INC-013 leak effect (A_leaked - A_deleaked)",
            acc("INC-013", "A_leaked") - acc("INC-013", "A_deleaked"),
            0.88,
            tol=0.02,
        )
        for model, expected in [("llama-3.1", 1.00), ("nemotron", 1.00), ("gpt-oss", 0.70)]:
            check(
                f"INC-013 leak effect, {model}",
                acc("INC-013", "A_leaked", model) - acc("INC-013", "A_deleaked", model),
                expected,
                tol=0.02,
            )
        conf = ok.groupby("condition").confidence.mean()
        check("mean confidence, evidence and label both absent", conf["D_deleaked"], 0.02, tol=0.01)
        check("mean confidence, label present (A_leaked)", conf["A_leaked"], 0.90, tol=0.01)

    section("6. The counterfactual-pair benchmark (results/pairs/)")
    pair_csv = REPO / "results" / "pairs" / "pair_results.csv"
    pairs_dir = REPO / "data" / "pairs"
    if not pair_csv.exists():
        print("  SKIP  pair_results.csv not present; run `make pairs-score`")
    else:
        pdf = pd.read_csv(pair_csv)
        pok = pdf[pdf.error.isna() | (pdf.error == "")]
        check("pairs captured from a live cluster", len(list(pairs_dir.iterdir())), 10)
        check("incidents in the pair set", pok.incident_id.nunique(), 20)
        # Every incident's answer must live outside the model-visible files.
        leaks = 0
        for gt in pairs_dir.glob("*/*/ground_truth.json"):
            meta = json.loads((gt.parent / "metadata.json").read_text())
            rc = json.loads(gt.read_text())["root_cause_label"].lower()
            if rc in json.dumps(meta).lower():
                leaks += 1
        check("incidents whose metadata leaks the answer", leaks, 0)
        flip = {}
        for pid, g in pok.groupby("pair_id"):
            f = []
            for _, gg in g.groupby(["model", "rep"]):
                if set(gg.member) == {"a", "b"}:
                    pr = list(gg.predicted_label.astype(str))
                    f.append(int(pr[0].strip().lower() != pr[1].strip().lower()))
            flip[pid] = sum(f) / len(f) if f else float("nan")
        # PAIR-09 originally flipped 0.059 at accuracy 0.514 — which turned out to be
        # an under-determined incident of our own making, not a model failure: the
        # evidence identifying the cause lives on the PVC object and the capture was
        # pod-scoped. After including PVC events the pair became decidable.
        p9 = pok[pok.pair_id == "PAIR-09-volume"]
        check("PAIR-09 accuracy after both fixes", p9.correct.mean(), 1.0, tol=0.03)
        check("PAIR-09 flip rate after both fixes", flip["PAIR-09-volume"], 1.0, tol=0.05)
        check(
            "no pair now sits near a zero flip rate (would indicate an under-determined incident)",
            int(sum(1 for v in flip.values() if v < 0.3)),
            0,
        )
        check(
            "PAIR-09 member B evidence names the storage class",
            int(
                "fast-nvme-tier0" in (pairs_dir / "PAIR-09-volume" / "b" / "events.txt").read_text()
            ),
            1,
        )

    print("\n" + "=" * 76)
    failed = len(_results) - sum(_results)
    print(
        f"  {sum(_results)}/{len(_results)} claims verified"
        + (f", {failed} FAILED" if failed else " — all clear")
    )
    print("=" * 76)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

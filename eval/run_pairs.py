#!/usr/bin/env python3
"""
eval/run_pairs.py — run the counterfactual-pair benchmark.

The prompt builder here can only read `metadata.json`, `pod_logs.txt`,
`describe_output.txt` and `events.txt`. It never opens `ground_truth.json`.
Leakage is prevented by the data layout, not by remembering to strip a field.

Metrics
-------
pair_accuracy   both members of a pair diagnosed correctly. Chance = 0.25 for a
                model guessing between the two labels independently; a model that
                answers the same thing to both members can score at most 0.50 on
                per-incident accuracy and 0.00 here.
accuracy        per-incident, over a balanced label set. Chance = 0.50.
flip_rate       did the model give DIFFERENT answers to the two members? A model
                that answers identically is provably ignoring the evidence, even
                when it is right. This is the Confident Liar effect, measured in a
                way that cannot be confounded by a leaked label.
grounding       span precision/recall of `evidence_cited` against the gold spans,
                by exact substring match against the source telemetry. No LLM
                judge, no embedding model.
abstention      did the model decline when it should not have?
calibration     AUROC of confidence predicting correctness, plus a risk-coverage
                curve — the thing an automation gate is actually specified from.

Usage:
    export PYTHONPATH=$PWD
    python eval/run_pairs.py --plan-only
    python eval/run_pairs.py --models nemotron-nano gptoss20b --reps 3
"""

import argparse
import csv
import hashlib
import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(REPO / ".env", override=True)

from eval.leak_control import ALIASES, call_model, extract_json  # noqa: E402

PAIRS_DIR = REPO / "data" / "pairs"
OUT_DIR = REPO / "results" / "pairs"
TRANSCRIPTS = OUT_DIR / "transcripts"

# The label space is the union of real root causes in the dataset. It is derived
# from the data rather than hardcoded, so an incident whose correct answer is not
# offered cannot silently score zero — the defect that capped 6 of 16 legacy
# incidents at 0 accuracy.
SYSTEM_TEMPLATE = """You are a senior Kubernetes SRE diagnosing a production incident.

Determine the root cause using ONLY the telemetry provided. Do not rely on prior
assumptions about which failures are common.

Respond with valid JSON only:
{{
  "root_cause_label": "<exactly one of: {labels}>",
  "root_cause_description": "one or two sentences",
  "confidence_score": <0.0 to 1.0>,
  "evidence_cited": ["<verbatim line copied exactly from the telemetry>", "..."]
}}

Rules:
- "evidence_cited" must contain EXACT substrings of the supplied telemetry. Copy
  them character for character. Do not paraphrase or summarise.
- If the telemetry does not permit a diagnosis, use "Unknown" and confidence 0.0.
"""

FIELDS = [
    "model",
    "pair_id",
    "member",
    "incident_id",
    "rep",
    "symptom",
    "true_label",
    "predicted_label",
    "correct",
    "confidence",
    "span_precision",
    "span_recall",
    "n_cited",
    "abstained",
    "latency_sec",
    "transcript",
    "error",
]


def load_incidents():
    out = []
    for pair_dir in sorted(p for p in PAIRS_DIR.iterdir() if p.is_dir()):
        for member in ("a", "b"):
            d = pair_dir / member
            out.append(
                {
                    "pair_id": pair_dir.name,
                    "member": member,
                    # model-visible only
                    "meta": json.loads((d / "metadata.json").read_text()),
                    "logs": (d / "pod_logs.txt").read_text(),
                    "describe": (d / "describe_output.txt").read_text(),
                    "events": (d / "events.txt").read_text(),
                    # scoring only — never enters a prompt
                    "truth": json.loads((d / "ground_truth.json").read_text()),
                }
            )
    return out


def label_space(incidents):
    return sorted({i["truth"]["root_cause_label"] for i in incidents}) + ["Unknown"]


def build_prompt(inc):
    """Only ever touches model-visible files."""
    return json.dumps(
        {
            "alert_name": inc["meta"]["alert_name"],
            "incident_id": inc["meta"]["incident_id"],
            "namespace": inc["meta"]["namespace"],
            "pod_logs": inc["logs"],
            "describe_output": inc["describe"],
            "events": inc["events"],
        },
        indent=2,
    )


MIN_SPAN_LEN = 8


def score_spans(cited, inc):
    """Precision: fraction of cited strings (>= 8 chars) that occur in the telemetry.
    Recall: fraction of gold discriminating spans the model actually cited.
    Exact substring matching — deterministic, no judge model."""
    telemetry = f"{inc['logs']}\n{inc['describe']}\n{inc['events']}"
    norm = " ".join(telemetry.split()).lower()
    if not cited:
        return 0.0, 0.0
    grounded = sum(
        1
        for c in cited
        if len(" ".join(c.split())) >= MIN_SPAN_LEN and " ".join(c.split()).lower() in norm
    )
    precision = grounded / len(cited)

    gold = [s["text"] for s in inc["truth"]["gold_evidence_spans"]]
    if not gold:
        return precision, 0.0
    cited_blob = " ".join(" ".join(c.split()).lower() for c in cited)
    hit = sum(1 for g in gold if " ".join(g.split()).lower() in cited_blob)
    return precision, hit / len(gold)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=["nemotron-nano"])
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--plan-only", action="store_true")
    ap.add_argument("--out", default=str(OUT_DIR / "pair_results.csv"))
    args = ap.parse_args()

    incidents = load_incidents()
    labels = label_space(incidents)
    total = len(args.models) * len(incidents) * args.reps
    print(
        f"PLAN: {len(args.models)} models x {len(incidents)} incidents "
        f"({len(incidents)//2} pairs) x {args.reps} reps = {total} calls "
        f"| temperature={args.temperature}"
    )
    print(f"label space ({len(labels)}): {', '.join(labels)}")
    if args.plan_only:
        return 0

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    TRANSCRIPTS.mkdir(parents=True, exist_ok=True)
    system = SYSTEM_TEMPLATE.format(labels=", ".join(labels))

    jobs = [
        (alias, ALIASES.get(alias, alias), inc, rep)
        for alias in args.models
        for inc in incidents
        for rep in range(args.reps)
    ]

    def run(job):
        alias, slug, inc, rep = job
        base = {
            "model": slug,
            "pair_id": inc["pair_id"],
            "member": inc["member"],
            "incident_id": inc["meta"]["incident_id"],
            "rep": rep,
            "symptom": inc["meta"]["alert_name"],
            "true_label": inc["truth"]["root_cause_label"],
        }
        try:
            text, latency, payload = call_model(
                slug, build_prompt(inc), args.temperature, system=system
            )
        except Exception as exc:  # noqa: BLE001
            return {**base, "error": f"{type(exc).__name__}: {str(exc)[:150]}"}

        digest = hashlib.md5(
            f"{slug}{inc['meta']['incident_id']}{rep}{time.time()}".encode()
        ).hexdigest()[:10]
        (TRANSCRIPTS / f"{inc['meta']['incident_id']}_{alias}_r{rep}_{digest}.json").write_text(
            json.dumps({"system": system, "user": build_prompt(inc), "response": payload}, indent=2)
        )
        parsed = extract_json(text)
        if parsed is None:
            return {**base, "transcript": digest, "error": "UNPARSEABLE_JSON"}

        pred = str(parsed.get("root_cause_label", "")).strip()
        try:
            conf = float(parsed.get("confidence_score", 0) or 0)
        except (TypeError, ValueError):
            conf = 0.0
        cited = parsed.get("evidence_cited") or []
        if not isinstance(cited, list):
            cited = [str(cited)]
        cited = [str(c) for c in cited]
        prec, rec = score_spans(cited, inc)
        return {
            **base,
            "predicted_label": pred,
            "correct": int(pred.lower() == base["true_label"].lower()),
            "confidence": conf,
            "span_precision": round(prec, 3),
            "span_recall": round(rec, 3),
            "n_cited": len(cited),
            "abstained": int(pred.lower() in ("unknown", "", "none")),
            "latency_sec": round(latency, 2),
            "transcript": digest,
            "error": "",
        }

    from concurrent.futures import ThreadPoolExecutor

    rows, done = [], 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for row in pool.map(run, jobs):
            rows.append(row)
            done += 1
            if row.get("error"):
                print(
                    f"[{done}/{total}] {row['incident_id']:34} !! {row['error'][:50]}", flush=True
                )
            else:
                mark = "ok" if row["correct"] else "  "
                print(
                    f"[{done}/{total}] {row['model'].split('/')[-1][:22]:22} "
                    f"{row['incident_id']:32} {mark} pred={row['predicted_label'][:26]:28} "
                    f"conf={row['confidence']:.2f} sp={row['span_precision']:.2f}",
                    flush=True,
                )

    with open(args.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})
    print(f"\nwrote {args.out} ({len(rows)} rows)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

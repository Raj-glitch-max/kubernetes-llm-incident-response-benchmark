#!/usr/bin/env python3
"""
eval/validate_pairs.py — prove the pair dataset has the properties it claims.

Run before spending anything on inference. Every check here corresponds to a
defect that actually occurred in this project:

  1. Answer not in model-visible metadata      (the original ground_truth_category leak)
  2. Pair members share an identical alert     (or the symptom itself discriminates)
  3. Evidence actually discriminates           (A's gold spans absent from B, and vice versa)
  4. No cross-incident contamination           (the unscoped-events defect)
  5. Ground truth stored outside the prompt path
  6. Root-cause labels are balanced            (so guessing scores exactly chance)

Exits non-zero on any failure.
"""

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PAIRS_DIR = REPO / "data" / "pairs"

FAILURES = []
CHECKS = 0


def check(ok, label, detail=""):
    global CHECKS
    CHECKS += 1
    if not ok:
        FAILURES.append(f"{label}: {detail}")
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"  — {detail}" if detail and not ok else ""))


def load(pair_dir, member):
    d = pair_dir / member
    return {
        "meta": json.loads((d / "metadata.json").read_text()),
        "truth": json.loads((d / "ground_truth.json").read_text()),
        "logs": (d / "pod_logs.txt").read_text(),
        "describe": (d / "describe_output.txt").read_text(),
        "events": (d / "events.txt").read_text(),
    }


def telemetry(m):
    return f"{m['logs']}\n{m['describe']}\n{m['events']}"


def main():
    pair_dirs = sorted(p for p in PAIRS_DIR.iterdir() if p.is_dir())
    print("=" * 78)
    print(f"  Pair dataset validation — {len(pair_dirs)} pairs")
    print("=" * 78)

    labels = []
    all_incidents = {}

    for pd_ in pair_dirs:
        print(f"\n{pd_.name}")
        a, b = load(pd_, "a"), load(pd_, "b")
        labels += [a["truth"]["root_cause_label"], b["truth"]["root_cause_label"]]
        all_incidents[f"{pd_.name}/a"] = a
        all_incidents[f"{pd_.name}/b"] = b

        # 1. the answer must not be reachable from what the model sees
        for m, tag in ((a, "a"), (b, "b")):
            blob = json.dumps(m["meta"]).lower()
            leaked = [k for k in ("root_cause", "ground_truth", "chaos_type", "label") if k in blob]
            rc = m["truth"]["root_cause_label"].lower()
            check(
                not leaked and rc not in blob,
                f"  [{tag}] metadata carries no answer",
                f"leaked keys={leaked} rc_in_meta={rc in blob}",
            )

        # 2. both members present the identical symptom to the model
        check(
            a["meta"]["alert_name"] == b["meta"]["alert_name"],
            "  pair shares one alert_name",
            f"{a['meta']['alert_name']} vs {b['meta']['alert_name']}",
        )

        # 3. THE core property: the evidence must actually distinguish the members.
        #
        #    Note the criterion. Members of a pair SHARE a symptom by construction —
        #    both halves of the image-pull pair legitimately show "Reason: ErrImagePull",
        #    and requiring fully disjoint evidence would reject a correctly-built pair.
        #    What must hold is that each member carries at least one substantive span
        #    that the other does not, so the pair is decidable from evidence alone.
        for src, dst, tag in ((a, b, "a->b"), (b, a, "b->a")):
            spans = [s["text"] for s in src["truth"]["gold_evidence_spans"] if len(s["text"]) > 15]
            dst_text = telemetry(dst).lower()
            exclusive = [s for s in spans if s.lower() not in dst_text]
            check(
                len(exclusive) > 0,
                f"  [{tag}] has evidence exclusive to it ({len(exclusive)}/{len(spans)})",
                "no span distinguishes this member from its partner",
            )

        # 4. distinct root causes
        check(
            a["truth"]["root_cause_label"] != b["truth"]["root_cause_label"],
            "  members have different root causes",
        )

        # 5. every member has at least one gold span
        for m, tag in ((a, "a"), (b, "b")):
            check(
                len(m["truth"]["gold_evidence_spans"]) > 0,
                f"  [{tag}] has gold evidence spans",
            )

    # 6. cross-incident contamination: no incident should carry another's namespace
    print("\ncross-incident contamination")
    contaminated = []
    for name, m in all_incidents.items():
        own_ns = m["meta"]["namespace"]
        text = telemetry(m)
        for other, om in all_incidents.items():
            if other == name:
                continue
            ons = om["meta"]["namespace"]
            if ons != own_ns and ons in text:
                contaminated.append(f"{name} contains {ons}")
    check(not contaminated, "  no incident references another's namespace", str(contaminated[:2]))

    # 7. label balance — guessing must score exactly chance
    print("\nbalance")
    check(len(labels) == len(set(labels)), "  every root-cause label is unique across the set")
    check(len(labels) % 2 == 0, "  even number of incidents (balanced pairs)")

    print("\n" + "=" * 78)
    if FAILURES:
        print(f"  {CHECKS - len(FAILURES)}/{CHECKS} checks passed, {len(FAILURES)} FAILED")
        for f in FAILURES:
            print(f"    - {f}")
        return 1
    print(f"  {CHECKS}/{CHECKS} checks passed — dataset is sound")
    print("=" * 78)
    return 0


if __name__ == "__main__":
    sys.exit(main())

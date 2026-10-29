#!/usr/bin/env python3
"""
eval/rescore.py — Retroactive metric rescorer.

For rows in incidents.csv that are missing log_faithfulness, cmd_executability,
or confidence_score, this script recomputes them from:
  - The evidence_cited field reconstructed from the root_cause_description
    (best effort) OR from re-parsing the raw log files on disk

Since old rows do NOT have evidence_cited stored in the CSV, we cannot
retroactively compute log_faithfulness for them without re-calling the LLM.

Instead, this script:
1. For rows with EMPTY log_faithfulness → calls score_log_faithfulness using
   the root_cause_description as a proxy evidence list (each sentence
   is treated as a claim and checked against raw logs)
2. For rows with EMPTY cmd_executability → re-extracts kubectl-looking commands
   from root_cause_description and dry-runs them
3. Rewrites the CSV with all columns filled

This is a CONSERVATIVE estimate — the real faithfulness scores will be
computed on new runs where evidence_cited is stored properly.
"""

import csv
import json
import re
import subprocess
from pathlib import Path

from eval.run_benchmark import score_command_executability, score_log_faithfulness

CSV_PATH = Path("results/main_results.csv")
LOGS_ROOT = Path("data/incidents")

FIELDNAMES = [
    "incident_id",
    "model",
    "latency_sec",
    "rca_accuracy",
    "hallucination_penalty",
    "log_faithfulness",
    "cmd_executability",
    "remediation_safe",
    "confidence_score",
    "root_cause_description",
]


def load_raw_logs(incident_id: str) -> dict:
    """Load all raw text files for an incident into a dict."""
    inc_dir = LOGS_ROOT / incident_id
    result = {}
    for fname in ("pod_logs.txt", "describe_output.txt", "events.txt"):
        p = inc_dir / fname
        if p.exists():
            result[fname] = p.read_text()
    return result


def extract_sentence_claims(text: str) -> list[str]:
    """
    Split root_cause_description into sentence-level claims to use
    as a proxy for evidence_cited in old rows.
    """
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    # Filter to substantive sentences (>30 chars, not generic)
    return [s for s in sentences if len(s) > 30]


def extract_kubectl_commands(text: str) -> list[str]:
    """Pull any kubectl-looking strings from freeform text."""
    return re.findall(r"kubectl\s+\S+[^\n,;]*", text)


def rescore_row(row: dict) -> dict:
    """Fill in missing metric columns for a single CSV row."""
    updated = dict(row)
    inc_id = row["incident_id"]
    raw_logs = load_raw_logs(inc_id)

    # ── log_faithfulness ────────────────────────────────────────────────────
    if not row.get("log_faithfulness") and raw_logs:
        claims = extract_sentence_claims(row.get("root_cause_description", ""))
        if claims:
            faith = score_log_faithfulness(claims, raw_logs)
        else:
            faith = 0.0
        updated["log_faithfulness"] = round(faith, 3)

    # ── cmd_executability ───────────────────────────────────────────────────
    if not row.get("cmd_executability"):
        cmds = extract_kubectl_commands(row.get("root_cause_description", ""))
        if cmds:
            exec_score = score_command_executability(cmds)
        else:
            exec_score = 0.0
        updated["cmd_executability"] = round(exec_score, 3)

    # ── confidence_score — we have no record of the original value ──────────
    # Leave blank; new runs will populate it.

    return updated


if __name__ == "__main__":
    import argparse
    import sys

    # This script used to overwrite results/main_results.csv in place on a bare
    # `python eval/rescore.py`, with FIELDNAMES silently dropping every column not
    # in its own list — chaos_type, regime, p1_flag and true_severity all vanished,
    # and the paper's input file was replaced by a different schema. Running the
    # script is now explicit, non-destructive by default, and refuses to drop
    # columns it does not understand.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", default=None, help="output path (default: alongside the input, .rescored.csv)"
    )
    parser.add_argument(
        "--in-place",
        action="store_true",
        help="overwrite results/main_results.csv — destructive, opt-in",
    )
    args = parser.parse_args()

    rows = list(csv.DictReader(CSV_PATH.open()))
    if not rows:
        print(f"❌ {CSV_PATH} is empty")
        sys.exit(1)

    present = list(rows[0].keys())
    dropped = [c for c in present if c not in FIELDNAMES]
    if dropped:
        print(f"❌ Refusing to run: {CSV_PATH} has columns this script would discard:")
        print(f"   {', '.join(dropped)}")
        print("   FIELDNAMES in this script predates those columns. Add them there, or")
        print("   rescore a copy. Not silently dropping paper inputs.")
        sys.exit(1)

    rescored = []
    n_updated = 0
    for row in rows:
        if not row.get("log_faithfulness") or not row.get("cmd_executability"):
            rescored.append(rescore_row(row))
            n_updated += 1
        else:
            rescored.append(row)

    out = (
        CSV_PATH
        if args.in_place
        else Path(args.out or str(CSV_PATH).replace(".csv", ".rescored.csv"))
    )
    with open(out, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rescored)

    print(f"✅ Rescored {n_updated} rows out of {len(rows)} total")
    print(f"   Written to: {out}")
    if not args.in_place:
        print(f"   ({CSV_PATH} untouched — pass --in-place to overwrite it)")

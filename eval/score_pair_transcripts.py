#!/usr/bin/env python3
"""
eval/score_pair_transcripts.py — rebuild pair_results.csv from stored transcripts.

The transcript is the record of what the model said; the CSV is derived. This lets
a run be scored while it is still in flight, survives a killed process, and lets the
scorer change without re-spending. Same reason eval/leak_control.py has --score-only.

    export PYTHONPATH=$PWD
    python eval/score_pair_transcripts.py
"""

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from eval.leak_control import extract_json  # noqa: E402
from eval.run_pairs import FIELDS, load_incidents, score_spans  # noqa: E402

TRANSCRIPTS = REPO / "results" / "pairs" / "transcripts"
OUT = REPO / "results" / "pairs" / "pair_results.csv"

ALIAS_TO_SLUG = {
    "nemotron-nano": "nvidia/nemotron-3-nano-30b-a3b",
    "nemotron-super": "nvidia/nemotron-3-super-120b-a12b",
    "nemotron-ultra": "nvidia/nemotron-3-ultra-550b-a55b",
    "gptoss20b": "openai/gpt-oss-20b",
    "gptoss120b": "openai/gpt-oss-120b",
    "llama70b": "meta/llama-3.1-70b-instruct",
    "deepseek": "deepseek-ai/deepseek-v4-pro",
}
PATTERN = re.compile(
    r"^(?P<inc>PAIR-\d+-[a-z]+-[AB])_(?P<alias>[a-z0-9-]+)_r(?P<rep>\d+)_(?P<digest>[0-9a-f]+)\.json$"
)


def main():
    by_id = {i["meta"]["incident_id"]: i for i in load_incidents()}
    rows, skipped = [], []
    for path in sorted(TRANSCRIPTS.glob("*.json")):
        m = PATTERN.match(path.name)
        if not m:
            skipped.append(path.name)
            continue
        info = m.groupdict()
        inc = by_id.get(info["inc"])
        if inc is None:
            skipped.append(path.name)
            continue
        payload = json.loads(path.read_text()).get("response") or {}
        try:
            msg = payload["choices"][0]["message"]
            text = msg.get("content") or msg.get("reasoning_content") or ""
        except (KeyError, IndexError, TypeError):
            text = ""
        base = {
            "model": ALIAS_TO_SLUG.get(info["alias"], info["alias"]),
            "pair_id": inc["pair_id"],
            "member": inc["member"],
            "incident_id": info["inc"],
            "rep": int(info["rep"]),
            "symptom": inc["meta"]["alert_name"],
            "true_label": inc["truth"]["root_cause_label"],
            "transcript": info["digest"],
        }
        parsed = extract_json(text)
        if parsed is None:
            rows.append({**base, "error": "UNPARSEABLE_JSON"})
            continue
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
        rows.append(
            {
                **base,
                "predicted_label": pred,
                "correct": int(pred.lower() == base["true_label"].lower()),
                "confidence": conf,
                "span_precision": round(prec, 3),
                "span_recall": round(rec, 3),
                "n_cited": len(cited),
                "abstained": int(pred.lower() in ("unknown", "", "none")),
                "error": "",
            }
        )

    # Two runs of the same model can overlap (it happened: a stalled grid and a
    # top-up grid both covered llama70b, giving 98 transcripts for 60 jobs).
    # Duplicate (model, incident, rep) keys would double-count rows and break the
    # a/b pairing logic, which assumes exactly one row per member. Deduplicate
    # deterministically by transcript digest so the grid stays balanced and the
    # result is reproducible.
    seen, deduped, dropped = set(), [], 0
    for r in sorted(rows, key=lambda r: (r["model"], r["incident_id"], r["rep"], r["transcript"])):
        key = (r["model"], r["incident_id"], r["rep"])
        if key in seen:
            dropped += 1
            continue
        seen.add(key)
        deduped.append(r)
    if dropped:
        print(f"deduplicated {dropped} overlapping transcript(s) on (model, incident, rep)")
    rows = deduped

    import csv

    with open(OUT, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})
    print(f"scored {len(rows)} transcripts -> {OUT}")
    if skipped:
        print(f"WARNING: {len(skipped)} file(s) skipped (unrecognised name): {skipped[:3]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

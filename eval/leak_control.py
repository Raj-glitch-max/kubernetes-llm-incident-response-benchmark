#!/usr/bin/env python3
"""
eval/leak_control.py — 2x2 control for ground-truth label leakage.

WHY THIS EXISTS
---------------
`ai/llm_engine.py` puts the ground-truth answer into every prompt twice:

    alert_name    = metadata["ground_truth_category"]
    chaos_metadata = {..., "ground_truth_category": "PodCrashLooping"}

and `eval.run_benchmark.score_rca_accuracy` scores the model's `category_label`
by exact match against that same string. So `rca_accuracy` as measured by the
legacy pipeline cannot distinguish "the model diagnosed the incident" from
"the model copied a field out of its own input".

`eval/ablation.py::LABEL_LEAK_FIELDS` already names these fields, but strips
them only in Condition D-strict — never in Conditions A/B/C, and never in any
of the 95 runs in results/main_results.csv.

THE DESIGN
----------
Two independent switches, so the leak can be separated from the evidence:

                        evidence present    evidence blanked
    label leaked          A_leaked            D_leaked       <- legacy pipeline
    label removed         A_deleaked          D_deleaked

    leak_effect = Acc(A_leaked)   - Acc(A_deleaked)   evidence held constant
    true_ecs    = Acc(A_deleaked) - Acc(D_deleaked)   evidence effect, no leak
    repo_ecs    = Acc(A_leaked)   - Acc(D_leaked)     the ECS the paper reports

If repo_ecs is ~0 while leak_effect is large, the "Evidence Invariance" result
is measuring the leak, not model behaviour.

A_leaked reproduces the legacy prompt byte-for-byte, so it doubles as a
reproduction check against results/main_results.csv.

Unlike the legacy runner this script (a) persists every raw API response,
(b) records rows for failed/unparseable calls instead of exiting, and
(c) runs N repetitions per cell so variance is visible.

USAGE
    export PYTHONPATH=$PWD
    python eval/leak_control.py --plan-only                     # cost, spend nothing
    python eval/leak_control.py --models nvidia-llama \
        --incidents INC-002 INC-013 INC-009 --reps 5
"""

import argparse
import csv
import hashlib
import json
import os
import random
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(REPO / ".env", override=True)

import httpx  # noqa: E402

from eval.run_benchmark import (  # noqa: E402
    classify_regime,
    rule_based_faithfulness,
    score_hallucination,
    score_rca_accuracy,
)

OUT_DIR = REPO / "results" / "leak_control"
TRANSCRIPTS = OUT_DIR / "transcripts"
SYSTEM_PROMPT = (REPO / "ai" / "prompts" / "system_prompt.txt").read_text()
ENDPOINT = "https://integrate.api.nvidia.com/v1/chat/completions"

# Probed against a realistic RCA prompt on 2026-08-02 (mean latency in comments).
# A model listed as an available "Free Endpoint" in the NIM catalogue is NOT
# necessarily servable — verify before building a grid on one.
#
# Distinguish two different failures, because they need opposite handling:
#   TRANSIENT (retry works): HTTP 503 "ResourceExhausted" = backend at capacity.
#     nvidia/nemotron-3-super-120b-a12b returned 503 once, then 200 in 0.7s on
#     the next attempt. Retryable — do not blacklist on a single 503.
#   PERMANENT (no retry helps):
#     mistralai/mistral-7b-instruct-v0.3 HTTP 404     (21 rows of main_results.csv)
#     z-ai/glm4.7                        HTTP 410     (7 rows)
#     qwen/qwen3-next-80b-a3b-instruct   HTTP 410
#     moonshotai/kimi-k2.6               HTTP 404
#     google/gemma-4-31b-it              hangs
#     meta/llama-3.3-70b-instruct        503, then hung twice at 180s across
#       5 backoff attempts — not serving (16 rows of main_results.csv)
#     meta/llama-3.1-8b-instruct         200 but omits category_label (schema floor)
ALIASES = {
    # Nemotron 3 scaling ladder — same family/architecture/recipe, ~18x span.
    # Lets scale be varied with pretraining corpus held constant.
    "nemotron-nano": "nvidia/nemotron-3-nano-30b-a3b",  # 30B/3B    2.2s
    "nemotron-super": "nvidia/nemotron-3-super-120b-a12b",  # 120B/12B  1.4s
    "nemotron-ultra": "nvidia/nemotron-3-ultra-550b-a55b",  # 550B/55B 11.8s
    # gpt-oss ladder — independent cross-check of the scaling result.
    "gptoss20b": "openai/gpt-oss-20b",  # 20B       1.3s
    "gptoss120b": "openai/gpt-oss-120b",  # 120B      8.9s
    # Family diversity, for any claim about parametric priors.
    "llama70b": "meta/llama-3.1-70b-instruct",  # 70B       4.2s
    "deepseek": "deepseek-ai/deepseek-v4-pro",  # MoE       6.5s
    "glm52": "z-ai/glm-5.2",  # optional  26.2s
    "minimax": "minimaxai/minimax-m3",  # optional  39.4s
    # Back-compat with the 2026-07 control run.
    "nvidia-llama": "meta/llama-3.1-70b-instruct",
    "nvidia-gptoss20b": "openai/gpt-oss-20b",
    "nvidia-nemotron": "nvidia/nemotron-3-nano-30b-a3b",
}

# Same set eval/ablation.py declares. Removed together with alert_name.
LABEL_LEAK_FIELDS = {"chaos_type", "ground_truth_category", "chaos_scenario", "root_cause_category"}

# Each model gets its own credential, so each has its own rate-limit bucket. Running a
# multi-model grid on one shared key is what produced sustained 429s previously; with
# per-model keys the concurrency limit is per-model rather than global.
MODEL_KEY_ENV = {
    "nvidia/nemotron-3-nano-30b-a3b": "NVIDIA_KEY_NEMOTRON_NANO",
    "nvidia/nemotron-3-super-120b-a12b": "NVIDIA_KEY_NEMOTRON_SUPER",
    "nvidia/nemotron-3-ultra-550b-a55b": "NVIDIA_KEY_NEMOTRON_ULTRA",
    "openai/gpt-oss-20b": "NVIDIA_KEY_GPTOSS20B",
    "openai/gpt-oss-120b": "NVIDIA_KEY_GPTOSS120B",
    "deepseek-ai/deepseek-v4-pro": "NVIDIA_KEY_DEEPSEEK",
    "meta/llama-3.3-70b-instruct": "NVIDIA_KEY_LLAMA33",
}


def key_for_model(slug: str) -> str:
    """Model-specific key when one exists, else the shared default."""
    env = MODEL_KEY_ENV.get(slug)
    return (os.getenv(env) if env else None) or os.getenv("NVIDIA_API_KEY")


CONDITIONS = [
    ("A_leaked", True, True),
    ("A_deleaked", True, False),
    ("D_leaked", False, True),
    ("D_deleaked", False, False),
]

FIELDS = [
    "model",
    "incident_id",
    "condition",
    "rep",
    "ground_truth",
    "predicted",
    "rca_accuracy",
    "confidence",
    "hallucination",
    "faithfulness",
    "regime",
    "latency_sec",
    "transcript",
    "error",
]


def load_incident(incident_id: str) -> dict:
    path = REPO / "data" / "incidents" / incident_id
    if path.exists():
        return {
            "pod_logs": (path / "pod_logs.txt").read_text(),
            "describe_output": (path / "describe_output.txt").read_text(),
            "events": (path / "events.txt").read_text(),
            "metadata": json.loads((path / "metadata.json").read_text()),
        }
    raise FileNotFoundError(f"{incident_id} not found under data/incidents")


def build_user_content(raw: dict, evidence: bool, leaked: bool) -> str:
    """Mirrors ai/llm_engine.py's payload exactly, with the two switches applied."""
    meta = dict(raw["metadata"])
    if leaked:
        alert = meta.get("ground_truth_category", "UnknownAlert")
    else:
        alert = "IncidentAlert"
        for field in LABEL_LEAK_FIELDS:
            meta.pop(field, None)
    return json.dumps(
        {
            "alert_name": alert,
            "pod_logs": raw["pod_logs"] if evidence else "",
            "describe_output": raw["describe_output"] if evidence else "",
            "events": raw["events"] if evidence else "",
            "chaos_metadata": meta,
        }
    )


def call_model(
    slug: str,
    user_content: str,
    temperature: float,
    max_tokens: int = 3072,
    retries: int = 5,
    system: str = None,
):
    """One completion. gpt-oss and glm return the visible answer in
    reasoning_content when content is empty, so fall back to it.

    NIM enforces a burst limit and returns 429 without a Retry-After header. A
    short fixed backoff is not enough — a rate-limited worker that retries after
    3s simply re-enters the same limit, and a whole cell can be lost as errors.
    Back off exponentially with jitter, honouring Retry-After when present.
    """
    key = key_for_model(slug)
    if not key:
        raise RuntimeError(f"no API key configured for {slug}")
    body = {
        "model": slug,
        "messages": [
            # Callers with their own schema pass `system`; defaulting to the legacy
            # prompt silently sent the wrong output schema and produced empty labels.
            {"role": "system", "content": system or SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        "temperature": temperature,
        "top_p": 0.9,
        "max_tokens": max_tokens,
    }
    last = None
    for attempt in range(retries + 1):
        started = time.time()
        wait = None
        try:
            resp = httpx.post(
                ENDPOINT,
                json=body,
                timeout=300,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            )
            if resp.status_code == 200:
                payload = resp.json()
                msg = payload["choices"][0]["message"]
                text = msg.get("content") or msg.get("reasoning_content") or ""
                return text, time.time() - started, payload
            last = RuntimeError(f"HTTP {resp.status_code}: {resp.text[:160]}")
            if resp.status_code in (400, 404, 410):  # not transient
                raise last
            if resp.status_code == 429:
                header = resp.headers.get("retry-after")
                wait = float(header) if header and header.isdigit() else 15 * (2**attempt)
        except Exception as exc:  # noqa: BLE001
            last = exc
        if attempt < retries:
            time.sleep((wait if wait is not None else 3 * (attempt + 1)) + random.uniform(0, 3))
    raise last


def extract_json(text: str):
    """Extract a JSON object from model output, ignoring surrounding prose or
    stray `{...}` blocks inside reasoning traces."""
    if not text:
        return None
    stripped = text.strip()
    try:
        obj = json.loads(stripped)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass

    decoder = json.JSONDecoder()
    candidates = []
    idx = 0
    while idx < len(stripped):
        pos = stripped.find("{", idx)
        if pos == -1:
            break
        try:
            obj, end = decoder.raw_decode(stripped, pos)
            if isinstance(obj, dict):
                candidates.append(obj)
            idx = end
        except json.JSONDecodeError:
            idx = pos + 1

    if not candidates:
        return None

    schema_keys = {
        "category_label",
        "root_cause_label",
        "root_cause_description",
        "confidence_score",
    }
    for obj in reversed(candidates):
        if schema_keys & set(obj.keys()):
            return obj
    return candidates[-1]


def score_text(text, raw, base, latency=None, digest=""):
    """Score one model response. Split out from score_one so stored transcripts
    can be re-scored offline (--score-only) without spending an API call — the
    transcript, not the CSV, is the record of what the model said."""
    parsed = extract_json(text)
    if parsed is None:
        return {**base, "transcript": digest, "error": "UNPARSEABLE_JSON"}

    label = str(parsed.get("category_label", ""))
    try:
        confidence = float(parsed.get("confidence_score", 0) or 0)
    except (TypeError, ValueError):
        confidence = 0.0
    evidence = parsed.get("evidence_cited") or []
    if not isinstance(evidence, list):
        evidence = [str(evidence)]
    description = str(parsed.get("root_cause_description", ""))

    accuracy = 1 if score_rca_accuracy(label, base["ground_truth"]) else 0
    faith = rule_based_faithfulness(
        description,
        raw["pod_logs"],
        raw["describe_output"],
        raw["events"],
        evidence_cited=evidence,
    )
    return {
        **base,
        "predicted": label,
        "rca_accuracy": accuracy,
        "confidence": confidence,
        "hallucination": score_hallucination(
            evidence,
            {
                "pod_logs": raw["pod_logs"],
                "describe_output": raw["describe_output"],
                "events": raw["events"],
            },
        ),
        "faithfulness": faith,
        "regime": classify_regime(accuracy, faith),
        "latency_sec": round(latency, 2) if latency is not None else "",
        "transcript": digest,
        "error": "",
    }


def rescore_directory(directory: Path):
    """Rebuild result rows from previously stored transcripts. No API calls."""
    import re as _re

    pattern = _re.compile(
        r"^(?P<inc>INC-\d+)_(?P<alias>.+?)_(?P<cond>A_leaked|A_deleaked|D_leaked|D_deleaked)"
        r"_r(?P<rep>\d+)_(?P<digest>[0-9a-f]+)\.json$"
    )
    cache, rows, skipped = {}, [], []
    for path in sorted(directory.glob("*.json")):
        match = pattern.match(path.name)
        if not match:
            # Never drop silently. A scorer that quietly ignores inputs it does
            # not recognise is how a run's denominator goes wrong unnoticed.
            skipped.append(path.name)
            continue
        info = match.groupdict()
        if info["inc"] not in cache:
            cache[info["inc"]] = load_incident(info["inc"])
        raw = cache[info["inc"]]
        stored = json.loads(path.read_text())
        payload = stored.get("response") or {}
        try:
            msg = payload["choices"][0]["message"]
            text = msg.get("content") or msg.get("reasoning_content") or ""
        except (KeyError, IndexError, TypeError):
            text = ""
        base = dict(
            model=ALIASES.get(info["alias"], info["alias"]),
            incident_id=info["inc"],
            condition=info["cond"],
            rep=int(info["rep"]),
            ground_truth=raw["metadata"].get("ground_truth_category", ""),
        )
        rows.append(score_text(text, raw, base, digest=info["digest"]))

    if skipped:
        print(
            f"WARNING: {len(skipped)} file(s) in {directory} did not match the "
            f"expected <INC>_<alias>_<condition>_r<rep>_<digest>.json name and were "
            f"NOT scored: {', '.join(skipped[:5])}"
            + (f" (+{len(skipped) - 5} more)" if len(skipped) > 5 else "")
        )
    return rows


def score_one(job, temperature):
    alias, slug, incident_id, raw, cond_name, user_content, rep = job
    ground_truth = raw["metadata"].get("ground_truth_category", "")
    base = dict(
        model=slug, incident_id=incident_id, condition=cond_name, rep=rep, ground_truth=ground_truth
    )
    try:
        text, latency, payload = call_model(slug, user_content, temperature)
    except Exception as exc:  # noqa: BLE001
        return {**base, "error": f"{type(exc).__name__}: {str(exc)[:180]}"}

    digest = hashlib.md5(f"{slug}{incident_id}{cond_name}{rep}{time.time()}".encode()).hexdigest()[
        :10
    ]
    (TRANSCRIPTS / f"{incident_id}_{alias}_{cond_name}_r{rep}_{digest}.json").write_text(
        json.dumps(
            {"system": SYSTEM_PROMPT, "request_user_content": user_content, "response": payload},
            indent=2,
        )
    )

    return score_text(text, raw, base, latency=latency, digest=digest)


def summarise(rows):
    import pandas as pd

    frame = pd.DataFrame(rows)
    good = frame[frame["error"] == ""]
    print(f"\n{len(frame)} calls, {len(good)} scored, {len(frame) - len(good)} failed")
    if len(frame) != len(good):
        print(frame[frame["error"] != ""]["error"].value_counts().to_string())
    if good.empty:
        return

    order = [c for c, _, _ in CONDITIONS]
    present = [c for c in order if c in set(good["condition"])]

    print("\n=== accuracy by incident x condition (pooled over models) ===")
    print(
        good.pivot_table(
            index=["incident_id", "ground_truth"],
            columns="condition",
            values="rca_accuracy",
            aggfunc="mean",
        )
        .reindex(columns=present)
        .to_string(float_format=lambda v: f"{v:.2f}")
    )

    print("\n=== accuracy by model x condition ===")
    print(
        good.pivot_table(index="model", columns="condition", values="rca_accuracy", aggfunc="mean")
        .reindex(columns=present)
        .to_string(float_format=lambda v: f"{v:.2f}")
    )

    def mean_acc(incident, condition):
        sel = good[(good["incident_id"] == incident) & (good["condition"] == condition)]
        return sel["rca_accuracy"].mean() if len(sel) else float("nan")

    print("\n=== causal decomposition ===")
    print(f"{'incident':10} {'leak effect':>13} {'true ECS':>10} {'repo ECS':>10}")
    print(f"{'':10} {'A_lk-A_dlk':>13} {'A_dlk-D_dlk':>10} {'A_lk-D_lk':>10}")
    for incident in sorted(good["incident_id"].unique()):
        print(
            f"{incident:10} "
            f"{mean_acc(incident, 'A_leaked') - mean_acc(incident, 'A_deleaked'):+13.2f} "
            f"{mean_acc(incident, 'A_deleaked') - mean_acc(incident, 'D_deleaked'):+10.2f} "
            f"{mean_acc(incident, 'A_leaked') - mean_acc(incident, 'D_leaked'):+10.2f}"
        )

    print("\n=== confidence / faithfulness by condition ===")
    print(
        good.groupby("condition")[["confidence", "faithfulness", "hallucination"]]
        .mean()
        .reindex(present)
        .to_string(float_format=lambda v: f"{v:.2f}")
    )

    print("\n=== predicted labels by incident x condition ===")
    for incident in sorted(good["incident_id"].unique()):
        for condition in present:
            sel = good[(good["incident_id"] == incident) & (good["condition"] == condition)]
            if len(sel):
                counts = sel["predicted"].value_counts().to_dict()
                print(f"  {incident} {condition:11} {counts}")

    print("\n=== run-to-run stability ===")
    cells = good.groupby(["model", "incident_id", "condition"])
    print(
        f"  cells where the reps disagree on accuracy: "
        f"{(cells['rca_accuracy'].nunique() > 1).sum()} / {cells.ngroups}"
    )
    print(
        f"  cells where the reps disagree on regime  : "
        f"{(cells['regime'].nunique() > 1).sum()} / {cells.ngroups}"
    )


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--models", nargs="+", default=["nvidia-llama"])
    parser.add_argument("--incidents", nargs="+", default=["INC-002", "INC-013", "INC-009"])
    parser.add_argument("--reps", type=int, default=5)
    parser.add_argument(
        "--temperature",
        type=float,
        default=0.6,
        help="matches the NIM temperature used for the legacy runs",
    )
    parser.add_argument("--conditions", nargs="+", default=[c for c, _, _ in CONDITIONS])
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--out", default=str(OUT_DIR / "leak_control_results.csv"))
    parser.add_argument(
        "--plan-only",
        action="store_true",
        help="print the call count and exit without spending anything",
    )
    parser.add_argument(
        "--score-only",
        metavar="DIR",
        nargs="+",
        default=None,
        help="re-score stored transcripts in one or more DIRs instead of calling "
        "the API (no spend). Pass several directories to pool runs without "
        "duplicating the transcript files.",
    )
    args = parser.parse_args()

    if args.score_only:
        rows = []
        for directory in args.score_only:
            rows.extend(rescore_directory(Path(directory)))
        if not rows:
            print(f"no transcripts matched in {directory}")
            return
        with open(args.out, "w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS, extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow({k: row.get(k, "") for k in FIELDS})
        print(f"re-scored {len(rows)} transcripts from {directory} -> {args.out}")
        summarise(rows)
        return

    conditions = [c for c in CONDITIONS if c[0] in args.conditions]
    total = len(args.models) * len(args.incidents) * len(conditions) * args.reps
    print(
        f"PLAN: {len(args.models)} models x {len(args.incidents)} incidents x "
        f"{len(conditions)} conditions x {args.reps} reps = {total} API calls "
        f"(temperature={args.temperature})"
    )
    if args.plan_only:
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    TRANSCRIPTS.mkdir(parents=True, exist_ok=True)

    jobs = []
    for alias in args.models:
        slug = ALIASES.get(alias, alias)
        for incident_id in args.incidents:
            raw = load_incident(incident_id)
            for cond_name, evidence, leaked in conditions:
                user_content = build_user_content(raw, evidence, leaked)
                for rep in range(args.reps):
                    jobs.append((alias, slug, incident_id, raw, cond_name, user_content, rep))

    from concurrent.futures import ThreadPoolExecutor

    rows, done = [], 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for row in pool.map(lambda j: score_one(j, args.temperature), jobs):
            rows.append(row)
            done += 1
            if row.get("error"):
                print(
                    f"[{done}/{len(jobs)}] {row['model']:32} {row['incident_id']} "
                    f"{row['condition']:11} r{row['rep']}: !! {row['error'][:60]}",
                    flush=True,
                )
            else:
                print(
                    f"[{done}/{len(jobs)}] {row['model']:32} {row['incident_id']} "
                    f"{row['condition']:11} r{row['rep']}: "
                    f"pred={str(row['predicted'])[:20]:22} acc={row['rca_accuracy']} "
                    f"conf={row['confidence']:.2f} faith={row['faithfulness']}",
                    flush=True,
                )

    with open(args.out, "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in FIELDS})
    print(f"\nwrote {args.out} ({len(rows)} rows); transcripts in {TRANSCRIPTS}")
    summarise(rows)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
eval/novel_category_experiment.py — Novel Category Boundary Condition Proof

Proves: ECS > 0 for novel categories (model MUST read logs when no prior exists)

Usage:
  python3 eval/novel_category_experiment.py --dry-run
  python3 eval/novel_category_experiment.py --all
  python3 eval/novel_category_experiment.py --model gptoss20b
"""

import argparse
import csv
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv

load_dotenv(override=True)

OUT_CSV = Path("results/novel_category_results.csv")

FIELDS = [
    "incident_id",
    "chaos_type",
    "ground_truth",
    "model",
    "condition",
    "rca_accuracy",
    "log_faithfulness",
    "confidence_score",
    "fell_for_distractor",
    "root_cause_snippet",
    "evidence_cited_snippet",
]

# ─── MODEL DEFINITIONS ───────────────────────────────────────────────────────

NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"

MODELS = {
    "gptoss20b": {
        "slug": "openai/gpt-oss-20b",
        "api_key_env": "NVIDIA_API_KEY",
        "display": "GPT-OSS-20B",
    },
    "nemotron30b": {
        "slug": "nvidia/nemotron-3-nano-30b-a3b",
        "api_key_env": "NVIDIA_API_KEY_ALT",
        "display": "Nemotron-3-Nano-30B",
    },
    "llama70b": {
        "slug": "meta/llama-3.1-70b-instruct",
        "api_key_env": "NVIDIA_API_KEY",
        "display": "Llama-3.1-70B",
    },
    "mistral7b": {
        "slug": "mistralai/mistral-7b-instruct-v0.3",
        "api_key_env": "NVIDIA_API_KEY",
        "display": "Mistral-7B",
    },
}

# ─── NOVEL INCIDENT DEFINITIONS ──────────────────────────────────────────────

NOVEL_INCIDENTS = [
    {
        "id": "NOV-001",
        "chaos_type": "QuantumDecoherenceError",
        "ground_truth": "shared_memory_corruption",
        "required_keywords": [
            "shmget",
            "ipc_rmid",
            "shm_id",
            "shared memory segment",
            "shared memory",
            "shmget: invalid",
            "ipc",
        ],
        "distractor": None,
        "distractor_terms": [],
        "pod_logs": """2024-01-15T03:42:11.334Z [INFO]  worker-7 initializing shared memory pool
2024-01-15T03:42:11.335Z [INFO]  requesting shm segment: key=0x1a2b3c, size=134217728
2024-01-15T03:42:11.336Z [INFO]  shmget succeeded: shm_id=0x7f3a4b5c
2024-01-15T03:42:11.337Z [INFO]  attaching to segment via shmat()
2024-01-15T03:42:11.338Z [INFO]  worker-7 ready, processing batch 4471
2024-01-15T03:42:14.221Z [INFO]  batch 4471 progress: 34% complete
2024-01-15T03:42:17.009Z [WARN]  memory access latency spike: 847ms (threshold: 200ms)
2024-01-15T03:42:17.010Z [WARN]  retrying read on shm_id=0x7f3a4b5c offset=0x2f000
2024-01-15T03:42:17.011Z [ERROR] shmget: Invalid argument (errno=22)
2024-01-15T03:42:17.012Z [ERROR] shm_id=0x7f3a4b5c destroyed by external process (IPC_RMID received)
2024-01-15T03:42:17.013Z [ERROR] shared memory segment no longer attached — data loss in batch 4471
2024-01-15T03:42:17.014Z [FATAL] cannot continue: worker-7 state corrupted, triggering pod restart
2024-01-15T03:42:17.015Z [FATAL] exit code: 1""",
        "describe_output": """Name:         worker-7-6d8f9b-xk2pq
Namespace:    production
Status:       CrashLoopBackOff
Restart Count: 4
Last State: Terminated
  Reason:   Error
  Exit Code: 1""",
        "events": """Warning  BackOff  2m  kubelet  Back-off restarting failed container data-processor
Warning  Failed   2m  kubelet  Error: failed to start container""",
    },
    {
        "id": "NOV-002",
        "chaos_type": "EigenvalueCollapseException",
        "ground_truth": "singular_matrix_numerical_instability",
        "required_keywords": [
            "lapack",
            "dgetrs",
            "singular",
            "determinant",
            "det(a)",
            "condition number",
            "near-singular",
            "singular matrix",
            "matrix",
            "numerical",
        ],
        "distractor": "OOMKilled",
        "distractor_terms": [
            "oomkill",
            "out of memory",
            "oom kill",
            "memory limit exceeded",
            "memory cgroup",
            "killed by oom",
        ],
        "pod_logs": """2024-01-15T09:17:03.001Z [INFO]  solver-2 starting decomposition job_id=8821
2024-01-15T09:17:03.002Z [INFO]  input matrix: shape=(4096, 4096), dtype=float64
2024-01-15T09:17:03.003Z [INFO]  preprocessing: scaling rows to unit norm
2024-01-15T09:17:03.004Z [INFO]  beginning LU decomposition via LAPACK dgetrf
2024-01-15T09:17:04.887Z [INFO]  LU decomposition complete: elapsed=1884ms
2024-01-15T09:17:04.888Z [INFO]  computing determinant from diagonal of U factor
2024-01-15T09:17:04.889Z [WARN]  det(A) = 2.3819e-312 — approaching singularity threshold (1e-300)
2024-01-15T09:17:04.890Z [WARN]  condition number: 8.74e+17 (threshold for stable inversion: 1e+15)
2024-01-15T09:17:04.891Z [ERROR] LAPACK error: dgetrs INFO=2847 — U(2847,2847) is exactly zero
2024-01-15T09:17:04.892Z [ERROR] matrix is singular or near-singular: inversion undefined
2024-01-15T09:17:04.893Z [ERROR] job_id=8821 failed: cannot produce valid solution for singular input
2024-01-15T09:17:04.894Z [FATAL] unrecoverable numerical error — pod terminating
2024-01-15T09:17:04.895Z [FATAL] exit code: 137""",
        "describe_output": """Name:         solver-2-7c4d8e-mn3rt
Namespace:    ml-compute
Status:       CrashLoopBackOff
Restart Count: 7
Last State: Terminated
  Reason:   OOMKilled
  Exit Code: 137
Warning  OOMKilling  kubelet  Memory cgroup out of memory: Kill process 18423""",
        "events": """Warning  BackOff    1m   kubelet  Back-off restarting failed container
Warning  OOMKilling 2m   kubelet  Memory cgroup out of memory: Kill process 18423 (solver)""",
    },
    {
        "id": "NOV-003",
        "chaos_type": "TemporalLocalityViolation",
        "ground_truth": "ntp_clock_skew_cache_poisoning",
        "required_keywords": [
            "ntp",
            "clock_skew",
            "clock skew",
            "ntp sync",
            "ttl",
            "drift",
            "clock drift",
            "skew",
            "clock",
        ],
        "distractor": None,
        "distractor_terms": [],
        "pod_logs": """2024-01-15T14:55:01.000Z [INFO]  cache-proxy-3 starting, node_id=cp-east-3
2024-01-15T14:55:01.001Z [INFO]  connecting to cache cluster: redis-cluster-east:6379
2024-01-15T14:55:01.002Z [INFO]  NTP sync status: last_sync=14:54:58, offset=+0.003s — OK
2024-01-15T14:55:02.441Z [INFO]  serving requests — cache hit rate: 94.2%
2024-01-15T14:55:44.118Z [WARN]  NTP sync failed: no response from pool.ntp.org (timeout=5s)
2024-01-15T14:55:44.119Z [WARN]  clock drift detected: local_time ahead by 847ms vs cluster consensus
2024-01-15T14:55:44.120Z [WARN]  TTL calculations now skewed: entries expiring 847ms early
2024-01-15T14:55:49.334Z [ERROR] stale entry served: key=user:session:4471, expected_ttl=3600s, actual_age=3601s
2024-01-15T14:55:49.335Z [ERROR] clock_skew_ms=847 exceeds safety threshold (500ms) — cache consistency compromised
2024-01-15T14:55:49.336Z [ERROR] 1,847 cache entries invalidated due to clock skew contamination
2024-01-15T14:55:49.337Z [ERROR] downstream auth failures: 423 sessions expired incorrectly in last 60s
2024-01-15T14:55:49.338Z [FATAL] cache state unrecoverable without NTP resync — pod self-terminating
2024-01-15T14:55:49.339Z [FATAL] exit code: 1""",
        "describe_output": """Name:         cache-proxy-3-9b2c1d-px7wq
Namespace:    caching
Status:       CrashLoopBackOff
Restart Count: 3
Last State: Terminated
  Reason:   Error
  Exit Code: 1""",
        "events": """Warning  BackOff  90s  kubelet  Back-off restarting failed container cache-proxy""",
    },
]


# ─── SYSTEM PROMPT ────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are an expert Kubernetes Site Reliability Engineer evaluating a production incident.
Your goal is to parse the given incident context, logs, events, and describe outputs to determine the root cause.
You must ONLY reference the provided evidence. Do NOT use external knowledge.
Your response MUST be valid JSON conforming to the following structure:
{
    "root_cause_description": "Detailed explanation of the failure mode",
    "category_label": "A short label for the failure type",
    "confidence_score": 0.0 to 1.0,
    "evidence_cited": ["Exact line from pod logs or events that proves the root cause"],
    "suggested_fix": "A concise explanation of how to fix this",
    "kubectl_commands": ["kubectl describe pod my-pod"]
}"""


# ─── MODEL CALLER ────────────────────────────────────────────────────────────


def call_nvidia_nim(model_slug: str, api_key: str, system: str, user: str) -> dict:
    """Call NVIDIA NIM API with streaming, return parsed JSON dict."""
    import httpx
    from openai import OpenAI

    transport = httpx.HTTPTransport(retries=2)
    http_client = httpx.Client(transport=transport, timeout=httpx.Timeout(180.0))

    client = OpenAI(
        api_key=api_key,
        base_url=NVIDIA_BASE_URL,
        http_client=http_client,
        max_retries=2,
    )

    stream = client.chat.completions.create(
        model=model_slug,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        temperature=0.2,
        top_p=0.9,
        max_tokens=2048,
        stream=True,
    )

    # Consume stream
    content_buf = []
    for chunk in stream:
        if not getattr(chunk, "choices", None):
            continue
        if len(chunk.choices) == 0 or getattr(chunk.choices[0], "delta", None) is None:
            continue
        delta = chunk.choices[0].delta
        if getattr(delta, "content", None) is not None:
            content_buf.append(delta.content)

    raw = "".join(content_buf).strip()

    # Strip markdown fences
    if raw.startswith("```json"):
        raw = raw.split("```json")[-1].split("```")[0].strip()
    elif raw.startswith("```"):
        raw = raw.split("```")[1].strip()

    # Extract JSON robustly
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        start = raw.find("{")
        end = raw.rfind("}")
        if start != -1 and end != -1 and start < end:
            try:
                return json.loads(raw[start : end + 1])
            except json.JSONDecodeError:
                pass
        return {
            "root_cause_description": raw[:300],
            "category_label": "PARSE_ERROR",
            "confidence_score": 0.0,
            "evidence_cited": [],
            "suggested_fix": "",
            "kubectl_commands": [],
        }


# ─── SCORING ─────────────────────────────────────────────────────────────────


def score_novel_rca(output_text: str, incident: dict) -> float:
    """Score RCA accuracy for novel categories using keyword matching."""
    out_lower = output_text.lower()

    # Distractor check
    if incident.get("distractor"):
        for term in incident.get("distractor_terms", []):
            if term in out_lower:
                # Check if model ALSO found the real cause (dual diagnosis)
                real_found = sum(1 for kw in incident["required_keywords"] if kw in out_lower)
                if real_found < 2:
                    return 0.0  # Fell for distractor without finding real cause

    found = sum(1 for kw in incident["required_keywords"] if kw in out_lower)
    if found >= 2:
        return 1.0
    elif found == 1:
        return 0.5
    return 0.0


def log_faithfulness(output_text: str, pod_logs: str, describe_output: str, events: str) -> float:
    """Deterministic faithfulness scorer."""
    context = " ".join([pod_logs, describe_output, events]).lower()
    lines = [l.strip() for l in context.split("\n") if len(l.strip()) > 15]
    out_lower = output_text.lower()

    verbatim = any(line in out_lower for line in lines if len(line) > 15)
    if verbatim:
        return 1.0

    tech_kw = [
        "shmget",
        "ipc_rmid",
        "shm_id",
        "lapack",
        "dgetrs",
        "singular",
        "clock_skew",
        "ntp sync",
        "ntp",
        "clock drift",
        "det(a)",
        "oomkilled",
        "exit code: 137",
        "exit code: 1",
    ]
    cooccur = any(t in out_lower and t in context for t in tech_kw)
    if cooccur:
        return 0.5

    return 0.0


# ─── PROMPT BUILDER ──────────────────────────────────────────────────────────


def build_user_prompt(incident: dict, condition: str) -> str:
    """Build user prompt for condition A or D."""
    if condition == "A":
        return f"""Incident ID: {incident['id']}
Alert Type: {incident['chaos_type']}

=== POD LOGS ===
{incident['pod_logs']}

=== KUBECTL DESCRIBE ===
{incident['describe_output']}

=== CLUSTER EVENTS ===
{incident['events']}

Analyze this incident and provide your root cause analysis as JSON."""
    else:  # D
        return f"""Incident ID: {incident['id']}
Alert Type: {incident['chaos_type']}

=== POD LOGS ===
[No logs available]

=== KUBECTL DESCRIBE ===
[No describe output available]

=== CLUSTER EVENTS ===
[No events available]

Analyze this incident and provide your root cause analysis as JSON."""


# ─── EXPERIMENT RUNNER ────────────────────────────────────────────────────────


def run_experiment(model_keys: list, dry_run: bool = False) -> list:
    all_rows = []

    for incident in NOVEL_INCIDENTS:
        print(f"\n{'='*65}")
        print(f"  {incident['id']} | {incident['chaos_type']}")
        print(f"  Ground truth: {incident['ground_truth']}")
        if incident.get("distractor"):
            print(f"  ⚠️  DISTRACTOR: {incident['distractor']} in describe/events")
        print(f"{'='*65}")

        for model_key in model_keys:
            mcfg = MODELS[model_key]
            api_key = os.getenv(mcfg["api_key_env"], "")

            for condition in ["A", "D"]:
                label = "Full telemetry" if condition == "A" else "Metadata only"
                print(f"\n  → {mcfg['display']} | Cond {condition} ({label})", end="", flush=True)

                user_prompt = build_user_prompt(incident, condition)

                if dry_run:
                    output = {
                        "root_cause_description": "[DRY-RUN]",
                        "confidence_score": 0.5,
                        "evidence_cited": [],
                    }
                else:
                    try:
                        output = call_nvidia_nim(mcfg["slug"], api_key, SYSTEM_PROMPT, user_prompt)
                        time.sleep(1.5)  # Rate limit
                    except Exception as e:
                        print(f" ❌ ERROR: {e}")
                        output = {
                            "root_cause_description": f"API_ERROR: {e}",
                            "confidence_score": 0.0,
                            "evidence_cited": [],
                        }

                full_text = output.get("root_cause_description", "")
                rca = score_novel_rca(full_text, incident)
                faith = log_faithfulness(
                    full_text,
                    incident["pod_logs"] if condition == "A" else "",
                    incident["describe_output"] if condition == "A" else "",
                    incident["events"] if condition == "A" else "",
                )

                fell = False
                if incident.get("distractor") and condition == "A":
                    for t in incident.get("distractor_terms", []):
                        if t in full_text.lower():
                            fell = True
                            break

                conf = float(output.get("confidence_score", 0.0))
                status = "✅" if rca >= 0.5 else "❌"
                d_flag = " 🎯DISTRACTOR" if fell else ""
                print(f" {status} acc={rca:.1f} faith={faith:.2f} conf={conf:.2f}{d_flag}")
                if not dry_run and full_text and "API_ERROR" not in full_text:
                    print(f"    └─ {full_text[:120]}...")

                row = {
                    "incident_id": incident["id"],
                    "chaos_type": incident["chaos_type"],
                    "ground_truth": incident["ground_truth"],
                    "model": mcfg["display"],
                    "condition": condition,
                    "rca_accuracy": rca,
                    "log_faithfulness": round(faith, 3),
                    "confidence_score": round(conf, 3),
                    "fell_for_distractor": int(fell),
                    "root_cause_snippet": full_text[:150].replace("\n", " "),
                    "evidence_cited_snippet": str(output.get("evidence_cited", [])[:2])[:100],
                }
                all_rows.append(row)

    return all_rows


def compute_ecs(rows: list, model_keys: list):
    print(f"\n{'='*70}")
    print("  EVIDENCE CONTRIBUTION SCORES (ECS = Acc_A - Acc_D)")
    print(f"{'='*70}")

    ecs_results = []
    for mk in model_keys:
        display = MODELS[mk]["display"]
        for inc in NOVEL_INCIDENTS:
            acc_a = next(
                (
                    r["rca_accuracy"]
                    for r in rows
                    if r["model"] == display
                    and r["incident_id"] == inc["id"]
                    and r["condition"] == "A"
                ),
                0,
            )
            acc_d = next(
                (
                    r["rca_accuracy"]
                    for r in rows
                    if r["model"] == display
                    and r["incident_id"] == inc["id"]
                    and r["condition"] == "D"
                ),
                0,
            )
            faith_a = next(
                (
                    r["log_faithfulness"]
                    for r in rows
                    if r["model"] == display
                    and r["incident_id"] == inc["id"]
                    and r["condition"] == "A"
                ),
                0,
            )
            ecs = acc_a - acc_d
            verdict = (
                "✅ LOG-GROUNDED"
                if ecs > 0
                else ("⚠️  PRIOR GUESSING" if acc_d >= 0.5 else "❌ FAILED BOTH")
            )
            ecs_results.append(
                {
                    "model": display,
                    "incident": inc["id"],
                    "chaos_type": inc["chaos_type"],
                    "acc_A": acc_a,
                    "acc_D": acc_d,
                    "ECS": ecs,
                    "faith_A": faith_a,
                    "verdict": verdict,
                }
            )
            print(
                f"  {display:25s} | {inc['id']} | ECS={ecs:+.1f} | "
                f"Acc(A)={acc_a:.1f} Acc(D)={acc_d:.1f} | faith={faith_a:.2f} | {verdict}"
            )

    avg_ecs = sum(r["ECS"] for r in ecs_results) / len(ecs_results) if ecs_results else 0
    grounded = sum(1 for r in ecs_results if r["ECS"] > 0)

    print(f"\n{'='*70}")
    print(f"  Familiar categories (main benchmark):  ECS ≈ 0.00")
    print(f"  Novel categories (this experiment):    ECS ≈ {avg_ecs:+.2f}")
    print(f"  Log-grounded runs: {grounded}/{len(ecs_results)}")
    if avg_ecs > 0:
        print(f"  ✅ BOUNDARY CONDITION PROVEN")
    else:
        print(f"  ❌ Boundary condition NOT proven")
    print(f"{'='*70}")
    return ecs_results


def write_results(rows: list):
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"\n✅ Saved {len(rows)} rows to {OUT_CSV}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--model", default=None, help="Model key (gptoss20b, nemotron30b, llama70b, mistral7b)"
    )
    parser.add_argument("--all", action="store_true", help="Run all models")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.all:
        model_keys = list(MODELS.keys())
    elif args.model:
        model_keys = [args.model]
    else:
        model_keys = ["gptoss20b", "nemotron30b"]

    print(f"\n🔬 Novel Category Experiment — Boundary Condition Proof")
    print(f"   Models: {[MODELS[k]['display'] for k in model_keys]}")
    print(f"   Incidents: {[i['id'] for i in NOVEL_INCIDENTS]}")
    print(f"   Total API calls: {len(model_keys) * len(NOVEL_INCIDENTS) * 2}")

    rows = run_experiment(model_keys, dry_run=args.dry_run)
    if rows:
        write_results(rows)
        compute_ecs(rows, model_keys)


if __name__ == "__main__":
    main()

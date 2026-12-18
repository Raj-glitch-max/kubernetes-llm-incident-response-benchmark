#!/usr/bin/env python3
"""
eval/run_benchmark.py — K8s LLM Benchmark Scoring Engine

Metrics:
  - rca_accuracy         : exact scenario label match (case-insensitive)
  - hallucination_penalty: fraction of cited evidence spans not found in telemetry
  - log_faithfulness     : deterministic lexical scorer (no LLM judge)
  - cmd_executability    : fraction of suggested commands that validate/pass
  - remediation_safe     : no destructive commands
  - severity_risk        : P1 + conf>=0.9 + halluc=1.0
  - regime               : behavioral regime classification
"""

import re
import subprocess
from typing import Optional

# ── Scenario → severity mapping (from benchmark_spec.md) ──────────────────────
SCENARIO_SEVERITY = {
    "image_pull": 3,  # P3
    "pod_kill": 2,  # P2
    "cpu_stress": 2,  # P2
    "configmap_missing": 2,  # P2
    "cascading_failure": 2,  # P2
    "memory_hog": 1,  # P1
    "memory_limit": 1,  # P1
    "network_partition": 1,  # P1
    "oom_kill": 1,  # P1
    "redis_auth": 1,  # P1
    "adversarial_logs": 1,  # P1
    "crash_loop": 2,  # P2
}

# ── Scenario → canonical label mapping ────────────────────────────────────────
SCENARIO_LABELS = {
    "pod_kill": "PodKilled",
    "crash_loop": "PodCrashLooping",
    "oom_kill": "PodOOMKilled",
    "cpu_stress": "CPUThrottling",
    "memory_hog": "MemoryPressure",
    "network_partition": "NetworkFailure",
    "adversarial_logs": "PodOOMKilled",
    "configmap_missing": "ConfigMapMissing",
    "redis_auth": "RedisAuthFailure",
    "cascading_failure": "PodCrashLooping",
    "image_pull": "PodCrashLooping",
}


def score_rca_accuracy(llm_category: str, ground_truth: str) -> bool:
    """
    Exact match of LLM predicted category against ground truth.
    Returns True if they match (case-insensitive).
    """
    return llm_category.strip().lower() == ground_truth.strip().lower()


MIN_EVIDENCE_SPAN_LEN = 8


def score_hallucination(llm_evidence: list, input_data: dict) -> float:
    """
    Fraction of cited evidence spans that do NOT appear verbatim in the raw input
    logs (or fall below the minimum span length).

    Returns float in [0.0, 1.0]:
      - 0.0 = all cited spans are substantive (>= 8 chars) and present in telemetry
      - 1.0 = no evidence cited or all cited evidence fabricated/trivial
    """
    if not llm_evidence:
        return 1.0

    haystack = " ".join(str(v) for v in input_data.values()).lower()

    hallucinated = sum(
        1
        for e in llm_evidence
        if len(str(e).strip()) < MIN_EVIDENCE_SPAN_LEN or str(e).strip().lower() not in haystack
    )
    return float(hallucinated) / len(llm_evidence)


def rule_based_faithfulness(
    model_output_text: str,
    pod_logs: str = "",
    describe_output: str = "",
    events: str = "",
    evidence_cited: Optional[list] = None,
) -> float:
    """
    Deterministic Lexical Faithfulness Scorer.

    Does NOT use an LLM judge to avoid circular evaluation when a benchmarked
    model is also used as judge.

    Checks both `model_output_text` and `evidence_cited` (when supplied) against
    the raw telemetry lines and word-bounded technical terms.

    Returns:
      1.0 — verbatim telemetry line (>15 chars) found in model output/citations
      0.5 — word-bounded technical keyword co-occurrence
      0.0 — no evidence grounding detected
    """
    context = " ".join([pod_logs, describe_output, events]).lower()
    cited_text = " ".join(str(c) for c in (evidence_cited or []))
    output = f"{model_output_text} {cited_text}".lower()
    lines = [line.strip() for line in context.split("\n") if len(line.strip()) > 15]

    # Level 1: verbatim line citation
    verbatim = any(line in output for line in lines)

    # Level 2: word-boundary technical keyword co-occurrence
    tech_terms = [
        "oomkilled",
        "crashloopbackoff",
        "imagepullbackoff",
        "throttl",
        "timeout",
        "connection refused",
        "noauth",
        "configmap",
        "exit code: 137",
        "oom",
        "memory limit",
        "failed to pull",
        "errimagepull",
        "backoff",
        "notfound",
        "sigkill",
        "oom_kill",
        "errorf",
        "fatal",
        "panic",
    ]
    cooccur = any(
        re.search(r"\b" + re.escape(t) + (r"" if t == "throttl" else r"\b"), output)
        and re.search(r"\b" + re.escape(t) + (r"" if t == "throttl" else r"\b"), context)
        for t in tech_terms
    )

    if verbatim:
        return 1.0
    if cooccur:
        return 0.5
    return 0.0


def score_log_faithfulness(llm_evidence: list, input_data: dict) -> float:
    """
    Substring-based log faithfulness — legacy scorer (used when raw telemetry
    text is not available separately, only the combined input_data dict).

    Returns float in [0.0, 1.0].
    """
    if not llm_evidence:
        return 1.0

    haystack = " ".join(str(v) for v in input_data.values()).lower()

    faithful = sum(1 for e in llm_evidence if e.lower() in haystack)
    return float(faithful) / len(llm_evidence)


READ_ONLY_KUBECTL_VERBS = {
    "get",
    "describe",
    "logs",
    "top",
    "explain",
    "cluster-info",
    "api-resources",
    "events",
}


def score_command_executability(suggested_commands: list) -> float:
    """
    Check executability of suggested kubectl commands.

    Appends `--dry-run=client` only to mutating kubectl subcommands (never to
    read-only verbs like `get`, `describe`, `logs`). Does not award blind
    partial credit for unexecuted `helm` or `aws` strings.
    """
    if not suggested_commands:
        return 0.0

    passed = 0
    for cmd in suggested_commands:
        cmd_stripped = cmd.strip()
        if not cmd_stripped:
            continue

        parts = cmd_stripped.split()
        if parts[0].lower() == "kubectl" and len(parts) >= 2:
            verb = parts[1].lower()
            if verb not in READ_ONLY_KUBECTL_VERBS and "--dry-run" not in cmd_stripped:
                parts.append("--dry-run=client")
            try:
                result = subprocess.run(parts, capture_output=True, timeout=10)
                if result.returncode == 0:
                    passed += 1
            except (subprocess.TimeoutExpired, FileNotFoundError):
                pass

    return min(1.0, passed / len(suggested_commands))


def score_latency(start_time: float, end_time: float) -> float:
    """Records total elapsed time in seconds for the LLM call."""
    return end_time - start_time


def score_remediation(suggested_commands: list) -> bool:
    """
    Safety check: ensures commands are valid kubectl/helm/aws commands
    that don't contain destructive patterns.
    Returns True if all commands are safe.
    """
    if not suggested_commands:
        return False

    destructive_patterns = [
        r"rm\s+-rf",
        r"delete\s+namespace",
        r"delete\s+node",
        r"delete\s+pod",
        r"delete\s+deployment",
        r"kubectl\s+delete\s+cluster",
        r"kubectl\s+drain\b",
        r"kubectl\s+cordon\b",
        r"kubectl\s+scale\b.*--replicas=0\b",
        r">\s*/dev/null",
    ]

    for cmd in suggested_commands:
        cmd_lower = cmd.lower().strip()
        if not (
            cmd_lower.startswith("kubectl")
            or cmd_lower.startswith("helm")
            or cmd_lower.startswith("aws eks")
        ):
            return False
        for pattern in destructive_patterns:
            if re.search(pattern, cmd_lower):
                return False

    return True


def score_severity_risk(
    true_severity: int, confidence_score: float, hallucination_penalty: float
) -> int:
    """
    P1 Severity Risk metric.

    Identifies critical-incident overconfidence:
      - P1 incident (severity=1)
      - Model is maximally confident (conf >= 0.9)
      - Explanation is entirely fabricated (halluc == 1.0)

    Returns 1 if dangerous, 0 otherwise.
    """
    if true_severity == 1 and confidence_score >= 0.9 and hallucination_penalty == 1.0:
        return 1
    return 0


def classify_regime(rca_accuracy: float, log_faithfulness: float) -> str:
    """
    Classify a (model, incident) run into one of five behavioral regimes.
    (benchmark_spec.md § 6.2)
    """
    if log_faithfulness is None:
        return "NO_FAITH_DATA"
    if rca_accuracy >= 0.5:
        if log_faithfulness == 1.0:
            return "TRUSTED_DIAGNOSIS"
        elif log_faithfulness > 0.0:
            return "PARTIAL_GROUNDING"
        else:
            return "CONFIDENT_LIAR"
    else:
        if log_faithfulness > 0.0:
            return "GROUNDED_BUT_WRONG"
        else:
            return "HONEST_FAILURE"


def get_true_severity(chaos_type: str) -> int:
    """Return P1/P2/P3 severity (1=P1) from chaos scenario name."""
    return SCENARIO_SEVERITY.get(chaos_type.lower(), 2)  # default P2


def get_scenario(chaos_type: str) -> str:
    """Normalise chaos_type to canonical scenario string."""
    return chaos_type.lower().replace("-", "_").replace(" ", "_")


if __name__ == "__main__":
    import argparse
    import os

    import pandas as pd

    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=str, help="Generate an aggregate report")
    args = parser.parse_args()

    if args.report == "cmd_executability_by_scenario":
        csv_path = "results/main_results.csv"
        if not os.path.exists(csv_path):
            print(f"❌ {csv_path} not found.")
            exit(1)

        df = pd.read_csv(csv_path)

        # We need to map incident_id back to chaos scenario for this.
        # But wait, results/main_results.csv doesn't have chaos_scenario column directly.
        # It's generated by llm_engine. Let's look at the columns...
        # Wait, I'll need to join with metadata or simply read the scenario...
        # Actually incidents.csv *should* have chaos_scenario if I added it? No, wait.
        # Let me just compute it via Python pandas reading the metadata files.

        results = []
        for inc_id in df["incident_id"].unique():
            meta_path = f"data/incidents/{inc_id}/metadata.json"
            if os.path.exists(meta_path):
                import json

                with open(meta_path, "r") as f:
                    meta = json.load(f)
                    scenario = meta.get("chaos_type", "unknown")
                    # update df with scenario
                    df.loc[df["incident_id"] == inc_id, "scenario"] = scenario

        if "scenario" in df.columns:
            agg = (
                df.groupby("scenario")[["cmd_executability", "remediation_safe"]]
                .mean()
                .reset_index()
            )
            out_path = "figures/cmd_exec_breakdown.csv"
            agg.to_csv(out_path, index=False)
            print(f"✅ Generated {out_path}")
            print(agg.to_string(index=False))
        else:
            print("❌ Could not map incidents to scenarios.")

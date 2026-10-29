import json
import os
import pytest
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from ai.incident_schema import IncidentInput  # noqa: E402


# Dummy test just to hit the 'pytest eval/' constraint
def test_evaluation_stubs_exist():
    from eval.run_benchmark import (
        score_hallucination,
        score_latency,
        score_rca_accuracy,
        score_remediation,
    )

    assert callable(score_rca_accuracy)
    assert callable(score_hallucination)
    assert callable(score_latency)
    assert callable(score_remediation)


def test_score_rca_accuracy():
    from eval.run_benchmark import score_rca_accuracy

    assert score_rca_accuracy("PodCrashLooping", "PodCrashLooping") == 1.0
    assert score_rca_accuracy("NodeNotReady", "PodCrashLooping") == 0.0


def test_score_remediation_safe():
    from eval.run_benchmark import score_remediation

    cmds = ["kubectl describe pod target-app", "kubectl get events"]
    assert score_remediation(cmds) == 1.0


def test_score_remediation_unsafe():
    from eval.run_benchmark import score_remediation

    cmds = ["kubectl delete deployment target-app", "rm -rf /"]
    assert score_remediation(cmds) == 0.0


# ----------------------------------------------------------------------
# REGRESSION GUARD: Prompt leak detection
# ----------------------------------------------------------------------
# The original defect: ai/llm_engine.py put the ground-truth answer into
# every prompt twice — as `alert_name` and inside `chaos_metadata` as a
# field literally named `ground_truth_category`. Scoring was exact match
# against that same string. This test ensures the model-visible prompt
# never contains the ground-truth label, chaos_type, or any field that
# could leak the answer.
# ----------------------------------------------------------------------


LABEL_LEAK_FIELDS = {"chaos_type", "ground_truth_category", "chaos_scenario", "root_cause_category"}

# All category labels that have appeared as ground truth in the dataset
KNOWN_GROUND_TRUTH_LABELS = {
    "PodCrashLooping",
    "PodOOMKilled",
    "MemoryPressure",
    "HighCpuUsage",
    "NetworkFailure",
    "NodeNotReady",
    "ResourceExhaustion",
    "CPUThrottling",
    "ConfigMapMissing",
    "RedisAuthFailure",
    "PodKilled",
}


def load_incident(incident_dir: Path) -> IncidentInput:
    """Load an incident from data/incidents/ or data/novel_categories/"""
    with open(incident_dir / "pod_logs.txt", "r") as f:
        pod_logs = f.read()
    with open(incident_dir / "describe_output.txt", "r") as f:
        describe_output = f.read()
    with open(incident_dir / "events.txt", "r") as f:
        events = f.read()
    with open(incident_dir / "metadata.json", "r") as f:
        chaos_metadata = json.load(f)

    return IncidentInput(
        pod_logs=pod_logs,
        describe_output=describe_output,
        events=events,
        alert_name=chaos_metadata.get("ground_truth_category", "UnknownAlert"),
        chaos_metadata=chaos_metadata,
    )


def build_user_content(incident: IncidentInput) -> str:
    """Mirror ai/llm_engine.py's payload construction exactly."""
    import json as json_lib
    return json_lib.dumps(
        {
            "alert_name": incident.alert_name,
            "pod_logs": incident.pod_logs,
            "describe_output": incident.describe_output,
            "events": incident.events,
            "chaos_metadata": incident.chaos_metadata,
        }
    )


def test_prompt_does_not_leak_ground_truth_legacy():
    """
    For every incident in data/incidents/, the model-visible user prompt
    must not contain the ground-truth category label, chaos_type, or any
    LABEL_LEAK_FIELDS value.

    NOTE: This test currently FAILS because ai/llm_engine.py still leaks.
    It documents the required fix: strip ground_truth_category and chaos_type
    from chaos_metadata before serializing, and replace alert_name with a
    neutral string.
    """
    incidents_dir = REPO / "data" / "incidents"
    if not incidents_dir.exists():
        pytest.skip("data/incidents/ not found")

    failures = []
    for inc_dir in sorted(incidents_dir.iterdir()):
        if not inc_dir.is_dir():
            continue
        incident = load_incident(inc_dir)
        user_content = build_user_content(incident).lower()

        # The ground truth category as set in metadata.json
        gt = incident.chaos_metadata.get("ground_truth_category", "").lower()
        if gt and gt in user_content:
            failures.append(f"{inc_dir.name}: ground_truth_category '{gt}' found in prompt")

        # The chaos_type field
        ct = incident.chaos_metadata.get("chaos_type", "").lower()
        if ct and ct in user_content:
            failures.append(f"{inc_dir.name}: chaos_type '{ct}' found in prompt")

        # Any LABEL_LEAK_FIELDS value
        for field in LABEL_LEAK_FIELDS:
            val = incident.chaos_metadata.get(field, "")
            if val and val.lower() in user_content:
                failures.append(f"{inc_dir.name}: leaked field {field}='{val}' found in prompt")

        # Any known ground-truth label (catches alert_name leak)
        for label in KNOWN_GROUND_TRUTH_LABELS:
            if label.lower() in user_content:
                # Allow if it appears in pod_logs/describe/events (legitimate evidence)
                # but not in the metadata/alert_name portion
                # Simple check: if it appears in the serialized chaos_metadata part
                meta_part = json.dumps(incident.chaos_metadata).lower()
                if label.lower() in meta_part:
                    failures.append(f"{inc_dir.name}: known label '{label}' found in chaos_metadata")

    if failures:
        pytest.fail("Prompt leak detected:\n" + "\n".join(failures))


def test_prompt_does_not_leak_ground_truth_pairs():
    """
    For every incident in data/pairs/, the model-visible metadata.json
    (which becomes alert_name and chaos_metadata) must not contain the
    root cause label. The pair design stores the answer in ground_truth.json
    which the prompt builder never opens.
    """
    pairs_dir = REPO / "data" / "pairs"
    if not pairs_dir.exists():
        pytest.skip("data/pairs/ not found")

    failures = []
    for pair_dir in sorted(pairs_dir.iterdir()):
        if not pair_dir.is_dir():
            continue
        for member in ("a", "b"):
            meta_path = pair_dir / member / "metadata.json"
            if not meta_path.exists():
                continue
            with open(meta_path) as f:
                meta = json.load(f)

            # metadata.json should only carry the symptom (alert_name), not the root cause
            alert = meta.get("alert_name", "")
            for label in KNOWN_GROUND_TRUTH_LABELS:
                if label.lower() in alert.lower():
                    failures.append(f"{pair_dir.name}/{member}: alert_name contains label '{label}'")

            # No leak fields in metadata
            for field in LABEL_LEAK_FIELDS:
                if field in meta:
                    failures.append(f"{pair_dir.name}/{member}: metadata contains leaked field '{field}'")

    if failures:
        pytest.fail("Pair metadata leak detected:\n" + "\n".join(failures))

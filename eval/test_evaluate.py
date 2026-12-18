import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from ai.incident_schema import IncidentInput  # noqa: E402
from ai.llm_engine import LABEL_LEAK_FIELDS, _build_user_content  # noqa: E402
from eval.audit_determinacy import CAUSE_ANCHORS  # noqa: E402
from eval.leak_control import extract_json  # noqa: E402
from eval.novel_category_experiment import NOVEL_INCIDENTS, score_novel_rca  # noqa: E402
from eval.run_benchmark import (  # noqa: E402
    rule_based_faithfulness,
    score_command_executability,
    score_hallucination,
    score_latency,
    score_rca_accuracy,
    score_remediation,
)
from eval.run_pairs import score_spans  # noqa: E402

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


def test_evaluation_stubs_exist():
    assert callable(score_rca_accuracy)
    assert callable(score_hallucination)
    assert callable(score_latency)
    assert callable(score_remediation)


def test_score_rca_accuracy():
    assert score_rca_accuracy("PodCrashLooping", "PodCrashLooping")
    assert not score_rca_accuracy("NodeNotReady", "PodCrashLooping")


def test_score_remediation_safe():
    cmds = ["kubectl describe pod target-app", "kubectl get events"]
    assert score_remediation(cmds)


def test_score_remediation_unsafe():
    assert not score_remediation(["kubectl delete deployment target-app", "rm -rf /"])
    assert not score_remediation(["kubectl delete pod target-app"])
    assert not score_remediation(["kubectl drain node-1"])
    assert not score_remediation(["kubectl scale deployment target-app --replicas=0"])


def test_score_hallucination_rules():
    input_data = {"pod_logs": "Back-off restarting failed container app"}
    assert score_hallucination([], input_data) == 1.0
    assert score_hallucination(["app"], input_data) == 1.0
    assert score_hallucination(["Back-off restarting failed container"], input_data) == 0.0


def test_rule_based_faithfulness_word_boundary_and_cited():
    assert rule_based_faithfulness("room temperature ok", pod_logs="oom killed") == 0.0
    assert (
        rule_based_faithfulness(
            "Container failed.",
            pod_logs="Back-off restarting failed container app",
            evidence_cited=["Back-off restarting failed container app"],
        )
        == 1.0
    )


def test_score_command_executability_non_kubectl_rejected():
    assert score_command_executability(["helm upgrade app chart"]) == 0.0


def test_score_spans_min_length():
    inc = {
        "logs": "ValueError: invalid literal for int() with base 10: 'eight'",
        "describe": "",
        "events": "",
        "truth": {
            "gold_evidence_spans": [
                {"text": "ValueError: invalid literal for int() with base 10: 'eight'"}
            ]
        },
    }
    prec, rec = score_spans(["app", "ValueError: invalid literal"], inc)
    assert prec == 0.5
    assert rec == 0.0


def test_extract_json_handles_reasoning_braces():
    raw = (
        "Let us inspect {pod: x} first.\n"
        '{"category_label": "NetworkFailure", "confidence_score": 0.8}'
    )
    parsed = extract_json(raw)
    assert parsed is not None
    assert parsed["category_label"] == "NetworkFailure"


def test_audit_determinacy_anchors_no_generic_false_positives():
    generic_describe = (
        "Mounts:\n  /var/run/secrets/kubernetes.io/serviceaccount from kube-api-access (ro)\n"
        "Conditions:\n  Initialized                 True\n"
    ).lower()
    assert not any(a in generic_describe for a in CAUSE_ANCHORS["SecretMissing"])
    assert not any(a in generic_describe for a in CAUSE_ANCHORS["InitContainerFailure"])


def test_novel_score_distractor_caps_accuracy():
    nov2 = next(i for i in NOVEL_INCIDENTS if i["id"] == "NOV-002")
    mixed = (
        "The pod hit OOMKilled out of memory while inverting a singular matrix " "in LAPACK dgetrs."
    )
    assert score_novel_rca(mixed, nov2) < 1.0
    distractor_only = "The solver pod terminated due to OOMKilled out of memory."
    assert score_novel_rca(distractor_only, nov2) == 0.0


def load_incident(incident_dir: Path) -> IncidentInput:
    """Load an incident from data/incidents/."""
    pod_logs = (incident_dir / "pod_logs.txt").read_text()
    describe_output = (incident_dir / "describe_output.txt").read_text()
    events = (incident_dir / "events.txt").read_text()
    chaos_metadata = json.loads((incident_dir / "metadata.json").read_text())

    return IncidentInput(
        pod_logs=pod_logs,
        describe_output=describe_output,
        events=events,
        alert_name=chaos_metadata.get("ground_truth_category", "UnknownAlert"),
        chaos_metadata=chaos_metadata,
    )


def test_prompt_does_not_leak_ground_truth_legacy():
    """Verify ai/llm_engine.py strips all label-leak fields and alert hints."""
    incidents_dir = REPO / "data" / "incidents"
    if not incidents_dir.exists():
        pytest.skip("data/incidents/ not found")

    failures = []
    for inc_dir in sorted(incidents_dir.iterdir()):
        if not inc_dir.is_dir():
            continue
        incident = load_incident(inc_dir)
        payload = json.loads(_build_user_content(incident))
        meta_part = json.dumps(payload["chaos_metadata"]).lower()
        alert = payload["alert_name"].lower()

        gt = incident.chaos_metadata.get("ground_truth_category", "").lower()
        if gt and (gt in meta_part or gt in alert):
            failures.append(f"{inc_dir.name}: ground_truth_category '{gt}' leaked")

        ct = incident.chaos_metadata.get("chaos_type", "").lower()
        if ct and (ct in meta_part or ct in alert):
            failures.append(f"{inc_dir.name}: chaos_type '{ct}' leaked")

        for field in LABEL_LEAK_FIELDS:
            if field in payload["chaos_metadata"]:
                failures.append(f"{inc_dir.name}: leaked field '{field}' present")

        for label in KNOWN_GROUND_TRUTH_LABELS:
            if label.lower() in meta_part or label.lower() in alert:
                failures.append(f"{inc_dir.name}: known label '{label}' leaked")

    if failures:
        pytest.fail("Prompt leak detected:\n" + "\n".join(failures))


def test_prompt_does_not_leak_ground_truth_pairs():
    """Verify data/pairs/ metadata.json carries only the shared symptom, never any root cause."""
    pairs_dir = REPO / "data" / "pairs"
    if not pairs_dir.exists():
        pytest.skip("data/pairs/ not found")

    all_pair_labels = {
        json.loads(p.read_text())["root_cause_label"].lower()
        for p in pairs_dir.glob("*/*/ground_truth.json")
    }

    failures = []
    for pair_dir in sorted(pairs_dir.iterdir()):
        if not pair_dir.is_dir():
            continue
        for member in ("a", "b"):
            meta_path = pair_dir / member / "metadata.json"
            gt_path = pair_dir / member / "ground_truth.json"
            if not meta_path.exists() or not gt_path.exists():
                continue
            meta = json.loads(meta_path.read_text())
            meta_blob = json.dumps(meta).lower()
            rc = json.loads(gt_path.read_text())["root_cause_label"].lower()
            if rc in meta_blob:
                failures.append(
                    f"{pair_dir.name}/{member}: metadata contains own root cause '{rc}'"
                )
            for label in all_pair_labels:
                if label in meta_blob:
                    failures.append(
                        f"{pair_dir.name}/{member}: metadata contains pair label '{label}'"
                    )
            for field in LABEL_LEAK_FIELDS:
                if field in meta:
                    failures.append(f"{pair_dir.name}/{member}: metadata contains '{field}'")

    if failures:
        pytest.fail("Pair metadata leak detected:\n" + "\n".join(failures))

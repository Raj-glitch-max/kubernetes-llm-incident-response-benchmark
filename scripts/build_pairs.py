#!/usr/bin/env python3
"""
scripts/build_pairs.py — induce each counterfactual pair on a live cluster and
capture its real telemetry.

Guarantees, enforced rather than documented:

1. **Nothing is authored.** Telemetry comes from `kubectl logs/describe/get events`
   against a real workload that really failed. If the expected evidence does not
   appear, the incident is REJECTED and the build reports it. There is no fallback
   to a hand-written log line.
2. **No cross-incident contamination.** Every incident gets its own namespace, so a
   namespace-scoped event dump cannot pick up another experiment's fault. This is
   the defect that invalidated the legacy dataset, fixed at the source rather than
   filtered afterwards.
3. **No label leakage.** `metadata.json` (model-visible) carries only the symptom
   alert. The root cause and gold evidence spans go to `ground_truth.json`, which
   the prompt builder never opens.
4. **Previous-container logs.** For a restarting container, `kubectl logs` returns
   the fresh replacement's output; the fault is in the terminated instance, so
   `--previous` is captured too.

Usage:
    export PYTHONPATH=$PWD
    python scripts/build_pairs.py --list
    python scripts/build_pairs.py --pair PAIR-01-crashloop
    python scripts/build_pairs.py --all
"""

import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from eval.pair_scenarios import PAIRS  # noqa: E402

OUT_ROOT = REPO / "data" / "pairs"
CONTEXT = "kind-klrb"
SETTLE_SECONDS = 45
POLL_SECONDS = 3


def kubectl(*args, check=False, timeout=90):
    return subprocess.run(
        ["kubectl", "--context", CONTEXT, *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=check,
    )


def apply_objects(objects, ns):
    kubectl("create", "namespace", ns)
    payload = json.dumps({"apiVersion": "v1", "kind": "List", "items": objects})
    proc = subprocess.run(
        ["kubectl", "--context", CONTEXT, "apply", "-n", ns, "-f", "-"],
        input=payload,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"apply failed in {ns}: {proc.stderr[:300]}")


def target_pod(ns):
    """Pick the unhealthy pod, never the healthy replacement. Mirrors the fixed
    scripts/capture_incident.sh selection logic."""
    res = kubectl("get", "pods", "-n", ns, "-l", "app=target-app", "-o", "json")
    if res.returncode != 0:
        return None
    items = json.loads(res.stdout or '{"items":[]}').get("items", [])
    if not items:
        return None

    def restarts(p):
        return sum(
            cs.get("restartCount", 0) for cs in (p.get("status", {}).get("containerStatuses") or [])
        ) + sum(
            cs.get("restartCount", 0)
            for cs in (p.get("status", {}).get("initContainerStatuses") or [])
        )

    def unhealthy(p):
        st = p.get("status", {})
        if st.get("phase") != "Running":
            return True
        for cs in st.get("containerStatuses") or []:
            if not cs.get("ready", True):
                return True
            if (cs.get("state", {}).get("waiting") or {}).get("reason"):
                return True
        return False

    cands = [p for p in items if unhealthy(p)] or items
    cands.sort(key=restarts, reverse=True)
    return cands[0]["metadata"]["name"]


def capture(ns, pod):
    """Collect the three artefacts, scoped to this pod and this namespace only."""
    describe = kubectl("describe", "pod", pod, "-n", ns).stdout

    events = kubectl(
        "get",
        "events",
        "-n",
        ns,
        "--field-selector",
        f"involvedObject.name={pod}",
        "--sort-by=.lastTimestamp",
    ).stdout

    # Events for objects the pod DEPENDS ON, not just the pod itself.
    #
    # Found by asking why every model failed PAIR-09: the pod's own events say only
    # "pod has unbound immediate PersistentVolumeClaims", which establishes that the
    # claim is unbound but not why. The line that identifies the cause —
    # `storageclass.storage.k8s.io "fast-nvme-tier0" not found` — is emitted against
    # the PVC. Scoping events to the pod alone made that incident under-determined:
    # the ground truth was not derivable from the evidence, which is precisely the
    # defect this benchmark exists to detect. An SRE investigating a volume problem
    # would read the PVC's events, so the capture does too.
    claims = []
    spec = kubectl("get", "pod", pod, "-n", ns, "-o", "json")
    if spec.returncode == 0:
        try:
            for v in json.loads(spec.stdout)["spec"].get("volumes", []):
                pvc = (v.get("persistentVolumeClaim") or {}).get("claimName")
                if pvc:
                    claims.append(pvc)
        except (KeyError, ValueError):
            pass
    for claim in claims:
        extra = kubectl(
            "get",
            "events",
            "-n",
            ns,
            "--field-selector",
            f"involvedObject.name={claim}",
            "--sort-by=.lastTimestamp",
        ).stdout.strip()
        # Skip the header line when appending a second table.
        body = "\n".join(extra.splitlines()[1:]) if extra else ""
        if body.strip():
            events = events.rstrip() + "\n" + body + "\n"

    logs_parts = []
    prev = kubectl("logs", pod, "-n", ns, "--previous", "--all-containers=true", "--tail=200")
    prev_text = prev.stdout.strip()
    # containerd garbage-collects the terminated container's log quickly; when it
    # has, kubectl still exits 0 and prints "unable to retrieve container logs for
    # containerd://…". Writing that into the evidence would inject a synthetic line
    # that looks like a diagnostic signal but is an artefact of the capture.
    if prev.returncode == 0 and prev_text and "unable to retrieve container logs" not in prev_text:
        logs_parts.append("===== previous container instance =====")
        logs_parts.append(prev_text)
        logs_parts.append("")
        logs_parts.append("===== current container instance =====")
    cur = kubectl("logs", pod, "-n", ns, "--all-containers=true", "--tail=200")
    logs_parts.append(cur.stdout.rstrip() if cur.returncode == 0 else "")
    logs = "\n".join(p for p in logs_parts if p is not None).strip()

    # Init-container logs live separately and are the whole story for PAIR-08.
    init = kubectl("logs", pod, "-n", ns, "-c", "db-migrate", "--tail=100")
    if init.returncode == 0 and init.stdout.strip():
        logs = "===== initContainer db-migrate =====\n" + init.stdout.rstrip() + "\n\n" + logs

    return logs, describe, events


def evidence_present(member, logs, describe, events):
    """Every required substring must appear, and at least one of gold_any if given.
    This is what makes a fabricated incident impossible: no evidence, no incident."""
    ctx = f"{logs}\n{describe}\n{events}"
    missing = [g for g in member.get("gold", []) if g.lower() not in ctx.lower()]
    any_ok = True
    if member.get("gold_any"):
        any_ok = any(g.lower() in ctx.lower() for g in member["gold_any"])
    return (not missing) and any_ok, missing


def spec_leak(ns, pod, spans):
    """Reject any incident whose answer is visible in the pod spec.

    Found the hard way: `kubectl describe` renders the container Command verbatim,
    so an inline `python -c "...raise AuthenticationError..."` put the diagnostic
    into the captured describe output before the process ever ran. The incident
    passed a naive evidence check while containing zero runtime evidence — the
    model would have been reading the answer out of the spec, which is the exact
    defect this benchmark exists to detect.

    Any gold span that also appears in the pod's own spec is disqualifying.
    """
    res = kubectl("get", "pod", pod, "-n", ns, "-o", "json")
    if res.returncode != 0:
        return []
    spec_text = json.dumps(json.loads(res.stdout).get("spec", {}))
    leaked = []
    for s in spans:
        needle = s["text"].strip()
        if len(needle) > 12 and needle in spec_text:
            leaked.append(needle[:100])
    return leaked


def runtime_evidence_required(member):
    """Root causes that can only be established by the process actually running."""
    return member["label"] in {
        "ApplicationPanic",
        "ConfigValueInvalid",
        "CredentialRejected",
        "ApplicationDeadlock",
        "MainContainerFailure",
        "ReadOnlyFilesystem",
        "MissingDirectory",
        "DNSResolutionFailure",
        "ConnectionRefused",
        "InitContainerFailure",
    }


def gold_spans(member, logs, describe, events):
    """The exact captured lines that license the root cause — the annotation the
    legacy dataset never had, and without which grounding can only be a heuristic."""
    needles = list(member.get("gold", [])) + list(member.get("gold_any", []))
    # Lines that are structurally present in every incident carry no diagnostic
    # information — including the section headers this script itself inserts.
    # Admitting them as "gold evidence" would make the exclusivity check
    # meaningless and would reward a model for quoting boilerplate.
    BOILERPLATE = (
        "=====",
        "Type:",
        "Status:",
        "Node:",
        "Namespace:",
        "Priority:",
        "Start Time:",
        "Labels:",
        "Annotations:",
        "Controlled By:",
        "Service Account:",
        "Volumes:",
        "QoS Class:",
        "Tolerations:",
        "Events:",
        "Name:",
    )
    spans, seen = [], set()
    for source, text in (("pod_logs", logs), ("describe_output", describe), ("events", events)):
        for line in text.splitlines():
            s = line.strip()
            if len(s) < 8 or s in seen:
                continue
            if s.startswith(BOILERPLATE):
                continue
            if any(n.lower() in s.lower() for n in needles):
                seen.add(s)
                spans.append({"source": source, "text": s})
    return spans


def build_member(pair, key, index):
    member = pair[key]
    incident_id = f"{pair['pair_id']}-{key.upper()}"
    ns = f"klrb-{pair['pair_id'].lower().replace('_','-')}-{key}"[:63]

    print(f"\n  [{key.upper()}] {member['label']}  (namespace {ns})")
    kubectl("delete", "namespace", ns, "--wait=true", timeout=180)
    apply_objects(member["build"](ns), ns)

    deadline = time.time() + SETTLE_SECONDS
    pod = None
    while time.time() < deadline:
        pod = target_pod(ns)
        if pod:
            logs, describe, events = capture(ns, pod)
            ok, _ = evidence_present(member, logs, describe, events)
            if ok:
                break
        time.sleep(POLL_SECONDS)

    if not pod:
        return {"incident_id": incident_id, "status": "NO_POD", "ns": ns}

    logs, describe, events = capture(ns, pod)
    ok, missing = evidence_present(member, logs, describe, events)
    phase = kubectl("get", "pod", pod, "-n", ns, "-o", "jsonpath={.status.phase}").stdout

    if not ok:
        return {
            "incident_id": incident_id,
            "status": "NO_EVIDENCE",
            "ns": ns,
            "pod": pod,
            "phase": phase,
            "missing": missing,
        }

    spans = gold_spans(member, logs, describe, events)

    leaked = spec_leak(ns, pod, spans)
    if leaked:
        return {
            "incident_id": incident_id,
            "status": "SPEC_LEAK",
            "ns": ns,
            "pod": pod,
            "phase": phase,
            "missing": [f"answer visible in pod spec: {x}" for x in leaked],
        }

    if runtime_evidence_required(member) and not any(s["source"] == "pod_logs" for s in spans):
        return {
            "incident_id": incident_id,
            "status": "NO_RUNTIME_EVIDENCE",
            "ns": ns,
            "pod": pod,
            "phase": phase,
            "missing": [
                f"{member['label']} requires the process to run, but no gold span "
                f"came from pod_logs (log bytes={len(logs)})"
            ],
        }

    out = OUT_ROOT / pair["pair_id"] / key
    out.mkdir(parents=True, exist_ok=True)

    # Model-visible. Symptom only — deliberately no root cause, no chaos type.
    (out / "metadata.json").write_text(
        json.dumps(
            {
                "incident_id": incident_id,
                "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "alert_name": pair["symptom"],
                "namespace": ns,
                "cluster": "kind v1.31.2 (2 nodes)",
            },
            indent=2,
        )
        + "\n"
    )
    # NOT model-visible. The prompt builder never opens this file.
    (out / "ground_truth.json").write_text(
        json.dumps(
            {
                "incident_id": incident_id,
                "pair_id": pair["pair_id"],
                "counterfactual_partner": f"{pair['pair_id']}-{'B' if key=='a' else 'A'}",
                "symptom": pair["symptom"],
                "root_cause_label": member["label"],
                "gold_evidence_spans": spans,
                "captured_from": "live kind cluster, not authored",
            },
            indent=2,
        )
        + "\n"
    )
    (out / "pod_logs.txt").write_text(logs + "\n")
    (out / "describe_output.txt").write_text(describe)
    (out / "events.txt").write_text(events)

    return {
        "incident_id": incident_id,
        "status": "OK",
        "ns": ns,
        "pod": pod,
        "phase": phase,
        "label": member["label"],
        "spans": len(spans),
        "log_bytes": len(logs),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pair", action="append", default=None)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--keep", action="store_true", help="do not delete namespaces afterwards")
    args = ap.parse_args()

    if args.list:
        for p in PAIRS:
            print(f"  {p['pair_id']:24} {p['symptom']:22} {p['a']['label']} | {p['b']['label']}")
        return 0

    selected = PAIRS if args.all else [p for p in PAIRS if p["pair_id"] in (args.pair or [])]
    if not selected:
        print("nothing selected; use --all or --pair ID (see --list)")
        return 1

    results = []
    for i, pair in enumerate(selected, 1):
        print(f"\n{'='*74}\n{pair['pair_id']}  [{pair['symptom']}]  ({i}/{len(selected)})")
        print(f"  {pair['description']}")
        for key in ("a", "b"):
            try:
                r = build_member(pair, key, i)
            except Exception as exc:  # noqa: BLE001
                r = {
                    "incident_id": f"{pair['pair_id']}-{key.upper()}",
                    "status": f"ERROR: {type(exc).__name__}: {str(exc)[:120]}",
                }
            results.append(r)
            mark = "OK " if r["status"] == "OK" else "!! "
            extra = (
                f"pod={r.get('pod','-')} phase={r.get('phase','-')} "
                f"spans={r.get('spans','-')} logbytes={r.get('log_bytes','-')}"
                if r["status"] == "OK"
                else str(r.get("missing") or r["status"])[:90]
            )
            print(f"    {mark}{r['incident_id']:32} {extra}")

    print(f"\n{'='*74}\nSUMMARY")
    ok = [r for r in results if r["status"] == "OK"]
    bad = [r for r in results if r["status"] != "OK"]
    print(f"  captured with verified evidence: {len(ok)}/{len(results)}")
    for r in bad:
        print(f"  REJECTED {r['incident_id']:34} {str(r.get('missing') or r['status'])[:70]}")

    if not args.keep:
        for r in results:
            if r.get("ns"):
                subprocess.Popen(
                    [
                        "kubectl",
                        "--context",
                        CONTEXT,
                        "delete",
                        "namespace",
                        r["ns"],
                        "--wait=false",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
    return 0 if not bad else 2


if __name__ == "__main__":
    sys.exit(main())

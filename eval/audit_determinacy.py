#!/usr/bin/env python3
"""
eval/audit_determinacy.py — is each incident's root cause actually derivable from
its own evidence?

WHY THIS EXISTS
---------------
PAIR-09 shipped under-determined. Its gold marker,
`pod has unbound immediate PersistentVolumeClaims`, is real telemetry and is exclusive
to its member — so `validate_pairs.py` passed it. But that line establishes only that
the claim is unbound, never *why*. The causal line lived on the PVC object and was
never captured. The ground truth over-claimed, models were blamed for it, and the
defect was found only after a model run.

The flaw in the earlier check is circularity: it validated the gold spans *I chose*.
If the chosen marker does not license the label, the check passes anyway.

This audit is independent of the marker list. For each root-cause label it asks a
necessary condition:

    does the captured telemetry contain a token that NAMES THE CAUSE,
    rather than only the symptom?

`StorageClassUnavailable` requires the evidence to mention a storage class — not
merely that a claim is unbound. `CredentialRejected` requires an authentication
failure — not merely that a container exited. A symptom-only match is exactly the
PAIR-09 failure, so it is reported as UNDER-DETERMINED.

The condition is necessary, not sufficient: naming the cause does not guarantee it is
inferable. But every failure it reports is a genuine defect, and it runs before any
API spend.

    export PYTHONPATH=$PWD
    python eval/audit_determinacy.py
"""

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

PAIRS_DIR = REPO / "data" / "pairs"
RESULTS = REPO / "results" / "pairs" / "pair_results.csv"

# For each root cause: tokens that NAME the cause. Derived from Kubernetes semantics
# — what the control plane or runtime emits when that specific thing goes wrong —
# not from the gold markers used to build the dataset.
CAUSE_ANCHORS = {
    "OOMKilled": ["oomkilled", "out of memory", "exit code: 137"],
    "ApplicationPanic": ["traceback", "exception", "panic", "stacktrace"],
    "ConfigMapMissing": ["configmap", "createcontainerconfigerror"],
    "ConfigValueInvalid": ["valueerror", "invalid literal", "parse", "cannot convert"],
    "ImageTagNotFound": ["not found", "manifest unknown", "errimagepull"],
    "RegistryAuthFailure": [
        "denied",
        "unauthorized",
        "failed to authorize",
        "403 forbidden",
        "credential",
    ],
    "UnschedulableInsufficientCPU": ["insufficient cpu", "insufficient memory"],
    "NodeSelectorMismatch": ["node affinity", "didn't match", "node selector"],
    "DNSResolutionFailure": ["bad address", "does not resolve", "not known", "no such host"],
    "ConnectionRefused": ["connection refused", "refused"],
    "LivenessProbeMisconfigured": ["liveness probe failed", "404", "not found"],
    "ApplicationDeadlock": ["timeout", "timed out", "blocked", "exhausted"],
    "SecretMissing": ['secret "', "createcontainerconfigerror", "secret not found"],
    "CredentialRejected": ["authentication failed", "password authentication"],
    "InitContainerFailure": [
        "init containers:",
        "initcontainer",
        "initialized                 false",
    ],
    "PortBindingConflict": ["address in use", "address already in use"],
    "PersistentVolumeClaimMissing": ['persistentvolumeclaim "app-data" not found'],
    "StorageClassUnavailable": ["storageclass", "storage class"],
    "ReadOnlyFilesystem": ["read-only file system", "readonly"],
    "MissingDirectory": ["no such file or directory"],
}

# Tokens that describe the SYMPTOM only. Matching one of these does not make an
# incident decidable — this is precisely how PAIR-09 passed the earlier check.
SYMPTOM_ONLY = [
    "unbound immediate persistentvolumeclaims",
    "failedscheduling",
    "backoff",
    "crashloopbackoff",
    "pending",
    "not ready",
    "restarting failed container",
]


def main():
    print("=" * 84)
    print("  DETERMINACY AUDIT — can each incident's cause be inferred from its evidence?")
    print("=" * 84)

    confusion = {}
    if RESULTS.exists():
        import pandas as pd

        df = pd.read_csv(RESULTS)
        df = df[df.error.isna() | (df.error == "")]
        for inc, g in df.groupby("incident_id"):
            confusion[inc] = (g.correct.mean(), g.predicted_label.mode().iloc[0])

    problems = []
    print(f"\n  {'incident':34} {'root cause':30} {'cause named?':13} observed acc")
    print("  " + "-" * 82)
    for pair_dir in sorted(p for p in PAIRS_DIR.iterdir() if p.is_dir()):
        for member in ("a", "b"):
            d = pair_dir / member
            truth = json.loads((d / "ground_truth.json").read_text())
            label = truth["root_cause_label"]
            telemetry = " ".join(
                (d / f).read_text() for f in ("pod_logs.txt", "describe_output.txt", "events.txt")
            ).lower()

            anchors = CAUSE_ANCHORS.get(label, [])
            hit = [a for a in anchors if a in telemetry]
            named = bool(hit)

            inc_id = truth["incident_id"]
            acc, mode = confusion.get(inc_id, (float("nan"), "-"))
            flag = "yes" if named else "NO"
            acc_s = f"{acc:.2f} ({mode[:22]})" if acc == acc else "-"
            print(f"  {inc_id:34} {label:30} {flag:13} {acc_s}")
            if not named:
                problems.append((inc_id, label, "evidence never names the cause"))
            # A cause anchor that is itself only a symptom token is the PAIR-09 trap.
            elif all(h in SYMPTOM_ONLY for h in hit):
                problems.append((inc_id, label, f"only symptom-level match: {hit}"))

    print("\n" + "=" * 84)
    if problems:
        print(f"  {len(problems)} UNDER-DETERMINED incident(s) — the ground truth is not")
        print("  derivable from the captured evidence. Fix the capture before trusting any")
        print("  model result on these.\n")
        for inc, label, why in problems:
            print(f"    {inc:34} {label:28} {why}")
        return 1
    print("  All incidents name their own cause in captured evidence — none under-determined.")
    print("=" * 84)
    return 0


if __name__ == "__main__":
    sys.exit(main())

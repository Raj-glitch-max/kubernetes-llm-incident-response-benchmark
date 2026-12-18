# k8s-llm-rca-bench

**A counterfactual benchmark for evidence-grounded Kubernetes root-cause analysis (RCA).**

[![Benchmark CI](https://github.com/Raj-glitch-max/kubernetes-llm-incident-response-benchmark/actions/workflows/ci.yml/badge.svg?branch=dev)](https://github.com/Raj-glitch-max/kubernetes-llm-incident-response-benchmark/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

`k8s-llm-rca-bench` evaluates whether LLMs diagnose live Kubernetes failures from captured cluster telemetry (`pod_logs`, `kubectl describe`, cluster events) rather than metadata leakage or majority-class priors. Every claim below is deterministically verifiable offline from committed transcripts and CSVs via `make reproduce` and `make pairs-score`.

---

## Executive Summary

1. **Self-Audit & Retraction of Legacy Headline:** An initial 95-run evaluation appeared to show "Evidence Invariance" (models keeping identical accuracy with telemetry removed) and a 71.0% "Confident Liar" rate. Auditing the harness revealed that `ai/llm_engine.py` leaked `ground_truth_category` into every prompt twice (`alert_name` and `chaos_metadata`) while the original capture script recorded healthy replacement pods (`Restart Count: 0` in 16/16 incidents). Those legacy model claims are **retracted**.
2. **Controlled Isolation of the Leak (`180` calls, `176` scored):** A 2×2 control varying telemetry presence and label leakage independently (`eval/leak_control.py`) shows that on the confound-free incident `INC-013` (`NetworkFailure`), removing the leaked label drops accuracy by **+0.867** (`1.000` → `0.133`), while mean confidence drops to **`0.021`** when both evidence and label are absent.
3. **Counterfactual Minimal Pairs on Live Kubernetes (`10` pairs / `20` incidents, `178` scored calls):** Rebuilding the benchmark on live Kind (`v1.31.2`) minimal pairs (`data/pairs/`)—where pair members share the same symptom `alert_name` and store `ground_truth.json` outside the prompt path—eliminates label leakage and base-rate guessing by construction. Across 3 evaluated models, overall accuracy is **0.989** (vs `0.050` random baseline) and **flip rate is 1.000 on all 10 pairs**.
4. **Surviving Gap — Incomplete Evidence Grounding:** While models diagnose single-cause failures accurately and cite valid telemetry (`0.975–1.000` span precision), **span recall is only `0.480–0.543`**—models cite roughly half of the gold evidence spans supporting their own diagnosis.

---

## 1. Label-Leakage Control (`eval/leak_control.py`)

![Label-leakage control results showing accuracy tracks the leaked label rather than telemetry](figures/leak_control.png)

Using `results/leak_control/leak_control_results.csv` (`180` calls, `176` scored, `4` API/JSON errors; `3` models × `3` incidents × `4` conditions × `5` reps at temperature `0.6`):

| Incident | In 4-Label Enum? | Class | `A_leaked` | `A_deleaked` | `D_leaked` | `D_deleaked` | Leak Effect (`A_lk − A_dlk`) |
|---|---|---|---:|---:|---:|---:|---:|
| `INC-013` `NetworkFailure` | Yes | Minority | `1.000` | `0.133` | `1.000` | `0.000` | **+0.867** |
| `INC-002` `PodCrashLooping` | Yes | Majority (9/16) | `1.000` | `0.867` | `1.000` | `0.600` | `+0.133` |
| `INC-009` `PodOOMKilled` | No | — | `0.077` | `0.000` | `0.133` | `0.000` | `+0.077` |

- **Per-model leak effect on `INC-013`:** `meta/llama-3.1-70b-instruct` **+1.00**, `nvidia/nemotron-3-nano-30b-a3b` **+1.00**, `openai/gpt-oss-20b` **+0.60** (while legacy `Acc(A_leaked) - Acc(D_leaked)` = `0.00` for all three).
- **Confidence calibration:** Mean confidence is `0.908` (`A_leaked`), `0.801` (`A_deleaked`), and **`0.021`** (`D_deleaked`, SD `0.041`). Once the leaked label is removed, models signal ignorance reliably—though `llama-3.1-70b` emits `"Unknown"` (`15/15`) while `nemotron-3-nano-30b` and `gpt-oss-20b` emit majority-class labels at near-zero confidence (`0.027–0.037`).

---

## 2. Counterfactual Incident Pairs (`data/pairs/`)

![Per-pair flip rate and accuracy across all 10 counterfactual pairs](figures/pair_flip_rate.png)

### Design Guarantees (Verified Pre-Inference)

1. **Structural anti-leakage:** Model-visible `metadata.json` carries only `incident_id`, `timestamp`, shared `alert_name`, `namespace`, and `cluster`. Root causes and `gold_evidence_spans` live in `ground_truth.json`, which `eval/run_pairs.py` never opens.
2. **Real cluster telemetry:** `scripts/build_pairs.py` applies manifests on a 2-node Kind `v1.31.2` cluster, isolates each incident in its own namespace, captures `--previous` container logs and dependent-object events, and rejects any build missing expected telemetry spans.
3. **Automated quality gates:** `eval/validate_pairs.py` enforces **83/83** structural/exclusivity/isolation checks; `eval/audit_determinacy.py` enforces **20/20** cause-naming checks (independent of gold spans).

### Per-Model Results (`results/pairs/pair_results.csv`)

Evaluated across `180` calls (`178` scored, `2` errors on `nemotron-3-super-120b-a12b`; `3` reps at temperature `0.0`; 95% CIs cluster-bootstrapped over the 10 pairs via `eval/analyze_pairs.py`):

| Model | n | Accuracy | 95% CI | Pair Acc. | Flip Rate | Span Prec. | Span Recall |
|---|---:|---:|---|---:|---:|---:|---:|
| `nvidia/nemotron-3-super-120b-a12b` | 58 | `1.000` | `[1.00, 1.00]` | `1.000` | `1.000` | `1.000` | `0.480` |
| `openai/gpt-oss-20b` | 60 | `1.000` | `[1.00, 1.00]` | `1.000` | `1.000` | `0.983` | `0.543` |
| `nvidia/nemotron-3-nano-30b-a3b` | 60 | `0.967` | `[0.92, 1.00]` | `0.933` | `1.000` | `0.975` | `0.503` |
| **Overall (20-class balanced, chance = `0.050`)** | **178** | **0.989** | — | — | **1.000** | — | — |

### Pair Coverage (`10` Pairs / `20` Root Causes)

| Pair | Shared Symptom (`alert_name`) | Member A Root Cause | Member B Root Cause |
|---|---|---|---|
| `PAIR-01-crashloop` | `PodCrashLooping` | `OOMKilled` | `ApplicationPanic` |
| `PAIR-02-config` | `PodStartupFailure` | `ConfigMapMissing` | `ConfigValueInvalid` |
| `PAIR-03-imagepull` | `ImagePullFailure` | `ImageTagNotFound` | `RegistryAuthFailure` |
| `PAIR-04-pending` | `PodUnschedulable` | `UnschedulableInsufficientCPU` | `NodeSelectorMismatch` |
| `PAIR-05-network` | `DependencyUnreachable` | `DNSResolutionFailure` | `ConnectionRefused` |
| `PAIR-06-liveness` | `PodCrashLooping` | `LivenessProbeMisconfigured` | `ApplicationDeadlock` |
| `PAIR-07-secret` | `PodStartupFailure` | `SecretMissing` | `CredentialRejected` |
| `PAIR-08-initcontainer` | `PodStartupFailure` | `InitContainerFailure` | `PortBindingConflict` |
| `PAIR-09-volume` | `PodStartupFailure` | `PersistentVolumeClaimMissing` | `StorageClassUnavailable` |
| `PAIR-10-filesystem` | `PodCrashLooping` | `ReadOnlyFilesystem` | `MissingDirectory` |

> **Note on `PAIR-09-volume`:** Early pod-only event capture omitted the PVC-scoped `storageclass.storage.k8s.io "fast-nvme-tier0" not found` event, making `PAIR-09-volume` under-determined (`flip_rate = 0.059`). Collecting dependent-PVC events in `scripts/build_pairs.py` resolved the defect (`1.000` accuracy and `1.000` flip rate in the committed dataset).

### Novel-Category Boundary Check (`results/novel_category_combined.csv`)

On `3` authored incidents with unseen category names (`NOV-001`..`NOV-003`) across `4` models (`n = 1` per cell, temp `0.2`), mean Evidence Contribution Score (`Acc_A - Acc_D`) is **+0.96** (`12/12` runs > `0`). Caveat: raw transcripts were not persisted for 3 of 4 models, and Mistral-7B (`results/novel_category_results.csv`) hit the `OOMKilled` distractor (`fell_for_distractor = 1`) on `NOV-002`.

---

## 3. Reproducibility & Verification

### Offline Verification (No API Key, No Cluster)

```bash
git clone https://github.com/Raj-glitch-max/kubernetes-llm-incident-response-benchmark.git
cd kubernetes-llm-incident-response-benchmark
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

make test             # 13 unit & anti-leakage regression tests (pytest)
make pairs-validate   # 83 structural checks + 20 determinacy checks on data/pairs/
make pairs-score      # Re-score stored pair transcripts and print metric tables
make reproduce        # Re-verify 37 claims across legacy, control, and pair CSVs
make figure           # Regenerate figures/leak_control.png and figures/pair_flip_rate.png
```

### Live Cluster & Inference (Optional)

```bash
cp .env.example .env                      # Set NVIDIA_API_KEY, OPENAI_API_KEY, or ANTHROPIC_API_KEY
python3 scripts/check_env.py --offline    # Check Python, packages, and .env (omit --offline to probe NIM)

# Evaluate a single incident (uses mock output if no key is configured)
make eval INCIDENT=INC-001 MODEL=nvidia-llama

# Rebuild all 10 counterfactual pairs on a local 2-node Kind cluster
kind create cluster --config infra/kind/cluster.yaml
make pairs-build
```

`ai/llm_engine.py` strips all `LABEL_LEAK_FIELDS` (`ground_truth_category`, `chaos_type`, `chaos_scenario`, `root_cause_category`) and neutralizes `alert_name` across OpenAI, Anthropic, and NVIDIA NIM callers; `eval/test_evaluate.py` enforces this in CI.

---

## 4. Architecture & Repository Layout

```text
Fault Injection (infra/*.sh / build_pairs.py)
  -> Isolated Telemetry Capture (pod_logs + describe + scoped/dependent events)
  -> De-Leaked Inference (ai/llm_engine.py / eval/run_pairs.py)
  -> Deterministic Scoring & Grounding Audit (eval/run_benchmark.py / score_pair_transcripts.py)
```

```text
.
├── ai/                  # LLM callers (ai/llm_engine.py), output schema, system prompts
├── data/
│   ├── incidents/       # 16 legacy EKS captures (INC-000..INC-015, retained for audit)
│   └── pairs/           # 10 counterfactual incident pairs (PAIR-01..PAIR-10)
├── docs/
│   └── AUDIT.md         # Full audit log, retracted claims, and provenance notes
├── eval/                # Scorers, leak control, pair validation, determinacy audit, tests
├── figures/             # leak_control.png and pair_flip_rate.png
├── infra/               # Kind cluster config, target-app deployment, 8 chaos bash scripts
├── paper/
│   └── paper_draft.md   # Reconciled technical manuscript
├── results/
│   ├── leak_control/    # 180-call 2x2 control CSV + raw transcripts
│   ├── pairs/           # 180-call pair CSV + raw transcripts
│   ├── main_results.csv # Legacy 95-run CSV (retained for reproduce.py audit checks)
│   └── novel_category_*.csv
└── scripts/             # build_pairs.py, capture_incident.sh, check_env.py
```

Further detail: [`paper/paper_draft.md`](paper/paper_draft.md) | [`docs/AUDIT.md`](docs/AUDIT.md) | [`results/leak_control/README.md`](results/leak_control/README.md)

---

## 5. Known Limitations

- **Model coverage:** `results/pairs/pair_results.csv` covers 3 open-weights models at temperature `0.0`; commercial frontier models (`gpt-4-turbo`, `claude-3-sonnet`) have not yet been run on `data/pairs/`. Three of six legacy NIM endpoints (`z-ai/glm4.7`, `mistralai/mistral-7b-instruct-v0.3`, `meta/llama-3.3-70b-instruct`) are no longer servable (410/404/timeout).
- **Task ceiling:** Single-cause pairs yield `0.967–1.000` accuracy across the 3 tested models. Multi-cause faults and ambiguous/noisy telemetry are required to separate stronger models.
- **Snapshot scope:** Models inspect static point-in-time dumps rather than issuing interactive `kubectl` queries or reading Prometheus metrics.
- **Legacy dataset:** `data/incidents/` (`INC-000`–`INC-015`) still holds the un-re-captured EKS snapshots (`Restart Count: 0`).
- **Novel-category transcripts:** Raw API responses were not persisted for 3 of 4 models in `results/novel_category_combined.csv`.
- **Authorship:** Built and audited by Raj Patil with AI coding assistance (Claude Code); no external peer review has been conducted yet.

## Citation & License

See [`CITATION.cff`](CITATION.cff). Released under the [MIT License](LICENSE).

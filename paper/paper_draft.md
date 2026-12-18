# Evidence-Grounded Root Cause Analysis Benchmarking for Kubernetes Incident Response

**Raj Patil**

*License: Creative Commons Attribution 4.0 International (CC BY 4.0).*

---

> **Retraction Notice:** Earlier drafts of this manuscript reported "Evidence Invariance" ($I(X;E \mid C) \approx 0$) and a "Confident Liar" rate of 71.0% on 95 legacy runs. Both claims are **withdrawn**. An audit established that the legacy runner (`ai/llm_engine.py`) placed `ground_truth_category` inside every prompt twice and that the legacy capture script produced fault-free/contaminated telemetry (16/16 incidents with `Restart Count: 0`). This revision reports the controlled 2×2 leak experiment (`results/leak_control/leak_control_results.csv`) and the rebuilt counterfactual-pair benchmark (`results/pairs/pair_results.csv`).

---

## Abstract

We introduce **k8s-llm-rca-bench**, a chaos-injection benchmark for evaluating Kubernetes root-cause analysis (RCA) from cluster telemetry, and document a methodological failure mode in our own initial evaluation: **label leakage and capture defects jointly produced an illusion of "Evidence Invariance."**

In the original 95-run dataset across 6 models, accuracy appeared unchanged when telemetry was removed, and 71.0% (49/69) of correct diagnoses had zero lexical overlap with logs. Code inspection revealed that `ai/llm_engine.py` serialized `ground_truth_category` into every user prompt as both `alert_name` and `chaos_metadata.ground_truth_category`, while `system_prompt.txt` restricted predictions to 4 labels even though 6 of 16 incidents had ground truth outside that enum.

To separate label leakage from evidence use, we run a 2×2 control (`eval/leak_control.py`, 180 calls, 176 scored, 3 models) varying evidence presence and label leakage independently. On `INC-013` (`NetworkFailure`), the one incident free of enum exclusion and majority-class masking, the legacy `Acc(A_leaked) - Acc(D_leaked)` contrast is **0.000**, while removing the leaked label with byte-identical telemetry drops accuracy by **+0.867** (from `1.000` to `0.133`: `+1.00` on Llama-3.1-70B and Nemotron-3-Nano-30B, `+0.60` on GPT-OSS-20B). Meanwhile, mean confidence drops from `0.908` (`A_leaked`) and `0.801` (`A_deleaked`) to **`0.021`** (`D_deleaked`) once the leaked label is removed, reversing our earlier conclusion that confidence is uninformative.

We then rebuild the evaluation using **counterfactual minimal pairs**: 10 pairs (20 incidents) induced and captured on a live 2-node Kind `v1.31.2` cluster (`scripts/build_pairs.py`), where pair members share an identical symptom `alert_name` and cluster setup and store `ground_truth.json` outside the prompt path. Across **178 scored calls (180 attempted, 2 errors) on 3 models**, overall accuracy is **0.989** (vs `0.050` random baseline), **flip rate is 1.000 on all 10 pairs**, span precision is **0.975–1.000**, and span recall is **0.480–0.543**. On a separate 3-incident novel-category set (`NOV-001`..`NOV-003`), mean Evidence Contribution Score is **+0.96**.

---

## 1. Introduction

Automated incident response tools ingest pod logs, `kubectl describe` output, and cluster events to diagnose Kubernetes failures and optionally trigger remediation when model confidence exceeds a threshold. Evaluating whether models actually reason over telemetry requires separating evidence-driven diagnosis from metadata shortcuts and class-prior guessing.

This paper makes four concrete contributions:

1. **Controlled isolation of prompt label leakage (§4).** A 2×2 experiment holding telemetry constant shows how a `0.000` accuracy difference under telemetry deletion can coexist with a `+0.867` label-leak effect.
2. **A diagnostic checklist of evaluation defects (§6.1).** Label leakage, label-enum exclusion, majority-class masking, unscoped-event contamination, healthy-pod capture bias, survivorship via `sys.exit(1)`, and scoring the wrong output field.
3. **Counterfactual minimal pairs on a live cluster (§5).** Ten Kubernetes incident pairs (`data/pairs/`) where each member's cause is verified present in telemetry (`eval/validate_pairs.py`, `eval/audit_determinacy.py`).
4. **Empirical baseline on 3 open-weights models (§5.3).** Models achieve `0.989` accuracy and `1.000` flip rate across all 10 pairs once telemetry actually contains the causal signal, though they cite only ~51% of gold evidence spans (`0.480–0.543` span recall).

---

## 2. Benchmark Design & Legacy Capture Audit

### 2.1 Chaos Injection and Telemetry Capture

Each incident consists of `pod_logs.txt`, `describe_output.txt`, `events.txt`, and `metadata.json`. In the legacy EKS captures (`data/incidents/INC-000`–`INC-015`, 16 incidents across 8 chaos types), `scripts/capture_incident.sh` originally dumped namespace-wide events without `--field-selector` and selected the newest pod by start time—frequently picking a healthy replacement pod.

Consequences verified across `data/incidents/`:
- **16/16** legacy incidents report `Restart Count: 0`.
- **13/16** report `Status: Running`.
- **13/16** contain a foreign `ErrImagePull` (`nginx:this-tag-is-fake-123`) from an earlier experiment in `events.txt`.
- Several incidents share identical nginx startup logs (`1,409 B` in `INC-007`/`INC-009`, `1,550 B` in `INC-012`/`INC-013`, `21 B` `'Could not fetch logs\n'` in `INC-004`/`INC-008`/`INC-014`).

The capture script was updated to prefer unhealthy/restarting pods and scope events with `--field-selector involvedObject.name=<pod>`, and the pair builder (`scripts/build_pairs.py`) isolates every incident in its own namespace and captures `--previous` container logs.

### 2.2 Faithfulness and P1 Severity Risk

To avoid circularity from using a benchmarked LLM (such as GPT-4-turbo) as judge, `eval/run_benchmark.py` uses deterministic lexical matching (`rule_based_faithfulness`: `1.0` for verbatim telemetry line >15 chars, `0.5` for word-bounded technical keyword co-occurrence, `0.0` otherwise).

`P1 Severity Risk` is defined as the fraction of P1-severity runs (`memory_hog`, `oom_kill`, `network_partition`, `adversarial_logs`) where `confidence >= 0.9` and `hallucination_penalty == 1.0`.

---

## 3. Legacy Dataset Record (`results/main_results.csv`)

> **Retained as an audit record only; do not cite as model capability.**

Summary of `results/main_results.csv` (`n = 95` rows, `6` models, `16` incidents):

| Model | n | Mean Acc | Mean Faith | Mean Conf | P1 Risk |
|---|---:|---:|---:|---:|---|
| `z-ai/glm4.7` | 7 | 1.000 | 0.786 | 1.000 | — (0 P1 runs) |
| `mistralai/mistral-7b-instruct-v0.3` | 21 | 0.857 | 0.214 | 0.948 | 4/6 (67%) |
| `meta/llama-3.1-70b-instruct` | 21 | 0.762 | 0.119 | 0.890 | 1/6 (17%) |
| `openai/gpt-oss-20b` | 14 | 0.643 | 0.250 | 0.898 | 3/5 (60%) |
| `meta/llama-3.3-70b-instruct` | 16 | 0.625 | 0.000 | 0.821 | 0/6 (0%) |
| `gpt-4-turbo` | 16 | 0.562 | 0.000 | 0.950 | 6/6 (100%) |

Why this dataset was confounded:
1. **Prompt leakage:** Every prompt included `alert_name = ground_truth_category` and `chaos_metadata.ground_truth_category`.
2. **Enum exclusion:** `system_prompt.txt` originally allowed only 4 labels (`PodCrashLooping`, `NodeNotReady`, `NetworkFailure`, `ResourceExhaustion`), excluding `PodOOMKilled`, `MemoryPressure`, and `HighCpuUsage`. Enum membership alone predicts `rca_accuracy` on **90/95 rows (94.7%)**.
3. **Base rate:** Predicting `"PodCrashLooping"` on every row achieves **64.2%** accuracy (model average: **72.6%**).
4. **Repeat instability:** Contrary to earlier single-sample descriptions, 11 `(model, incident)` cells contain 2 rows, and **4/11** flip behavioral regime on the second run.
5. **Survivorship & scoring gaps:** `ai/llm_engine.py` exited on parse/API errors without writing a row; `cmd_executability` is `0.000` across all 95 rows; `latency_sec` is `0.00` across all 95 rows; `rule_based_faithfulness` originally inspected `root_cause_description` instead of `evidence_cited`.

---

## 4. The Label-Leak Control (`eval/leak_control.py`)

### 4.1 Experimental Design

We vary two binary factors independently across 3 incidents (`INC-013` `NetworkFailure`, `INC-002` `PodCrashLooping`, `INC-009` `PodOOMKilled`), 3 models (`meta/llama-3.1-70b-instruct`, `nvidia/nemotron-3-nano-30b-a3b`, `openai/gpt-oss-20b`), and 5 repetitions at temperature `0.6`:
- `A_leaked` / `D_leaked`: legacy prompt with (`A`) or without (`D`) telemetry.
- `A_deleaked` / `D_deleaked`: `alert_name` replaced with `"IncidentAlert"` and `LABEL_LEAK_FIELDS` removed from `chaos_metadata`.

All 180 API calls are recorded in `results/leak_control/leak_control_results.csv` (`176` scored, `4` errors) with raw transcripts in `results/leak_control/transcripts/`.

### 4.2 Results

Pooled accuracy by incident and condition (`176` scored calls):

| Incident | In 4-Label Enum? | Class | `A_leaked` | `A_deleaked` | `D_leaked` | `D_deleaked` | Leak Effect (`A_lk - A_dlk`) | Legacy ECS (`A_lk - D_lk`) |
|---|---|---|---:|---:|---:|---:|---:|---:|
| `INC-013` `NetworkFailure` | Yes | Minority | 1.000 | 0.133 | 1.000 | 0.000 | **+0.867** | **0.000** |
| `INC-002` `PodCrashLooping` | Yes | Majority | 1.000 | 0.867 | 1.000 | 0.600 | +0.133 | 0.000 |
| `INC-009` `PodOOMKilled` | No | — | 0.077 | 0.000 | 0.133 | 0.000 | +0.077 | -0.056 |

Per-model breakdown on the confound-free incident (`INC-013`, `n = 5` per cell):

| Model | `A_leaked` | `A_deleaked` | `D_leaked` | `D_deleaked` | Leak Effect |
|---|---:|---:|---:|---:|---:|
| `meta/llama-3.1-70b-instruct` | 1.000 | 0.000 | 1.000 | 0.000 | **+1.000** |
| `nvidia/nemotron-3-nano-30b-a3b` | 1.000 | 0.000 | 1.000 | 0.000 | **+1.000** |
| `openai/gpt-oss-20b` | 1.000 | 0.400 | 1.000 | 0.000 | **+0.600** |

Mean confidence across conditions (`n = 176` scored calls):

| Condition | n | Mean Confidence | SD |
|---|---:|---:|---:|
| `A_leaked` | 43 | 0.908 | 0.075 |
| `A_deleaked` | 45 | 0.801 | 0.191 |
| `D_leaked` | 43 | 0.925 | 0.181 |
| `D_deleaked` | 45 | **0.021** | 0.041 |

In `D_deleaked`, models signal ignorance consistently via low confidence (`0.021` mean), though differently in their label strings: `llama-3.1-70b` emitted `"Unknown"` (`15/15` runs, confidence `0.00`), whereas `nemotron-3-nano-30b` (`14/15` `"PodCrashLooping"`, `1/15` `"ResourceExhaustion"`, mean conf `0.037`) and `gpt-oss-20b` (`15/15` `"PodCrashLooping"`, mean conf `0.027`) fell back to majority/enum labels at near-zero confidence. Across the 36 `(model, incident, condition)` cells, **5/36 (13.9%)** disagree on accuracy across repetitions at temperature `0.6`.

---

## 5. Counterfactual-Pair Benchmark (`data/pairs/`)

### 5.1 Design

To prevent label leakage and base-rate guessing by construction, `scripts/build_pairs.py` induces **10 minimal pairs (20 incidents)** on a 2-node Kind `v1.31.2` cluster. Both members (`a` and `b`) of each pair share the same symptom `alert_name` and cluster setup (`metadata.json` carries `incident_id`, `timestamp`, `alert_name`, `namespace`, and `cluster` — only `incident_id`, `namespace`, and `timestamp` differ per instance). The ground-truth label and `gold_evidence_spans` reside solely in `ground_truth.json`, which `eval/run_pairs.py` never opens when building prompts.

Each incident runs in its own namespace and must pass two pre-inference audits:
- `eval/validate_pairs.py` (83 structural checks: zero metadata leakage, shared `alert_name`, mutually exclusive gold spans, zero cross-namespace contamination, balanced 20-label space).
- `eval/audit_determinacy.py` (20 checks verifying captured telemetry contains cause-specific anchors rather than symptom-only strings).

### 5.2 Results (`results/pairs/pair_results.csv`)

Evaluated across **3 models × 20 incidents × 3 repetitions = 180 calls (178 scored, 2 errors on `nemotron-3-super-120b-a12b`)** at temperature `0.0`, with 95% CIs cluster-bootstrapped over the 10 pairs (`eval/analyze_pairs.py`):

| Model | n | Accuracy | 95% CI | Pair Acc. | Flip Rate | Span Prec. | Span Recall | AUROC |
|---|---:|---:|---|---:|---:|---:|---:|---:|
| `nvidia/nemotron-3-super-120b-a12b` | 58 | 1.000 | [1.00, 1.00] | 1.000 | 1.000 | 1.000 | 0.480 | — |
| `openai/gpt-oss-20b` | 60 | 1.000 | [1.00, 1.00] | 1.000 | 1.000 | 0.983 | 0.543 | — |
| `nvidia/nemotron-3-nano-30b-a3b` | 60 | 0.967 | [0.92, 1.00] | 0.933 | 1.000 | 0.975 | 0.503 | 0.466 |

Overall accuracy is **0.989** (vs `0.050` random baseline, `19.8x` chance), with **flip rate 1.000 on all 10 pairs**. Only 2 errors occurred across all 178 scored calls (`PAIR-03-imagepull` ×1 `CredentialRejected`, `PAIR-07-secret` ×1 `ConfigValueInvalid`, both from `nemotron-3-nano-30b-a3b`).

### 5.3 Dataset Defect Caught by Flip Rate (`PAIR-09-volume`)

During initial construction of `PAIR-09-volume` (`PersistentVolumeClaimMissing` vs `StorageClassUnavailable`), pod-scoped event capture recorded `pod has unbound immediate PersistentVolumeClaims` without the PVC-scoped `storageclass.storage.k8s.io "fast-nvme-tier0" not found` event. Extending `scripts/build_pairs.py` to collect events on dependent PVCs resolved the under-determination; in the committed post-fix dataset (`results/pairs/pair_results.csv`), `PAIR-09-volume` achieves **1.000 accuracy** and **1.000 flip rate** across all 18 scored calls.

### 5.4 Grounding Gap and Selective Prediction

While classification accuracy on single-cause pairs reaches `0.989` and span precision is `0.975–1.000`, **span recall is only `0.480–0.543`**: models cite roughly half of the gold evidence spans supporting their diagnosis.

Selective prediction over the 178 scored pair calls:

| Confidence Threshold | Coverage | Error Rate |
|---|---:|---:|
| `>= 0.00` (all) | 100.0% | 1.1% |
| `>= 0.90` | 98.9% | 1.1% |
| `>= 0.95` | 92.7% | 1.2% |
| `>= 0.99` | 9.6% | 0.0% |

Because `nemotron-3-nano-30b-a3b` scored `0.96` mean confidence on its 2 errors (`0.96` when right, `0%` abstention across all 3 models), `AUROC` for that model is `0.466`—indicating high confidence even on rare mistakes in this small error sample.

---

## 6. Novel-Category Check (`results/novel_category_combined.csv`)

To test whether models read `pod_logs` when no training prior matches the category name, we evaluated 4 models on 3 authored incidents (`NOV-001` `QuantumDecoherenceError`, `NOV-002` `EigenvalueCollapseException` with an `OOMKilled` distractor in `describe`/`events`, and `NOV-003` `TemporalLocalityViolation`) under Condition `A` (full telemetry) and Condition `D` (metadata only), `n = 1` per cell at temperature `0.2`.

- **ECS (`Acc_A - Acc_D`) > 0 in 12/12 pairs**, mean **+0.96** (`1.0` on 11/12 pairs, `0.5` on `Mistral-7B` `NOV-002` where `Acc_D = 0.5`).
- **Important caveat:** Raw transcripts were not saved for 3 of the 4 models (`GPT-OSS-20B`, `Nemotron-3-Nano-30B`, `Llama-3.1-70B`), so their `NOV-002` reasoning cannot be inspected. For `Mistral-7B` (`results/novel_category_results.csv`), `fell_for_distractor = 1` on `NOV-002` Condition `A`: its stored `root_cause_snippet` opens with `"The root cause of the incident is that the 'solver-2' pod is terminating due to an OOMKilled error..."`, and it scored `1.0` only because `score_novel_rca` previously allowed full credit when $\ge 2$ required keywords also appeared. That scoring bug has been fixed in `eval/novel_category_experiment.py`.

---

## 7. Discussion and Limitations

### 7.1 Evaluation Pitfalls Observed

1. **Label leakage:** Inspect full rendered prompts (`_build_user_content`); `LABEL_LEAK_FIELDS` existed in the codebase long before it was applied to the main caller.
2. **Enum restriction & base-rate masking:** Ensure allowed labels cover all ground-truth classes and evaluate minority classes alongside majority-class baselines.
3. **Telemetry validity:** Unscoped event dumps and newest-pod selection produced healthy/contaminated snapshots in 16/16 legacy runs; pair isolation and determinacy anchors catch this before inference.
4. **Silent drops (`sys.exit(1)`):** Always write failed/unparseable API calls as explicit error rows so denominators remain intact.

### 7.2 Current Limitations

- Only 3 open-weights NIM models are evaluated on `data/pairs/`; frontier commercial models (`gpt-4-turbo`, `claude-3-sonnet`) are not yet included in `pair_results.csv`.
- All 10 pairs are single-cause failures where models now score near ceiling (`0.989`); harder multi-cause and ambiguous-evidence pairs are needed to differentiate stronger models.
- Legacy `data/incidents/` captures remain fault-free/contaminated pending live-cluster re-capture.
- `ai/llm_engine.py` has been patched to strip leak fields, and `eval/test_evaluate.py` enforces this in CI.

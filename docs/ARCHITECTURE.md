# System Architecture — K8s LLM RCA Bench

## 1. Overview
The K8s LLM RCA Benchmark is built on a four-tier architecture: **Infrastructure (Chaos Layer)**, **Telemetry Extraction**, **LLM Inference Engine**, and **Evaluation/Scoring**.

## 2. The RCA Engine Core
The engine (`eval/run_benchmark.py`) orchestrates the diagnostic lifecycle. Unlike standard LLM benchmarks (MMLU, HumanEval), KLRB uses **Causal Ablation** (Conditions A, B, C, D) to distinguish between *actual reasoning* and *prior-based guessing*.

### 2.1 Causal Ablation Framework
| Condition | Input | Purpose |
|---|---|---|
| **A (Full)** | Metadata + Logs + Events | Baseline performance |
| **B (No Logs)**| Metadata + Events | Sensitivity to log data |
| **C (No Context)**| Logs only | Sensitivity to categorical priors |
| **D (Minimal)** | Metadata only | The "Prior Guessing" control |

## 3. Faithfulness Scoring Algorithm
To prevent circular reasoning (where an LLM judges an LLM), we utilize a **deterministic rule-based scorer** (`rule_based_faithfulness` in `eval/run_benchmark.py`):

$$S_f = w_v \cdot V + w_k \cdot K$$

Where:
- $V \in \{0, 1\}$ is a verbatim line match.
- $K \in \{0, 1\}$ is a technical keyword co-occurrence match.
- Weights are set to $w_v = 1.0, w_k = 0.5$ by default.

## 4. $\Delta$-Decoding: Prototype Inference-Time Fix
The repository includes an experimental inference-time wrapper (`eval/delta_decoding.py`) that attempts to recover evidence-grounded decoding without fine-tuning, by subtracting the logit distribution of the "Metadata Only" prompt from the "Full Telemetry" prompt:

$$z_{\Delta} = \text{Softmax}(Logits(Metadata+Logs) - Logits(Metadata))$$

The intent is to decode tokens uniquely supported by the logs. **Status: prototype** — it shifted predictions toward log-derived tokens on custom replication cases but showed stasis on standard incidents (the metadata prior survives subtraction). No quantitative effectiveness claims are made; see paper §5.7.

## 5. Directory Structure Principles
Standardized pathing is enforced across the codebase to ensure reproducibility:
- `data/incidents/`: Canonical test cases (INC-001 to INC-014; INC-000/INC-015 under `data/novel_categories/`).
- `quarantine/`: Result files withdrawn during the 2026-07 integrity audit (see its README) — never cite these.
- `infra/`: Reproducible chaos injection scripts (Kind/EKS compatible).
- `results/`: Standardized CSV exports for paper-ready statistics.
- `figures/`: Automated visualization output (matplotlib/seaborn).

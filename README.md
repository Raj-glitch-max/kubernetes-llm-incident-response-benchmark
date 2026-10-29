# k8s-llm-rca-bench (KLRB)

A chaos-injection benchmark for Kubernetes root-cause analysis that measures whether LLMs actually read telemetry evidence or pattern-match metadata. The original headline finding ("Evidence Invariance") was retracted after discovering the prompt leaked the answer label.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Benchmark CI](https://github.com/Raj-glitch-max/kubernetes-llm-incident-response-benchmark/actions/workflows/ci.yml/badge.svg?branch=dev)](https://github.com/Raj-glitch-max/kubernetes-llm-incident-response-benchmark/actions/workflows/ci.yml)

---

## Retraction Notice

**The original claim:** Across 95 runs and 6 models, accuracy was unchanged when all telemetry was blanked ("Evidence Invariance", I(X;E|C) ≈ 0), and 71% of correct diagnoses had zero traceable grounding ("Confident Liar" effect).

**Why it was wrong:** `ai/llm_engine.py` placed the ground-truth answer into every prompt twice — once as `alert_name`, once inside `chaos_metadata` as a field literally named `ground_truth_category` — and then scored the model on reproducing that string. Accuracy was a copy-fidelity metric, not an RCA metric.

**Status:** Withdrawn. The claim measured a property of the benchmark harness, not of the models.

**Evidence:** See the Data Integrity Statement in [`paper/paper_draft.md`](paper/paper_draft.md#data-integrity-statement), the controlled 2×2 experiment in [`results/leak_control/`](results/leak_control/README.md), and the reproduction script `make reproduce`.

**Replacement approach:** A preregistered, held-out evaluation using counterfactual minimal pairs on a live cluster — where the answer cannot leak because the two incidents share identical metadata and differ only in root cause — is being developed in a separate project (AISRE, to be published at github.com/Raj-glitch-max/AISRE).

---

## What It Measures and How

KLRB injects real Kubernetes faults (pod kill, OOM, CPU stress, network partition, etc.) into a live cluster, captures the resulting telemetry (pod logs, `kubectl describe`, cluster events), feeds it to an LLM, and scores the diagnosis against ground truth fixed at injection time.

```
┌─────────────────┐    ┌──────────────────┐    ┌─────────────────┐    ┌──────────────────┐
│ Chaos Injection │───▶│ Telemetry Capture│───▶│  LLM Inference  │───▶│ Deterministic    │
│ (infra/*.sh)    │    │ (capture_incident│    │ (ai/llm_engine) │    │ Scoring          │
│ Kind or EKS     │    │  .sh)            │    │                 │    │ (eval/run_bench- │
└─────────────────┘    └──────────────────┘    └─────────────────┘    │  mark.py)        │
                                                                        └──────────────────┘
```

**Key design elements:**
- **Ground truth set before inference** — `metadata.json` written at capture time, never post-hoc.
- **Deterministic scoring** — no LLM judge (avoids circularity when the judge is also a subject).
- **Two benchmark generations:**
  1. **Legacy (incidents INC-000–INC-015)** — 16 incidents, confounded by prompt leak and capture defects. Retained as a record; do not cite for model behaviour.
  2. **Counterfactual pairs (data/pairs/)** — 10 pairs / 20 incidents induced and captured on a live Kind v1.31.2 cluster. Each pair shares a symptom and metadata; only the root cause and its evidence differ. The pairing *is* the control — no ablation needed.

---

## What Is Verified Now

| Claim | How to Re-derive | Source File |
|-------|------------------|-------------|
| Legacy dataset: 95 runs, 6 models, 16 incidents | `make reproduce` | `results/main_results.csv` |
| Constant-answer baseline ("PodCrashLooping") = 64.2% | `make reproduce` | `results/main_results.csv` |
| Enum membership predicts accuracy on 90/95 rows (94.7%) | `make reproduce` | `results/main_results.csv` |
| Capture defect: 16/16 incidents show Restart Count: 0; 13/16 carry foreign ErrImagePull | `make reproduce` | `data/incidents/*/describe_output.txt`, `events.txt` |
| Leak control: 255 scored calls, 3 models, leak effect +0.70 to +1.00 on INC-013 | `make leak-control` | `results/leak_control/pooled_results.csv` |
| Confidence mean: label present 0.90, evidence only 0.79, neither 0.02 | `make reproduce` | `results/leak_control/pooled_results.csv` |
| Counterfactual pairs: 10 pairs / 20 incidents captured on live Kind v1.31.2 | `make pairs-validate` (83 checks) | `data/pairs/` |
| Pair benchmark: accuracy 0.989, flip rate 1.000 on all 10 pairs (after fixes) | `make pairs-score` | `results/pairs/pair_results.csv` |
| Span precision 0.98–1.00, span recall ~0.51 | `make pairs-score` | `results/pairs/pair_results.csv` |
| Novel-category ECS mean +0.96 (12/12 runs > 0) | `make reproduce` | `results/novel_category_combined.csv` |

**Not re-run since the fix:**
- Legacy 4-condition ablation (A/B/C/D) — stored grid was 64 byte-identical rows; quarantined.
- Cross-domain replication — 0% accuracy in both conditions; quarantined.
- distilgpt2 Integrated Gradients probe — inconclusive on non-instruct 82M model; retracted.
- Bayesian violation / RLHF experiments — no surviving data files; claims withdrawn.
- Re-capture of all 16 legacy incidents with fixed script — needs live cluster.
- Seeded re-run of legacy grid at ≥5 samples/cell — needs live cluster + API budget.

---

## Quickstart

```bash
git clone https://github.com/Raj-glitch-max/kubernetes-llm-incident-response-benchmark.git
cd kubernetes-llm-incident-response-benchmark
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # add NVIDIA_API_KEY for NIM models
make doctor                   # verify deps, API key, cluster access
```

### Run One Scenario on Kind (No API Key Required for Dry Run)

```bash
# Inject a crash-loop fault
make chaos SCENARIO=crash_loop

# Capture telemetry (creates data/incidents/INC-XXX/)
make capture INCIDENT=INC-001 SCENARIO=crash_loop CATEGORY=PodCrashLooping

# Evaluate with a model (mocks response if no API key)
make eval INCIDENT=INC-001 MODEL=nvidia-llama
```

### Verification Commands (No Cluster, No API Key)

```bash
make reproduce          # Verifies every number in this README and the paper
make pairs-validate     # 83 structural checks on the pair dataset
make leak-control       # Regenerates 2×2 control tables from stored transcripts
make pairs-score        # Re-scores stored pair transcripts, prints full metrics
```

---

## Known Limitations

| Limitation | Impact |
|------------|--------|
| **Sample size** | Legacy: 95 runs, 1 sample/cell at temp 0.6. Pairs: 178–388 calls, 3 reps. No error bars on legacy results. |
| **Number of scenarios** | Legacy: 8 chaos types, 16 incidents. Pairs: 10 failure modes (single-cause only). |
| **Providers tested** | NVIDIA NIM (primary), OpenAI, Anthropic. 3 of 6 legacy models no longer callable (404/410/timeout). |
| **Prompt leak unfixed in main path** | `ai/llm_engine.py` still sends `ground_truth_category` in prompts. Only `eval/leak_control.py` strips it. New `make eval` runs will leak. |
| **Faithfulness scorer reads wrong field** | `rule_based_faithfulness` scores `root_cause_description`, not `evidence_cited` (the field the prompt asks for verbatim quotes in). |
| **Legacy telemetry not re-captured** | Fixed capture script exists; 16 legacy incidents still have fault-free logs. Needs live cluster. |
| **No third-party review** | Single-author project; no external audit of methodology or results. |
| **EKS unverified** | Pair builds tested on Kind v1.31.2 only. No EKS runs in committed data. |

---

## Next (Honest Roadmap)

1. **Fix the prompt builder** — strip `ground_truth_category` and `chaos_type` from `chaos_metadata` in `ai/llm_engine.py`; widen the label enum beyond 4 categories.
2. **Re-capture legacy incidents** — run fixed `scripts/capture_incident.sh` on a live cluster; re-run grid at ≥5 samples/cell with raw transcripts persisted.
3. **Expand novel-category set** — from 3 to 15–20 fabricated incidents (the only arm where the answer lives only in logs and cannot leak via metadata).

---

## Contributing

Issues and PRs welcome. See `CONTRIBUTING.md` (if present) or open an issue for discussion.

## License

MIT License — see `LICENSE` file.
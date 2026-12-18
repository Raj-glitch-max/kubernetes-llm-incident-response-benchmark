# KLRB Technical Audit & Provenance Log

This document records the defects uncovered during internal audits of `k8s-llm-rca-bench`, the fixes applied, and which results are valid versus withdrawn.

---

## 1. Authorship & Provenance

- **Author:** Raj Patil (sole active maintainer).
- **AI Assistance:** Initial scaffolding and parts of the July–August 2026 audits were written with Claude Code. Earlier commits (`91cbb45`, `52a9c25`) removed scaffold references to inactive collaborators so repository metadata reflects current responsibility.

---

## 2. Retracted Legacy Claims (`results/main_results.csv`, 95 runs)

| Former Claim | Why Withdrawn | Verified Status |
|---|---|---|
| "Evidence Invariance" (`Acc_full - Acc_blank ≈ 0`) | `ai/llm_engine.py` injected `ground_truth_category` into every prompt twice (`alert_name` and `chaos_metadata`), so accuracy measured copying the prompt rather than reading telemetry. | **Withdrawn** (`eval/leak_control.py` demonstrates leak effect `+0.867` on `INC-013`). |
| "Confident Liar" (71.0% of correct diagnoses ungrounded) | All 16 legacy captures in `data/incidents/` had `Restart Count: 0`, 13/16 had `Status: Running`, and 13/16 carried another experiment's `ErrImagePull` (`nginx:this-tag-is-fake-123`). | **Withdrawn** (capture defect, not model behavior). |
| Model ranking & "inverse safety profile" | `system_prompt.txt` restricted answers to 4 labels while 6/16 incidents used labels outside that enum; enum membership predicted `90/95` (`94.7%`) outcomes, and a constant `"PodCrashLooping"` guess scored `64.2%`. | **Withdrawn**. |
| 4-condition ablation, cross-domain pilot, `distilgpt2` IG probe, Bayesian violation, RLHF test, Δ-decoding | Quarantined or removed: 64-row ablation CSV was byte-identical `(1,0,0,1)` tuples; cross-domain had `0%` accuracy everywhere; `distilgpt2` failed its `<10%` attribution threshold (48.8% vs 51.2%); Bayesian/RLHF/Δ-decoding lacked valid un-leaked data. | **Removed**. |

---

## 3. Verified Current Artifacts

1. **2×2 Label-Leak Control (`results/leak_control/leak_control_results.csv`):**
   - 180 API calls (176 scored, 4 errors) across 3 models (`meta/llama-3.1-70b-instruct`, `nvidia/nemotron-3-nano-30b-a3b`, `openai/gpt-oss-20b`), 3 incidents (`INC-002`, `INC-009`, `INC-013`), 4 conditions, 5 reps at temperature `0.6`.
   - On `INC-013` (`NetworkFailure`, neither majority class nor outside enum): `A_leaked = 1.000`, `A_deleaked = 0.133`, `D_leaked = 1.000`, `D_deleaked = 0.000` (leak effect `+0.867`; per-model `+1.00`, `+1.00`, `+0.60`).
   - Mean confidence: `A_leaked = 0.908`, `A_deleaked = 0.801`, `D_leaked = 0.925`, `D_deleaked = 0.021`.
   - Run-to-run variance: `5/36` cells (`13.9%`) disagree on accuracy across repetitions.

2. **Counterfactual Pairs (`data/pairs/`, `results/pairs/pair_results.csv`):**
   - 10 pairs / 20 incidents captured on a 2-node Kind `v1.31.2` cluster (`scripts/build_pairs.py`).
   - `eval/validate_pairs.py` passes `83/83` structural checks; `eval/audit_determinacy.py` passes `20/20` cause-anchor checks.
   - 180 API calls (178 scored, 2 errors) across 3 models (`nvidia/nemotron-3-nano-30b-a3b`, `nvidia/nemotron-3-super-120b-a12b`, `openai/gpt-oss-20b`), 3 reps at temperature `0.0`.
   - Overall accuracy: `0.989` (vs `0.050` random), flip rate: `1.000` on all 10 pairs, span precision: `0.975–1.000`, span recall: `0.480–0.543`.

3. **Novel-Category Check (`results/novel_category_combined.csv`, `results/novel_category_results.csv`):**
   - 3 fabricated incidents × 4 models × 2 conditions (`A`, `D`), 1 rep at temperature `0.2`. Mean ECS = `+0.96`.
   - Caveat: raw transcripts are absent for 3 of 4 models; for Mistral-7B (`results/novel_category_results.csv`), `NOV-002` condition `A` recorded `fell_for_distractor = 1` with `root_cause_snippet` blaming `OOMKilled`.

---

## 4. Code Fixes Applied During Cleanup

- `ai/llm_engine.py`: Added `_build_user_content()` to strip `LABEL_LEAK_FIELDS` from `chaos_metadata` and neutralize `alert_name` across all 3 provider callers and the CLI.
- `ai/prompts/system_prompt*.txt`: Expanded `category_label` enum to include `PodOOMKilled`, `MemoryPressure`, `HighCpuUsage`, and `Unknown`.
- `eval/run_benchmark.py`: Fixed `score_hallucination` (empty list -> `1.0`, min length 8 chars), `rule_based_faithfulness` (word-boundary regexes + optional `evidence_cited`), `score_command_executability` (no `--dry-run=client` on read-only `kubectl` verbs, no blind `0.5` credit for `helm`/`aws`), and `score_remediation` (blocks `kubectl delete pod/deployment`, `drain`, `cordon`, `scale --replicas=0`).
- `eval/run_pairs.py` & `eval/leak_control.py`: Added 8-char span precision guard and hardened `extract_json` using `JSONDecoder.raw_decode` so braces in reasoning traces do not break parsing.
- `eval/audit_determinacy.py`: Fixed generic false-positive anchors (`"secret"`, `"init"`).
- `eval/novel_category_experiment.py`: Capped `score_novel_rca` below `1.0` whenever a distractor term is matched.

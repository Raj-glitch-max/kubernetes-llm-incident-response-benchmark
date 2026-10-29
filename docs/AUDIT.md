# KLRB Audit Report — Claim Classification

*Generated 2026-10-29. This audit classifies every claim in README.md, paper/paper_draft.md, docs/, figures/, and eval/ against the repository's committed data and code.*

---

## Classification Legend

- **(a) Supported by committed data** — the claim can be re-derived from files in `results/`, `data/`, or `eval/` by running a command in the repo.
- **(b) Retracted** — the claim was based on a confounded measurement (prompt leak, capture defect, or both) and has been explicitly withdrawn in the paper's Data Integrity Statement.
- **(c) Cannot verify from the repo** — the claim requires a live cluster, API keys, or data not committed; or it references files that do not exist.

---

## 1. Claims from README.md (current version)

| Claim | Classification | Evidence / Notes |
|-------|----------------|------------------|
| "Evidence Invariance" — accuracy unchanged when all logs blanked | **(b) Retracted** | Paper §4 / §5.1: the label was in the prompt in *both* conditions; repo ECS = 0.00 is a property of the leak, not the model. |
| "Confident Liar" effect — 71% of correct diagnoses have zero grounding | **(b) Retracted** | Measures a leaked label over fault-free telemetry (16/16 incidents show Restart Count: 0; 13/16 carry foreign ErrImagePull). |
| "SOTA Grounding" / model leaderboard ranking | **(b) Retracted** | Paper Table in §3.1 withdrawn; r = 0.909 between a model's accuracy and the share of its runs that were answerable at all. |
| GPT-4 Turbo / Mistral-7B / GLM table (§3.1 centroids) | **(b) Retracted** | Based on the 95-run confounded dataset; 44/95 rows from models no longer callable. |
| Delta-Decoding "Causal Fix" (§4 in paper, eval/delta_decoding.py) | **(b) Retracted** | Paper §5.7: "prototype — showed stasis on standard incidents; no quantitative results claimed." |
| Mechanistic-attribution / Integrated Gradients "proof" | **(b) Retracted** | Paper §5.2: ran on distilgpt2 (82M, non-instruct); fails its own criterion (evidence attribution < 10%). |
| Bayesian Violation & RLHF claims (§5.4) | **(b) Retracted** | Paper: "No data files supporting either claim survive in the repository. Both claims are withdrawn." |
| Cross-domain replication (§5.8) | **(b) Retracted** | Paper: "0% accuracy in both conditions... cannot support any universality claim. File quarantined." |
| "Verified on EKS v1.31 and Kind" | **(c) Cannot verify** | No evidence in repo of EKS runs; only Kind v1.31.2 for pair builds. |
| "Build: Production-Grade" badge | **(c) Cannot verify** | No CI workflow produces this badge; only lint + smoke test exist. |
| 95 runs / 6 models / 16 incidents | **(a) Supported** | Verified by `make reproduce` against `results/main_results.csv`. |
| Constant-answer baseline "PodCrashLooping" = 64.2% | **(a) Supported** | Verified by `make reproduce` (line 95–98). |
| Enum membership predicts accuracy on 90/95 rows (94.7%) | **(a) Supported** | Verified by `make reproduce` (line 89–93). |
| INC-009 unanimous failure (5/5 models acc=0, faith=0) | **(a) Supported** | Verified in CSV; paper explains it as enum exclusion + capture defect. |
| Leak control 2×2 results (255 calls, 3 models, leak effect +0.70 to +1.00) | **(a) Supported** | `results/leak_control/pooled_results.csv` + transcripts exist; `make leak-control` regenerates. |
| Confidence informative once de-leaked (0.02 without label/evidence) | **(a) Supported** | Verified by `make reproduce` (lines 187–189) from leak control data. |
| Counterfactual pairs: 10 pairs / 20 incidents on live Kind | **(a) Supported** | `data/pairs/` exists with 10 dirs; `make pairs-validate` runs 83 checks (passes). |
| Pair benchmark accuracy 0.989, flip rate 1.000 on all ten pairs | **(a) Supported** | Verified by `make pairs-score` + `eval/analyze_pairs.py` against `results/pairs/pair_results.csv`. |
| Span precision 0.98–1.00, span recall ~0.51 | **(a) Supported** | Verified from pair results CSV. |
| Novel-category ECS ≈ +0.96 (12/12 runs > 0) | **(a) Supported** | `results/novel_category_combined.csv` exists; paper §5.6; caveat: only 3 incidents, 4 models, 1 sample. |
| Capture defect: 16/16 Restart Count 0, 13/16 foreign ErrImagePull | **(a) Supported** | Verified by `make reproduce` (lines 124–126) against `data/incidents/`. |
| LABEL_LEAK_FIELDS constant exists in ablation.py | **(a) Supported** | `eval/ablation.py:119` and `eval/leak_control.py:119` — but only used in D-strict. |

---

## 2. Claims from paper/paper_draft.md

| Claim | Classification | Evidence / Notes |
|-------|----------------|------------------|
| Data Integrity Statement (Revision 2) — prompt leak found | **(a) Supported** | Paper §1–4; `ai/llm_engine.py` lines 35, 280 show the leak; `eval/ablation.py` names the fields. |
| 95-run dataset confounded (label leak + enum + base rate + capture + survivorship) | **(a) Supported** | Paper §2–4; all defects instantiated in `make reproduce` output. |
| 2×2 control design (evidence × label) | **(a) Supported** | `eval/leak_control.py` implements it; transcripts in `results/leak_control/transcripts/`. |
| INC-013 confound-free, leak effect +0.88 pooled, +1.00/+1.00/+0.70 per model | **(a) Supported** | Verified by `make leak-control` and `make reproduce` (lines 169–186). |
| Confidence mean: label present 0.90, evidence only 0.79, neither 0.02 | **(a) Supported** | Verified by `make reproduce` (lines 187–189). |
| Counterfactual pair design (structural anti-leakage) | **(a) Supported** | `scripts/build_pairs.py`, `eval/validate_pairs.py`, `data/pairs/` structure. |
| PAIR-09 under-determined (storage class evidence on PVC, not pod) | **(a) Supported** | Paper §5.4; `eval/audit_determinacy.py` detects this class of defect. |
| PAIR-09 fixed by capturing PVC events → flip rate 0.889, accuracy 0.944 | **(a) Supported** | Paper Table in §5.4; `make pairs-score` shows current state. |
| No Confident Liar effect survives in pair dataset | **(a) Supported** | Verified by `make pairs-score` — all pairs flip rate ≥ 0.83. |
| Selective prediction curve (confidence threshold vs coverage/error) | **(a) Supported** | Paper Table in §5.5; derivable from `results/pairs/pair_results.csv`. |
| Novel-category experiment (NOV-001..003) ECS mean +0.96 | **(a) Supported** | `results/novel_category_combined.csv`; paper §5.6. Caveat: 3 incidents × 4 models × 1 sample. |
| Evidence Invariance hypothesis withdrawn; ECS unsound as implemented | **(b) Retracted** | Paper §5.1: "This hypothesis is withdrawn as stated, and the estimator is unsound as implemented." |
| distilgpt2 IG probe retracted as inconclusive | **(b) Retracted** | Paper §5.2. |
| "Four-condition A/B/C/D ablation" results | **(b) Retracted** | Paper Appendix A; `quarantine/ablation_results.csv` (64 byte-identical rows). |
| Cross-domain results | **(b) Retracted** | Paper Appendix; `quarantine/cross_domain_results.csv` (0% both conditions). |
| GLM-4.7 "inverse safety profile" claim | **(b) Retracted** | Paper §3.4: "that pattern does not hold — GPT-4-turbo shows the highest P1 risk rate." |
| "Models never say insufficient evidence" | **(b) Retracted** | Paper §6.1: "False. They do, immediately, once the answer is removed." |
| Roadmap: "Internet-Breaking" / "SOTA" / "Production-Grade" language | **(b) Retracted** | README has been partially updated but still contains some hype language to clean. |

---

## 3. Claims from docs/ARCHITECTURE.md

| Claim | Classification | Evidence / Notes |
|-------|----------------|------------------|
| "Causal Ablation Framework" (Conditions A/B/C/D) | **(b) Retracted** | The ablation design cannot separate leak from evidence; paper §4.1. |
| "Faithfulness Scoring Algorithm" (deterministic) | **(a) Supported** | `eval/run_benchmark.py::rule_based_faithfulness` — but scores `root_cause_description`, not `evidence_cited` (known flaw). |
| "Δ-Decoding: Prototype Inference-Time Fix" | **(b) Retracted** | Paper §5.7: showed stasis; no quantitative claims. |
| Directory structure principles | **(a) Supported** | Matches actual repo layout. |
| "Evidence Invariance Proof" subgraph in mermaid diagram | **(b) Retracted** | The proof was of the leak, not model behaviour. |

---

## 4. Claims from figures/

| File | Classification | Notes |
|------|----------------|-------|
| `figures/leak_control.png` | **(a) Supported** | Generated by `eval/plot_leak_control.py` from `results/leak_control/`. |
| `figures/pair_flip_rate.png` | **(a) Supported** | Generated by `eval/plot_pairs.py`; caption notes it shows "first run, before defects fixed." |
| `docs/figure1_quadrant.png`, `figure2_p1risk.png`, `figure3_novel.png` | **(b) Retracted** | Based on confounded legacy data; paper no longer embeds them; README still references. |
| `quarantine/figures/` contents | **(b) Retracted** | Moved to quarantine with README explaining why. |

---

## 5. Prompt Leak Status — Is It Fixed?

### Where the prompt is built

**File: `ai/llm_engine.py`**

- Line 35: `alert_name = incident.alert_name` → set at line 280 from `chaos_metadata.get("ground_truth_category", "UnknownAlert")`
- Lines 33–39 / 61–67 / 172–179: `chaos_metadata` (the full dict) is serialized into the user prompt for **all three model callers** (GPT-4, Claude, NIM)
- The `chaos_metadata` dict comes from `metadata.json` which contains `"ground_truth_category"` (see `scripts/capture_incident.sh` line 28)

### Where the leak is stripped

**File: `eval/leak_control.py`** (lines 181–198) — `build_user_content()`:
- Only used by the leak control experiment
- When `leaked=False`: replaces `alert_name` with `"IncidentAlert"` and pops `LABEL_LEAK_FIELDS` from `chaos_metadata`

**File: `eval/ablation.py`** — `LABEL_LEAK_FIELDS` constant exists but is **only applied in Condition D-strict**, never in A/B/C or baseline runs.

**File: `ai/llm_engine.py`** — **NO stripping occurs**. The legacy prompt builder (used by `make eval`, `make run`, and all 95 runs in `main_results.csv`) sends the ground truth label **twice** in every prompt.

### Conclusion

**The prompt leak is NOT fixed in the main code path (`ai/llm_engine.py`).** It is only stripped in the dedicated leak-control experiment (`eval/leak_control.py`). Any new evaluation run via `make eval` or `ai/llm_engine.py` CLI will still leak the answer.

---

## 6. Summary: What Must Be Done

| Action | Status |
|--------|--------|
| Add retraction banner to `paper/paper_draft.md` | TODO (Step 3) |
| Rewrite `README.md` with honest structure | TODO (Step 2) |
| Fix prompt builder in `ai/llm_engine.py` to strip ground truth (or document that it's unfixed) | **BLOCKER for new evaluations** |
| Add regression guard test (prompt leak detection) | TODO (Step 4) |
| Verify CI passes (`make reproduce`) | TODO (Step 5) |
| Add/verify reproducibility script (`make reproduce`) | Already exists, verify it passes |
| Archive/move retracted figures | TODO (Step 3) |
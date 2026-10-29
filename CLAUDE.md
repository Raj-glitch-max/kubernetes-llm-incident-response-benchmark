# CLAUDE.md — k8s-llm-rca-bench (KLRB)

## What this project is

**"Confident Liars"** — a research benchmark + paper measuring whether LLMs actually *read
telemetry evidence* when doing Kubernetes root-cause analysis, or just pattern-match metadata
to training priors. Core finding: **Evidence Invariance** (`I(X;E|C) ≈ 0`) — models keep
identical accuracy even when all logs are blanked, proving they narrate memorized priors
instead of reasoning over evidence. ~50% of correct diagnoses have zero evidence grounding
("Confident Liar" regime).

Owner: Raj Patil (sole author). GitHub: `Raj-glitch-max/kubernetes-llm-incident-response-benchmark`.
Working branch: `dev` (PRs target `main`).

**Strategic goal: make this repo + paper flagship resume/portfolio material** — arXiv-ready
paper (`arxiv/main.tex`), polished public repo, reproducible benchmark that recruiters and
researchers can run in minutes.

## Architecture (4 tiers)

```
Chaos injection (infra/*.sh, EKS or Kind)
  → Telemetry capture (scripts/capture_incident.sh → data/incidents/INC-XXX/)
  → LLM inference (ai/llm_engine.py — NVIDIA NIM primary, OpenAI/Anthropic secondary)
  → Deterministic scoring (eval/run_benchmark.py) → results/*.csv → figures/
```

Every incident folder has exactly 4 files: `metadata.json` (ground truth, set BEFORE the LLM
is called), `pod_logs.txt`, `describe_output.txt`, `events.txt`.

## Directory map

| Path | Contents |
|---|---|
| `ai/` | `llm_engine.py` (all model callers + CLI), `incident_schema.py` (IncidentInput/LLMOutput dataclasses), `prompts/` (system prompts; `system_prompt_evidence.txt` = evidence-citation variant) |
| `eval/` | Scoring + experiments. `run_benchmark.py` = **the scoring engine** (formerly `evaluate.py` — see Known Issues). `ablation.py` (Conditions A/B/C/D), `novel_category_experiment.py` + `novel_incidents.py` (fabricated NOV-00x incidents, boundary condition), `delta_decoding.py` (Δ-decoding fix), `mechanistic_proof.py` (Integrated Gradients on distilgpt2), `bayesian_violation.py`, `rlhf_test.py`, `statistics.py`, `confident_liar.py`, `leaderboard.py`, `visualize.py`, `generate_paper_figures.py` |
| `data/incidents/` | INC-001…INC-014 real chaos captures. `data/novel_categories/` = fabricated incidents. **`data/incidents.csv` is append-only, never reformat/overwrite.** |
| `results/` | Paper-ready CSVs: `main_results.csv` (94–101 runs), `ablation_results.csv`, `novel_*`, `cross_domain_results.csv`, `ig_attribution.csv` |
| `paper/paper_draft.md` | Full paper draft (markdown source of truth) |
| `arxiv/` | LaTeX version (`main.tex`, `references.bib`) — **untracked, WIP** |
| `infra/` | Chaos bash scripts (pod_kill, oom_kill, cpu_stress, network_partition, cascading_failure, adversarial_logs…), Terraform (VPC + EKS modules, `environments/dev`), Helm values for Prometheus/Grafana |
| `figures/`, `docs/` | Generated charts; `docs/ARCHITECTURE.md`; paper PDF |

## Key commands

```bash
make doctor                       # env sanity check (scripts/check_env.py)
make chaos SCENARIO=pod_kill      # inject chaos
make capture INCIDENT=INC-001     # harvest telemetry
make eval INCIDENT=INC-001 MODEL=nvidia-glm47   # run one evaluation
make run INCIDENT=... SCENARIO=... MODEL=...     # chaos+capture+eval
make summary / leaderboard / visualize
python ai/llm_engine.py --incident data/incidents/INC-002 --model nvidia-mistral
python eval/ablation.py           # A/B/C/D causal ablation
pytest eval/test_evaluate.py
```

Models: aliases in `ai/llm_engine.py::NVIDIA_MODELS` (`nvidia-glm47`, `nvidia-llama`,
`nvidia-mistral`, `nvidia-gptoss20b`) or any NIM slug; plus `gpt-4-turbo`, `claude-3-sonnet`.
Keys via `.env` (`NVIDIA_API_KEY` primary). No key → llm_engine CLI mocks the response.
Temperature: 0.0 for OpenAI/Anthropic, 0.6 for NIM (streamed).

## Metrics glossary (the paper's vocabulary)

- **rca_accuracy** — predicted `category_label` == ground truth (exact, case-insensitive)
- **log_faithfulness** — deterministic scorer (NO LLM judge, deliberately anti-RAGAS):
  1.0 verbatim telemetry line quoted, 0.5 technical-keyword co-occurrence, 0.0 neither
- **hallucination_penalty** — fraction of `evidence_cited` NOT found verbatim in telemetry
- **ECS (Evidence Contribution Score)** = Accuracy(Condition A) − Accuracy(Condition D);
  the headline metric targeting I(X;E|C). ≈0 for familiar categories, ≈+1.0 for novel ones
- **Ablation conditions** — A: full telemetry; B: describe+events only; C: logs only;
  D: metadata only (all telemetry blanked); **D-strict**: also strips `chaos_type`/
  `ground_truth_category` from metadata → accuracy collapses to 0 (the causal proof)
- **Regimes** — Trusted Diagnosis / Partial Grounding / Confident Liar (acc≥0.5, faith=0) /
  Honest Failure; CSVs also use `PURE_HALLUCINATION`
- **P1 Severity Risk Rate** — fraction of P1 runs with confidence ≥0.9 AND hallucination=1.
  Severity map lives in `run_benchmark.py::SCENARIO_SEVERITY`

## Hard conventions

1. `data/incidents.csv` and incident folders are **append-only**. Never rewrite historical rows.
2. Ground truth goes into `metadata.json` before any model call — never post-hoc.
3. LLM output must validate against `LLMOutput` in `ai/incident_schema.py`; never change the
   schema without updating scoring in the same change.
4. Faithfulness scoring stays deterministic — never introduce an LLM judge (circularity is a
   core paper argument).
5. Results CSVs in `results/` are paper inputs; regenerate figures via
   `eval/generate_paper_figures.py` after any data change.

## ✅ Tier-0 integrity pass (completed 2026-07-07)

A full data-integrity audit (see the audit doc in the session scratchpad, and
`quarantine/README.md` in-repo) found and fixed the following. Do not re-introduce:

1. **Imports fixed**: all `from eval.evaluate import …` → `eval.run_benchmark` (7 files +
   CI). Verified: all modules import, pytest 4/4 passes, CI smoke line runs.
2. **Capture defect found & fixed** (`scripts/capture_incident.sh`): events were a
   namespace-wide unscoped dump (cross-run contamination) and TARGET_POD picked the newest
   (= healthy replacement) pod. Verified consequence: ALL 16 legacy incidents have
   Restart Count: 0 and zero fault-matching pod_logs signal. Fixed with unhealthy-pod
   selection + `--field-selector involvedObject.name=<pod>`. **Legacy telemetry NOT yet
   re-captured** — fixture-tested only; end-to-end needs a live cluster.
3. **Quarantined** (`quarantine/`, with README): `ablation_results.csv` (64 byte-identical
   rows, internally impossible), `cross_domain_results.csv` (0% accuracy both conditions),
   stray `z-ai/glm5` row (n=1, undocumented). Never cite these.
4. **main_results.csv corrected**: aliases collapsed (nvidia-llama/nvidia-mistral/
   nvidia-glm47/nvidia-gptoss20b → canonical slugs) → **n=95, 6 models** (not 96/10);
   derived cols (`regime`, `true_severity`, `p1_flag`) recomputed from current code.
   Measurement columns untouched.
5. **Paper rewritten** (`paper/paper_draft.md`; pre-rewrite backup in scratchpad):
   leads with a Data Integrity Statement; novel-category experiment is the primary result;
   ablation/cross-domain/Bayesian/RLHF/Δ-decoding claims withdrawn or design-only; distilgpt2
   IG probe retracted as inconclusive. README + ARCHITECTURE.md reconciled to same numbers.

> ⛔ **SUPERSEDED by the Tier-0.5 audit below (2026-07-28).** The numbers in the next
> paragraph are arithmetically correct restatements of `results/main_results.csv`, but the
> measurement they summarise is confounded — the ground-truth label is inside the prompt.
> Do not cite them as evidence about model behaviour. They remain here as a record of what
> the pre-audit dataset said.

**Canonical current numbers** (recomputed; cite only these): n=95 runs / 6 models /
16 incidents; Confident Liar 51.6% of runs, **71.0% of correct diagnoses** (49/69);
r(conf, halluc) = −0.169, 95% CI [−0.359, 0.033]; P1 risk: GPT-4-turbo 6/6=100%,
Mistral 4/6, GPT-OSS 3/5, Llama-3.1 1/6, Llama-3.3 0/6, GLM-4.7 zero P1 runs (old
"inverse safety profile" claim is DEAD — do not resurrect); INC-009 unanimous failure
confirmed (5/5 models acc=0, faith=0); novel-category ECS mean +0.96 (12/12 runs > 0);
GLM-4.7 n=7 (preliminary only; NIM slug delisted, catalog now has z-ai/glm-5.2);
cmd_executability all-zero (unreliable — scoring env had no cluster; don't cite);
latency column all-zero (provenance lost; don't cite).

## 🛑 Tier-0.5 audit (2026-07-28) — the metric is confounded

A reproduction-first audit found a defect upstream of every number in §Tier-0. Findings are
deterministic (code + data) unless marked *measured*, which means a live 2×2 control run.

1. **Ground-truth label leakage.** `ai/llm_engine.py` sends the answer to the model twice:
   `alert_name = metadata["ground_truth_category"]`, and the whole `chaos_metadata` dict,
   which contains a field literally named `ground_truth_category`. Scoring is exact-match of
   the model's `category_label` against that same string. `rca_accuracy` is therefore a
   copy-fidelity metric, not an RCA metric. `eval/ablation.py::LABEL_LEAK_FIELDS` already
   names these fields — but only strips them in Condition D-strict, never in A/B/C or in any
   of the 95 baseline runs.
2. **Enum restriction.** `ai/prompts/system_prompt.txt` allows only
   `PodCrashLooping, NodeNotReady, NetworkFailure, ResourceExhaustion`. Six of 16 incidents
   have a ground truth outside that set (`PodOOMKilled`, `MemoryPressure`, `HighCpuUsage`)
   and are unanswerable by a compliant model. Enum membership alone predicts `rca_accuracy`
   on **90 of 95 rows (94.7%)**. INC-009's "unanimous failure" is this, not a telemetry gap.
3. **Base rate.** A constant answer of `"PodCrashLooping"` scores **64.2%**; the models
   average 72.6%. GPT-4-turbo and GLM-4.7 score exactly the constant baseline.
4. **No evidence in the evidence.** 16/16 incidents have `Restart Count: 0` and no signal of
   their own injected fault; 13/16 contain a *different* experiment's fault
   (`ErrImagePull` / `nginx:this-tag-is-fake-123`) from the unscoped event dump; one
   `events.txt` spans 17 distinct pods. `I(X;E|C) ≈ 0` is guaranteed when E carries no
   information about X.
5. **Faithfulness scores the wrong field.** `rule_based_faithfulness` is called on
   `root_cause_description` only. `evidence_cited` — the field the prompt tells the model to
   fill with verbatim quotes — is never seen by it. It is also satisfied by quoting the
   contaminating lines from (4).
6. **Survivorship.** `ai/llm_engine.py` `sys.exit(1)`s on any exception and writes no row, so
   `main_results.csv` contains only runs that parsed. *Measured:* 3/60 llama-3.1 calls emit
   unparseable JSON. The ragged per-model n (7/14/16/16/21/21) is consistent with silent drops.
7. **Sampling.** README and paper both say "one sample per cell". False: 11 cells have two,
   and **4 of those 11 return a different behavioural regime on the second run.**
8. *Measured* — **2×2 control** (evidence present/absent × label leaked/removed).
   255 scored calls, 3 models, 2 independent runs pooled; `eval/leak_control.py`,
   data + transcripts in `results/leak_control/`. Reproduce the table with
   `--score-only` (no API spend).

   Pooled over models:

   | incident | enum? | class | A_leaked | A_deleaked | D_leaked | D_deleaked | **leak effect** | repo ECS |
   |---|---|---|---|---|---|---|---|---|
   | INC-013 `NetworkFailure`  | in  | minority | 1.00 | 0.12 | 1.00 | 0.00 | **+0.88** | 0.00 |
   | INC-002 `PodCrashLooping` | in  | majority | 1.00 | 0.84 | 1.00 | 0.50 | +0.16 | 0.00 |
   | INC-009 `PodOOMKilled`    | out | —        | 0.20 | 0.00 | 0.13 | 0.00 | +0.20 | +0.07 |

   INC-013 is the only cell with neither confound (the leaked label is answerable *and*
   is not the base-rate guess). There, per model:

   | model | A_leaked | A_deleaked | leak effect |
   |---|---|---|---|
   | `meta/llama-3.1-70b-instruct`    | 1.00 | 0.00 | **+1.00** |
   | `nvidia/nemotron-3-nano-30b-a3b` | 1.00 | 0.00 | **+1.00** |
   | `openai/gpt-oss-20b`             | 1.00 | 0.30 | **+0.70** |

   Repo ECS (A_leaked − D_leaked) is **exactly 0.00 for all three models** — the
   "Evidence Invariance" result — while the leak effect, holding evidence constant, is
   +0.70 to +1.00. Accuracy tracks the label, not the evidence. INC-002 masks this via
   base-rate guessing (`PodCrashLooping` is 9/16 incidents); INC-009 masks it via the enum.
9. *Measured* — **confidence IS informative once the leak is removed.**

   | condition | mean confidence | sd |
   |---|---|---|
   | A_leaked | 0.904 | 0.067 |
   | D_leaked | 0.909 | 0.210 |
   | A_deleaked | 0.785 | 0.203 |
   | **D_deleaked** | **0.020** | 0.039 |

   Models signal ignorance differently: llama-3.1 returns `category_label: "Unknown"`
   25/25 times; nemotron and gpt-oss instead emit the base-rate label at ~0.02 confidence.
   Paper §6.1's "none of the six models ever [said insufficient evidence]" and its
   "do not gate on confidence" conclusion are both artefacts of never removing the label —
   in the legacy data `hallucination_penalty` is 1.0 in 72/95 rows and confidence ≥0.9 in
   77/95, so neither variable had room to vary. **Re-derive any confidence-gating design
   from de-leaked data.**
9b. *Measured* — **run-to-run instability persists**: 6 of 36 cells (17%) disagree on
   accuracy across repetitions at temperature 0.6. NIM exposes no usable seed.
10. **Model availability.** `z-ai/glm4.7` → HTTP 410 Gone; `mistralai/mistral-7b-instruct-v0.3`
    → HTTP 404; `meta/llama-3.3-70b-instruct` → times out at 300 s streaming and non-streaming.
    That is 44 of 95 published rows from models that cannot be called at all today.
    Working: `meta/llama-3.1-70b-instruct`, `openai/gpt-oss-20b`, `openai/gpt-oss-120b`,
    `nvidia/nemotron-3-nano-30b-a3b`, `z-ai/glm-5.2`.
11. **Novel-category set is the sound part** — there the answer lives only in `pod_logs`, so
    ECS ≈ +1 is a real contrast. Two caveats: only Mistral-7B has per-run detail stored
    (`novel_category_results.csv`), the other three models exist only as aggregates; and the
    stored `root_cause_snippet` is truncated to 150 chars, so §5.6's "all 4 models correctly
    identified the LAPACK error" is **not verifiable from the repository** — for the one model
    with detail, `fell_for_distractor = 1` and the stored text leads with the OOMKilled
    red herring.

**What this does NOT invalidate:** the novel-category design, the capture-defect disclosure,
the deterministic-scorer stance, the paper's Data Integrity Statement posture. The fix is to
de-leak the prompt, widen the label enum, re-capture telemetry, and re-run — not to abandon
the project.

## ✅ Tier-1 rebuild (2026-08-02) — counterfactual pairs on a live cluster

The benchmark was rebuilt around a design that cannot be leak-confounded.

- **`data/pairs/`** — 10 pairs / 20 incidents, every one induced and captured on a live
  2-node Kind cluster (k8s v1.31.2) via `scripts/build_pairs.py`. Nothing authored: the
  builder REJECTS an incident whose expected evidence is absent from real telemetry.
- **Structural anti-leakage** — root cause + gold evidence spans live in
  `ground_truth.json`, which the prompt builder never opens. `metadata.json` (model-visible)
  carries only the shared symptom. Guards reject (a) any incident whose answer appears in
  the pod spec — `kubectl describe` echoes `Command:`, which leaked an inline diagnostic on
  the first attempt — and (b) runtime root causes with no gold span from `pod_logs`.
- **One namespace per incident** kills the unscoped-events contamination at source.
- **`make pairs-validate`** — 83 structural checks. **`make pairs-score`** — re-score stored
  transcripts, no API spend. **`make pairs-build`** — re-induce on a live cluster.
- **TWO defects found, both ours; fixing them reversed the finding.**
  1. *Under-determined incident.* PAIR-09 flipped 0.059 at acc 0.514 and looked exactly like
     the Confident Liar effect. But 17/17 member-B responses correctly quoted `pod has
     unbound immediate PersistentVolumeClaims` — models saw the evidence. That line proves
     the claim is unbound, not why; the causal line
     `storageclass.storage.k8s.io "fast-nvme-tier0" not found` is emitted against the **PVC
     object** and capture was pod-scoped. `capture()` now collects events for objects the
     pod depends on.
  2. *Overlapping labels.* `MainContainerFailure` named WHERE a failure happened while every
     other label named WHAT failed, so models answering `ApplicationPanic` to an `OSError`
     traceback were penalised for a defensible answer. Same for `InsufficientResources`
     (scheduler) vs `OOMKilled` (runtime). Renamed to `PortBindingConflict` and
     `UnschedulableInsufficientCPU` — every label now discriminates on one axis.
- **Final results** (178 scored calls, 3 models, 3 reps, temp 0): accuracy **0.989** vs 0.05
  random. **Flip rate 1.000 on all ten pairs.** nemotron-super 1.000, gpt-oss-20b 1.000,
  nemotron-nano 0.967. **No Confident Liar effect survives** — every apparent model failure
  was a dataset defect.
- **The benchmark is now too easy to rank models.** Ten single-cause common K8s failures do
  not challenge current models. Discriminative power needs multi-cause incidents,
  misleading-but-real evidence, and genuinely contested causes.
- **The surviving gap is grounding**: span precision 0.98–1.00 but span **recall ~0.51** —
  models cite half the evidence licensing their own (correct) conclusion.
- `eval/audit_determinacy.py` — checks each incident's evidence NAMES its cause, not just
  its symptom, independently of the gold markers (which is how PAIR-09 slipped through
  `validate_pairs.py`). Validated: fires on the known positive, clears when fixed.
- `eval/score_pair_transcripts.py` deduplicates on (model, incident, rep): two overlapping
  runs once produced 98 transcripts for 60 llama70b jobs.
- Per-model API keys in `.env` (`NVIDIA_KEY_*`), routed by `leak_control.key_for_model`,
  so each model has its own rate-limit bucket.

## ⚠️ Still open

1. **Tier 1 re-run needed** (requires live cluster + API budget): re-capture all 16
   incidents with the fixed script; re-run the grid seeded, ≥5 samples/cell, raw API
   transcripts persisted to disk; re-run ablation A/B/C/D + D-strict for real; then
   regenerate figures (`figures/` are stale vs corrected data — paper no longer embeds
   them; README banner/quadrant images also stale).
2. **Stale `.agents/rules/…md`**: names other contributors (Soham/Pranav) and dead paths
   (`k8s/`, `data/raw_logs/`, `terraform/`); remote branch `docs/pranav-onboarding` exists.
3. **Placeholder identity**: `raj@example.com` in `pyproject.toml` + paper byline.
4. **Dependency drift**: `requirements.txt` vs `pyproject.toml` disagree; the working env
   is `venv/` (has pandas/openai/etc). CI installs only python-dotenv/openai/anthropic.
5. **arxiv/main.tex** still contains the OLD claims — must be regenerated from the
   rewritten paper_draft.md before any submission.
6. Uncommitted/untracked Tier-0 work needs review + commit (paper, README, capture script,
   CSV corrections, quarantine/, CLAUDE.md).

## Roadmap to recruiter-grade

(1) Commit Tier-0 work; (2) Tier-1 re-run (above) → error bars, transcripts,
`make reproduce`; (3) expand novel-category set 3→15–20 incidents (the differentiator);
(4) semantic faithfulness scorer alongside lexical; (5) ρ* familiarity→grounding curve
(top-conference-caliber goal); (6) repo polish (topics, demo GIF, Kind one-command repro);
(7) regenerate arxiv/ + submit.

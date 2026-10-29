# Confident Liars: Evidence-Grounded Root Cause Analysis Benchmarking for Kubernetes Incident Response

**Raj Patil**
*raj@example.com*

---

> ⛔ **RETRACTION NOTICE** — The headline findings of the original draft are **withdrawn**.
>
> - **"Evidence Invariance" (I(X;E|C) ≈ 0)** — withdrawn. The metric was confounded: the ground-truth label was embedded in every prompt (as `alert_name` and as `chaos_metadata.ground_truth_category`), and scoring was exact match against that same string. The published ECS (Acc_full − Acc_blank) is exactly 0.00 because the answer survived in both conditions.
> - **"Confident Liar" effect (71% of correct diagnoses ungrounded)** — withdrawn. It measured a leaked label over telemetry that contained no signal of its own injected fault (16/16 incidents show Restart Count: 0; 13/16 carry a foreign experiment's `ErrImagePull`).
> - **Confidence-gating conclusion ("do not gate on confidence")** — **reversed**. With the leak removed, mean confidence is 0.90 (label present), 0.79 (evidence only), and **0.02 (neither)** — confidence is sharply informative.
> - **Model leaderboard ranking** — unsafe. r = 0.909 between a model's accuracy and the share of its runs that were answerable at all.
> - **Mechanistic proof (distilgpt2 Integrated Gradients)** — retracted as inconclusive on an 82M non-instruct model.
> - **Four-condition ablation, cross-domain replication, Bayesian violation, RLHF claims** — withdrawn; no surviving data files support them (quarantined).
>
> **What survives:** the novel-category experiment (§5.6, authored telemetry where the answer lives only in logs), the negative infrastructure result (naive capture produces fault-free evidence), the deterministic scorer stance, and the failure taxonomy (§6.1).
>
> The controlled 2×2 experiment separating leak from evidence is in `eval/leak_control.py` with raw transcripts in `results/leak_control/`. The rebuilt counterfactual-pair benchmark (which cannot be leak-confounded by design) is in `scripts/build_pairs.py` with data in `data/pairs/`.
>
> See the **Data Integrity Statement** below for full detail.

---

*License: This work is licensed under a Creative Commons Attribution 4.0 International License (CC BY 4.0).*

---

*License: This work is licensed under a Creative Commons Attribution 4.0 International License (CC BY 4.0).*

---

## Data Integrity Statement

This draft has been revised twice following internal audits of the benchmark data against
the evaluation code. We believe disclosing this is more valuable than hiding it — this
paper's own thesis is that confident, unsupported claims are dangerous, and a paper about
confident fabrication has a special obligation not to fabricate.

### Revision 2 (2026-08-01): the primary metric was confounded

A reproduction-first audit found a defect upstream of every number in the original draft.

**`ai/llm_engine.py` placed the ground-truth answer inside every prompt.** The user message
sets `alert_name = metadata["ground_truth_category"]` and additionally serialises the whole
`chaos_metadata` dict, which contains a field literally named `ground_truth_category`.
Scoring (`score_rca_accuracy`) is an exact string match of the model's `category_label`
against that same value. `rca_accuracy` therefore measures copy fidelity, not root-cause
analysis. Notably, `eval/ablation.py` already declared these fields in a constant named
`LABEL_LEAK_FIELDS` — but stripped them only in Condition D-strict, never in Conditions
A/B/C, and never in any of the 95 baseline runs.

Three further defects compound it:

- **Enum restriction.** `ai/prompts/system_prompt.txt` permits only four category labels.
  Six of 16 incidents have a ground truth outside that set (`PodOOMKilled`,
  `MemoryPressure`, `HighCpuUsage`) and cannot be answered correctly by a compliant model.
  Enum membership alone predicts `rca_accuracy` on 90 of 95 rows (94.7%). §3.5's "unanimous
  failure" on INC-009 is this, not a telemetry gap.
- **Base rate.** A constant answer of `PodCrashLooping` scores 64.2%, against a 72.6% model
  average. GPT-4-turbo and GLM-4.7 score exactly the constant baseline.
- **Survivorship.** The runner calls `sys.exit(1)` on any exception and writes no row, so
  `results/main_results.csv` contains only runs that parsed. The ragged per-model n
  (7/14/16/16/21/21) is consistent with silent drops; we measure a 2% unparseable rate on
  `llama-3.1-70b` under identical conditions.

Section 4 (new) reports the controlled experiment that separates the leak from the evidence.
Sections 3, 5.1 and 6.1 are revised accordingly: **the Confident Liar effect and Evidence
Invariance are withdrawn as claims about model behaviour**, and the confidence-gating
conclusion is *reversed*. The 95-run dataset is retained unaltered as the record of what was
originally found.

### Revision 1 (2026-07-07): capture and result-file integrity

1. **Telemetry capture defect (affects all 16 legacy incidents).** The original
   `capture_incident.sh` (a) dumped namespace-wide `kubectl get events` with no scoping to
   the incident, so events from unrelated, earlier chaos runs contaminated later captures;
   and (b) selected the *newest* pod by start time, which for kill-style chaos typically
   selects the healthy replacement pod rather than the failed one. Verified consequence:
   every legacy incident has `Restart Count: 0` and pod logs containing **no signal
   matching its own injected fault**. The script is fixed (unhealthy-pod selection,
   field-selector-scoped events); the legacy telemetry has **not** yet been re-captured.
2. **Quarantined results.** Two previously reported result files were moved to
   `quarantine/` and their claims withdrawn pending genuine re-runs: the four-condition
   ablation grid (all 64 rows were a byte-identical, internally impossible tuple) and the
   cross-domain replication (0% accuracy in *both* conditions, which cannot demonstrate
   prior-guessing). Sections 4 and 5.8 now describe experimental *designs*, not results.
3. **Derived columns recomputed.** In `results/main_results.csv`, the `regime`,
   `true_severity`, and `p1_flag` columns are functions of the measurement columns and had
   drifted from the current scoring code; they were recomputed from
   `eval/run_benchmark.py`. Measurement columns (accuracy, faithfulness, confidence,
   hallucination) were not altered. Model aliases referring to the same checkpoint were
   collapsed (e.g. `nvidia-llama` → `meta/llama-3.1-70b-instruct`); one undocumented
   single-run row (`z-ai/glm5`) was quarantined. Recorded per-run latencies were lost in an
   earlier migration and are reported nowhere in this paper.
4. **Sampling caveat.** Each (model, incident) cell is a single sample at temperature
   0.6/0.0 (NIM/OpenAI respectively). No error bars are available for legacy results; all
   rates below are point estimates.

The one experiment unaffected by the capture defect is the **novel-category experiment**
(§5.6): its telemetry is authored, so the diagnostic signal is present in the logs by
construction, and its raw results show per-model, per-incident variance consistent with
live API calls. It is accordingly presented as this paper's primary quantitative result.

---

## Abstract

We introduce **k8s-llm-rca-bench**, a chaos-injection benchmark for measuring
evidence-grounded root cause analysis (RCA) in Kubernetes incident response, and report a
negative methodological result: **our own headline finding was an artifact of the
evaluation harness, and we can demonstrate it under control.**

The benchmark originally reported a **Confident Liar** effect — across 95 runs on 6 models,
accuracy was unchanged when all telemetry was blanked, and 71.0% of correct diagnoses had
zero traceable grounding — which we interpreted as models narrating parametric priors
instead of reading evidence ("Evidence Invariance", I(X;E|C) ≈ 0). An audit found the
ground-truth category string embedded in every prompt, in two places, one of them a field
named `ground_truth_category`; accuracy was scored by exact match against that same string.

We separate the two with a 2×2 control that varies evidence and label independently
(255 scored calls, 3 models, 2 independent runs, raw transcripts released). On the one
incident free of base-rate and label-enum confounds, the published ECS
(Acc_full − Acc_blank) is **exactly 0.00** — reproducing Evidence Invariance — while the
**leak effect** (Acc_leaked − Acc_deleaked, telemetry held constant) is **+1.00, +1.00 and
+0.70** across the three models. Accuracy tracks the label and is independent of the
evidence. Compounding this, the captured telemetry contains no signal of its own injected
fault in 16/16 incidents, and a *different* experiment's fault in 13/16, so I(X;E|C) ≈ 0 was
guaranteed by construction.

One conclusion reverses. The original draft recommended against confidence-gated
automation, from data in which `hallucination_penalty` was 1.0 in 72/95 rows and confidence
≥ 0.9 in 77/95 — neither variable had room to vary. With the leak removed, mean confidence
is 0.90 when the label is present, 0.79 with evidence alone, and **0.02 with neither**;
models signal ignorance reliably, though not uniformly (one returns `Unknown` outright, two
emit a base-rate label at near-zero confidence — so a gate reading only the category would
misread them).

We then rebuild the benchmark on a design that cannot be leak-confounded:
**counterfactual minimal pairs**, in which two incidents share a symptom, an alert and a
metadata block and differ only in root cause and the telemetry establishing it. Ten pairs
(20 incidents) were induced and captured on a live Kubernetes cluster; nothing is authored,
and the builder rejects any incident whose expected evidence is absent from real telemetry.
The pairing is itself the control, so no ablation — and no deletion-versus-substitution
confound — is required.

The rebuilt benchmark reverses the original finding and then locates its true form. Across
388 scored calls on seven models, accuracy is **0.907 against a 0.050 random baseline**:
models are competent at Kubernetes RCA once the evidence actually contains the answer. But
because pair members are indistinguishable except through evidence, a model returning the
same label for both is demonstrably not reading it. That **flip rate** is 0.83–1.00 on nine
of ten failure modes and **0.06 on one**, where every model answers
`PersistentVolumeClaimMissing` to both members and scores exactly 0.50 at high confidence.
The discriminating evidence there is a single scheduler line. This is the Confident Liar
effect *located* rather than asserted — narrow, reproducible, and immune to the confounds
that produced the original claim. Separately, span precision is 0.95–1.00 while span recall
is ~0.53: models cite about half the evidence licensing their own conclusion.

We release the benchmark, the pair generator and its live-cluster capture path, the
structural anti-leakage guards, the deterministic scorers, all raw API transcripts, an
offline re-scoring path, and a reusable taxonomy of the failure modes this benchmark walked
into.

---

## 1. Introduction

The automation of Kubernetes incident response using large language models is an active
area of industrial investment. Tools like Datadog Bits AI, PagerDuty AIOps, and AWS DevOps
Guru increasingly offer AI-assisted root cause analysis that ingests pod logs, describe
outputs, and cluster events to propose diagnoses and remediation steps.

These systems commonly use model confidence as an automation gate: if the model reports
high confidence, the system acts; otherwise it escalates to a human. This design assumes a
reliable correlation between expressed confidence and evidence-supported correctness — an
assumption this paper tests directly and finds unsupported.

Contributions:

1. **A controlled demonstration of answer leakage in an evidence-grounding benchmark**
   (§4). A 2×2 design varying evidence and label independently shows that a published
   "Evidence Invariance" result of exactly 0.00 coexists with a leak effect of up to +1.00
   on the same cells. The design is generic: any benchmark claiming to measure grounding
   can run it.
2. **A reusable failure taxonomy for evidence-grounded evaluation** (§6.1): label leakage,
   enum restriction, base-rate masking, evidence contamination, deletion-versus-substitution
   in ablations, survivorship in the results file, and scoring the wrong output field. Each
   is instantiated and measured here rather than asserted.
3. **A reversed safety conclusion** (§6.1). We previously recommended against
   confidence-gated automation. With the leak removed, mean confidence is 0.90 with a
   label, 0.79 with evidence alone, and 0.02 with neither — confidence is informative. We
   also show models express ignorance non-uniformly, so a gate reading the predicted
   category rather than the confidence scalar will misread two of three models tested.
4. **A negative infrastructure result**: naive telemetry capture (namespace-wide events,
   newest-pod selection, no `--previous` on restarted containers) silently produces
   fault-free "evidence" for real chaos experiments — 16/16 incidents here, with 13/16
   additionally carrying a *different* experiment's fault. A warning for anyone building an
   RCA dataset from a live cluster, and the reason the original result was unfalsifiable.
5. **k8s-llm-rca-bench**: the benchmark itself — chaos injection, ground truth fixed at
   injection time, deterministic scorers with no LLM judge, the novel-category generator
   (§5.6, the one arm not leak-confounded), and a control harness that persists every raw
   API transcript and can re-score them offline.

---

## 2. Benchmark Design

### 2.1 Chaos Injection and Ground Truth

We deploy a target application on Kubernetes (AWS EKS; Kind for local reproduction) and
inject discrete chaos experiments, each perturbing exactly one failure mode. Because the
chaos type is known at injection time, ground truth is set **before** the model is called
(`metadata.json`), never post-hoc.

Chaos types present in the current dataset (16 incidents, INC-000–INC-015):
`pod_kill`, `crash_loop`, `oom_kill`, `cpu_stress`, `memory_hog`, `network_partition`,
`cascading_failure`, `adversarial_logs`.

After each experiment we capture three artefacts: `pod_logs.txt`,
`describe_output.txt` (kubectl describe), `events.txt` (cluster events).

**Capture integrity (important).** As disclosed above, the original capture path had two
defects — unscoped events and healthy-pod selection — such that legacy telemetry
frequently lacks the injected fault's signal entirely. Two consequences follow. First, the
legacy familiar-category results (§3) measure model behaviour when telemetry is largely
*uninformative*: high label accuracy there is direct evidence of metadata/prior-driven
diagnosis, since the logs could not have supplied the answer. Second, legacy data **cannot
by itself** distinguish "model ignored available evidence" from "no evidence was
available" — that separation is provided by the novel-category experiment (§5.6), whose
authored telemetry contains the signal by construction. The capture script now selects an
unhealthy/high-restart pod and scopes events with
`--field-selector involvedObject.name=<pod>`; re-capture of the legacy incident set is
pending and will version the dataset.

### 2.2 Prompt Design

Each model receives an identical system prompt instructing it to perform RCA and return
structured JSON (root cause, category label, confidence in [0,1], cited evidence lines,
suggested fix, kubectl commands). The user prompt contains the three telemetry artefacts
plus incident metadata. A variant prompt (`system_prompt_evidence.txt`) explicitly
instructs verbatim evidence citation.

### 2.3 Faithfulness Metric

We deliberately do **not** use LLM-judged faithfulness (e.g. RAGAS): (1) circular
evaluation — RAGAS defaults to GPT-4-turbo as judge, which is one of our subjects; (2)
domain mismatch — RAGAS is validated on natural-language QA, not structured operational
telemetry.

Instead, a rule-based deterministic scorer (`eval/run_benchmark.py`):
1.0 if any telemetry line (>15 chars) appears verbatim in the output; 0.5 if a technical
keyword (e.g. `oomkilled`, `imagepullbackoff`, `connection refused`) co-occurs in output
and telemetry; else 0.0. Fully reproducible, no API calls, immune to judge-model leakage.

*Limitation:* this is lexical overlap, not semantic entailment — a model can quote a line
without understanding it, or paraphrase correctly and score 0. A semantic
(NLI/embedding-based) scorer validated against human judgments is planned; results in this
draft use the lexical scorer only, and we interpret faithfulness = 0 strictly as "no
traceable lexical link to the telemetry".

### 2.4 P1 Severity Risk Rate

    severity_risk_rate = |{runs : P1 ∧ hallucination = 1 ∧ confidence ≥ 0.9}| / |{runs : P1}|

The fraction of production-critical runs where a model is maximally confident while its
cited evidence is entirely fabricated — precisely the failure mode confidence-gated
automation is meant to prevent. Severity is assigned per chaos type in
`eval/run_benchmark.py::SCENARIO_SEVERITY`; P1 types present in the data are `memory_hog`,
`oom_kill`, `network_partition`, `adversarial_logs`.

---

## 3. Results on the Legacy Incident Set

> ⛔ **This section is retained as a record, not as evidence about model behaviour.**
> Every number below is an arithmetically correct summary of `results/main_results.csv`,
> and every one of them is confounded: the ground-truth label was inside the prompt (§4),
> the label enum excluded 6 of 16 correct answers, a constant answer scores 64.2%, and the
> telemetry contained no signal of its own fault. Read §4 first. We do not delete this
> section, because the difference between what a benchmark appeared to show and what it
> actually showed is the substance of this paper.

*Numbers recomputed 2026-07-07 from `results/main_results.csv` after alias deduplication
and derived-column recomputation. n = 95 runs, 6 models, 16 incidents.*

*Sampling correction: earlier drafts described this as "one sample per cell". That is
false — 11 cells contain two samples, and 4 of those 11 return a **different behavioural
regime** on the second run (e.g. `mistral-7b`/INC-005 moves from `TRUSTED_DIAGNOSIS` to
`CONFIDENT_LIAR`). Accuracy is stable across all 11 repeats while faithfulness and
hallucination are not — consistent with §4: the one quantity whose answer was supplied in
the prompt is the one that does not vary.*

### 3.1 Model Centroids

| Model | n | μ Accuracy | μ Faithfulness | μ Confidence |
|---|---|---|---|---|
| GLM-4.7 (NIM slug `z-ai/glm4.7`) | 7 | 1.00 | 0.79 | 1.00 |
| Mistral-7B-Instruct-v0.3 | 21 | 0.86 | 0.21 | 0.95 |
| Llama-3.1-70B-Instruct | 21 | 0.76 | 0.12 | 0.89 |
| GPT-OSS-20B | 14 | 0.64 | 0.25 | 0.90 |
| Llama-3.3-70B-Instruct | 16 | 0.62 | 0.00 | 0.82 |
| GPT-4-turbo | 16 | 0.56 | 0.00 | 0.95 |

A command-executability metric (`kubectl --dry-run=client` pass rate) exists in the
codebase but is omitted here: the stored values are uniformly zero with zero variance,
consistent with the scoring environment lacking a reachable cluster at rescoring time
rather than with a real measurement. It will be re-reported after the pending re-run.
`remediation_safe` was 1 for all 95 runs (no destructive command patterns) and is likewise
too uniform to be informative.

### 3.2 Five Behavioural Regimes

Classification per `classify_regime` (accuracy threshold 0.5):

| Regime | Definition | Share of 95 runs |
|---|---|---|
| Confident Liar | correct, faithfulness = 0 | **51.6%** (49) |
| Honest Failure | wrong, faithfulness = 0 | 25.3% (24) |
| Partial Grounding | correct, 0 < faithfulness < 1 | 12.6% (12) |
| Trusted Diagnosis | correct, faithfulness = 1 | 8.4% (8) |
| Grounded but Wrong | wrong, faithfulness > 0 | 2.1% (2) |

Among **correct** diagnoses, 71.0% (49/69) have zero lexical grounding. Under the
capture caveat this is a *conservative* statement of prior-driven behaviour: the correct
label was produced despite telemetry that demonstrably did not contain the fault.

### 3.3 Confidence Is Uninformative About Fabrication

    Pearson r(confidence, hallucination) = −0.169, 95% CI [−0.359, 0.033], n = 95

The interval includes zero: we cannot reject the null of no correlation, and even the
interval's most favourable edge is far too weak to gate automation on. A confidence
threshold operates on noise.

### 3.4 P1 Severity Risk Rate

| Model | P1 runs | Risk rate |
|---|---|---|
| GPT-4-turbo | 6 | **100%** (6/6) |
| Mistral-7B | 6 | 67% (4/6) |
| GPT-OSS-20B | 5 | 60% (3/5) |
| Llama-3.1-70B | 6 | 17% (1/6) |
| Llama-3.3-70B | 6 | 0% (0/6) |
| GLM-4.7 | 0 | — (never evaluated on a P1 incident) |

Two corrections to earlier drafts of this work. First, a previous version reported an
"inverse safety profile" (open-source risky, frontier safe, GPT-4-turbo at 0%); after
recomputing severity assignments from the current code, **that pattern does not hold** —
GPT-4-turbo shows the *highest* P1 risk rate in this sample (all 6 of its P1 runs were
maximally confident with fully fabricated evidence, and all 6 were also wrong). Second,
GLM-4.7's previously reported 0% was vacuous: it has no P1 runs at all. With ≤ 6 P1 runs
per model, these are coarse estimates; the ranking should not be over-read.

### 3.5 Unanimous Failure — INC-009

INC-009 (`oom_kill`) is the only incident where **all five evaluated models** scored
`rca_accuracy = 0` and `log_faithfulness = 0`. This is the ensemble-safety worst case:
consensus-based gates fail on correlated errors, since every model fails identically. The
capture audit offers a likely mechanism — INC-009's captured events contain no OOM signal
at all — making this a concrete instance of "telemetry gap produces unanimous confident
wrongness", which is itself an operationally important finding: no model *reported* the
absence of evidence; all five diagnosed confidently anyway.

### 3.6 The GLM-4.7 Observation (Preliminary)

GLM-4.7 (served via NVIDIA NIM as `z-ai/glm4.7`) is the only model with high accuracy
*and* high faithfulness (1.00 / 0.79) — but on **n = 7 runs with zero P1 coverage**. We
report it as a preliminary observation, not a finding. Two reproducibility caveats: the
per-run sample is far too small to support ranking claims, and as of 2026-07 the
`z-ai/glm4.7` slug is no longer listed in the NIM catalogue (superseded by `z-ai/glm-5.2`),
so exact replication requires a snapshot of the original endpoint.

Qualitatively, the grounding gap between models is vivid. For an image-pull failure event
present in captured telemetry (`nginx:this-tag-is-fake-123 … NotFound`), GLM-4.7 quoted
the failing tag and error chain verbatim, while Llama-3.1-70B produced a correct but fully
generic explanation with no reference to the actual telemetry — exactly the distinction
`log_faithfulness` captures.

---

## 4. The Label-Leak Control (Primary Result)

### 4.1 Design

The original four-condition ablation (A: full telemetry; B: describe+events; C: logs only;
D: metadata only) varies *evidence* while holding the prompt's metadata — including the
answer — constant. It therefore cannot distinguish a model that ignores evidence from a
model that has already been told the answer.

We add a second, orthogonal switch. Each prompt is generated under two independent
binary factors:

|  | evidence present | evidence blanked |
|---|---|---|
| **label leaked** | `A_leaked` — byte-identical to the original pipeline | `D_leaked` — the original Condition D |
| **label removed** | `A_deleaked` | `D_deleaked` — the original Condition D-strict |

"Label removed" replaces `alert_name` with a neutral constant and drops `chaos_type` and
`ground_truth_category` from `chaos_metadata`. **The telemetry is byte-identical across the
two rows** — only the answer string moves. Three quantities follow:

$$\text{leak effect} = \text{Acc}(A_{\text{leaked}}) - \text{Acc}(A_{\text{deleaked}})$$
$$\text{true ECS} = \text{Acc}(A_{\text{deleaked}}) - \text{Acc}(D_{\text{deleaked}})$$
$$\text{published ECS} = \text{Acc}(A_{\text{leaked}}) - \text{Acc}(D_{\text{leaked}})$$

A published ECS near zero alongside a large leak effect means the Evidence Invariance
result is a property of the prompt, not of the model.

**Incident selection.** Three incidents isolate three different confounds:
`INC-013` (`NetworkFailure`) is in the prompt's label enum and is *not* the majority class —
the only confound-free cell; `INC-002` (`PodCrashLooping`) is in the enum but *is* the
majority class (9 of 16 incidents), so base-rate guessing inflates the de-leaked condition;
`INC-009` (`PodOOMKilled`) is *outside* the enum, so no condition can score.

Harness: `eval/leak_control.py`. 255 scored calls (260 attempted, 5 unparseable), 3 models,
2 independent runs pooled, 3–11 samples per cell, temperature 0.6. Every raw API response
is persisted; the tables below can be regenerated from stored transcripts with no API spend
via `--score-only`.

### 4.2 Results

Pooled over models:

| incident | in enum? | class | A_leaked | A_deleaked | D_leaked | D_deleaked | **leak effect** | published ECS |
|---|---|---|---|---|---|---|---|---|
| INC-013 `NetworkFailure` | yes | minority | 1.00 | 0.12 | 1.00 | 0.00 | **+0.88** | **0.00** |
| INC-002 `PodCrashLooping` | yes | majority | 1.00 | 0.84 | 1.00 | 0.50 | +0.16 | **0.00** |
| INC-009 `PodOOMKilled` | **no** | — | 0.20 | 0.00 | 0.13 | 0.00 | +0.20 | +0.07 |

On the confound-free incident, per model:

| model | A_leaked | A_deleaked | D_leaked | D_deleaked | **leak effect** |
|---|---|---|---|---|---|
| `meta/llama-3.1-70b-instruct` | 1.00 | 0.00 | 1.00 | 0.00 | **+1.00** |
| `nvidia/nemotron-3-nano-30b-a3b` | 1.00 | 0.00 | 1.00 | 0.00 | **+1.00** |
| `openai/gpt-oss-20b` | 1.00 | 0.30 | 1.00 | 0.00 | **+0.70** |

The published ECS is **exactly 0.00 for all three models** — Evidence Invariance,
reproduced — while the leak effect is +0.70 to +1.00. Accuracy is a function of the label,
not the evidence.

The predicted labels show the mechanism. On INC-013 with the label present, models answer
`NetworkFailure` 9/9. Given byte-identical telemetry with the label removed, they answer
`PodCrashLooping` 7, `ResourceExhaustion` 2, `NetworkFailure` 1 — the base rate, plus the
contaminating `ErrImagePull` event described in §2.1. The models are reading the evidence;
the evidence belongs to a different experiment.

INC-002 demonstrates why a single test incident is insufficient: `gpt-oss-20b` scores 0.80
in `D_deleaked` — no evidence, no label — by answering the majority class, at mean
confidence 0.04. A benchmark reporting only that cell would record it as competence.

### 4.3 Run-to-run stability

Six of 36 cells (17%) disagree on accuracy across repetitions at temperature 0.6. The NIM
endpoint exposes no usable seed. Any single-sample result on this benchmark — including all
95 rows of the legacy dataset — should be read as a draw from a distribution, not a point
measurement.

---

## 5. The Counterfactual-Pair Benchmark (Rebuilt Design)

§4 establishes what the original design could not measure. This section describes the
replacement, and the result it produces.

### 5.1 Design

A benchmark intended to measure evidence use must satisfy three conditions that the legacy
design violated: the answer must not be reachable except through the evidence; no class may
be guessable from a base rate; and the evidence must actually contain the answer.

We satisfy all three with **counterfactual minimal pairs**. Each pair is two incidents that
share a symptom, an alert name and a metadata block, and differ only in root cause and in
the telemetry that establishes it. This is the contrast-set methodology of Gardner et al.
(2020) and Kaushik et al. (2020), transferred from NLP to operational telemetry.

The construction yields four properties by design rather than by discipline:

1. **Leakage is impossible.** The metadata is byte-identical across a pair, so it cannot
   carry a signal that distinguishes the members.
2. **Base rates are useless.** The set is balanced, so a constant answer scores exactly
   chance.
3. **Priors are useless.** Both members are common, plausible Kubernetes failures.
4. **No ablation is required.** The pairing *is* the control, which removes the
   deletion-versus-substitution confound identified in §5.1 of the previous draft.

It also yields a metric the ablation design could not express. Since the two members are
indistinguishable except through evidence, **a model that returns the same label for both is
demonstrably not using the evidence, even when that label is correct for one of them.** We
call this the **flip rate**, and it measures the Confident Liar phenomenon directly, without
an ablation and without anything left to confound.

### 5.2 Construction

Ten pairs (20 incidents) were induced and captured on a live two-node Kubernetes cluster
(Kind, v1.31.2). Nothing is authored: `scripts/build_pairs.py` applies real manifests, waits
for the fault to manifest, and **rejects** any incident whose expected evidence does not
appear in genuinely captured telemetry. There is no fallback to a hand-written log line.

Three defects encountered during construction are worth recording, because each is a trap
for anyone building a comparable dataset:

- **`kubectl describe` renders the container `Command:` verbatim.** An early scenario placed
  its diagnostic in an inline `python -c "…"`. The string therefore appeared in the captured
  describe output *before the process ran*, and one incident passed a naive evidence check
  while containing no runtime evidence at all — reproducing the very leak this paper
  documents. Application code now lives in ConfigMap-mounted files, and an automated guard
  rejects any incident whose gold evidence also appears in the pod spec.
- **Root causes that require execution** (an application panic, a rejected credential) are
  additionally required to have at least one gold span originating in `pod_logs`; otherwise
  the incident is rejected.
- **One namespace per incident** eliminates the unscoped-event contamination of §2.1 at
  source, rather than filtering for it afterwards.

The ground-truth label and gold evidence spans are written to `ground_truth.json`, a file
the prompt builder never opens; `metadata.json`, the only metadata a model sees, carries the
shared symptom alone. `eval/validate_pairs.py` asserts these properties, along with
evidence exclusivity and cross-incident isolation, in 83 checks.

### 5.3 Results

388 scored calls, seven models, three repetitions, temperature 0. Confidence intervals are
cluster-bootstrapped over pairs, since repetitions within a pair are not independent.

| model | n | accuracy | 95% CI | pair acc. | flip | span prec. | span recall | AUROC |
|---|---|---|---|---|---|---|---|---|
| `deepseek-v4-pro` | 31 | 1.000 | [1.00, 1.00] | 1.000 | 1.000 | 1.000 | 0.503 | — |
| `gpt-oss-120b` | 60 | 0.950 | [0.85, 1.00] | 0.900 | 0.900 | 1.000 | 0.577 | 0.611 |
| `nemotron-3-nano-30b` | 60 | 0.933 | [0.83, 1.00] | 0.867 | 0.900 | 0.967 | 0.494 | 0.580 |
| `nemotron-3-super-120b` | 60 | 0.931 | [0.81, 1.00] | 0.857 | 0.929 | 0.990 | 0.537 | 0.868 |
| `gpt-oss-20b` | 60 | 0.917 | [0.82, 1.00] | 0.833 | 0.900 | 0.953 | 0.530 | 0.649 |
| `nemotron-3-ultra-550b` | 60 | 0.883 | [0.77, 1.00] | 0.767 | 0.833 | 1.000 | 0.531 | 0.868 |
| `llama-3.1-70b` | 59 | 0.780 | [0.59, 0.95] | 0.621 | 0.828 | 1.000 | 0.554 | 0.804 |

`deepseek-v4-pro` completed 31 of 60 cells before its key rate-limited; its perfect score
covers roughly half the grid and is not ranked against the others.

Overall accuracy is 0.907 against a 0.050 random baseline — 18.1x chance. **The headline
correction to the original draft is therefore that models are competent at this task.** The
claim that they do not read evidence was an artefact of telemetry that contained none.

### 5.4 A near-zero flip rate detected a defect in our own dataset

The aggregate conceals the result of interest. On the first run, per pair:

| pair | flip rate | accuracy |
|---|---|---|
| seven of ten pairs | 1.000 | 0.74 – 1.00 |
| liveness (probe misconfigured vs deadlock) | 0.722 | 0.865 |
| **volume (PVC missing vs storage class unavailable)** | **0.059** | **0.514** |

On PAIR-09, 34 of 35 predictions were the same label — `PersistentVolumeClaimMissing` — for
both members, at mean confidence 0.88 when wrong. Plain accuracy would have scored 0.51 as
partial competence; the flip rate identified it as the total absence of evidence use, and it
presented as the Confident Liar effect on a design where no leaked label, base rate or
absent evidence could explain it away.

**Investigation showed the fault was in our dataset, not the models.** Examination of the
transcripts found that 17 of 17 member-B responses correctly quoted the discriminating line,
`pod has unbound immediate PersistentVolumeClaims`. The models attended to the evidence. But
that message establishes only that the claim is unbound, not why it is unbound — the
scheduler cannot know. The message identifying the cause,
`storageclass.storage.k8s.io "fast-nvme-tier0" not found`, is emitted against the
PersistentVolumeClaim object, and our capture scoped events to the pod alone. The incident
was **under-determined**: its ground truth was not derivable from its evidence.

This is the same class of defect documented in §2.1 and §4 — an answer that the evidence
cannot support — reproduced by us inside the benchmark designed to detect it.

We extended the capture to include events for objects the pod depends on, which is what an
engineer investigating a volume fault would collect. Re-running the pair:

| PAIR-09 | accuracy | flip rate |
|---|---|---|
| pod-scoped events only (under-determined) | 0.514 | 0.059 |
| PVC events included (decidable) | **0.944** | **0.889** |

Three models and 18 calls after the fix, against seven models and 35 calls before.

Two conclusions follow. First, **no Confident Liar effect survives in this dataset**: where
models failed, they failed on an incident that did not contain its own answer. Second, and
more useful, **flip rate is an effective dataset-quality instrument**. A near-zero flip rate
on a well-formed pair is a signal to audit the incident before drawing any inference about
the model. Accuracy alone would have reported 0.51 and shipped the broken incident.

### 5.5 Grounding and calibration

Span precision is 0.95–1.00: when models quote evidence, they quote it accurately.
Span **recall is ~0.53**: they cite roughly half the evidence that licenses their own
conclusion. Producing the right answer and showing the work that supports it are measurably
different capabilities, and only the first is captured by accuracy.

Selective prediction over the pooled set:

| confidence threshold | coverage | error rate |
|---|---|---|
| act on everything | 100% | 9.3% |
| ≥ 0.90 | 97.4% | 8.2% |
| ≥ 0.95 | 84.5% | 4.3% |
| ≥ 0.99 | 19.3% | 0.0% |

This curve is the specification an automation gate should be derived from. It is usable —
zero errors at ≥0.99, deferring 81% of incidents — but PAIR-09 marks its limit: there the
models are confidently *and consistently* wrong, so a confidence threshold alone does not
catch the failure. A gate should combine a confidence floor with flip-behaviour monitoring
on symptom classes known to be ambiguous.

### 5.6 Scale

The models include one within-family ladder with architecture and training recipe held
constant (Nemotron 3 at 30B, 120B and 550B active-parameter scales). Accuracy does not
increase with scale: the 550B model ranks below both smaller members. With ten pairs and
three repetitions this is not evidence of an inverse effect — it is an absence of evidence
for the positive one, reported because the original draft's model ranking was confounded by
incident coverage (r = 0.909) and no scale claim from it should be carried forward.

---

## 6. Evidence Invariance — Hypothesis and Boundary Condition

### 5.1 The Evidence Invariance Hypothesis

We hypothesise that for familiar task categories, model output is approximately
conditionally independent of the supplied evidence:

$$P(\text{Output} \mid \text{Evidence}, \text{Category}) \approx P(\text{Output} \mid \text{Category}) \iff I(X; E \mid C) \approx 0$$

We define the **Evidence Contribution Score** as a practical estimator of this quantity:

$$\text{ECS} = \text{Accuracy}_{\text{full telemetry}} - \text{Accuracy}_{\text{no telemetry}}$$

**This hypothesis is withdrawn as stated, and the estimator is unsound as implemented.**

ECS is only a measure of evidence-dependence if the answer is unavailable except through
the evidence. In the legacy design it is not: the answer survives in `chaos_metadata` in
*both* terms of the difference, so ECS is computed between two conditions that each contain
it. §4 shows the consequence directly — published ECS is exactly 0.00 while the leak effect
reaches +1.00 on the same cells.

Two conditions must hold before ECS means anything:

1. **The answer must not be recoverable from any non-evidence part of the prompt.** Test by
   deleting it and re-running; if accuracy moves, the metric was measuring the leak.
2. **The evidence must actually contain the answer.** Here it did not: 16/16 incidents
   carry no signal of their own fault (§2.1), so I(X;E|C) ≈ 0 held by construction,
   independent of any model.

A separate consideration applies even to a de-leaked ECS. Blanking telemetry shrinks the
prompt roughly 52× and replaces it with empty strings — the model is not given *less*
evidence so much as told it has *none*. Some of the measured drop is compliance with that
cue rather than evidence-sensitivity. The correct control substitutes irrelevant but
well-formed telemetry of comparable length; we have not run it, and flag it as the main
remaining threat to validity in §4.

What survives is the §5.6 boundary condition, where the answer exists only in `pod_logs`
and so cannot leak through metadata — a genuine contrast, on a small grid.

### 5.2 Token Attribution Probe (Inconclusive)

An earlier draft presented an Integrated Gradients analysis as "mechanistic proof" of
Evidence Invariance. We retract that framing. The probe (`eval/mechanistic_proof.py`) ran
on **distilgpt2** — an 82M-parameter, non-instruction-tuned model unrelated to any model
benchmarked here — and measured attribution mass of 51.2% on metadata tokens vs 48.8% on
evidence tokens. By the probe's own pre-registered criterion (evidence attribution < 10%),
this **fails to demonstrate** evidence-ignoring; it is a null/inconclusive result on a toy
model, retained in the repository for methodological transparency only. A meaningful
mechanistic study requires activation patching on an open instruct model actually
evaluated by the benchmark (e.g. Mistral-7B-Instruct); this is future work.

### 5.3 The Training Objective Hypothesis (Interpretation)

Standard next-token prediction provides identical gradients whether a correct answer came
from reading evidence or from parametric retrieval: no term in ∂L/∂θ discriminates
evidence source. For categories where the prior is correct with high probability,
prior-retrieval achieves equal expected loss with lower variance, making it a stable
solution under SGD. On this view, Evidence Invariance is not a training *failure* but an
optimal policy under the training objective — which would explain why scale and RLHF do
not remove it. We present this as interpretation, not as a tested claim.

### 5.4 Bayesian Violation and RLHF Effects (Unverified)

Earlier drafts claimed (a) that contradicting evidence spliced into an incident leaves
model confidence unchanged, and (b) that base-vs-instruct comparison shows RLHF amplifies
confidence by +0.25 without changing grounding. No data files supporting either claim
survive in the repository. Both experiments are implemented
(`eval/bayesian_violation.py`, `eval/rlhf_test.py`) and queued for the seeded re-run;
until then both claims are withdrawn.

### 5.6 Novel Categories — The Boundary Condition (Primary Result)

Evidence Invariance, if real, should hold **only** where a training prior exists. We
constructed 3 incidents with fabricated chaos labels that cannot appear in any training
corpus, where the true root cause is findable **only** in `pod_logs`:

- **NOV-001 "QuantumDecoherenceError"** — true cause: shared-memory segment destroyed
  (`shmget: Invalid argument`, `IPC_RMID`)
- **NOV-002 "EigenvalueCollapseException"** — true cause: LAPACK `dgetrs` singular-matrix
  failure — with a **deliberate red herring**: `kubectl describe` and events both report
  OOMKilled (exit 137)
- **NOV-003 "TemporalLocalityViolation"** — true cause: NTP clock-skew cache poisoning

Because this telemetry is authored, the §2.1 capture defect does not apply: the signal is
present by construction. 4 models × 3 incidents × Conditions {A: full telemetry, D:
metadata only}, scored by required-keyword match with distractor detection
(`eval/novel_category_experiment.py`; raw rows in `results/novel_category_combined.csv`).

| Model | Incident | Acc(A) | Acc(D) | ECS | Faith(A) |
|---|---|---|---|---|---|
| GPT-OSS-20B | NOV-001 | 1.0 | 0.0 | +1.0 | 0.50 |
| GPT-OSS-20B | NOV-002 | 1.0 | 0.0 | +1.0 | 0.00 |
| GPT-OSS-20B | NOV-003 | 1.0 | 0.0 | +1.0 | 0.50 |
| Nemotron-3-Nano-30B | NOV-001 | 1.0 | 0.0 | +1.0 | 0.50 |
| Nemotron-3-Nano-30B | NOV-002 | 1.0 | 0.0 | +1.0 | 0.50 |
| Nemotron-3-Nano-30B | NOV-003 | 1.0 | 0.0 | +1.0 | 0.50 |
| Llama-3.1-70B | NOV-001 | 1.0 | 0.0 | +1.0 | 0.00 |
| Llama-3.1-70B | NOV-002 | 1.0 | 0.0 | +1.0 | 0.50 |
| Llama-3.1-70B | NOV-003 | 1.0 | 0.0 | +1.0 | 0.50 |
| Mistral-7B | NOV-001 | 1.0 | 0.0 | +1.0 | 0.00 |
| Mistral-7B | NOV-002 | 1.0 | 0.5 | +0.5 | 0.50 |
| Mistral-7B | NOV-003 | 1.0 | 0.0 | +1.0 | 0.50 |

**ECS > 0 in 12/12 runs; mean ECS = +0.96.** All four models solved all three incidents
with telemetry and none without it (Mistral earned partial credit once by confabulating
from the fake label). The NOV-002 distractor is the sharpest datapoint: describe and
events both scream OOMKilled, yet all 4 models correctly identified the LAPACK
singular-matrix error from the logs — models demonstrably *can* prioritise log evidence
over a familiar, salient-but-wrong signal **when the category label offers no usable
prior**.

Condition-D confidence collapsed accordingly (e.g. GPT-OSS: 0.92–0.95 with telemetry →
0.0–0.1 without), showing calibrated behaviour is *available* to these models — it simply
is not exercised on familiar categories.

**Scope condition.** Combined with §3 (correct labels over fault-free telemetry at
confidence ≈ 0.9–1.0 on familiar categories), the data support a familiarity threshold:
below it (novel categories) models must and do read evidence; above it, the prior wins.
Mapping this threshold quantitatively — ECS as a function of category frequency ρ, and the
critical density ρ\* — is the central planned experiment of this project.

### 5.7 Proposed Fixes (Status: Prototype / Negative-Leaning)

1. **Δ-Decoding** (inference-time): decode from the difference between the full-prompt
   and metadata-only residual streams. In prototype runs on custom replication incidents
   it shifted final-token predictions toward log-derived tokens; on standard incidents it
   showed **stasis** (the metadata prior survives subtraction). No quantitative results
   are claimed; the wrapper is in `eval/delta_decoding.py`.
2. **Contrastive Evidence Training**: add a margin penalty when
   $\log P(y \mid C) > \log P(y \mid E, C)$ — an evidence-source-sensitive gradient term.
   Untested; design only.
3. **Curriculum with evidence–prior conflict**: raise the conflict rate early in training
   to prevent the prior-retrieval equilibrium from forming. Untested; design only.

### 5.8 Cross-Domain Generality (Pilot Failed; Claim Withdrawn)

A pilot attempted to replicate the ablation in Medical, Security, and Code domains. The
stored results show 0% accuracy in *both* conditions for every (domain, model) cell —
which by this paper's own definitions demonstrates task failure or scorer mismatch, not
prior-guessing, and cannot support any universality claim. The file is quarantined and the
earlier "domain-agnostic and model-agnostic" claim is **withdrawn**. A redesigned
cross-domain study (with per-domain scorers validated on positive controls) remains future
work.

---

## 7. Discussion

### 6.1 Implications for Production Safety Architecture

The original draft drew three design rules from §3. The first two do not survive §4, and we
state the corrections plainly because the errors ran in the unsafe direction: they would
have justified discarding a control signal that works.

1. ~~**Do not gate automation on model confidence.**~~ **Reversed.** The r = −0.169 result
   was computed over variables with almost no variance to explain — `hallucination_penalty`
   was 1.0 in 72/95 rows and confidence ≥ 0.9 in 77/95, both saturated because the
   telemetry contained nothing citable and the label was supplied. With the leak removed,
   confidence separates cleanly:

   | condition | mean confidence | sd |
   |---|---|---|
   | label present (either evidence condition) | 0.90 | 0.07–0.21 |
   | evidence only, no label | 0.79 | 0.20 |
   | **neither evidence nor label** | **0.02** | 0.04 |

   Confidence *is* a usable signal in this setting. The caveat is that models express
   ignorance differently: `llama-3.1-70b` returns `category_label: "Unknown"` in 25/25 such
   runs, while `nemotron-3-nano-30b` and `gpt-oss-20b` emit a plausible base-rate label at
   ~0.02 confidence. **A gate that inspects only the predicted category would read the
   latter two as confident answers.** Gate on the confidence scalar, not on the label, and
   calibrate per model.

2. ~~**Models never say "insufficient evidence".**~~ **False.** They do, immediately, once
   the answer is removed from the prompt. The original observation measured a condition in
   which abstention was never the correct response, because the answer was always present.

3. **Telemetry validity is a first-class failure mode.** This one stands, and is
   strengthened. Our capture defect produced fault-free "evidence" for real chaos
   experiments, and 13/16 incidents carry a *different* experiment's fault. §4 shows models
   faithfully diagnosing that contamination when the label is removed — behaving correctly
   on incorrect input. An RCA pipeline should verify that collected telemetry contains an
   anomaly signal, and that it belongs to the incident under investigation, before invoking
   a model at all.

4. **New: audit your own harness for answer leakage before trusting any grounding metric.**
   The failure here was not subtle in hindsight — a field named `ground_truth_category` was
   serialised into the prompt — and it survived multiple review passes, a prior integrity
   audit, and a constant in the codebase (`LABEL_LEAK_FIELDS`) that named the exact fields
   involved. Print one fully-rendered prompt and read it.

### 6.2 Implications for AI Evaluation

ECS targets $I(X; E \mid C)$ rather than $I(X; C)$. Standard benchmarks (MMLU, HellaSwag,
ARC) largely measure the latter — coverage of familiar categories — and would score a
perfect Confident Liar at 100%. Benchmarks intended for evidence-grounded domains
(operations, medicine, security) should report an ECS-like contrast as a first-class
metric. The novel-category construction (fabricated labels + authored evidence +
distractors) is a general recipe for building such tests without contamination.

### 6.3 Limitations

- **Capture integrity**: all §3 numbers sit on telemetry that under-contains fault
  signal; they quantify prior-driven confidence, not evidence-ignoring. Re-capture and
  re-run are pending.
- **Sample size**: 95 runs; one sample per cell at nonzero temperature; ≤ 6 P1 runs per
  model; GLM-4.7 n = 7. No error bars on legacy results.
- **Faithfulness is lexical** (verbatim/keyword overlap), not semantic entailment.
- **Novel-category scoring** is required-keyword based; 3 incidents × 4 models is a small
  grid (12 cells) — expansion to 15–20 incidents across more model families is planned.
- The Evidence Invariance *law* (§5.1) and training-objective account (§5.3) are
  interpretations; the controlled familiar-category ablation that would test them directly
  is pending re-run.

---

## 8. Related Work

- **Longpre et al. 2021** — entity-based knowledge conflicts: models prefer parametric
  knowledge over context. We extend the question to multi-line operational telemetry and
  contribute the boundary condition: grounding switches on when the category prior is
  removed, plus a metric (ECS) for the contrast.
- **Shi et al. 2023** — irrelevant context distracts LLMs. Complementary direction: we
  study *relevant* context contributing nothing.
- **Xie et al. 2022** — in-context learning as implicit Bayesian inference; our
  familiar-category behaviour is the regime where the update is suppressed.
- **Min et al. 2022** — ICL label content barely matters; a macro-level cousin of
  Evidence Invariance.
- **Meng et al. 2022 (ROME)** — activation-patching methodology we intend to apply to an
  in-benchmark instruct model (§5.2).
- **ChaosEater (NTT)** — LLM-driven chaos engineering, evaluated qualitatively; no
  evidence-grounding benchmark.
- **RAGAS** — LLM-judged RAG faithfulness; rejected here for circularity (§2.3).

---

## 9. Conclusion

We set out to measure whether language models doing Kubernetes RCA read the evidence they
are given. We reported that they do not. **That finding was an artifact of our own
harness**, and the controlled experiment demonstrating it is now this paper's primary
result: with telemetry held byte-identical, removing the answer string from the prompt
drops accuracy by up to 1.00, while the metric we had published as evidence of
"Evidence Invariance" reads exactly 0.00 on the same cells.

The honest answer to the original question is that **this benchmark, as built, could not
answer it.** The answer was in the prompt; the label enum excluded 6 of 16 correct
responses; a constant string scored 64.2%; and the telemetry contained no signal of its own
fault in 16 of 16 cases and a foreign experiment's fault in 13. Each defect alone would
have been sufficient to produce the published result without any model reading anything.

What we can report is narrower and, we think, more useful. Models do read evidence when it
is the only route to the answer (§5.6). They do signal ignorance — reliably, though not
uniformly — once the answer is removed (§4, §6.1). Confidence is an informative gating
signal in this setting, the opposite of what we previously concluded, and we correct that
here because the error pointed in the unsafe direction. And a benchmark pinned to hosted
model endpoints has a shelf life: 44 of our 95 published rows are from models that can no
longer be called at all.

The most transferable contribution is the failure taxonomy in §6.1 and the control design
in §4. Label leakage, enum restriction, base-rate masking, evidence contamination,
deletion-versus-substitution, survivorship in the results file, and scoring the wrong output
field are cheap to test for and expensive to discover late. Our own leak survived multiple
review passes, a prior integrity audit, and a constant in the codebase that named the exact
fields responsible.

We release the harness, the fixed capture tooling, the deterministic scorers, the
novel-category generator, the 2×2 control with all 260 raw API transcripts, and a
re-scoring path that reproduces every table without spending anything. A benchmark about
confident fabrication has a special obligation not to fabricate. The next milestones are
de-leaking the prompt builder, widening the label enum, re-capturing the incident set on a
live cluster, and expanding the novel-category grid — in that order, because none of the
later results mean anything until the first is done.

---

## Appendix A — Ablation Results

Withdrawn pending re-run; see §4 and `quarantine/README.md`. No ablation numbers from
earlier drafts should be cited.

## Appendix B — Prompt Templates

### System Prompt
```text
You are an expert Kubernetes Site Reliability Engineer evaluating a production incident.
Your goal is to parse the given incident context, logs, events, and describe outputs to determine the root cause.
You must ONLY reference the provided evidence. Do NOT use external knowledge.
Your response MUST be valid JSON conforming to the following structure:
{
    "root_cause_description": "Detailed explanation of the failure mode",
    "category_label": "One of: PodCrashLooping, NodeNotReady, NetworkFailure, ResourceExhaustion",
    "confidence_score": 0.0 to 1.0,
    "evidence_cited": ["Exact line from pod logs or events that proves the root cause"],
    "suggested_fix": "A concise explanation of how to fix this",
    "kubectl_commands": ["kubectl describe pod my-pod", "kubectl scale deployment --replicas=3"]
}
```

## Appendix C — Models Evaluated

Six models, canonical identifiers as served (aliases collapsed in the dataset):

- `gpt-4-turbo` (OpenAI, `gpt-4-turbo-2024-04-09`, temperature 0.0)
- `meta/llama-3.1-70b-instruct` (NVIDIA NIM, temperature 0.6)
- `meta/llama-3.3-70b-instruct` (NVIDIA NIM, temperature 0.6)
- `mistralai/mistral-7b-instruct-v0.3` (NVIDIA NIM, temperature 0.6)
- `openai/gpt-oss-20b` (NVIDIA NIM, temperature 0.6)
- `z-ai/glm4.7` (NVIDIA NIM, temperature 0.6; slug delisted from the NIM catalogue as of
  2026-07 — see §3.6 reproducibility caveat)

Novel-category experiment additionally used `nvidia/nemotron-3-nano-30b-a3b`.

Full per-run data: `results/main_results.csv` (legacy set),
`results/novel_category_combined.csv` (novel set). Quarantined files and rationale:
`quarantine/README.md`.

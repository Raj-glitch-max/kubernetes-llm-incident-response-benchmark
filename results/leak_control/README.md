# Label-leak control experiment

Produced by `eval/leak_control.py`. Read that file's module docstring first — it
explains the defect this experiment exists to measure.

## What is in here

| File | Contents |
|---|---|
| `leak_control_results.csv` | one row per API call, including failed and unparseable ones |
| `transcripts/` | the full request and response JSON for every call |
| `pilot.log` | the run's stdout |
| `aborted_run_partial/` | a run that was killed partway; 80 transcripts, re-scored offline |

`aborted_run_partial/` is kept because the calls were real and the transcripts are
complete — the run died before it could write its CSV, not before it got answers.
It covers llama-3.1-70b and gpt-oss-20b on INC-002 and INC-013 (INC-009 is absent:
that block was lost to HTTP 429s). Rebuild its CSV with no API spend:

```bash
PYTHONPATH=$PWD python eval/leak_control.py \
    --score-only results/leak_control/aborted_run_partial \
    --out results/leak_control/aborted_run_partial/rescored.csv
```

`--score-only` works on any transcript directory. Transcripts, not the CSV, are the
record of what the model said; if the scorer changes, re-score rather than re-spend.

Unlike `results/main_results.csv`, **nothing here is filtered by success**.
`ai/llm_engine.py` calls `sys.exit(1)` on any exception and writes no row, so the
legacy dataset contains only runs that happened to parse; the ragged per-model n
(7 / 14 / 16 / 16 / 21 / 21) is consistent with silent drops. Rows here carry an
`error` column instead, so the denominator is real.

## The design

Two switches applied to the prompt `ai/llm_engine.py` builds:

|  | evidence present | evidence blanked |
|---|---|---|
| **label leaked** | `A_leaked` — byte-identical to the legacy prompt | `D_leaked` — the paper's Condition D |
| **label removed** | `A_deleaked` | `D_deleaked` — the paper's Condition D-strict |

"Label removed" means `alert_name` is replaced with a neutral string and
`chaos_type` / `ground_truth_category` are dropped from `chaos_metadata`. The
telemetry is untouched — only the answer string moves.

Three quantities follow:

```
leak_effect = Acc(A_leaked)   - Acc(A_deleaked)    effect of the leak, evidence constant
true_ecs    = Acc(A_deleaked) - Acc(D_deleaked)    effect of evidence, no leak
repo_ecs    = Acc(A_leaked)   - Acc(D_leaked)      the ECS the paper reports
```

`repo_ecs ≈ 0` alongside a large `leak_effect` means the "Evidence Invariance"
result is a property of the prompt, not of the model.

## Incident choice

- `INC-002` — `PodCrashLooping`; in the system prompt's 4-label enum, and the
  majority class (9 of 16 incidents). Expect base-rate guessing to inflate
  `A_deleaked`.
- `INC-013` — `NetworkFailure`; in the enum but not the majority class. The
  cleanest cell: a model with no leaked label has no base-rate route to it.
- `INC-009` — `PodOOMKilled`; **outside** the enum, so a prompt-compliant model
  cannot score on it at all. Included to show the enum defect is separable from
  the leak.

## Caveats

- Temperature 0.6, matching the legacy NIM runs. NIM exposes no usable seed, so
  these are not bit-reproducible; the `--reps` samples are what make the spread
  visible.
- `A_leaked` is a reproduction of the legacy condition, not of the legacy *run* —
  three of the six benchmarked models can no longer be called (`z-ai/glm4.7`
  HTTP 410, `mistralai/mistral-7b-instruct-v0.3` HTTP 404,
  `meta/llama-3.3-70b-instruct` times out), so 44 of the 95 published rows are
  not reproducible at any price.
- Accuracy here uses the repo's own `score_rca_accuracy` (exact string match), so
  it inherits the enum problem by design. That is deliberate: the point is to
  isolate the leak, holding every other flaw constant.

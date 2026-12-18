# Label-leak control experiment

Produced by `eval/leak_control.py`.

## Files

- `leak_control_results.csv` — 180 API calls (176 scored, 4 API/JSON errors) across 3 models (`meta/llama-3.1-70b-instruct`, `nvidia/nemotron-3-nano-30b-a3b`, `openai/gpt-oss-20b`), 3 incidents (`INC-002`, `INC-009`, `INC-013`), 4 conditions, and 5 repetitions.
- `transcripts/` — full request and response JSON for each completed call, re-scorable offline:

```bash
PYTHONPATH=$PWD python eval/leak_control.py \
    --score-only results/leak_control/transcripts \
    --out results/leak_control/leak_control_results.csv
```

## Design

Two switches applied to `ai/llm_engine.py`'s legacy prompt payload:

| | Evidence present | Evidence blanked |
|---|---|---|
| **Label leaked** | `A_leaked` (legacy baseline) | `D_leaked` |
| **Label removed** | `A_deleaked` | `D_deleaked` |

"Label removed" replaces `alert_name` with `"IncidentAlert"` and removes `chaos_type` and `ground_truth_category` from `chaos_metadata`.

## Incident choice

- `INC-013` (`NetworkFailure`) — inside the 4-label enum and not the majority class. Isolates the leak effect cleanly (`A_leaked = 1.000`, `A_deleaked = 0.133`, `D_leaked = 1.000`, `D_deleaked = 0.000`; leak effect `+0.867`).
- `INC-002` (`PodCrashLooping`) — inside the enum and the majority class (9/16 incidents). Base-rate guessing keeps `A_deleaked = 0.867` and `D_deleaked = 0.600`.
- `INC-009` (`PodOOMKilled`) — outside the 4-label enum, so a compliant model scores near zero across all conditions.

## Caveats

- Temperature 0.6 (matching the legacy NIM runs; NVIDIA NIM exposes no usable seed).
- Three legacy models (`z-ai/glm4.7`, `mistralai/mistral-7b-instruct-v0.3`, `meta/llama-3.3-70b-instruct`) are no longer callable on NIM (410/404/timeout).

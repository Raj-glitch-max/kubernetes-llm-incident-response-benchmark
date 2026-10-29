# Who wrote this

This benchmark was built by one maintainer, Raj Patil, using Claude Code as an
implementation tool. The research question, the chaos scenarios, the novel-category
design, and the decision to publish the negative result are the maintainer's. Much of
the implementation, and the July–August 2026 audit described below, was AI-assisted.

I state that plainly for the same reason [Atlas](https://github.com/Raj-glitch-max/atlas)
does: a project whose subject is *confident claims that outrun their evidence* cannot be
cagey about its own provenance without failing its own thesis.

## What the git history shows, and does not

Unlike Atlas, this repository's commits carry **no `Co-Authored-By: Claude` trailers**. The
initial development ran 2026-03-07 to 2026-03-09 — thirty commits in three days, including
single commits of 84 files and 6,526 lines. That cadence is not consistent with unassisted
authorship, and I would rather say so than let a reader work it out and wonder what else
was unstated. Future commits will carry the trailer.

The history also contains two commits, `91cbb45` and `52a9c25`, titled *"remove legacy
contributor mentions"* and *"ensure Raj is sole contributor in metadata"*. Earlier commits
and `.agents/rules/` reference other names from an initial collaborative scaffold that did
not continue. The work in this repository is mine; the scrubbing commits are noted here so
the history reads honestly rather than tidily.

## Why this matters for the results

It matters concretely, not just ethically.

The defect this project's second audit found — the ground-truth label serialised into every
prompt in a field named `ground_truth_category`, then scored by exact match against itself —
is a characteristic AI-assisted failure. Each piece is locally reasonable: pass the incident
metadata to the model; score the predicted label against ground truth; keep the metadata
intact in the ablation. Nothing is wrong until you read the rendered prompt end to end, and
nothing in the loop forced anyone to do that. The codebase even contained a constant named
`LABEL_LEAK_FIELDS` listing the exact fields responsible, used only in one condition.

Documentation drift ran the same way. The README asserted results the CSVs no longer
supported; `arxiv/main.tex` reported a `cmd_executability` column that is all-zero in every
data file; figures were generated from data that was later withdrawn. Confident prose
accumulates faster than anyone re-checks it.

The countermeasures now in the repository exist because of that, not in anticipation of it:

- `make reproduce` — re-derives every number asserted in the README and the paper from the
  committed data and fails CI if any of them drifts.
- `eval/leak_control.py` — the 2×2 control that separates the leak from the evidence, with
  every raw API transcript persisted and re-scorable offline.
- Failed and unparseable API calls get result rows instead of `sys.exit(1)`, so a run's
  denominator cannot quietly shrink.
- `eval/rescore.py` refuses to run when it would drop columns it does not recognise. It
  previously overwrote the paper's input file in place, silently, on a bare invocation.

## Scope

Raj Patil is the sole author and is responsible for every claim in this repository,
including the withdrawn ones. AI assistance does not transfer responsibility for a
published result, and is not offered here as an excuse for one.

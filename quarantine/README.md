# Quarantined results

Files moved here during the Tier-0 integrity pass (2026-07-07) because they show signs of
being templated/placeholder rather than measured, and cannot currently support any paper claim.
Kept (not deleted) so the original data isn't lost — do not cite these until replaced by a
real, seeded re-run per CONFIDENT_LIARS_AUDIT.md Tier 1.

## ablation_results.csv
All 64 rows (4 models × 16 incidents) are the byte-identical tuple
`condition_A=1.0, condition_B=0.0, condition_C=0.0, condition_D=1.0, ecs_score=0.0`.
This is internally impossible as real data: Condition D (metadata only, all telemetry
blanked) scores *higher* than Conditions B/C, which contain strictly more information than D.
It also contradicts the paper's own Appendix A, which reports different B/C/D values for the
same incidents. Real ablation data needs actual per-condition API calls against
data/incidents/ — which, per the capture-script fix, first need telemetry that actually
contains fault signal.

## figures/
Charts of data this project has withdrawn. Moved out of `figures/` on 2026-08-02 so that
no plot of a retracted result stays where a reader would take it for a current one.

- `fig5_ablation.png`, `fig6_dstrict_comparison.png` — plot `ablation_results.csv`, the
  64-row byte-identical grid quarantined below. They are pictures of data that could not
  have been measured.
- `mechanistic_proof_med.png` — the distilgpt2 Integrated-Gradients probe, retracted as
  inconclusive (paper §5.2): an 82M non-instruction-tuned model unrelated to any model
  benchmarked here, which failed its own pre-registered criterion.

The figures remaining in `figures/` plot `results/main_results.csv`. That data is real but
confounded (see the label leak, paper §4); the charts predate the 2026-07 correction and
are not regenerated. Nothing in the README or the paper embeds them.

## novel_incidents_results_DRYRUN.csv
Moved out of `results/` on 2026-07-28. All 60 rows are `--dry-run` output from
`eval/novel_incidents.py`: every `root_cause_snippet` reads `[DRY-RUN] <condition> on
NOVEL-00x`. No model was ever called. It was sitting in `results/` — the directory the
project treats as paper inputs — under a name indistinguishable from real data. Never cite.

## cross_domain_results.csv
All 6 rows show accuracy = 0 in *both* the full-telemetry and empty-telemetry conditions.
By the paper's own definition, "prior guessing" requires *high* accuracy without evidence —
zero accuracy everywhere is just failure, not a demonstration of the Confident Liar mechanism.
This file currently proves the opposite of what section 5.8 claims from it.

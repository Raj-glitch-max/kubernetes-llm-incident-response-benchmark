# Archived Figures

These figures were generated from the legacy confounded dataset and are **retracted**.

| Figure | Original Claim | Why Retracted |
|--------|----------------|---------------|
| `figure1_quadrant.png` | Confident Liar quadrant (accuracy vs faithfulness) | Based on 95-run dataset where prompt leaked ground truth; telemetry contained no fault signal. |
| `figure2_p1risk.png` | P1 Severity Risk Rate by model | Same confounded dataset; "inverse safety profile" claim reversed in paper §3.4. |
| `figure3_novel.png` | Novel-category results visualization | The novel-category experiment itself is sound (authored telemetry), but this specific figure may not match current data. Regenerate from `results/novel_category_combined.csv` if needed. |

**Do not cite these figures.** The current paper draft (`paper/paper_draft.md`) no longer embeds them. Current figures are generated from `results/leak_control/` and `results/pairs/` via `eval/plot_leak_control.py` and `eval/plot_pairs.py`.
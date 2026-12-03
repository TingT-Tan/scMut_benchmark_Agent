# Results and reports

Open `report.html` in a browser to inspect input checks, variant counts, caller performance, concordance and reference sensitivity. The synthetic report includes results for two samples, two callers and two reference sets. Figures are embedded in the HTML for offline viewing. Keep the output directory together when sharing linked tables or archives. [Synthetic example](../examples/README.md)

## Reading the tables

| Saved file | Contents |
| --- | --- |
| `tables/performance.tsv` | Per-unit counts and accuracy metrics for each caller and reference. |
| `tables/summaries.tsv` | Macro means and the number of units with a defined value for each metric. |
| `tables/reference_sensitivity.tsv` | Paired differences between reference sets, in percentage points. In the example, the contrast is GATK+FreeBayes minus GATK-only. |
| `tables/jaccard_by_sample.tsv` | Caller intersections, unions and Jaccard concordance for individual samples. |
| `figures/` | PNG and PDF figures produced by the fixed R plotting functions. |
| `benchmark/` and `provenance/` | Evaluation settings, saved results, software versions and plotting records. |

Precision is `TP_call / (TP_call + FP)`. Recall is `TP_truth / (TP_truth + FN)`. F1 is their harmonic mean. A zero denominator leaves precision or recall undefined. F1 is undefined if either input is undefined, and is zero when both are defined and zero. In the pooled example, macro means give each sample with a defined metric equal weight. Compare callers across the same set of samples under the same reference.

Jaccard concordance is the number of distinct alleles shared by both callers divided by the number reported by either. It is undefined when both sets are empty. High agreement alone cannot establish accuracy. [Variant and matching rules](input_format.md#variant-and-matching-rules)

## Exporting a saved report

To create a copy with downloadable archives, use `scmut report --run ./examples/precomputed_results --out ./outputs/base_report` from the release or repository root. The destination must be new. This command uses the saved tables and figures. `--replot` additionally uses R to redraw the PNGs and check their hashes against the saved images.

Paths in the bundled example's provenance were made portable. Some recorded hashes identify files as they existed at the time of the original calculation. [Example provenance note](../examples/precomputed_results/provenance/release_example_note.txt)

## Optional interpretations

The base report can be read independently of an API interpretation. If interpretation fails on a selected report containing `scope_manifest.json`, use `scmut interpret --report REPORT_DIR --out NEW_DIR --api-env "$HOME/.config/scmut/api.env"` and review the confirmation prompt. This creates a separate report copy and reuses the existing tables and figures. Check any model-generated comparisons against the selected samples, references and tabulated values.

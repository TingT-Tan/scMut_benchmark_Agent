# Troubleshooting

## Installation and runtime

| Symptom | What to check |
| --- | --- |
| `wheelhouse/` is missing | The offline wheels are part of the full release asset. From a source checkout, use `python -m pip install .` in a virtual environment. |
| The SIF is missing or fails checksum verification | Obtain the release image from the maintainer or its confirmed public record. Verify the file with `containers/SHA256SUMS`. You can explore saved results while waiting for the image. |
| The runtime executable cannot be found | Check `command -v apptainer` and `command -v singularity` on the Linux execution host. Load the cluster's runtime module if required. The saved-result `--sif` option specifically invokes `singularity`. |
| A workspace or image was moved | Run `python3 scripts/prepare_example.py --sif "$SCMUT_SIF"` again to update the local example settings. Pass the new file with `--settings`. |
| An output directory already exists | Choose a new output path in the pipeline configuration or with `scmut report --out`. |

## API and terminal sessions

| Symptom | What to check |
| --- | --- |
| HTTP 401 | Verify the key, API base URL and provider account in the selected private configuration file. |
| HTTP 429 | Check the provider's rate limit, quota and billing status before retrying. |
| HTTP 503 or a timeout | Check provider availability and network access. After an interrupted request, inspect `/status` before resubmitting work. |
| Invalid response or rejected tool calls | Verify the model ID and that the endpoint implements Chat Completions with function/tool calling. Check whether the provider requires `/v1` in its base URL. |
| A completed report lacks an optional interpretation | Use the interpretation-only retry on a new report copy. [Report instructions](output_report.md#optional-interpretations) |
| Live terminal rendering is unavailable | `--plain` selects static output. Redirected output and terminals with limited capabilities use a text fallback. |

## Interpreting results

- **No matched truth set.** Supply a reference VCF for the relevant sample to compute precision and recall, or request a concordance-only comparison of at least two callers.
- **Missing metric or rank.** Check the denominators and counts of units with defined results. Comparisons require the same evaluated population across callers.
- **Unexpected caller ranking.** Check the reference set, callable BED and aggregation level. Cells and cell types from the same patient are related observations. Rankings describe the selected samples and references.
- **Other variant classes or genotype questions.** The validated evaluation covers biallelic SNV ALT records. Genotype accuracy, indels and structural variants require a different evaluation. [Input and matching rules](input_format.md)

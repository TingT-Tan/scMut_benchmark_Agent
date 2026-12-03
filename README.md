# scMut Benchmark Agent

scMut Benchmark Agent is a command-line research tool for reproducible benchmarking of single-nucleotide variant (SNV) calls from single-cell RNA sequencing. It compares caller VCFs with matched reference callsets, measures agreement between callers, and produces tables, figures and an offline HTML report. It supports pooled 10x samples, 10x cell types and individual Smart-seq2 cells.

**Start with the example.** Open `examples/precomputed_results/report.html` in a browser. It compares Monopogen and Strelka2 across two synthetic samples and two reference sets. The report opens without installation, an API key or a container. [Example files](examples/README.md)

## Workflow

- **Inspect:** discover available samples, callers, reference sets and analysis levels.
- **Plan and execute:** review the proposed comparisons before confirming a new benchmark.
- **Interpret:** query saved results and export reproducible tables, fixed R figures and an offline HTML report.

## Install the CLI

Download the **scmut-cli-0.3.0-release.zip** asset and extract it into a new directory. From the directory containing `wheelhouse/`, use Python 3.10 or later. The included offline dependencies target Linux x86_64. [GitHub release](https://github.com/TingT-Tan/scMut_benchmark_Agent/releases/tag/v0.3.0) · [Source installation and platform details](docs/installation.md)

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --no-index --find-links wheelhouse ./scmut_bench_agent-0.3.0-py3-none-any.whl
scmut --help
```

## Saved-result mode

To ask questions about an existing run, configure a provider that supports Chat Completions with tool calling. Copy `api.env.example` to `$HOME/.config/scmut/api.env` with permissions `600`, then edit all three values. [Private file setup](docs/api_configuration.md#create-a-private-configuration-file)

| Setting | What to enter |
| --- | --- |
| `SCMUT_API_KEY` | Your provider-issued API key. |
| `SCMUT_API_BASE_URL` | The provider’s HTTPS API root, including `/v1` if required. |
| `SCMUT_API_MODEL` | The exact model ID enabled for your account. |

The provider receives the conversation and relevant tool results. Use data you are authorized to share with that provider.

```bash
scmut chat --backend api --agent \
  --run ./examples/precomputed_results \
  --session-dir ./outputs/chat_sessions \
  --api-env "$HOME/.config/scmut/api.env"
```

Try “Compare precision, recall and F1 for both callers under each reference.” Then ask “Show Demo2 only.” These queries use the saved tables and require no SIF.

![Terminal output comparing three callers under two reference sets](docs/assets/analysis.png)

*Terminal replay of an earlier saved-result session with three GEO-derived pooled samples. The sample labels are masked. The bundled tutorial uses synthetic data.*

## Workspace mode

To benchmark the original VCFs, install Apptainer or Singularity on Linux and download the separate scientific container (v1.0.0, 4.8 GB) from [Zenodo](https://zenodo.org/records/24389278), DOI [10.5281/zenodo.24389278](https://doi.org/10.5281/zenodo.24389278). The bundled synthetic example includes its own reference; no human genome download is required. For your own data, prepare a matching FASTA, FASTA index and RTG SDF using the [reference genome guide](docs/reference_genome.md). [Installation details](docs/installation.md#obtain-and-check-the-scientific-image)

```bash
mkdir -p containers
export SCMUT_SIF="$PWD/containers/scmut_final.sif"
curl -fL --retry 3 -C - "https://zenodo.org/records/24389278/files/scmut_final.sif?download=1" \
  -o "$SCMUT_SIF"
(cd containers && sha256sum -c SHA256SUMS)
```

After the checksum reports `OK`, prepare the example settings and start a session.

```bash
python3 scripts/prepare_example.py --sif "$SCMUT_SIF"
scmut chat --backend api --agent \
  --workspace ./examples/benchmark_inputs \
  --settings ./examples/benchmark_inputs/settings.local.json \
  --api-env "$HOME/.config/scmut/api.env"
```

Ask to benchmark Demo1 and Demo2 with both callers against both reference sets. Review the eight planned comparisons. Type `/confirm` followed by the displayed plan ID to start, then use `/status` to check progress. [Model-free CLI and worked examples](docs/quickstart.md)

![Workspace plan showing three callers, two reference sets and 18 RTG comparisons](docs/assets/plan.png)

*The maintainer’s terminal capture shows the plan for three GEO-derived pooled samples before confirmation. Sample labels are masked. Local paths and the plan ID are outside the crop.*

![Completed benchmark execution status](docs/assets/execution.png)

*Historical CLI execution showing completed benchmark, fixed R plotting, HTML generation and interpretation. Runtime is illustrative, not a performance guarantee.*

## Example report

![F1 comparison under both reference sets in the bundled synthetic example](docs/assets/report.png)

*F1 distributions for Monopogen and Strelka2 across two synthetic samples under both reference sets. Panels are original fixed R outputs from the bundled example; they demonstrate report structure, not biological performance. [Open the example report](examples/precomputed_results/report.html).*

## Methods and interpretation

The validated evaluation covers biallelic SNV ALT records within the specified callable regions. Precision and recall require a matched reference callset. Without one, caller overlap measures concordance. Compare rankings over the same samples and reference set, and account for cells or cell types drawn from the same patient. [Input and matching rules](docs/input_format.md) · [Metrics and reports](docs/output_report.md)

[Agent guide](docs/agent_usage.md) · [Troubleshooting](docs/troubleshooting.md) · [Changelog](CHANGELOG.md)

The MIT license for scMut-authored source is provisional pending advisor approval. Redistribution and attribution reviews remain open for other materials, including the scientific image, plotting code and examples. [License](LICENSE) · [Permissions and attribution](LICENSE_PENDING.md)

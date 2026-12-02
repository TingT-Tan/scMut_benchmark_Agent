# scMut 0.3.0

## Overview

A reproducible benchmark framework for scRNA-seq variant calls, with optional AI-assisted planning and analysis. scMut evaluates caller VCFs; it does not call variants from sequencing reads.

![scMut Agent — historical terminal interaction](docs/assets/analysis.png)
Historical rc4 interaction on owner-authorized GEO-derived results; local paths and session identifiers redacted. The quick-start data below are synthetic. No new model call or benchmark was made for this screenshot.

## Key features

- 10x pooled, 10x cell-type and Smart-seq2 cell-level workflows with their retained patient aggregation rules.
- Deterministic RTG evaluation, caller concordance, reference sensitivity, fixed R figures and portable HTML.
- OpenAI-compatible tool Agent, human approval for execution, multi-turn selections and readable terminal output.

## Installation

Extract `scmut-cli-0.3.0-release.zip` and run from its directory:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install --no-index --find-links wheelhouse ./scmut_bench_agent-0.3.0-py3-none-any.whl
scmut --help
```

The offline wheels target Linux x86_64, CPython 3.10+ (tested on 3.13). Other platforms need compatible dependency wheels. [Installation](docs/installation.md).

## Configure your API

```bash
mkdir -p "$HOME/.config/scmut"
chmod 700 "$HOME/.config/scmut"
(umask 077; cp api.env.example "$HOME/.config/scmut/api.env")
nano "$HOME/.config/scmut/api.env"
chmod 600 "$HOME/.config/scmut/api.env"
```

Set `SCMUT_API_KEY`, `SCMUT_API_BASE_URL` and `SCMUT_API_MODEL` to your own provider credentials. scMut supplies no free key; provider fees apply. Agent requests send relevant metadata, results and conversation content to that provider. Follow institutional data policies. [API configuration](docs/api_configuration.md).

## Quick start with example data

**Start with saved results:** `examples/precomputed_results/report.html` opens immediately, without an API or container. The synthetic example has Demo1/Demo2, Monopogen/Strelka2 and two truth sets. [Examples](examples/README.md).

For a first interactive experience, follow Saved-result mode below: **querying these results does not require downloading the SIF**. Workspace execution is the next step and requires the separate container.

## Agent Mode 2: Saved results

Recommended first Agent experience; no RTG rerun or SIF required for queries:

```bash
scmut chat --backend api --agent   --run ./examples/precomputed_results   --session-dir ./outputs/chat_sessions   --api-env "$HOME/.config/scmut/api.env"
```

Try **Compare Precision, Recall and F1 across both callers**, **How does reference selection affect performance?**, **Focus only on Demo2**, then **Which caller should I consider if I prioritize recall?** Selections persist. Add `--sif "$SCMUT_SIF"` when you want confirmed R figures/report exports; queries themselves do not need it.

## Agent Mode 1: Workspace

Requires the SIF and your API configuration:

```bash
python3 scripts/prepare_example.py --sif "$SCMUT_SIF"
scmut chat --backend api --agent   --workspace ./examples/benchmark_inputs   --settings ./examples/benchmark_inputs/settings.local.json   --api-env "$HOME/.config/scmut/api.env"
```

Try: **Inspect the available benchmark inputs.** Then: **Benchmark Demo1 and Demo2 with Monopogen and Strelka2 against both reference sets. Use original inputs and generate a complete report.** Review the eight-task plan and enter its `/confirm PLAN_ID`. `/status` reads progress; completion activates the new results for followups. [Agent guide](docs/agent_usage.md).

![Benchmark plan review](docs/assets/plan.png)
Historical executed benchmark plan: three samples, three callers, two reference sets and 18 RTG tasks. Replayed from its saved plan; local output path redacted. No new execution.

## Download the scientific computing container

The SIF is distributed separately through Zenodo. **The public record/download URL is pending**; no public download command is available yet. After obtaining the approved `scmut_final.sif`:

```bash
mkdir -p containers
export SCMUT_SIF="$PWD/containers/scmut_final.sif"
export SCMUT_RUNTIME="$(command -v apptainer || command -v singularity)"
(cd containers && sha256sum -c SHA256SUMS)
"$SCMUT_RUNTIME" inspect "$SCMUT_SIF"
```

No rebuild or background container service is needed. [Complete container guide](docs/installation.md).

## Conventional CLI usage

No API, Codex or other model is required. Run from the extracted release directory:

```bash
"$SCMUT_RUNTIME" exec --cleanenv --containall   --bind "$PWD:/work:rw" --pwd /work --env PYTHONPATH=/work   "$SCMUT_SIF" python3 -m scmut_bench_agent run   --config examples/benchmark_inputs/config.json

scmut report --run ./examples/precomputed_results --out ./outputs/base_report
```

The first writes `outputs/demo`; the second exports saved results without RTG. Use fresh output directories. [Quick start](docs/quickstart.md).

![Multi-sample synthetic HTML benchmark report](docs/assets/report.png)
Existing synthetic report: two samples, two callers, two references. Performance and caller-concordance figures are original fixed R outputs; no figures or metrics were regenerated.

## Input and output

Inputs: config + calls/truth manifests, VCFs, explicit sample/region mappings and FASTA/SDF. Outputs: per-unit metrics, effective counts, concordance, fixed PNG/PDF figures, HTML, tables, provenance and archives. [Input format](docs/input_format.md) · [Reports](docs/output_report.md).

## Documentation

[Installation](docs/installation.md) · [API](docs/api_configuration.md) · [Agent usage](docs/agent_usage.md) · [Troubleshooting](docs/troubleshooting.md) · [Release notes](docs/RELEASE_NOTES_0.3.0.md)

## Limitations

Current evaluation is biallelic SNV record-ALT, not raw GT matching or general indel/SV benchmarking. Truth-free inputs support concordance, not accuracy. Undefined metrics remain missing. Caller recommendations require comparable populations and apply only to the selected data. Cell types/cells are not independent patients. AI prose requires researcher review. [Known limits](docs/troubleshooting.md).

scMut-authored source provisionally uses MIT, pending advisor confirmation before publication; redistribution approvals remain pending; see LICENSE_PENDING.md. No public publication is authorized by this preparation package.

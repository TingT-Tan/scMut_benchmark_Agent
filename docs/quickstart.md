# Quick start with the synthetic example

The example contains two synthetic samples, Demo1 and Demo2. For each sample, scMut compares Monopogen and Strelka2 calls with two reference sets labelled GATK-only and GATK+FreeBayes. The latter represents the intersection of GATK and FreeBayes calls. All eight evaluations have already been computed. [Example files](../examples/README.md)

## Saved-result mode

Open `examples/precomputed_results/report.html` in a browser to view the results offline. To ask questions about them, install the CLI, configure a provider, and run this command from the release or repository root. [Installation](installation.md) · [API configuration](api_configuration.md)

```bash
scmut chat --backend api --agent \
  --run ./examples/precomputed_results \
  --session-dir ./outputs/chat_sessions \
  --api-env "$HOME/.config/scmut/api.env"
```

Ask “Which caller has the highest F1 under each reference?” Then ask “Show precision and recall for Demo2 only.” These questions read the saved values. You can use this mode without a SIF.

## Workspace mode

The example includes its synthetic FASTA, index and SDF. No human reference download is needed. For custom data, follow the [reference genome guide](reference_genome.md).

To repeat the benchmark from the VCFs, obtain and verify the scientific container and set `SCMUT_SIF`. Prepare the local workspace configuration and start a session. [Container setup](installation.md#obtain-and-check-the-scientific-image)

```bash
python3 scripts/prepare_example.py --sif "$SCMUT_SIF"
scmut chat --backend api --agent \
  --workspace ./examples/benchmark_inputs \
  --settings ./examples/benchmark_inputs/settings.local.json \
  --api-env "$HOME/.config/scmut/api.env"
```

Ask “Benchmark Demo1 and Demo2 from the original VCFs with both callers and both reference sets, using the callable BED. Generate a complete report.” Check the samples, callers, references, callable regions and eight planned RTG comparisons. Enter `/confirm PLAN_ID` with the displayed ID to start. Use `/status` to view progress. The terminal prints the path to `report.html` when the job finishes. [Agent usage](agent_usage.md)

## Run without a model

To export the saved report with its downloadable tables and figures, choose a new output directory. This export uses the saved figures and needs only the Python CLI.

```bash
scmut report --run ./examples/precomputed_results --out ./outputs/base_report
```

To run the example pipeline directly, configure `SCMUT_RUNTIME` and `SCMUT_SIF` using the installation guide, then execute the following command from the release or repository root. The example configuration writes `outputs/demo/report.html`. For subsequent runs, set `output` in the pipeline configuration to a new directory.

```bash
"$SCMUT_RUNTIME" exec --cleanenv --containall \
  --bind "$PWD:/work:rw" --pwd /work --env PYTHONPATH=/work \
  "$SCMUT_SIF" python3 -m scmut_bench_agent run \
  --config examples/benchmark_inputs/config.json
```

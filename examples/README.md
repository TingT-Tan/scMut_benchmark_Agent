# Synthetic example and input templates

## Explore the saved run

Open `precomputed_results/report.html` in a browser. The report shows how Monopogen and Strelka2 compare on two synthetic samples (Demo1 and Demo2) under two reference sets. GATK-only denotes a reference callset, and GATK+FreeBayes denotes the intersection of two callsets. These labels illustrate the workflow on synthetic variants.

The full installation ZIP includes the report’s three downloadable archives. In a source checkout, the figures and tables are available as individual files. To export a copy of the report with working downloads, run `scmut report --run examples/precomputed_results --out outputs/base_report` from the repository root, using a new output directory. [Quick start](../docs/quickstart.md) · [Original run provenance](precomputed_results/provenance/release_example_note.txt)

## Run from the inputs

`benchmark_inputs/` contains the eight VCFs, callable BED, manifests, 120-base synthetic FASTA, FASTA index and RTG sequence directory used for the pooled example. The two samples, two callers and two reference sets give eight comparisons. The quick start covers workspace setup and model-free execution. [Workspace example](../docs/quickstart.md#workspace-mode)

## Adapt a template

The directories under `templates/` illustrate the manifest and configuration fields for pooled 10x, 10x cell-type and Smart-seq2 analyses. Replace their example paths with your own files. [Input requirements](../docs/input_format.md) · [Example redistribution status](../LICENSE_PENDING.md)

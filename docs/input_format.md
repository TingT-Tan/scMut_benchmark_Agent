# Inputs and evaluation scope

## Pooled 10x example

The pipeline configuration sets the evaluation file, output directory, sample-specific callable BEDs, display labels and R executable. The evaluation file selects the manifests, reference FASTA and RTG sequence directory (SDF), record filter and backend resource limits. Relative configuration paths resolve from the JSON file that declares them. Relative VCF and BED paths in a manifest resolve from that manifest. [Pipeline configuration](../examples/benchmark_inputs/config.json) · [Evaluation configuration](../examples/benchmark_inputs/evaluation.json)

| File | Fields used in the pooled example |
| --- | --- |
| `calls.tsv` | `sample`, `caller`, `platform`, `level`, `unit`, `vcf`, `build` |
| `truths.tsv` | `sample`, `reference_id`, `vcf`, `build` |

Use separate rows for each callset and each sample–reference pair. Specify sample identities, reference assembly and the callable region used for each comparison. Matching contig names alone cannot establish assembly or patient identity. The example includes a 120 bp synthetic FASTA, its `.fai`, a prebuilt RTG SDF, and a shared callable BED. To recreate the SDF, use `rtg format -o NEW_SDF reference.fa` inside the scientific runtime from the directory containing the synthetic FASTA, with a new writable output path. [Input files](../examples/benchmark_inputs/)

For your own data, supply the exact reference sequence used for variant calling. See [reference genome preparation](reference_genome.md) for FASTA indexing, SDF generation and configuration.

## Variant and matching rules

scMut evaluates unique biallelic A/C/G/T SNV ALT records. The example accepts record-level `FILTER` values `PASS` and `.` and applies the callable BED as zero-based, half-open intervals. Genotype, phasing and per-sample `FORMAT/FT` do not enter this evaluation. A record can contribute even when its genotype is missing or `0/0`.

For accuracy metrics, RTG `vcfeval` matches site-only call and reference records. Caller concordance uses exact `(CHROM, POS, REF, ALT)` sets and can be assessed without a truth set when at least two callers are available. A callable BED defines the evaluated region. Accuracy requires a sample-matched reference callset. [Metric definitions](output_report.md#reading-the-tables)

## Cell-type and Smart-seq2 inputs

Use one platform and evaluation level per run. In the 10x cell-type template, `sample` identifies the patient, `unit` matches `cell_type`, and each patient–reference pair has one truth row. The Smart-seq2 template adds a cell manifest with patient, cell, WES identifier and callable BED. Its performance summaries average eligible cells within each patient before averaging patients. Set the eligibility threshold and reference pairing explicitly in the configuration. Replace the illustrative file paths with paths accessible in your runtime. [Cell-type template](../examples/templates/celltype/) · [Smart-seq2 template](../examples/templates/smartseq/) · [Pooled template](../examples/templates/pool/)

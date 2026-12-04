# scMut Benchmark Agent

scMut Benchmark Agent is an AI-assisted command-line tool for reproducible benchmarking of single-nucleotide variant (SNV) calls from single-cell RNA sequencing (scRNA-seq). Through natural language interaction, users can explore existing results, design benchmarking tasks, execute comparisons, and interpret caller performance.

The tool compares caller VCFs with matched reference callsets, evaluates caller concordance, and generates standardized tables, figures, and offline HTML reports. It supports pooled 10x samples, 10x cell types, and individual Smart-seq2 cells.


## Workflow

- **Inspect:** Identify available samples, callers, reference sets, and evaluation levels.
- **Plan:** Design benchmarking tasks through natural language interaction.
- **Execute:** Review and confirm the benchmark plan before computation.
- **Interpret:** Query saved results and export reproducible tables, fixed R figures and offline HTML reports.

## 1. Installation

### Requirements

| Component | Requirement |
| --- | --- |
| Operating system | Linux recommended |
| Python | ≥ 3.10 |
| API provider | Required for AI-assisted interaction |
| Container runtime | Apptainer or Singularity |
| Scientific container | scmut_final.sif |
| Reference genome | FASTA, FASTA index, and RTG SDF |

### Install the CLI

Clone the GitHub repository and install scMut Benchmark Agent:

```bash
git clone https://github.com/TingT-Tan/scMut_benchmark_Agent.git
cd scMut_benchmark_Agent

python3 -m venv .venv
source .venv/bin/activate

python -m pip install .

scmut --version
scmut chat --help
```

### Download the container

Install Apptainer or Singularity and download `scmut_final.sif` from [Zenodo](https://doi.org/10.5281/zenodo.24389278).

Place the downloaded file in the `containers/` directory:

```bash
mkdir -p containers
export SCMUT_SIF="$PWD/containers/scmut_final.sif"
```

The container provides the scientific dependencies required for variant evaluation and R-based visualization. 


## 2. API configuration

```bash
mkdir -p "$HOME/.config/scmut"
cp -n api.env.example "$HOME/.config/scmut/api.env"
chmod 600 "$HOME/.config/scmut/api.env"
```
Edit the configuration file:

```bash
nano "$HOME/.config/scmut/api.env"
```

Provide your API credentials and model information:

```dotenv
SCMUT_API_KEY='YOUR_API_KEY'
SCMUT_API_BASE_URL='https://api.example.org'
SCMUT_API_MODEL='YOUR_MODEL_ID'
```

## 3. Quick start with the bundled example

The bundled example contains real chromosome 19 variant calls from eight callers across three pooled 10x cSCC samples (P4, P5, and P6), evaluated against two WES-derived reference sets: GATK-only and GATK+FreeBayes.

All required files are provided, including variant calls, reference callsets, callable BED files, input manifests, and GRCh38 chromosome 19 reference resources (FASTA, FASTA index, and RTG SDF). **No additional data preparation is required.**


### 3.1 Launch the Agent

```bash
scmut chat \
  --workspace ./examples/real_chr19/inputs \
  --reference ./examples/real_chr19/inputs/reference \
  --sif ./containers/scmut_final.sif
```

![Input inspection](docs/workspace_launch.png)

### 3.2 Inspect the inputs

Example prompt:

> Inspect the workspace and summarize the available samples, callers, reference sets, and evaluation levels.

![Input inspection](docs/workspace_inspect.png)


### 3.3 Plan and execute a benchmark

Example prompt:

> Benchmark P4, P5 and P6 with all eight callers against both reference sets. Use original inputs and generate a complete report.

![Benchmark planning](docs/workspace_plan.png)

Review the proposed samples, callers, reference sets, and number of comparisons. Confirm the plan using:

```text
/confirm PLAN_ID
```

The Agent executes the confirmed plan and generates benchmark results, figures, and an HTML report.

![Benchmark execution](docs/workspace_execution.png)


### 3.4 Explore the results

Example prompts:

> Compare the precision, recall, and F1 scores of all eight callers under both reference sets.

> Which caller performs best, and how does reference selection affect the ranking?

> Compare caller concordance across these samples.

Available commands:

| Command | Description |
| --- | --- |
| `/confirm PLAN_ID` | Execute the confirmed benchmark plan |
| `/status` | Check execution progress |
| `/help` | Display available commands |
| `/quit` | Exit the Agent |


![Benchmark execution](docs/workspace_result.png)


## 4. Run with your own data

### 4.1 Organize the input files

A typical pooled 10x workspace is organized as follows:

```text
my_workspace/
├── calls/
│   ├── P1/
│   │   ├── GATK.vcf.gz
│   │   ├── Freebayes.vcf.gz
│   │   └── Monopogen.vcf.gz
│   └── P2/
│       ├── GATK.vcf.gz
│       ├── Freebayes.vcf.gz
│       └── Monopogen.vcf.gz
├── truths/
│   ├── P1/
│   │   ├── GATK-only.vcf.gz
│   │   └── GATK+FreeBayes.vcf.gz
│   └── P2/
│       ├── GATK-only.vcf.gz
│       └── GATK+FreeBayes.vcf.gz
├── regions/
│   ├── P1.bed
│   └── P2.bed
├── calls.tsv
└── truths.tsv
```

Keep the corresponding VCF index files alongside the compressed VCF files.

For cell-type analysis, caller VCFs can be organized by patient and cell type:

```text
calls/<patient>/<cell_type>/<caller>.vcf.gz
```

The directory structure is flexible. Input files and their relationships are explicitly defined in the manifests.

### 4.2 Prepare the input manifests

The Agent uses the following input manifests:

- `calls.tsv`: variant calls generated by the evaluated callers.
- `truths.tsv`: matched reference callsets used for evaluation.
- `cells.tsv`: cell-level metadata required for Smart-seq2 analysis.

Use the following files as templates:

- [10x pooled example](examples/templates/pool/)
- [10x cell-type example](examples/templates/celltype/)
- [Smart-seq2 example](examples/templates/smartseq/)


### 4.3 Prepare the reference genome

The reference genome must match the genome assembly and chromosome naming used in the input VCF and BED files. The reference directory must contain:

| File | Description |
| --- | --- |
| `genome.fa` | Reference genome sequence |
| `genome.fa.fai` | FASTA index |
| `genome.sdf/` | RTG reference directory |

Place the uncompressed FASTA in your reference directory as `genome.fa`. Generate the index and SDF if they are not already available:

```bash
export SCMUT_REFERENCE="/path/to/reference"
export SCMUT_RUNTIME="$(command -v apptainer || command -v singularity)"

# Generate the FASTA index
"$SCMUT_RUNTIME" exec --cleanenv \
  --bind "$SCMUT_REFERENCE:/ref:rw" \
  "$SCMUT_SIF" \
  samtools faidx /ref/genome.fa

# Generate the RTG reference SDF
"$SCMUT_RUNTIME" exec --cleanenv \
  --bind "$SCMUT_REFERENCE:/ref:rw" \
  "$SCMUT_SIF" \
  rtg format -o /ref/genome.sdf /ref/genome.fa
```

The reference directory can be stored outside the workspace and reused across benchmarking projects.


### 4.4 Callable regions

Callable BED files define the genomic regions used for benchmarking. For scRNA-seq variant calling, we recommend restricting evaluation to regions with sufficient sequencing coverage in both scRNA-seq and matched DNA sequencing data.

For example, callable regions for pooled 10x data can be defined as the intersection of WES regions with coverage ≥30× and scRNA-seq regions with coverage ≥10×. Coverage-based regions can be generated using `mosdepth` and intersected using `bedtools`.


```bash
# WES coverage >= 30
mosdepth -n -Q 20 -t 4 --quantize 0:30: wes WES.bam
zcat wes.quantized.bed.gz | \
  awk '$4 == "30:inf" {print $1"\t"$2"\t"$3}' > wes_callable.bed

# Pooled scRNA-seq coverage >= 10
mosdepth -n -Q 20 -t 4 --quantize 0:10: scrna scRNA.bam
zcat scrna.quantized.bed.gz | \
  awk '$4 == "10:inf" {print $1"\t"$2"\t"$3}' > scrna_callable.bed

# Shared callable regions
bedtools intersect -a wes_callable.bed -b scrna_callable.bed | \
  bedtools sort -i - | bedtools merge -i - > P1.bed
```

Coverage thresholds should be selected according to the sequencing platform and study design. The bundled chr19 example includes precomputed callable BED files.


### 4.5 Launch the benchmark

```bash
scmut chat \
  --workspace ./my_workspace \
  --reference /path/to/reference \
  --sif /path/to/scmut_final.sif
```

Configuration files are generated automatically for 10x pooled and cell-type analyses. Smart-seq2 requires explicit configuration using the provided templates.

Advanced users can customize evaluation parameters in `config.json` and `evaluation.json`, or adjust computational limits using `--settings settings.local.json`.


### 4.6 Alternative usage (optional)

Explore existing benchmark results without rerunning the evaluation:

```bash
scmut chat --run ./examples/real_chr19/results/pool
```

Conventional, API-free benchmarking and report generation are also supported through `scmut run` and `scmut report`. Use `--help` for available options.


## 5. Example report and outputs

The Agent generates:

- True positives, false positives, and false negatives
- Precision, recall, and F1 scores
- Variant counts
- Caller concordance based on Jaccard similarity
- Reference-dependent performance comparisons
- Standardized PNG and PDF figures
- AI-assisted scientific interpretation
- Offline HTML reports and downloadable result archives

The completed example report is available at:

`examples/real_chr19/results/pool/report.html`

![Example report](docs/report_overview.png)

![Caller performance](docs/report.png)

![Caller concordance](docs/concordance.png)


## 6. Resources

- [Benchmark analysis code](https://tingt-tan.github.io/scmut_benchmark_code/index.html)
- [Scientific container](https://doi.org/10.5281/zenodo.24389278)
- [CLI releases](https://github.com/TingT-Tan/scMut_benchmark_Agent)
- [Web interface](https://43.143.8.181/scmut/)

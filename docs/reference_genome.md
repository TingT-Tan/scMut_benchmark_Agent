# Prepare a reference genome for your own data

The bundled synthetic example already includes its 120-base FASTA, `.fai` and RTG SDF. Saved-result queries do not need these files. For a new benchmark on your own VCFs, use the exact reference FASTA used for variant calling, not merely a FASTA with the same assembly label.

## 1. Select the reference

Obtain the original FASTA from your sequencing workflow or its documented source (for example, [NCBI Genome](https://www.ncbi.nlm.nih.gov/datasets/genome/) or [Ensembl](https://www.ensembl.org/)). GRCh37 and GRCh38 are not interchangeable. Even within one assembly, contig names, alternate sequences and decoys can differ. Keep the source, assembly accession and checksum with your analysis. Use an uncompressed FASTA for the commands below.

## 2. Build the index and RTG SDF

On Linux, first download and verify the SIF as described in [Installation](installation.md#obtain-and-check-the-scientific-image). Set `SCMUT_SIF` to its absolute path. Put your FASTA in a writable directory, here named `reference` with a file named `genome.fa`.

```bash
export SCMUT_RUNTIME="$(command -v apptainer || command -v singularity)"
export REF_DIR="$PWD/reference"
"$SCMUT_RUNTIME" exec --cleanenv --bind "$REF_DIR:/ref:rw" \
  "$SCMUT_SIF" samtools faidx /ref/genome.fa
"$SCMUT_RUNTIME" exec --cleanenv --bind "$REF_DIR:/ref:rw" \
  "$SCMUT_SIF" rtg format -o /ref/genome.sdf /ref/genome.fa
```

Use a new SDF output directory; do not overwrite an existing SDF without checking its provenance. The expected outputs are `genome.fa.fai` and `genome.sdf/`. These commands are preparation examples, not a download of a human genome.

## 3. Configure the benchmark

In the evaluation JSON, set the existing `fasta` and `sdf` fields. For example, if the evaluation JSON is next to the `reference/` directory, the relevant fields are:

```json
{
  "fasta": "reference/genome.fa",
  "sdf": "reference/genome.sdf"
}
```

This is a partial configuration, not a complete evaluation file. Keep the other fields from the appropriate [template](../examples/templates/). Relative paths resolve from the JSON file declaring them. Ensure the files are accessible to the selected runtime and its bind mounts. Keep the `.fai` next to the FASTA. Configure caller and truth manifests and callable BEDs as described in [Inputs](input_format.md).

## 4. Check compatibility before execution

- Confirm that caller VCFs, truth VCFs and callable BEDs use the same assembly and coordinate system.
- Check contig names and lengths against the FASTA index; `chr1` and `1` are not automatically interchangeable.
- Check that VCF REF alleles agree with the reference sequence. Do not relabel an assembly to bypass validation.
- Confirm sample identity and callable regions. Matching contigs alone does not establish correct assembly or patient identity.
- Review the agent input validation and proposed plan before confirmation.

A full human reference is not bundled with the example. Obtain reference files under their original distribution terms.

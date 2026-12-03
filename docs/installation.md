# Installation

Use Python 3.10 or newer. You can view the bundled HTML report in a browser before installing the CLI. For interactive queries about saved results, install the CLI and configure a model provider. Running a new benchmark also requires a scientific runtime. [API configuration](api_configuration.md) · [Quick start](quickstart.md)

## Install the CLI

For an offline installation, extract the full `scmut-cli-0.3.0-release.zip` asset from the GitHub release. In the directory containing `wheelhouse/`, run the following commands.

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --no-index --find-links wheelhouse ./scmut_bench_agent-0.3.0-py3-none-any.whl
python -m pip check
scmut --help
```

The release was tested on Linux x86_64 with Python 3.13. A Git checkout or GitHub source archive omits the wheelhouse. For either source installation, create and activate the virtual environment as above, then run `python -m pip install .` from the repository root. This resolves dependencies using your configured package index.

## Obtain and check the scientific image

Download `scmut_final.sif` (container v1.0.0, 4.8 GB) from [Zenodo](https://zenodo.org/records/24389278), DOI [10.5281/zenodo.24389278](https://doi.org/10.5281/zenodo.24389278). The CLI and container have independent version numbers. From the extracted release root, run:

```bash
mkdir -p containers
export SCMUT_SIF="$PWD/containers/scmut_final.sif"
curl -fL --retry 3 -C - "https://zenodo.org/records/24389278/files/scmut_final.sif?download=1" \
  -o "$SCMUT_SIF"
```

The download supports resuming where the server permits range requests. If you already have the image, skip the download. The expected SHA256 is recorded in `containers/SHA256SUMS`; verify it before execution. The published record displays an MD5 digest, not a SHA256 digest.

Whether you downloaded or received the image, verify the SHA256 digest before use. Run the remaining commands only after the checksum reports `scmut_final.sif: OK`.

```bash
export SCMUT_SIF="$PWD/containers/scmut_final.sif"
(cd containers && sha256sum -c SHA256SUMS)
```

On a Linux host with Apptainer or Singularity installed, select the runtime and check that it can read the image. On a cluster, load the site-provided runtime module first if needed.

```bash
export SCMUT_RUNTIME="$(command -v apptainer || command -v singularity)"
"$SCMUT_RUNTIME" inspect "$SCMUT_SIF"
"$SCMUT_RUNTIME" exec --cleanenv "$SCMUT_SIF" rtg version
```

## Reference genome requirements

The synthetic example includes its FASTA, index and SDF. Saved-table queries require no reference genome. New benchmarks on your own data require matching reference files; see [reference genome preparation](reference_genome.md).

## Use the image

- **Saved-result mode.** Queries read saved tables on the host. For new figures or a selected report, `scmut chat --run` can use host R via `--rscript` or the image via `--sif "$SCMUT_SIF"`. The saved-result image option requires an executable named `singularity` on `PATH`.
- **Workspace mode.** `python3 scripts/prepare_example.py --sif "$SCMUT_SIF"` records the image path and the detected Apptainer or Singularity executable in `settings.local.json`. Pass that file to `scmut chat --workspace` with `--settings`.
- **Model-free benchmark.** Bind the extracted release inside the container and run `scmut_bench_agent run` there. The quick start includes the complete command. [Quick start](quickstart.md)

The container definition and explicit Linux environment specification preserve information about the build. Recreating the final image byte for byte from these files has not been established. [Container files](../containers/) · [Redistribution status](../LICENSE_PENDING.md)

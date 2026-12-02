# Installation and scientific container

Install the Python wheel separately from the SIF. Python 3.10+ is required; Linux x86_64 / Python 3.13 was tested. The release wheelhouse supplies Rich, prompt_toolkit and transitive dependencies. Use `pip install --no-index --find-links wheelhouse ./scmut_bench_agent-0.3.0-py3-none-any.whl`, then `pip check`. There is no model SDK requirement. Other architectures require compatible wheels.

## Runtime

Check `apptainer --version` or `singularity --version`. On HPC, use the administrator-provided module if available. If absent, follow the [official Apptainer installation guide](https://apptainer.org/docs/admin/main/installation.html) for your OS and permissions; installing the Python CLI does not install Apptainer. No privileged installation was performed during this release preparation.

## Obtain the SIF

Public Zenodo record URL, DOI and direct download are awaiting the author. The supplied upload-management link is not a public artifact URL. Do not substitute a guessed download link. Once published, download the file named `scmut_final.sif` from that record and save it under `containers/` in the extracted release.

```bash
mkdir -p containers
export SCMUT_SIF="$PWD/containers/scmut_final.sif"
export SCMUT_RUNTIME="$(command -v apptainer || command -v singularity)"
(cd containers && sha256sum -c SHA256SUMS)
"$SCMUT_RUNTIME" inspect "$SCMUT_SIF"
"$SCMUT_RUNTIME" exec --cleanenv "$SCMUT_SIF" python3 --version
"$SCMUT_RUNTIME" exec --cleanenv "$SCMUT_SIF" rtg version
"$SCMUT_RUNTIME" exec --cleanenv "$SCMUT_SIF" Rscript --vanilla -e 'for(p in c("ggplot2","dplyr","tidyr","pheatmap","scales")) stopifnot(requireNamespace(p,quietly=TRUE))'
```

Once the author supplies a public direct file link, download it with:

```bash
# Set SCMUT_SIF_URL to the public download link supplied by the author.
# No public link is available at release preparation time.
: "${SCMUT_SIF_URL:?Set the confirmed public Zenodo download URL first}"
curl --fail --location "$SCMUT_SIF_URL" --output "$SCMUT_SIF"
(cd containers && sha256sum -c SHA256SUMS)
```

Expected SHA256 is in containers/SHA256SUMS. A mismatch stops installation: check that the file is complete and is the correct release artifact. Persist SCMUT_SIF in your own shell profile if desired. Export it again when working from a different release directory. Downloaded SIFs run directly: no rebuild, daemon or manually maintained background service is required. scMut invokes tools as needed. Host directories are explicitly bound; scientific execution uses a clean container environment, not personal model authentication mounts.

For conventional execution bind the extracted release as `/work:rw` using the README command; example references and data are relative under /work. For Workspace Agent execution run scripts/prepare_example.py: it resolves inputs/output/runtime/SIF paths into a local settings file. **Workspace mode uses the SIF in settings, not the saved-result --sif flag.** For saved-result queries omit --sif; for fixed R outputs add `--sif "$SCMUT_SIF"` to API chat (host Singularity is required by that existing saved-result bridge). On Apptainer-only hosts, Workspace settings support the apptainer executable, while the existing saved-result --sif bridge and bin/scmut-singularity launcher require a `singularity` executable. This existing limitation was not changed in this release. Plain report export without --replot requires neither SIF nor API.

The included reference_original.def is historical build provenance, not a certified byte-reproducible build of the distributed final SIF. The tested final image is supplied separately; reproducible-build and third-party redistribution questions remain pending.

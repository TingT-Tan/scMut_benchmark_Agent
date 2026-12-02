# v0.3.0 release preparation — 2026-12-02

Baseline: cli-api-v0.3.0rc4 (789d342). Only package version, release documentation, synthetic distribution assets and a local-settings preparation script changed. All 46 rc4 package files other than __init__.py are byte-identical. No Agent/scientific/R/report/UI/Web redesign, model test or benchmark rerun.

## Actual checks

Built formal wheel and standard tar.gz sdist using setuptools.build_meta from a curated public-source staging tree. Installed wheel in a fresh venv with the existing offline wheelhouse; pip check passed. Five CLI help commands passed. Loaded the included synthetic saved results using UnifiedTools; all eight per-sample rows and concordance equal the earlier completed synthetic run. Checked report download links and relative metadata paths. Generated local Workspace settings from the portable helper against the existing runtime/SIF, then removed that machine-local file before packaging. The actual SIF SHA256 matches containers/SHA256SUMS. No RTG/R/model calls were made.

The public source tree excludes historical internal development records, validation outputs, private configs, credentials, server paths and patient inputs. It includes synthetic data, fixed plots and their base report. Metadata location strings were sanitized; original scientific values/plots unchanged. Original provenance hashes are explicitly marked as pre-redaction metadata, not newly validated signatures. Code contains legacy generic P4 aliases and synthetic unit-test labels; these are retained code examples, not patient records, and were not changed because Agent logic is frozen.

Four assets use actual current terminal rendering of registered-tool synthetic data, an earlier executed synthetic plan and an earlier synthetic report with real pre-existing AI text. Path redaction is explicit. No new model response or new benchmark was fabricated for screenshots. Browser-only zoom helps the report overview/figures/interpretation fit; report style source is unchanged. Screenshot helper initially omitted the Rich theme; fixed only in the helper. A staging check initially treated generic code alias labels as patient records; narrowed to actual path/credential/data scans. Host `build` resolved a non-CLI build package, so builds use the standard setuptools backend directly. Initial helper failures are not scientific execution failures.

## Publication gates

The owner provisionally selected MIT for scMut-authored source; LICENSE is included and advisor confirmation is pending. Synthetic example and SIF third-party redistribution rights need owner sign-off. The owner permits consideration of public GEO P4/P5/P6; accession/mapping/derived-data provenance were not supplied, so the quick-start package retains the complete synthetic case. Zenodo upload 24389278 is management-only; public record/download/DOI is pending. Historical container definition is not certified to reproduce the final SIF byte-for-byte. No invented citation or author metadata. No GitHub push, Release creation or Zenodo upload.

The curated public-source archive/release tree is the recommended new GitHub repository content, not the old repository's entire history (which retains private historical records). Basic install checks are executed for packaging only; accepted rc4 end-to-end and other-provider usage are user attestations/historical validation, not tests rerun in this round. Linux x86_64 / CPython 3.13 offline install was tested; other platforms were not.

Private preparation logs: validation/release_030/{build_final.log,install.log,checks.log,checks.json,sif_actual_sha256.txt}. Public source staging and artifact receipts are under the same validation directory, excluded from source code packaging except the selected public tree.

Final documentation check corrected the checksum command to run from containers/, matching the relative filename recorded in SHA256SUMS. No runtime code changed.

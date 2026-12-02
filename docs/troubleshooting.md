# Troubleshooting and limits

- Missing SIF/public URL: the public Zenodo record is not available yet. Obtain the approved artifact from the author; do not guess a download URL or rebuild the image.
- Missing runtime: check apptainer/singularity --version and site modules. See installation.md.
- Workspace SIF/settings: run scripts/prepare_example.py after moving the extracted release or changing SCMUT_SIF; paths in settings.local.json are machine-local by design. --sif on chat does not replace Workspace settings.
- Existing output: choose a fresh output directory; no overwrite is performed.
- No truth: callable BED is not a truth set; use concordance-only analysis explicitly.
- API 401/429/503 or invalid response: see api_configuration.md. Scientific run/report are independent of the API.
- Optional interpretation failed: retain the completed benchmark and use an interpretation-only retry. Do not repeat RTG just for text.
- No color/live refresh: TERM=dumb, NO_COLOR, redirected output or missing interactive libraries use safe static output. Partial text is not overwritten; queued background notices appear when the prompt resumes.
- Scientific scope: biallelic SNV record-ALT; no general indel/SV, raw GT matching, depth/VAF/annotation or causal inference. Unequal caller coverage and small independent-patient populations limit rankings/inference. Cell-type and single-cell units do not add independent patients. Missing values are never silently converted to zero.
- AI prose is not a universal correctness proof. Check numeric facts, reference directions and scope against tables. The supported provider interface is Chat Completions with tool calls, not every endpoint labeled OpenAI-compatible.

This version freezes rc4 behavior. No new model/provider, full benchmark or native-platform validation was performed for the final version bump. Historical internal validation and patient data are excluded from the public package. Advisor confirmation of the provisional MIT license, synthetic-data redistribution sign-off, SIF third-party rights and the public Zenodo URL remain author approval items.

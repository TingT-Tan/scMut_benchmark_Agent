# scMut v0.3.0

Finalizes the manually accepted 0.3.0rc4 behavior. No changes to Agent policy/tool execution, scientific engine, metrics, fixed R, HTML design or Web. Adds public-facing documentation, portable synthetic inputs/precomputed results, offline dependency wheels and release metadata.

Supports conventional model-free analysis, original-input Workspace Agent workflows with approval, and saved-result multi-turn analysis. Rich terminal presentation and safe progress/fallback behavior are retained.

Not included: SIF, human genome resources, personal configuration, private sessions or patient data. SIF will be published separately on Zenodo; public URL/DOI is pending. MIT is provisionally selected for project-authored code; advisor and redistribution approvals must be resolved before public upload. No fabricated citation/authorship/DOI is provided.

Validation for this packaging-only release: basic wheel installation, CLI help, synthetic saved-result loading, archive/link/path checks and numerical equality to the existing eight-row synthetic example. No new model tests or benchmark reruns. See development/release_030.md for actual results.

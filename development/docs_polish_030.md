# v0.3.0 documentation polish — 2026-12-03

Scope: README, four screenshot assets, screenshot descriptions and repackaging only. No runtime module, Scientific Engine, Agent, terminal UI, R, report generator or Web changes. No model/API test or benchmark was run.

README now has an Overview hero showing actual rc4 natural-language question, Precision/Recall/F1 table and original AI response. All terminal assets use dark backgrounds and original semantic colors. Local path/session-ID rows were explicitly redacted from the recorded ANSI screen; numerical results and interpretation were not edited. Owner previously authorized P4/P5/P6 GEO-derived cases; historical aggregate screenshots are used with explicit captions. Raw patient files are not added; full GEO accession attribution remains a pre-publication checklist item.

Plan screenshot replays the actual saved three-patient/three-caller/two-reference 18-task benchmark plan (validation/rc3/real18_session.json), not a new computation or model-generated recreation. Report screenshot shows existing two-sample/two-caller synthetic concordance/performance content, not the old single-caller report. Original fixed figures/report files are not changed. README displays three representative images without a collapsed gallery; an additional cropped dark startup asset remains available.

Saved-result quick start precedes Workspace and Zenodo instructions and explicitly requires no SIF for queries. Core release version remains 0.3.0. The old v0.3.0 code tag and release assets are preserved; a separate documentation tag identifies this revision.

Actual checks: historical-record replay and Chromium captures; redacted terminal-cell text checked for private paths/usernames/session tails; README image/relative-link checks; all scmut_bench_agent files byte-equal to v0.3.0; synthetic input/results source files unchanged; release/source/sdist regenerated from the curated public tree; original wheel reused byte-for-byte. SHA256 and archive tests run after packaging. No new scientific verification is claimed.

Helper-only issues retained in private validation: wrong test interpreter initially lacked pyte; redacting a wide-character row required replacing empty continuation cells as well. These were screenshot preparation errors, not software runtime failures. Screenshots are genuine terminal-record/plan replays, not newly executed interactive sessions or fabricated AI output.

Public upload remains unperformed, with provisional MIT/advisor confirmation, SIF publication link and third-party/data attribution checklist unchanged.

# Agent modes

Start with Saved-result mode using the README command: no RTG rerun, container or waiting for benchmark completion is required for questions. The provided synthetic results contain Demo1/Demo2, Monopogen/Strelka2, GATK-only and GATK+FreeBayes (the latter denotes an intersection reference).

Try:

- Summarize the benchmark results.
- Compare precision, recall and F1 across Monopogen and Strelka2 under both reference sets.
- How does reference selection affect caller performance?
- Show per-sample results for Demo1 and Demo2.
- Focus only on Demo2. Which caller should I consider if I prioritize recall, and what is the precision cost?
- Compare caller concordance in the current selection.

Omitted filters persist. Reopen/reset scope explicitly to widen it. Queries are read-only and need no confirmation. To request new fixed-R figures or selected-scope HTML, restart/add --sif as documented, request a plan, then /confirm its ID. Supplementary outputs go to a separate directory. API interpretation-only repair is available through `scmut interpret --help` or an approved retry plan; no RTG/R rerun.

## Workspace mode

Run scripts/prepare_example.py --sif "$SCMUT_SIF" first. It writes settings.local.json with authorized input root, separate outputs/agent, actual runtime and SIF. Do not commit the generated local file. The model never receives arbitrary shell access.

Use the README Workspace command, then:

1. “Inspect the available benchmark inputs.”
2. “Benchmark Demo1 and Demo2 using Monopogen and Strelka2 against both references. Use original VCFs and callable BED; do not reuse saved results. Generate a complete report.”
3. Review samples, callers, references, pool level, regions, eight RTG tasks and output location.
4. Type the displayed `/confirm PLAN_ID`. A single confirmation covers the planned pipeline.
5. `/status` reads actual phases locally. Completion prints the output report and activates results.
6. “Summarize the newly generated results.” Then ask comparisons or change selection.

Choose Demo1 only and Monopogen only for a two-task example. Never self-approve a model-proposed plan or treat a saved report as a newly executed benchmark. Missing/conflicting mappings stop for clarification. Optional API interpretations may fail without invalidating deterministic results; completion then shows warnings. Model turns remain bounded; ordinary run/report do not use the model.

## Terminal controls

/help, /status, /confirm PLAN_ID, /quit. Rich renders supplied Markdown; raw text remains in api_session.json and terminal_trace.jsonl. --verbose/--debug exposes detailed traces; --plain and NO_COLOR provide static fallbacks. Safe interactive input uses a separate real-stage/counter toolbar. Static fallback queues background notices until input resumes. Codex comparison: `scmut chat --backend codex --agent --run ./examples/precomputed_results` requires the user's own Codex installation/login; it is optional and not revalidated for this version-only release.

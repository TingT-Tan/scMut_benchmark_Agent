# Working with the agent

## Saved-result mode

Start a session with `--backend api --agent --run` and point `--run` to a completed result directory. The quick start gives the command for the synthetic example. [Quick start](quickstart.md#saved-result-mode)

Ask about one or more samples, callers or reference sets. For example, ask “Compare precision and recall for both callers under the GATK-only reference.” Follow with “Show Demo2 only” and “How much do the callers agree for this sample?” The selection carries over between questions. To broaden it, explicitly request all samples or both references again.

Read-only questions use the existing results. To generate figures for a selection or export a selected report, make the fixed R plotting functions available through the runtime described in the installation guide. Ask for the output, review the proposed selection and destination, and type `/confirm` followed by the displayed plan ID. Supplementary files go into a separate directory. [Scientific runtime](installation.md#use-the-image)

## Workspace mode

Start a session with `--backend api --agent --workspace` and a local `--settings` file. For the bundled example, `scripts/prepare_example.py` writes `examples/benchmark_inputs/settings.local.json` with the allowed input directory, separate output directory, runtime executable and SIF path. Regenerate this machine-specific file if you move the release or image. [Example setup](quickstart.md#workspace-mode)

1. Ask the agent to inspect the workspace inputs. It reads the configuration and manifests to identify samples, callers, reference sets and callable regions.
2. Specify what to benchmark. For a small run, ask for Demo1 and Monopogen against both reference sets. The plan should show two RTG comparisons.
3. Check the plan and type `/confirm PLAN_ID` with its identifier. This approves the listed computation and report outputs. Resolve missing or conflicting sample mappings before proceeding.
4. Use `/status` to check the job. When it finishes, inspect the report or ask a question about the new results in the same session. If an optional interpretation fails, the completed benchmark remains available. [Interpretation retry](output_report.md#optional-interpretations)

## Terminal controls

| Command or option | Purpose |
| --- | --- |
| `/help` | Show terminal commands. |
| `/status` | Read the current job phase locally. |
| `/confirm PLAN_ID` | Approve the plan with the displayed identifier. |
| `/quit` | End the session. An approved running job is allowed to finish. |
| `--plain` | Use static text output. |
| `--verbose` or `--debug` | Display detailed model and tool traces. |

API sessions can contain conversation text, tool results and local paths in `api_session.json` and `terminal_trace.jsonl`. Review them before sharing.

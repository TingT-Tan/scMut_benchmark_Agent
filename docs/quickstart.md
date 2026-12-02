# Example-first quick start

From the extracted release root, install the wheel and configure your API as in README. Open examples/precomputed_results/report.html for an immediate noninteractive preview. Start Saved-result Agent mode with the README command to explore all eight synthetic evaluations.

For fresh computation obtain/check the SIF, export SCMUT_SIF and SCMUT_RUNTIME, then run scripts/prepare_example.py. Use Workspace Agent mode and confirm the eight-task plan. Output defaults to outputs/agent/<session>/jobs/<plan>/report/report.html; never overwrite a previous output.

Conventional, model-free commands are in README. The container run writes outputs/demo/report.html; plain `scmut report --run examples/precomputed_results --out outputs/base_report` exports saved data without evaluation or replotting. These default directories must not already exist. Use a new output in config for repeated runs. No new model tests or benchmark computations were needed for release preparation: the packaged synthetic metrics reuse the previously validated example.

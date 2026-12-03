# Changelog

## 0.3.0

First public release of scMut Benchmark Agent.

- Benchmark biallelic SNV callsets at the pooled 10x, 10x cell-type and Smart-seq2 cell levels. Report caller performance against matched references, concordance between callers and sensitivity to reference choice.
- Explore saved results in a multi-turn session, or plan a benchmark from workspace inputs and approve it before execution. Both modes support a configurable OpenAI-compatible API.
- Export an offline HTML report with result tables, fixed R figures and provenance. Optional model interpretations draw on the selected results.
- Include synthetic inputs and precomputed results for eight comparisons, input templates and an installation bundle with offline Python dependencies for Linux x86_64.

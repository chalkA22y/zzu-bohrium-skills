# Gap and confirmation template

Copy this block into a review note when the pipeline reports `status: partial`.

| # | Category | Severity | Question | Evidence | Owner | Resolved |
|---|---|---|---|---|---|---|
| 1 | dataset | high | Dataset name and exact version? |  | author | no |
| 2 | dataset_split | high | Split ratios, stratification and randomisation? |  | author | no |
| 3 | hardware | medium | GPU/CPU model, count and memory? |  | author | no |
| 4 | software | high | Python/framework/CUDA versions? |  | author | no |
| 5 | seed | high | Random seeds and repetitions? |  | author | no |
| 6 | reproducibility | medium | Exact training/eval commands and code commit? |  | author | no |
| 7 | baseline | medium | Baseline object/version and same-budget condition? |  | author | no |
| 8 | metric | medium | Metric definition, aggregation, statistics? |  | author | no |
| 9 | limitation | medium | Concrete failure scenarios and scope? |  | author | no |
| 10 | conflict | high | Which value is authoritative when sources disagree? |  | author | no |

Rule: do not replace an unresolved question with a plausible default.

## How this list is generated (rule engine, not a template fill)

Each row is emitted by `scripts/weekly_skill/extract.py:_find_gaps` only when a
trigger condition is true. A gap carries `category`, `severity`, `question`,
`evidence`, `element` (which of the six required elements it belongs to) and
`rule` (the trigger). Rules:

| Category | Trigger (rule) | Element | Default severity |
|---|---|---|---|
| dataset | no dataset fact extracted | datasets | high |
| dataset_split | no split fact extracted | datasets | high |
| split_randomisation | split present but no random/seed/stratif marker | datasets | medium |
| data_access | no URL / download / path / library marker in dataset or command facts | datasets | medium |
| hardware | no hardware fact extracted | experimental_setup | medium |
| software | no software fact extracted | experimental_setup | high |
| seed | no seed fact extracted | experimental_setup | high |
| repeats | no repeats/runs parameter extracted | experimental_setup | medium |
| reproducibility | no command fact extracted | reproducibility_and_limitations | medium |
| code_version | no explicit commit/tag/release marker | reproducibility_and_limitations | medium |
| baseline | no baseline fact extracted | baselines | medium |
| baseline_version | baseline exists but no version/release/checkpoint marker | baselines | medium |
| baseline_protocol | baseline exists but no same-budget/data/protocol marker | baselines | medium |
| metric | no metric fact extracted | baselines | medium |
| metric_statistics | metrics/baselines exist but no mean/std/significance marker | baselines | medium |
| limitation | no limitation fact extracted | reproducibility_and_limitations | medium |
| conflict | same canonical parameter + scope has >1 normalised value | parameters | high |
| unreadable_pdf | PDF source `readable=false` | reproducibility_and_limitations | high |

Validation before output: every gap must have all six fields; exact
`(category, question)` duplicates are dropped while order is preserved; the
`element` field must be one of the six coverage keys. The same rules are covered
by `scripts/edge_case_tests.py` (all-missing input yields the full list) and the
example run (two conflicts → two conflict gaps, missing commit → one
`code_version` gap, missing baseline comparability → one `baseline_protocol` gap).

Rule: do not replace an unresolved question with a plausible default.

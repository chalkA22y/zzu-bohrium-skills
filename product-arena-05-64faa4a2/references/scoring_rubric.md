# Local verification rubric

`scripts/score_result.py` computes mechanical metrics from a `result.json`.
These are **local diagnostics**, not the platform's official scores. The exact
formulas below match the code.

## Metrics

| Metric | Definition |
|---|---|
| `coverage_categories` | Number of the six required elements with at least one extracted record: steps; experimental_setup (hardware/software/seeds); parameters; datasets (datasets/splits); baselines; reproducibility_and_limitations (commands/software/limitations) |
| `coverage_ratio` | `coverage_categories / 6` |
| `parameter_rows` | Length of `parameter_table` |
| `parameter_rows_with_source` | Rows where both `source_id` and `locator` are non-empty |
| `traceability_rate` | `parameter_rows_with_source / parameter_rows` (0 when empty) |
| `traced_facts` | Length of `source_map` / `provenance` |
| `gaps` | Length of `gaps` |
| `conflicts` | Length of `conflicts` |
| `gap_plus_conflict` | `gaps + conflicts` |
| `citation_count` | Number of `[S...:...]` citations in the manuscript |
| `numeric_tokens_in_manuscript` | Count of numeric tokens in the manuscript |
| `citations_per_1k_chars` | `1000 * citation_count / manuscript_chars` |
| `completeness_score` | `100 * (0.45*coverage_ratio + 0.25*min(sourced_rows/10, 1) + 0.30*min(traced_facts/20, 1))`, rounded to 1 decimal |
| `provenance_score` | `100 * traceability_rate`, rounded to 1 decimal |
| `numeric_tokens_audited` | Numbers in the manuscript after removing headings, `[S..:..]` tags and section numbers `3.1`–`3.9` |
| `numeric_tokens_traceable` | Audited numbers that match a sourced value or a real derived count (list length, coverage count, source line count) |
| `numeric_tokens_unsourced` | Audited numbers with no such match — i.e. candidate invented values |
| `number_traceability_rate` | `traceable / audited` (0 when empty) |
| `provenance_checked` / `provenance_verified` / `provenance_failed` | From `provenance_check`: facts re-read at their locator |
| `provenance_verification_rate` | `verified / facts` from `provenance_check` (independent of `provenance_score`, which only counts sourced parameter rows) |
| `model_requests` | From `runtime.model_requests` |

## Why these formulas

- Coverage measures whether the six mandated elements are structurally present.
- `sourced_rows` (not raw row count) prevents a noisy flat dump from earning
  completeness credit: unsourced rows do not count.
- `traced_facts` measures span-level provenance volume.
- `provenance_score` is the share of displayed parameters with a file+locator.
- Gap/conflict counts reward surfacing uncertainty rather than hiding it.

## Fair comparison protocol

`scripts/compare_baselines.py` runs four conditions on the **same** example case:

1. `skill` — the deterministic pipeline.
2. `baseline_task_only` — generic section from the task text, never reads material.
3. `baseline_flat_extract` — naively lifts `key=value` pairs into a flat list with
   no source, no conflict detection, no gaps.
4. `baseline_raw_dump` — concatenates raw material text into an appendix; no
   structured extraction or provenance.

The baselines are local controls, **not** the platform's hidden base agent. They
exist to make the skill's contribution measurable and reproducible, and the
comparison note in the JSON states this explicitly.

## Limitations of this rubric

- It does not judge prose quality, scientific correctness or style.
- `number_traceability_rate` is a heuristic audit aid, not a proof: it checks
  numbers against the extracted values, not against the original PDFs.
- A high score means "structured, sourced and honest about gaps", not "publication ready".
- The platform's human review remains the authoritative evaluation.

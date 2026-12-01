# Output contract

## Location

- Required: `/app/output/result.json`
- Side artifacts (editable): `manuscript.md`, `parameter_table.csv`,
  `parameter_table.md`, `elements.csv`, `source_map.json`, `gaps.json`,
  optional `manuscript.tex`.
- The entry point also accepts `--out DIR` for local runs. `WEEKLY_SKILL_OUTPUT_DIR`
  overrides the default.

## Required top-level fields (always present)

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | From `case.json` (`case_id`/`id`/...) or file stem |
| `input_id` | string | Hash of discovered source paths + text |
| `parse.status` | `ok` / `partial` / `failed` | Whether the input could be read (never says whether the case is complete) |
| `case_status` | `complete` / `incomplete` / `blocked` / `failed` | Whether required contract answers are present and verified |
| `status` | `success` / `partial` / `blocked` / `failed` | Top-level summary derived from `case_status`; never `ok` when answers are missing |
| `required_fields` | array | Field names taken from `output_contract_resolution[*].field` (or literal `output_contract` fields) |
| `missing_information` | array | `{field, reason, detail}` for required fields with no answer |
| `answers` | array | Per-fact `{fact_id, value, page, quote, quote_verified, numbers_verified, table, status}` |
| `evidence_check` | object | `checked / verified / quote_* / numbers_* / table_* / failures` |
| `document_structure` | object | Title, authors, abstract, sections, figures, tables, equations, references, headers/footers with page numbers |
| `verification` | array | Executed checks with `pass`/`fail` and counts |
| `target_artifact` | object | `{type, format, language, path, content}` of the section |
| `manuscript` | object | `{format, language, path, content}` |
| `sections` | array | Section IDs and titles |
| `parameter_table` | array | One row per `(canonical, scope)` with value/unit/target/source/status |
| `datasets`, `splits`, `baselines`, `metrics`, `baseline_metrics`, `hardware`, `software`, `seeds`, `commands`, `steps`, `limitations` | arrays | Element records each with `source_id`, `locator`, `quote`, `status` |
| `source_map` / `provenance` | array | All facts: type, name, value, unit, target, source, locator, quote, confidence, status, scope, `value_source_level` (L1–L6), `verified`, `verification` |
| `provenance_check` | object | Re-verification summary: `facts`, `checked`, `verified`, `failed`, `unchecked`, `verification_rate`, `failures` |
| `repro_checklist` | array | 12 reproducibility questions, each `{id, question, state: ok/ambiguous/missing, ref}` |
| `missing_fields` | array | Declared contract fields with no equivalent native field (set to `null`, never fabricated) |
| `sources` | array | Source legend (id, path, kind, role, readable, lines) |
| `conflicts` | array | Parameter conflicts with every candidate + preferred |
| `gaps` | array | Missing categories / conflicts / unreadable files, each with severity, question, evidence, element, rule |
| `human_confirmation` | array | Numbered author questions derived from gaps |
| `coverage` | object | Six elements, each `{count, covered, complete, subitems, missing_subitems}` |
| `uncertainty` | object | Level, unreadable sources, counts, assumptions, manual items |
| `change_log` | array | Real pipeline steps |
| `version_and_boundary` | object | Changes, human confirmation, gaps, conflicts, editable flag |
| `artifacts` / `outputs` | array | Written file paths and roles |
| `warnings` | array | Missing input, parse errors, contract fields auto-added |
| `runtime` | object | engine, `model_requests`, elapsed seconds, Python version |
| `result` | object | Short summary + status |

## Status policy

- `failed`: extraction crashed and no manuscript could be produced.
- `partial`: no readable material, **or** any gap (any severity), **or** any
  source conflict, **or** extraction error.
- `success`: readable material and no gap and no conflict.

A `partial` status is intentional and honest: it means the draft is usable but
needs author confirmation, not that the run failed.

## Dynamic `output_contract`

If `case.json` includes `output_contract_resolution`, its entries are read and the
declared `field` is used as the exact result key; an explicit `key`/`result_key`
may point to a native result object. If no resolution is present, `output_contract`
(or `outputContract`, `output_schema`, `expected_output`, `result_contract`) is
read literally. Field names are never interpreted by substring. A required field
with no answer is set to `null`, listed in `missing_information`/`missing_fields`,
and forces `case_status=blocked`.

Accepted shapes (all collected by `_contract_keys`):

- list of strings: `["case_id", "status", ...]`
- mapping field -> spec: `{"case_id": "str", "status": "enum"}`
- wrapper objects: `{"fields": {...}}`, `{"properties": {...}}`,
  `{"required": [...]}`, `{"schema": {"fields": [...]}}`
- list of field objects: `[{"name": "case_id"}, {"field": "status"}]`

Verified on a nested `{"properties": {...}}` contract: declared fields present
(`numeric_checks` added as `null` + warning); see `evidence/compare_run.txt`.

Example:

```json
{
  "case_id": "example-methods-001",
  "status": "partial",
  "target_artifact": {"type": "methods_and_experiments_section", "path": ".../manuscript.md"},
  "parameter_table": [{"name": "batch_size", "value": "128", "source_id": "S2", "locator": "$.train.batch_size"}],
  "source_map": [{"fact_id": "F001", "source_id": "S2", "locator": "$.train.batch_size"}],
  "gaps": [{"category": "conflict", "severity": "high", "question": "..."}],
  "uncertainty": {"level": "medium"},
  "change_log": [{"step": 1, "action": "ingest"}]
}
```

## Citation format in prose

`[S<id>:<locator>]`, where locator is `L<line>` for text/log/code or
`$.json.path` for structured files. Examples: `[S2:L17]`, `[S3:$.train.seed]`.
The source legend maps each `S<id>` to a real file and line count.

## Language and format

- `language` is `zh` when the task/case has enough CJK text, otherwise `en`.
- Bilingual output is produced when the task asks for 双语/bilingual.
- Primary artifact is Markdown. `--latex` or a LaTeX request also emits
  `manuscript.tex`; a LaTeX request sets `target_artifact.format=latex` and the
  `.tex` contains sectioning, lists and `booktabs` tables (compilation is not
  claimed without a LaTeX compiler). A DOCX/Word request also emits a real editable
  `manuscript.docx` (stdlib WordML zip) and sets `target_artifact.format=docx`.
  A PPTX request is reported in `requested_format`, adds a warning, and keeps the
  editable artifact as Markdown (no silent fake Office file).

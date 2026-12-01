---
name: intro-related-work
description: Turn supplied paper materials and reference metadata into an evidence-backed Introduction and Related Work with four connected sections, route-grouped comparisons, gap derived from cited limitations, and contributions aligned to supplied evidence. Every answer carries a page and verbatim quote; required contract fields are mirrored on the result root, parsing status and case completion are reported separately, and anything not supported is declared instead of invented.
---

# Introduction & Related Work Skill

This is a deterministic, offline pipeline. It does not write prose from general
knowledge; it assembles text from supplied materials and records where each
sentence came from.

**Read the output contract first, line by line.** Extract the exact file names,
column names and JSON keys it names, then map them through
`result.json["output_contract_resolution"]`; do not infer a field's meaning from
its name. If a required field cannot be produced, record it in
`missing_information` and set `case_status=blocked`.

## Workflow

1. Run the entry point on the real input:
   `python3 /skills/weekly-skill/src/reproduce.py --in /input/case.json --task /input/task.md --out /app/output`
   (local: `python3 src/reproduce.py --in examples/example_case/case.json --task examples/example_case/task.md --out /tmp/out`).
2. Read the output contract and build `output_contract_resolution`: the `field`
   entries are the only authoritative key names.
3. The pipeline parses materials, binds claims to references, groups related work
   by route, derives gaps from cited limitations, aligns contributions to
   figures/tables/results/method statements, and writes the four sections.
4. For every answer, record `{page, quote}`, run the verbatim check and the
   number-in-quote check, and record the result in `verification`.
5. Write `document_structure` with page numbers for title, sections, figures,
   tables and references.
6. Decide two independent states: `parse.status` (can the input be read?) and
   `case_status` (are the contract's required answers complete and verified?).
7. Emit `result.json` plus the editable draft artifacts; re-run the self-test and
   `verify.sh` before delivery.

## Validation

- `python3 src/reproduce.py --self-test` → `SELF-TEST OK 21/21`.
- Required contract fields: every field in `output_contract_resolution` must be
  resolved and non-empty; otherwise `case_status=blocked`.
- Answer evidence: every answer's `quote` must be found verbatim in the supplied
  source text; record `checked` and `verified` counts.
- Numbers: every number in an answer must also appear in that answer's `quote`.
- Tables: table answers must carry `table`, `row`, `column` and `value` together.
- Pages: every answer and `document_structure` item has a page within
  `parse.page_count`.
- Declarations: every unresolved item appears in `missing_information` with one of
  `object_not_present` / `not_reported_in_source` / `parse_failed`.
- `bash verify.sh` runs the self-test, the example case and the package-size
  checks in one command.

## Failure modes

| Symptom | Action |
|---|---|
| PDF has no text layer / scanned page | `parse.status=partial` or `failed`; report `material_read_error`; do not OCR or invent text. |
| No reference library supplied | Related Work stays an explicit placeholder; add `missing_information` and set `case_status=blocked`. |
| Required contract field has no source | Put the exact field name in `missing_information` (`object_not_present`) and set `case_status=blocked`. |
| Quote not found verbatim | Mark that answer unverified in `verification`; `case_status` cannot be `complete`. |
| A number in the answer is absent from its quote | Treat the answer as unverified and keep `case_status` below `complete`. |
| Reference metadata is malformed / duplicated | Report it in `reference_quality` and `anomalies`; `case_status` becomes `incomplete`. |
| Target citation style unknown | Fall back to numeric labels and record `unknown_citation_style_fallback`. |
| Draft exceeds `max_words` | Record `over_word_limit`; never truncate silently. |
| Handled input error (missing file, bad JSON) | Write a failure `result.json`, print one `error: <code>: <message>` line, exit 0. |

## Outputs

`result.json` contains `parse`, `case_status`, `output_contract_resolution`,
`manuscript`, `answers`, `document_structure`, `verification`,
`missing_information`, `provenance`, `works`, `citation_map`,
`citation_coverage`, `gap_derivation`, `contribution_alignment`,
`reference_quality`, `format_compliance`, `authorial_synthesis` and the contract
fields mirrored on the root. Editable drafts: `draft.md`, `draft.tex`,
`comparison_matrix.md`, plus provenance/coverage/QA/manifest artifacts.

## Budget and boundaries

Budget: 900 seconds and 64 model requests per run; the pipeline itself makes **0
model requests** and normally finishes in well under one second, leaving the
budget for authorial editing and confirmation of flagged items. A
`status=partial` placeholder is written before processing so a killed run still
leaves a result. The stdlib PDF fallback does not OCR, map CID/ToUnicode or
reconstruct layout; it may leave line-break hyphenation. It never searches the
web, never resolves DOIs online and never invents references.

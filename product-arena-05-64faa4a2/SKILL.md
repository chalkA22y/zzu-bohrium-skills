---
name: weekly-skill
description: Build a source-grounded Methods and Experimental Setup chapter from configs, logs, code, dataset notes, CSV/Markdown tables, PDFs, Office files or ZIP bundles. Every answer keeps {page, quote} evidence, missing contract fields become missing_information, and parse.status is kept separate from case_status.
---

# weekly-skill — source-grounded Methods & Experiments writer

Turn scattered experiment material into an editable Methods/Experimental Setup
chapter where each answer is traceable and each missing item is an explicit
author question.

## Workflow

1. **Read the contract first.** Open `/input/case.json` and `/input/task.md`.
   Read `output_contract_resolution` entry by entry and take the exact `field`
   name, column name and JSON key it declares; never infer a field's meaning from
   its name. Read any material paths the case lists.
2. **Build the source inventory.** Read every material file (config, log, code,
   dataset note, Markdown/CSV table, PDF, DOCX/PPTX/XLSX, text entries inside a
   ZIP). Record readable/unreadable status per source. PDF text is read with the
   built-in stdlib fallback when native PDF tools are absent.
3. **Extract the six elements.** Steps, experimental setup, parameters,
   datasets/splits, baselines, reproducibility/limitations. Keep units, scope and
   the exact source locator; split the same parameter by scope instead of merging;
   list every conflicting candidate instead of choosing a "reasonable" value.
4. **Attach evidence to every answer.** Every fact/answer stores
   `{page, quote, source_id, locator}`. For table answers also keep
   `table / row / column / value`. Re-read the source and test that the quote is
   present on that page, that every number in the value appears in the quote, and
   that the table cell matches row+column+value.
5. **Resolve the contract.** For each declared field: use the exact field if the
   result has it; otherwise use the explicitly declared `key`/`result_key` if the
   resolution provides one; otherwise put `null` and add `missing_information`
   with a reason. Mirror every resolved field at the result root.
6. **Set the two statuses.** `parse.status` answers "can the input be read"
   (`ok`/`partial`/`failed`). `case_status` answers "are the required answers
   complete and verified" (`complete`/`incomplete`/`blocked`/`failed`). Start from
   `incomplete`; use `blocked` when a required field is missing; use `complete`
   only when all required fields pass evidence checks and no unresolved gap or
   conflict remains.
7. **Write and self-check.** Emit `result.json` plus editable artifacts
   (Markdown, parameter table, source map, gaps, DOCX/LaTeX when requested).
   Build `document_structure` with page numbers, an `answers` array with
   page+quote, and a `verification` array recording each executed check as
   pass/fail. Run `--self-test` and `verify.sh`.

**Budget.** 900 seconds and 64 model requests per case. The pipeline itself uses
0 model requests. A pre-run `status=partial` placeholder is written before heavy
work; `--timeout` keeps that partial result and exits 3 if the budget expires.

## Validation

1. **Self-test:** `python3 src/reproduce.py --self-test` must print
   `SELF-TEST OK 28/28`.
2. **Acceptance:** `bash verify.sh` must exit 0 (self-test, example, abnormal
   inputs, DOCX/LaTeX, package spec).
3. **Contract:** every field declared by `output_contract_resolution.field` is
   non-empty at the result root, or is listed in `missing_information` with a
   reason and forces `case_status=blocked`.
4. **Evidence:** `answers[*]` have `{page, quote}`; the quote is found at that
   page, every number in the value is in the quote, and table answers match
   `table/row/column/value`.
5. **Structure:** `document_structure` lists title, authors, abstract, sections,
   figure/table captions, equation numbers, references and repeated
   headers/footers with page numbers where present.
6. **Status integrity:** the result never says `status=ok`/`complete` while a
   required answer is empty or an evidence check fails.
7. **Package:** ≤50 files, each ≤500 KB, total ≤2 MB, `SKILL.md` at the top, no
   symlinks, no `__pycache__`/`*.pyc`, no machine-specific absolute paths.

## Failure modes

| Symptom | Action |
|---|---|
| `case.json`/`task.md` missing or unreadable | Keep the pre-run partial result, set `parse.status=failed`, `case_status=failed`, one `error: 3: ...` line if the run cannot continue |
| PDF has no text layer (scan) | Mark the source unreadable, add an `unreadable_pdf` gap; do not invent page text |
| Required contract field is absent | `null` + `missing_information` (`object_not_present`), `case_status=blocked`; never guess from the field name |
| Two sources disagree on one parameter | Keep all candidates in `conflicts`, mark for the author, `case_status` stays `incomplete` |
| Quote not found verbatim / number not in quote | Fix the answer or downgrade it to a gap; record the failed check in `verification` |
| Run exceeds the time budget | Keep the pre-written partial result, exit 3, say the run timed out |
| Unknown output format | Emit Markdown and warn; do not fabricate an Office/PDF preview |

## What it produces

`result.json` plus editable `manuscript.md`, `parameter_table.csv/.md`,
`elements.csv`, `source_map.json`, `gaps.json`, optional `manuscript.tex` and
`manuscript.docx`. Key result fields include `parse`, `case_status`,
`required_fields`, `missing_information`, `answers`, `evidence_check`,
`document_structure`, `verification`, `coverage`, `gaps`, `conflicts`,
`provenance_check`, `repro_checklist` and the mirrored contract fields.

## Boundaries

- Values are copied from the material; nothing is imputed. A missing fact becomes
  a gap, never a default.
- PDF extraction is heuristic: custom font encodings may be mis-decoded, and
  formulas/tables split across lines can be missed. Such cases are reported, not
  guessed.
- Scanned PDFs need OCR tools; without them the page stays unreadable.
- PPTX output and rendered PDF/PNG previews are not produced.

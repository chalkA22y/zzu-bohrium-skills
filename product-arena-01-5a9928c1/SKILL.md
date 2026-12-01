---
name: literature-translation
description: >-
  Translate a real scientific paper (PDF/text) into a paragraph-aligned
  English-to-Chinese bilingual result whose every answer carries a page and a
  verbatim source quote. Use when the task asks to read, parse, translate or
  answer questions from a research paper and the result must be auditable.
  Extracts the text layer, assigns stable paragraph ids, locks a glossary,
  protects numbers/units/citations/equations, has the agent translate in
  batches, validates every answer against the source, and separates
  parse.status (can the input be read) from case_status (is the contract
  answered). Produces /app/output/result.json.
license: MIT
---

# Verifiable literature translation

Turn a paper into a **bilingual, page-anchored, quote-checkable result** — not a
fluent paraphrase. The deterministic layer does extraction, segmentation,
glossary locking, token protection, assembly and validation; the agent supplies
the Chinese text in batches.

## Workflow

1. **Read the contract first.** Read `/input/case.json`, `/input/task.md` and the
   material. Read the output contract **field by field**: copy the exact file
   names, column names and JSON keys it names; never infer a field's meaning
   from its name. The resolved mapping is written to
   `result.json["output_contract_resolution"]`; if a field's meaning cannot be
   established from the contract text, record it in `missing_information`
   instead of guessing.
2. **Scaffold and emit batches.** Run
   `python3 src/reproduce.py --case /input/case.json --out /app/output/result.json --batches /app/work/batches`.
   This writes a `status=partial` placeholder first, then the scaffold. A
   scaffold is always `case_status="incomplete"`, even when parsing is perfect;
   `parse.status` separately records `ok` / `partial` / `failed`.
3. **Translate every batch.** For each `/app/work/batches/batch_NN.md` write
   `/app/work/batches/batch_NN.translations.json` (`{"P0001": "…"}`). Keep every
   `⟦Txxxx⟧` sentinel once, use the locked glossary target on every occurrence,
   keep numbers/units/citations/equation numbers, and prefix a span you cannot
   translate with `[UNTRANSLATED]` rather than leaving it silent.
4. **Assemble.** Run `python3 src/reproduce.py --case /input/case.json --out /app/output/result.json --translations-dir /app/work/batches`
   (add `--answers answers.json` when the case has questions). Each translated
   paragraph becomes an answer with `{page, quote}`; `quote` is the source text
   and is re-checked verbatim against the page.
5. **Resolve every contract field.** For each field, use the semantic recorded
   in `output_contract_resolution`; fill it with the matching result block and
   mirror it at the result root. If a field cannot be answered, write
   `missing_information {field, type, detail}` with type
   `object_not_present` / `not_reported_in_source` / `parse_failed` and set
   `case_status="blocked"`.
6. **Run validation and repair.** Read `verification.checks` (all pass/fail),
   `verification.manual_review[]`, `verification.answer_evidence` and
   `traceability`. Fix only the named paragraphs/batches, re-assemble, and repeat
   until every required field passes or is explicitly declared missing.
7. **Only then mark complete.** `case_status="complete"` is allowed only when all
   required fields are resolved and all validation checks pass; otherwise it
   stays `incomplete` (no attempt yet) or `blocked` (attempted but not answered).
8. **Write the artifacts.** `/app/output/result.json` plus `bilingual.md`
   (human-readable page/char/basis under each paragraph), and
   `translation_worksheet.md` / `questions_worksheet.md` in scaffold mode.

## Validation

Run these checks (the pipeline records each one in `verification.checks` as
pass/fail — it writes what it ran, not what it promises):

1. **Contract coverage**: every required field has a non-empty value and a
   resolution entry; unresolved fields appear in `missing_information`.
2. **Answer evidence**: every translated answer has `{page, quote}` and the quote
   is found verbatim in that page's source text
   (`answer_evidence.checked == answer_evidence.verified` required for complete).
3. **Number grounding**: every number in an answer is present in its quote
   (`answer_evidence.numbers_checked == numbers_verified`).
4. **Table consistency**: each table row carries `table / row / column / value`
   with `column` and `value` the same length (`table_checked == table_verified`).
5. **Page range**: every paragraph/answer page is within `1..page_count`;
   `document_structure` lists title, section headings, captions, equations and
   references with their pages.
6. **Status honesty**: `parse.status` describes readability only; `case_status`
   is `complete` only after checks 1–5 pass. `status=success` is emitted only
   when `case_status=complete`.
7. **Deterministic self-test**: `python3 src/reproduce.py --self-test` must print
   the exact count (`SELF-TEST OK 94/94`); `bash verify.sh` runs it plus the
   example assembly.

## Failure modes

| Symptom | Action |
|---|---|
| Material file missing | `parse.status=failed`, `case_status=failed`, reason in `uncertainty`; still write `result.json` and exit 0. |
| Scanned/image-only PDF (no text layer) | `parse.status=failed`; ask for OCR or a text copy in `uncertainty`; never invent text. |
| Partially readable pages | `parse.status=partial`; list their pages in `uncertainty`; continue with the readable text. |
| Malformed / non-object `case.json` | `parse.status=failed`, reason in `uncertainty`, still write a result, exit 0. |
| No translations supplied yet | `case_status=incomplete`, `status=needs_translation`; emit worksheet + batches, do not fill placeholders. |
| Some batches missing | those paragraphs in `completeness.missing`; `case_status=blocked`, `status=partial`. |
| Quote/name/number mismatch | item in `answer_evidence.*_failures` and `manual_review`; fix the named paragraph and re-assemble. |
| Contract field cannot be answered | `missing_information` with type; `case_status=blocked`; never guess semantics from the field name. |
| Unexpected internal error | `src/reproduce.py` writes an emergency `status=unable` result and exits 0 (no traceback). |

## Budget

Platform limits: **900 seconds / 64 model requests / 16k tokens per response**.
The deterministic layer costs 0 model requests and runs in under a second per
case. `--batches` packs consecutive segments under `--batch-chars` (default 3000)
and auto-widens the cap so the number of batches stays ≤ `--max-batches`
(default 48), leaving requests for assembly and repair. Re-translate only the
paragraphs named in `manual_review[]`; never redo the whole document.

## Output fields

`case_id`, `status`, `parse{status,page_count,segment_count,engine}`,
`case_status`, `language_pair`, `source{files,page_count,segment_count,char_count,pdf_engine}`,
`glossary{locked,candidates,used_user_glossary}`, `paragraphs[]`
(`id/page/kind/source/translation/untranslated/evidence/table,row,column,value`),
`questions[]`, `traceability`, `efficiency`, `document_structure`,
`answer_evidence`, `protected_tokens`, `verification{completeness,tokens,numbers,
citations,terminology,relations,checks,answer_evidence,manual_review,all_pass}`,
`missing_information[]`, `output_contract_resolution[]`, `uncertainty`,
`warnings`, `sources`, `run`. Contract fields are mirrored at the result root.

## Entry layouts

`src/reproduce.py` finds the scripts directory in the development tree, the
`outputs/scripts` + `results/scripts` bundle layout, or a bundle where the entry
is copied to the package top; it prints every searched path if none is found.
The entry makes no network calls and has no third-party dependency; if a real
PDF backend (PyMuPDF / pdfplumber / pypdf / pdftotext) is present it is preferred,
otherwise the built-in standard-library parser is used and `source.pdf_engine`
records which one ran.

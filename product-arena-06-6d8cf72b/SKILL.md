---
name: structured-paper-notes
description: Turn a supplied research paper (PDF/TXT/MD/DOCX/HTML) into section-aligned structured notes with a paper card, per-section outline, knowledge points, page-numbered document structure, and verbatim source anchors. Every answer carries page + quote, numbers are traced to the quote, and parse status is kept separate from contract completion. Use for literature reading, paper cards, structured note-taking, or an evidence-linked reading base.
---

# Structured Paper Notes

This skill produces notes that can be checked against the source, compared
across papers, and reused — not a single compressed summary. Three rules run
through the whole pipeline:

1. the note follows the paper's own section order, not a generic template;
2. every substantive sentence carries a `page` / section / paragraph / quote
   anchor that resolves back to the text;
3. anything unreadable or unreported is declared in `missing_information` /
   `uncertainty`, never invented.

## Workflow

1. **Read the contract first.** Read `/input/case.json` and `/input/task.md`.
   If `output_contract` is present, take its exact `required_fields` /
   `required` / `fields`. **Do not infer meaning from a field's name** (a key
   containing "page" is not necessarily a page count). After the run, read
   `result.json["output_contract_resolution"]`: each entry's `field` is the
   real contract key and `source` is the internal path that filled it.
2. **Produce the note** with one deterministic command (no model call needed):

   ```bash
   python3 src/reproduce.py --in /input --out /app/output --markdown
   ```

   Defaults already point at `/input` → `/app/output`, so the bare command also
   works. Outputs: `result.json` (contract) and `extraction.json` (audit trail),
   plus `notes.md` with `--markdown`.
3. **Check the two statuses separately.** `parse.status` says whether the input
   was readable (`ok`/`partial`/`failed`). `case_status` says whether every
   contract-required field is present and evidence-backed
   (`complete`/`incomplete`/`blocked`/`failed`). A readable paper with an
   unanswered required field is `parse.status=ok` + `case_status=blocked`, not
   `status=ok`. The scaffold starts `incomplete`; only passing validation
   upgrades it to `complete`.
4. **Verify evidence** with the bundled checker (see Validation). If any check
   fails, keep the honest partial result and report the failing ids; do not
   hand-edit the verifier.
5. **Optional enrichment (bounded).** Only if the task asks for polished prose:
   use `scripts/query.py` to pull candidate quotes, spend at most one model
   request per card field, and write only verbatim quotes to `semantic.json`;
   re-running the entry point accepts verbatim items and rejects the rest.
6. **Reuse.** `scripts/query.py --result ...` searches the finished note;
   `scripts/score_notes.py --compare ...` compares several paper cards.

## Validation

Run these checks (the pipeline also records them in `verification.checks` as
pass/fail):

1. **Contract coverage** — every required contract field has a value and is
   mirrored at the result root; `output_contract_resolution` has no `missing`
   source. Unknown keys stay missing rather than being guessed.
2. **Status consistency** — `parse.status` and `case_status` are separate;
   `case_status=complete` only when all required fields pass; otherwise
   `missing_information` names the field and kind
   (`object_not_present` / `not_reported_in_source` / `parse_failed`).
3. **Verbatim quotes** — every `evidence[].quote` is a literal substring of its
   cited block; `page` / `section` / `paragraph` / `char_start:char_end` agree
   with the block. Use `scripts/validate.py`.
4. **Number tracing** — every number in an answer appears in that answer's
   `quote`; answers carry `{page, quote}` at the top level.
5. **Table consistency** — a table answer must have consistent
   `table` / `row` / `column` / `value`, with the value present in the quote.
6. **Paged structure** — `document_structure` lists title, authors, abstract,
   section tree, figure/table captions, equation labels, references and running
   headers/footers, each with page numbers.
7. **Regression / self-test** — `python3 src/reproduce.py --self-test` prints
   `SELF-TEST OK 28/28`; `bash verify.sh` runs self-test + golden + bundle smoke.

```bash
python3 scripts/validate.py --result /app/output/result.json \
  --extraction /app/output/extraction.json            # checked=N verified=N
python3 src/reproduce.py --self-test                  # SELF-TEST OK 28/28
bash verify.sh                                        # one-command acceptance
```

## Failure modes

| Symptom | Action |
|---|---|
| `parse.status=failed`, 0 pages/chars | Report `unable`; ask for OCR / a readable copy. Do not invent text. |
| Scanned or image-only PDF | `uncertainty.kind=low_text`, suggest OCR first, then re-run. |
| Encrypted PDF | `uncertainty.kind=encrypted`; do not bypass permissions. |
| Contract key unknown | `output_contract_resolution` marks `source=null`, root value `null`, `missing_information.kind=object_not_present`, `case_status=blocked`. Never fill it by guessing the name. |
| Required field has no source sentence | `missing_information.kind=not_reported_in_source`, `case_status=blocked`. |
| Quote fails verbatim check | Keep the result but `verification.checks.quote_verbatim=fail`; do not ship it as complete. |
| Number not in quote | `numbers_traced=fail`; the answer is not evidence-backed. |
| Caption missing | `uncertainty.kind=missing_figures_tables` names the labels. |
| Equation reference | `uncertainty.kind=formula_not_parsed`; content is not parsed. |
| Internal error | Exit `3`, one line `error: 3: <message>`, no traceback; a `status=partial` placeholder is already on disk. |

## Budget

Platform budget: 900 s / 64 model requests. The deterministic pipeline needs
**0 model requests** and runs in well under 2 s for a 16-page paper, so the task
is solvable in a single tool call. Optional wording passes are capped at one
request per card field (≈7). A `status=partial` placeholder is written before
the heavy work and `--timeout` downgrades to `partial`, so a killed run still
leaves a result on disk.

## CLI and exit codes

`--in/--input`, `--out/--output`, `--self-test`, `--json PATH`, `--strict`,
`--timeout SECONDS`, `--markdown`, `--version`, `--help`.

`0` result written; `1` `--strict` warning or timeout (result on disk); `2`
usage/input error; `3` internal error.

## Output fields (result.json)

- `parse` / `case_status` / `status` / `status_class`; `output_contract_resolution`;
  `missing_information`; `missing_fields`.
- `reading_result.paper_card` (six core fields + `preconditions`),
  `.summary` / `.summary_points`, `.outline` (paper order with
  `number`/`level`/`parent_id`), `.knowledge_points`, `.figures_tables`, `.answers`.
- `document_structure` (page-numbered), `evidence`, `verification.checks`,
  `uncertainty`, `metrics`.

`result.json` is produced by a deterministic pipeline (`scripts/papertool.py`),
not a prompt. See `references/` for the field dictionary, method, robustness and
evaluation details, and `SUMMARY.md` for a one-page overview.

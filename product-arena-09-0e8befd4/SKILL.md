---
name: nanopub-reading
description: "Read a scientific paper (PDF/TXT/MD or text embedded in case.json) and return atomic, evidence-bound assertions plus task answers. Every answer carries a page and a verbatim quote; every claim carries a controlled relation, a minimal evidence span with character offsets, provenance, quality flags and a transparent confidence basis. Splits parse status from contract status and exports machine-readable JSON with document structure, verification results and contract fields mirrored at the root."
---

# nanopub-reading

This Skill reads the supplied paper and returns evidence-bound claims and
answers, not a paragraph summary. It never invents a fact or a number: a value
that cannot be read from the material is reported as missing.

**Before any extraction, read the output contract item by item.** Extract the
exact file names, column names and JSON keys the case asks for. Read
`output_contract_resolution` entries and use their `field` value as the real
key; never infer what a field means from its name (a field containing `page`
is not automatically a page count).

## Workflow

1. **Read the input contract.** Open `case.json` and `task.md`. Identify the
   material files, the questions, and `output_contract` /
   `output_contract_resolution`. Record every required `field` before doing
   anything else.
2. **Parse the material.** Extract pages, paragraphs, sentences and character
   offsets. Record `parse.status` separately: `ok`, `partial` (degraded PDF
   engine, scanned pages, or short text) or `failed`.
3. **Build `document_structure` with page numbers.** Record title, authors,
   abstract, section tree, figure/table captions, equation numbers, references
   and repeated header/footer lines; each item carries its page.
4. **Split claims atomically.** One subject, one controlled relation, one
   object, one truth value. Keep conditions, doses, timepoints and species with
   the claim they qualify. Use the Agent decomposition pass in `agent_prep.py`
   → Agent → `agent_validate.py` for real papers; deterministic splitting is
   the fallback.
5. **Bind evidence.** Copy a minimal verbatim quote from the source and record
   `page`, section, paragraph, sentence and `char_start`/`char_end`. Reject any
   claim whose quote is not an exact substring.
6. **Answer each task question.** Return `{answer, page, quote}` for every
   answer. Every number in the answer must also occur in that quote.
7. **Validate the contract, then set status.** Start from
   `case_status=incomplete`. Fill every required field, mirror each one on the
   result root, and run the checks in `## Validation`. If a required field
   cannot be produced, write it to `missing_information` with a reason
   (`object_not_present`, `not_reported_in_source`, `parse_failed`) and set
   `case_status=blocked`. Only when every required field is present and every
   evidence check passes set `case_status=complete`.
8. **Export and self-check.** Write `result.json` plus `run_log.json`. Run
   `scripts/verify.py` and `scripts/schema_check.py`; `scripts/verify.py`
   re-extracts the source and re-checks quotes, offsets, pages and answer
   support.

Do not treat `parse.status=ok` as `case_status=complete`. They answer different
questions and are never substituted for one another.

## Validation

Run these checks and write the actual result of each into `verification`
(`pass`/`fail` with counts), not a promise:

1. **Required fields present** — every contract `field` resolves to a non-empty
   value.
2. **Contract mirrored at root** — each resolved field is also readable as
   `result[field]`.
3. **Page range** — every evidence page lies inside the document page count.
4. **Verbatim quote** — `document.text[char_start:char_end] == quote` for every
   assertion.
5. **Answer evidence** — every extractive answer has a page and a quote that is
   an exact substring of the source.
6. **Numbers traced** — every number in an answer appears in that answer's
   quote.
7. **Table alignment** — any table answer has consistent
   `table` / `row` / `column` / `value`; if no table answer is produced, the
   check reports that it was not applicable.
8. **Missing declared** — every unfilled required field appears in
   `missing_information` and forces `case_status=blocked`.

## Failure modes

| Symptom | Action |
|-|-|
| PDF has no text layer / is scanned | `parse.status=partial` or `failed`; add `ocr_required` uncertainty; do not invent text. |
| Preferred PDF engine fails | Fall back to the stdlib parser, set `pdf_engine=minimal`, set `parse.status=partial`, and record a degraded-extraction uncertainty. |
| A contract field has no source value | Add it to `missing_information` with `not_reported_in_source` or `object_not_present`; set `case_status=blocked`. |
| Quote is not a verbatim substring | Drop the automatic claim or reject the override; never rewrite the quote. |
| Answer number is absent from the quote | Do not assert the number; lower the answer or mark the field missing. |
| Assertion and evidence disagree | Keep both, flag polarity/relation conflict, and expose it in `verification` and quality flags. |
| Override requested `replace` but an item is rejected | Degrade to `augment`, keep deterministic claims, and record `degraded_reason`. |
| Run is about to exceed the budget | Leave the early `status=partial` placeholder in place and finish the highest-value fields; never fake completion. |

## Budget

The platform allows **900 seconds** and **64 model requests** per case.
The deterministic scaffold, `agent_prep.py` and `agent_validate.py` make **0**
model calls. Decomposition is capped by `agent_prep.py` (default 40 batch
requests); plan for roughly 20 total requests on a 10-page paper, leaving room
for question answering, retries and final validation. If time or requests run
short, keep the partial result, list unread material in `missing_information`,
and do not claim `complete`.

## Quick commands

```bash
python3 src/reproduce.py --input-dir /input --out /app/output/result.json --workdir /app/work
python3 src/reproduce.py --self-test          # SELF-TEST OK 19/19
bash verify.sh                                # one line per check
```

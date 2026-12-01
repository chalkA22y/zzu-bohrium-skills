---
name: citation-manager
description: Citation-management skill for a manuscript plus a bibliography. Inserts citations at claim sentences, renumbers body and reference list together, resolves figure/table/equation/appendix cross-references, deduplicates references with explainable criteria, converts to GB/T 7714-2015 / APA 7 / footnote / BibTeX / RIS / EndNote, and verifies metadata and claim-source match. It reports input readability (parse.status) and contract completion (case_status) separately and backs every answer with a page and a verbatim quote.
---

# Citation Manager

Use this for reference and citation management: inserting or locating citations,
renumbering, reference deduplication, format conversion, cross-reference sync,
and body-vs-bibliography consistency checks. Before producing anything, **read the
output contract entry by entry and pin down the exact file names, column names and
JSON keys it asks for**; never infer what a field means from words inside its name.

Two independent states are reported. `parse.status` answers "could the input be
read" (`ok` / `partial` / `failed`). `case_status` answers "were the contract's
required fields answered and evidence-checked" (`complete` / `incomplete` /
`blocked` / `failed`). The skeleton always starts `incomplete`; a required field
that cannot be produced goes into `missing_information` and forces `blocked`; only
a fully answered and verified contract may become `complete`.

## Workflow

1. **Resolve the contract.** Read `/input/case.json` and `/input/task.md`; list each
   required field. Record the mapping from contract field to the actual result key
   in `output_contract_resolution[].field`, and mirror that value at the result
   root. Fields with no real value are declared, not guessed.
2. **Ingest materials.** Locate the manuscript (inline text or a file: md/txt/tex/
   html/pdf/docx) and the bibliography (BibTeX, RIS, EndNote `.enw`, CSL-JSON/JSON,
   or a CNKI-style plain list). Record what was readable in `parse.status`,
   `parse.manuscript_chars`, `parse.bibliography_entries` and `parse.warnings`.
3. **Build the index and structure.** Produce `document_structure` with page-tagged
   title, authors, abstract, section tree, figure/table captions, equation numbers,
   references and headers/footers; use `page: 1` for single-page text sources.
4. **Deduplicate by identity, not by number.** Apply DOI, normalized title,
   author+year+venue keys; keep same-author distinct works apart; record
   `version_pair` with each member's own DOI so neither identifier is lost.
5. **Renumber once.** Derive one old→new map from first-appearance order, then
   rewrite body markers, list numbers, captions, appendices and cross-references
   from that single map. Resolve `\ref`/`\eqref`/`\autoref` and plain 图/表/公式/
   附录 to a fixed point and report `passes`/`converged`.
6. **Emit the deliverables.** Write `result.json`, `manuscript.edited.md`,
   `references.formatted.md`, `references.bib`, `references.ris.txt`, `references.enw.txt`,
   `report.md`, and `online_doi.json` only when `--online` is used. A minimal
   `status=partial` scaffold is written before step 2 finishes.
7. **Attach evidence to every answer.** Each answer carries `{page, quote}` where
   the quote is copied verbatim from the source; any number in an answer must also
   occur in its quote. Table-type answers would additionally need matching
   table/row/column/value (this skill's cases currently produce none).

## Validation

Run `python3 src/reproduce.py --self-test` (prints an exact count, e.g.
`SELF-TEST OK 51/51`) and `bash verify.sh` (self-test + package check + bundle
layout). Before declaring `complete`, confirm:

1. Every required contract field resolves to a real key and is non-empty
   (`required_fields_nonempty`, `contract_coverage`).
2. Every answer's `page` lies in `[1, total_pages]` (`page_range`).
3. Every `quote` is found verbatim in the source material (`verbatim_quote`).
4. Every number in an answer value occurs in its quote (`number_traceability`).
5. Table/row/column/value stay consistent where tables exist (`table_consistency`).
6. A `blocked` result lists `missing_information` and a `complete` result does not
   (`missing_declaration`).

These are written as `verification.checks` with `pass`/`fail`, plus
`verification.summary.answers_checked` and `answers_verified`. Do not claim a check
passed unless the script actually ran it.

## Failure modes

| Symptom | Action |
|---|---|
| `case.json` missing or invalid | Keep going with file fallback; `parse.status=partial`, record the warning, still write `result.json`. |
| Manuscript missing / unreadable | `parse.status=partial` or `failed`; do citation work only if a bibliography exists; declare the missing field in `missing_information`. |
| Bibliography empty or unparsable | `parse.status=partial`; emit the manuscript unchanged plus uncertainty; `case_status=blocked` if the contract needs references. |
| Required contract field has no source value | Add `{field, category, detail}` to `missing_information` (`object_not_present` / `not_reported_in_source` / `parse_failed`) and set `case_status=blocked`. |
| Quote not found verbatim / number not in quote | Mark the answer unverified, fail the relevant check, set `case_status=blocked`; never rewrite the source to make it pass. |
| Citation points at a non-existent or out-of-range entry | Keep a placeholder marker, add a dangling flag, do not invent a reference. |
| Scanned PDF / CID font yields little text | Report the extracted length and an OCR/CID warning; do not fabricate text; degrade to `partial`. |
| Online DOI lookup unreachable or slow | Per-request cap 8 s, total cap 30 s; mark `skipped_budget`, set `verification.effective_mode=offline`, continue offline. |
| Unsupported named style (IEEE/Chicago/Nature) | Echo the matched style token and render with the GB/T layout; state it in the result. |

## Budget and contract

Platform budget: **900 seconds and 64 model requests**. The pipeline is a single
deterministic process: it writes the partial scaffold first, then all artifacts in
one pass, so a timeout still leaves a readable `result.json`. Heavy optional work
(online DOI checks) is capped; everything else is standard-library and offline by
default.

Entry point and flags:

```bash
python3 /skills/weekly-skill/src/reproduce.py --in /input --out /app/output
python3 /skills/weekly-skill/src/reproduce.py --self-test | --version | --help
```

`--in/--out` alias `--input/--output`; `--out` may be a directory or a
`result.json` path; `--json PATH` writes a machine copy; `--strict` exits 1 when
`case_status` is not `complete` or warnings exist. Exit codes: `0` complete/ok,
`1` blocked/incomplete/failed or strict warnings, `2` usage/input error,
`3` internal error; failures print one `error: <code>: <message>` line, never a
traceback. `GITHUB_URL.txt` stays `N/A` — no repository is invented.

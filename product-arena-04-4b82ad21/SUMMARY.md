# intro-related-work — one-page summary

A deterministic, offline Skill that turns supplied paper materials + reference
metadata into an evidence-backed **Introduction and Related Work**: research
background, route-grouped related work, gap derived from cited limitations, and
contributions aligned to supplied evidence. Every manuscript sentence has a
provenance row; interpretive sentences are marked `(author synthesis)`.

## One command

```bash
python3 src/reproduce.py --case examples/example_case/case.json \
  --task examples/example_case/task.md --out /tmp/out
```

Platform mode: `python3 /skills/weekly-skill/src/reproduce.py` reads
`/input/case.json` + `/input/task.md` and writes `/app/output/result.json`.

## CLI

```text
--case / --in   input case.json            (default /input/case.json)
--task          optional task.md           (default /input/task.md)
--out           output dir or result.json  (default /app/output)
--self-test     prints SELF-TEST OK n/n    (currently 21/21)
--json FILE     also write a machine copy
--strict        exit 1 if warnings/anomalies or case_status != complete
--version / --help
```

Exit codes: `0` handled run (including `partial`/`failed` with a written
`result.json`), `1` `--strict` gate, `2` usage or `--json` write error. Handled
input anomalies deliberately stay at `0` and print one `error: <code>: <message>`
line, because the result file must always survive for the platform.

## What it produces

`result.json` (`parse`, `case_status`, `output_contract_resolution`, sections,
`answers` with `{page, quote}`, `document_structure`, `verification`,
`missing_information`, provenance, works ledger, citation map/coverage,
gap_derivation, contribution_alignment, reference_quality, format_compliance,
authorial_synthesis, missing_fields, uncertainty, change_log) plus `draft.md`,
`draft.tex`, `provenance.json`, `citation_coverage.json`, `qa_report.json`,
`comparison_matrix.md`, `run_manifest.json`.

## Measured facts (from this package's own runs)

- Example: `parse.status=ok`, `case_status=complete`, 4/4 sections, 15 claims,
  31 provenance rows, reference coverage 1.0, gap evidence 0.8333, contribution
  alignment 1.0, 861/900 words, answers 32/32 verified — see `evidence/example_run/`.
- Self-test: `SELF-TEST OK 21/21`.
- Real arXiv runs (PDF-only cases): BERT 1810.04805 → 120 facts, 0.166 s;
  Attention 1706.03762 → 120 facts, 0.184 s; RoBERTa 1907.11692 → 119 facts,
  0.198 s — details and failures in `/work/REAL-RUN.md` (not shipped in package).
- No model requests, standard library only, no network.

## Honest weaknesses

- Prose is extractive; it still needs authorial editing.
- The stdlib PDF fallback is best-effort: no OCR, no CID/ToUnicode mapping, and it
  leaves line-break hyphenation (`embed- dings`) and sometimes front matter.
- Without supplied reference metadata, Related Work is an explicit placeholder and
  `case_status` becomes `blocked`; it is not an invented survey.
- Grouping/citation binding/contribution alignment are labelled heuristics.
- No public GitHub repo; no claim about hidden cases or a real base-Agent score.

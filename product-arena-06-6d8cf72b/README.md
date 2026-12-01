**Public repository:** <https://github.com/chalkA22y/zzu-bohrium-skills/tree/main/product-arena-06-6d8cf72b>

# structured-paper-notes

A runnable Skill that converts a real research paper into a **section-aligned,
field-structured, source-anchored** note and writes it to `result.json`.

- No network, no model calls in the core pipeline.
- Pure Python standard library; optional PDF backends are used if installed.
- Every quote is a verbatim source substring and can be re-verified.

## Quick start

```bash
# inputs: /input/case.json, /input/task.md, and the paper file(s)
# output: /app/output/result.json
python3 /skills/weekly-skill/src/reproduce.py --input /input --output /app/output

# verify anchors
python3 /skills/weekly-skill/scripts/validate.py \
  --result /app/output/result.json \
  --extraction /app/output/extraction.json

# optional human-readable note (notes.md) alongside the JSON
python3 /skills/weekly-skill/src/reproduce.py --markdown

# self-test / identity / one-command acceptance
python3 /skills/weekly-skill/src/reproduce.py --self-test   # SELF-TEST OK 28/28
python3 /skills/weekly-skill/src/reproduce.py --version
bash verify.sh
```

CLI: `--in/--input`, `--out/--output`, `--self-test`, `--json PATH`,
`--strict`, `--timeout SECONDS`, `--markdown`, `--version`, `--help`.
Exit codes: `0` result written; `1` `--strict` warning or timeout; `2`
usage/input error; `3` internal error (single `error: 3: ...` line, no traceback).

Local demo with the bundled synthetic example:

```bash
cd <skill-dir>
python3 src/reproduce.py --input examples --output /tmp/demo_out
python3 scripts/validate.py \
  --result /tmp/demo_out/result.json --extraction /tmp/demo_out/extraction.json
```

Exit code `0` means a `result.json` was produced (status may be
`success`/`partial`/`unable`). `1` means an unexpected internal error; an honest
`unable` result is still attempted.

## What you get

`result.json` contains:

- `case_id`, `skill`, `status`, `status_reason`
- `input` (files, pages, chars, extractor, task text)
- `reading_result.paper_meta` / `.paper_card` / `.outline` / `.knowledge_points` / `.figures_tables` / `.answers`
- `evidence` (flat anchor list, incl. figure/table captions) and `sources`
- `verification` (machine-checkable vs human-confirmable)
- `uncertainty` and `change_records`
- `metrics`

The outline keeps the paper's own hierarchy (`number`/`level`/`parent_id`), and
figure/table captions get their own anchors so "find it back" covers charts too.

`paper_card` has the six rubric fields (`research_question`, `data`, `methods`,
`findings`, `conclusions`, `limitations`) plus `preconditions`, which records
the scope conditions the authors say the conclusion depends on.

`extraction.json` contains the page texts, detected sections and blocks used to
audit every anchor. With `--markdown`, `notes.md` renders the same content as a
readable note (card, answers, outline, knowledge points, figures, verification).

See `references/output_schema.md` for the full field dictionary.

## Repository layout

```
SKILL.md                 skill entry + trigger + usage
README.md                this file
RESULTS.md               measured results and proxy-baseline comparison
AUDIT.md                 per-rubric-point self-check with evidence
arm_manifest.json        machine-readable manifest
PLAN.md / DONE.md        planning and honest completion notes
src/reproduce.py         real entry point (input -> result.json)
scripts/papertool.py     deterministic core: extract, section, fields, anchors
scripts/validate.py      independent verbatim + positional anchor verification
scripts/merge_semantic.py optional model enrichment, verbatim-only
scripts/query.py         search notes (--result) or blocks (--extraction)
scripts/baseline.py      deterministic generic-summary proxy baseline
scripts/score_notes.py   objective metrics + --compare for several papers
references/              schema, method, robustness, evaluation
examples/                synthetic paper.md + case.json + optional 2-column PDF
evidence/                real run logs/results used in RESULTS.md and AUDIT.md
GITHUB_URL.txt           N/A (no public repo)
```

## Requirements

Python 3.8+. No third-party packages are required. If present, these improve PDF
fidelity, tried in order: `pdftotext` (poppler), `PyMuPDF`, `pdfplumber`,
`pypdf`/`PyPDF2`; otherwise a built-in parser is used and the result is flagged
`approximate_page_map`.

## Inputs supported

`.pdf`, `.txt`, `.md`, `.markdown`, `.docx`, `.html`. The input directory is
scanned recursively; the first PDF (else first file) is the primary document.
Text/HTML is decoded as UTF-8 with automatic GB18030/Big5 fallback, so non-UTF-8
Chinese files are not garbled. Task/metadata files (`case.json`, `task.md`, ...)
are never treated as the paper.

## Limitations

- Extractive, cue-based field selection: a high-recall skeleton, not expert reading.
- Figures/tables are not parsed into structured data.
- Scanned/image-only PDFs return `unable`; run OCR first, then re-run.
- Page numbers come from the file, not the printed journal pagination.
- The optional semantic step can improve wording but cannot add unverified claims.

## Reproduce the results

See `RESULTS.md`; every number has a corresponding command and file under
`evidence/`.

Golden regression check (compares the result byte-for-byte with the shipped
expected output):

```bash
python3 src/reproduce.py --input examples --output /tmp/demo_out
python3 scripts/validate.py --result /tmp/demo_out/result.json \
  --extraction /tmp/demo_out/extraction.json \
  --expect examples/expected_result.example.json   # prints expect=ok
```

## Maintenance

| Item | Value |
|---|---|
| Version | `1.1.0` (see `arm_manifest.json`, `scripts/papertool.py:VERSION`) |
| Compatibility | Python 3.8+ standard library; optional PDF backends improve fidelity |
| Network / model | none required; 0 model requests in the core pipeline |
| Change history | `DONE.md` (round 1 / round 2 changes), `AUDIT.md` (per-rubric status) |
| Verification | `python3 scripts/validate.py --result ... --extraction ...` must print `failures=0` |
| Entry point | `src/reproduce.py` (stable CLI: `--input`, `--output`, `--case`, `--no-extraction`) |
| Data contract | top-level keys are stable; new keys are additive (`AUDIT.md` H lists package limits) |

No public distribution URL is provided (`GITHUB_URL.txt` = `N/A`), so nothing is
advertised that does not exist.

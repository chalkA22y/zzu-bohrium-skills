# structured-paper-notes — one-page overview

Turn a research paper (PDF / TXT / MD / DOCX / HTML) into section-aligned,
field-structured, source-anchored notes. Every bullet is a verbatim source
sentence with a page / section / paragraph / character anchor that can be
re-checked by a script.

## Run it

```bash
python3 src/reproduce.py --in /input --out /app/output        # platform contract
python3 src/reproduce.py --self-test                          # prints SELF-TEST OK 28/28
python3 src/reproduce.py --version | --help
bash verify.sh                                                # one-command acceptance
```

Outputs: `result.json` (contract), `extraction.json` (audit trail), optional
`notes.md` with `--markdown`.

## What is in the JSON

- `reading_result.paper_card`: research_question, data, methods, findings,
  conclusions, limitations, plus `preconditions` (conditions the conclusion
  depends on).
- `reading_result.summary` / `.summary_points`: short overview with anchors.
- `reading_result.outline`: the paper's own sections in order, with
  `number`/`level`/`parent_id`, page range and an extractive summary.
- `reading_result.knowledge_points`, `.figures_tables`, `.answers` (when the
  task contains questions).
- `evidence`: flat anchor list; `verification`: machine-checkable vs
  human-confirmable; `missing_fields`; `uncertainty`.

## Measured (in this package, reproducible from `evidence/`)

| Case | Result |
|---|---|
| bundled example (markdown) | success, 18 evidence, 18/18 verified |
| 2-page generated PDF | success, 20 evidence, 20/20 |
| real arXiv:1706.03762 (15 pages) | success, 21 evidence, 21/21, 26 sections, 8 knowledge points |
| semantic edge case | 21/21 after 2 accepted / 1 rejected fabricated quote |
| golden regression | `--expect examples/expected_result.example.json` → `expect=ok` |
| self-test | `SELF-TEST OK 28/28` |

## Robustness

Missing file, blank / corrupt / encrypted PDF, unsupported formats, metadata-only
input, two-column PDF, very long text, Chinese (UTF-8 and GB18030), HTML, TXT and
DOCX are all handled with an explicit status/uncertainty and exit code 0 (or 1
under `--strict`). See `references/robustness.md` and `evidence/`.

## Known limits

- Extractive, cue-based field selection; a high-recall skeleton, not expert
  reading. `verification.human_required` says what a human must confirm.
- No OCR: scanned/image-only PDFs return `unable` and ask for OCR.
- Figure/table captions are anchored; table cells, figure pixels and formula
  contents are not parsed.
- No score on the organiser's hidden cases is claimed.

## Package

Top-level `SKILL.md`; entry `src/reproduce.py`; core `scripts/papertool.py`;
verifier `scripts/validate.py`; docs under `references/`; reproducibility
artifacts under `evidence/`. Standard library only, no network in the core path.

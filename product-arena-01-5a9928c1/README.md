**Public repository:** <https://github.com/chalkA22y/zzu-bohrium-skills/tree/main/product-arena-01-5a9928c1>

# literature-translation — verifiable scientific-paper translation skill

A skill for the Bohr Playground "Reading 03 · 文献翻译" challenge. It translates
a real research paper into a **paragraph-aligned, English→Chinese bilingual
result** and makes every claim traceable back to the source. The Chinese text
comes from the agent model in **mandatory batches**; extraction, segmentation,
glossary locking, token protection and verification are done by deterministic
Python, so results are reproducible and auditable instead of self-reported.

## Contents

```
SKILL.md                    what / when / mandatory workflow / output / edges
README.md                   this file
RESULTS.md                  measured results + baseline-vs-skill comparison (from evidence/)
arm_manifest.json           machine-readable manifest of this submission
GITHUB_URL.txt              public link (or N/A)
DONE.md                     honest wrap-up (round 2)
scripts/                    deterministic pipeline
  pdftext.py                zero-dependency + multi-backend PDF text extraction
  segment.py                stable paragraph / caption / table / equation segmentation
  glossary.py               glossary load / candidate extraction / locking / consistency
  protect.py                numbers, units, citations, equation numbers, math → sentinels
  verify.py                 completeness (+kind coverage) / terminology / numbers / citations / relations
  pipeline.py               end-to-end orchestration, batch emitter, assembler
  selftest.py               94 deterministic offline checks
src/reproduce.py            real entry point
references/                 method notes, one topic per file (07 = gain protocol,
                            08 = reuse/acceptance checklist for new papers)
examples/                   runnable synthetic example + comparison script
evidence/                   real run logs backing RESULTS.md
```

## Requirements

Python 3.8+ (tested on 3.10.6). **No third-party packages are required** — the
built-in PDF text extractor uses only `zlib`/`re`. If `pymupdf`, `pdfplumber`,
`pypdf` or the `pdftotext` binary is present it is used preferentially for
better layout fidelity; otherwise the built-in parser runs.

## Mandatory workflow (the agent must translate)

```bash
# 1) scaffold + emit translation batches
python3 src/reproduce.py --case /input/case.json --out /app/output/result.json \
        --batches /app/work/batches
# 2) translate each /app/work/batches/batch_NN.md and write
#    /app/work/batches/batch_NN.translations.json  {"P0001": "...", ...}
#    (keep every ⟦Txxxx⟧ sentinel; use locked glossary targets)
# 3) assemble + verify
python3 src/reproduce.py --case /input/case.json --out /app/output/result.json \
        --translations-dir /app/work/batches
# 4) read verification.manual_review[] and fix only the flagged paragraphs
```

Skipping step 2 leaves `status=needs_translation` and an empty translation
column — see `SKILL.md` for the request-budget strategy.

Or try the bundled example:

```bash
python3 src/reproduce.py --case examples/case.json --out /tmp/ex/result.json \
        --translations examples/translations.json
python3 examples/run_comparison.py

# deterministic self-test (94 checks, no third-party deps)
python3 scripts/selftest.py
```

## Four translation problems it addresses

* **术语稳 (term stability):** a loaded/confirmed glossary is *locked* to
  paragraph ids and re-checked on every run; inconsistency is a measured
  `consistency_rate`, not an instruction.
* **段落全 (paragraph completeness):** stable `P0001…` ids, cross-page wrap
  merging, completeness + per-kind coverage, and a missing-segment list.
  Captions, table headers/rows and equations are their own segment kinds so
  they cannot be silently folded away.
* **关系准 (relations):** numbers, units, citations, equation numbers,
  cross-references and inline math are protected behind sentinels and verified;
  dropped negation / hedging is flagged.
* **可核验 (verifiability):** every segment carries
  `evidence{page, char span, kind, sentence spans, translation basis}`, and
  `manual_review[]` names exactly what a human must confirm.

**Optional Q&A (回答问题，也给出依据):** if the case has `questions`, the run
emits `questions_worksheet.md` with deterministically retrieved candidate
paragraphs, accepts `answers.json` (`--answers`), and writes
`result.questions[]` with `{answer, evidence{paragraphs,pages}}`; unanswered
questions are flagged.

## Status values

`success` · `partial` · `needs_translation` · `unable` — see
`references/05_output_contract.md`.

## Limitations (honest)

* The pipeline does **not** translate by itself; if the agent skips the batch
  step the output is `needs_translation`, never filled in.
* Segment boundaries are heuristic for two-column layouts without a layout-aware
  backend (documented in `references/01_segmentation.md`); table detection is
  whitespace-cell based and can miss image tables or unusual layouts.
* OCR is not invoked automatically: scanned PDFs stop with `status=unable` and
  a request for OCR / a text copy (`references/06_robustness.md`).
* Relation checking is cue-based screening, not formal proof
  (`references/04_verification.md`).

## Version / maintenance

Version 1.1.0 (see `arm_manifest.json`). The pipeline is dependency-free and
versioned as a single unit: scripts, references and the example ship together.
To extend it, add terms to the glossary file, add a `references/NN_*.md` note,
and extend `scripts/selftest.py`; then run `python3 scripts/selftest.py` and
`python3 examples/run_comparison.py` and refresh `evidence/`. No build step.

## License / reuse

MIT. The glossary format, segmentation rules, sentinel scheme, verification
metrics and the example are directly reusable on new papers and new disciplines.

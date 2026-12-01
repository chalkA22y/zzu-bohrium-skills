# SUMMARY — verifiable en→zh literature translation (one page)

**What it is.** A zero-dependency Python skill that turns a real research paper
(PDF/text) into a paragraph-aligned bilingual result where every segment points
back to its page/char/sentence and every number, citation and equation marker is
mechanically checked. The agent translates in batches; scripts do extraction,
glossary locking, token protection, assembly and verification.

**Mandatory loop.** scaffold + emit batches → translate each `batch_NN.md` into
`batch_NN.translations.json` → assemble with `--translations-dir` → fix only the
items in `manual_review[]`. Skipping translation leaves `status=needs_translation`.

**Self-test (exact count).**

```console
$ python3 src/reproduce.py --self-test
SELF-TEST OK 94/94
```

**One-command acceptance.**

```console
$ bash verify.sh
== self-test ==
SELF-TEST OK 94/94
== example assemble ==
status=success parse=ok case=complete overall=1.0 segments=13
== help/version ==
literature-translation 1.3.0
verify: PASS
```

**What the output carries.** `case_id`, honest `status`, `language_pair`,
`paragraphs[]` (id/page/kind/source/translation + evidence + basis),
`glossary.locked[]` (target/occurrences/paragraphs/kinds), `protected_tokens`,
`verification` (completeness + per-kind coverage, terminology, numbers,
citations, relations, tokens, `manual_review[]`), `traceability`,
`efficiency`, `questions[]` (optional Q&A), `uncertainty`, `missing_fields`,
`source.pdf_engine`.

**Evidence in this bundle.** `RESULTS.md` + `evidence/01…12` (real logs),
`examples/` (synthetic runnable case, not an official case), `references/01…08`
(method notes), `references/08_reuse_checklist.md` (portable acceptance table and
glossary template). Real arXiv runs are recorded outside the bundle in
`/work/REAL-RUN.md`; PDFs stay in `/work/papers/`.

**Entry layouts.** `src/reproduce.py` finds `scripts/` in the dev tree, the
`outputs/scripts` + `results/scripts` bundle layout, or a `/tmp/bsim`-style
bundle where the entry sits at the package top. Missing scripts print every
searched path instead of failing silently.

**Honest limits.** The builtin PDF engine reconstructs pages from page objects
and recovers words/columns reasonably on the tested arXiv papers, but two-column
reading order and styled inline runs can still be imperfect; when a real PDF
backend (PyMuPDF/pdfplumber/pypdf/pdftotext) is present it is preferred. Image
tables/formulas are not OCR'd; relation checks are cue-based screening. Official
hidden cases were not available, so no score on them is claimed.

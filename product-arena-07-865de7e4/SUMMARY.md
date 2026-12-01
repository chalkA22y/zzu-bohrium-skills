# LaTeX Doctor — one-page summary

**What it is.** A deterministic LaTeX compile → diagnose → repair → audit pipeline that
returns an editable `.tex` project, a rendered PDF (when a TeX engine exists), a change
ledger, source/traceability records and `result.json`. It is Python standard library
only; the core is code, not a prompt.

**Entry.** `src/reproduce.py` (works from the dev tree, a fresh copy, and an ARM-style
bundle where the entry sits at the package top and the code lives in `outputs/scripts/`).

**CLI.**
```bash
python3 src/reproduce.py --in INPUT --out OUTPUT_DIR --work WORK_DIR
python3 src/reproduce.py --case examples/example_compile/input --json /tmp/r.json --strict
python3 src/reproduce.py --self-test      # offline; prints SELF-TEST OK n/n
python3 src/reproduce.py --version | --help
```
Exit code `0` whenever `result.json` was written (including honest partial results);
`--strict` returns `1` if the run did not end `success`; `2` if the `scripts` package
cannot be located (all searched paths are printed, no traceback).

**Self-test.** `SELF-TEST OK 19/19` (offline smoke tests of parsing, repair helpers,
the scaffold and bundle layout detection).

**Real-paper runs (this round, measured).**

| paper | source | status | PDF | pages (log) | time | changes | unresolved refs/cites |
|---|---|---|---|---:|---:|---:|---|
| BERT 1810.04805 | arXiv e-print LaTeX | success | 532,273 B | 18 | 9.57 s | 2 | 0 / 0 |
| Attention 1706.03762 | arXiv e-print LaTeX | success | 1,294,327 B | 15 | 8.39 s | 0 | 0 / 0 |
| BERT 1810.04805 | PDF only (no `.tex`) | partial | — | — | 0.01 s | 0 | — (`pdf_not_extracted`) |

The BERT run went from *partial / compile-failed* (an illegal `px` unit and a missing
`.bib`) to *success* after two logged repairs; details and the before/after numbers are
in `REAL-RUN.md`.

**Fixes motivated by real papers.** `px`→`bp` length units; use a shipped `.bbl`
instead of a failing bibtex pass; parse inline `thebibliography` `\bibitem` keys;
ignore refs/cites/labels inside `%` comments; attribute tectonic errors to the real
source file.

**Package.** Top-level `SKILL.md`; 50 text files; no symlinks, no `__pycache__`;
every file under 500 KB and the whole package under 2 MB.

**Honest limits.** No built-in PDF text extraction in this image (no
`pdftotext`/`pypdf`/`fitz`), so a PDF-only case is reported `pdf_not_extracted`, not
guessed. No OCR. Only `tectonic` was available here, so cross-distribution byte
identity is not claimed. Meaning-changing math edits are reported, never applied.

**One-command check.** `bash verify.sh` → prints the self-test line, one status line
per bundled example, and `verify: PASS`.

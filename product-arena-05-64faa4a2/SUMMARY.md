# weekly-skill — one-page summary

**What it does.** Reads supplied experiment material (config, log, code, dataset
notes, CSV/Markdown tables, DOCX/PPTX/XLSX, PDF, ZIP bundles) and writes an
editable Methods & Experimental Setup chapter where every value keeps a
`[source:locator]` citation, missing items become author questions, and conflicts
are shown instead of averaged away.

**Entry / self-test.**

```bash
python3 src/reproduce.py --help
python3 src/reproduce.py --self-test          # SELF-TEST OK 28/28
bash verify.sh                                # one-command acceptance
```

**CLI.** `--in/--case`, `--task`, `--out` (dir or `.json`), `--format
markdown|latex|docx|pptx`, `--json PATH`, `--strict`, `--timeout`, `--self-test`,
`--version`, `--help`. Exit codes: `0` usable result written, `1` strict mode saw
warnings, `2` usage/input error, `3` internal error or timeout. Failures print one
`error: <code>: <message>` line.

**Measured, not promised (this container).**

| Run | Result |
|---|---|
| bundled example | exit 0, 14 parameter rows, 86 traced facts, 6 gaps, 2 conflicts, provenance 86/86 |
| local baseline comparison | completeness 100.0 vs 0.0 / 7.5 / 7.5; number traceability 1.00 vs 0.00 |
| abnormal inputs | EDGE-CASES OK 6/6 (missing, malformed, scanned PDF, binary, symlink, real permission denial) |
| real arXiv BERT `1810.04805v2` | exit 0, 4.28 s, 5 parameters, 145 facts, provenance 145/145 |
| real arXiv Attention `1706.03762v7` | exit 0, 25.90 s, 2 parameters, 83 facts, provenance 83/83 |
| package | 50 files, largest ~198 KB, total ~573 KB, no symlinks/`__pycache__` |

**Design in one line.** deterministic ingest → fact extraction with scope →
conflict/gap rules → source-grounded compose → per-fact re-verification at the
locator → number audit → JSON/Markdown/LaTeX/DOCX output. 0 model requests.

**Where it is weaker (honest).**

- The standard-library PDF extractor is slower than native tools and can
  mis-decode custom font encodings; on the Attention paper it found only 2
  parameters and got `num_layers=4` from a table variant (the main model uses 6).
- No `pdftotext`/`pypdf`/PyMuPDF comparison was measured because those tools are
  absent here; no number is claimed for that comparison.
- PPTX output and rendered PDF/PNG previews are not produced; a `pptx` request is
  warned, not faked.
- Conflict detection can over-group different experimental settings with the same
  parameter name.
- The three official hidden cases are not available; no official score is claimed.

**Where to look.** `RESULTS.md` (runs + comparison), `REAL-RUN.md` in `/work`
(arXiv runs + human checks), `AUDIT.md` (line-by-line rubric check),
`references/` (method, rules, failure modes, prose sample), `evidence/` (raw run
artifacts), `verify.sh` (acceptance).

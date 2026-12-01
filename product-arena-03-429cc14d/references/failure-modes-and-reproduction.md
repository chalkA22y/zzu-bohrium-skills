# Failure modes, degradation and reproduction

## Graceful degradation matrix (all verified by `scripts/selftest.py`)
| Input situation | Behaviour | status |
|-|-|-|
| Valid case (text manuscript + bibliography) | full insert / renumber / dedup / format / verify | `ok` |
| Bibliography only, no manuscript | dedup + format + export; no citation work | `partial` |
| Manuscript only, no bibliography | manuscript preserved as editable output; no citations invented | `partial` |
| Malformed BibTeX | parse warning preserved, rest of case still processed | `partial` |
| Empty directory / no case.json | `result.json` still written with explicit failure and reasons | `failed` |
| PDF manuscript | stdlib text extraction; simple PDFs work; scans/CID fonts flagged | `ok`/`partial` |
| DOCX manuscript | text extracted from `word/document.xml` | `ok` |
| Unresolvable placeholder / dangling number | kept, counted and listed for manual review; never silently dropped | `partial` (flag) |
| LaTeX manuscript with `\label`/`\ref`/`\eqref` | resolved to a fixed point (≥2 passes); macros replaced by numbers | `ok` |
| Cross-reference to a missing label (`\ref{fig:missing}`) | macro left visible, listed in `cross_references.undefined_labels`, flagged | `partial` (flag) |
| Mixed inline + superscript citation markers | `citation_marker_style_consistent=false`, `inconsistent_citation_style` flag | `ok` (flag) |
| Ambiguous author-year `(Smith, 2020)` with two Smith-2020 works | `ambiguous_author_year` flag with candidate ids; not guessed | `ok` (flag) |
| Out-of-range numeric marker (`[9]` with 2 refs) | counted as `dangling`, listed in `uncertainty` | `partial` (flag) |
| Corrupt/invalid `case.json` | warning recorded, manuscript still discovered from file fallback, `result.json` written | `partial` |
| Scanned PDF (no text layer) | empty text, explicit OCR/CID warning, `result.json` written | `partial` |

Process exit code is 0 whenever `result.json` is written; the honest outcome is in
`status`. This avoids harnesses treating a handled edge case as a crash.

## Determinism
There is no randomness and no wall-clock value in `result.json`. Two runs on the
same input produce byte-identical files (checked by
`scripts/check_package.py --run`). Online mode is the only exception and is opt-in.

## Reproduce everything
```bash
# 1. example end-to-end
python3 src/reproduce.py --input examples/case_demo --output /tmp/demo_out

# 2. baseline-vs-skill comparison (this package's naive control)
python3 scripts/run_eval.py --input examples/case_demo --output /tmp/eval_out

# 3. robustness matrix (generates its own fixtures in a temp dir)
python3 scripts/selftest.py

# 4. optional real DOI resolution
python3 src/reproduce.py --input examples/case_demo --output /tmp/online_out --online

# 5. package checks (limits, required files, clean deterministic run)
python3 scripts/check_package.py --run
```

## Known limits
- Hidden evaluation cases are not available to the author and are not simulated
  or pre-answered here.
- The "baseline" in RESULTS.md is this package's deterministic naive control,
  **not** the platform's base agent; the platform's own comparison is authoritative.
- Sentence-level, lexical matching can miss a valid citation whose wording shares
  no terms with the source; those pairs are flagged for human review, not deleted.
- Very large manuscripts/bibliographies are handled in memory; the budget assumes
  typical journal-article scale.
- Cross-reference numbering follows definition order (LaTeX) or the printed
  caption number (plain text); custom `\setcounter`/`\renewcommand` numbering is
  not interpreted.
- No OCR for scanned PDFs and no CID/ToUnicode reconstruction for complex CJK PDFs.
- No network by default; online DOI checks depend on Crossref availability.

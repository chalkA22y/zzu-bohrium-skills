**Public repository:** <https://github.com/chalkA22y/zzu-bohrium-skills/tree/main/product-arena-03-429cc14d>

# Citation Manager — a runnable Skill for reference & citation management

A deterministic, standard-library-only Python pipeline that takes a manuscript
plus a bibliography and delivers a citation-managed result: citations inserted at
the right sentences, numbering kept in sync with the reference list, figure/table/
equation/section **cross-references resolved to a convergence fixed point**,
references deduplicated with explainable criteria, formats converted (GB/T
7714-2015, APA 7, BibTeX, RIS), and metadata/claim-source verification recorded
with evidence.

- Entry point: `src/reproduce.py`
- Core: `scripts/` (`pipeline.py` orchestrates; see module list below)
- Skill instructions for an agent: `SKILL.md`
- Measured results and a reproducible baseline comparison: `RESULTS.md`
- Rubric self-check against every scoring point: `AUDIT.md`
- One-page overview: `SUMMARY.md`
- Completion note: `DONE.md`

## Quick start
```bash
# platform paths by default: /input -> /app/output
python3 src/reproduce.py

# explicit paths (works from any directory / copied package); --in/--out are aliases
python3 src/reproduce.py --in examples/case_demo --out /tmp/out

# contract helpers
python3 src/reproduce.py --self-test      # SELF-TEST OK 51/51
python3 src/reproduce.py --version
bash verify.sh                            # self-test + package + bundle-layout checks
```

Then inspect `/tmp/out/result.json` and the editable artifacts in the same folder.
`--out` may also be a `result.json` path; `--json PATH` writes a machine copy and
`--strict` exits 1 on warnings.

## What is in `result.json`
`case_id`, `status`, `parse` (`.status` = input readability), `case_status`
(contract completion), `manuscript`, `references`, `citations`,
`cross_references`, `marker_style`, `document_structure` (page-tagged),
`answers` (each with `{page, quote}`), `missing_information`,
`output_contract_resolution` (contract field -> actual result key),
`fact_source_map`, `numeric_claims`, `deduplication`, `coverage`, `verification`
(including `verification.checks` pass/fail), `change_records`, `uncertainty`,
`metrics`, `evidence`, `missing_fields`, `outputs`, plus `main_result`. Contract
fields are also mirrored at the result root. See
`references/input-and-contract.md` for the full contract and the optional
`output_contract` echo.

## Pipeline stages
1. `caseio.py` — discover/normalize inputs; `docio.py` extracts PDF/DOCX text.
2. `parse_bib.py` — tolerant BibTeX / RIS / CSL-JSON / plain-text parsing.
3. `dedupe.py` — ordered, explainable merge rules + canonical field merge.
4. `citations.py` — sentence targeting, marker resolution, dedup-aware
   renumbering, author-year rendering, caption guard, per-citation evidence.
5. `xrefs.py` — `\label`/`\ref`/`\eqref`/`\autoref` and plain 图/表/公式/附录
   cross-reference resolution with a multi-pass convergence loop, plus
   citation-marker style consistency.
6. `styles.py` / `export.py` — GB/T 7714-2015 and APA 7 renderers, BibTeX/RIS export.
7. `verify.py` — metadata integrity, claim-source pairs, consistency (numbering,
   cross-references, marker style), optional Crossref DOI check.
8. `audit.py` — skill-independent ruler used to score both the naive baseline and
   the skill output (includes cross-reference and marker-style defects).
9. `pipeline.py` — orchestration, six-action coverage reporting, artifact writing.

Supporting: `baseline.py` (naive control), `run_eval.py` (comparison),
`selftest.py` (robustness matrix), `check_package.py` (limits/clean-run checks).

## Reproduce the evidence
```bash
python3 src/reproduce.py --input examples/case_demo --output evidence/run_demo
python3 scripts/run_eval.py --input examples/case_demo --output evidence/eval_demo
python3 src/reproduce.py --input examples/case_demo --output /tmp/online --online
python3 scripts/selftest.py
python3 scripts/check_package.py --run
```
Every number in `RESULTS.md` is taken from `evidence/`.

## The example
`examples/case_demo/` is a synthetic demonstration case (Chinese manuscript,
duplicate AlphaFold records, a preprint/published pair, a Chinese/English title
pair, a deliberately malformed record, placeholders and numeric citations). Its
outputs are **examples only**, not official case results.

## Dependencies
Python 3.8+ standard library only. No pip install is required. `--online` uses
`urllib` against Crossref and is entirely optional; the default run is offline and
deterministic. Network results are reported verbatim and are not needed for the
core workflow.

## Limitations
Sentence-level placement; lexical/bilingual claim matching can miss links; no OCR
for scanned PDFs; non-GB/T/APA/footnote styles fall back to the GB/T layout.
Cross-references cover LaTeX macros and plain 图/表/公式/附录 forms; custom
numbering schemes must appear as a caption the scanner recognizes. Details in
`references/failure-modes-and-reproduction.md`. The baseline comparison in
`RESULTS.md` is this package's own naive control, not the platform's base agent.

## Maintenance
- Version: `1.3.0` (see `arm_manifest.json`). Entry `src/reproduce.py`; the
  `scripts/` API is stable within a major version.
- Compatibility: Python 3.8+ standard library only; no third-party pins. The
  optional `--online` path needs outbound HTTPS to `api.crossref.org`.
- Extension points: add a dedup rule in `scripts/dedupe.py` `_pair_decision`
  (and its `rules` list); add a venue/type mapping in `scripts/styles.py`
  (`TYPE_TAG`, renderers) and `scripts/export.py`; add a citation form in
  `scripts/citations.py`; add an input format in `scripts/parse_bib.py`.
- Regression safety: run `python3 scripts/selftest.py` (22 cases) and
  `python3 scripts/check_package.py --run` after changes; both must print
  `all_result_json_written=true` / `ok=true`.
- Verification status and remaining gaps are recorded in `AUDIT.md` §F and
  `RESULTS.md` §6; keep them updated with any change.

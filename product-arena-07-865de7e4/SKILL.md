---
name: latex-doctor
description: Compile, diagnose and repair LaTeX projects from a case input; deliver editable .tex, a rendered PDF when an engine exists, a full change ledger, citation/reference/table/template audit, a full formula audit (multi-line alignment, numbering/labels, sub/superscripts, upright units, theorem/proof, amsmath chain), and number-to-source provenance in result.json. Use whenever a task involves .tex/.bib/.cls files, LaTeX compile errors, template adaptation, cross-references, tables/math, or producing an editable manuscript with sources and uncertainty.
---

# LaTeX Doctor

A deterministic LaTeX compile–diagnose–repair–audit pipeline. The core is Python,
not a prompt. It works with or without a TeX engine (honest degradation), and it
never invents scientific values, package files, links, or benchmark scores.

## When to use

Trigger this skill when the case material contains any of:

- a `.tex` / `.ltx` / `.bib` / `.cls` / `.sty` project, or a LaTeX source snippet;
- a task asking to fix compile errors, warnings, references, citations, tables,
  math, template required fields, or to deliver an editable manuscript;
- PDF/Word/text material from which a LaTeX manuscript must be produced.

If the task has nothing to do with LaTeX, do not use it.

## Platform contract

| Item | Value |
|---|---|
| Skill mount | `/skills/weekly-skill` |
| Input | `/input/case.json`, `/input/task.md`, plus material files under `/input` |
| Work dir | `/app/work` (writable; the pipeline also uses `/app/work/project`, `/app/work/draft`) |
| Output | `/app/output/result.json` plus `/app/output/editable/`, `/app/output/build/`, diffs and audit JSON |
| Budget | ≤64 model requests, ≤900 s, ≤16384 tokens per reply |

The pipeline reads `case_id`/`id` and `output_contract` from `case.json` itself.
Every field listed in `output_contract` is guaranteed to exist in `result.json`
(unmapped names are reported in `contract_unmapped_fields`, never silently dropped).

## Minimal invocation

```bash
cd /skills/weekly-skill
python3 src/reproduce.py
# explicit paths (also valid, --in/--out aliases):
python3 src/reproduce.py --input /input --output /app/output --work /app/work
python3 src/reproduce.py --self-test      # offline -> SELF-TEST OK 19/19
python3 src/reproduce.py --version
bash verify.sh                             # one-command acceptance
```

Exit code is `0` whenever a `result.json` was written, including honest partial
results. `--strict` returns `1` unless the run ends `success`. A code `2` means the
`scripts` package could not be located (all searched paths are printed).

## Workflow

**First, read the output contract field by field** (`case.json` →
`output_contract`). For each entry take the **exact file name, column name and JSON
key** from the contract itself; do not infer semantics from words inside a field name.
The resolved mapping is written to `result.json.output_contract_resolution` (each entry
has the real `field`); read it back instead of guessing.

1. **Read the real files.** Open `/input/case.json` and `/input/task.md`; list
   `/input`. Do not infer content from a filename or a domain label.
2. **If a LaTeX project exists**, run `src/reproduce.py` immediately. The pipeline
   discovers the main file (highest score for `\documentclass` + `\begin{document}`),
   detects `latexmk/tectonic/xelatex/lualatex/pdflatex`, compiles, parses **all**
   errors it can reach, applies safe repairs, recompiles until convergence, audits
   refs/cites/tables/math/template/number provenance, and writes the deliverables.
3. **If there is no `.tex` but the task asks for a manuscript, the pipeline produces
   one — do not skip this.** `src/reproduce.py` extracts material text
   (`pdftotext` → `pypdf` → `fitz`; if none is available it records
   `pdf_not_extracted` and does not fabricate text) and then
   `_scaffold_from_materials` writes a compilable `main.tex` in which **every body
   sentence is a material line with `% SRC: file#Lnn`**; headings become sections and
   bullet runs become `itemize`. Title/author/keywords are taken only when present in
   the material. The result marks it `auto_draft_from_material` (uncertainty +
   manual_review + limitation) — so a partial/blank artifact is never the default.
   Then improve it: edit the draft under `/app/work/draft/` (overlaid next run) and
   re-run `src/reproduce.py`. For every fact/number you add, keep a
   `% SRC: source_file#L12` annotation on that line. For template fields, write
   `/app/work/template_fields.json` (see below) instead of hard-coding.
   **Budget plan (≤64 model requests / ≤900 s):** request 1 read `case.json`+`task.md`;
   request 2 run the pipeline (0 model calls inside, CPU-bound); requests 3–N edit
   only the flagged items in the draft and re-run; stop when `status=success` and
   `manual_review` is empty or intentionally deferred. The deterministic scaffold
   means a usable artifact exists after request 2 even if the budget ends early.
4. **Inspect `result.json`.** Two statuses are independent: `parse.status`
   (`ok`/`partial`/`failed`, can the input be read) and `case_status`
   (`complete`/`incomplete`/`blocked`/`failed`, did every required contract field pass
   evidence verification). Also read `output_contract_resolution`, `answers`,
   `document_structure`, `verification`, `missing_information`, `compile.errors`,
   `changes`, `manual_review`, `uncertainty`, `validation`, `deliverable_completeness`,
   `fact_source_map`, `comparison`. Fix remaining manual items by editing files in
   `/app/work/draft/` and re-running.
5. **Report honestly.** Quote paths and numbers from the produced `result.json` /
   `evidence/`. Never claim a compile that `compile.success=false`, and never call a
   run `complete` when a required field is empty (it must be `blocked` with a
   `missing_information` entry).

## Validation

Run these checks (the pipeline also records them in `result.json.verification` as
`{name, status: pass/fail, checked, verified}`):

1. **Required fields non-empty** — every contract field resolves to a real value; an
   impossible field is `missing_information`, never silently dropped.
2. **Contract coverage** — each resolved field is mirrored on the result root under
   its real contract key (`output_contract_resolution[*].field`).
3. **Verbatim quotes** — every evidence `quote` is found word-for-word in its source
   file (`answers[*]`, `document_structure`).
4. **Numeric traceability** — every number in an answer value appears in that answer's
   quote.
5. **Table coherence** — `table` / `row` / `column` / `value` are re-parsed and must
   agree (not just counted).
6. **Page range** — every non-null page lies within `1..pdf_pages` when the page count
   is known (from the engine log).
7. **Missing declared** — every unresolved required field has a `missing_information`
   entry with a category (`object_not_present` / `not_reported_in_source` /
   `parse_failed`).

`case_status` is `complete` only when all required fields pass the checks above; it is
`blocked` when a required field is missing and `incomplete` when a check fails.

## Failure modes

| Symptom | Action |
|---|---|
| No TeX engine in the image | Keep `parse.status` honest, set `engine_status: unavailable`, deliver editable source, `case_status: incomplete`; never write a fake PDF. |
| No `.tex`, material only | Extract text when a tool exists; otherwise `pdf_not_extracted`. Scaffold a `% SRC`-annotated draft only from real material lines. |
| Required contract field has no producer | Write `missing_information` with a category and set `case_status: blocked`; do not fill it by guessing from the field name. |
| Quote not found verbatim | Mark that verification check `fail` and put the item in `uncertainty`; do not shrink the quote to force a pass. |
| Table cell disagrees on row/column/value | Report it; never rewrite numbers. |
| Compile fails after safe repairs | Keep `compile.success=false`, list every reachable error with file/line, `case_status: incomplete`. |

## Budget

≤900 s and ≤64 model requests per case. The pipeline itself makes **0** model calls
and is CPU-bound; run it once, inspect `manual_review` / `verification`, then edit only
the flagged draft lines and re-run. It writes an early `status=partial` result before
heavy work, so a cut-off still leaves a result on disk.

### `template_fields.json` (optional, sourced values only)

```json
{
  "title":  {"value": "A Study of Example Systems", "source": "source_note.md#L3"},
  "author": {"value": "Jane Smith",              "source": "source_note.md#L4"},
  "keywords": {"value": "reproducibility",       "source": "source_note.md#L6"},
  "abstract": {"value": "One-sentence abstract.", "source": "source_note.md#L7"}
}
```

The pipeline inserts only supplied values, annotates each with `% SRC: ...`, and
records a `fill_template_field` change. It never invents an author, title, or number.

## What the pipeline guarantees

- **Compile-first, not prompt-first.** Real engine runs are recorded with command,
  return codes, rounds, log path and PDF path in `reproducibility` / `compile`.
- **All-error reporting.** Baseline single-pass sees only the first fatal error;
  the skill iterates: fix → recompile → next error, and unions all categories.
- **Explainable repairs only.** Each change has `rule`, `file`, `line`, `before`,
  `after`, `evidence`, `confidence`. Regressions are reverted and reported.
- **Safety of edits.** Environment fixes, package mappings, targeted escaping,
  missing-asset copying, fuzzy ref/cite fixes and **semantics-preserving formula
  fixes** are bounded; unknown commands and missing packages are left as
  `manual_review`. Tables are diagnosed, not blindly scaled (no `\resizebox`
  cheating).
- **Formula audit + repair.** The math layer checks multi-line alignment, numbering/
  `\label`/`\eqref`, repeated or unbraced sub/superscripts, upright SI units,
  theorem/proof declarations and the `amsmath` chain. It auto-fixes only
  meaning-preserving forms (`$$`→`\[\]`, `eqnarray`→`align`, `x^12`→`x^{12}`,
  `3 kg`→`3\,\mathrm{kg}`, illegal `&` in `equation`, add `amsmath`); anything that
  could change a formula's meaning is reported as a `math_issue`, never rewritten.
- **Provenance.** Every number in the main artifact is matched against input
  material (excluding the artifact itself); unmatched numbers go to `uncertainty`.
  `% SRC: file#Lnn` annotations create explicit `fact_source_map` entries.
- **Material-only authoring.** With material but no `.tex`, the pipeline emits a
  compilable, per-line `% SRC`-annotated draft instead of a blank result, and flags it
  for author polish. It never invents scientific content.
- **Graceful degradation.** Empty input, malformed `case.json`, scanned PDF, missing
  engine, missing package/font, timeout, and permission errors all return a
  structured partial result instead of crashing.

## Output fields (stable)

`case_id`, `input_id`, `status` (`success` / `partial` / `blocked` / `failed`, derived
from `case_status`), `parse` (`{status: ok|partial|failed, main_file, files,
text_chars, reason}`), `case_status` (`complete` / `incomplete` / `blocked` /
`failed`), `summary`, `target_artifact`, `main_result`, `artifacts`, `compile`,
`validation`, `diagnostics`, `changes`, `manual_review`, `uncertainty`,
`limitations`, `fact_source_map`, `sources`, `source_annotations`,
`reproducibility`, `environment`, `comparison`, `lint_summary`, `table_value_audit`,
`deliverable_completeness`, `contract_fields`, `output_contract_resolution`,
`answers`, `document_structure`, `verification`, `missing_information`.
`environment` now also records `template` (class + `\ProvidesClass` version),
`package_versions` (via `kpsewhich`) and `fonts` (via `fc-match`); unavailable
resolvers are reported as `null`, never guessed.

Additional files next to `result.json`: `editable/` (compilable project), `build/`
(PDF + `compile.txt`), `changes.diff`, `change_ledger.json`,
`lint_report.json`, `provenance_report.json`, `table_value_report.json`, `source_index.json`,
`README_RESULT.md`, `pipeline.log`.

## Boundaries

- No OCR, no fabricated bibliography entries, no silent data edits, no claim that a
  PDF was rendered when no engine is installed.
- Automatic repair covers documented, safe error classes; a scientific rewrite or a
  missing proprietary `.cls` requires a human/agent decision and is flagged.
- If the task requested a written narrative, the agent must draft it from supplied
  material; the pipeline cannot invent scientific prose that is not in the input.

## References

- `references/compile-errors.md` — error classification, repair rules, tables and the
  full math/formula audit checklist
- `references/references-citations.md` — ref/cite resolution, bibliography (`.bib`/`.bbl`)
  checks, and template fields / sourced injection
- `references/reproducibility.md` — provenance/`% SRC:` convention, engines, commands,
  versions (engine, template, package, font), multi-pass, honesty limits

# Provenance: making every number traceable

## Why

The task requires "完成产物，也保留来源": a repaired/generated manuscript must not
introduce facts outside the supplied material. The pipeline therefore audits numbers
against the material, conservatively.

## Method

1. Read all text material under `/input` (and extract PDF text when a tool exists).
2. **Exclude the audited project's own `.tex`/`.bib` files** from the source corpus,
   so a document cannot "prove" itself.
3. Extract numeric tokens from the **body** of the main artifact (after
   `\begin{document}`), ignoring labels/refs/cites/packages/URLs, widths, lengths,
   colours and layout dimensions.
4. Match each token against source lines; record `source` file and `source_line`.
5. Unmatched numbers become `uncertainty` entries of kind `unverified_number`.
   They are **not** changed or deleted.

## Declared sources

Write `% SRC: source_file#L12` on the line (or the line before) that uses a fact.
The audit records an `annotated` match and adds a `fact_source_map` entry pointing at
the exact artifact line and source line. Parseable prefixes:
`% SRC:`, `% SOURCE:`, `% 来源:` (case-insensitive).

## Outputs

- `provenance_report.json`: `numbers_found`, `matched`, `unmatched_count`,
  `match_rate`, per-number `records`.
- `result.json` → `fact_source_map`: case-supplied facts, change evidence, declared
  annotations, matched numbers, template fields.
- `result.json` → `uncertainty`: untraceable numbers, scanned/empty PDFs,
  unresolved refs/cites, missing template fields, and any remaining math issue.

A match rate below 1.0 is not automatically a failure: it is a precise list for the
author to confirm. This is deliberately honest rather than silently rewriting data.

---

# Reproducible builds

## Engine detection order

`LATEX_ENGINE` (if set) → `latexmk` → `tectonic` → `xelatex` → `lualatex` →
`pdflatex`. A `%!TEX program = ...` magic comment or `fontspec`/`ctex` usage can
select XeLaTeX/LuaLaTeX. Installed versions are recorded under
`result.json.environment.versions`.

## Versions recorded for reproduction

- **Engine / TeX distribution**: first line of `--version` for every detected engine
  (`tectonic`, `latexmk`, `pdflatex`, ...), stored in `environment.versions` and
  `reproducibility.tex_distribution`.
- **Template version**: `\ProvidesClass{...}[<date/version>]` read from the project
  class file, stored in `environment.template` and
  `reproducibility.template_version`.
- **Package versions**: every `\usepackage` name is resolved with `kpsewhich`, and
  the `\ProvidesPackage` header is read. Result in `environment.package_versions`.
  If `kpsewhich` is absent the entry says so; no version is guessed.
- **Fonts**: `\setmainfont`/`\setsansfont`/`\setmonofont`/`\newfontfamily` names and
  their `fc-match` resolution are stored in `environment.fonts`. Without `fc-match`
  the match is `null`, never invented.

## Commands recorded per mode

- latexmk: `latexmk -pdf -interaction=nonstopmode -file-line-error -synctex=1 -outdir=BUILD main.tex`
- tectonic: `tectonic -X compile main.tex --outdir BUILD --keep-logs --keep-intermediates`
- plain engines: `ENGINE -interaction=nonstopmode -file-line-error -synctex=1 -output-directory=BUILD main.tex`,
  repeated up to 3 passes, with `bibtex`/`biber` when a `.bib` exists.

`result.json.reproducibility` contains the exact commands, round count, log path,
PDF path, engine version and main file. `build/compile.txt` preserves the raw log
(including stdout diagnostics used by tectonic).

## Fair baseline

`scripts/baseline.py` copies the original project and runs **one** compilation pass
with the same engine and no repair. This is a deterministic, reproducible lower
bound — explicitly not a claim about the official base Agent. The same-case metrics
are stored in `result.json.comparison` and `evidence/comparison.txt`.

## Reproducing the evidence

```bash
PATH=/path/to/tectonic:$PATH python3 src/reproduce.py \
  --case examples/example_compile/input --output /tmp/out --work /tmp/work
python3 scripts/baseline.py --case examples/example_compile/input \
  --work /tmp/base --out /tmp/base/baseline.json
```

Different TeX distributions may produce different PDF bytes; the source, commands,
round count and pass/fail status are the reproducible contract.

---

# Limits and honesty policy

## Hard rules

- Never invent data, scores, timestamps, links, package files, bibliography entries
  or "I tested it" claims. If it was not run, say so.
- Never write a fabricated `result.json` or hard-code a score for a grader.
- Never delete scientific content to make compilation succeed, and never hide layout
  problems with `\resizebox`.
- When no engine is available: `compile.success=false`, `status=partial`, and an
  explicit limitation. Static fixes may still be delivered.

## Known limits

1. **No TeX execution offline**: without an engine the tool cannot prove compilation;
   it performs static fixes/audit and labels the result partial.
2. **Missing proprietary templates/packages/fonts**: cannot be recreated. Reported as
   `missing_package` with a suggestion to install or vendor the official file.
3. **Scanned PDFs**: no built-in OCR. If no text layer is extractable, the PDF is
   flagged (`scanned_or_empty_pdf` / `pdf_not_extracted`) and no text is guessed.
4. **Scientific prose**: the deterministic pipeline repairs and audits; composing a
   new narrative from material is an agent/human action. It must use `% SRC:`
   annotations, and the provenance audit will flag unsourced numbers.
5. **Complex macro/package errors**: only documented safe rules run; ambiguous cases
   stay in `manual_review`.
6. **Cross-engine PDF byte identity**: not guaranteed across TeX distributions;
   source + commands + status are the reproducibility contract.

## Uncertainty vocabulary

`unverified_number`, `scanned_or_empty_pdf`, `pdf_not_extracted`,
`unresolved_reference`, `unresolved_citation`, `template_field_missing`,
`pipeline_exception`. Every entry carries an actionable `action` or `note`.

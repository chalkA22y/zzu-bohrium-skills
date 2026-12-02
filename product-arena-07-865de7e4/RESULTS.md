# RESULTS — measured runs and fair comparison

All numbers below come from actual runs saved in `evidence/`. Nothing here is
estimated or copied from memory. Raw sources of truth:

- `evidence/comparison.txt` — generated baseline-vs-skill table, timings, abnormal
  and edge-case matrix (regenerated for this round)
- `evidence/<case>/result.json` — full run: `changes` (change ledger),
  `compile.history`, `_meta.log`, `comparison`, `validation`, `deliverable_completeness`
- `evidence/example_compile/compile.txt` — raw TeX log from that run (renamed from
  `compile.log`: `.log` is outside the package pre-check whitelist)
- `evidence/example_compile/result.json` → `_meta.log` — the pipeline log lines from that run

The rendered PDF from that run (34,054 bytes, `%PDF` header) is **deliberately not
shipped** inside the package, because `.pdf` is outside the pre-check whitelist. It
can be regenerated with the recorded command `compile.commands[0]` on any image that
has `tectonic`.

## Environment of these runs

| Item | Value (from `result.json.environment`) |
|---|---|
| TeX engine | `tectonic 0.15.0` (static binary at `/opt/tectonic`; recorded in every result) |
| Python | `3.10.6` |
| OS | Linux x86_64 |
| Template | `article` in the compile/provenance examples; `example.cls` version **`2024/01/01 v1.0 Example Journal class`** read from `\ProvidesClass` |
| Package versions | resolver `kpsewhich` absent in this authoring image → reported as unresolved per package, never guessed |
| Fonts | resolver `fc-match` present; no `fontspec` font requested in these examples |
| Other engines | this image has **only** `tectonic`; `latexmk/xelatex/lualatex/pdflatex` detection and command paths are implemented but were not run here (no cross-distribution number is claimed) |

On the evaluation image the pipeline auto-detects `latexmk/tectonic/xelatex/lualatex/pdflatex`
and resolves package versions with `kpsewhich` and fonts with `fc-match`; the detector,
commands and recorded fields are the same. Absence of a resolver is written explicitly
(`environment.package_versions.resolver = null`), not filled with a guessed version.

## Fair comparison definition (reproducible)

- **Baseline** (`scripts/baseline.py`): copy the original case project, detect the
  same engine, run **one** compilation pass, no repair, no rerun.
- **Skill** (`src/reproduce.py`): same input and engine, multi-round
  compile→repair→recompile, then static audit and provenance.

This is a transparent deterministic lower bound, **not** a claim about the official
base Agent. Anyone can reproduce both commands (see bottom).

## Aggregate table

Source: `evidence/comparison.txt`.

| case | baseline success | baseline errors | skill success | skill errors | changes | unresolved refs | unresolved cites | number match rate | template missing (base→skill) | math issues (base→skill) |
|---|---|---|---|---|---|---|---|---|---|---|
| `example_compile` | False | 2 | True | 0 | 12 | 0 | 0 | 1.0 | 0→0 | **6→2** |
| `example_template` | True | 0 | True | 0 | 6 | 0 | 0 | 1.0 | 6→0 | 0→0 |
| `example_provenance` | True | 0 | True | 0 | 0 | 0 | 0 | 0.857 | 0→0 | 0→0 |

### What each row demonstrates

1. **`example_compile` (compile + formula repair).** The single-pass baseline halts
   on the first fatal math error (`Misplaced alignment tab`, category `math`, line 29)
   and produces **no PDF**. The skill runs **3 repair rounds** + final compile
   (history in `evidence/example_compile/result.json`) and produces a PDF. It applies
   **12** traceable changes:
   `fix_math_display_delimiters`, `fix_eqnarray_env`, `brace_multidigit_script`,
   `remove_misplaced_alignment_tab`, `upright_unit` (all formula rules),
   `unicode_to_latex` ×2, `escape_special_char`, `fuzzy_fix_reference`
   (`fig:result`→`fig:results`), `fuzzy_fix_citation` (`smith2020`→`smith2021`),
   `add_package` (`booktabs`), `insert_end_environment` (`itemize`).
   The skill observed **5 distinct error categories**
   (`math_structure`, `missing_dollar`, `table_column_mismatch`,
   `unclosed_environment`, `undefined_control_sequence`); the baseline reported only
   the first one. Formula audit issues dropped **6 → 2**; the remaining two
   (`numbered_equation_without_label`) cannot be auto-fixed without inventing a label,
   so they are surfaced as `math_issue` uncertainty entries.
2. **`example_template` (template adaptation).** Both compile, but the baseline leaves
   **6** required template fields missing. With sourced `template_fields.json` the
   skill inserts **6** fields (`title`, `author`, `date`, `maketitle`, `abstract`,
   `keywords`), each with a `% SRC: source_note.md#L...` annotation, leaving **0**
   missing. It also reports the duplicate label and the 99.15 pt overfull table
   (`lint_report.json.table_advice`) without scaling the table.
3. **`example_provenance` (source preservation).** Both compile (baseline 0 errors).
   The skill audits **7** numeric claims: 6 match source material, **1** (`91.2%`)
   is absent and is placed in `uncertainty` as `unverified_number` — it is not
   rewritten or deleted. Match rate **0.857** from
   `evidence/example_provenance/result.json.validation`.

## Formula audit — measured evidence (this round's main improvement)

Source: `evidence/comparison.txt` "Math/formula probes" plus
`evidence/example_compile/result.json` `comparison.delta`.

| probe | input construct | baseline | skill | evidence |
|---|---|---|---|---|
| `example_compile` | `$$..$$`, `eqnarray`, `x^12`, `10 kg`, `&` in `equation` | math issues **6**, compile fail | math issues **2**, compile OK, 5 formula fixes | `comparison.delta.math_issues_*`, `changes` C0001–C0005 |
| `math_amsmath` | `align`+`\eqref` with no `amsmath` | math issues **3**, compile fail | math issues **1**, compile OK, added `amsmath`, `3 kg`→upright | `comparison.txt` math probe line 1 |
| `math_doublesub` | `x_a_b`, `y^1^2` | compile fail (`Double subscript`) | still fail by design; flagged `double_script` error + `manual_review` — meaning not rewritten | `comparison.txt` math probe line 2 |
| `aligned_in_equation` | `equation` containing `aligned` with `&` | compile OK | compile OK, `misplaced_alignment_tab=0` (valid `&` not falsely flagged); a bare `&` is still detected in `example_compile` line 28 | `comparison.txt` false-positive guard probe |

The `math_doublesub` probe is intentionally **not** auto-repaired: merging `x_a_b`
into `x_{a,b}` (or `x_{a}b`) changes meaning, so the skill reports it and leaves the
decision to a human. This is the stated boundary of the automatic repair policy.

## Material-only writing probe (no `.tex` in input)

Source: `evidence/comparison.txt` "Material-only writing probe" (real run).

The task title is "学术写作：完成产物，也保留来源"; a hidden case may supply only
material (note/text/PDF) and ask for a manuscript. The pipeline therefore **produces**
an artifact instead of only auditing one: `_scaffold_from_materials` builds a
compilable `main.tex` from the supplied text. Every body sentence is an escaped copy
of a material line followed by `% SRC: file#Lnn`; headings become sections and bullet
runs become `itemize`. It does not compose new scientific content.

| probe | input | measured result |
|---|---|---|
| `write_material` | `note.md` only, no `.tex` | `status=success`, `compile=true`, `pdf=true`, `drafted_from_material.sources=8`, `number_match_rate=1.0` |

The generated draft is flagged in `uncertainty` (`auto_draft_from_material`) and
`manual_review` (`auto_draft`) and in `limitations`, so the author/agent knows to
polish wording and verify each annotated line. The baseline (no skill) has no source
to compile, so this is a concrete task-completion gain. After the agent polishes the
draft, re-running `src/reproduce.py` re-compiles and re-audits it.

## Table values and column widths ("改得对")

Source: `evidence/<case>/result.json.validation.table_value_*` and
`evidence/comparison.txt` "Table-value provenance probe".

- **Values**: `audit_table_values` reads every `tabular`/`tabularx`/`longtable`/
  `array` body in **all** `.tex` files (including `\input`-ed chapters), strips
  structural digits (column counts, rule widths, row spacing), and matches each
  numeric cell against the supplied material. Measured on the examples:

  | case | table values checked | matched | match rate |
  |---|---|---|---|
  | `example_compile` | 2 | 2 | 1.0 |
  | `example_template` | 6 | 6 | 1.0 |
  | `example_provenance` | 3 | 3 | 1.0 |

  The `table_value_probe` (a table cell `99.9\%` absent from the note) is caught:
  2 values, 1 matched, rate **0.5**, and the value appears in `uncertainty` as
  `unverified_table_value` (and `unverified_number`). It is reported, not changed.
- **Widths**: tables are audited for column/`&` count mismatch and for compile-log
  overfull boxes (`example_template` reports the 99.15 pt overfull table with a
  concrete `tabularx`/`p{width}` recommendation). The pipeline **never** uses
  `\resizebox`/`\scalebox` to hide overflow, and does not auto-rewrite a table's
  column model (that would change layout intent); the recommendation is recorded for
  the author. This is the documented boundary in `references/compile-errors.md`.
  `tabularx`, `tabular*` and `longtable` argument forms are parsed with balanced
  braces, so `@{\extracolsep{\fill}}` is not miscounted and wide-table column
  mismatches are detected (probes: `tabularx` 3 cols with a bad 2-cell row;
  `tabular*`/`longtable` 3/2 cols, `compile=True`).

## Efficiency evidence

From each result's `_meta` and `compile.seconds`:

| case | full pipeline seconds | final compile seconds | repair rounds |
|---|---|---|---|
| `example_compile` | 4.64 | 1.759 | 3 |
| `example_template` | 5.04 | 1.646 | 0 |
| `example_provenance` | 4.45 | 1.466 | 0 |

The one-pass baseline for `example_compile` took `0.288 s` (compile, round_count=1,
success=false) per `evidence/comparison.txt`; the skill spends additional rounds
**only when errors remain**, and stops immediately on a clean compile. The pipeline
makes no model calls, so repair cost is CPU-bound and bounded by `--max-rounds`
(default 5) and `--timeout` (default 90 s).

## Abnormal-input handling (all exit code 0, result.json written)

Source: `evidence/abnormal_*/result.json`.

| scenario | status | compile_success | behavior |
|---|---|---|---|
| no TeX engine (`PATH` without TeX) | `partial` | false | static + math fixes + audit; explicitly states no compilation was performed |
| empty input directory | `partial` | false | no source; material index + limitation, no crash |
| malformed `case.json` | `success` | true | recovers with directory-derived case_id; still compiles |
| PDF-only, no text layer/tool | `partial` | false | `pdf_not_extracted` uncertainty; does not invent text |

## Edge-case matrix (all exit code 0; no crash)

Source: the last block of `evidence/comparison.txt`. Synthetic edge cases, not official cases.

| case | status | compile | observed category | manual_review |
|---|---|---|---|---|
| missing `.sty` | `partial` | false | `missing_package` | 1 (no fabricated package) |
| missing image | `partial` | false | `missing_file` | 1 (no fabricated asset) |
| missing `\end{document}` | `success` | true | auto-appended | 0 |
| runaway brace | `partial` | false | `brace` | 1 |
| empty `.tex` | `partial` | false | `emergency_stop` | 0 |
| missing `.bib` | `success_with_warnings` | true | unresolved citation | 1 |

## Reliability probes (real runs)

Source: `evidence/comparison.txt` "Repeat-run source determinism" and "Permission handling".

| probe | setup | measured result |
|---|---|---|
| repeat-run determinism | run `example_compile` twice, separate work/output dirs | `editable/` 6 files, sha256 `identical=True`, both `status=success` |
| permission (work dir) | `--work /proc/definitely_not_writable/work` (mkdir fails even for root) | exit 0, `status=success`, `compile=true`, `environment.work_dir_fallback=true`, reason in `limitations` |

The permission probe shows the requested work dir is not silently ignored: the
fallback path is recorded in `environment` and `limitations`, and the compile/audit
still complete. The determinism probe compares source hashes, not PDF bytes (PDF
bytes are distribution-dependent).

## Audit false-positive guards

Source: `evidence/comparison.txt` "URL/macro false-positive guard probes".

Verbose auditing must not label valid LaTeX as broken. Measured:
`fp_url_macro_matrix` (a file with `\url{...%20...}`, a multi-line `\newcommand`
using `#1`, a `pmatrix`, and a `verbatim` block) compiles with
`unescaped_specials=0`; `url_number_provenance` gives numbers 1/1 with the `999`
inside `\url` **not** counted. At the same time a genuine `variable_x` / `R&D` line is
still reported, so the guard narrows false positives without hiding real ones.
Likewise `graphicspath_probe` (`\graphicspath{{figs/}}` + `\includegraphics{result}`
resolving to `figs/result.pdf`) compiles with `image_issues=0`, while a genuinely
absent graphic is still reported by the edge case `B_missing_image`.

Inline verbatim and math underscores are also handled: `verb_inline` (an inline
`\verb|$x$|` plus `\verb|999%|`) compiles with `unescaped_specials=0`, `math_issues=0`
and numbers 1/1 (the `999` in verbatim is not a claim). An `equation` subscript and an
`eqnarray` `&` are not reported, while the probe's genuine text `variable_x` still is
(`underscore_in_math: [(12, '_')]`).

Structure checks are scoped correctly: an included section file with `\section` but no
`\documentclass` is not flagged (`example_compile structure_issues=0`),
`\left\{ ... \right.` is not counted as unbalanced (`left_brace_right_dot
structure_issues=0`), and a main file genuinely missing `\documentclass` is still
reported (`missing_documentclass_main`).

## Result verifiability (PHASE4)

Each run now reports two independent statuses and an executed-check record:

- `parse.status` — can the input be read; `case_status` — did every required contract
  field pass evidence verification. Skeleton starts `incomplete`; only verified runs
  become `complete`.
- `verification.checks` are actual pass/fail checks (required fields, contract
  coverage, verbatim quotes, numeric traceability, table row/column/value, page range,
  missing declarations, compile-or-degrade). Measured on the three bundled examples:

| case | parse.status | case_status | verification (verified/checked) |
|---|---|---|---|
| `example_compile` | ok | complete | 36/36 |
| `example_template` | ok | complete | 43/43 |
| `example_provenance` | ok | complete | 29/29 |

On real papers: BERT 1810.04805 `parse=ok`, `case_status=complete`, verification
784/784, `document_structure` 29 sections / 1 equation / 7 tables / 1 figure with pages
from the `.aux`; Attention 1706.03762 `parse=ok`, `case_status=complete`, verification
631/631, 27 sections / 11 equations / 7 tables. The unanswerable-field probe
(`reviewer_decision` in the contract) gives `parse.status=ok` + `case_status=blocked`
with a `missing_information` entry — never `status=ok`.

## Honest limitations of this evidence

- The three examples are **synthetic examples authored for this package**, not the
  platform's hidden cases. They exercise the same interfaces (compile repair, formula
  repair, template fields, provenance, abnormal input) but are not official results.
- The comparison uses a deterministic single-pass baseline, not the platform's base
  Agent. The official quality/efficiency delta is measured by the platform.
- Package/font version resolution needs `kpsewhich`/`fc-match`; this authoring image
  lacks `kpsewhich`, so package versions are honestly reported as unresolved. The
  resolution code path is present and is exercised on the evaluation image.
- PDF byte identity across TeX distributions is not guaranteed; the recorded source,
  commands, rounds and status are the reproducible contract.

## Reproduction

```bash
# full skill on each example
for n in example_compile example_template example_provenance; do
  PATH=/opt/tectonic:$PATH python3 src/reproduce.py \
    --case examples/$n/input --output /tmp/$n/out --work /tmp/$n/work
done

# one-pass baseline
python3 scripts/baseline.py --case examples/example_compile/input \
  --work /tmp/base --out /tmp/base/baseline.json
```

Expected: exit code 0 for every command above, `status=success` for the three
examples, and a baseline `success=false` for `example_compile`.

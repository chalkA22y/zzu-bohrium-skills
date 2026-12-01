# Compile errors: classification, location and safe repair

## Two-layer diagnosis

1. **Log layer** (`scripts/compile.py`): parse every reachable `! ...` error and
   `file:line:` diagnostic. For each error record `category`, `message`, `detail`,
   `file`, `line`, `suggestion`, `context`, `raw`.
2. **Static layer** (`scripts/lint.py`): find what TeX never reached because it
   halted (unbalanced environments, braces, math, refs, tables). Baseline agents
   typically stop at the first fatal error; this pipeline unions both layers.

## Categories and automatic policy

| Category | Typical log signal | Automatic action | Confidence |
|---|---|---|---|
| `undefined_control_sequence` | `Undefined control sequence \toprule` | add mapped package (`booktabs`) if the command→package map is unambiguous | high |
| `unclosed_environment` | `\begin{itemize} ... ended by \end{document}` | insert/replace the matching `\end{...}` | medium |
| `missing_dollar` / `math` | `Missing $ inserted` | escape a bare `_` on the reported line outside math (`x_y` → `x\_y`) | medium |
| `missing_file` | `File 'fig.png' not found` | copy the same basename from the input tree | high |
| `unclosed brace` / `runaway` | `Runaway argument`, `File ended while scanning` | report only (unsafe to guess) | — |
| `missing_package` / class | `.sty/.cls not found` | report + install suggestion (never fabricate) | — |
| `encoding` | `Unicode character`, `inputenc Error` | map typographic Unicode/Greek to LaTeX, strip BOM, normalise newlines | high |
| `package_error` / `template_error` | `Package X Error`, `Missing \begin{document}` | report; structural fixes only when unambiguous | — |
| `capacity` / `emergency_stop` | `TeX capacity exceeded` | report root cause, do not mask | — |

## Iterative convergence

Because TeX often aborts at the first fatal error, the pipeline works in rounds:

```
compile → parse errors → apply safe fixes → recompile → compare error count
```

- A round is **accepted** only if the compile succeeds or the error count does not
  increase; otherwise the round is reverted and recorded in
  `change_ledger.json.rejected`.
- Every applied change has `file`, `line`, `before`, `after`, `evidence`,
  `confidence`, so a reviewer can reproduce it.
- The loop stops at success, at no applicable fix, or at `--max-rounds`.

## Non-goals

The tool never "fixes" a document by deleting content, wrapping everything in
`\resizebox`, suppressing errors, or replacing unknown commands with blanks.

---

# Tables, floats and mathematics

## Tables

For each `tabular`, `tabular*`, `tabularx`, `longtable` and `array`, the linter
records environment, line, column specification, declared column count, row count
and any row whose `&`-separated cell count (accounting for `\multicolumn{n}`)
differs from the specification. Environment arguments are parsed with balanced
braces, so `tabularx`/`tabular*` `{width}{spec}` forms and nested
`@{\extracolsep{\fill}}` wrappers are counted correctly.

- Column specs understand `l c r X S P m{...} p{...}` and strip `@{...}`, `>{...}`,
  `<{...}`.
- Compile-log `Overfull \hbox (Npt too wide)` is attached to the affected line
  range and turned into concrete advice: use `tabularx`/`p{width}`, shorten text,
  or split the table.
- **Table values** (`scripts/provenance.py:audit_table_values`) are matched against
  the supplied material for every table in every `.tex` file (structural digits such
  as column counts, rule widths and row spacing are stripped first). An untraceable
  cell becomes `uncertainty.unverified_table_value`; it is reported, never rewritten.
- Widths are never "fixed" with `\resizebox`/`\scalebox` (that hides overflow); the
  column model is not auto-rewritten because that changes layout intent.
- **No automatic `\resizebox`/`\scalebox`.** Scaling hides layout violations, so it
  is explicitly avoided; the issue stays visible for a real fix.

## Mathematics

The math audit (`scripts/lint.py:_audit_math`) covers the elements named in the
rubric ("公式符号与编号"):

| Element | Detected as | Severity |
|---|---|---|
| delimiter balance | odd `$`, unbalanced `\[ \]`/`equation`/`align`/`gather`/`multline` | error |
| brackets | unbalanced `\left`/`\right` | error |
| multi-line alignment | `align` with rows but no `&`; `&` illegally used in `equation`/`gather`/`multline` (a nested `aligned`/`array`/`matrix`/`cases`/`split` is recognised as legal, so its `&` is not flagged) | warning/error |
| numbering & references | numbered `equation`/`align` without `\label`; `\label` in a starred env; `\label` on a `\nonumber` row | warning |
| symbols | repeated subscript/superscript (`x_a_b`); unbraced multi-digit script (`x^12`) | error/warning |
| units vs variables | a number followed by an SI unit (`3 kg`) that is not upright | warning |
| theorem/proof | `theorem`/`lemma`/... used without `\newtheorem` | error |
| package chain | `align`/`\eqref`/`\operatorname` used without `amsmath` loaded | error |
| deprecated forms | `$$..$$`, `eqnarray`, `\over` | warning |

Repair policy in `scripts/repair.py:fix_math` — only **semantics-preserving**
transformations are applied, each with a change-ledger entry:

- `$$..$$` → `\[..\]`; `eqnarray` → `align`; `x^12` → `x^{12}`;
- `3 kg` → `3\,\mathrm{kg}` (upright unit; small unambiguous unit list);
- removal of an illegal `&` inside `equation`/`gather`/`multline` (guarded so a
  nested `aligned`/`array`/`cases` is never touched);
- `\usepackage{amsmath}` added when `align`/`\eqref`/... is used but not loaded.

Anything that could change **meaning** (double subscript, bad math delimiter,
renumbering, symbol rewriting) is **not** auto-edited: it is reported in
`lint_report.json`, surfaced as a `math_issue` uncertainty entry and, for fatal
cases, kept in `manual_review`. Numbering and symbols are never silently changed.

## Graphics resolution

`\includegraphics` names are resolved with `\graphicspath{{dir/}...}` and, when the
extension is omitted, against `.pdf/.png/.jpg/.jpeg/.eps/.svg/.gif/.bmp`. A present
figure reached through a graphics path is not reported missing; a genuinely absent
one still becomes an `image_issue` / `manual_review` entry (never a fabricated asset).

## Special characters and verbatim-like contexts

The unescaped-special scanner (`_audit_specials`) ignores characters inside
`\url`/`\path`/`\nolinkurl`, the first argument of `\href`, and inline verbatim
(`\verb`, `\lstinline`, `\mintinline`) — all blanked *before* comment stripping, so a
`%` inside them is not mistaken for a comment. `#1`..`#9` / `##` are treated as macro
parameters. `_` is only flagged outside math (subscripts in `equation`/`align`/
`eqnarray`/`array`/matrix environments are legal), and `&` is not flagged inside
table or math environments. `provenance` and `_audit_math` blank the same constructs so
URL/verbatim digits are not claims and `\verb|$x$|` does not break `$` balance.
Genuine unescaped `_`, `#`, `&` in running text are still reported and repaired.

Structure checks are scoped per role: `\documentclass` is required only in the main
file (an `\input`-ed chapter is not flagged for lacking it), and brace counting ignores
`\{`/`\}` so `\left\{ ... \right.` is not reported as unbalanced.

## Multi-file error localization

TeX logs open included files as `(sections/body` (extension frequently omitted) and
close them with `)`. For a bare `!` error the parser walks backwards, pairing each
standalone `)` with the preceding open, and attributes `l.N` to the nearest still-open
`.tex`/`.ltx` or path-like file. This prevents a common failure mode: reporting an
error in an include as `main.tex` and then editing the wrong line. Verified with a
synthetic case whose error was in `sections/body.tex`; the change ledger recorded
`sections/body.tex:3` and the compile succeeded.

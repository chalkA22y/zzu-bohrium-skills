# Cross-references and bibliography

## What is checked

- `\label` keys per file and line; duplicate labels.
- `\ref`, `\eqref`, `\autoref`, `\cref`, `\pageref`, `\nameref` targets.
- `\cite`, `\citep`, `\citet`, `\parencite`, `\textcite`, `\footcite`, `\autocite`
  keys versus `.bib` entries.
- Empty reference/citation arguments.
- Unused labels and uncited bib entries (informational).

## Repair policy

1. Exact key present → no change.
2. Key missing but a close label/bib key exists (`difflib` ratio ≥ 0.82) → replace
   and log `fuzzy_fix_reference` / `fuzzy_fix_citation` with confidence `medium`.
3. No close match → `manual_review` entry. The pipeline never creates a fake bib
   entry, DOI or author to make a citation resolve.

## Multi-pass

- `latexmk` handles reruns and BibTeX/Biber automatically.
- Plain engines run multiple passes; `biber` is chosen for `biblatex`, otherwise
  `bibtex`.
- The final result records `rounds`, commands and the log path so the same
  convergence can be reproduced.

## Reviewer checklist

- `validation.unresolved_refs` and `validation.unresolved_citations` are zero, or
  each remaining key appears in `uncertainty`.
- `lint_report.json` lists `unused_labels` / `uncited_bib` for editorial review
  (these are not compile errors).
- If the project ships a `.bbl` but no `.bib`, its `\bibitem` keys are treated as a
  resolved bibliography (and `\bibliography{X}` is rewritten to `\input{X.bbl}` by a
  logged repair), so a publisher-style hand-off does not report false dangling cites.

---

# Template adaptation and required fields

## Detection

- `\documentclass[opts]{class}` is parsed from the main file.
- A local `class.cls` is inspected for `\ProvidesClass` and for definitions such as
  `\newcommand{\keywords}` to infer required commands.
- The audit checks: `\title`, `\author`, `\date`, `\maketitle`, `abstract`, `keywords`.

Missing fields are listed in `validation.template_missing_fields` and `uncertainty`
(`template_field_missing`). They are not filled with invented data.

## Sourced injection (optional)

An agent that has real values from the case material may write
`/app/work/template_fields.json` (or `input/template_fields.json`):

```json
{
  "title":  {"value": "A Study of Example Systems", "source": "source_note.md#L3"},
  "author": {"value": "Jane Smith",              "source": "source_note.md#L4"},
  "date":   {"value": "2024",                    "source": "source_note.md#L5"},
  "maketitle": {"value": "",                     "source": "source_note.md#L3"},
  "abstract":  {"value": "...",                  "source": "source_note.md#L7"},
  "keywords":  {"value": "reproducibility",      "source": "source_note.md#L6"}
}
```

The pipeline inserts the value, appends `% SRC: <source>` on the inserted line, and
emits a `fill_template_field` change with the source as evidence. If the class
defines `\keywords`, the command is used; otherwise a clearly labelled
`\textbf{Keywords:}` line is used.

## Boundary

A template that requires proprietary `.cls`/`.sty` files cannot be reproduced from
nothing. The pipeline reports `missing_package` with an install/vendor suggestion
and keeps the source editable; it never writes a fake class file.

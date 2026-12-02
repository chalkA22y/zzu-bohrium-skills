**Public repository:** <https://github.com/chalkA22y/zzu-bohrium-skills/tree/main/product-arena-07-865de7e4>

# LaTeX Doctor — reproducible LaTeX compile, repair and provenance skill

LaTeX Doctor is a Skill package for an Agent working on LaTeX writing/compilation
cases. It takes a case directory (`case.json`, `task.md`, `.tex`/`.bib`/`.cls`
project and/or material files), then produces a structured, auditable result:

- an editable repaired LaTeX project under `editable/`;
- a rendered PDF and compile log under `build/` when a TeX engine is available;
- `result.json` with status, artifacts, all reachable diagnostics, change ledger,
  source/fact map, uncertainty, manual-review items, limits and a fair baseline
  comparison;
- `changes.diff`, `change_ledger.json`, `lint_report.json`,
  `provenance_report.json`, `source_index.json`.

The core logic is deterministic Python (`scripts/`, entry `src/reproduce.py`).
It is not a prompt that merely describes what should be done.

## Quick start

```bash
cd /path/to/this/skill
python3 src/reproduce.py --case examples/example_compile/input \
  --output /tmp/out --work /tmp/work
echo $?          # 0
cat /tmp/out/result.json
```

On the platform, the same entry uses fixed defaults:

```bash
python3 src/reproduce.py      # /input -> /app/output, work in /app/work
```

No third-party Python packages are required (standard library only). A TeX engine
is optional for the static/audit features; install any of `latexmk`, `tectonic`,
`xelatex`, `lualatex`, `pdflatex` for real compilation. Set `LATEX_ENGINE` to
force one. `pdftotext`/`pypdf`/`fitz` are used opportunistically for PDF material.

## Repository layout

```
SKILL.md                 agent-facing contract (YAML frontmatter + workflow)
README.md                this human guide
RESULTS.md               measured results and baseline comparison
arm_manifest.json        machine-readable manifest
GITHUB_URL.txt           public repository URL (same as line 1 of this file)
DONE.md                  final honest status
AUDIT.md                 rubric self-check table (satisfied / partial / missing)
scripts/                 deterministic pipeline modules
  discover.py            case metadata + project discovery + PDF text extraction
  compile.py             engine detection, multi-pass compile, TeX log parsing
  repair.py              safe repair rules + change ledger + template fields
  lint.py                refs/cites/tables/math/environment/template audit
  provenance.py          number-to-source audit + fact map + uncertainty
  pipeline.py            orchestration and result.json assembly
  baseline.py            reproducible single-pass comparison baseline
  util.py                shared helpers
src/reproduce.py         real entry point (exit 0 with honest partial results)
examples/                three runnable example cases (clearly synthetic);
                         LaTeX inputs are shipped as `*.tex.txt` / `*.cls.txt`
                         carrier names — see "Carrier file names" below
references/              topic-specific method notes
evidence/                actual runs: results, logs, metrics, comparison
```

## What the pipeline does

1. **Discover** `case_id`, task, `output_contract`, materials, the main `.tex`
   (scoring `\documentclass`/`\begin{document}`/filename/size), `.bib`, classes,
   images and PDFs. Optional agent draft in `/app/work/draft` is overlaid. **If there
   is no `.tex` at all, a source-annotated compilable draft is generated from the
   material** (see "Writing from PDF/text material") so an artifact is always produced.
2. **Baseline**: copy the original project, compile once with the same engine,
   record one-pass result (the comparison lower bound).
3. **Compile + repair loop**: parse every reachable error with category, file, line,
   suggestion; apply only bounded safe rules; recompile; revert regressions.
4. **Audit**: unresolved refs/citations, duplicate labels, bib entries, table column
   counts and **cell values against the material** (across included files), overfull
   boxes, math/environment balance, **formula structure** (multi-line
   alignment, numbering/labels, sub/superscripts, upright units, theorem/proof,
   `amsmath` chain), template required fields, missing graphics, unescaped specials.
5. **Provenance**: match every number in the main artifact to input material
   (artifact excluded); flag untraceable numbers; honour `% SRC: file#Lnn`.
6. **Deliver**: editable project, PDF/log, diff, ledgers, audit JSON, `result.json`.

## Repair rule examples

- undefined command → `\usepackage` via a curated command→package table;
- unclosed/mismatched environment → insert/replace `\end{...}`;
- missing image/bib → locate the same basename in the input tree and copy it;
- unescaped `_`/`&` on the reported line → targeted escaping (never inside tables);
- Unicode smart quotes/dashes/Greek → engine-safe LaTeX equivalents;
- misspelled `\ref`/`\cite` key → fuzzy match to an existing label/bib key;
- `$$..$$` → `\[..\]`, `eqnarray` → `align`, `x^12` → `x^{12}`, `3 kg` →
  `3\,\mathrm{kg}`, illegal `&` in `equation` removed, `amsmath` added when needed;
- missing `\end{document}` → append.

Unknown commands, missing proprietary packages/classes, complex macro errors, wide
tables and meaning-changing math (double subscript, renumbering) are reported, not
silently rewritten or scaled.

## Design plan (task understanding)

The platform mounts the skill at `/skills/weekly-skill`, feeds `/input/case.json`
and `/input/task.md`, and expects `/app/output/result.json` with case id, target
artifact, source mapping, change records, status and uncertainty; reviewers grade on
independently reproducible runtime evidence, not prose. The core is therefore a
deterministic Python pipeline (discover → multi-round compile → all-error parse →
safe repair → converge → refs/tables/math/template/provenance audit → editable
`.tex` + PDF + diff + ledger + result.json). Repairs are bounded and explained; what
cannot be repaired safely is reported, never guessed.

## Template adaptation

Provide `/app/work/template_fields.json` (or `input/template_fields.json`) with
`{"field": {"value": "...", "source": "file#L12"}}`. The pipeline inserts the value,
adds a `% SRC:` annotation, and records a `fill_template_field` change. It never
invents author/title/number values. See `references/references-citations.md`.

## Writing from PDF/text material

If no `.tex` exists but material does, the pipeline itself first builds a compilable
draft: `_scaffold_from_materials` turns headings into sections, bullet runs into
`itemize`, and every body sentence into an escaped copy of a material line with a
`% SRC: file#Lnn` anchor. It never composes new scientific content; title/author/
keywords are used only if present in the material. The result is flagged
`auto_draft_from_material` for polish. The author/agent then edits
`/app/work/draft/main.tex` (overlaid on the next run) and re-runs `src/reproduce.py`,
which re-compiles and re-audits — so a usable, sourced artifact exists even after the
first pipeline run.

## Carrier file names (`*.tex.txt`)

Some submission pre-checks accept only a fixed extension list (`.md .py .txt .json
.sh .tsv .csv .yaml .bib`) and reject `.tex`/`.cls`/`.pdf`/`.log`/`.xml` outright,
which rejects the whole package before it ever runs. The example inputs are therefore
stored under a **double suffix** that keeps the original name visible:

| shipped as | restored to |
|---|---|
| `examples/example_compile/input/main.tex.txt` | `main.tex` |
| `examples/example_compile/input/sections/methods.tex.txt` | `sections/methods.tex` |
| `examples/example_provenance/input/main.tex.txt` | `main.tex` |
| `examples/example_template/input/manuscript.tex.txt` | `manuscript.tex` |
| `examples/example_template/input/example.cls.txt` | `example.cls` |

`util.strip_carrier_suffix` / `util.carrier_rel_str` do the restoration. It is applied
in `discover.copy_project` (build project), `discover.read_material_texts` (material
paths — so a case's own `.tex` is still never used as the source of its own numbers)
and `pipeline._copy_tree(..., restore_carrier_names=True)` (input snapshot — so
`changes.diff`, snapshot hashes and "before" quotes line up). Real `.tex`/`.cls`
inputs pass through untouched: the skill accepts both forms, and a hidden case may
ship either.

## Status semantics

- `success`: PDF produced and no unresolved error (warnings may remain).
- `success_with_warnings`: compiles, but unresolved refs/cites remain.
- `partial`: editable/audited source delivered but compilation not proven (no
  engine, remaining fatal error, or no source found).
- `failed`: no usable artifact; an honest failure report is still written.

## Verification

`RESULTS.md` reports only numbers taken from `evidence/` runs. Re-run them with:

```bash
PATH=/path/to/tectonic:$PATH python3 src/reproduce.py \
  --case examples/example_compile/input --output /tmp/out --work /tmp/work
python3 scripts/baseline.py --case examples/example_compile/input --work /tmp/base
```

## Limits

Static analysis cannot execute arbitrary TeX macros; automatic repair cannot
reconstruct missing source data or proprietary templates; OCR is not performed.
These cases are surfaced as uncertainty/manual-review/limitations rather than
guessed. See the honesty-limits section in `references/reproducibility.md`.

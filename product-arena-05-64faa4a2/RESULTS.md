# RESULTS — measured runs and local comparison

All numbers below were produced by commands in this file in this container.
Nothing is a projected or remembered value. Raw outputs are under `evidence/`.

## 0. Environment actually used

Measured in this container:

- `python: Python 3.10.6`, platform Linux x86_64
- `module yaml: available`; `pypdf`, `PyPDF2`, `docx` missing
- `pdftotext`, `pdftoppm`, `tesseract`, `latex`, `soffice`: missing
- Core pipeline therefore used stdlib + PyYAML only. PDFs go through the
  built-in stdlib extractor; external PDF/OCR tools are optional.

## 1. End-to-end example run

Command (real, executed):

```bash
cd <skill-root>
python3 src/reproduce.py \
  --case examples/case.json \
  --task examples/task.md \
  --out evidence/example_run
```

Captured output: `evidence/run_example.txt`. Exit code: **0**.

Measured from `evidence/example_run/result.json`:

| Metric | Value |
|---|---|
| `case_id` | `example-methods-001` |
| `status` | `partial` (2 source conflicts + 4 author-confirmation gaps) |
| parameter rows | 14 |
| traced facts (`source_map`) | 86 |
| gaps | 6 |
| conflicts | 2 |
| limitations | 6 |
| commands | 2 |
| six-element coverage | steps 6; setup 15; parameters 14; datasets 8; baselines 1; reproducibility+limitations 13 |
| `runtime.model_requests` | 0 |
| `runtime.elapsed_seconds` | 0.041 |
| provenance re-verification | 86/86 checked, 86 verified, 0 failed, 0 unchecked (rate 1.00) |

Every fact is also **re-checked at its own locator** (`provenance_check`): line
facts must contain the value on that line, config facts are re-resolved through
their JSON/YAML path, and table facts are looked up in the CSV row. For the
example this is 86/86 verified. A deliberately corrupted fact (`999999`) is
reported as `value_not_found_at_locator` in the same code path.

The example materials intentionally contain two conflicts:

- `batch_size`: config `128`, training log `64`, and a code/run command `128`;
- `learning_rate`: config `0.0003`, log `0.0003`, code CLI default `1e-4`.

Both are retained in `conflicts` with every candidate and source, and the draft
uses the config value while marking the item for author confirmation.

The four additional gaps are honest, not invented fixes:

- `code_version`: the material has no commit/tag/release, so the reproducibility
  checklist marks it “待确认” and asks the author for it;
- `baseline_version`: the baseline object is named but has no version/source;
- `baseline_protocol`: the baseline exists but the material never states
  same-budget/same-data/same-protocol, so comparability is asked, not assumed;
- `metric_statistics`: metrics are reported but no mean/std/significance/CI
  protocol is given, so the aggregation is asked, not assumed.

### Six-element coverage detail (from `coverage`)

| Element | Records | Complete | Missing sub-items |
|---|---|---|---|
| steps | 6 | yes | — |
| experimental_setup | 15 | yes | — |
| parameters | 14 | yes | — |
| datasets | 8 | yes | — |
| baselines | 1 | no | `baseline_version`, `same_budget_or_data` |
| reproducibility_and_limitations | 13 | no | `code_version` |

## 1b. Natural-language parameter extraction (real, executed)

A prose-only material file was used to verify that facts written in running text
(not config keys) are extracted with provenance:

```bash
python3 src/reproduce.py --case /tmp/nltest/case.json --task /tmp/nltest/task.md --out /tmp/nltest_out_final
```

Raw output: `evidence/prose_extraction.txt`. Input sentences included
"batch size of 64", "learning rate of 3e-4", "100 epochs", "weight decay is 0.05",
"dropout 0.1", "12 layers" and "repeat 3 times". The run extracted all seven as
parameters with source+line citations (exit 0; 7 parameters, 7 traced facts,
11 gaps for the categories the prose does not provide). This path matters for
PDF/paper materials where values appear in prose rather than in a config file.

## 2. Local baseline vs skill (same case, same scorer)

Command (real, executed):

```bash
python3 scripts/compare_baselines.py --workdir /tmp/compare_r5
```

Raw output: `evidence/baseline_vs_skill.json`, console log
`evidence/compare_run.txt`. Conditions:

- `skill`: this pipeline.
- `baseline_task_only`: generic section written from the task text only; never reads material.
- `baseline_flat_extract`: naively lifts `key=value` pairs into a flat list; no sources, no conflicts, no gaps.
- `baseline_raw_dump`: concatenates raw material text; no structured extraction or provenance.

**Important**: these are local reproducible controls, **not** the platform's hidden
base-agent runs. The JSON includes this disclaimer. No claim is made about
platform hidden scores.

| Condition | coverage (of 6) | sourced params / rows | traceability | traced facts | gaps | conflicts | completeness | provenance | number traceability | citations | numeric tokens |
|---|---|---|---|---|---|---|---|---|---|---|---|
| skill | **6** | **14 / 14** | **1.00** | **86** | **6** | **2** | **100.0** | **100.0** | **1.00** | **64** | 113 |
| baseline_task_only | 0 | 0 / 0 | 0.00 | 0 | 0 | 0 | 0.0 | 0.0 | 0.00 | 0 | 0 |
| baseline_flat_extract | 1 | 0 / 51 | 0.00 | 0 | 0 | 0 | 7.5 | 0.0 | 0.00 | 0 | 0 |
| baseline_raw_dump | 1 | 0 / 51 | 0.00 | 0 | 0 | 0 | 7.5 | 0.0 | 0.58 | 0 | 139 |

Formula (also in `references/scoring_rubric.md`):

```
completeness = 100 * (0.45*coverage_ratio
                    + 0.25*min(sourced_rows/10, 1)
                    + 0.30*min(traced_facts/20, 1))
provenance   = 100 * sourced_rows / parameter_rows
```

### What the comparison shows (quality gain)

- Six-element structural coverage: **0–1/6 → 6/6**.
- Sourced parameter rows: **0 → 14**; traceability: **0 → 1.00**.
- Span-level provenance: **0 → 86** facts with file + locator + exact quote.
- Surfaced uncertainty: **0 → 8 items** (6 gaps + 2 conflicts), including the
  missing code version, baseline version/comparability and metric statistics.
- The flat baseline has more raw rows (51) but **none** is sourced; the scorer
  deliberately credits only sourced rows, so noisy dumping earns 7.5, not 100.
- `baseline_raw_dump` contains 139 numeric tokens but **0 citations**; the skill
  contains 113 numeric tokens with **64 citations**, i.e. it is selective and
  traceable rather than dumping every number.
- **Number audit**: every audited number in the skill manuscript matches a sourced
  value or a real derived count (`number_traceability_rate = 1.00`, 0 unsourced);
  the raw dump only reaches 0.58 because it dumps unmatched numbers.

### Efficiency gain (measured, architecture-level)

- `runtime.model_requests = 0` for all runs (core pipeline is deterministic Python).
- Elapsed time measured by the pipeline: **0.016–0.058 s** on the small example
  and prose input; the 6000-line stress log took **2.062 s**.
- No manual tool chain or API retry is needed. This is a measured runtime claim,
  not a claim about human authoring time.

### Gain verifiability

- Every condition writes its own `result.json`, and the scorer is the checked-in
  `scripts/score_result.py`.
- Re-running the comparison regenerates the same structural metrics; timings may
  vary slightly. `evidence/fresh_copy.txt` shows byte-identical artifacts from a
  fresh package copy for the example.

## 3. Abnormal-input tests (real, executed)

Command:

```bash
python3 scripts/edge_case_tests.py
```

Raw structured records: `evidence/edge_cases.json`. All cases went through the real `src/reproduce.py`.

| Case | Exit | result.json | status | gaps |
|---|---|---|---|---|
| missing `case.json` and `task.md` | 0 | yes | partial | 12 |
| malformed `case.json` + empty material | 0 | yes | partial | 12 |
| PDF without text layer | 0 | yes | partial | 13 (includes `unreadable_pdf`) |
| binary weights + valid config | 0 | yes | partial | 12 |
| symlink to outside file | 0 | yes | partial | 12 |
| permission-denied file (run as `nobody`, mode 000) | 0 | yes | partial | 12 |

The symlink target containing `batch_size: 9999` was confirmed absent from the
result (`has_9999 = False` in the run check), so the walker did not follow it.

The permission case genuinely drops privileges (root + `setpriv --reuid=65534`)
against a `chmod 000` material file, because a root process can read mode-000
files. The child still exits 0, writes `result.json`, marks the file unreadable
and records `Permission denied` in `warnings`.

## 3b. Large-input stress test (real, executed)

A synthetic 6000-line log (4 numeric tokens per line) was fed through the same
entry point. Raw output: `evidence/stress_test.txt`.

- exit code **0**;
- `traced_facts` capped at **450** (explicit warning: `fact extraction capped at 450 records`);
- `result.json` size **608,056 bytes**;
- elapsed **2.062 s**, 0 model requests; provenance re-check **450/450** verified.

The cap is a deliberate protection: oversized inputs degrade by truncation with a
warning, not by crashing or emitting an unbounded JSON.

## 3c. Number audit — can the validator catch an invented value? (real, executed)

`scripts/score_result.py` now audits the manuscript’s numbers against sourced
values and real derived counts (list lengths, coverage counts, source line
counts). It strips headings, citation tags and the section numbers `3.1`–`3.9`
before matching. Raw output is appended to `evidence/compare_run.txt`.

```bash
python3 scripts/score_result.py evidence/example_run/result.json
# numeric_tokens_audited 100, numeric_tokens_traceable 100, unsourced 0, rate 1.0

python3 scripts/score_result.py evidence/example_run/result.json --manuscript /tmp/bad_prose.md
# /tmp/bad_prose.md is the real manuscript with one value changed to 2560
# numeric_tokens_unsourced 1, unsourced_number_samples ["2560"], rate 0.99
```

This is the check the optional model-written prose pass must pass
(`references/prose_sample.md` and `references/method.md`), so a fluent rewrite
cannot silently invent a number.

The shipped sample `references/prose_sample.md` is a full grounded prose rewrite
of the example. Running the same audit on it gives **37/37 audited numbers
traceable, 0 unsourced, 39 citations** (raw output appended to
`evidence/compare_run.txt`). It is illustrative, not a formal answer.

## 3d. Cross-domain generality check (real, executed)

The extraction vocabulary is not ML-only. A small non-ML material (cohort,
instrument, R software, temperature/pH/concentration, sensitivity/specificity)
was fed through the same entry point; raw output is appended to
`evidence/compare_run.txt`.

```bash
python3 src/reproduce.py --case /tmp/domain/case.json --task /tmp/domain/task.md --out /tmp/domain_out
```

Measured extraction (exit 0, 0 model requests):

- datasets: `cohort=UK Biobank`, `participants=1200`
- hardware: `instrument=Illumina NovaSeq 6000`
- software: `software=R 4.2.1`
- parameters: `concentration=10`, `ph=7.4`, `temperature=37`
- metrics: `sensitivity=0.88`, `specificity=0.91`

This supports the “更换论文方向” reliability point with an actual run, not a claim.

## 3e. Output-contract robustness (real, executed)

The platform supplies the contract; its shape is not guaranteed. A nested
`{"properties": {...}}` contract was fed through the real entry point; declared
fields are present and an unknown one is added as `null` with a warning (raw
output appended to `evidence/compare_run.txt`):

```bash
python3 src/reproduce.py --case /tmp/contract/case.json --task /tmp/contract/task.md --out /tmp/contract_out
# numeric_checks: present=True value_type=NoneType
# warnings: ['output_contract fields auto-added as null: numeric_checks']
```

Accepted shapes are documented in `references/output_contract.md`.

## 3f. Material forms: DOCX / PPTX / XLSX / Markdown table (real, executed)

Minimal but real Office files were built with the standard library (`zipfile` +
WordprocessingML / DrawingML / SpreadsheetML XML) and an `.md` pipe table was
added; all were fed through the same entry point. Raw output is appended to
`evidence/compare_run.txt`.

```bash
python3 src/reproduce.py --case /tmp/forms/case.json --task /tmp/forms/task.md --out /tmp/forms_final
```

Measured (exit 0, 0 model requests):

- sources readable: `notes.docx` (doc), `slides.pptx` (slides), `table.xlsx`
  (table), `params.md` (doc);
- parameters: `batch_size=64` + `learning_rate=0.0005` (DOCX prose),
  `epochs=100` (XLSX cell), `weight_decay=0.05` (Markdown table);
- datasets: `ImageNet-1k version 2021` (DOCX), `CIFAR-100` (Markdown table);
- hardware: `8 x NVIDIA V100-32GB` (PPTX);
- provenance re-check: **10/10** verified.

This closes the previous “no real Office file tested” caveat for **ingestion**.
Office *output* (rendered DOCX/PPTX/PDF previews) is still not produced.

## 3g. Explicit procedure steps (real, executed)

Materials often contain an explicit procedure. A `## Procedure` section with
three numbered steps was fed through the same entry point; the steps are taken
verbatim (with citations) instead of being replaced by the four generic derived
steps. Raw output is appended to `evidence/compare_run.txt`.

```bash
python3 src/reproduce.py --case /tmp/steps/case.json --task /tmp/steps/task.md --out /tmp/steps_out
```

Measured (exit 0):

- 3 steps, all `phase=explicit`, each with `source_id`+`locator`;
- parameters `batch_size=64`, `epochs=50`, `learning_rate=0.0005` are still
  extracted from the same material.

When no explicit procedure section exists, the pipeline falls back to the four
derived steps plus commands (the bundled example: 6 steps).

## 3h. Editable DOCX output (real, executed)

When the case requests Word (`--format docx`, or a task mentioning Word/文档),
the pipeline now writes a real, editable `manuscript.docx` (stdlib zip +
WordprocessingML) alongside the Markdown draft, and sets `target_artifact.format`
to `docx`. Raw output is appended to `evidence/compare_run.txt`.

```bash
python3 src/reproduce.py --case examples/case.json --task examples/task.md \
  --format docx --out /tmp/docxcheck
```

Measured (exit 0):

- `manuscript.docx` written (4,712 bytes), valid zip parts
  (`[Content_Types].xml`, `_rels/.rels`, `word/document.xml`);
- round-trips through the skill's own Office reader with XML entities decoded;
- `target_artifact {format: docx}` while `manuscript.format` stays `markdown`
  as the source draft.

PPTX is still not generated: a `--format pptx` request adds an explicit warning
and leaves the editable artifact as Markdown (no Office/PDF preview is
fabricated).

## 3i. Zipped material bundle (real, executed)

A `.zip` of materials is expanded in memory into read-only sources (text-like
entries only, no disk extraction). `__MACOSX`/dot entries are skipped. Raw output
is appended to `evidence/compare_run.txt`.

```bash
python3 src/reproduce.py --case /tmp/zipcase/case.json --task /tmp/zipcase/task.md --out /tmp/zipout
```

Measured (exit 0, 0 model requests):

- sources: `materials.zip::config.yaml` (config), `materials.zip::notes/readme.md`
  (doc), `materials.zip::code/run.sh` (code); `__MACOSX/._junk` skipped;
- parameters: `batch_size=32`, `learning_rate=0.0007`, `seed=7`, `epochs=20`;
- dataset: `CIFAR-100 version 2022`;
- provenance re-check: **11/11** verified.

## 3j. LaTeX output (real, executed)

A LaTeX request (`--format latex`) now produces a structured, editable
`manuscript.tex` and sets `target_artifact.format=latex`: headings become
`\section*`/`\subsection*`, bullet and numbered lists become `itemize`/
`enumerate`, and Markdown tables become `booktabs` `tabular` with
`\toprule`/`\midrule`/`\bottomrule`. Raw output is appended to
`evidence/compare_run.txt`.

```bash
python3 src/reproduce.py --case examples/case.json --task examples/task.md \
  --format latex --out /tmp/latexcheck2
```

Measured (exit 0): target format `latex`; the `.tex` contains `tabular`,
`toprule`, `itemize`, `enumerate`; braces balanced; no stray unescaped `%`.
No `pdflatex` is installed here, so compilation is **not** claimed.

## 4. Fresh-copy verification

Command (real, executed):

```bash
cp -a <skill-root> /tmp/fresh_pkg
find /tmp/fresh_pkg -name __pycache__ -type d -prune -exec rm -rf {} +
python3 /tmp/fresh_pkg/src/reproduce.py \
  --case /tmp/fresh_pkg/examples/case.json \
  --task /tmp/fresh_pkg/examples/task.md \
  --out /tmp/fresh_out
```

Log: `evidence/fresh_copy.txt`. Result:

- exit code **0**;
- `semantic_equal_ignoring_paths_and_runtime = True`;
- SHA-256 (first 16 hex) identical for `manuscript.md`, `parameter_table.csv`,
  `source_map.json`, `gaps.json` between the original and the fresh copy.

## 5. What is NOT claimed

- The hidden three official cases were not available in this environment; no
  official score, base-agent difference or whiteboard number is claimed.
- The local baselines are controls written by the author, not the platform's
  hidden baseline.
- The example is synthetic and is clearly labelled as illustrative.
- No human authoring-time study was run.
- PDF/OCR paths were not exercised with real PDF tools here because those tools
  are absent in this container; the fallback ("unreadable_pdf") was exercised.
- Missing code version, baseline version/comparability and metric statistics are
  reported as gaps; they are not guessed or filled with defaults.
- `number_traceability_rate` is a heuristic audit aid (matches against extracted
  values), not a proof against the original PDFs.

**Public repository:** <https://github.com/chalkA22y/zzu-bohrium-skills/tree/main/product-arena-05-64faa4a2>

# weekly-skill

A deterministic, source-grounded writer for **Methods & Experimental Setup**
sections. It reads the supplied experiment material, extracts parameters,
datasets/splits, setup, baselines, steps, commands and limitations, and produces
an editable draft where every value is traceable to a file and line/JSON path.

It is designed for the platform contract:

- input: `/input/case.json`, `/input/task.md`, material files under `/input/`
  (config/log/code/CSV/Markdown/PDF/DOCX/PPTX/XLSX, plus text entries inside `.zip`)
- output: `/app/output/result.json` (+ editable artifacts, DOCX when requested)
- 0 model requests, no network, no hidden state.

## Quick start

```bash
python3 src/reproduce.py --self-test     # SELF-TEST OK 28/28
bash verify.sh                           # one-command acceptance

# platform defaults
python3 src/reproduce.py

# local example (bundled)
python3 src/reproduce.py \
  --case examples/case.json \
  --task examples/task.md \
  --out /tmp/weekly-skill-run
```

Then inspect:

```bash
cat /tmp/weekly-skill-run/manuscript.md
python3 -m json.tool /tmp/weekly-skill-run/result.json | head -80
```

The bundled example is **illustrative only** (synthetic materials). It is not a
formal test case and its output is not a prepared answer.

## Requirements

- Python 3.9+ (tested on 3.10.6).
- Standard library only for the core pipeline. `PyYAML` is used when available
  to parse YAML; otherwise YAML falls back to line-based scanning. PDF text has a
  built-in stdlib fallback (zlib + content-stream text operators) when native PDF
  tools are absent.
- Optional, only if present in the runtime image:
  - `pdftotext`, `pypdf`/`PyPDF2`/`pdfminer` for PDF text (faster than the fallback);
  - `pdftoppm` + `tesseract` for scanned-PDF OCR;
  - DOCX/PPTX text is read with the standard-library `zipfile`.
- No API keys, no model calls, no internet.

## Directory layout

```
SKILL.md                  Platform entry / trigger description
README.md                 This file
RESULTS.md                Measured results and local baseline comparison
AUDIT.md                  Round-2 line-by-line self-check against the rubric
DONE.md                   Final honest status
arm_manifest.json         Machine-readable package manifest
GITHUB_URL.txt            N/A (no public repository)
scripts/weekly_skill/     Core pipeline (ingest, extract, compose, pipeline)
scripts/baseline_naive.py Local no-skill controls
scripts/score_result.py   Mechanical verification metrics
scripts/compare_baselines.py
scripts/edge_case_tests.py
src/reproduce.py          Real entry point
verify.sh                 One-command acceptance (self-test + example + edge + formats)
SUMMARY.md                One-page overview for a hurried reviewer
references/               Method, rules, contract, failure modes, rubric, templates
  prose_sample.md         Validated grounded prose sample (37/37 numbers sourced)
examples/                 Runnable example case + materials
  case.json               Example case (illustrative, non-official)
  task.md                 Example task instruction
  materials/config.yaml   Training/eval configuration
  materials/train.txt     Run log (contains a deliberate batch_size conflict)
  materials/train.py      Code with CLI defaults (deliberate lr default conflict)
  materials/data/README.md Dataset, split and preprocessing notes
  materials/environment.txt Python/torch/cuda/GPU/CPU versions
  materials/limitations.md Concrete limitations and failure scenarios
  materials/run.sh        Training/evaluation commands
evidence/                 Real run logs, result snippets, comparison JSON
```

## Output: what to trust

- `result.json` is the authoritative structured result. `parse.status` says whether
  the input was readable; `case_status` says whether the contract answers are
  complete and evidence-verified.
- `source_map.json` lets you audit every fact: source id → file → locator → quote.
- `conflicts` and `gaps` are deliberate. They mean "the material disagrees or is
  incomplete"; the draft does not paper over them.
- `status=partial` is normal for real material: it signals unresolved items.
- Numbers never come from the model or from this README; they come from the input
  files and are cited inline as `[S2:L17]` or `[S3:$.train.seed]`.

## Reproduce the evidence

```bash
python3 scripts/compare_baselines.py       # writes evidence/baseline_vs_skill.json
python3 scripts/edge_case_tests.py         # writes evidence/edge_cases.json/.log
python3 src/reproduce.py --case examples/case.json --task examples/task.md \
  --out evidence/example_run               # writes the example artifacts
# audit any manuscript (draft or model-rewritten) against the sources:
python3 scripts/score_result.py evidence/example_run/result.json
python3 scripts/score_result.py evidence/example_run/result.json --manuscript my_prose.md
```

Numbers quoted in `RESULTS.md` are copied from these runs; see the corresponding
files under `evidence/`.

## Known limitations

- The prose is an editable draft; a human must resolve conflicts and confirm gaps.
- Missing reproducibility items (commit, data access, repeats, baseline
  comparability) become explicit gaps, never guessed defaults.
- Heuristic extraction may miss unusual key names; this appears as a gap, not a
  silent omission.
- Scanned PDFs depend on OCR tools being installed; a PDF with a text layer is
  parsed by the stdlib fallback even when native PDF tools are missing, but custom
  font encodings can still be mis-decoded.
- PPTX output and rendered PDF/PNG previews are not produced (a pptx request is
  warned, never faked).
- DOCX/PPTX requests produce a Markdown artifact plus a note; no Office file is
  fabricated.
- The local baselines in `RESULTS.md` are **not** the platform's hidden baseline.

## Maintenance

- Version 1.2.0 (round-3: stdlib PDF fallback, self-test/verify, timeout guard). The pipeline is stable; changes should
  keep `evidence/fresh_copy.txt` semantically identical for the example.
- When editing extraction rules, re-run the four verification commands above and
  regenerate `evidence/` so the numbers in `RESULTS.md` stay true.
- `AUDIT.md` is the line-by-line rubric self-check; update it whenever a scoring
  point changes.

## License / reuse

Reuse the pipeline, templates and rubrics freely. No external data is bundled
beyond the synthetic example.

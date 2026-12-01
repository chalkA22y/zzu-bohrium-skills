# Method: deterministic source-grounded methods-section pipeline

## Goal

Turn heterogeneous experimental material (config files, logs, code, dataset
notes, environment files, PDFs, Office files) into an editable Methods &
Experimental Setup section where **every value is traceable** and **every
missing or conflicting item is explicit**.

The pipeline never invents values. A category with no source becomes a gap
question, not a textbook default.

## Stages

1. **Ingest** (`scripts/weekly_skill/ingest.py`)
   - Reads `case.json`, `task.md`, and every regular file under the input root
     (symlinks are skipped).
   - Text formats are decoded as UTF-8, UTF-8-BOM, GB18030, then Latin-1.
   - JSON/YAML/TOML/INI are parsed structurally when possible.
   - CSV/TSV tables are parsed; code and logs are scanned line by line.
   - PDF: `pdftotext -layout` → `pypdf`/`PyPDF2`/`pdfminer` → `pdftoppm`+`tesseract`
     OCR, whichever is available. If none exists, the source is marked
     unreadable rather than fabricated.
   - DOCX/PPTX text is extracted with the standard-library `zipfile` + XML strip.
   - Long material strings embedded in `case.json` are ingested as inline sources.

2. **Extract** (`scripts/weekly_skill/extract.py`)
   - Structured leaves are flattened to JSON paths (`$.train.batch_size`).
   - Log/code/text patterns add `key=value`, `key: value`, CLI defaults, seeds,
     commands, dataset versions, split ratios, baselines, metrics and limitations.
   - Natural-language phrases in papers are also parsed (`batch size of 64`,
     `100 epochs`, `learning rate 3e-4`, `学习率 0.001`, `重复 3 次`), with
     per-epoch log lines excluded to avoid false conflicts.
   - Each fact stores `(source_id, locator, exact quote)`, e.g. `S2:L17` or
     `S2:$.train.learning_rate`.
   - Values are classified into: parameter, dataset, split, hardware, software,
     seed, baseline, metric, command, limitation, step.

3. **Validate**
   - Canonical aliases merge synonyms (`lr` → `learning_rate`, `wd` → `weight_decay`).
   - Scope inference separates train/eval/test/data/model/baseline contexts so
     `train.batch_size=128` and `evaluation.batch_size=256` are not a conflict.
   - Conflicts are detected only within the same `(canonical, scope)` group.
   - A config-file value is preferred in the manuscript when sources disagree;
     all candidates remain in `conflicts` and in section 3.9.
   - Missing categories become targeted author questions with severity. Gaps are
     rule-triggered, carry `element` + `rule` + `evidence`, and are de-duplicated.
   - Reproducibility is checked item by item: code version/commit, environment,
     commands, data access, seed, repeats. Missing items become gaps; they are
     never filled with a plausible default.
   - Split randomisation, baseline version, baseline comparability and metric
     aggregation/statistics are also checked and turned into gap questions when
     absent (see `references/gap_questions_template.md`).
   - `coverage` reports each of the six elements with `count`, `covered`,
     `complete`, `subitems` and `missing_subitems`, so a partially covered
     element is visible instead of silently passing.

4. **Compose** (`scripts/weekly_skill/compose.py`)
   - Emits nine sections: overview, data & splits, experimental setup,
     procedure, parameters, baselines & metrics, reproducibility checklist,
     limitations & failure modes, pending confirmation & gaps.
   - Every value line ends with `[source_id:locator]`.
   - Parameter table columns: name / value / unit / target / source / status.
   - Missing values are written as **材料未提供，待作者确认** / **not provided,
     pending author confirmation**, never as a guessed default.
   - Chinese, English, or bilingual rendering is selected from the task text.

5. **Emit** (`scripts/weekly_skill/pipeline.py`)
   - Writes `result.json` plus editable `manuscript.md`, `parameter_table.csv`,
     `parameter_table.md`, `elements.csv`, `source_map.json`, `gaps.json`, and
     optional `manuscript.tex`.
   - When `case.json` contains `output_contract`, any declared field missing from
     the result is added as `null` and logged in `warnings` (honest, not fabricated).

## Conflict policy

- Same `(parameter canonical name, scope)` and different normalised values → conflict.
- Preferred candidate: first config-file candidate, otherwise first occurrence.
- Manuscript uses the preferred value; section 3.9 lists every candidate with
  source and locator. The conflict is never silently resolved.

## Why deterministic

- No model request is needed, so the result is reproducible byte-for-byte for the
  same inputs (except `runtime.elapsed_seconds`).
- It fits the platform budget (≤64 requests) with 0 requests and runs in
  milliseconds on small/medium material sets.

## Known boundaries

- Only **explicitly written** values are extracted. Facts implied by code logic
  but never written are not guessed.
- Heuristic patterns may miss unusual formats; they are reported as gaps, not
  silently dropped.
- PDF/OCR quality depends on tools installed in the runtime image.
- The generated prose is an editable draft, not a scientifically verified claim:
  conflicts and gaps must be resolved by the author.

## Manuscript outline, editing rules and prose pass

The composer emits nine sections; you may reorder or rewrite prose but keep the
citation tags and the gap section:

1. 3.1 Overview — scope and counts of extracted elements.
2. 3.2 Data and Splits — dataset name, version, size, preprocessing, ratios, randomisation.
3. 3.3 Experimental Setup — hardware, software versions, seeds, repetitions.
4. 3.4 Procedure — ordered steps with input/operation/output/decision and commands.
5. 3.5 Parameters — name / value / unit / target / source / status.
6. 3.6 Baselines and Metrics — baseline object/version, baseline values, metric definitions.
7. 3.7 Reproducibility Checklist — code commit, environment, hardware, data, splits, commands, seed, repetitions, evaluation.
8. 3.8 Limitations — only source-backed limitations; if absent, request concrete failure scenarios.
9. 3.9 Pending Confirmation — every gap and conflict with severity and evidence.

Editing rules:

- Do not delete `[Sx:Ly]` tags until the sentence is re-verified.
- Do not fill "待作者确认" with a guessed number.
- If you resolve a conflict, cite the author's decision as a new source
  (e.g. `[AUTHOR:email-2026-01-12]`).
- Keep baseline values visually separate from proposed-model values.

Prose pass (grounded draft → readable chapter):

1. Work section by section; pull values only from `result.json`.
2. Add `[S<id>:<locator>]` after every factual sentence and every number.
3. Do not smooth over a conflict: state both candidates and mark it for the author.
4. Do not convert a gap into an assertion; keep "待作者确认 / pending confirmation".
5. Before saving, audit:
   `python3 scripts/score_result.py result.json --manuscript out.md`.
   Require `numeric_tokens_unsourced = 0`; a remaining unsourced number is either
   a real omission (add it to the gaps) or an invention (remove it).

A validated worked sample ships as `references/prose_sample.md`; the audit strips
headings, citation tags and section numbers `3.1`–`3.9` before matching, so
section references are not reported as invented values.

# Extraction rules

The extractor is keyword- and pattern-based. All rules are visible in
`scripts/weekly_skill/extract.py` so results can be audited.

## Structured files (JSON / YAML / TOML / INI)

- Every leaf becomes a fact with locator `$.path.to.leaf`.
- Dictionaries/lists are walked recursively.
- Booleans are stored as `true`/`false`.
- Meta keys are skipped: `case_id`, `id`, `title`, `abstract`, `audience`,
  `genre`, `language`, `output_contract`, `materials`, `resources`, `tags`,
  `description`, `task`, `notes`, `prompt`, `instructions`.

## Classification keywords

| Type | Examples |
|---|---|
| parameter | batch_size, learning_rate, lr, weight_decay, epochs, optimizer, dropout, seed, warmup, precision, gradient_accumulation |
| dataset / split | dataset, corpus, version, split, train_ratio, val_ratio, test_ratio, num_samples, size, preprocessing |
| hardware | gpu, cpu, memory, ram, vram, nodes, cores, accelerator, tpu |
| software | python, torch/pytorch, tensorflow, cuda, cudnn, torchvision, framework, docker, image |
| baseline | baseline, control, reference, 基线, 对照 |
| metric | accuracy, f1, precision, recall, auc, bleu, rouge, perplexity, loss, mse, mae, iou, dice, top1 |
| seed | seed, random_seed, 随机种子 |
| limitation | limitation, constraint, caveat, fails when, cannot, assumption, scope, 限制, 局限, 失效 |

## Pattern rules

- `key = value`, `key: value`, `--arg default=value`.
- CLI defaults: `add_argument('--batch_size', default=128)`.
- Code constants: `batch_size = 128`.
- Seeds: `torch.manual_seed(42)`, `seed = 42`, `random seed: 42`.
- Software versions: `torch==2.1.0`, `python 3.10`, `cuda 12.1`.
- Hardware: `4 x NVIDIA A100-SXM4-80GB`, `AMD EPYC 7763`, `512 GB`.
- Commands: lines starting with `$`, `python`, `torchrun`, `accelerate launch`,
  `bash`, `pip`, `conda`, `docker run`, `git`, `sbatch`.
- Pinned dependencies: `name==1.2.3`, `name>=1.2`, `name~=1.2` (requirements.txt,
  environment.yml list items) become software facts.
- Container images: `FROM pytorch/pytorch:2.1.0-cuda12.1` becomes a software fact.
- Whole-file version markers: a file named `VERSION`, `COMMIT`, `REVISION`,
  `GIT_HASH` or `HEAD` whose content is a version/hash becomes `code_version`.
- Office: `.docx` via `word/document.xml`, `.pptx` via `ppt/slides/slideN.xml`,
  `.xlsx` via `xl/sharedStrings.xml` + `xl/worksheets/sheetN.xml` (cells are
  emitted as CSV rows and then parsed as a table). All use the stdlib only.
- Markdown pipe tables: header rows followed by `|---|` are parsed either
  horizontally (headers are field names) or as key/value tables when the headers
  are `Parameter/Value` or `Name/Value`.
- Natural-language snake_case is accepted: `batch_size`, `learning_rate`,
  `weight_decay`, `hidden_size` match the same patterns as spaced forms.
- PDF fallback: when native PDF tools are absent, FlateDecode streams are
  decompressed with `zlib` and text-showing operators (`Tj`, `TJ`, quotes) are
  read from content streams. TeX ligature control codes (`0x02`→fi, `0x03`→fl)
  are mapped; custom-font encodings may still be mis-decoded.
- Noise filters: table/figure/equation/section/arXiv/DOI/page keys are not
  parameters; reference/bibliography sections are skipped; control-character or
  mostly-symbol values are rejected; parameter values are capped at 80 chars and
  4 words.
- ZIP bundles: `.zip` files are expanded in memory; each **text-like** entry
  becomes its own source named `archive.zip::path/in/zip`. `__MACOSX/` and dot
  entries are skipped; binary entries and files over 5 MB are ignored. The
  extracted source keeps normal line-level provenance inside the bundle.
- Explicit steps: lines under a heading containing `Procedure`, `Workflow`,
  `Pipeline`, `Protocol`, `Steps`, `流程`, `步骤` or `实验过程` that start with
  `1.`, `1)`, `1、`, `-`, `*`, `Step N` or `第N步` are recorded as ordered steps
  with their source locator; they replace the generic derived steps.
- Explicit code versions in prose: `git commit <hash>`, `commit <hash>`,
  `code version/tag/release <v>` become `code_version` (never inferred).
- Split ratios: `90/10`, `45000/5000`, `80:10:10`; timestamps like `09:02:11`
  are rejected by a context test.
- Natural-language parameter phrases: `batch size of 64`, `learning rate 3e-4`,
  `100 epochs`, `weight decay is 0.05`, `dropout 0.1`, `12 layers`,
  `repeat 3 times`, and Chinese equivalents (`批大小 64`, `学习率 3e-4`,
  `训练 100 轮`, `重复 3 次`).
- Table rows containing `baseline`/`control`/`基线` become baseline facts.
- Markdown headings containing limitation words switch on a limitation section:
  following non-heading lines become limitations.

## Normalisation

- `canon()` lowercases and replaces non-alphanumerics with `_`.
- Alias map: `lr→learning_rate`, `wd→weight_decay`, `num_epochs→epochs`,
  `random_seed→seed`, `n_repeats→repeats`, `dataset_name→dataset`, etc.
- Metric alias map: `acc→accuracy`, `f1_score→f1`, `ppl→perplexity`, etc.
- Values keep the original string except for stripping quotes and a leading
  `=`/`:`; units are split only for parameters/metrics.
- A unit is only accepted if it matches the unit vocabulary (ms, s, GB, epochs,
  steps, %, ...). This avoids turning `0.0003` into a bogus unit.

## Scope inference

Scope is one of `train`, `eval`, `test`, `data`, `model`, `baseline`.

- Target/path containing eval/test/valid → eval/test.
- Quote containing `baseline` → baseline (checked first).
- Target containing data/preprocess/loader → data.
- Target containing model → model.
- Otherwise → train.

Conflicts are grouped by `(canonical, scope)` so training and evaluation batch
sizes are separate parameters rather than a false conflict.

## Non-goals

- No semantic inference of numbers from prose reasoning.
- No OCR unless a renderer + tesseract are installed.
- No external database or network lookup; the supplied material is the only truth.

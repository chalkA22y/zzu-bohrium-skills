# Output schema and field dictionary

`result.json` is the contract output. Its top-level keys are stable across runs.
With `--markdown`, `notes.md` is an optional human-readable rendering of the same
result (paper card with anchors, answers, outline, knowledge points, figures,
verification). It adds no new claims.

## Status values

| Value | Meaning |
|---|---|
| `success` | Text extracted, sections detected, at least 3 evidence items and both `methods` and `findings` non-empty. |
| `partial` | Text extracted but some core fields are empty or too few evidence items. |
| `unable` | No usable text (missing file, scanned/encrypted/corrupt PDF) or no structure. Always carries a reason. |

A `partial`/`unable` result is never padded with invented content.

## paper_card fields

| Field | What the extractor looks for | Preferred sections |
|---|---|---|
| `research_question` | "we investigate/examine/aim/hypothesize", "this study aims", a trailing `?` | abstract, introduction |
| `data` | data/dataset, sample, participants, cohort, `N =`, corpus, trials | methods, abstract |
| `methods` | "we used/applied/measured/analyzed", model/regression/assay, protocol | methods, abstract |
| `findings` | "we found/observed/show", "results indicate", p-values, % change | results, abstract |
| `conclusions` | "we conclude", "these findings suggest", implications | conclusions, discussion |
| `limitations` | "limitation", "we did not", "future work", "small sample", bias/confound | limitations, discussion |
| `preconditions` | "depends on", "only if/provided that", "in this setting", "bundled", "cannot be generalized"; Chinese 前提/依赖/推广 | methods, discussion, limitations, conclusions |

`preconditions` is an auxiliary field that satisfies the rubric's
"methods (including the conditions that make the conclusion hold)" point: it
records the scope assumptions the authors say the result depends on, separately
from generic limitations. It carries the same `text`/`confidence`/`evidence_id`/
`anchor` shape as the six core fields.

Each item:

```json
{"text": "...", "confidence": "high|medium|low", "evidence_id": "E001",
 "anchor": {"section": "...", "page": 1, "paragraph": 2,
            "block_id": "B0007", "quote": "verbatim source sentence"}}
```

`confidence` is a heuristic score bucket, not a calibrated probability.
`evidence_id` points into the top-level `evidence` list.

## Evidence / anchor format

| Key | Definition |
|---|---|
| `block_id` | Index into `extraction.json` `blocks`. |
| `page` | 1-based page number where the block starts. |
| `section` / `section_id` | Detected original heading title and its id. |
| `paragraph` | Block ordinal within the section. |
| `quote` | Verbatim substring of the block text (whitespace-normalized). |
| `char_start` / `char_end` | Offsets into the concatenated normalized global text. |

`scripts/validate.py` reloads `extraction.json` and asserts each quote is a real
substring of its block and its page text.

## outline items

```json
{"section_id": "S08", "title": "3.2.1 Scaled Dot-Product Attention",
 "canonical": "scaled dot-product attention", "number": "3.2.1",
 "level": 3, "parent_id": "S07",
 "start_page": 4, "end_page": 4, "paragraphs": 1,
 "summary": "extractive 1-2 sentence summary",
 "summary_anchors": [ ...anchors... ]}
```

Titles are the paper's own headings (numbers and markdown marks stripped).
`canonical` is a normalized type used for field-section priors. `number`,
`level` and `parent_id` preserve the paper's own hierarchy and section-to-section
relationship (e.g. `3` → `3.2` → `3.2.1`), instead of flattening everything.

## figures_tables

Captions that start a block (`Figure 1: ...`, `Table 2: ...`, `图1 ...`,
`表2 ...`) are captured as first-class anchored notes:

```json
{"kind": "table", "label": "Table 2", "caption": "Table 2: The Transformer achieves ...",
 "anchor": { ...same anchor shape... }}
```

Their anchors are also appended to the top-level `evidence` list with
`field = "figure_caption"` or `"table_caption"`, so they are checked by
`validate.py` like every other anchor. Used only for caption text, not for
parsing table cells or figure pixels.

## answers (when the task asks questions)

If `case.json` or `task.md` contains explicit questions (lines ending in `?`/`？`
or starting with question words, or imperatives like "Summarize ..."), each is
answered by the best-matching card item and carries its evidence:

```json
{"question": "What are the limitations?",
 "answer": "This study has several limitations.",
 "field": "limitations", "confidence": "high", "evidence_id": "E014",
 "anchor": {"section": "5 Limitations", "page": 1, "paragraph": 1,
            "block_id": "B0008", "quote": "This study has several limitations."}}
```

Answers are **extractive** (verbatim card text), never generated. A question
with no supporting card item is not guessed: it is listed under
`uncertainty.kind=question_unanswered`. When there is no explicit question the
`answers` list is empty.

## verification policy

Top-level `verification` states what is machine-checkable and what a human must
confirm:

- `machine_verifiable`: verbatim quote, page/section/paragraph/char agreement,
  outline titles matching detected headings.
- `human_required`: whether a sentence truly answers its field, whether a
  precondition/limitation is interpreted correctly, whether a caption belongs to
  its number.
- `by_field`: per-field `{"anchor": "machine-verifiable",
  "semantic_relevance": "requires human confirmation"}`.

## knowledge_points

Abbreviations `Term (ABC)` and recurring capitalized technical terms from body
sections only (not references/acknowledgements/front matter), each with a
defining sentence and an anchor. Deduplicated after normalising case, leading
articles and plurals ("The Transformer" == "Transformer").

## uncertainty kinds

`low_text`, `encrypted`, `unsupported_format`, `field_not_reported`,
`partial_fields`, `approximate_page_map`, `missing_figures_tables`,
`formula_not_parsed`, `runtime`, `semantic_rejected`,
`semantic_no_extraction`, `output_contract_unmapped`, `semantic_merge_failed`.

`unsupported_format` lists document/image files (`.doc`, `.rtf`, `.pptx`,
`.png`, ...) that are recognised but cannot be parsed; if nothing else is
readable the result is `unable` with those filenames instead of a vague
"no input". Task/metadata files (`case.json`, `task.md`, `README.md`,
`semantic.json`, ...) are never treated as the paper.

`encrypted` is emitted when a PDF carries an `/Encrypt` dictionary and no text
could be decoded; the result is `unable` and asks for a decrypted/text copy.
`missing_figures_tables` lists figure/table numbers referenced in text but with
no captured caption (image object or extraction loss). `formula_not_parsed`
reports equation references, since formula content is not parsed.

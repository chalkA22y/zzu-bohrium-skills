# Limits, failure modes and handling

## Honest limits

- The **deterministic scaffold** is rule-based. It has high recall for explicit
  relation cues ("increased", "associated with", "caused", "is 35.1",
  "includes") and lower recall for implicit claims and nominalised relations.
- The **Agent decomposition pass** (`agent_prep.py` → Agent → `agent_validate.py`
  → `reproduce.py --overrides`) supplies semantic splitting and higher-precision
  claims. It is budgeted at ≤40 decomposition requests and ≤64 total model
  requests. If it is not run, the deterministic claims are still exported, but
  granularity is coarser. If the budget runs out, submit with `mode: "augment"`
  so recall is not lost.
- Subject and object are surface spans, not resolved entities. Coreference
  ("it", "they", "this") is not resolved; such clauses are marked indirect.
- Tables and figures are excluded from automatic claims. A claim whose only
  support is a table cell or figure is intentionally not emitted.
- Multi-column PDFs can interleave text. Section detection is therefore
  heuristic; offsets and quotes remain exact even when a section label is wrong.
- Author extraction is heuristic unless the PDF carries `/Author`. Always check
  `provenance.authors` before citing them.
- OCR is **detected, not performed**. A scanned PDF returns `ocr_required` and a
  partial/failed status.

## Failure matrix

| Input condition | Behaviour | Where recorded |
|-|-|-|
| Missing case.json | Warn, continue; status depends on material | `run.warnings`, `status` |
| Missing task.md | Extract claims anyway; questions empty | `task.questions_detected = 0` |
| Missing material file | `status: failed`, reason, no crash | `status_detail`, `uncertainties` |
| Empty text / no text layer | `status: partial` or `failed`, `ocr_required` uncertainty | `uncertainties`, `document.extraction` |
| Corrupt PDF | Falls through extractors, `status: failed`, no crash | `status_detail` |
| No relation-cued sentence | `status: partial`, empty assertions, takeover hint | `status_detail`, `uncertainties` |
| Claim quote not found | Claim dropped (auto) or rejected (override) | `override_report` |
| Evidence conflict / missing support | Not silently rewritten; flagged `QC_POLARITY_REVIEW` / `QC_EVIDENCE_CONFLICT`; unsupported quotes rejected | `quality_report`, `override_report` |
| Evidence only in a figure/table | Not emitted automatically; Agent claim citing a figure/table flagged `QC_EVIDENCE_FIGURE_TABLE` | `quality_report` |
| Missing metadata field | Value stays `null`, listed in `provenance.not_reported`; never guessed | `provenance` |
| Compound / overlong Agent claim | `agent_validate.py` marks `needs_repair`; claim still gated on export | `agent_validate.json`, `quality_report` |
| `replace` with a rejected override | Degrades to `augment`, keeps deterministic claims and records `degraded_reason` | `override_report.requested_mode` / `effective_mode` |
| Repeated run on same source | Same quotes/offsets; identical text hash and assertion ids | `document.text_sha256`, `assertions[].id` |

## Human takeover

`status_detail.human_takeover` names the next step for partial/failed runs. In
practice: inspect `document.extraction`, open the source PDF, and supply a
`claims_override.json` whose quotes are copied verbatim from the source. The
override gate re-verifies each quote and records rejected items.

# Field dictionary (result schema v1.0.0)

`result.json` is UTF-8 JSON. All character offsets are 0-based, end-exclusive
indices into `document.text` (the normalized canonical text). Page numbers are
1-based. `null` means "not found / not applicable"; it is never replaced by a
guess.

## Top level

| Field | Type | Meaning |
|-|-|-|
| `schema_version` | string | Schema version, currently `1.0.0`. |
| `result_type` | string | `nanopublication_bundle`. |
| `case_id` | string | Identifier taken from case.json (`case_id`, `caseId`, `id`, `task_id`, `name`) or the source file stem. |
| `status` | string | `success`, `partial`, `failed`, or (via override) `success` with an `override_report`. |
| `status_detail.code` | string | Same as `status`. |
| `status_detail.reason` | string | Human-readable reason for the status. |
| `status_detail.human_takeover` | string | What a human should inspect if the result is partial/failed. |
| `generated_at` | string | UTC timestamp of the actual run (ISO 8601). |
| `task` | object | Detected task size, question count and requested topics. |
| `provenance` | object | Source metadata; see below. |
| `sources` | array | One entry per source file. |
| `document` | object | Page count, canonical text, page ranges, extraction diagnostics. |
| `assertions` | array | The atomic claims; see below. |
| `question_answers` | array | Extractive question candidates with evidence. |
| `topic_extractions` | array | Optional topic-specific evidence lists. |
| `quality_report` | object | Rule-level diagnostics and counts. |
| `uncertainties` | array | Explicit not-reported / OCR / review items. |
| `metrics` | object | Counts and ratios computed from this result. |
| `change_records` | array | What the pipeline did, including override decisions. |
| `method` | object | Pipeline and vocabulary versions. |
| `override_report` | object | Only present when an override file was supplied. |
| `parse` | object | `parse.status` (`ok`/`partial`/`failed`) answers whether the input was readable; `pdf_engine` and page count are included. |
| `case_status` | string | Contract completion: `complete` / `incomplete` / `blocked` / `failed`. Starts `incomplete`; only all required fields passing evidence checks may be `complete`. |
| `missing_information` | array | Required fields that could not be produced: `{field, reason, detail}` with `object_not_present` / `not_reported_in_source` / `parse_failed`. |
| `document_structure` | object | Title, authors, abstract, section tree, figure/table captions, equation numbers, references and header/footer lines, each with page numbers. |
| `verification` | array | The checks actually run, each `{check, status: pass|fail, detail}`. |
| `output_contract_resolution` | array | How each contract `field` was resolved: `{field, required, found, source, description}`; unknown fields stay unmapped and become missing. |
| `agent_workflow` | object | Machine-readable phase state: `phase1_scaffold`, `phase2_agent_decomposition`, `required`, and when Phase 2 is pending, `next_command` + `budget_total_model_requests` (64). Present in every run. |

## `provenance`

| Field | Type | Meaning |
|-|-|-|
| `case_id` | string | Case identifier. |
| `source_file` | string | Basename of the actual material used. |
| `source_kind` | string | `pdf`, `text`, or `inline_text`. |
| `source_sha256` | string/null | SHA-256 of the source bytes. |
| `version` | string/null | `sha256:<first 12 hex chars>`; used for dedup/versioning. |
| `title` | string/null | From embedded PDF metadata or the first-page title block. |
| `authors` | array | Heuristic extraction from metadata or first page; may be empty. |
| `year` | integer/null | From metadata dates or the first two pages. |
| `doi` | string/null | DOI found on the first page only (avoids figure/reference DOIs). |
| `arxiv_id` | string/null | arXiv identifier if present. |
| `venue` | string/null | Venue string if found. |
| `not_reported` | array | Provenance fields that could not be found; left null. |

## `document`

| Field | Type | Meaning |
|-|-|-|
| `page_count` / `sections` | int / array | Pages and detected section labels. |
| `text` | string | Normalized canonical text; the coordinate system for all offsets. |
| `text_sha256` | string | SHA-256 of `text`; re-checked by `verify.py`. |
| `pages` | array | `{number, start, end}` 1-based page ranges into `text`. |
| `paragraph_index` | array | `{id, page, section, start, end}` for every paragraph. |
| `sentence_index` | array | `{id, paragraph_id, page, section, start, end}` for every sentence; used by `agent_prep.py` to build batches without re-parsing. |
| `extraction` | array | Per-file extractor, text-layer and OCR diagnostics. |

## `assertions[]`

| Field | Type | Meaning |
|-|-|-|
| `id` | string | `NP-0001` for pipeline claims, `NP-OV-0001` for verified overrides. |
| `nanopublication_id` | string | `urn:nanopub:sha256:<hash>` over relation, subject, object, quote, source hash, page. |
| `assertion.text` | string | The atomic claim text. For deterministic claims it equals the evidence quote; for Agent claims it is the normalized atomic statement whose `evidence.quote` is the verbatim supporting span. |
| `assertion.subject.label` | string/null | Extracted subject surface form. |
| `assertion.subject.entity_id` | string/null | Optional identifier supplied by case.json `entities`. |
| `assertion.relation.id` | string | Stable id from `references/relations.json`. |
| `assertion.relation.label` | string | Human label. |
| `assertion.relation.category` | string | `effect`, `causal`, `association`, `comparison`, `mechanism`, `measurement`, etc. |
| `assertion.relation.direction` | string | `positive`, `negative`, `none`, `forward`, `bidirectional`. |
| `assertion.relation.vocabulary` | string | `nanopub-relations/1.0.0`. |
| `assertion.object.label` | string/null | Extracted object surface form. |
| `assertion.qualifiers` | object | `measurements`, `conditions`, `organisms` when present. |
| `assertion.polarity` | string | `positive` or `negative` (negation detected on a positive relation). |
| `assertion.claim_type` | string | `direct` or `indirect` evidence. |
| `assertion.attributed_to_study` | bool | Sentence explicitly attributes the finding to the study. |
| `evidence.quote` | string | Verbatim minimal supporting span. |
| `evidence.char_start` / `char_end` | integer | Offsets of `quote` in `document.text`. |
| `evidence.page` | integer | 1-based page containing the span. |
| `evidence.section` | string | Detected section label. |
| `evidence.paragraph_id` | string | Paragraph id (`P0001`). |
| `evidence.sentence_id` | string | Sentence id (`S0001`). |
| `evidence.sentence_quote` | string | Full containing sentence (context). |
| `evidence.evidence_type` | string | `direct` or `indirect`. |
| `evidence.minimal_sufficient` | bool | Quote <= 320 chars and has subject and object. |
| `evidence.support_rationale` | string | Why the span is considered supporting. |
| `confidence.score` | number | 0.20-0.95 heuristic score. **Not a calibrated probability.** |
| `confidence.basis` | string | The exact additive factors used to reach the score. |
| `source` | object | Title, authors, year, DOI, version, SHA-256. |
| `provenance_chain` | array | Source -> version -> page -> section -> paragraph -> sentence -> chars. |
| `quality_flags` | array | Diagnostics attached to this claim. |
| `merged_from` | array | Ids of duplicate claims merged into this one. |

## `question_answers[]`

| Field | Meaning |
|-|-|
| `question_id` | `Q01`, `Q02`, ... |
| `question` | The question string extracted from task.md/case.json. |
| `status` | `extractive_candidate` or `not_answerable_from_material`. |
| `answer` | Best extractive sentence (not a generated answer). |
| `evidence_candidates` | Up to 3 ranked sentences with page, section, offsets, overlap score and `supporting_assertion_ids`. |
| `supporting_assertion_ids` | Assertion ids whose evidence sentence or char span overlaps the answer candidate; ties an answer to the same machine-readable claims. |
| `has_assertion_support` | True when at least one assertion supports the answer. |
| `answer_type` | Always `extractive`. |
| `confidence` | Ranked overlap score, 0-0.99. |
| `rationale` | Explicit statement that this is extractive and requires reading the span. |

## `quality_report`

`diagnostics[]` entries have `claim_id`, `rule_id`, `severity` (`info`,
`warning`, `error`) and `message`. `flag_counts` aggregates by rule id. Rules
never delete a claim silently; they annotate it.

## `claims_override.json` (Agent input)

| Field | Required | Meaning |
|-|-|-|
| `mode` | no | `augment` (default) adds verified Agent claims to deterministic claims; `replace` uses only verified Agent claims. |
| `claims[].claim` | yes | Atomic statement text, one subject/relation/object. |
| `claims[].quote` | yes | Verbatim substring of `document.text`; the gate rejects anything else. |
| `claims[].relation` | no | Controlled id from `references/relations.json`; resolved from a cue if absent. |
| `claims[].subject` / `object` | no | Surface labels; inferred from the claim/quote if absent. |
| `claims[].qualifiers` | no | Conditions, organisms, measurements to keep with the claim. |
| `claims[].evidence_type` | no | `direct` (default) or `indirect`. |

## `override_report`

Present when an override file is supplied: `mode` (effective), `requested_mode`,
`effective_mode`, `degraded_reason`, `submitted`, `accepted`, `kept`,
`duplicates_skipped`, `rejected`, `rejected_items` (each with a reason), and
`pipeline_assertions_replaced` for `replace` mode. If `replace` is requested but
any item is rejected, the effective mode degrades to `augment` and
`degraded_reason` explains why; the deterministic claims are never silently
discarded. Rejected items are never turned into assertions.

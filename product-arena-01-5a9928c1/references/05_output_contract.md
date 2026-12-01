# Output contract and status semantics

## Writing

`pipeline.run()` writes `/app/output/result.json` (path configurable) always
with `case_id` and `status`. If the case provides an `output_contract`
(`{"fields": [...]}` or a list), every listed field is guaranteed to exist; a
field the pipeline does not produce is set to `null` and a note is appended to
`uncertainty`. Side artifacts `bilingual.md` and (scaffold mode)
`translation_worksheet.md` are written next to the JSON.

## status

| status | when |
|-|-|
| `success` | translations present, no missing segment |
| `partial` | translations present but at least one source segment has none |
| `needs_translation` | scaffold mode: source extracted but no translations supplied |
| `unable` | no readable text (missing file / scanned PDF / empty text) |

`partial` is reached when translations are present but at least one source
segment has none (e.g. a batch was not translated). Verifier findings that do
not reduce completeness (term/number/relation issues) are kept in
`verification.manual_review[]` with a count; a non-zero count is the signal that
a human must still fix something even when every segment is present.

## Top-level fields

```
case_id, status, task, language_pair,
source { files[], page_count, segment_count, char_count },
glossary { locked{}, candidates[], used_user_glossary },
paragraphs [ { id, page, kind, source, source_masked, translation,
               translation_masked, untranslated,
               evidence{page,char_start,char_end,kind,sentence_spans[],
                        translation_basis[]} } ],
questions [ { id, question, answer, answered,
              evidence{paragraphs[],pages[],matches[]} } ],
traceability { paragraphs, traceable_paragraphs, coverage_rate, definition },
efficiency { deterministic_model_requests, locked_term_occurrences,
             protected_tokens, segments, batches, manual_review_items, note },
protected_tokens { Txxxx: {original, segment} },
verification { completeness{...,kind_coverage{}}, tokens, numbers, citations,
               terminology, relations, untranslated_marked[],
               manual_review[], manual_review_count,
               overall_pass_rate },
uncertainty [], warnings [], sources [],
run { pipeline, version, started_at, mode, batches }
```

`kind` is one of `title | heading | paragraph | caption | table_header |
table_row | equation | reference`. `verification.completeness.kind_coverage`
gives `{translated,total}` per kind, which is how the "结果完整性" elements
(full paragraphs, captions/table headers, formulas and numbering, citation
markers, glossary entries) are shown to be produced rather than merely
mentions.

`traceability.coverage_rate` = share of paragraphs carrying page + char span +
sentence spans + translation basis; it is the measurable form of the
"可核验" requirement. `efficiency` records what the deterministic layer does for
free: 0 model requests, plus the counts of locked-term occurrences and protected
tokens the agent never has to re-enter by hand. `case.glossary` may be a path, an
inline object, or an inline list of `{"source","target"}` objects; the last two
are coerced without touching the filesystem.

## Batch mode

`--batches DIR` writes `batch_NN.md` (prompt with locked glossary, previous
context and masked segments), `batch_NN.todo.json` (answer template) and
`batches_index.json`. `--translations-dir DIR` merges the answers written back —
`batch_NN.translations.json` (canonical), `batch_NN.json`, or a single
`translations.json` — and assembles; untouched `.todo.json` templates and
`batches_index.json` are ignored. This is the mandatory translation path;
`run.mode` is `scaffold` before it and `assemble` after.

## 未译标注规则 (untranslated marking)

A segment is marked `untranslated: true` when its translation is empty, still
contains a `⟦Txxxx⟧` sentinel, or carries `[UNTRANSLATED]` / `[未译]`. Each such
segment is also listed in `verification.untranslated_marked[]` and gets a
`manual_review` entry with reason `untranslated_marked`, so a partially
translated paper is explicitly labelled rather than silently passed off as
complete. The rule is deterministic and auditable.

## Optional Q&A ("回答问题，也给出依据")

If the case supplies `questions` / `qas`, `result.questions[]` carries each
question, the agent's `answer` (from `--answers` or `answers.json` in the batch
dir), an `answered` flag, and `evidence` retrieved deterministically from the
source by lexical overlap (`paragraphs`, `pages`, scored `matches`). Unanswered
questions and questions with no matching paragraph are added to `uncertainty`.
`questions_worksheet.md` lists the candidate paragraphs so the agent can answer
from evidence rather than guess. `answers.json` may be `{Qid: answer}`,
`{"answers":[{"id":..,"answer":..}]}` or a top-level list of such objects.

## Honesty rules baked into the code

* No translation text is ever synthesised by the pipeline; if none is supplied
  the field stays `null` and `status` becomes `needs_translation`.
* `sources` records the real backend used for each file and any error.
* Nothing is inferred from a domain label; only the actual file text is used.

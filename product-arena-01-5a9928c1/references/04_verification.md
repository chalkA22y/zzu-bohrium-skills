# Verification metrics and manual-review list

Implemented in `scripts/verify.py`.

All metrics are deterministic recomputations over `source` and `translation`;
none of them depends on the model's self-reported confidence.

| metric | definition | field |
|-|-|-|
| completeness | translated segments / source segments | `completeness.completeness_rate` |
| per-kind coverage | translated/total for each `kind` (title, heading, paragraph, caption, table_header, table_row, equation, reference) | `completeness.kind_coverage` |
| terminology | source-term checks that use an accepted target (see `02_glossary.md`) | `terminology.consistency_rate` |
| numbers | per-paragraph multiset overlap of numeric tokens, summed (a number moved to another paragraph does not count as kept) | `numbers.preservation_rate`, `numbers.per_paragraph_missing` |
| citations | per-paragraph multiset overlap of citation markers, summed | `citations.preservation_rate`, `citations.per_paragraph_missing` |
| relations | negation / hedging / causal / concessive paragraphs that keep a matching cue | `relations.preservation_rate` |
| tokens | protected sentinels kept verbatim | `tokens.preservation_rate` |
| overall | mean of available completeness / numbers / citations rates | `overall_pass_rate` |

## Relation cues

* negation (EN): not, no, never, without, unable, fail(ed), cannot, nor,
  neither, none, lack, insignificant, no significant.
* negation (ZH): 不, 无, 未, 没有, 非, 缺乏, 并未, 无法, 不能, 未见, 不显著…
* hedging (EN): may, might, could, suggest(s/ing), possibly, likely, appear,
  seem, potential, perhaps, approximately, ~, tend, presumably, probably.
* hedging (ZH): 可能, 或许, 也许, 提示, 表明, 似乎, 潜在, 约, 大概, 大约,
  倾向于, 推测.
* causal (EN): because, therefore, thus, hence, due to, as a result,
  consequently, so that, since. (ZH): 因为/因此/所以/由于/从而/因而/导致…
* concessive (EN): although, though, however, despite, whereas, nevertheless,
  nonetheless, even though, in contrast, on the other hand.
  (ZH): 虽然/尽管/然而/但是/不过/即使/反之/相比之下…

If a source paragraph has a cue but its translation has none, the paragraph is
flagged (`negation_dropped`, `hedge_dropped`, `causal_dropped`,
`concession_dropped`). Chinese words that contain 不 but are not negation
(不同, 不断, 不仅, 不过, …) are stripped before the negation check, so a
"however" is not mistaken for a preserved negation.

## Traceability of each paragraph (可核验)

Every `paragraphs[]` entry carries:

* `evidence.page` — source page;
* `evidence.char_start` / `char_end` — character span in the normalised source;
* `evidence.sentence_spans[]` — deterministic sentence offsets **inside** the
  segment, so a claim can point to a specific sentence, not just a paragraph;
* `evidence.translation_basis[]` — why the translation can be trusted: which
  locked terms apply (`glossary: term -> target`), which protected tokens occur
  (`token: T0007=[1]`), and the paragraph/page/char alignment.

`bilingual.md` repeats the page, char span, sentence count and basis under each
paragraph, so a human reviewer can jump back to the exact source location.

## manual_review

A flat list of concrete items a human must confirm:

* `missing_translation` — segment has no translation;
* `stray_id` — a translation key does not match any source segment (possible hallucination);
* `untranslated_marked` — segment kept `[UNTRANSLATED]`/`[未译]` or a sentinel
  that could not be restored (also listed in `verification.untranslated_marked`);
* `sentinel_changed` — a protected token was dropped or invented;
* `term_inconsistent` — a locked term used a different target;
* `negation_dropped` / `hedge_dropped` / `causal_dropped` / `concession_dropped` — relation cue lost;
* `number_missing` — a numeric token disappeared from a specific paragraph (id included);
* `citation_missing` — a citation marker disappeared from a specific paragraph.

`manual_review_count` is a single, honest "how much still needs a human" number.

## Known limits

* Negation/hedging detection is cue-based; ironic or implicit negation can be
  missed. It is a *screen*, not a proof — flagged items must be read.
* Number comparison ignores formatting normalisation beyond commas / unicode
  minus. `1,000` and `1000` compare equal by design.

# Glossary: format, locking, consistency metric

Implemented in `scripts/glossary.py`.

## Accepted formats

Any of the following (auto-detected):

```jsonc
// JSON object
{"glucose uptake": "葡萄糖摄取", "in vitro": "体外"}
// JSON list of objects
[{"source": "protein", "target": "蛋白质"}, {"en": "receptor", "zh": "受体"}]
```

```
# TSV / CSV / " | " / "=>" separated, # comments allowed
protein	蛋白质
in vitro	体外
```

Multiple accepted targets for one source are allowed with `|`, `/`, `;`, `；`:
`transporter = 转运蛋白 | 转运体`.

The case may also pass the glossary inline as `case.glossary`: either an object
(`{"protein": "蛋白质"}`) or a list of `{"source": "...", "target": "..."}`
objects. Both are coerced directly; only a plain string is treated as a file
path, so a list can never trigger a filesystem call.

## Candidate extraction (when no glossary is supplied)

`extract_candidates` proposes terms that occur at least twice:

* a built-in seed lexicon of frequent scientific words (see `SEED_TERMS`),
* capitalised multi-word phrases,
* all-caps acronyms (with common false positives filtered).

Candidates are **proposals only** — the skill never invents a translation. A
human (or the model) confirms a target, then it becomes part of the locked
glossary.

## Locking

`lock_terms` attaches to every entry:

* `target` — the canonical translation,
* `occurrences` — count in the source (case-insensitive, whole-token match),
* `paragraphs` — the stable ids where it appears,
* `kinds` — the kinds of segment where it appears (`title`, `heading`,
  `paragraph`, `caption`, `table_header`, `table_row`, `equation`, `reference`).

`kinds` makes the "term stays the same in title, abstract, body, figure caption
and conclusion" requirement auditable: a term appearing in a `caption` is checked
in that caption too, not only in body paragraphs.

## Consistency metric

`consistency_report(glossary, source_segments, translations)`:

For every paragraph that contains a source term, the paragraph's translation
must contain at least one accepted target string. The metric is

```
consistency_rate = consistent_checks / total_checks
```

and every failing paragraph is listed under `terminology.violations[term]`.
This is exactly what turns "I asked the model to be consistent" into a measured
number; it is recomputed on every run, so it cannot be faked by prose.

## Note on `transport` vs `transporter`

Whole-token matching means `transport` is **not** considered present inside
`transporter`, so term rules do not bleed across different words.

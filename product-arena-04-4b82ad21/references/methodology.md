# Methodology

## 1. Fact segmentation and provenance

Each material is split into sentences. Every usable sentence becomes a fact with:
`fact_id`, text, `material_id`, and a human-readable location such as
`background.txt : sentence 3`. Explicit `facts` / `claims` in `case.json` are
also accepted and keep their own `location` field.

Manuscript sentences are assembled from these facts or from reference metadata.
Each one receives a `claim_id` and a provenance row
(`claim_id`, text, source, citation ids, citation basis, confidence). Connective
sentences only describe supplied content and carry their own provenance row.

The background opens with a **problem-focus sentence** that restates a supplied
or derived gap statement (or a reference `problem` field), so it points to a
concrete unsolved problem instead of a generic “recently attracted attention”
opening. It is labelled as framing, not an empirical claim, and cites the gap's
evidence references when present.

## 2. Citation binding

Binding happens in this order:

1. **Explicit markers in the reused source sentence** — numeric `[1]`, `[1-3]`,
   `(Smith et al., 2020)`, or narrative `Smith et al. (2020)`.
2. **Explicit structured citation fields** — `citations`, `refs`, `references`,
   `sources` on a supplied fact.
3. **Conservative lexical fallback** — token overlap between the fact and a
   reference's title + abstract + notes + tags, requiring a similarity of at
   least 0.26 and keeping at most three close matches.

Narrative citations (`Author et al. (Year) report ...`) are kept in the reused
sentence so the grammar stays intact, instead of being stripped and re-appended.
Unresolved markers become `citation_coverage.orphan_citations`; an unbound
background sentence becomes an `uncited_background_claim` uncertainty item.

## 3. Related-work grouping and comparison

A reference route is chosen from, in order: an explicit method/route field, the
first tag, a canonical keyword route, or a title keyword. Each choice records a
`route_basis`, and each group exposes a `basis` field (for example “explicit
method/route field” or “canonical method-route lexicon fallback”) so the reader
can audit *why* works were grouped. If nearly every work would be its own
singleton, the pipeline falls back to broad canonical routes (deep learning,
statistical model, optimisation, theory, empirical benchmark, simulation,
experimental, survey) so that comparison is still possible.

Comparison sentences use `[n]` labels in numeric styles and author-year labels in
APA/Harvard-like styles, so in-text citations match the reference list.

Within each route the draft compares works on four dimensions:
**problem setting**, **method route**, **data/evaluation**, and **stated
limitation**. Every work after the first is compared with a peer (consecutive
pairs), not only the first two, and each comparison sentence records the supplied
field it came from. Field values come only from supplied metadata. Missing values
are reported as `not supplied` in the comparison table, never invented. A route
with a single work says so explicitly and points to the comparison table instead
of pretending a cross-work comparison exists.

A “common limitation” sentence is emitted only when two or more works in the
route actually share a similar limitation; it cites only those works.

## 4. Research gap derivation

Gaps are taken from:

1. explicit gaps supplied in `case.json`;
2. limitation sentences in a reference's `limitations` field, abstract, or notes
   (sentences containing markers such as “limited”, “only”, “cannot”, “lack”,
   “however”, “remains”, “不足”, “局限”, “缺乏”, “尚未”, “无法”).

Near-duplicate limitation statements are merged. Each gap records its basis,
evidence reference ids, source locations, confidence, and any linked
contribution. If no evidence exists, the pipeline emits a low-confidence
placeholder and a human-confirmation item; it does not fabricate a gap.

## 5. Contribution alignment

Contributions come from explicit `contributions`/`novelty` fields, or from
contribution-like sentences in the materials (flagged for author confirmation).
Each contribution is matched against supplied figures, tables, result-like
sentences, and method-like sentences (e.g. “we propose / we train / our
method”), so method contributions align to the described method too. A match requires an explicit figure/table label in the text or a
lexical similarity of at least 0.28. Unmatched contributions are kept but marked
“author confirmation is required” and listed in `human_confirmation`.

## 6. Assembly

Sections are emitted in order: background, related work, research gap,
contributions. Numeric citations are assigned in order of first manuscript use;
author-year labels are used for APA/Harvard-like styles. The Markdown draft also
contains a reference list built only from supplied metadata; the internal
comparison matrix is written to a separate `comparison_matrix.md` artifact so the
draft stays submission-ready. LaTeX is generated with a `thebibliography` block.

**Background selection.** Supplied explicit facts are chosen first (they are the
authoritative claims), then high-scoring material sentences fill the remaining
slots. This keeps key explicit claims such as calibration/robustness in the
background while staying within length limits.

**Author-judgment marking.** Interpretive sentences (problem framing, route
synthesis, gap→contribution link) end with a visible `(author synthesis)` marker
and are collected under `result.authorial_synthesis`, so a reader can tell them
apart from sourced claims that carry a citation/provenance row.

**Format compliance.** `result.format_compliance` reports word/character counts,
per-section counts, the requested `max_words` (from `constraints`) and
`within_word_limit`. If the draft exceeds the limit the run is marked `partial`
and an `over_word_limit` anomaly is recorded; the text is never truncated
silently. Unknown citation styles fall back to numeric labels and are recorded as
an anomaly.

**Reference-metadata checks.** `result.reference_quality` runs deterministic,
offline checks on supplied metadata (DOI format, duplicate DOI, duplicate
title/year, year numeric and in 1900–2100, core-field presence). Issues are
listed and also written to `anomalies`; when any issue exists the run status is
downgraded to `partial`. No network check is performed, so this flags suspicious
metadata rather than certifying it.

**Coverage summary.** `citation_coverage` also reports `year_span`, `routes`,
`representative_works` (most recent work per route) and
`metadata_complete_count`, so "key works / recent progress" coverage can be
checked without re-reading every reference.

## 7. Fair comparison and gain measurement

`scripts/metrics.py` is a single pure function that scores any `result.json`.
`scripts/compare.py` runs the skill on a case and scores the baseline with the
**same** function. Two comparable modes:

- `--baseline-json <file>` scores the platform's own base-Agent `result.json`
  with identical metrics — this is the true fair comparison for the usage-gain
  item and can be run on any case, including hidden ones;
- without it, `scripts/baseline.py` provides a naive-concatenation proxy so the
  *structural* delta can be reproduced offline by anyone.

Metric definitions are listed in `references/quality_metrics.md`. Efficiency is
measured as elapsed seconds, peak child RSS, and the number of model requests
(the pipeline makes zero), all from real runs stored under `evidence/`.

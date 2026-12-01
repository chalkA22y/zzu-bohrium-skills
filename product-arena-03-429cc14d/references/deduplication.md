# Explainable reference deduplication

## Pairwise rules (ordered, strongest first)
For every pair of records, the decision and its evidence are recorded in
`deduplication.decisions`:

1. `same_doi` — both DOIs present and equal → merge.
2. `different_doi_but_same_work_version` — different DOIs but title similarity
   ≥ 0.95 and at least one shared author surname (preprint vs published, journal
   vs conference version) → merge.
3. `identical_title_and_author` — identical normalized title + shared author → merge.
4. `high_title_similarity_with_shared_author` — title similarity ≥ 0.92 and shared
   author → merge.
5. `near_identical_title` — title similarity ≥ 0.97 → merge.
6. `same_author_year_and_similar_title` — same author + same year + title
   similarity ≥ 0.80 → merge.
7. `chinese_english_title_pair` — one record's `title_zh` equals the other's
   title → merge.
8. `protected_distinct_work` — same author + same year but title similarity
   below 0.80 → **do not merge** (prevents collapsing a review and a research
   article by the same author in the same year). This also fires when both
   records have different DOIs: a different DOI plus a distinct title is treated
   as a different work, and the decision records
   `reason = "different DOI + same author/year but distinct title: kept separate"`.
   The demo's `alphafold2021` (research article) and `jumper_review_2021`
   (same author, same year, different title/DOI) are kept apart this way.

Anything else is `distinct` / `different_doi` and is kept separate.

Title similarity is `difflib.SequenceMatcher` on normalized titles (lowercase,
full-width folded, punctuation and brackets removed). Author similarity is the
intersection of normalized family names. The full evidence (both DOIs, title
similarity, author overlap, same-year flag, ids) is stored for audit.

## Canonical record and field merge
Within a merged group the record with the highest completeness score wins the
identity (title/year/DOI/journal/volume/issue/pages/abstract/publisher/url/author
count/type). Empty fields are then filled from the other members via
`merge_fields`. The group entry records `members`, `member_indices`, `criteria`,
the kept key fields, **`filled_fields`** (which field came from which member, e.g.
`{"url": ["alphafold_preprint"]}`), and per-member `source_format` provenance.
The report also summarizes `fields_filled_count`, `fields_filled_kinds`,
`key_fields_present/total` (DOI/volume/issue/pages) and `key_fields_lost` (0 means
no key field present on any member was dropped by the merge).

`alias` (original id → canonical id) and `index_alias` (original 0-based index →
canonical id) are returned so existing in-text citations and numeric markers are
remapped to the surviving record. This is why two duplicate numbers collapse to
one number after renumbering.

## What this does NOT do
- No external authority file or fuzzy DOI-prefix matching is used.
- Translated titles are only linked when a `title_zh` (or Chinese title) field is
  explicitly present; otherwise the Chinese/English pair may remain separate and
  the decision log will show `distinct`.
- Merging is conservative; uncertain pairs are kept separate and visible rather
  than silently combined.

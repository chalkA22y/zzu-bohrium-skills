# Citation insertion, localization and linked renumbering

## Marker forms understood in the input manuscript
- Placeholders: `[@key]`, `{{cite:key}}`, `{cite:key}`, `[CITE:key]`, `\cite{key}`,
  `<ref key="key" />`. Multiple keys separated by `;` or `,`.
- Numeric: `[1]`, `[1,3]`, `[1-3]` (also full-width commas / en-dashes). If the
  manuscript carries its own numbered reference list, `_manuscript_ref_index`
  first matches each list entry to a canonical record by DOI or title substring,
  so `[n]` resolves against the manuscript's list order. When there is no usable
  list (or an entry cannot be matched) it falls back to input reference index
  `n-1`. Either way the index is remapped to the canonical record after
  deduplication, so two old numbers that were duplicates collapse to one. The
  chosen mapping is recorded in `result.json.manuscript_ref_map`.
- Author-year: `(Smith, 2020)`, `(Smith & Doe, 2021)`; resolved only when the
  surname and year uniquely identify one record.
- Explicit claim requests in `case.json`: a `claims` list of
  `{sentence/text, source | sources | source_ids}`. `sources` may be a list, so one
  sentence can be given several sources and renders as `[1,2]` (一句多引). A claim
  whose normalized text is embedded in the manuscript sentence still matches.

## Where citations are inserted
The manuscript is split into lines and each line into sentences (CJK `。！？` and
Latin `.?!`, with common abbreviation guards). Headings and existing reference-list
lines are never auto-cited. A citation is inserted **inside the specific sentence
that carries the claim**, immediately before the sentence terminator — not at the
paragraph end and not in a figure/table caption. In-place existing markers keep
their position and are re-rendered.

## Claim detection and source matching
A sentence is a claim if it contains claim verbs (表明/显示/发现/证明/提出/指出/
report/show/suggest/…), statistics (`42%`, `p<0.05`, `r=…`), or is substantive
(≥12 chars) — substantive but non-claim sentences are only auto-cited when the
match is strong, and are not flagged when no match exists.

Match score for sentence `s` and record `e`:

```
score = 0.55*overlap + 0.20*jaccard + 0.15*title_seq_ratio
      + 0.35 if the normalized title is a substring of the sentence
      + 0.20 if an author surname is mentioned
      + 0.05 if the record year appears in the sentence
      + min(0.30, 0.10 * number_of_keyword_hits)
```

`overlap = |A∩B| / min(|A|,|B|)`, tokens are Latin words + CJK chars/bigrams, and a
small bilingual glossary (蛋白质↔protein, 深度学习↔deep learning, 注意力↔attention,
…) adds cross-language equivalents. Auto-insert requires `score ≥ 0.26` plus at
least 2 shared terms, a title-in-sentence hit, an author mention, or a higher bar
for generic claims. Records that already look fabricated (invalid DOI, no authors
and no year) are excluded from auto-matching so a junk entry cannot be attached to
a real claim; an explicit author placeholder can still point at them and then gets
flagged.

## Numbering algorithm
1. Collect every citation occurrence in document order.
2. Assign numbers by **first appearance** (numeric style); duplicate records that
   were merged share one number.
3. Annotate the printed reference list in the same order. Records never cited are
   appended and marked `cited: false` / listed in `uncited_reference_ids`.
4. Replace every marker, so in-text numbers and the list cannot drift apart.
5. APA/author-year instead sort the list by first author surname then year and
   print `(Author, Year)` markers.

`numbering_continuous` and `dangling_citation_count` in `verification.consistency`
are computed from the produced output, not assumed.

## Cross-references (figures, tables, equations, sections, appendices) — `scripts/xrefs.py`
Two families are handled:

- **LaTeX macros.** `\label{key}` defines a target; `\ref`, `\eqref`, `\autoref`,
  `\cref` reference it. The kind is taken from the key prefix (`fig:`→figure,
  `tab:`→table, `eq:`→equation, `sec:`→section, `app:`→appendix) or, if absent,
  from the surrounding `\begin{figure|table|equation|...}` environment. Numbers
  are assigned by definition order per kind (a figure/table/equation counter).
  `\ref`→`1`, `\eqref`→`(1)`, `\autoref`→`图1`/`Figure 1`/`Eq. 1` depending on
  the manuscript language. `\label` lines are preserved so the manuscript stays
  editable.
- **Plain text (Markdown/Word).** Caption lines `图1 …`, `表1 …`, `公式(1) …`,
  `Figure 1 …`, `Table 1 …` are definitions; in-text `如图1所示`/`表2`/`公式(3)`/
  `Figure 2`/`Eq. (3)`/`附录A` are references. Because the numbers already exist,
  each reference is checked against a matching definition of the same kind; a
  referenced number with no caption is reported as dangling.

### Multi-pass convergence
LaTeX resolution is iterated to a fixed point, mimicking a real multi-pass
compile: each pass collects labels into an `aux` table and renders references
from the **previous** pass's table, so a forward reference (use before definition)
resolves on a later pass. `cross_references.passes` and
`cross_references.converged` are reported honestly; a truly undefined label leaves
the macro visible, is listed in `cross_references.undefined_labels`, raises an
`unresolved_cross_reference` flag and makes `status` `partial`.

### Style consistency
`check_marker_style` inspects numeric citation markers and verifies they use one
style: inline `[1]`, superscript `^[1]` / `<sup>[1]</sup>` / `[1]^`, and
half-width `[1]` vs full-width `［1］`. Mixing inline and superscript (or
half/full width) yields `citation_marker_style_consistent = false` and an
`inconsistent_citation_style` flag.

Captions, label lines and headings are never treated as claim sentences, so a
citation is not pushed into a figure/table caption. However, an **existing**
`[n]`/placeholder inside a caption is still parsed and renumbered together with
the body, so caption markers cannot drift from the reference list after dedup or
reordering; label-only lines stay verbatim.

## Evidence per citation
Each record in `result.json.citations` carries: paragraph, sentence index, the
sentence text, source ids, final numbers, inserted marker, origin
(`existing_placeholder` / `existing_numeric` / `existing_author_year` /
`auto_match` / `explicit_claim`), a confidence, the match basis (overlap,
jaccard, title ratio, keyword hits, shared terms, author/year flags) and an
`evidence_location` string such as `paragraph 3, sentence 1`. Every change is
mirrored in `change_records` with before/after where applicable.

## Rebuilding the reference section
When a reference heading is found, everything from it up to the next Markdown
heading is treated as the old list and replaced; anything after that heading
(e.g. an appendix placed after the references) is preserved verbatim and
re-appended. Reference headings may carry a numeric prefix, a parenthetical
English gloss or a trailing colon (`参考文献（References）`, `References:`,
`8 参考文献`).

## Known limits
- Citations are placed at sentence granularity, not clause granularity.
- A sentence with several distinct supported sub-claims gets one citation group;
  split it manually if the sources differ.
- Cross-language matching depends on titles/keywords/abstracts; without a
  bilingual keyword or glossary term it can miss (and then reports
  `needs_source_unmatched`).
- Numeric markers are matched against the manuscript's own reference list when
  present, otherwise against the input reference order. A manuscript list entry
  that matches no bibliography record falls back to input order, so unusual
  numbering schemes may still need placeholders.
- Cross-reference numbering is by definition order (LaTeX) or by the number
  printed in the caption (plain text). Custom counter resets / `\setcounter`
  are not interpreted; such cases should expose the final caption numbers.
- Only figure/table/equation/section/appendix kinds are modelled; custom
  theorem/algorithm floats with unusual numbering may be reported as plain refs.

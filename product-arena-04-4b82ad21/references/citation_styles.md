# Citation Styles and Coverage

## Style detection

The style string is matched case-insensitively:

- `apa`, `harvard`, `author`, `chicago`, `mla` → author-year labels such as
  `(Okafor et al., 2022)`.
- everything else → numeric labels such as `[3]`, `[1,2]`, `[1-3]`.

The style is echoed in `target.citation_style`. Unknown styles fall back to
numeric and are noted in `input_summary` / result notes.

## Numbering

Numeric labels are assigned by first appearance in the assembled manuscript
(background → related work → gap → contributions), then remaining references in
library order. This keeps the reference list consistent with the draft.

Author-year labels use the first author's surname, `et al.` when multiple
authors are present, and the supplied year (`n.d.` if absent).

## Reference entries

Entries are built only from supplied metadata, in this order: authors, year,
title, venue, DOI. If a reference is a bare string, the string itself is used.
Missing authors/year/title/venue are listed in `citation_coverage.items` under
`metadata_missing`, and in `human_confirmation` as
`incomplete_reference_metadata`.

## Coverage

`citation_coverage` reports:

- `total_references`, `cited_references`, `uncited_references`, `coverage_rate`;
- per-reference `cited`, route, metadata completeness and missing fields;
- `orphan_citations`: markers in source text that did not resolve to any
  reference entry.

Related work deliberately cites every supplied reference, so coverage is normally
1.0. That is coverage of the supplied library, not evidence that the library is
complete for the field.

## No fabrication

The pipeline never adds a reference, DOI, author, year, or venue. If a citation
marker has no matching entry, it is reported instead of guessed. DOI/URL values
are printed but not resolved online.

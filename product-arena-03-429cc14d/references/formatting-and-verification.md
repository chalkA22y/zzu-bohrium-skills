# Format mappings, export and verification

## Normalized field map
BibTeX, RIS, CSL, EndNote `.enw` and CNKI-style plain text keys are mapped to:
`title`, `authors[]`, `year`, `journal`/`booktitle`, `publisher`, `address`,
`volume`, `issue`, `pages`, `doi`, `url`, `abstract`, `keywords`, `type`,
`language`, `source_format`.

Examples: BibTeX `number`→`issue`, RIS `SP/EP`→`pages`, CSL
`container-title`→`journal`, CSL `issued.date-parts`→`year`, `page`→`pages`,
`keyword`→`keywords`. EndNote `%T`→title, `%A`→author, `%J`→journal,
`%D`→year, `%V/%N/%P`→volume/issue/pages, `%R`→DOI, `%K`→keywords,
`%0 Journal Article`→article. DOIs are normalized (strip `https://doi.org/`,
`doi:`).

## Rendering
### GB/T 7714-2015 (numeric)
- Article: `作者. 题名[J]. 刊名, 年, 卷(期): 页. DOI`
- Book: `作者. 书名[M]. 出版地: 出版者, 年.`
- Conference: `作者. 题名[C]//论文集. 出版地: 出版者, 年: 页.`
- Thesis `[D]`, report `[R]`, web `[EB/OL]`, other `[Z]`.
- Authors: Latin surnames uppercased with initials (`SMITH J`), Chinese names as
  written; more than three → `等` / `et al`.
- In-text marker: `[n]`, compressed runs `[1-3,5]`.

### APA 7 (author-year)
- `Author, A. A., & Author, B. B. (Year). Title. Journal, Volume(Issue), pages. https://doi.org/...`
- Authors keep initials with periods; list sorted by first author then year;
  in-text `(Author, Year)`, `(Author & Author, Year)`, `(Author et al., Year)`.

### Footnote / endnote style
When the target is 脚注/footnote, in-text markers are `[^n]` and the list is
written as a note list `[^n]: <formatted reference>` at the end of the document.
The numbering is the same first-appearance order as numeric style. This is an
endnote layout, not per-page footnote typography.

### Exports
`references.bib` (BibTeX), `references.ris.txt` (RIS) and `references.enw.txt` (EndNote
tagged format) are written from the canonical, deduplicated records, preserving
DOI/volume/issue/pages/type.

Known deviations: title case is preserved (not sentence-cased for APA); italics
are not represented in plain Markdown; non-GB/T/APA named styles fall back to the
GB/T layout while echoing the requested style name. EndNote import/export covers
the tagged `.enw` text format, not the binary `.enl` library.

## Verification
Offline (default, deterministic):
- DOI syntax `^10\.\d{4,9}/\S+$`; placeholder-looking DOIs flagged.
- Required fields per type; missing/implausible year; missing title; records with
  no authors, year or publisher flagged as unconfirmable.
- Numbering continuity, dangling numeric citations, unresolved placeholders,
  uncited references, and missing-source flags.
- Claim↔source pairs scored with the same matcher; labelled `matched` (≥0.22),
  `weak` (0.10–0.22) or `unsupported_by_text_overlap` (<0.10). The last label
  means the wording does not lexically echo the source — it is a **review flag,
  not proof** that the citation is wrong. Missing records are labelled
  `missing_reference`.

Optional online (`--online`): Crossref `works/{doi}` lookup, recording HTTP
status, returned title, title similarity, the record year, the Crossref year and
`year_match`. A title similarity below 0.85 or a year mismatch produces
`doi_title_mismatch` / `doi_year_mismatch` in `uncertainty`. `not_found` is
reported verbatim; it does not by itself prove fabrication (e.g. some ACM/DBLP
DOIs are not in Crossref). HTTP 429 (rate limit) is reported as `error`, never as
found; network failure is `unavailable`, never a silent pass. The same run writes
`online_doi.json` so the evidence cannot drift from `result.json`.

All verification output lives in `result.json.verification`:
`references[]`, `claim_pairs[]`, `consistency`, `online_doi[]`, `scope`.

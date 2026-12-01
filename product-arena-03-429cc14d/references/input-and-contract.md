# Input discovery and output contract

## Runtime locations
- Skill mount (platform): `/skills/weekly-skill`
- Case input: `/input/case.json` and `/input/task.md`
- Work dir: `/app/work`
- Required output: `/app/output/result.json`
- Entry: `python3 /skills/weekly-skill/src/reproduce.py --input /input --output /app/output`

`src/reproduce.py` locates `scripts/` via its own `__file__`, so it also runs from
a copied directory. CLI `--input/--output` override the defaults `/input` and
`/app/output`.

## How fields are found (no fixed schema is assumed)
The loader walks the whole `case.json` tree and matches key names
case-insensitively. If a key is absent it falls back to files in the input dir.

| Need | Recognized keys | File fallback |
|-|-|-|
| manuscript | manuscript, manuscript_text, draft, paper, article_text, source_text, input_text, text, content, body, document, full_text, main_text, raw_text | filenames containing manuscript/draft/paper/article (md, txt, tex, html, pdf, docx), then any md/txt |
| bibliography | references, bibliography, reference_list, refs, literature, sources, library, bib, bibtex, ris, citations, reference_entries | filenames containing ref/bib/literature/source with .bib/.ris/.json |
| target style | target_style, citation_style, style, reference_style, citation_format, target_format, format, standard, output_style | also inferred from task.md keywords |
| language | language, lang, manuscript_language, locale | CJK ratio of the manuscript |
| explicit claim→source requests | claims, citation_requests, sentences_to_cite, assertions, evidence_requests, citations_to_insert, cite_requests | — |
| output contract | output_contract, output_schema, result_contract | — |

A string value is treated as a file path when it is short, has no newline, and the
file exists relative to the input dir. Manuscript values may be a string, a dict
(`text`/`content`/`body`/`path`/`file`), a list of paragraphs, or a path. PDF and
DOCX files are extracted with the stdlib fallback in `scripts/docio.py`; scanned
or CID-font PDFs that yield little text are reported, never invented.

## Bibliography formats
- BibTeX (`@type{key, field = {...}}`), brace/paren aware, tolerant of nesting.
- RIS (`TY  -`, `AU  -`, ..., `ER  -`), multi-line continuation.
- EndNote tagged export (`%0 Journal Article`, `%A`, `%T`, `%J`, `%D`, `%R`, ...);
  detected from text or a `.enw` file. Binary `.enl` libraries are not read.
- CSL-JSON / plain JSON lists or `{key: entry}` maps.
- Plain reference lists: `[n] ...` / `n. ...`, detects `[J]/[M]/[C]/[D]/[EB/OL]`
  type markers (CNKI-style), year and DOI; titles are inferred heuristically and
  flagged.

Every entry is normalized to one dict (id, type, authors, title, year, journal,
booktitle, publisher, address, volume, issue, pages, doi, url, abstract, keywords,
language, source_format, warnings). Parse problems become warnings, not crashes.

## Style inference
`gb7714` for GB/T 7714 / 国标 / 顺序编码 / numeric / Vancouver; `apa` for APA;
`author_year` for 著者-出版年 / author-year / Harvard; `footnote` for 脚注/尾注
(renders `[^n]` markers + a `[^n]:` note list); other named styles such as
Chicago/MLA/IEEE/ACS/Nature echo only the matched token (e.g. `ieee`) and are
rendered with the GB/T layout. Default is GB/T for Chinese manuscripts and APA
otherwise.

## result.json contract
Always includes `case_id`, `status` (`ok` / `partial` / `failed`),
`actions_performed`, `summary`, `manuscript` (edited text), `manuscript_path`,
`references` (formatted list), `reference_entries`, `sources`, `citations`,
`fact_source_map`, `numeric_claims`, `deduplication`, `verification`,
`change_records`, `uncertainty`, `metrics`, `outputs`, `evidence`, `main_result`.
If the case supplies `output_contract`, `output_contract.field_status` records
whether each expected field is present (JSON-Schema `properties` / `required`
lists and name-based lists are supported), and missing fields are added as `null`
rather than silently omitted.

## Artifacts written next to result.json
`manuscript.edited.md`, `references.formatted.md`, `references.bib`,
`references.ris.txt`, `references.enw.txt`, `report.md`. All are real files derived from
the same run.

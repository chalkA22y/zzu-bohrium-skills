# Case Schema and Aliases

`case.json` is parsed without a fixed schema. Field names are normalised
(lowercase, non-alphanumerics removed) and matched against alias sets. Top-level
fields are preferred; nested fields are used only when no top-level match exists,
and values under unrelated containers are excluded to avoid collisions.

## Recognised top-level concepts

| Concept | Example keys |
|-|-|
| identity | `case_id`, `caseid`, `id`, `task_id`, `name`, `slug` |
| task | `task`, `instruction(s)`, `prompt`, `objective`, `requirement(s)`, `description`, `brief` |
| language | `language`, `lang`, `locale`, `writing_language` |
| style | `citation_style`, `reference_style`, `style`, `format`, `citation_format` |
| audience | `audience`, `target_audience`, `readers` |
| genre | `genre`, `doc_type`, `section`, `target_section`, `output_type` |
| materials | `materials`, `sources`, `documents`, `papers`, `corpus`, `attachments`, `files`, `full_text`, `manuscript` |
| references | `references`, `bibliography`, `bib`, `works`, `related_work`, `literature`, `refs`, `reference_list` (fallback: `citations`) |
| BibTeX | `bibtex`, `bibtex_text`, `bib_text`, `bibliography_text`, or any `.bib` file/string |
| facts | `facts`, `claims`, `evidence`, `findings`, `results`, `key_points`, `notes` |
| contributions | `contributions`, `novelty`, `highlights`, `key_contributions` |
| gaps | `gaps`, `research_gaps`, `open_problems`, `unresolved`, `challenges` (fallback: top-level `limitations`) |
| figures / tables | `figures`, `figure`, `figs`, `tables`, `table` |
| constraints | `constraints`, `requirements`, `word_limit`, `length`, `max_words` |
| output contract | `output_contract`, `output_fields`, `schema` |

## Material forms

A material may be:

- a raw string (text or a file path);
- an object with `text` / `content` / `body` / `full_text` / `markdown`, and/or
  `path` / `file` / `filename`;
- a list entry inside `materials` / `sources` / etc.

Supported files: `.txt`, `.md`, `.markdown`, `.tex`, `.csv`, `.tsv`, `.json`,
`.yaml`, `.yml`, `.pdf`, `.docx`, `.bib`. Material files placed next to
`case.json` but not listed are also discovered. A `.bib` file is treated as a
reference source, not as paper text.

PDF text extraction tries `pdftotext`, then `pypdf`/`PyPDF2`, then
`pdfminer.six`, then a dependency-free FlateDecode/literal-string parser.

## Reference forms

A reference may be a citation string or an object. Object fields used:
`authors`/`author`, `year`/`date`, `title`, `venue`/`journal`/`conference`,
`doi`, `url`, `abstract`, `notes`, `tags`/`keywords`, `method`/`approach`/`route`,
`problem`/`task`, `data`/`dataset`/`evaluation`, `limitations`/`weaknesses`.
String references are parsed for author/year/title when possible and marked
incomplete if fields are missing. BibTeX entries are parsed for
author/year/title/venue/DOI/abstract/keywords.

## Generic fallback

If no materials are found, a conservative fallback collects long text strings
(>= 200 chars) from the case tree and adds a warning. If no references are found,
it collects flat dicts that contain a title plus an author/year/DOI field. Both
fallbacks are recorded in `material_gaps` / warnings so the author can confirm
that the recovered objects are the intended ones.

## Output contract handling

If `case.json` contains `output_contract`, it is copied verbatim to
`output_contract_echo`. Field names named by the contract (`required`, `fields`,
`properties`, `output_fields`, `outputs`, `keys`, or a field→description mapping)
are added to the result if missing, set to `null`, and listed in
`_unfilled_contract_fields`. Common aliases (`draft`, `sections`, `provenance`,
`sources`, `source_map`, `citations`, `changes`, `uncertainties`, `warnings`)
are already produced by the pipeline.

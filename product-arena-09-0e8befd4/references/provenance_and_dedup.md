# Provenance, versioning and deduplication

## Extracted provenance

| Field | Source of truth | Failure behaviour |
|-|-|-|
| Title | PDF `/Title`, else first-page title block before the first author/affiliation | `null` if no confident title |
| Authors | PDF `/Author`, else first-page person-name heuristic | `[]` if no confident names |
| Year | PDF creation/modification date, else first year on first two pages | `null` |
| DOI | First page only, plus PDF metadata | `null`; figure/reference DOIs are excluded |
| arXiv id | `arXiv:....` anywhere in text | `null` |
| Venue | First pages, known venue patterns | `null` |
| SHA-256 | Full source bytes | `null` only if the file cannot be read |
| Version | `sha256:<first 12 hex>` | `null` if no hash |

`provenance.not_reported` lists every field that is null. A null is never
replaced by a plausible-looking value.

## Deduplication

Claims are deduplicated by the normalized triple

```
relation_id | first 8 subject tokens | first 8 object tokens
```

(lowercase, punctuation removed). The claim with the higher confidence is kept;
merged ids are listed in `merged_from`.

`nanopublication_id` is a SHA-256 over relation id, subject, object, evidence
quote, source SHA-256 and page. It is stable for the same evidence and changes if
the source version or evidence changes, which supports later deduplication across
runs.

## Cross-run identity

A source is identified by its content hash, not by a filename or a case label.
Two uploads of the same PDF produce the same `version`, so assertions can be
joined or diffed across runs. If the PDF changes, the version changes and the
assertion ids change with it.

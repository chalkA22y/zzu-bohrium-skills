# Failure Modes and Graceful Degradation

| Situation | Behaviour | Where to look |
|-|-|-|
| `case.json` missing | writes a `failed` result.json, prints error, **exit 0** | `result.json.error`, `anomalies` |
| `case.json` invalid JSON | writes a `failed` result.json with the parse error, **exit 0** | `result.json.error` |
| unexpected exception | caught, writes a `failed` result.json, **exit 0**, no traceback | `result.json.error`, `anomalies` |
| `task.md` missing | continues if the case carries its own task; otherwise uses materials only | `input_summary.task_md_present` |
| empty text | section placeholders, no content invented; status `partial` | `material_gaps`, `uncertainty` |
| unknown/binary format | records `unsupported binary file type`, keeps going; status `partial`; exit 0 | `anomalies`, `material_gaps` |
| no materials | all four sections are emitted as labelled placeholders; no content invented; status `partial` | `material_gaps`, `uncertainty` |
| no reference library | related work is a labelled placeholder; does not invent citations | `material_gaps`, `citation_coverage` |
| scanned PDF | records “no extractable text”; no OCR; status `partial` | `anomalies`, `material_gaps` |
| unlisted material files | files next to `case.json` are ingested | `input_summary.material_titles` |
| unknown case schema | conservative fallback recovers long text / title+author/year dicts and warns | `material_gaps`, `input_summary` |
| BibTeX supplied | `.bib` files or `bibtex` strings become reference records | `input_summary.references` |
| citation marker with no entry | kept out of formatted citations; recorded as orphan | `citation_coverage.orphan_citations` |
| narrative citation in source | kept in place to preserve grammar; no duplicate citation appended | `provenance` |
| contribution/gap supplied as dict | statement text extracted from `text/statement/description` | `contribution_alignment`, `gap_derivation` |
| incomplete reference metadata | entry still printed from available fields; confirmation listed | `human_confirmation` |
| invalid / duplicate / implausible metadata | flagged in `reference_quality`, written to `anomalies`, status `partial` | `reference_quality`, `anomalies` |
| contribution has no matching evidence | kept but marked “author confirmation required” | `contribution_alignment` |
| no gap evidence | low-confidence placeholder gap, not an invented claim | `gap_derivation` |
| target/source language mismatch | source sentences preserved; mismatch recorded | `anomalies`, `uncertainty` |
| unknown citation style | falls back to numeric and records `unknown_citation_style_fallback` | `target.citation_style`, `anomalies` |
| draft over `max_words` | reports `format_compliance`, adds `over_word_limit`, status `partial`, no truncation | `format_compliance`, `anomalies` |
| output-contract field not produced | added as `null` and listed | `_unfilled_contract_fields` |
| too many singleton method routes | regroups by broad canonical route | `manuscript.sections.related_work.groups` |

CLI checks: `--self-test` prints `SELF-TEST OK 21/21`; `--strict` exits `1` when
case_status != complete or anomalies exist; a `status=partial` placeholder is written before
processing; handled failures print one `error: <code>: <message>` line.

All degradation paths still write a valid `result.json` and **exit 0**; `status`
is `ok`, `partial`, or `failed`, never silently “success”. Missing files, empty
text, scanned PDFs and unknown formats are reported clearly rather than crashing.

# Failure modes and graceful degradation

All behaviours below were executed through `src/reproduce.py`; see
`evidence/edge_cases.json`.

| Input condition | Detection | Behaviour | Status |
|---|---|---|---|
| `case.json` and `task.md` missing | `discover()` warnings | Still writes `result.json`, manuscript contains gap table, exit code 0 | partial |
| Malformed `case.json` | JSON parse exception caught | Adds warning, continues with task/files; exit code 0 | partial |
| Empty material files | no readable material | Full gap list (dataset/setup/seed/...), no invented content | partial |
| Scanned PDF without text layer | PDF extractors return empty | Source marked `readable=false`, gap `unreadable_pdf`; other files still parsed | partial |
| PDF with tools installed | `pdftotext` / pypdf / OCR | Text extracted; if still empty, same unreadable path | — |
| PDF, no native tools | built-in stdlib extractor (`zlib` + content streams) | Text extracted when a text layer exists; otherwise unreadable | — |
| Run exceeds `--timeout` | `SIGALRM` guard (Unix) | Pre-written partial result kept; one `error: 3: timeout...` line; exit 3 | partial |
| Required contract field has no answer | resolution declares `field` but no result object/key | `null` + `missing_information(reason=object_not_present)`, `case_status=blocked` | blocked |
| Quote/number/table evidence fails | page quote, number-in-quote or row/column/value check fails | Answer marked `fail` in `verification`, `case_status=incomplete` | partial |
| Binary blob (weights/zip) | extension in binary set | Skipped as unreadable, warning; not decoded as text | partial |
| Permission/read error | exception caught per file | Source unreadable with error message; other sources continue | partial |
| Symlink to outside file | `p.is_symlink()` check in walker | Not followed, not read, not cited | — |
| Unusual YAML/JSON config | structural parse fails | Falls back to line-based `key: value` scanning | — |
| Conflicting parameter values | same canonical + scope, different values | Manuscript uses config-preferred value; every candidate listed in conflict table | partial |
| Missing category | empty extracted list | Targeted question with severity in `gaps` / `human_confirmation` | partial |
| Extraction crash on one file | per-file try/except | Warning recorded, run continues | — |
| Whole pipeline crash | top-level try/except in entry point | Writes minimal `result.json` with `status: failed` and error, exit 0 | failed |
| Output directory not writable | top-level exception handler | Error printed, exit code 2 | failed |

## Design rules

- One bad source never aborts the whole run.
- A missing fact is a **gap**, never a plausible default.
- "Unreadable" is a first-class status with a reason string.
- `status=partial` is explicitly documented as "usable draft needing confirmation".
- Exit code is 0 whenever `result.json` is written; 2 only when even the fallback
  result cannot be written.

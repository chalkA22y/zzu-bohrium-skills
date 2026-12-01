# Robustness and failure handling

The skill must never crash and never invent text. All branches were exercised
locally (see `evidence/`).

| Input condition | Detection | Behaviour | status |
|---|---|---|---|
| Missing input file | `discover_inputs` returns empty | reason names missing material | `unable` |
| Only task/metadata present | `case.json`/`task.md` excluded from materials | not read as the paper; honest `unable` | `unable` |
| Unsupported format (`.doc`, `.rtf`, `.pptx`, `.png`, ...) | recognised extension, no parser | `unsupported_format` names files; `unable` if nothing else readable | `unable`/`success` |
| Malformed `case.json` | JSON parse error caught | paper still processed; `input.case._parse_error` recorded | `success` |
| Empty/blank PDF | total chars < 120 or alphabetic < 80 | `low_text` uncertainty, asks for OCR/manual | `unable` |
| Scanned/image PDF | same low-text rule | same | `unable` |
| Encrypted PDF | `/Encrypt` present + no decoded text | `uncertainty.kind=encrypted`, no password bypass | `unable` |
| Corrupt PDF | backends raise | caught per backend, `unable` with reason | `unable` |
| No PDF library/CLI | all imports/exec fail | built-in parser; flagged `approximate_page_map` | `success`/`partial` |
| Two-column PDF | bounding-box column detection | pymupdf pages re-ordered column-major; `pdftotext` runs without `-layout` | `success` |
| Very long text | block > 1100 chars | split at sentence boundaries | `success` |
| Figure/table captions missing | text references a number with no caption block | `uncertainty.kind=missing_figures_tables` lists the labels | `success` |
| Formula references present | "Equation/Eq./Formula/公式" detected | `uncertainty.kind=formula_not_parsed`; formula content untouched | `success` |
| No headings detected | sections empty after filtering | one implicit section + uncertainty | `partial` |
| Missing field | no cue sentence above threshold | empty field + `field_not_reported` | `partial` |
| Non-Chinese (English) paper | normal path | works on the 15-page English arXiv paper | `success` |
| Chinese paper | Chinese cues + `。！？；` split | headings and fields recognized | `success` |
| Bad `semantic.json` quote | not found in any block | rejected + logged, main result kept | — |
| Missing `extraction.json` when merging | file absent | semantic ignored + logged | — |
| Unknown `output_contract` keys | key not derivable | set to `null` + `output_contract_unmapped` | — |
| Internal exception | top-level try/except | honest `unable` result still written, exit 1 | `unable` |

## Exit codes

- `0`: a `result.json` was written (even if `status` is `partial`/`unable`).
- `1`: unexpected internal error; an honest `unable` result is still attempted.

## OCR boundary

OCR is deliberately not bundled. If a scanned PDF is detected, run an OCR tool
first (e.g. the platform `ocr-tool`) to obtain a text PDF/text file, then re-run
this skill. This keeps the skill honest: it will not hallucinate body text from
labels or figures.

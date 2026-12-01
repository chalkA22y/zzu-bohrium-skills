# PDF extraction backends and graceful degradation

Implemented in `scripts/pdftext.py`.

## Backend order

1. `pymupdf` (`import fitz`) — best layout fidelity.
2. `pdfplumber`.
3. `pypdf` / `PyPDF2`.
4. system `pdftotext -layout`.
5. **built-in zero-dependency parser** (this is what runs in a minimal image):
   scan the raw bytes for `stream … endstream`, `zlib`-inflate `FlateDecode`
   streams, decode `(...) Tj` / `[(...) ...] TJ` / `'` / `"` text-show
   operators, and turn text-positioning operators (`Td`, `TD`, `Tm`, `T*`,
   `ET`) into newlines so the segmenter can recover structure. Handles octal
   escapes and UTF-16BE strings.

The chosen backend and its page-numbering method are recorded in
`result.json → sources[]` (`backend`, `page_method`).

## Page numbers

With a real backend, page numbers are native. With the built-in parser the
content streams cannot be tied back to the page tree without the xref, so each
text-bearing stream is treated as one page and `page_method` is
`content_stream_index_estimate` — an explicit, documented estimate, never
presented as exact.

## Degradation matrix

| input | result |
|-|-|
| text-bearing PDF | full extraction, all backends tried in order |
| scanned / image-only PDF (no text operators) | `ok=false`, `error=all_backends_failed`; pipeline → `status=unable`, asks for OCR / text copy |
| formulas / tables present only as images | not fabricated; the page's text layer is used, and any missing element is reported in `uncertainty` (image elements need OCR / manual transcription) |
| unparseable reference list | references are still emitted as `reference` segments; the citation verifier reports what is missing instead of dropping the section |
| partially corrupted / truncated source | whatever text was recovered is segmented; empty pages are skipped with an `uncertainty` note; `status` is `unable` only when nothing is readable |
| mixed-language source | text is translated segment by segment; the verifier flags terms/numbers it cannot match, and `[UNTRANSLATED]` is used instead of guessing |
| file missing | `error=file_not_found`; pipeline → `status=unable` with the path |
| non-PDF passed by mistake | `error=not_a_pdf` |
| plain `.txt/.md` | read directly (utf-8 → utf-16 → latin-1) |
| unreadable text file | `error=decode_failed` |
| malformed `case.json` (bad JSON) | `status=unable`, reason `case.json could not be parsed…`, still writes `result.json`, exit 0 |
| `case.json` whose root is a list/string | `status=unable`, reason `expected a JSON object`, exit 0 |
| unexpected internal error | `src/reproduce.py` catches it, writes an emergency `status=unable` result with the error text, exits 0 |

The OCR / render tools declared by the platform (`ocr-tool`, `pdf-render-tool`)
are intentionally **not** invoked automatically: OCR output is lossy and a
human should choose when to use it, so the skill stops and reports instead of
silently translating a bad OCR layer.

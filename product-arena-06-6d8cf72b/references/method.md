# Method

The pipeline is deterministic (no model calls) and implemented in
`scripts/papertool.py`; `src/reproduce.py` is the entry point.

## 1. Input discovery

- Recursively walks the input directory and collects `.pdf`, `.docx`, `.txt`,
  `.md`, `.markdown`, `.html`.
- Order: PDF first, then DOCX, then text, then HTML. The first PDF (else first
  file) is the primary document.
- `case.json` and `task.md` are read for `case_id`, task text and an optional
  `output_contract`. They are excluded from the material list, so a lone
  `task.md` can never be summarised as if it were the paper.
- Recognised-but-unparseable documents/images (`.doc`, `.rtf`, `.odt`, `.pptx`,
  `.xlsx`, `.epub`, `.png`, `.jpg`, ...) are reported under
  `uncertainty.kind=unsupported_format`; if nothing else is readable the result
  is `unable` and names those files (suggesting conversion/OCR).

## 2. Text extraction with page retention

Backends, in order, each returning a list of page strings:

1. `pdftotext -enc UTF-8` in default reading order. `-layout` is deliberately
   not used: it keeps physical columns and would interleave two-column pages
   line by line.
2. PyMuPDF (`fitz`), with a column-aware reflow: per page, text blocks are
   classified as left column / right column / full-width separator using their
   bounding boxes. When a page is clearly two-column (≥3 blocks each side), the
   page is re-ordered column-major, so reading order is left column → right
   column, with spanning headings kept in sequence.
3. `pdfplumber`.
4. `pypdf` / `PyPDF2`.
5. Built-in parser: scans `stream...endstream`, decodes `ASCII85Decode`,
   `ASCIIHexDecode` and `FlateDecode`, then reads `Tj`, `TJ`, `'`, `"`, `Td`,
   `TD`, `T*` operators, treating strong negative kerning as spaces.

If a PDF has an `/Encrypt` dictionary and yields no text, the result is
`unable` with `uncertainty.kind="encrypted"` (no password bypass attempted).

DOCX is read via `word/document.xml`; HTML via tag stripping; text as-is. Text
and HTML files are decoded with UTF-8 → GB18030 → Big5 → Latin-1 fallback, so
non-UTF-8 (e.g. GBK Chinese) files are readable. Every page keeps its 1-based
index so anchors can cite pages.

## 3. Section detection (paper-aligned skeleton)

Line-based heading detector accepts:

- markdown `#` headings and `**bold**` headings;
- numbered headings `1`, `2.1`, `II.` followed by a capitalized title of ≤12
  words with no sentence-ending punctuation;
- known section names and their variants (Abstract, Introduction, Methods,
  Materials and Methods, Results, Discussion, Conclusion(s), Limitations,
  References, Acknowledgements, Appendix, plus common Chinese headings);
- short ALL-CAPS lines.

A heading closes the current block and starts a new section. Sections keep
`start_page`/`end_page` and their block ids, so the note follows the paper's own
argument order instead of a generic template. Numeric prefixes are parsed into
`number`, `level` and `parent_id`, preserving the hierarchy (`3` → `3.2` →
`3.2.1`) and the section-to-section relationship in the outline.

## 4. Blocks and paragraphs

- Text is de-hyphenated across wrapped lines and whitespace-normalized.
- Blocks break on blank lines, headings and page boundaries; a block never spans
  two pages, so its page number is exact.
- Blocks longer than ~1100 characters are split at sentence boundaries into
  paragraph-sized pieces, giving meaningful `paragraph` indices on flowed PDFs.

## 5. Field extraction

- Sentences are split with abbreviation protection (`e.g.`, `et al.`, decimals)
  and on Chinese sentence-final punctuation (`。！？；`), so English and Chinese
  papers both work without whitespace tokens.
- Each field has weighted cue regexes (English and Chinese) plus a section
  prior (e.g. findings prefer Results/Abstract, limitations prefer
  Limitations/Discussion).
- Negative cues remove enumeration false hits: a sentence that merely lists
  field names ("... six mandatory fields: research question, data, ...") or
  boilerplate ("permission ... in this paper") is not evidence for that field.
- `LOC_GATE` penalizes cue hits in sections where that field cannot live (e.g. a
  "we hypothesized" sentence inside a method subsection is not the research
  question). If gating would empty a field, the extractor falls back to the best
  cue hits anywhere, so completeness is never lost silently.
- `preconditions` captures scope assumptions ("depends on", "only if", "in this
  setting", "bundled in one condition", "cannot be generalized").
- Citation-dense sentences and figure/table captions are penalized.
- Top 3 distinct-scored sentences per field become card items; each becomes an
  evidence anchor whose quote is a real substring of its block.
- If no sentence qualifies, the field stays empty and an `uncertainty` entry
  records that it was not explicitly reported.

## 5b. Figures and tables

Caption blocks that begin with `Figure N`/`Table N`/`图N`/`表N` are captured as
`figures_tables` entries with their own anchors (also added to `evidence` with
`field=figure_caption`/`table_caption`). Only tokens at the start of a block
count, so in-text "as shown in Figure 2" is not mistaken for a caption. Cells
and pixels are not parsed.

## 5c. Verification policy

The result carries a `verification` block separating machine-verifiable facts
(verbatim quote, anchor position, heading match) from what a human must confirm
(field relevance, interpretation of a precondition, caption identity). This
makes "which fields can be machine-checked and which need a human" explicit.

## 5d. Question answering ("回答问题，也给出依据")

- Questions are collected from `case.json` keys (`question`/`questions`/`task`/
  `query`/`reading_task`) and from lines in `task.md` that end with `?`/`？`,
  start with a question word, or are imperatives ("Summarize/Describe/List ...").
- Each question is matched to the best card item by field hints (question/data/
  method/result/conclusion/limitation terms) plus token overlap (English words
  and Chinese character bigrams).
- The answer is the card item's verbatim text with its `evidence_id` and anchor,
  so every answer has a source. "Summarize" prefers conclusions → findings →
  research question.
- No match → `uncertainty.kind=question_unanswered` rather than a guess.

## 6. Knowledge points

- `Term (ABBR)` patterns → abbreviation entries with the defining sentence.
- Recurring capitalized technical terms (≥3 mentions) → term entries.
- Only body blocks are scanned: references, acknowledgements and front matter
  are skipped, so venue/author names are not mistaken for knowledge points.
- De-duplicated by a normalised key: case, leading articles and plurals are
  folded ("The Transformer" == "Transformer"), and common sentence-start words
  ("While", "Each") are filtered. Each entry keeps an anchor.

## 7. Anchors

`make_anchor(block, quote)` stores block id, section, page, paragraph, the quote
and global character offsets. If a quote is not found (should not happen for
extractive text), it falls back to a shorter exact prefix so verification never
silently passes on a non-existent quote. `validate.py` re-checks the verbatim
match *and* that page/section/paragraph/char offsets agree with the cited block;
`--spot-check` prints samples for human confirmation.

## 8. Optional semantic enrichment

`scripts/merge_semantic.py` merges `semantic.json`. Quotes are matched against
`extraction.json` blocks; only verbatim matches are accepted, each gets a fresh
anchor and `provenance="semantic"`. Rejected items are recorded under
`uncertainty.kind="semantic_rejected"`. Section summaries require at least one
verified support quote or they are rejected.

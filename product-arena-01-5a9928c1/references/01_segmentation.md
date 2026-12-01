# Segmentation and paragraph ids

Implemented in `scripts/segment.py`.

## Goal

Produce an ordered list of segments, each with a **stable id** `P0001`, `P0002`,
… that does not change between runs on the same input. Stable ids are what make
the bilingual alignment, glossary locking and verification auditable: a claim
can always be traced to `P0012` on page 3.

## Method

1. **Normalise** page text: unify newlines, drop soft hyphens, de-hyphenate
   words split across a line break (`trans-\nlation` → `translation`).
2. **Stream** all lines in reading order, each tagged with its source page.
3. **Classify standalone lines** (emitted on their own):
   * `caption` — starts with `Fig/Figure/Table/Scheme/Eq/Equation` + number;
   * `table_header` / `table_row` — a line with ≥3 whitespace/tab-separated
     cells; the first row after a `Table N` caption is the header, the rest are
     body rows (state ends at a blank line or a non-row line);
   * `equation` — a short line with an equation number `(1)` plus a math
     operator, or exactly one `left = right` form; a multi-line
     `\begin{equation}…\end{equation}` (align/gather too) is buffered and
     emitted as one `equation` segment, never split into prose;
   * `reference` — starts with `[n]` / `(n)` / `n.` and is long enough;
   * `heading` — a known section name (`Abstract`, `Methods`, `References`, …),
     a numbered heading (`2.1 Participants`), or a short ALL-CAPS line.
4. **Merge wrapped lines** into one paragraph when the incoming line starts
   lowercase **and** the previous line did not end a sentence
   (`[.!?。！？]`). This handles PDF software that emits one displayed line per
   row and also cross-page wraps (page number is taken from the first line).
5. **Flush** on blank lines and on non-continuation transitions.
6. The first non-heading, non-caption block with > 3 words becomes `title`.
7. Once a `References` heading is seen, subsequent non-heading blocks are
   `reference` (so bibliographies are never merged into body text).

## Kinds

`title` | `heading` | `paragraph` | `caption` | `table_header` | `table_row` |
`equation` | `reference`.

Making captions, table header/body rows and equations their own segments means
the completeness report (`verification.completeness.kind_coverage`) proves each
non-prose element was translated, instead of it disappearing inside a
paragraph. Table and equation numbers are additionally protected as sentinels
(see `03_token_protection.md`).

## Character ranges

Each segment also records `char_start` / `char_end` into the concatenated
normalised source, so a reviewer can locate the exact span.

## Known limits

Line-based merging cannot resolve two-column layouts perfectly when the
extraction backend interleaves columns, and it may over-split when a wrapped
line legitimately begins with a capitalised acronym. Both cases are visible in
the output (paragraph count / boundaries) and can be corrected by supplying a
backend that preserves layout (pymupdf / `pdftotext -layout`).

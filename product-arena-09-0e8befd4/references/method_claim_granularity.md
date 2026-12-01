# Method: atomic claim granularity

## Goal

Do not put a paragraph into an `assertion` field. Produce the smallest clause
that (a) still contains a subject, a relation cue and an object, and (b) can be
judged true or false on its own.

## Pipeline

1. **Page extraction** (`scripts/pdf_text.py`): pypdf, PyMuPDF, pdfminer,
   `pdftotext`, then a stdlib stream decoder. If no text layer remains, the run
   is marked `ocr_required` instead of inventing text.
2. **Normalisation** (`scripts/textseg.py`): NFKC, ligature and dash folding,
   whitespace collapse. The normalized text is the canonical coordinate system.
3. **Paragraph and section segmentation**: headings are recognized only from
   explicit section names, numbered/roman headings or all-caps headings. Title
   case address lines are deliberately *not* headings. The title/author block on
   page 1 is excluded from claims when an abstract is present.
4. **Sentence segmentation**: abbreviation-aware, decimal-aware splitting.
5. **Atomic splitting** (`scripts/claim_extract.py`): a sentence is split only
   at a semicolon or at a coordination boundary
   (`;` or `, and|but|whereas|while|however|yet`) **when both sides contain a
   relation cue**. This avoids splitting noun lists such as
   "A and B were increased".
6. **Subject inheritance**: when the right clause has no subject
   ("... increased, and decreased ..."), the subject of the left clause is
   recorded in `inherited_subject`, the evidence type becomes `indirect`, and the
   rationale says so. No subject is invented.
7. **Relation extraction** (`scripts/relations.py`): the longest matching cue
   wins (most specific), then the earliest. "has led to" maps to `CAUSES`, not
   `HAS_PROPERTY`; "higher than" maps to `COMPARES_HIGHER`, not `INCREASES`.
   Noun forms that are not relations are excluded: `treatment` as a subject word
   is not a `TREATS` cue (only verb forms `treat/treats/treated/treating` and
   `treatment of/with/for` are), so "Treatment A reduced X" maps to `DECREASES`
   rather than `TREATS`.
8. **Deduplication** (`scripts/quality.py`): identical normalized triples
   (`relation|subject|object`) are merged; the stronger evidence is kept and
   `merged_from` lists the other ids.

## Granularity criteria (reproducible)

A claim is emitted only if all hold:

- length >= 25 characters and >= 4 words;
- contains a controlled relation cue;
- has a non-empty subject of at least 2 non-punctuation characters;
- is an exact substring of the canonical source text;
- does not come from a reference list, figure/table caption, RDF/prefix block,
  or a symbol-heavy fragment.

## Agent decomposition pass (the granularity step)

Rule-based splitting is a **recall floor**, not the final granularity. The
executing Agent performs the semantic decomposition in a bounded pass:

1. `scripts/agent_prep.py` selects eligible sentences and packs them into
   `batch_count` batches (capped at 40), printing a request budget. No model
   calls.
2. The Agent reads each batch and writes one claim object per atomic statement
   with a verbatim `quote`, a controlled `relation` id, `subject`, `object` and
   optional `qualifiers`. Compound sentences and coordinated clauses are split;
   conditions, doses, timepoints and species stay with their claim.
3. `scripts/agent_validate.py` checks every claim: verbatim quote, resolvable
   offsets/page/sentence, controlled relation, length, **single relation** and
   **no compound causal clause** (`QC_COMPOUND_CLAIM`), polarity consistency
   (`QC_POLARITY_REVIEW` / `QC_EVIDENCE_CONFLICT`) and figure/table-only support
   (`QC_EVIDENCE_FIGURE_TABLE`).
4. `src/reproduce.py --overrides claims_override.json` re-applies the verbatim
   gate. `mode: "replace"` uses the validated Agent claims as the assertion set;
   `mode: "augment"` keeps deterministic claims and adds non-duplicate Agent
   claims. Duplicate triples are skipped and counted.

The 64-request budget and the exact commands are in `SKILL.md`.

## What this does *not* do

The deterministic layer does not perform semantic role labelling or resolve
pronouns to entities. When a clause needs outside context, the claim is marked
`indirect` rather than silently rewritten. The Agent pass handles semantic
splitting, but its output is still gated: a quote that is not an exact substring
cannot enter `result.json`.

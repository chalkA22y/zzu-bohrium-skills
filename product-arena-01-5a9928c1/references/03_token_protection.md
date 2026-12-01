# Token protection (numbers, units, citations, math)

Implemented in `scripts/protect.py`.

## Why

Numbers, units, citation markers, equation references and inline math are the
parts of a scientific text a translator is most likely to silently alter or
drop, and the parts a reader most needs to trust. Protecting them removes the
opportunity for the model to touch them.

## What is protected

Tried in order, longest / most specific first; overlapping matches are resolved
greedily:

1. DOI (`10.xxxx/…`)
2. URLs
3. inline / display math (`$…$`, `\(…\)`, `\[…\]`)
4. bracket citations (`[12]`, `[3,4]`, `[5–9]`)
5. author-year citations (`(Smith et al., 2019)`, `Smith et al. (2019)`)
6. LaTeX citations (`\cite{…}`, `\citep[see][p.3]{…}`)
7. equation numbers at end of a line (`… (1)`, `… (2a)`) and `\tag{3}`
8. LaTeX display math environments (`\begin{equation}…\end{equation}`, align,
   gather) — a multi-line environment is kept as one segment and protected whole
9. cross-references (`Fig. 3`, `Table 2`, `Eq. (4)`, `\ref{…}`, `\eqref{…}`)
10. gene / protein / variant symbols (`GLUT4`, `p53`, `c.123A>G`)
11. numbers (incl. ranges, exponents, `×10ⁿ`)
12. units attached to a number (`12.5%`, `10 mM`, `2.5-fold`, `3 h`, …)

## Sentinel scheme

Each match becomes `⟦T0001⟧`, `⟦T0002⟧`, … with a stable, document-global id.
`result.json` keeps the full `protected_tokens` map (id → original).

The model translates the **masked** text and must keep every sentinel verbatim.
`restore` then re-inserts the originals, so the final translation carries the
source numbers / citations byte-for-byte.

## Verification

`verify_sentinels(masked_source, masked_translation)` reports:

* `missing` — sentinels the model dropped,
* `invented` — sentinels the model added (hallucinated reference numbers),
* `preservation_rate = kept / total`.

Any violation is surfaced in `verification.tokens` and added to
`verification.manual_review`, so a human knows exactly which segment to fix.

## Known limits

The protection is regex-based, so an unusual notation can slip through (e.g. a
unit separated by a non-breaking space, or a citation style not covered). Those
still appear in the number / citation verifiers on the restored text, and the
losing side is reported rather than hidden.

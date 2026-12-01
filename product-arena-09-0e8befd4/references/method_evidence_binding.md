# Method: evidence binding and traceability

## Binding rule

For every claim, the evidence quote must satisfy:

```
document.text[evidence.char_start : evidence.char_end] == evidence.quote
```

The offset is found by exact string search inside the containing sentence, with
a document-wide search as a fallback. If the exact substring cannot be located,
the claim is dropped. This is why `verbatim_quote_ratio` is 1.0 in every verified
run: non-verbatim evidence cannot enter the output.

## Locator chain

Each assertion carries:

```
source file -> SHA-256 -> version (sha256:xxxxxxxxxxxx)
            -> page (1-based)
            -> section label
            -> paragraph id (P0001)
            -> sentence id (S0001)
            -> char_start/char_end in document.text
            -> evidence quote
```

The full canonical text is embedded in `document.text`, and a SHA-256 of that
text is stored in `document.text_sha256`. A reader can therefore locate the
quote without the original PDF, and can re-extract the PDF and compare hashes.

## Direct vs indirect evidence

- `direct`: the quote itself contains subject, relation cue and object.
- `indirect`: the quote is a predicate clause whose subject must be inherited
  from a coordinated clause in the same sentence.
- Claims requiring evidence from another sentence, figure or table are *not*
  emitted automatically. The Agent pass may supply them, but a quote that cites
  a figure/table is flagged `QC_EVIDENCE_FIGURE_TABLE`, and any quote that is not
  a verbatim substring is rejected by the same gate.

## Agent claims use the same binding rule

Agent-written claims are not trusted: `agent_validate.py` resolves the quote to
`char_start/char_end`, page, section, paragraph and sentence ids, and
`src/reproduce.py` re-applies `document.text[start:end] == quote` before export.
So the locator chain and the verbatim ratio (1.0 in the example runs) hold for
both deterministic and Agent claims.

## Independent verification

`scripts/verify.py` re-extracts the source, rebuilds the canonical text, checks
the hash, and re-checks every quote, offset and page. Example evidence:
`evidence/verify_example.json` (`verdict: pass`, 124/124 quotes, offsets and
pages matching).

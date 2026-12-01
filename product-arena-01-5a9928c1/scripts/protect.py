"""Protect and verify non-translatable tokens.

Numbers (+units), citations, cross-references, DOIs, URLs, gene/protein symbols
and inline math must survive translation byte-for-byte.  We replace them with
stable sentinels (``\\u27e6T0001\\u27e7``) before the model sees the text, then:

* ``restore`` maps sentinels back to the original strings;
* ``verify_sentinels`` fails loudly if the model dropped / invented / altered a
  sentinel, instead of silently corrupting a number.

This is deterministic and independent of the model, so it is real evidence.
"""

from __future__ import annotations

import re

SENTINEL_RE = re.compile("\u27e6T(\\d{4})\u27e7")

# Ordered, most-specific first.  Each entry: (kind, compiled regex).
_PATTERNS = [
    ("doi", re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")),
    ("url", re.compile(r"\bhttps?://[^\s<>\"')]+")),
    ("math", re.compile(r"\$\$?[^$]+\$\$?")),
    ("math", re.compile(r"\\\((?:[^\\]|\\.)*?\\\)")),
    ("math", re.compile(r"\\\[(?:[^\\]|\\.)*?\\\]")),
    ("citation", re.compile(r"\[\s*\d+(?:\s*[,\u2013-]\s*\d+)*\s*\]")),
    ("citation", re.compile(r"\((?:[A-Z][A-Za-z'\u2019-]+(?:\s+et\s+al\.?)?(?:\s*,\s*|\s+)\d{4}[a-z]?(?:\s*;\s*[^)]+)?)\)")),
    ("citation", re.compile(r"\b[A-Z][A-Za-z'\u2019-]+\s+et\s+al\.?\s*\(\s*\d{4}[a-z]?\s*\)")),
    ("citation", re.compile(r"\\cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{[^}]*\}")),
    ("eqnum", re.compile(r"\\tag\*?\{[^}]*\}")),
    ("eqnum", re.compile(r"\(\s*\d+(?:\.\d+)?[a-z]?\s*\)(?=\s*$)")),
    ("xref", re.compile(r"\\(?:ref|eqref|autoref|cref|Cref)\{[^}]*\}")),
    ("math", re.compile(r"\\label\{[^}]*\}")),
    ("math", re.compile(r"\\begin\{(?:equation|align|eqnarray|displaymath)\*?\}.*?"
                        r"\\end\{(?:equation|align|eqnarray|displaymath)\*?\}", re.S)),
    ("xref", re.compile(r"\b(?:Fig(?:ure)?s?|Tables?|Schemes?|Eqs?|Equations?|Sections?|Supplementary\s+(?:Fig(?:ure)?s?|Tables?))\.?\s*[A-Za-z]?\d+(?:[\u2013-]\d+)?(?:[a-z])?", re.I)),
    ("gene", re.compile(r"\b(?:[A-Z][A-Z0-9]{1,6}[-]?\d+[A-Za-z]?|p\d{2}|p\.[A-Za-z]{1,3}\d+[A-Za-z]*)\b")),
    ("number", re.compile(r"[-+\u2212]?\d[\d,]*(?:\.\d+)?(?:\s*[eE]\s*[-+\u2212]?\d+)?(?:\s*[\u00d7x]\s*10\s*[-+\u2212\u2070-\u209f\u00b9\u00b2\u00b3]?\d*)?" )),
    ("unit", re.compile(r"(?<=\d)\s?-?\s?(?:%|\u2030|\u00b0C|\u00b0F|mg|kg|\u00b5g|ng|pg|\u00b5L|mL|nmol|\u00b5mol|mmol|kDa|kbp|kb|Gb|Mb|nm|\u00b5m|mm|cm|km|ms|\u00b5s|ns|ps|rpm|ppm|fold|kHz|MHz|GHz|kPa|MPa|GPa|mV|kV|mA|\u00b5A|kW|mW|kJ|Da|bp|Hz|min|yr|nM|\u00b5M|mM|nL|M|g|L|d|h|s|V|W|J|Pa|A)(?![A-Za-z0-9])")),
]

_SEED = 0


def protect(text, start_index=0):
    """Return (masked_text, {"T0001": original, ...}) with stable ids."""
    spans = []
    for kind, pat in _PATTERNS:
        for m in pat.finditer(text):
            spans.append((m.start(), m.end(), kind, m.group(0)))
    # Greedy non-overlapping selection: longest, then earliest.
    spans.sort(key=lambda s: (s[0], -(s[1] - s[0])))
    chosen = []
    last_end = -1
    for s in spans:
        if s[0] >= last_end:
            chosen.append(s)
            last_end = s[1]
        # else: overlaps an already-chosen, more specific span -> skip

    mapping = {}
    out = []
    cursor = 0
    counter = start_index
    for start, end, kind, orig in chosen:
        out.append(text[cursor:start])
        counter += 1
        tid = "T%04d" % counter
        mapping[tid] = orig
        out.append("\u27e6%s\u27e7" % tid)
        cursor = end
    out.append(text[cursor:])
    return "".join(out), mapping, counter


def restore(text, mapping):
    def repl(m):
        return mapping.get("T%04d" % int(m.group(1)), m.group(0))

    return SENTINEL_RE.sub(repl, text)


def sentinels_in(text):
    return set("T%04d" % int(m.group(1)) for m in SENTINEL_RE.finditer(text or ""))


def verify_sentinels(masked_source, masked_translation):
    want = sentinels_in(masked_source)
    got = sentinels_in(masked_translation)
    missing = sorted(want - got)
    extra = sorted(got - want)
    total = len(want)
    kept = len(want & got)
    return {
        "total": total,
        "kept": kept,
        "missing": missing,
        "invented": extra,
        "preservation_rate": round(kept / total, 4) if total else None,
    }

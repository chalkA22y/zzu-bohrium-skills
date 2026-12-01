"""Deterministic segmentation of scientific text.

Produces a normalised document with page numbers, section labels, paragraphs
and sentences, all carrying exact character offsets into `document["text"]`.
Offsets are the backbone of evidence provenance: every evidence quote emitted
later is a substring of this canonical text.
"""

from __future__ import annotations

import re
import unicodedata

LIGATURES = {
    "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi",
    "\ufb04": "ffl", "\ufb05": "st", "\ufb06": "st",
    "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-",
    "\u2014": "--", "\u2212": "-", "\u00ad": "",
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u00a0": " ", "\u202f": " ", "\u2009": " ", "\u200b": "",
}

SECTION_NAMES = [
    "abstract", "summary", "introduction", "background", "related work",
    "methods", "method", "materials and methods", "methodology", "materials",
    "experimental", "experiments", "evaluation", "results and discussion",
    "results", "result", "discussion", "conclusion and future work",
    "conclusions and future work", "conclusion", "conclusions",
    "limitations", "future work", "acknowledgements", "acknowledgments",
    "references", "bibliography", "appendix", "supplementary", "data",
    "data availability", "availability of data", "author contributions",
    "case study", "analysis", "results and analysis", "performance",
]

HEADING_RE = re.compile(
    r"^\s*(?:(?:(?:\d+(?:\.\d+)*)|(?:[IVXLC]+))[.)]?\s+)?"
    r"(" + "|".join(sorted(SECTION_NAMES, key=len, reverse=True)) + r")\b",
    re.I,
)
MARKDOWN_HEADING_RE = re.compile(r"^\s*#{1,6}\s+(.*)$")
ROMAN_OR_NUM_ONLY_RE = re.compile(r"^\s*(?:[IVXLC]+|\d+(?:\.\d+)*)[.)]?\s*$")
ALLCAPS_RE = re.compile(r"^[A-Z][A-Z0-9 ,.&/\-]{2,70}$")

ABBREVIATIONS = [
    "e.g", "i.e", "et al", "Fig", "Figs", "Tab", "Ref", "Refs", "Eq", "Eqs",
    "vs", "Dr", "Prof", "Mr", "Ms", "No", "no", "approx", "cf", "p", "pp",
    "Suppl", "suppl", "sec", "Sec", "resp", "viz", "al", "St", "Mt",
]

STOPWORDS = set("""
a an the of for and or to in on at by with from as is are was were be been being
this that these those it its their they we our us he she his her which who whom
than then so such not no can could may might will would should do does did have
has had also more most less least between among within without into over under
using used use based here there however moreover furthermore thus therefore whereas
while both each other same very much many few several all any some only just
""".split())


def normalize(text: str) -> str:
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    for k, v in LIGATURES.items():
        text = text.replace(k, v)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip("\n")


def _is_heading(line: str):
    """Return (heading_text, remainder_text) or None.

    Handles inline headings ("Abstract--Nanopublications are ..."), numbered
    and roman-numeral headings, and standalone all-caps headings.  Free-standing
    title-case lines are deliberately NOT treated as headings to avoid turning
    addresses and affiliations into sections.
    """
    s = line.strip()
    if not s or len(s) > 140:
        return None
    if re.match(r"^(?:table|figure|fig\.|tab\.)\b", s, re.I):
        return None
    m = MARKDOWN_HEADING_RE.match(s)
    if m:
        t = m.group(1).strip()
        if t.lower().startswith(("index title", "table", "figure")):
            return None
        return t, ""
    m = HEADING_RE.match(s)
    if m:
        name = m.group(1)
        rest = s[m.end():]
        had_sep = rest[:1] in ("-", "\u2014", "\u2013", ":", ".")
        rest = rest.lstrip("-\u2014\u2013:.; ").strip()
        ambiguous = name.lower() in ("data", "result", "method", "background")
        if rest:
            # inline heading only when a separator was present, the heading is
            # unambiguous, and remainder starts like a sentence
            if not had_sep or ambiguous or len(name) < 4:
                return None
            if not re.match(r"^[A-Z0-9\u201c]", rest):
                return None
            return name, rest
        if len(s.split()) <= 10 and not s.endswith("."):
            return name, ""
    if ALLCAPS_RE.match(s) and len(s.split()) <= 9 and len(s) >= 4 and not s.endswith("."):
        letters = [c for c in s if c.isalpha()]
        if letters and sum(c.isupper() for c in letters) / len(letters) > 0.85:
            return s, ""
    return None


def _clean_heading(h: str) -> str:
    h = re.sub(r"^\s*(?:(?:(?:\d+(?:\.\d+)*)|(?:[IVXLC]+))[.)]?\s+)", "", h).strip()
    h = re.sub(r"[:\s]+$", "", h).strip()
    return h.lower() or "body"


def _split_sentences(paragraph: str):
    """Return list of (text, start, end) offsets within `paragraph`."""
    if not paragraph.strip():
        return []
    # Protect abbreviation / decimal / initial dots with same-width markers so
    # sentence offsets stay aligned with the original paragraph.  (Replacing an
    # abbreviation with a shorter/longer token used to shift every later offset,
    # which could split a sentence mid-word.)
    protected = paragraph
    for ab in ABBREVIATIONS:
        pat = re.compile(r"\b" + re.escape(ab) + r"\.")
        protected = pat.sub(lambda m, ab=ab: ab + "\x01", protected)
    protected = re.sub(r"(\d)\.(\d)", lambda m: m.group(1) + "\x02" + m.group(2), protected)
    protected = re.sub(r"(\b[A-Z])\.(?=\s+[A-Z][a-z])", lambda m: m.group(1) + "\x03", protected)

    spans = []
    start = 0
    for m in re.finditer(r"(?<=[.!?])[\"')\]]*\s+", protected):
        end = m.start()
        chunk = protected[start:end + 1]
        if len(chunk.strip()) < 2:
            continue
        nxt = protected[m.end():m.end() + 1]
        if nxt and not (nxt.isupper() or nxt.isdigit() or nxt in "\"'(“"):
            continue
        spans.append((start, end + 1))
        start = m.end()
    if start < len(protected):
        spans.append((start, len(protected)))
    if not spans:
        spans = [(0, len(protected))]

    out = []
    for s, e in spans:
        raw = paragraph[s:e]
        lead = len(raw) - len(raw.lstrip())
        trail = len(raw) - len(raw.rstrip())
        text = raw.strip()
        if text:
            k = 0
            while k < len(text) and text[k] in ".,;: \t":
                k += 1
            if k:
                text = text[k:]
                lead += k
            if text:
                out.append((text, s + lead, e - trail))
    return out


def build_document(pages_info: list[dict]) -> dict:
    raw_pages = []
    for p in pages_info:
        raw_pages.append({
            "number": p.get("number", len(raw_pages) + 1),
            "text": normalize(p.get("text", "")),
        })

    paragraphs = []
    sentences = []
    current_section = "body"
    para_id = 0
    for page in raw_pages:
        raw = page["text"]
        lines = raw.split("\n")
        pos = 0
        buf = []
        buf_start = 0
        buf_section = current_section

        def flush():
            nonlocal buf, buf_start, para_id
            if not buf:
                return
            ptext = " ".join(x.strip() for x in buf if x.strip())
            ptext = re.sub(r"\s+", " ", ptext).strip()
            if ptext:
                para_id += 1
                paragraphs.append({
                    "id": f"P{para_id:04d}",
                    "page": page["number"],
                    "section": buf_section,
                    "text": ptext,
                    "start": 0,
                    "end": 0,
                })
            buf = []
            buf_start = 0

        for line in lines:
            head = _is_heading(line)
            if head is not None:
                flush()
                current_section = _clean_heading(head[0])
                buf_section = current_section
                rest = head[1]
                if rest:
                    buf.append(rest)
                pos += len(line) + 1
                continue
            if ROMAN_OR_NUM_ONLY_RE.match(line):
                flush()
                pos += len(line) + 1
                continue
            if not line.strip():
                flush()
                buf_section = current_section
                pos += len(line) + 1
                continue
            buf.append(line)
            pos += len(line) + 1
        flush()

    text = "\n\n".join(p["text"] for p in paragraphs)
    cursor = 0
    for para in paragraphs:
        para["start"] = cursor
        para["end"] = cursor + len(para["text"])
        cursor = para["end"] + 2

    pages = []
    for rp in raw_pages:
        ps = [p["start"] for p in paragraphs if p["page"] == rp["number"]]
        pe = [p["end"] for p in paragraphs if p["page"] == rp["number"]]
        if ps:
            pages.append({"number": rp["number"], "start": min(ps), "end": max(pe)})
        else:
            prev = pages[-1]["end"] if pages else 0
            pages.append({"number": rp["number"], "start": prev, "end": prev})

    for para in paragraphs:
        for text_s, s, e in _split_sentences(para["text"]):
            sentences.append({
                "id": f"S{len(sentences) + 1:04d}",
                "paragraph_id": para["id"],
                "page": para["page"],
                "section": para["section"],
                "text": text_s,
                "start": para["start"] + s,
                "end": para["start"] + e,
            })

    return {
        "text": text,
        "pages": pages,
        "paragraphs": paragraphs,
        "sentences": sentences,
        "page_count": len(pages),
    }


def _stem(w: str) -> str:
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith("es") and not w.endswith("ses"):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def tokens(text: str):
    raw = re.findall(r"[a-z0-9][a-z0-9\-]{1,}", text.lower())
    return [_stem(w) for w in raw if w not in STOPWORDS]


def page_for_offset(doc: dict, offset: int) -> int:
    for p in doc["pages"]:
        if p["start"] <= offset <= p["end"]:
            return p["number"]
    return doc["pages"][-1]["number"] if doc["pages"] else 0

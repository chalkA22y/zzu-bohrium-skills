"""Stable paragraph segmentation.

Turns extracted page text into an ordered list of segments that each carry a
stable, reproducible id (``P0001`` ...), the source page, and the character
range in the concatenated source.  Stable ids are what make bilingual
alignment, term locking and verification auditable.

The segmenter is line-based so that it works both for real PDF backends (which
emit one displayed line per row) and for the built-in extractor.  A line is
*merged* into the current paragraph when it looks like a wrapped continuation
(starts lowercase, previous line did not end a sentence); otherwise the
paragraph is flushed and a new one starts.  Standalone lines (headings,
captions, reference entries) are emitted on their own.

Kinds: ``title`` | ``heading`` | ``paragraph`` | ``caption`` | ``reference`` |
``table_header`` | ``table_row`` | ``equation``.

Captions (figure/table/scheme), table header rows, table body rows and display
equations are emitted as their own segments so the completeness report can prove
the non-prose elements were covered, not silently folded into a paragraph.
"""

from __future__ import annotations

import re

_SENT_END = re.compile(r"[.!?。！？][\"'”’)\]]?\s*$")
_HEADING_NAMES = {
    "abstract", "introduction", "background", "related work", "methods",
    "materials and methods", "method", "methodology", "results",
    "results and discussion", "discussion", "conclusion", "conclusions",
    "acknowledgements", "acknowledgments", "references", "supplementary",
    "data availability", "funding", "author contributions", "keywords",
}
_NUM_HEADING = re.compile(r"^\s*(?:\d+(?:\.\d+)*|[IVXLC]+)\.?\s+[A-Z][\w\- ]{2,80}$")
_CAPTION = re.compile(
    r"^\s*(?:fig(?:ure)?|tab(?:le)?|scheme|eq(?:uation)?)s?\s*\.?\s*"
    r"[0-9A-Za-z]+[.:)\s]",
    re.I,
)
_REF_ITEM = re.compile(r"^\s*(?:\[\d+\]|\(\d+\)|\d+\.)\s+[A-Z][a-zA-Z]")
_TABLE_CAPTION = re.compile(r"^\s*tab(?:le)?s?\s*\.?\s*[0-9A-Za-z]+[.:)\s]", re.I)
_TABLE_SEP = re.compile(r"\t+|\s{2,}")
_EQUATION_NUM = re.compile(r"\(\s*\d+(?:\.\d+)?[a-z]?\s*\)\s*$")
_EQUATION_SIGN = re.compile(
    r"(?:=|\\frac|\\sum|\\int|[+\-]\s*[A-Za-z0-9(]|\^|_\s*\{|\\cdot|\\times)")
_MATH_BEGIN = re.compile(
    r"\\begin\{(?:equation|align|eqnarray|displaymath|gather)\*?\}")
_MATH_END = re.compile(
    r"\\end\{(?:equation|align|eqnarray|displaymath|gather)\*?\}")


def _looks_like_table_row(line):
    """True for a line with >=3 whitespace/tab separated cells."""
    stripped = line.strip()
    if len(stripped) < 3:
        return False
    if len(_TABLE_SEP.findall(stripped)) < 2:
        return False
    cells = [c for c in _TABLE_SEP.split(stripped) if c.strip()]
    return len(cells) >= 3


def _looks_like_equation(line):
    """True for a short display-equation line (optionally numbered ``(1)``)."""
    stripped = line.strip()
    if len(stripped) < 4 or len(stripped) > 200:
        return False
    if stripped.endswith(".") and not _EQUATION_NUM.search(stripped):
        return False
    if _EQUATION_NUM.search(stripped) and _EQUATION_SIGN.search(stripped):
        return True
    if (stripped.count("=") == 1 and re.search(r"[A-Za-z]\s*=", stripped)
            and stripped.count(" ") <= 40):
        return True
    return False


def _normalize_ws(s: str) -> str:
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = s.replace("\u00ad", "")  # soft hyphen
    s = re.sub(r"([A-Za-z])-\n(?=[a-z])", r"\1", s)  # de-hyphenate wraps
    return s


def _join_lines(lines):
    parts = [ln.strip() for ln in lines if ln.strip()]
    joined = " ".join(parts)
    joined = re.sub(r"[ \t]{2,}", " ", joined).strip()
    return joined


def _standalone_kind(line):
    """Return a kind if this single line is a standalone element, else None."""
    stripped = line.strip()
    if not stripped:
        return None
    if _CAPTION.match(stripped):
        return "caption"
    if _REF_ITEM.match(stripped) and len(stripped) > 25:
        return "reference"
    low = stripped.lower().rstrip(":. ")
    if low in _HEADING_NAMES:
        return "heading"
    if _NUM_HEADING.match(stripped) and len(stripped.split()) <= 12:
        return "heading"
    words = stripped.split()
    if (1 <= len(words) <= 10 and stripped == stripped.upper()
            and any(c.isalpha() for c in stripped) and len(stripped) < 80):
        return "heading"
    return None


def segment_pages(pages):
    """pages: [{"page": int, "text": str, "file": str?}, ...] -> segments."""
    stream = []
    for p in pages:
        text = _normalize_ws(p.get("text", ""))
        page_no = p.get("page", 1)
        fname = p.get("file")
        for ln in text.split("\n"):
            stream.append((page_no, ln, fname))

    segments = []
    state = {"in_refs": False, "offset": 0, "in_table": False,
             "table_header_pending": False, "in_math_env": False}

    def _emit(text, page, fname, kind):
        if kind is None:
            kind = "reference" if state["in_refs"] else "paragraph"
        if not segments and kind not in ("heading", "caption") and len(text.split()) > 3:
            kind = "title"
        segments.append({
            "id": "P%04d" % (len(segments) + 1),
            "page": page,
            "file": fname,
            "kind": kind,
            "text": text,
            "char_start": state["offset"],
            "char_end": state["offset"] + len(text),
        })
        state["offset"] += len(text) + 1

    def handle_standalone(line, page, fname):
        kind = _standalone_kind(line)
        stripped = line.strip()
        if kind == "heading" and stripped.lower().rstrip(":. ") == "references":
            state["in_refs"] = True
        if kind == "reference":
            state["in_refs"] = True
        if kind == "caption":
            if _TABLE_CAPTION.match(stripped):
                state["in_table"] = True
                state["table_header_pending"] = True
            else:
                state["in_table"] = False
        _emit(stripped, page, fname, kind)

    buf = []  # list of (page, line, file)
    env_buf = []  # buffered lines of a multi-line LaTeX math environment

    def flush():
        text = _join_lines([l for _, l, _ in buf])
        if text:
            _emit(text, buf[0][0], buf[0][2],
                  "reference" if state["in_refs"] else "paragraph")
        buf.clear()

    def flush_env():
        text = _join_lines([l for _, l, _ in env_buf])
        if text:
            _emit(text, env_buf[0][0], env_buf[0][2], "equation")
        env_buf.clear()

    for page, line, fname in stream:
        if state["in_math_env"]:
            env_buf.append((page, line, fname))
            if _MATH_END.search(line):
                state["in_math_env"] = False
                flush_env()
            continue
        if _MATH_BEGIN.search(line):
            flush()
            env_buf.append((page, line, fname))
            if _MATH_END.search(line):
                flush_env()
            else:
                state["in_math_env"] = True
            continue
        if not line.strip():
            flush()
            if state["in_table"] and not state["table_header_pending"]:
                state["in_table"] = False
            continue
        if state["in_table"]:
            if _looks_like_table_row(line):
                flush()
                kind = ("table_header" if state["table_header_pending"]
                        else "table_row")
                state["table_header_pending"] = False
                _emit(line.strip(), page, fname, kind)
                continue
            state["in_table"] = False
        kind = _standalone_kind(line)
        if kind is not None:
            flush()
            handle_standalone(line, page, fname)
            continue
        if _looks_like_equation(line):
            flush()
            _emit(line.strip(), page, fname, "equation")
            continue
        if not buf:
            buf.append((page, line, fname))
            continue
        prev_line = buf[-1][1].strip()
        continues = line.strip()[:1].islower() and not _SENT_END.search(prev_line)
        if continues:
            buf.append((page, line, fname))
        else:
            flush()
            buf.append((page, line, fname))
    flush()
    return segments


def segments_to_context(segments, max_chars=6000):
    lines = []
    for s in segments:
        lines.append("[%s|p%s|%s] %s" % (s["id"], s["page"], s["kind"], s["text"]))
    return "\n".join(lines)[:max_chars]

"""Small, standard-library-only PDF text extractor.

This is a *fallback* for environments without ``pdftotext``.  It does not try to
be a full PDF implementation: it decompresses FlateDecode streams, walks the
text-showing operators (``Tj`` / ``TJ`` / ``'`` / ``"``), and treats each content
stream that yields text as one paragraph block.  Scanned/image-only PDFs yield no
text and are reported as such by the caller.

Limitations (deliberate, documented in references/operations.md):
* Type0/CID fonts with a custom ToUnicode map may still be garbled.
* Reading order for multi-column pages follows the content stream, not geometry.
* Page numbers are not inferred; paragraph ids remain generated block ids.
"""

from __future__ import annotations

import re
import zlib

_STREAM_RE = re.compile(rb"stream\r?\n")
_ESCAPE_RE = re.compile(r"\\([nrtbf()\\])")
_OCTAL_RE = re.compile(r"\\([0-7]{1,3})")
_TJ_TOKEN_RE = re.compile(r"\((?:[^()\\]|\\.)*\)|-?\d+(?:\.\d+)?")
_SHOW_RE = re.compile(
    r"\[(?:[^\]\\]|\\.)*\]\s*TJ"
    r"|\((?:\\.|[^()\\])*\)\s*(?:Tj|')"
    r"|([-\d.]+)\s+([-\d.]+)\s+(?:Td|TD)"
    r"|T\*"
)


def _unescape(literal: str) -> str:
    if literal.startswith("(") and literal.endswith(")"):
        literal = literal[1:-1]
    literal = _ESCAPE_RE.sub(
        lambda m: {"n": "\n", "r": "\r", "t": "\t", "b": "\b",
                   "f": "\f", "(": "(", ")": ")", "\\": "\\"}[m.group(1)],
        literal)
    literal = _OCTAL_RE.sub(lambda m: chr(int(m.group(1), 8)), literal)
    return literal


def _tj_text(array: str) -> str:
    parts = []
    for token in _TJ_TOKEN_RE.findall(array):
        if token.startswith("("):
            parts.append(_unescape(token))
        else:
            try:
                adjustment = float(token)
            except ValueError:
                continue
            # Large negative adjustments are word gaps; small ones are kerning.
            if adjustment <= -120:
                parts.append(" ")
    return "".join(parts)


def _content_text(content: bytes) -> str:
    text = content.decode("latin-1", "replace")
    out = []
    last_y = None
    for match in _SHOW_RE.finditer(text):
        token = match.group(0)
        if token.endswith("TJ"):
            out.append(_tj_text(token[:token.rfind("]") + 1]))
        elif token.endswith("Tj") or token.endswith("'"):
            literal = token[:token.rfind(")") + 1]
            out.append(_unescape(literal))
        elif token.strip() == "T*":
            out.append("\n")
        else:
            try:
                y = float(match.group(2))
            except (TypeError, ValueError):
                continue
            if last_y is None or abs(y - last_y) > 1.0:
                out.append("\n")
            last_y = y
    return "".join(out)


def _decompress(raw: bytes):
    try:
        return zlib.decompress(raw)
    except zlib.error:
        try:
            return zlib.decompressobj().decompress(raw)
        except zlib.error:
            return None


def extract_blocks(path: str):
    """Return a list of text blocks (roughly one per content stream)."""
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError:
        return [], "pdf_read_failed"
    if not data.startswith(b"%PDF"):
        return [], "not_a_pdf"

    blocks = []
    for match in _STREAM_RE.finditer(data):
        start = match.end()
        end = data.find(b"endstream", start)
        if end < 0:
            continue
        raw = data[start:end].rstrip(b"\r\n")
        content = _decompress(raw)
        if content is None:
            continue
        if b"Tj" not in content and b"TJ" not in content:
            continue
        text = _content_text(content)
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{2,}", "\n", text).strip()
        if len(text) >= 40:
            blocks.append(text)
    if not blocks:
        return [], "no_extractable_text"
    return blocks, ""


def extract_text(path: str) -> str:
    blocks, error = extract_blocks(path)
    return "\n\n".join(blocks) if not error else ""

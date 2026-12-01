"""Zero-dependency PDF text-layer extraction with graceful multi-backend fallback.

Design goals
------------
* Never crash on a malformed / missing / scanned PDF: always return a result
  object describing what happened, so the caller can degrade honestly.
* Prefer a real backend when available (pymupdf / pdfplumber / pypdf /
  pdftotext).  When none is installed (common in minimal images) fall back to
  a small, self-contained FlateDecode + text-operator parser so the pipeline is
  still runnable end to end.

The returned dict has the shape::

    {
      "ok": bool,
      "backend": "<name>",
      "page_method": "<how page numbers were derived>",
      "pages": [{"page": 1, "text": "..."}, ...],
      "text": "<full text>",
      "has_text_layer": bool,
      "warnings": [...],
      "error": None | "reason",
    }
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import zlib

# ----------------------------------------------------------------------------
# Backend: pymupdf / fitz
# ----------------------------------------------------------------------------


def _try_pymupdf(path):
    try:
        import fitz  # type: ignore
    except Exception:
        return None
    pages = []
    with fitz.open(path) as doc:
        for i, page in enumerate(doc):
            pages.append({"page": i + 1, "text": page.get_text("text")})
    return _finish(pages, "pymupdf", "backend_native")


def _try_pdfplumber(path):
    try:
        import pdfplumber  # type: ignore
    except Exception:
        return None
    pages = []
    with pdfplumber.open(path) as pdf:
        for i, page in enumerate(pdf.pages):
            pages.append({"page": i + 1, "text": page.extract_text() or ""})
    return _finish(pages, "pdfplumber", "backend_native")


def _try_pypdf(path):
    try:
        from pypdf import PdfReader  # type: ignore
    except Exception:
        try:
            from PyPDF2 import PdfReader  # type: ignore
        except Exception:
            return None
    reader = PdfReader(path)
    pages = []
    for i, page in enumerate(reader.pages):
        try:
            txt = page.extract_text() or ""
        except Exception:
            txt = ""
        pages.append({"page": i + 1, "text": txt})
    return _finish(pages, "pypdf", "backend_native")


def _try_pdftotext(path):
    exe = shutil.which("pdftotext")
    if not exe:
        return None
    try:
        out = subprocess.run(
            [exe, "-layout", path, "-"],
            capture_output=True,
            timeout=120,
        )
    except Exception:
        return None
    if out.returncode != 0:
        return None
    raw = out.stdout.decode("utf-8", "replace")
    chunks = raw.split("\f")
    if chunks and chunks[-1].strip() == "":
        chunks = chunks[:-1]
    pages = [{"page": i + 1, "text": c} for i, c in enumerate(chunks)]
    return _finish(pages, "pdftotext", "formfeed_native")


# ----------------------------------------------------------------------------
# Builtin zero-dependency parser
# ----------------------------------------------------------------------------

_STR_RE = re.compile(rb"\((?:\\.|[^\\()])*\)", re.S)
_HEXSTR_RE = re.compile(rb"<([0-9A-Fa-f\s]+)>")


def _decode_pdf_string(raw: bytes) -> str:
    """Decode the body of a PDF literal string (without surrounding parens)."""
    out = bytearray()
    i = 0
    n = len(raw)
    while i < n:
        c = raw[i]
        if c == 0x5C and i + 1 < n:  # backslash
            nxt = raw[i + 1]
            if nxt in b"nrtbf":
                out.append({0x6E: 10, 0x72: 13, 0x74: 9, 0x62: 8, 0x66: 12}[nxt])
                i += 2
                continue
            if 0x30 <= nxt <= 0x37:  # octal, up to 3 digits
                j = i + 1
                oct_digits = b""
                while j < n and len(oct_digits) < 3 and 0x30 <= raw[j] <= 0x37:
                    oct_digits += raw[j : j + 1]
                    j += 1
                out.append(int(oct_digits, 8) & 0xFF)
                i = j
                continue
            out.append(nxt)  # \( \) \\ etc -> literal
            i += 2
            continue
        out.append(c)
        i += 1
    data = bytes(out)
    if data[:2] == b"\xfe\xff":
        return data[2:].decode("utf-16-be", "replace")
    return data.decode("latin-1", "replace")


def _extract_text_from_content(content: bytes) -> str:
    """Pull text from a decompressed content stream's BT..ET blocks.

    Line breaks are decided from the text-positioning operators' y coordinate,
    not from every ``Td``/``Tm``/``ET``: many PDFs split a single word into
    several styled text runs at the same y (e.g. bold ``B`` + ``idirectional``),
    and blindly newlining each run shatters the word.  A newline is emitted only
    when the y coordinate actually changes.
    """
    num = rb"[-+]?(?:\d+\.?\d*|\.\d+)"
    show_re = re.compile(
        rb"(\[(?:[^\[\]\\]|\\.)*\]|\((?:\\.|[^\\()])*\))\s*(TJ|Tj|'|\")",
        re.S,
    )
    pos_re = re.compile(
        rb"(?:(" + num + rb")\s+(" + num + rb")\s+(" + num + rb")\s+(" +
        num + rb")\s+(" + num + rb")\s+(" + num + rb"))\s+Tm\b"
        rb"|(?:(" + num + rb")\s+(" + num + rb"))\s+(Td|TD)\b"
        rb"|(T\*)\b",
        re.S,
    )
    events = []
    for m in show_re.finditer(content):
        events.append((m.start(), "show", m))
    for m in pos_re.finditer(content):
        events.append((m.start(), "pos", m))
    events.sort(key=lambda e: e[0])

    x = y = 0.0
    last_y = None
    force_newline = False
    pieces = []

    def newline():
        if pieces and not pieces[-1].endswith("\n"):
            pieces.append("\n")

    def need_space(prev, cur):
        a = prev.rstrip()[-1:] if prev else ""
        b = cur.lstrip()[:1] if cur else ""
        if not a or not b:
            return False
        if a in ",;:" and b.isalnum():
            return True
        return a.islower() and b.isupper()

    for _, kind, m in events:
        if kind == "pos":
            if m.group(10) is not None:            # T*
                force_newline = True
                continue
            if m.group(9) is not None:             # Td / TD (relative)
                x += float(m.group(7))
                y += float(m.group(8))
            else:                                   # Tm (absolute)
                x = float(m.group(5))
                y = float(m.group(6))
            continue
        op = m.group(2)
        if op in (b"'", b'"'):                      # line-show operators
            force_newline = True
        did_newline = False
        if force_newline or (last_y is not None and abs(y - last_y) > 1.5):
            newline()
            did_newline = True
        token = m.group(1)
        if token.startswith(b"["):
            s = _decode_tj_array(token)
        else:
            s = _decode_pdf_string(token[1:-1])
        if not did_newline and pieces and not pieces[-1].endswith((" ", "\n")) \
                and not s.startswith(" ") and need_space(pieces[-1], s):
            pieces.append(" ")
        pieces.append(s)
        last_y = y
        force_newline = False
    text = "".join(pieces)
    text = text.replace("\r", "\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return text


_TJ_TOKEN = re.compile(
    rb"\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]+>|[-+]?(?:\d+\.?\d*|\.\d+)", re.S)


def _decode_tj_array(arr: bytes) -> str:
    """Decode a TJ array, inserting a space for large negative kerning.

    Words in many generated PDFs are separate strings separated by big negative
    adjustments (e.g. ``[(w)10(ord)-415(based)]`` -> ``word based``).  Ignoring
    those numbers glues every word together, so we add a space when the
    adjustment exceeds a threshold; small kerning stays inside the word.
    """
    out = []

    def add_space():
        if out and not out[-1].endswith(" "):
            out.append(" ")

    for m in _TJ_TOKEN.finditer(arr):
        tok = m.group(0)
        if tok.startswith(b"("):
            out.append(_decode_pdf_string(tok[1:-1]))
        elif tok.startswith(b"<"):
            hexs = re.sub(rb"\s+", b"", tok[1:-1])
            if len(hexs) % 2:
                hexs += b"0"
            try:
                out.append(bytes.fromhex(hexs.decode("ascii")).decode(
                    "latin-1", "replace"))
            except Exception:
                pass
        else:
            try:
                val = float(tok)
            except Exception:
                continue
            if val <= -120:          # word gap, not letter kerning
                add_space()
    return "".join(out)


def _declared_page_count(data: bytes):
    """Best-effort page count from the page tree (works on compressed PDFs)."""
    n = len(re.findall(rb"/Type\s*/Page(?![sA-Za-z])", data))
    counts = [int(c) for c in re.findall(rb"/Count\s+(\d+)", data)]
    if counts:
        n = max([n] + counts)
    return n or None


def _iter_streams(data: bytes):
    """Yield decompressed content-stream byte strings (best effort)."""
    for m in re.finditer(rb"(?<![A-Za-z])stream\r?\n", data):
        start = m.end()
        end = data.find(b"endstream", start)
        if end == -1:
            continue
        raw = data[start:end]
        raw = raw.rstrip(b"\r\n")
        dec = _maybe_decompress(raw)
        if dec is not None:
            yield dec


def _maybe_decompress(raw: bytes):
    for fn in (zlib.decompress,):
        try:
            return fn(raw)
        except Exception:
            pass
    try:
        return zlib.decompressobj().decompress(raw)
    except Exception:
        pass
    # Uncompressed content stream: only accept if it looks like operators.
    if b"BT" in raw and (b"Tj" in raw or b"TJ" in raw):
        return raw
    return None


def _parse_objects(data: bytes):
    """Map object number -> raw object body (between ``N 0 obj`` and ``endobj``)."""
    objs = {}
    for m in re.finditer(rb"(?m)(\d+)\s+0\s+obj\b", data):
        num = int(m.group(1))
        start = m.end()
        end = data.find(b"endobj", start)
        if end == -1:
            continue
        objs.setdefault(num, data[start:end])
    return objs


def _stream_payload(body: bytes):
    m = re.search(rb"(?<![A-Za-z])stream\r?\n", body)
    if not m:
        return None
    end = body.find(b"endstream", m.end())
    if end == -1:
        return None
    raw = body[m.end():end].rstrip(b"\r\n")
    return _maybe_decompress(raw)


def _try_builtin_pages(data: bytes):
    """Reconstruct pages from page objects (``/Type /Page`` + ``/Contents``).

    Page objects in these PDFs are uncompressed even when content streams are
    not, so this recovers the real page order and count instead of treating each
    content stream as a page.  Returns None when no page object can be resolved.
    """
    objs = _parse_objects(data)
    page_objs = []
    for num, body in objs.items():
        if re.search(rb"/Type\s*/Page(?![sA-Za-z])", body):
            cm = re.search(rb"/Contents\s*(\[[^\]]*\]|\d+\s+0\s+R)", body)
            refs = ([int(x) for x in re.findall(rb"(\d+)\s+0\s+R", cm.group(1))]
                    if cm else [])
            page_objs.append((num, refs))
    if not page_objs:
        return None
    page_objs.sort()
    pages = []
    for i, (_, refs) in enumerate(page_objs, 1):
        pieces = []
        for r in refs:
            body = objs.get(r)
            if body is None:
                continue
            dec = _stream_payload(body)
            if dec is None:
                continue
            t = _extract_text_from_content(dec)
            if t and t.strip():
                pieces.append(t.strip())
        pages.append({"page": i, "text": "\n".join(pieces)})
    if any(p["text"].strip() for p in pages):
        return pages
    return None


def _try_builtin(path):
    with open(path, "rb") as fh:
        data = fh.read()
    tree_pages = _try_builtin_pages(data)
    if tree_pages is not None:
        return _finish(tree_pages, "builtin_flatdecode", "page_object_order")
    texts = []
    for content in _iter_streams(data):
        t = _extract_text_from_content(content)
        if t and t.strip():
            texts.append(t.strip())
    if not texts:
        return None
    # Page boundaries are not reliably recoverable without the xref/catalog.
    # Use the page tree's declared count when present and distribute the
    # text-bearing streams over it; otherwise fall back to one stream per page.
    declared = _declared_page_count(data)
    if declared and declared > 0:
        n = len(texts)
        grouped = {p: [] for p in range(1, declared + 1)}
        for i, t in enumerate(texts):
            pg = min(declared, (i * declared) // n + 1)
            grouped[pg].append(t)
        pages = [{"page": p, "text": "\n".join(grouped[p])}
                 for p in range(1, declared + 1)]
        method = "page_object_count_stream_estimate"
    else:
        pages = [{"page": i + 1, "text": t} for i, t in enumerate(texts)]
        method = "content_stream_index_estimate"
    return _finish(pages, "builtin_flatdecode", method)


def _finish(pages, backend, page_method):
    warnings = []
    text = "\n\n".join(p["text"] for p in pages)
    has_text = bool(text.strip())
    if not has_text:
        warnings.append("no text layer recovered (possibly a scanned/image-only PDF)")
    return {
        "ok": has_text,
        "backend": backend,
        "page_method": page_method,
        "pages": pages,
        "text": text,
        "has_text_layer": has_text,
        "warnings": warnings,
        "error": None if has_text else "empty_text_layer",
    }


# ----------------------------------------------------------------------------
# Public API
# ----------------------------------------------------------------------------


def extract_pdf(path):
    """Extract text from a PDF using the first backend that works.

    Always returns a dict; ``ok`` is False (not an exception) when nothing
    usable could be recovered.
    """
    if not path or not os.path.exists(path):
        return {
            "ok": False,
            "backend": None,
            "page_method": None,
            "pages": [],
            "text": "",
            "has_text_layer": False,
            "warnings": ["file not found: %r" % (path,)],
            "error": "file_not_found",
        }
    if not _looks_like_pdf(path):
        return {
            "ok": False,
            "backend": None,
            "page_method": None,
            "pages": [],
            "text": "",
            "has_text_layer": False,
            "warnings": ["file does not start with %PDF header"],
            "error": "not_a_pdf",
        }

    errors = []
    for fn in (_try_pymupdf, _try_pdfplumber, _try_pypdf, _try_pdftotext, _try_builtin):
        try:
            res = fn(path)
        except Exception as exc:  # pragma: no cover - defensive
            errors.append("%s: %r" % (fn.__name__, exc))
            continue
        if res and res.get("ok"):
            res["warnings"].extend(errors)
            return res

    return {
        "ok": False,
        "backend": None,
        "page_method": None,
        "pages": [],
        "text": "",
        "has_text_layer": False,
        "warnings": ["all PDF backends failed"] + errors,
        "error": "all_backends_failed",
    }


def _looks_like_pdf(path):
    try:
        with open(path, "rb") as fh:
            return fh.read(5) == b"%PDF-"
    except Exception:
        return False


def extract_text_file(path):
    if not path or not os.path.exists(path):
        return {
            "ok": False,
            "backend": None,
            "page_method": None,
            "pages": [],
            "text": "",
            "has_text_layer": False,
            "warnings": ["file not found: %r" % (path,)],
            "error": "file_not_found",
        }
    for enc in ("utf-8", "utf-16", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as fh:
                body = fh.read()
            return {
                "ok": True,
                "backend": "text_file",
                "page_method": "single_page",
                "pages": [{"page": 1, "text": body}],
                "text": body,
                "has_text_layer": True,
                "warnings": ["read as %s" % enc],
                "error": None,
            }
        except Exception:
            continue
    return {
        "ok": False,
        "backend": None,
        "page_method": None,
        "pages": [],
        "text": "",
        "has_text_layer": False,
        "warnings": ["could not decode text file"],
        "error": "decode_failed",
    }


if __name__ == "__main__":  # small manual smoke test
    import json
    import sys

    if len(sys.argv) > 1:
        print(json.dumps(extract_pdf(sys.argv[1]), ensure_ascii=False)[:2000])

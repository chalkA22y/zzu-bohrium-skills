"""PDF / plain-text extraction with graceful fallbacks.

Returns a list of pages: [{"number": 1, "text": "..."}].
The module is dependency-optional: pypdf, PyMuPDF, pdfminer and the
`pdftotext` CLI are tried in that order.  A small pure-stdlib decoder is the
last resort.  Nothing here guesses at content: if no text layer exists the
caller receives empty pages and a `has_text_layer=False` flag.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import zlib
from pathlib import Path


def _try_pypdf(path: Path):
    try:
        import pypdf  # type: ignore
    except Exception:
        return None
    try:
        reader = pypdf.PdfReader(str(path))
        return [(i + 1, (p.extract_text() or "")) for i, p in enumerate(reader.pages)]
    except Exception:
        return None


def _try_fitz(path: Path):
    try:
        import fitz  # type: ignore
    except Exception:
        return None
    try:
        doc = fitz.open(str(path))
        return [(i + 1, doc[i].get_text() or "") for i in range(doc.page_count)]
    except Exception:
        return None


def _try_pdfminer(path: Path):
    try:
        from pdfminer.high_level import extract_text  # type: ignore
    except Exception:
        return None
    try:
        text = extract_text(str(path)) or ""
        return [(1, text)]
    except Exception:
        return None


def _try_pdftotext(path: Path):
    exe = shutil.which("pdftotext")
    if not exe:
        return None
    try:
        out = subprocess.run(
            [exe, "-layout", str(path), "-"],
            capture_output=True, timeout=120, check=False,
        )
        if out.returncode != 0 or not out.stdout:
            return None
        text = out.stdout.decode("utf-8", "replace")
        return [(i + 1, t) for i, t in enumerate(text.split("\f")) if t.strip()]
    except Exception:
        return None


def _decode_pdf_stream(raw: bytes) -> bytes:
    try:
        return zlib.decompress(raw)
    except Exception:
        return raw


def _try_minimal(path: Path):
    """Extract text strings from uncompressed/flate content streams.

    This intentionally only handles simple `(...) Tj` and `[...] TJ` operators.
    It is a fallback so that the pipeline degrades instead of crashing; the
    result is flagged as low confidence by the caller.
    """
    try:
        data = path.read_bytes()
    except Exception:
        return None
    pieces: list[str] = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        raw = _decode_pdf_stream(m.group(1))
        for tm in re.finditer(rb"\((?:\\.|[^\\)])*\)\s*Tj", raw):
            s = tm.group(0)
            s = s[s.find(b"(") + 1:s.rfind(b")")]
            pieces.append(_unescape_pdf_string(s))
        for tm in re.finditer(rb"\[(.*?)\]\s*TJ", raw, re.S):
            inner = tm.group(1)
            parts = re.findall(rb"\((?:\\.|[^\\)])*\)", inner)
            pieces.append("".join(_unescape_pdf_string(p[1:-1]) for p in parts))
    if not pieces:
        return None
    text = " ".join(pieces)
    text = text.replace("\\)", ")").replace("\\(", "(")
    return [(1, text)]


def _unescape_pdf_string(b: bytes) -> str:
    try:
        b = b.replace(b"\\n", b"\n").replace(b"\\r", b"\r").replace(b"\\t", b"\t")
        b = b.replace(b"\\(", b"(").replace(b"\\)", b")").replace(b"\\\\", b"\\")
        return b.decode("latin-1")
    except Exception:
        return ""


def _ocr_hint(path: Path):
    exe = shutil.which("pdftoppm")
    return bool(exe)


def extract_pages(path: str | Path) -> dict:
    path = Path(path)
    info = {
        "path": str(path),
        "kind": "pdf" if path.suffix.lower() == ".pdf" else "text",
        "extractor": None,
        "has_text_layer": False,
        "ocr_needed": False,
        "pages": [],
        "notes": [],
    }
    if not path.exists():
        info["notes"].append("input file does not exist")
        return info
    if path.suffix.lower() != ".pdf":
        raw = path.read_bytes()
        for enc in ("utf-8", "utf-8-sig", "latin-1"):
            try:
                text = raw.decode(enc)
                info["extractor"] = f"plain:{enc}"
                break
            except Exception:
                text = None
        if text is None:
            text = raw.decode("utf-8", "replace")
            info["extractor"] = "plain:replace"
        info["pages"] = [{"number": 1, "text": text}]
        info["has_text_layer"] = bool(text.strip())
        return info

    for name, fn in (
        ("pypdf", _try_pypdf),
        ("pymupdf", _try_fitz),
        ("pdfminer", _try_pdfminer),
        ("pdftotext", _try_pdftotext),
        ("minimal", _try_minimal),
    ):
        pages = fn(path)
        if pages is not None:
            info["extractor"] = name
            info["pages"] = [{"number": n, "text": t} for n, t in pages]
            break

    total_chars = sum(len(p["text"].strip()) for p in info["pages"])
    info["has_text_layer"] = total_chars >= 40 * max(1, len(info["pages"]))
    if not info["has_text_layer"]:
        info["ocr_needed"] = True
        info["notes"].append(
            "little or no embedded text found; document may be scanned. "
            "OCR is required before assertion extraction."
        )
        if _ocr_hint(path):
            info["notes"].append("pdftoppm is available; render pages and run an OCR tool.")
    if info["extractor"] == "minimal":
        info["notes"].append("minimal stdlib PDF fallback used; glyph mapping may be incomplete.")
    return info

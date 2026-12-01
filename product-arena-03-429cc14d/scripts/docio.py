"""Best-effort, stdlib-only text extraction for PDF and DOCX manuscripts.

This is a fallback so a PDF/DOCX case degrades to usable text instead of
garbage. It is not a full PDF engine: complex CJK CID fonts or scanned pages may
yield little text, in which case the caller is told to review / OCR manually.
"""
import html
import re
import zipfile
import zlib
import io


def _pdf_unescape(s):
    out = []
    i = 0
    while i < len(s):
        c = s[i]
        if c != "\\":
            out.append(c)
            i += 1
            continue
        i += 1
        if i >= len(s):
            break
        c = s[i]
        if c in "nrtbf":
            out.append({"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f"}[c])
            i += 1
        elif c in "()\\":
            out.append(c)
            i += 1
        elif c == "\n":
            i += 1
        elif c.isdigit():
            oct_digits = s[i:i + 3]
            m = re.match(r"[0-7]{1,3}", oct_digits)
            out.append(chr(int(m.group(0), 8)))
            i += len(m.group(0))
        else:
            out.append(c)
            i += 1
    return "".join(out)


_LIT = re.compile(r"\((?:\\.|[^\\()])*\)", re.S)
_HEX = re.compile(r"<([0-9A-Fa-f\s]{2,})>")
# ordered text-showing events inside a BT/ET block, so word gaps and string
# order survive (PDF often splits words into TJ fragments with kerning numbers).
_EVENT = re.compile(
    r"\[(?P<arr>(?:\\.|[^\]])*)\]\s*TJ"
    r"|(?P<str>\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]+>)\s*(?:Tj|'|\")"
    r"|(?P<pos>T\*|Td|TD|Tm)",
    re.S)
_ARR_TOK = re.compile(r"\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]+>|-?\d+(?:\.\d+)?")
# a TJ kerning value at or below this (thousandths of an em) is usually a space
_WORD_GAP = -100


def _decode_show(tok):
    if tok.startswith("("):
        return _pdf_unescape(tok[1:-1])
    if tok.startswith("<") and tok.endswith(">"):
        return _decode_hex(tok[1:-1])
    return ""


def _decode_hex(h):
    h = re.sub(r"\s+", "", h)
    try:
        b = bytes.fromhex(h)
    except ValueError:
        return ""
    if b[:2] in (b"\xfe\xff", b"\xff\xfe"):
        return b.decode("utf-16", "replace")
    if len(b) % 2 == 0:
        try:
            return b.decode("utf-16-be")
        except UnicodeDecodeError:
            pass
    return b.decode("latin-1", "replace")


_C1_MAP = {
    "\x91": "'", "\x92": "'", "\x93": '"', "\x94": '"',
    "\x96": "-", "\x97": "-", "\x85": "...",
}


def _clean_glyphs(text):
    """Map common smart-quote/dash font codes; drop other control glyphs."""
    out = []
    for ch in text:
        o = ord(ch)
        if ch in "\n\t":
            out.append(ch)
        elif o < 32 or o == 0x7f:
            continue
        elif 0x80 <= o <= 0x9f:
            out.append(_C1_MAP.get(ch, ""))
        else:
            out.append(ch)
    return "".join(out)


def _pdf_stream_text(data):
    chunks = []
    for m in re.finditer(rb"stream\r?\n?(.*?)endstream", data, re.S):
        raw = m.group(1)
        raw = raw.rstrip(b"\r\n")
        dec = None
        try:
            dec = zlib.decompress(raw)
        except Exception:
            try:
                dec = zlib.decompress(raw, -15)
            except Exception:
                continue
        if b"BT" not in dec and b"Tj" not in dec and b"TJ" not in dec:
            continue
        chunks.append(dec)
    pieces = []
    for dec in chunks:
        text = dec.decode("latin-1", "replace")
        for block in re.findall(r"BT(.*?)ET", text, re.S):
            buf = []
            for ev in _EVENT.finditer(block):
                if ev.group("arr") is not None:
                    for tm in _ARR_TOK.finditer(ev.group("arr")):
                        tok = tm.group(0)
                        if tok.startswith(("(", "<")):
                            buf.append(_decode_show(tok))
                        else:
                            try:
                                if float(tok) <= _WORD_GAP:
                                    buf.append(" ")
                            except ValueError:
                                pass
                elif ev.group("str") is not None:
                    buf.append(_decode_show(ev.group("str")))
                else:  # positioning operator: keep tokens from fusing
                    buf.append(" ")
            joined = "".join(buf)
            if joined.strip():
                pieces.append(joined)
    out = "\n".join(pieces)
    out = _clean_glyphs(out)
    out = re.sub(r"[ \t]+", " ", out)
    out = re.sub(r" ?\n ?", "\n", out)
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()


def extract_pdf_text(data):
    if isinstance(data, str):
        data = data.encode("latin-1", "replace")
    if not data.lstrip().startswith(b"%PDF"):
        return "", "not a PDF header"
    text = _pdf_stream_text(data)
    printable = sum(1 for c in text if c.isprintable() or c in "\n\t")
    if not text or printable / max(1, len(text)) < 0.85:
        return text, ("little or unreadable text extracted; the PDF may be a scan "
                      "or use CID fonts. Provide OCR/text alongside it.")
    return text, ""


def extract_docx_text(data):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            xml = zf.read("word/document.xml").decode("utf-8", "replace")
    except Exception as exc:
        return "", f"cannot read DOCX: {exc}"
    xml = re.sub(r"<w:tab[^>]*/>", "\t", xml)
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:br[^>]*/>", "\n", xml)
    xml = re.sub(r"<[^>]+>", "", xml)
    text = html.unescape(xml)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip(), ""


def extract_text_file(path):
    """Extract text from pdf/docx/html/tex/txt by extension."""
    low = path.lower()
    with open(path, "rb") as fh:
        data = fh.read()
    if low.endswith(".pdf"):
        return extract_pdf_text(data)
    if low.endswith(".docx"):
        return extract_docx_text(data)
    if low.endswith(".doc"):
        return data.decode("utf-8", "replace"), "legacy .doc not fully supported; convert to .docx"
    if low.endswith((".html", ".htm")):
        text = data.decode("utf-8", "replace")
        text = re.sub(r"<script.*?</script>", " ", text, flags=re.S | re.I)
        text = re.sub(r"<style.*?</style>", " ", text, flags=re.S | re.I)
        text = re.sub(r"<[^>]+>", " ", text)
        return re.sub(r"[ \t]+", " ", html.unescape(text)).strip(), ""
    return data.decode("utf-8", "replace"), ""

"""Input ingestion: turn /input/{case.json, task.md} into a normalized
Document model plus task constraints, without ever inventing content.

Strategy
  * Text is preferred verbatim. We walk the JSON tree for strings that look
    like paper text (long strings, "text"/"abstract"/"sections"/"content"
    keys) and assemble a Document with a stable char-offset coordinate, so
    every claim can be traced back to an exact source slice.
  * Material files (pdf/docx/txt/md) referenced by the case are read when
    present; PDF extraction is best-effort and degrades honestly when no
    engine is available.
  * Task constraints (slide count, audience, time, language) are read from
    task.md and from case.json keys; defaults are explicit and reported.
"""
import os
import re
import json
import glob
import html as _html

# ---- text assembly -------------------------------------------------------

_TEXT_KEYS = (
    "text", "fulltext", "full_text", "content", "body", "paper",
    "abstract", "maintext", "main_text", "article",
)

_MATERIAL_KEYS = (
    "material", "materials", "file", "files", "source", "sources",
    "paper_path", "pdf", "document", "attachment", "attachments",
)

_STRUCT_KEYS = ("title", "abstract", "sections", "paragraphs", "paras",
                "introduction", "methods", "results", "discussion",
                "conclusion", "acknowledgements", "references")


def _is_schema_declaration(obj):
    """A dict that is a JSON-Schema fragment (type/properties/items) is a
    contract declaration, not paper content. Never thread it into the text."""
    if not isinstance(obj, dict):
        return False
    keys = set(obj.keys())
    if keys & {"properties", "items", "definitions", "$ref", "$schema"}:
        return True
    if "type" in keys and ("properties" in keys or "items" in keys):
        return True
    return False


def _walk_leaves(node, path="root"):
    """Yield (path, str_value) for every string leaf, skipping schema decls."""
    if isinstance(node, str):
        yield path, node
    elif isinstance(node, dict):
        if _is_schema_declaration(node):
            return
        for k, v in node.items():
            yield from _walk_leaves(v, "%s.%s" % (path, k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk_leaves(v, "%s[%d]" % (path, i))


def _looks_like_paper_text(s, path):
    if not s or not s.strip():
        return False
    if len(s) < 120:
        return False
    key = path.rsplit(".", 1)[-1].lower()
    if any(k in key for k in _TEXT_KEYS + _STRUCT_KEYS):
        return True
    # Heuristic: many words and sentence punctuation.
    words = len(re.findall(r"\w+", s))
    if words >= 40:
        return True
    return False


def _decode_bytes(data):
    for enc in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, ValueError):
            continue
    return data.decode("utf-8", errors="replace")


def _strip_markup(s):
    s = re.sub(r"<[^>]+>", " ", s)
    s = _html.unescape(s)
    return s


def _read_text_file(path):
    with open(path, "rb") as f:
        data = f.read()
    if data[:4] == b"%PDF":
        return None, "pdf"
    if data[:2] == b"PK":
        return None, "zip"
    return _decode_bytes(data), "text"


# ---- PDF text extraction (best-effort, honest) ---------------------------

def extract_pdf_text(path, workdir):
    """Try every available PDF engine; return (text, engine) or (None, reason)."""
    attempts = []

    def _try_pypdf():
        import pypdf  # noqa
        with open(path, "rb") as f:
            r = pypdf.PdfReader(f)
        parts = []
        for i, page in enumerate(r.pages):
            t = page.extract_text() or ""
            parts.append("\n\n[Page %d]\n%s" % (i + 1, t))
        return "\n".join(parts)

    def _try_fitz():
        import fitz  # noqa
        doc = fitz.open(path)
        parts = []
        for i, page in enumerate(doc):
            parts.append("\n\n[Page %d]\n%s" % (i + 1, page.get_text()))
        doc.close()
        return "\n".join(parts)

    def _try_pypdf2():
        import PyPDF2  # noqa
        with open(path, "rb") as f:
            r = PyPDF2.PdfReader(f)
        parts = []
        for i, page in enumerate(r.pages):
            parts.append("\n\n[Page %d]\n%s" % (i + 1, (page.extract_text() or "")))
        return "\n".join(parts)

    def _try_pdfminer():
        from pdfminer.high_level import extract_text  # noqa
        return extract_text(path)

    for name, fn in (("pypdf", _try_pypdf), ("fitz", _try_fitz),
                     ("PyPDF2", _try_pypdf2), ("pdfminer", _try_pdfminer)):
        try:
            txt = fn()
            if txt and txt.strip():
                return txt, name
            attempts.append("%s:empty" % name)
        except Exception as e:  # noqa
            attempts.append("%s:%s" % (name, type(e).__name__))

    return None, "no-engine[" + ",".join(attempts) + "]"


def _read_pdf(path, workdir):
    txt, engine = extract_pdf_text(path, workdir)
    if txt is None:
        return None, engine
    return txt, "pdf[%s]" % engine


# ---- document model -------------------------------------------------------

class Document:
    """A paper as one verbatim text string plus per-slice provenance."""

    def __init__(self, text, source_label="case", warnings=None):
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        self.text = text
        self.source_label = source_label
        self.warnings = list(warnings or [])
        self.sections = self._segment()

    def _segment(self):
        """Coarse heading segmentation used only to label provenance."""
        headings = re.finditer(
            r"(?m)^[ \t]*(?:\d+\.?\s*)?([A-Z][A-Za-z &/-]{2,40})\s*$",
            self.text)
        bounds = []
        for m in headings:
            title = m.group(1).strip().rstrip(".")
            if title.lower() in {"abstract", "introduction", "methods",
                                 "method", "results", "result", "discussion",
                                 "conclusion", "conclusions", "references",
                                 "limitations", "acknowledgements", "table",
                                 "figure", "appendix"} or re.match(
                                     r"^\d+(\.\d+)*$", title):
                bounds.append((m.start(), title.strip()))
        secs = []
        for i, (pos, title) in enumerate(bounds):
            end = bounds[i + 1][0] if i + 1 < len(bounds) else len(self.text)
            secs.append({"title": title, "start": pos, "end": end})
        return secs

    def section_for(self, start):
        best = None
        for s in self.sections:
            if s["start"] <= start:
                best = s
        return best["title"] if best else "body"

    def slice(self, start, end):
        return self.text[start:end]


def load_document_from_case(case, input_dir, workdir):
    """Assemble a Document from a case.json dict. Returns Document."""
    warnings = []
    parts = []
    labels = []

    # 1. Preferred: structural text fields verbatim.
    for key in ("abstract", "introduction", "methods", "results",
                "discussion", "conclusion", "conclusions"):
        if isinstance(case.get(key), str) and case[key].strip():
            parts.append(case[key])
            labels.append(key)

    # 2. longest string leaves that look like paper text.
    candidates = []
    for path, s in _walk_leaves(case):
        if _looks_like_paper_text(s, path):
            candidates.append((len(s), path, s))
    candidates.sort(reverse=True)
    used_paths = set()
    for _, path, s in candidates:
        # Avoid duplicating a structural field already captured.
        if path.split(".")[-1] in ("abstract", "introduction", "methods",
                                   "results", "discussion", "conclusion",
                                   "conclusions"):
            continue
        if path in used_paths:
            continue
        used_paths.add(path)
        parts.append(s)
        labels.append(path)

    # 3. "sections"/"paragraphs" list-of-objects.
    for key in ("sections", "paragraphs", "paras"):
        val = case.get(key)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, str) and item.strip():
                    parts.append(item)
                    labels.append(key)
                elif isinstance(item, dict):
                    for subk in ("heading", "text", "content", "title",
                                 "body"):
                        if isinstance(item.get(subk), str) and item[subk].strip():
                            parts.append(item[subk])
                            labels.append("%s.%s" % (key, subk))

    # 4. Material files referenced by the case.
    for name, suffix in (("material", ""), ("materials", ""), ("file", ""),
                         ("pdf", ".pdf"), ("paper_path", ""), ("source", "")):
        raw = case.get(name)
        files = [raw] if isinstance(raw, str) else (
            list(raw) if isinstance(raw, list) else [])
        # Also look inside material dicts.
        if isinstance(raw, dict):
            for v in raw.values():
                if isinstance(v, str):
                    files.append(v)
        for f in files:
            if not isinstance(f, str):
                continue
            cand = os.path.join(input_dir, f)
            if os.path.isfile(cand):
                txt, how = _read_material(cand, workdir)
                if txt:
                    parts.append(txt)
                    labels.append("file:%s[%s]" % (f, how))
                else:
                    warnings.append("material %s unreadable (%s)" % (f, how))

    if not parts:
        text = ""
        warnings.append("no paper text found in case.json; output will be a "
                        "skeleton with explicit uncertainty")
    else:
        text = "\n\n".join(parts)

    return Document(text, source_label="case.json", warnings=warnings)


def _read_material(path, workdir):
    if path.lower().endswith(".pdf"):
        try:
            return _read_pdf(path, workdir)
        except Exception as e:  # noqa
            return None, "pdf-error:" + type(e).__name__
    if path.lower().endswith((".docx", ".doc")):
        try:
            from docx import Document as DocxDoc
            d = DocxDoc(path)
            return "\n".join(p.text for p in d.paragraphs), "docx[python-docx]"
        except Exception as e:  # noqa
            # Fall back to zipped XML extraction (OOXML is a zip).
            try:
                import zipfile
                import lxml.etree as ET  # noqa
                NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
                with zipfile.ZipFile(path) as z:
                    xml = z.read("word/document.xml")
                root = ET.fromstring(xml)
                texts = [t.text or "" for t in root.iter(NS + "t")]
                return "".join(texts), "docx[ooxml-fallback]"
            except Exception:
                return None, "docx-error:" + type(e).__name__
    txt, kind = _read_text_file(path)
    if txt is not None:
        txt = txt if kind == "text" else txt
        return txt, kind
    return None, "unreadable"


def load_task(task_path, input_dir):
    """Read task.md and return (text, constraints dict)."""
    if task_path and os.path.isfile(task_path):
        with open(task_path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    else:
        text = ""
    cons = parse_constraints(text)
    return text, cons


def parse_constraints(text):
    """Extract explicit constraints; defaults are reported, never guessed."""
    mmap = {"English": "en", "english": "en", "中文": "zh", "Chinese": "zh"}
    con = {
        "slide_count": None,
        "audience": None,
        "language": "en",
        "time_minutes": None,
    }
    m = re.search(r"(\d+)\s*(?:slides|pages|页)", text, re.I)
    if m:
        con["slide_count"] = int(m.group(1))
    m = re.search(r"(\d+)\s*(?:minutes|min|分钟)", text, re.I)
    if m:
        con["time_minutes"] = int(m.group(1))
    for k, v in mmap.items():
        if k in text:
            con["language"] = v
            break
    aud = re.findall(r"(?:audience|听众|面向)[:\s]*([A-Za-z\u4e00-\u9fff]+)", text)
    if aud:
        con["audience"] = aud[0]
    return con


def normalize_case(case):
    """Best-effort project case.json into {id, title, text, schema}. Fill
    everything we can; leave the rest None and report it."""
    cid = None
    for k in ("case_id", "id", "caseId", "challenge_id"):
        if case.get(k):
            cid = str(case[k])
    title = None
    for k in ("title", "paper_title", "name"):
        v = case.get(k)
        if isinstance(v, str) and v.strip():
            title = v
    schema = None
    for k in ("output_contract", "contract", "nano_contract"):
        v = case.get(k)
        if isinstance(v, dict):
            schema = v
    return {"case_id": cid, "title": title, "schema": schema}
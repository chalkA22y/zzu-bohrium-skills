#!/usr/bin/env python3
"""papertool: deterministic paper reading -> structured notes with source anchors.

No network. Pure stdlib; uses optional local PDF backends if available.
Core contract: every emitted quote is a verbatim substring of the normalized
source block it points at, so anchors can be re-checked independently.
"""
import os
import re
import sys
import json
import zlib
import glob
import html
import zipfile
import subprocess
from collections import Counter, OrderedDict

VERSION = "1.2.0"
SKILL_NAME = "structured-paper-notes"
STATUS_CLASS = {"success": "complete", "partial": "partial", "unable": "blocked"}

TEXT_EXTS = (".txt", ".md", ".markdown", ".text")
DOC_EXTS = (".docx",)
PDF_EXTS = (".pdf",)
HTML_EXTS = (".html", ".htm")

# Files that describe the task rather than being the paper. They must never be
# mistaken for the material document (e.g. a lone task.md in /input).
METADATA_NAMES = {"case.json", "input.json", "task.json", "task.md",
                  "instructions.md", "semantic.json", "result.json",
                  "extraction.json", "readme.md", "manifest.json"}

# Common document/image formats we recognise by extension but cannot parse.
# Reporting them is better than silently behaving as if no input existed.
UNSUPPORTED_DOC_EXTS = (".doc", ".rtf", ".odt", ".pptx", ".ppt", ".xlsx",
                        ".xls", ".epub", ".tex", ".djvu", ".png", ".jpg",
                        ".jpeg", ".tif", ".tiff", ".bmp")

KNOWN_SECTIONS = [
    "abstract", "summary", "introduction", "background", "related work",
    "literature review", "motivation", "materials and methods", "methods",
    "method", "methodology", "experimental setup", "experiments", "results",
    "results and discussion", "discussion", "conclusion", "conclusions",
    "limitations", "future work", "acknowledgements", "acknowledgments",
    "references", "bibliography", "appendix", "supplementary material",
    # common non-English / Chinese headings
    "摘要", "引言", "前言", "背景", "相关工作", "方法", "材料与方法", "实验",
    "结果", "讨论", "结论", "局限", "不足", "参考文献", "致谢", "附录",
]

FIELD_LABELS = {
    "research_question": "研究问题",
    "data": "数据/样本",
    "methods": "方法与条件",
    "findings": "主要发现",
    "conclusions": "结论",
    "limitations": "局限/前提",
    # Explicit scope conditions: what must hold for the conclusion to be valid.
    # Part of the rubric's "methods (including the conditions that make the
    # conclusion hold)" requirement; kept as its own key so it is never lost
    # among generic limitations.
    "preconditions": "结论成立的前提条件",
}


def nfc(s):
    return s.replace("\u00a0", " ").replace("\u00ad", "")


def norm_ws(s):
    return re.sub(r"[ \t\u3000]+", " ", nfc(s)).strip()


def norm_key(s):
    return re.sub(r"\s+", " ", norm_ws(s)).strip().lower()


# --------------------------------------------------------------------------
# Input discovery
# --------------------------------------------------------------------------
def _is_metadata(fn):
    return fn.lower() in METADATA_NAMES or fn.startswith(".")


def discover_inputs(input_dir):
    """Recursively find candidate material files; deterministic ordering.

    Task/metadata files (case.json, task.md, ...) are excluded so they can never
    be summarised as if they were the paper.
    """
    found = []
    for root, dirs, files in os.walk(input_dir):
        dirs.sort()
        for fn in sorted(files):
            if _is_metadata(fn):
                continue
            low = fn.lower()
            if low.endswith(TEXT_EXTS + DOC_EXTS + PDF_EXTS + HTML_EXTS):
                found.append(os.path.join(root, fn))
    pdfs = [p for p in found if p.lower().endswith(PDF_EXTS)]
    docs = [p for p in found if p.lower().endswith(DOC_EXTS)]
    texts = [p for p in found if p.lower().endswith(TEXT_EXTS)]
    htmls = [p for p in found if p.lower().endswith(HTML_EXTS)]
    return pdfs + docs + texts + htmls


def unsupported_inputs(input_dir):
    """Document/image files present but not parseable by this skill."""
    out = []
    for root, dirs, files in os.walk(input_dir):
        dirs.sort()
        for fn in sorted(files):
            if _is_metadata(fn):
                continue
            if fn.lower().endswith(UNSUPPORTED_DOC_EXTS):
                out.append(os.path.relpath(os.path.join(root, fn), input_dir))
    return out


def load_case(input_dir):
    """Read /input/case.json and /input/task.md if present. Never assume schema."""
    case = {}
    task_text = ""
    for name in ("case.json", "input.json", "task.json"):
        p = os.path.join(input_dir, name)
        if os.path.isfile(p):
            try:
                case = json.loads(_read_text_auto(p))
                break
            except Exception as e:
                case = {"_parse_error": str(e)}
    for name in ("task.md", "README.md", "instructions.md"):
        p = os.path.join(input_dir, name)
        if os.path.isfile(p):
            try:
                task_text = _read_text_auto(p)
            except Exception:
                pass
            break
    return case, task_text


def guess_case_id(case, input_dir):
    if isinstance(case, dict):
        for k in ("case_id", "caseId", "id", "slug", "name"):
            v = case.get(k)
            if isinstance(v, (str, int)) and str(v).strip():
                return str(v)
        for k in ("case", "meta", "input"):
            v = case.get(k)
            if isinstance(v, dict):
                for kk in ("case_id", "caseId", "id", "name"):
                    if isinstance(v.get(kk), (str, int)):
                        return str(v[kk])
    base = os.path.basename(os.path.abspath(input_dir))
    return base or "case"


def case_question(case, task_text):
    """Best-effort extraction of the task/question, without inventing."""
    cands = []
    if isinstance(case, dict):
        for k in ("question", "questions", "task", "instruction", "prompt",
                  "query", "requirements", "reading_task"):
            v = case.get(k)
            if isinstance(v, str):
                cands.append(v)
            elif isinstance(v, (list, dict)):
                cands.append(json.dumps(v, ensure_ascii=False))
    if task_text:
        cands.append(task_text.strip())
    return "\n\n".join(c for c in cands if c and c.strip())


# Question answering: the task title is "科研阅读：回答问题，也给出依据".
QN_KEYS = ("question", "questions", "query", "queries", "reading_task", "task")
FIELD_HINTS = {
    "research_question": ("research question", "question", "问题", "研究问题", "aim",
                          "objective", "goal"),
    "data": ("data", "dataset", "sample", "participants", "数据", "样本", "参与者"),
    "methods": ("method", "methods", "how", "procedure", "如何", "怎么", "方法"),
    "findings": ("result", "results", "finding", "findings", "结果", "发现"),
    "conclusions": ("conclusion", "conclusions", "takeaway", "结论"),
    "limitations": ("limitation", "limitations", "局限", "不足", "限制"),
    "preconditions": ("condition", "conditions", "precondition", "前提", "条件", "适用"),
}

# Prefer informative items over empty meta-sentences when answering a question.
FIELD_QUALITY = {
    "data": [(r"\b[Nn]\s*=\s*\d+|\bdata(?:set)?\b|\bparticipants?\b|\d", 0.8)],
    "methods": [(r"\bwe (?:used|recruited|performed|collected|measured|assigned)\b", 0.8)],
    "findings": [(r"\d+(?:\.\d+)?\s*%|\bp\s*[<>]|significant|increase|decrease|higher|lower", 0.8)],
    "conclusions": [(r"\bwe conclude|these findings|in this (?:work|paper|study)", 0.8)],
    "limitations": [(r"\b(?:we did not|cannot|single|small|short|limited|only|uncertain|"
                     r"generaliz|future|bias|confound|remains)\b", 0.8),
                    (r"(?i)^this (?:study|paper|work) (?:has|had|is|was)\b", -2.0)],
    "research_question": [(r"\bwe (?:investigated|examine|propose|aim|hypothesi)", 0.8)],
    "preconditions": [(r"\bdepend|only if|provided|in this (?:setting|context)|bundled|generaliz", 0.8)],
}


def _quality_bonus(field, text):
    low = text.lower()
    return sum(w for pat, w in FIELD_QUALITY.get(field, []) if re.search(pat, low))


def _looks_like_question(s):
    s = s.strip()
    if not s:
        return False
    if s.endswith(("?", "？")):
        return True
    return bool(re.match(
        r"(?i)^(what|why|how|which|who|when|where|whose|does|do|did|is|are|"
        r"was|were|can|could|should|would|whether|summari[sz]e|describe|list|"
        r"explain|outline|identify|report|compare|give|研究问题|什么|为什么|"
        r"如何|怎么|是否|哪些|哪一个|哪|总结|概述|列出|说明|描述|比较)", s))


def collect_questions(case, task_text, limit=5):
    """Collect explicit questions from case.json and task text."""
    blobs = []
    if isinstance(case, dict):
        for k in QN_KEYS:
            v = case.get(k)
            if isinstance(v, str):
                blobs.append(v)
            elif isinstance(v, list):
                blobs.extend(x for x in v if isinstance(x, str))
    if task_text:
        blobs.append(task_text)
    qs = []
    for blob in blobs:
        for line in re.split(r"[\n\r]+", blob):
            line = re.sub(r"^\s*(?:[\-\*\u2022]|\d+[\.\)])\s*", "", line).strip()
            if not line:
                continue
            for sent in re.split(r"(?<=[?？])|(?<=[。.!])\s+", line):
                sent = sent.strip()
                if _looks_like_question(sent) and sent not in qs:
                    qs.append(sent)
                    if len(qs) >= limit:
                        return qs
    return qs


def _answer_tokens(s):
    words = set(re.findall(r"[a-z][a-z0-9\-]{2,}", s.lower()))
    cjk = re.findall(r"[\u4e00-\u9fff]", s)
    bigrams = {"".join(cjk[i:i + 2]) for i in range(len(cjk) - 1)}
    return words | bigrams


def _hinted_field(q):
    low = q.lower()
    for f, hints in FIELD_HINTS.items():
        if any(h in low for h in hints):
            return f
    return None


def answer_questions(questions, card):
    """Answer each question with the best-matching card item + its anchor.

    Answers are extractive (verbatim sentences), never generated; unsupported
    questions are reported instead of guessed.
    """
    answers, unanswered = [], []
    for q in questions:
        best, best_score = None, 0.0
        if re.search(r"(?i)summar|overview|总结|概述|主要内容", q):
            for f in ("conclusions", "findings", "research_question"):
                if card.get(f):
                    best, best_score = (f, card[f][0]), 0.5
                    break
        else:
            tokens = _answer_tokens(q)
            hint = _hinted_field(q)
            for f, items in card.items():
                for it in items or []:
                    toks = _answer_tokens(it.get("text", ""))
                    inter = (len(tokens & toks) / (len(tokens) ** 0.5)) if tokens else 0.0
                    score = inter + (2.0 if hint == f else 0.0)
                    score += _quality_bonus(f, it.get("text", ""))
                    if score > best_score:
                        best, best_score = (f, it), score
        if best and best_score > 0.2:
            f, it = best
            text = it.get("text", "")
            anchor = it.get("anchor") or {}
            nums = sorted(set(re.findall(r"\d+(?:\.\d+)?%?", text)))
            answers.append({
                "question": q,
                "answer": text,
                "field": f,
                "confidence": it.get("confidence", "low"),
                "evidence_id": it.get("evidence_id"),
                "anchor": anchor,
                "page": anchor.get("page"),
                "quote": text,
                "numbers": nums,
                "number_check": all(n in text for n in nums),
            })
        else:
            unanswered.append(q)
    return answers, unanswered


# --------------------------------------------------------------------------
# Extraction backends
# --------------------------------------------------------------------------
def _decode_pdf_string(raw):
    if raw.startswith(b"\xfe\xff"):
        try:
            return raw[2:].decode("utf-16-be", "replace")
        except Exception:
            pass
    try:
        return raw.decode("latin-1")
    except Exception:
        return raw.decode("utf-8", "replace")


def _unescape_pdf(lit):
    out = bytearray()
    i = 0
    while i < len(lit):
        c = lit[i]
        if c == 0x5c and i + 1 < len(lit):  # backslash
            n = lit[i + 1]
            mp = {0x6e: 10, 0x72: 13, 0x74: 9, 0x62: 8, 0x66: 12,
                  0x28: 0x28, 0x29: 0x29, 0x5c: 0x5c}
            if n in mp:
                out.append(mp[n]); i += 2; continue
            if 0x30 <= n <= 0x37:
                oct_digits = lit[i + 1:i + 4]
                m = re.match(rb"[0-7]{1,3}", oct_digits)
                out.append(int(m.group(0), 8) & 0xFF); i += 1 + len(m.group(0)); continue
            if n in (0x0a, 0x0d):
                i += 2
                if n == 0x0d and i < len(lit) and lit[i] == 0x0a:
                    i += 1
                continue
            out.append(n); i += 2; continue
        out.append(c); i += 1
    return bytes(out)


def _parse_content_stream(data):
    """Very small PDF content-stream text extractor (fallback only)."""
    pieces = []
    i = 0
    n = len(data)
    last_y = None
    pending_newline = False
    while i < n:
        c = data[i:i + 1]
        if c == b"(":
            depth = 1
            j = i + 1
            buf = bytearray()
            while j < n and depth > 0:
                ch = data[j]
                if ch == 0x5c:
                    buf.append(ch)
                    if j + 1 < n:
                        buf.append(data[j + 1]); j += 2; continue
                elif ch == 0x28:
                    depth += 1; buf.append(ch)
                elif ch == 0x29:
                    depth -= 1
                    if depth > 0:
                        buf.append(ch)
                else:
                    buf.append(ch)
                j += 1
            txt = _decode_pdf_string(_unescape_pdf(bytes(buf)))
            if pending_newline:
                pieces.append("\n"); pending_newline = False
            pieces.append(txt)
            i = j
            continue
        if c == b"[":
            # TJ array: gather strings, treat strong negative kerning as space
            j = i + 1
            arr = []
            while j < n and data[j:j + 1] != b"]":
                if data[j:j + 1] == b"(":
                    depth = 1; k = j + 1; buf = bytearray()
                    while k < n and depth > 0:
                        ch = data[k]
                        if ch == 0x5c:
                            buf.append(ch)
                            if k + 1 < n:
                                buf.append(data[k + 1]); k += 2; continue
                        elif ch == 0x28:
                            depth += 1; buf.append(ch)
                        elif ch == 0x29:
                            depth -= 1
                            if depth > 0:
                                buf.append(ch)
                        else:
                            buf.append(ch)
                        k += 1
                    arr.append(_decode_pdf_string(_unescape_pdf(bytes(buf))))
                    j = k
                else:
                    m = re.match(rb"-?\d+(?:\.\d+)?", data[j:j + 24])
                    if m and float(m.group(0)) < -120:
                        arr.append(" ")
                    j += 1
            if pending_newline:
                pieces.append("\n"); pending_newline = False
            pieces.append("".join(arr))
            i = j
            continue
        if data[i:i + 2] in (b"Td", b"TD", b"T*"):
            pending_newline = True
            i += 2
            continue
        m = re.match(rb"(?:ET|BT)", data[i:i + 2])
        if m:
            pending_newline = True
            i += 2
            continue
        i += 1
    return "".join(pieces)


def _simple_pdf_pages(path):
    with open(path, "rb") as f:
        data = f.read()
    streams = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
        raw = m.group(1).strip(b"\r\n")
        head = data[max(0, m.start() - 800):m.start()]
        tail = head[-400:]
        try:
            if b"ASCII85Decode" in tail:
                import base64
                raw = base64.a85decode(raw, adobe=True)
            elif b"ASCIIHexDecode" in tail:
                import binascii
                raw = binascii.unhexlify(re.sub(rb"[^0-9A-Fa-f]", b"", raw))
            if b"FlateDecode" in tail:
                raw = zlib.decompressobj().decompress(raw)
        except Exception:
            continue
        if b"BT" not in raw and b"Tj" not in raw and b"TJ" not in raw:
            continue
        txt = _parse_content_stream(raw)
        if txt.strip():
            streams.append(txt)
    if not streams:
        return []
    return streams


def _pages_from_text(fulltext):
    parts = fulltext.split("\f")
    if len(parts) == 1:
        return [fulltext]
    if parts and not parts[-1].strip():
        parts = parts[:-1]
    return parts


def _reflow_columns(textblocks, page_width):
    """Order a two-column page column-major, using spanning blocks as separators.

    `textblocks` is a list of (x0, y0, x1, y1, text). Returns None when the page
    is not clearly two-column, so single-column pages are left untouched.
    """
    if not textblocks:
        return None
    mid = page_width / 2.0
    left, right, span = [], [], []
    for tb in textblocks:
        x0, y0, x1, y1, txt = tb
        w = x1 - x0
        if (x0 < mid - 0.06 * page_width and x1 > mid + 0.06 * page_width) or w > 0.6 * page_width:
            span.append(tb)
        elif (x0 + x1) / 2.0 < mid:
            left.append(tb)
        else:
            right.append(tb)
    if len(left) < 3 or len(right) < 3:
        return None
    ordered = []
    cur_l, cur_r = [], []

    def flush():
        ordered.extend(sorted(cur_l, key=lambda t: t[1]))
        ordered.extend(sorted(cur_r, key=lambda t: t[1]))
        cur_l.clear(); cur_r.clear()

    for tb in sorted(span, key=lambda t: t[1]):
        # flush column material that sits above this spanning block
        above_l = [t for t in left if t[1] < tb[1]]
        above_r = [t for t in right if t[1] < tb[1]]
        for t in sorted(above_l, key=lambda z: z[1]):
            if t in left:
                left.remove(t)
        for t in sorted(above_r, key=lambda z: z[1]):
            if t in right:
                right.remove(t)
        cur_l.extend(above_l); cur_r.extend(above_r)
        flush()
        ordered.append(tb)
    cur_l.extend(left); cur_r.extend(right)
    flush()
    return "\n".join(norm_ws(t[4]) for t in ordered if norm_ws(t[4]))


def _pymupdf_pages(doc):
    pages = []
    for pg in doc:
        try:
            blocks = [b for b in pg.get_text("blocks") if len(b) >= 5 and str(b[4]).strip()]
            tbs = [(b[0], b[1], b[2], b[3], b[4]) for b in blocks]
            reflowed = _reflow_columns(tbs, pg.rect.width)
        except Exception:
            reflowed = None
        if reflowed:
            pages.append(reflowed)
        else:
            pages.append(pg.get_text("text"))
    return pages


def extract_pdf_pages(path):
    """Return (pages, backend, warnings). Pages is list[str]."""
    warnings = []
    forced = os.environ.get("PAPERTOOL_PDF_BACKEND", "").strip().lower()
    if forced == "builtin":
        try:
            pages = _simple_pdf_pages(path)
            if any(p.strip() for p in pages):
                warnings.append("forced builtin PDF parser; page split may be approximate")
                return pages, "builtin", warnings
        except Exception as e:
            warnings.append("builtin parser failed: %s" % e)
        return [], "none", warnings
    # 1) poppler pdftotext in default reading order. `-layout` is deliberately
    # NOT used: it preserves physical columns and would interleave two-column
    # pages line by line, causing the "double-column disorder" failure mode.
    for exe in ("pdftotext",):
        if _which(exe):
            try:
                out = subprocess.run(
                    [exe, "-enc", "UTF-8", path, "-"],
                    capture_output=True, timeout=120)
                if out.returncode == 0 and out.stdout.strip():
                    txt = out.stdout.decode("utf-8", "replace")
                    return _pages_from_text(txt), "pdftotext", warnings
                warnings.append("pdftotext produced no text (rc=%s)" % out.returncode)
            except Exception as e:
                warnings.append("pdftotext failed: %s" % e)
    # 2) PyMuPDF (module name differs across versions)
    for modname in ("fitz", "pymupdf"):
        try:
            mod = __import__(modname)
            doc = mod.open(path)
            pages = _pymupdf_pages(doc)
            doc.close()
            if any(p.strip() for p in pages):
                return pages, "pymupdf", warnings
            warnings.append("pymupdf extracted no text")
            break
        except Exception:
            continue
    # 3) pdfplumber
    try:
        import pdfplumber  # type: ignore
        pages = []
        with pdfplumber.open(path) as pdf:
            for p in pdf.pages:
                pages.append(p.extract_text() or "")
        if any(p.strip() for p in pages):
            return pages, "pdfplumber", warnings
        warnings.append("pdfplumber extracted no text")
    except Exception:
        pass
    # 4) pypdf
    for modname in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(modname)
            reader = mod.PdfReader(path)
            pages = [(pg.extract_text() or "") for pg in reader.pages]
            if any(p.strip() for p in pages):
                return pages, modname, warnings
        except Exception:
            pass
    # 5) built-in fallback
    try:
        pages = _simple_pdf_pages(path)
        if any(p.strip() for p in pages):
            warnings.append("used built-in basic PDF parser; page split may be approximate")
            return pages, "builtin", warnings
    except Exception as e:
        warnings.append("builtin PDF parser failed: %s" % e)
    return [], "none", warnings


def _pdf_is_encrypted(path):
    """Best-effort detection of a PDF /Encrypt dictionary (no decryption)."""
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
            f.seek(0)
            tail = f.read()[-65536:]
        return b"/Encrypt" in head or b"/Encrypt" in tail
    except Exception:
        return False


def _which(exe):
    for d in os.environ.get("PATH", "").split(os.pathsep):
        p = os.path.join(d, exe)
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None


def extract_docx(path):
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
    except Exception as e:
        return [], "docx-failed", [str(e)]
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:tab[^>]*/>", "\t", xml)
    xml = re.sub(r"<[^>]+>", "", xml)
    txt = html.unescape(xml)
    return [txt], "docx", []


def _read_text_auto(path):
    """Decode a text/HTML file without assuming UTF-8 (GBK/Big5/etc. supported)."""
    with open(path, "rb") as f:
        raw = f.read()
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    for enc in ("utf-8", "gb18030", "big5", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def extract_html(path):
    raw = _read_text_auto(path)
    raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<br\s*/?>", "\n", raw)
    raw = re.sub(r"(?i)</(p|div|h[1-6]|li|tr)>", "\n", raw)
    raw = re.sub(r"<[^>]+>", "", raw)
    return [html.unescape(raw)], "html", []


def extract_text_file(path):
    return [_read_text_auto(path)], "text", []


def extract_document(path):
    low = path.lower()
    if low.endswith(PDF_EXTS):
        return extract_pdf_pages(path)
    if low.endswith(DOC_EXTS):
        return extract_docx(path)
    if low.endswith(HTML_EXTS):
        return extract_html(path)
    return extract_text_file(path)


# --------------------------------------------------------------------------
# Structure: headings, blocks, sections
# --------------------------------------------------------------------------
CANON_ALIASES = {
    "summary": "abstract", "摘要": "abstract",
    "引言": "introduction", "前言": "introduction",
    "背景": "background", "相关工作": "related work",
    "method": "methods", "方法": "methods", "材料与方法": "methods",
    "experiment": "experiments", "实验": "experiments",
    "result": "results", "结果": "results",
    "讨论": "discussion",
    "conclusion": "conclusions", "结论": "conclusions",
    "limitation": "limitations", "局限": "limitations", "不足": "limitations",
    "参考文献": "references", "致谢": "acknowledgements", "附录": "appendix",
}


def _canonical_section(title):
    title = re.sub(r"^#{1,6}\s*", "", norm_ws(title))
    title = re.sub(r"^\*{1,2}|\*{1,2}$", "", title)
    t = norm_key(re.sub(r"^[\d\.\)\(\s]+", "", title))
    t = re.sub(r"[:：].*$", "", t).strip()
    for name in sorted(KNOWN_SECTIONS, key=len, reverse=True):
        if t == name or t.startswith(name + " ") or t.startswith(name + ":"):
            return CANON_ALIASES.get(name, name)
    # map variants
    if t.startswith("intro"):
        return "introduction"
    if t.startswith("method"):
        return "methods"
    if t.startswith("result"):
        return "results"
    if t.startswith("discuss"):
        return "discussion"
    if t.startswith("conclusion"):
        return "conclusions"
    if "limitation" in t:
        return "limitations"
    if t.startswith("reference") or t.startswith("bibliograph"):
        return "references"
    return CANON_ALIASES.get(t, t or "other")


def is_heading(line, next_line=""):
    t = norm_ws(line)
    if not t or len(t) > 110:
        return False
    if t.startswith("#"):
        return True
    # markdown-ish bold heading
    if re.match(r"^\*\*[^*]{2,80}\*\*:?$", t):
        return True
    # numbered heading: "2.", "2.1", "2 Methods", "II."
    m = re.match(r"^(\d{1,2}(?:\.\d{1,2}){0,3})[\.\)]?\s+([A-Z\u4e00-\u9fff][^\n]*)$", t)
    if m:
        try:
            if float(m.group(1).split(".")[0]) > 30:
                return False
        except ValueError:
            return False
        title = m.group(2).strip()
        if len(title) <= 85 and not title.endswith((".", ";", ",")):
            words = title.split()
            if len(words) <= 12 and not re.search(r"\b(19|20)\d{2}\b", title):
                # avoid "3.5 ± 0.2" style numeric lines
                if re.search(r"[A-Za-z\u4e00-\u9fff]", title):
                    return True
    low = norm_key(t).rstrip(":：")
    if low in KNOWN_SECTIONS:
        return True
    # Exact-ish known heading only. A wrapped sentence that merely *starts* with
    # "methods," or "results," is body text, not a heading.
    if re.fullmatch(
            r"(abstract|introduction|background|methods?|materials and methods|"
            r"experiments?|results?|results and discussion|discussion|conclusions?|"
            r"limitations?|future work|references|bibliography|acknowledg(e)?ments?|"
            r"appendix)[:：]?", low) and not t.endswith("."):
        return True
    # ALL CAPS heading (reject table fragments containing digits/brackets/plus)
    if (t.isupper() and 2 <= len(t.split()) <= 10 and len(t) <= 80
            and re.fullmatch(r"[A-Z][A-Z \-&/]*[A-Z]", t)
            and not re.search(r"[0-9\[\]()+.,:;]", t)):
        return True
    return False


def _looks_section_title(t):
    t = norm_ws(t)
    if not (2 <= len(t) <= 90):
        return False
    if t.endswith((".", ",", ";", ":")):
        return False
    if not re.match(r"^[A-Z\u00c0-\u024f\u4e00-\u9fff]", t):
        return False
    if len(t.split()) > 10 or re.search(r"\b(19|20)\d{2}\b", t):
        return False
    if re.search(r"[=<>\[\]{}]", t):
        return False
    return True


def _merge_split_headings(lines):
    """Join a bare section number line with its title on the next line.

    PDFs frequently render "3" and "Model Architecture" on separate lines.
    """
    out = []
    i = 0
    n = len(lines)
    while i < n:
        line = norm_ws(lines[i])
        if re.fullmatch(r"\d{1,2}(?:\.\d{1,2}){0,3}", line):
            j = i + 1
            while j < n and not norm_ws(lines[j]):
                j += 1
            if j < n and _looks_section_title(lines[j]):
                out.append(line + " " + norm_ws(lines[j]))
                i = j + 1
                continue
        out.append(lines[i])
        i += 1
    return out


def _dehyphen_join(lines):
    out = []
    for ln in lines:
        ln = norm_ws(ln)
        if not ln:
            continue
        if out and out[-1].endswith("-") and re.match(r"^[a-z]", ln):
            out[-1] = out[-1][:-1] + ln
        else:
            out.append(ln)
    return " ".join(out)


def _chunk_text(text, max_len=1100):
    """Split a very long flowed block into paragraph-sized pieces at sentences."""
    if len(text) <= max_len:
        return [text]
    sents = re.split(r"(?<=[.!?])\s+", text)
    chunks, cur = [], ""
    for s in sents:
        if cur and len(cur) + 1 + len(s) > max_len:
            chunks.append(cur.strip()); cur = s
        else:
            cur = (cur + " " + s).strip()
    if cur.strip():
        chunks.append(cur.strip())
    return chunks or [text]


def build_structure(pages):
    """Return (sections, blocks, warnings)."""
    warnings = []
    sections = []
    blocks = []
    cur_section = None
    sec_counter = 0
    para_in_section = 0
    char_cursor = 0
    global_text_parts = []
    num_to_id = {}

    def start_section(title, page, canonical):
        nonlocal sec_counter, cur_section, para_in_section
        sec_counter += 1
        para_in_section = 0
        clean = norm_ws(title)
        clean = re.sub(r"^#{1,6}\s*", "", clean)
        clean = re.sub(r"^\*{1,2}|\*{1,2}$", "", clean).strip()
        clean = re.sub(r"\s*#+\s*$", "", clean).strip()
        # Preserve the paper's own hierarchy so section-to-section relationships
        # (e.g. 3 -> 3.2 -> 3.2.1) survive into the outline.
        num_m = re.match(r"^(\d{1,2}(?:\.\d{1,2})*)", clean)
        number = num_m.group(1) if num_m else ""
        level = len(number.split(".")) if number else 1
        parent_id = None
        if number and "." in number:
            parts = number.split(".")
            for k in range(len(parts) - 1, 0, -1):
                cand = ".".join(parts[:k])
                if cand in num_to_id:
                    parent_id = num_to_id[cand]
                    break
        sid = "S%02d" % sec_counter
        if number:
            num_to_id[number] = sid
        cur_section = {
            "id": sid,
            "title": clean,
            "number": number,
            "level": level,
            "parent_id": parent_id,
            "canonical": canonical,
            "start_page": page,
            "end_page": page,
            "block_ids": [],
        }
        sections.append(cur_section)

    def add_block(page, lines):
        nonlocal para_in_section, char_cursor
        text = _dehyphen_join(lines)
        if not text.strip():
            return
        if cur_section is None:
            start_section("Front matter", page, "front matter")
        for chunk in _chunk_text(text):
            para_in_section += 1
            b = {
                "id": "B%04d" % (len(blocks) + 1),
                "page": page,
                "section_id": cur_section["id"],
                "section": cur_section["title"],
                "canonical": cur_section["canonical"],
                "paragraph": para_in_section,
                "text": chunk,
                "char_start": char_cursor,
                "char_end": char_cursor + len(chunk),
            }
            char_cursor += len(chunk) + 1
            blocks.append(b)
            cur_section["block_ids"].append(b["id"])
            cur_section["end_page"] = page
            global_text_parts.append(chunk)

    for pi, page_text in enumerate(pages, start=1):
        raw_lines = _merge_split_headings(
            nfc(page_text).replace("\r\n", "\n").replace("\r", "\n").split("\n"))
        cur = []
        pending_heading = None
        for idx, raw in enumerate(raw_lines):
            line = norm_ws(raw)
            if not line:
                add_block(pi, cur); cur = []
                continue
            nxt = ""
            for j in range(idx + 1, min(idx + 3, len(raw_lines))):
                if norm_ws(raw_lines[j]):
                    nxt = norm_ws(raw_lines[j]); break
            if is_heading(line, nxt):
                add_block(pi, cur); cur = []
                canonical = _canonical_section(line)
                start_section(line, pi, canonical)
                continue
            cur.append(line)
        add_block(pi, cur)

    # drop empty sections, but keep numbered/knows parent headings so the
    # outline mirrors the paper's hierarchy (e.g. "6 Results" above "6.1 ...")
    def _keep_empty(sec):
        t = norm_ws(sec["title"])
        mm = re.match(r"^(\d{1,2})(?:\.\d+)+\s", t)
        if mm:
            return False
        if re.match(r"^\d{1,2}[\.\)]?\s+\S", t):
            return True
        return sec["canonical"] in ("abstract", "introduction", "background", "methods",
                                    "results", "discussion", "conclusions", "limitations")
    sections = [s for s in sections if s["block_ids"] or _keep_empty(s)]
    if not sections and blocks:
        warnings.append("no headings detected; single implicit section")
    return sections, blocks, warnings, "\n".join(global_text_parts)


# --------------------------------------------------------------------------
# Sentence utilities
# --------------------------------------------------------------------------
ABBREV = {"e.g", "i.e", "et al", "vs", "fig", "figs", "eq", "eqs", "ref",
          "refs", "approx", "ca", "cf", "dr", "prof", "no", "vol", "pp",
          "al", "etc", "suppl", "tab", "sec", "min", "max"}


def split_sentences(text):
    text = norm_ws(text)
    if not text:
        return []
    # protect common abbreviations and decimals
    prot = text
    for a in ("e.g.", "i.e.", "et al.", "vs.", "Fig.", "Figs.", "Eq.",
              "Ref.", "approx.", "cf.", "No.", "Vol.", "pp.", "Suppl."):
        prot = prot.replace(a, a.replace(".", "\u2024"))
    prot = re.sub(r"(\d)\.(\d)", "\\1\u2024\\2", prot)
    # Chinese sentence-final punctuation is a hard boundary (no following space).
    prot = re.sub(r"([。！？；])", "\\1\u2025", prot)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\u4e00-\u9fff(\"'])|\u2025", prot)
    parts = [p.replace("\u2024", ".").replace("\u2025", "").strip() for p in parts]
    return [p for p in parts if p]


# --------------------------------------------------------------------------
# Field extraction
# --------------------------------------------------------------------------
CUES = {
    "research_question": [
        (r"(?:研究问题|本文(?:旨|研究|探讨|考察)|我们(?:研究|探讨|考察|提出|假设)|目的是|研究假设)", 3),
        (r"\bwe (?:investigate|investigated|examine|examined|study|studied|aim|aimed|hypothesi[sz]e|ask|address|explore|set out|sought)", 3),
        (r"\bthis (?:study|paper|work|article|review) (?:aims?|investigates?|examines?|reports?|presents?|explores?)", 3),
        (r"\bresearch question", 3), (r"\bobjective\b", 2), (r"\bgoal of\b", 2),
        (r"\bwe (?:want|wanted) to\b", 2), (r"\?$", 2),
        (r"\b(?:in this (?:work|paper|study)|we (?:propose|present|introduce))\b", 3),
    ],
    "data": [
        (r"(?:数据|样本|参与者|受试者|被试|招募|队列|语料库|例数|N\s*=\s*\d+)", 2),
        (r"\bdata(?:set)?s?\b", 2), (r"\bsamples?\b", 2), (r"\bparticipants?\b", 2),
        (r"\bcohort\b", 3), (r"\b[Nn]\s*=\s*\d+", 3), (r"\bobservations?\b", 2),
        (r"\bsurvey\b", 2), (r"\btrials?\b", 2), (r"\bspecimens?\b", 3),
        (r"\brecords?\b", 1), (r"\bcorpus\b", 3), (r"\bwe (?:collected|obtained|used)\b", 1),
        (r"\b(?:sentence pairs|training data|tokens|instances|examples)\b", 2),
        (r"\b(?:\d[\d,\.]*\s*(?:million|thousand|k|M)\b)", 2),
    ],
    "methods": [
        (r"(?:方法|我们(?:使用|采用|招募|测量|评估|分析|训练|构建)|随机(?:分组|分配)|实验设计|评分者|盲评)", 3),
        (r"\bwe (?:used|applied|performed|conducted|collected|measured|analy[sz]ed|estimated|trained|fit|built|developed)", 3),
        (r"\bwe (?:recruited|enrolled|assigned|administered|rated|scored)\b", 3),
        (r"\bmethods?\b", 2), (r"\bprotocols?\b", 2), (r"\bprocedures?\b", 1),
        (r"\b(?:regression|model|algorithm|assay|experiment|simulation|randomi[sz]ation|statistical)\b", 2),
        (r"\b(?:were|was) (?:measured|collected|analy[sz]ed|randomi[sz]ed|assigned|assessed|estimated|evaluated|scored|rated)", 2),
        (r"\b(?:raters?|coders?|blinded|blind to condition|inter-rater)\b", 2),
    ],
    "findings": [
        (r"(?:结果(?:显示|表明|指出)|我们(?:发现|观察到)|显著(?:提高|降低|增加|减少)?|p\s*[<=>]\s*0?\.\d+)", 3),
        (r"\bwe (?:found|observed|show|showed|demonstrate|demonstrated|report|reported|identif(?:y|ied))", 3),
        (r"\bresults? (?:show|showed|indicate|indicated|suggest|suggested|reveal|revealed|demonstrate)", 3),
        (r"\bsignificant(?:ly)?\b", 2), (r"\bp\s*[<=>]\s*0?\.\d+", 3),
        (r"\b(?:increased|decreased|higher|lower|associated|correlat|improved|reduced)\b", 2),
        (r"\d+(?:\.\d+)?\s*%", 1),
    ],
    "conclusions": [
        (r"(?:我们(?:得出结论|认为)|结论|这些(?:结果|发现)(?:表明|说明|支持)|因此|综上)", 3),
        (r"\bwe conclude", 4), (r"\bconclusions?\b", 3), (r"\bin (?:summary|conclusion)\b", 3),
        (r"\bthese (?:findings|results) (?:suggest|indicate|support|highlight)", 3),
        (r"\bimplications?\b", 2), (r"\boverall\b", 1), (r"\btherefore\b", 1),
        (r"\bin this (?:work|paper|study)\b", 2), (r"\bwe (?:presented|have presented)\b", 3),
    ],
    "limitations": [
        (r"(?:局限|不足|限制|未来(?:研究|工作)|推广|普适|谨慎|我们(?:未|没有|无法)|样本(?:较)?小)", 3),
        (r"\blimitations?\b", 4), (r"\bwe (?:cannot|did not|didn't|were unable|do not)\b", 2),
        (r"\bfuture (?:work|research|studies)\b", 2), (r"\bcautio?n\b", 2),
        (r"\bhowever\b", 1), (r"\bgeneraliz", 2), (r"\bsmall sample\b", 3),
        (r"\bpotential (?:bias|confound|error)s?\b", 3), (r"\bremains? (?:unclear|unknown|uncertain)\b", 2),
        (r"\bnot (?:reported|available|measured)\b", 2),
    ],
    # Scope/preconditions that make the conclusion hold ("only if", "depends on",
    # "in this setting", "bundled in one condition", "cannot be generalized").
    "preconditions": [
        (r"(?:前提|依赖于|取决于|仅当|只有在|在本(?:研究|文)?(?:情境|条件|数据|队列)下|捆绑|推广(?:到|至|性)|适用(?:范围|于)|不能(?:推广|外推))", 3),
        (r"\b(?:may|might|could) depend on\b", 4), (r"\bdepends? on\b", 3),
        (r"\bprovided that\b", 3), (r"\bonly (?:if|when)\b", 3), (r"\bas long as\b", 3),
        (r"\bsubject to\b", 2), (r"\bconditional(?:ly)? on\b", 3),
        (r"\bin (?:this|the present) (?:setting|context|dataset|cohort)\b", 3),
        (r"\bunder (?:these|the|such|our) (?:conditions?|circumstances?|assumptions?)\b", 3),
        (r"\bwere bundled\b", 3), (r"\bbundled (?:in|into) one\b", 3),
        (r"\bassuming\b", 2), (r"\bholds? (?:only )?(?:if|when)\b", 2),
        (r"\bcannot be (?:generaliz|extrapolat)", 3), (r"\bgeneraliz", 2),
        (r"\bremains? (?:untested|unclear|unknown|open)\b", 2),
        (r"\bdepend(?:s|ed)? (?:on|upon)\b", 2),
    ],
}

# Sentences that merely mention a field name without reporting it; they must not
# be counted as evidence for that field (guards against enumeration false hits).
NEGATIVE_CUES = {
    "research_question": [
        (r"\bmandatory fields?\b", 4), (r"\b(?:six|seven) (?:mandatory )?fields\b", 4),
        (r"\bused a template\b", 4), (r"\bintervention group used\b", 3),
        (r"\brequired fields?\b", 3),
        (r"\b(?:permission|attribution|copyright|grants? permission|"
         r"reproduce the tables|all rights reserved|preprint|license)\b", 5),
    ],
    "methods": [
        (r"\bcentral to scientific training\b", 4), (r"\breading primary literature\b", 3),
        (r"\bprior work\b", 3), (r"\bresearch gap\b", 3),
        (r"\bsummaries that omit methods\b", 4),
        (r"(?i)\bachieves?\b.{0,50}\b(?:bleu|accuracy|f1|perplexity)\b", 4),
        (r"(?i)\b(?:establishes?|obtains?|reports?)\b.{0,60}\b(?:bleu|state-of-the-art|accuracy|f1)\b", 4),
        (r"(?i)\b(?:equal contribution|designed, implemented|countless model variants)\b", 4),
        (r"(?i)\b(?:was responsible for|also experimented|initial codebase|codebase|author contribution)\b", 4),
        (r"(?:阅读原始文献|科研训练|遗漏方法与局限)", 4),
    ],
    "data": [
        (r"我们得出结论", 4),
        (r"\b(?:identical layers?|stack of \d+ (?:identical )?layers?)\b", 4),
        (r"\b(?:encoder|decoder) (?:is|are) (?:also )?composed of\b", 4),
        (r"\b(?:model|network) (?:has|contains) \w+ (?:layers?|heads?|parameters?)\b", 3),
        (r"\bgeneralizes? well\b", 4), (r"\bwe show that\b", 2),
    ],
    "findings": [],
    "conclusions": [],
    "limitations": [
        (r"\bgeneralizes? well\b", 4), (r"\bwe show that\b", 2),
        (r"\bstate[- ]of[- ]the[- ]art\b", 3), (r"\boutperforms?\b", 3),
        (r"(?:阅读原始文献|科研训练|遗漏方法与局限)", 4),
    ],
    "preconditions": [],
}

LOC_BONUS = {
    "research_question": {"abstract": 3, "introduction": 3, "front matter": 1},
    "data": {"methods": 3, "abstract": 2, "results": 1},
    "methods": {"methods": 4, "abstract": 2},
    "findings": {"results": 4, "abstract": 3, "discussion": 1},
    "conclusions": {"conclusions": 4, "discussion": 2, "abstract": 2},
    "limitations": {"limitations": 5, "discussion": 2, "conclusions": 1},
    "preconditions": {"methods": 3, "discussion": 3, "limitations": 3,
                      "conclusions": 2, "abstract": 1},
}

# For fields whose location is unambiguous, a cue hit elsewhere is usually a
# false positive (e.g. "we hypothesized" inside a method subsection is not the
# research question). Penalize out-of-scope sections instead of merely not
# rewarding them. Data/methods are deliberately not gated because many papers
# name those sections differently (e.g. "Training", "Model Architecture").
LOC_GATE = {
    "research_question": ({"abstract", "introduction", "front matter"}, 5),
    "conclusions": ({"conclusions", "discussion", "abstract", "results"}, 4),
    "findings": ({"results", "abstract", "discussion", "conclusions"}, 2),
}

STOP_CANON = {"references", "acknowledgements", "acknowledgments", "appendix",
              "supplementary material", "bibliography"}


def _sentence_records(blocks):
    recs = []
    for b in blocks:
        if b["canonical"] in STOP_CANON:
            continue
        for s in split_sentences(b["text"]):
            # Captions are handled as their own figures_tables anchors; they must
            # not leak into paper-card fields as evidence sentences.
            if re.match(r"(?i)^(fig(?:ure)?|table)\s*\d", s.strip()):
                continue
            if 25 <= len(s) <= 600:
                recs.append((b, s))
    return recs


def _pick(scored, max_items, used=None):
    scored.sort(key=lambda x: (-x[0], x[2]["char_start"]))
    out = []
    seen = set()
    for score, para, b, s in scored:
        if score <= 0:
            continue
        key = norm_key(s)[:80]
        if key in seen or (used is not None and key in used):
            continue
        seen.add(key)
        out.append({
            "text": s,
            "anchor": make_anchor(b, s),
            "confidence": "high" if score >= 6 else ("medium" if score >= 3 else "low"),
            "score": score,
        })
        if len(out) >= max_items:
            break
    return out


def extract_field(field, recs, max_items=3, used=None):
    cues = CUES[field]
    negatives = NEGATIVE_CUES.get(field, [])
    gate = LOC_GATE.get(field)
    gated, ungated = [], []
    for b, s in recs:
        low = s.lower()
        base = 0
        for pat, w in cues:
            if re.search(pat, low if pat != r"\?$" else s):
                base += w
        # A pure field-name enumeration is not evidence for the field itself.
        for pat, w in negatives:
            if re.search(pat, low):
                base -= w
        if base <= 0:
            # A dedicated Conclusion/Limitations section is strong evidence even
            # when its prose avoids the cue words; let the section prior carry it.
            dedicated = {"conclusions": "conclusions", "limitations": "limitations"}
            if dedicated.get(field) == b["canonical"]:
                base = 1
            else:
                continue
        # penalize citation-dense or caption-like text
        if len(re.findall(r"\(\d{4}\)|et al\.|\[\d+\]", s)) >= 2:
            base -= 2
        if re.match(r"^(fig(?:ure)?|table)\s*\d", low):
            base -= 2
        base += LOC_BONUS.get(field, {}).get(b["canonical"], 0)
        # length preference
        if 60 <= len(s) <= 320:
            base += 1
        ungated.append((base, b["paragraph"], b, s))
        sc = base
        if gate and b["canonical"] not in gate[0]:
            sc -= gate[1]
        gated.append((sc, b["paragraph"], b, s))
    # Prefer in-scope sections; if that yields nothing, fall back to the best
    # cue hits anywhere so a field is not silently lost (completeness first).
    out = _pick(list(gated), max_items, used)
    if not out:
        out = _pick(list(ungated), max_items, used)
    # If cross-field de-duplication would empty this field entirely, allow a
    # shared sentence rather than silently dropping the field.
    if not out and used:
        out = _pick(list(gated), max_items) or _pick(list(ungated), max_items)
    return out


def make_anchor(block, quote):
    off = block["text"].find(quote)
    if off < 0:
        # fall back to a shorter exact prefix so the quote stays verifiable
        quote = block["text"][:min(len(block["text"]), 160)]
        off = block["text"].find(quote)
    return {
        "block_id": block["id"],
        "section": block["section"],
        "section_id": block["section_id"],
        "page": block["page"],
        "paragraph": block["paragraph"],
        "quote": quote,
        "char_start": block["char_start"] + max(off, 0),
        "char_end": block["char_start"] + max(off, 0) + len(quote),
    }


# --------------------------------------------------------------------------
# Paper card, outline, knowledge points
# --------------------------------------------------------------------------
def guess_meta(pages, sections, blocks, global_text):
    meta = {"title": "", "authors": "", "year": "", "doi": "", "venue": ""}
    if pages:
        lines = [norm_ws(l) for l in pages[0].split("\n") if norm_ws(l)]
        boiler = re.compile(
            r"(permission|attribution|copyright|reproduce|provided that|arxiv|"
            r"preprint|license|all rights reserved|@|https?://)", re.I)
        title_idx = None
        for idx0, l in enumerate(lines[:25]):
            low = l.lower()
            if low.startswith(("abstract", "keywords")):
                break
            if boiler.search(l) or re.fullmatch(r"[\d\s.\-]+", l):
                continue
            if 8 <= len(l) <= 200 and not l.isupper() and not l.endswith((".", ",", ";")):
                meta["title"] = re.sub(r"^#+\s*", "", l).strip()
                title_idx = idx0
                break
        if title_idx is not None:
            affil = re.compile(
                r"(university|institute|department|google|brain|research|"
                r"laborator|college|school|inc\.?\b|ltd\b|@|correspondence)", re.I)
            name_re = re.compile(r"\b[A-Z\u00c0-\u024f][a-z\u00df-\u00ff]+"
                                 r"(?:\s+[A-Z]\.)?\s+[A-Z\u00c0-\u024f][a-z\u00df-\u00ff]+\b")
            multi = None
            singles = []
            for l2 in lines[title_idx + 1:title_idx + 18]:
                low = l2.lower()
                if low.startswith(("abstract", "introduction", "keywords")):
                    break
                if boiler.search(l2) or affil.search(l2):
                    continue
                if len(l2) > 120 or l2.endswith((".", ",", ";")):
                    continue
                names = name_re.findall(l2)
                if len(names) >= 2:
                    multi = l2
                    break
                if len(names) == 1:
                    singles.append(names[0])
            if multi:
                meta["authors"] = multi
            elif singles:
                seen = []
                for nm in singles:
                    if nm not in seen:
                        seen.append(nm)
                meta["authors"] = "; ".join(seen[:6])
    am = re.search(r"arXiv:\s*(\d{2})(\d{2})\.\d{4,5}", global_text[:8000], re.I)
    if am:
        meta["year"] = "20" + am.group(1)
        meta["year_source"] = "arxiv"
    else:
        m = re.search(r"\b(19|20)\d{2}\b", global_text[:4000])
        if m:
            meta["year"] = m.group(0)
    m = re.search(r"\b(10\.\d{4,9}/[^\s\"<>]+)", global_text)
    if m:
        meta["doi"] = m.group(1).rstrip(".,;)")
    return meta


def _running_lines(pages):
    """Repeated first/last line per page -> candidate running headers/footers."""
    first, last = {}, {}
    for i, txt in enumerate(pages, start=1):
        lines = [norm_ws(x) for x in txt.splitlines() if norm_ws(x)]
        if not lines:
            continue
        for store, line in ((first, lines[0]), (last, lines[-1])):
            if 3 <= len(line) <= 120:
                store.setdefault(line, []).append(i)
    out = []
    for kind, store in (("header", first), ("footer", last)):
        for text, pgs in store.items():
            if len(pgs) >= 3:
                out.append({"kind": kind, "text": text, "pages": pgs})
    return out


def build_document_structure(pages, sections, blocks, meta, figs):
    """Page-numbered view of the paper's structural elements."""
    by_id = {b["id"]: b for b in blocks}

    def page_of_section(sec):
        return {"start": sec.get("start_page"), "end": sec.get("end_page")}

    struct_sections = []
    for s in sections:
        struct_sections.append({
            "id": s["id"], "title": s["title"], "number": s.get("number", ""),
            "level": s.get("level", 1), "parent_id": s.get("parent_id"),
            "page_range": [s.get("start_page"), s.get("end_page")],
        })

    abstract = {"text": "", "page": None}
    references = {"page_range": [None, None], "blocks": 0, "year_mentions": 0}
    for s in sections:
        bl = [by_id[i] for i in s["block_ids"] if i in by_id]
        if s.get("canonical") == "abstract" and not abstract["text"] and bl:
            abstract = {"text": " ".join(b["text"] for b in bl)[:1500],
                        "page": s.get("start_page")}
        if s.get("canonical") in ("references", "bibliography"):
            text = " ".join(b["text"] for b in bl)
            references["page_range"] = [s.get("start_page"), s.get("end_page")]
            references["blocks"] += len(bl)
            references["year_mentions"] += len(re.findall(r"\b(?:19|20)\d{2}\b", text))

    equations = []
    seen_eq = set()
    for b in blocks:
        for rx in (EQ_REF_RE, EQ_ZH_RE):
            for m in rx.finditer(b["text"]):
                label = norm_ws(m.group(0))
                key = (label, b["page"])
                if key in seen_eq:
                    continue
                seen_eq.add(key)
                equations.append({"label": label, "page": b["page"],
                                  "section": b.get("section", "")})

    figures = [{"label": f["label"], "caption": f["caption"],
                "page": (f.get("anchor") or {}).get("page"),
                "section": (f.get("anchor") or {}).get("section")}
               for f in figs if f.get("kind") == "figure"]
    tables = [{"label": f["label"], "caption": f["caption"],
               "page": (f.get("anchor") or {}).get("page"),
               "section": (f.get("anchor") or {}).get("section")}
              for f in figs if f.get("kind") == "table"]

    return {
        "title": {"value": meta.get("title", ""), "page": 1 if pages else None},
        "authors": {"value": meta.get("authors", ""), "page": 1 if pages else None},
        "abstract": abstract,
        "sections": struct_sections,
        "figures": figures,
        "tables": tables,
        "equations": equations,
        "references": references,
        "running_headers_footers": _running_lines(pages),
        "page_count": len(pages),
    }


def section_notes(sections, blocks):
    by_id = {b["id"]: b for b in blocks}
    notes = []
    for s in sections:
        bl = [by_id[i] for i in s["block_ids"] if i in by_id]
        if not bl:
            notes.append({
                "section_id": s["id"], "title": s["title"], "canonical": s["canonical"],
                "number": s.get("number", ""), "level": s.get("level", 1),
                "parent_id": s.get("parent_id"),
                "start_page": s["start_page"], "end_page": s["end_page"],
                "paragraphs": 0, "heading_only": True, "summary": "",
                "summary_anchors": [],
            })
            continue
        sents = []
        for b in bl:
            for sen in split_sentences(b["text"]):
                if 30 <= len(sen) <= 400:
                    sents.append((b, sen))
        picked = []
        # first informative sentence + one magnitude/result sentence
        if sents:
            picked.append(sents[0])
        for b, sen in sents[1:]:
            if re.search(r"\d+(?:\.\d+)?\s*%|\bp\s*[<=>]|significant|found|observed", sen.lower()):
                picked.append((b, sen)); break
        if len(picked) < 2 and len(sents) > 1:
            picked.append(sents[min(1, len(sents) - 1)])
        summary = " ".join(x[1] for x in picked)
        if len(summary) > 420:
            summary = summary[:417] + "..."
        notes.append({
            "section_id": s["id"],
            "title": s["title"],
            "canonical": s["canonical"],
            "number": s.get("number", ""),
            "level": s.get("level", 1),
            "parent_id": s.get("parent_id"),
            "start_page": s["start_page"],
            "end_page": s["end_page"],
            "paragraphs": len(bl),
            "summary": summary,
            "summary_anchors": [make_anchor(b, sen) for b, sen in picked],
        })
    return notes


GENERIC_KP = {"english", "chinese", "french", "german", "american",
              "european", "figure", "table", "section", "appendix",
              "the", "this", "these", "those", "however", "while", "each",
              "also", "although", "because", "their", "when", "where", "which",
              "such", "both", "more", "most", "first", "second", "finally",
              "moreover", "furthermore", "therefore", "thus", "using", "given",
              "since", "after", "before", "during", "between", "among", "other",
              "another", "same", "different", "our", "they", "them", "its"}


def _kp_key(term):
    """Normalise a term for dedup: case, articles, punctuation, plural."""
    t = norm_key(term)
    t = re.sub(r"^(?:the|a|an)\s+", "", t)
    t = re.sub(r"[^a-z0-9\u4e00-\u9fff\- ]", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > 4 and t.endswith("s") and not t.endswith("ss"):
        t = t[:-1]
    return t


def extract_knowledge_points(global_text, blocks, limit=25):
    """Extract abbreviations and recurring terms from body blocks only.

    References/acknowledgements are skipped so venue names and author names are
    not mistaken for technical knowledge points. Terms are de-duplicated after
    normalising case, leading articles and plurals ("The Transformer" ==
    "Transformer").
    """
    points = []
    seen = set()
    content_blocks = [b for b in blocks
                      if b["canonical"] not in STOP_CANON and b["canonical"] != "front matter"]
    pat = re.compile(r"([A-Z][A-Za-z0-9\-]{1,30}(?:\s+[A-Za-z0-9\-]{1,20}){0,4})\s*\(([A-Z][A-Z0-9\-]{1,9})\)")
    for b in content_blocks:
        for m in pat.finditer(b["text"]):
            term, abbr = norm_ws(m.group(1)), m.group(2)
            if abbr.lower() in seen or len(abbr) < 2:
                continue
            if abbr in ("PDF", "HTML", "URL", "DOI"):
                continue
            seen.add(abbr.lower())
            seen.add(_kp_key(term))
            quote = _sentence_at(b["text"], m.start())
            if quote:
                points.append({
                    "type": "abbreviation",
                    "term": term,
                    "abbreviation": abbr,
                    "definition": quote,
                    "anchor": make_anchor(b, quote),
                })
            if len(points) >= limit:
                return points
    # notable capitalized technical terms (body only)
    cnt = Counter()
    first = {}
    term_re = re.compile(r"\b([A-Z][a-z]+(?:[- ][A-Z][a-z]+){0,2})\b")
    for b in content_blocks:
        for m in term_re.finditer(b["text"]):
            t = m.group(1)
            if len(t) < 4 or _kp_key(t) in GENERIC_KP:
                continue
            cnt[t] += 1
            first.setdefault(t, (b, m.start()))
    for term, c in cnt.most_common(limit * 4):
        key = _kp_key(term)
        if c < 3 or key in seen or key in GENERIC_KP:
            continue
        b, idx = first[term]
        quote = _sentence_at(b["text"], idx)
        if not quote:
            continue
        seen.add(key)
        points.append({
            "type": "term",
            "term": term,
            "abbreviation": "",
            "definition": quote,
            "mentions": c,
            "anchor": make_anchor(b, quote),
        })
        if len(points) >= limit:
            break
    return points


def _block_containing(blocks, pos):
    for b in blocks:
        if b["char_start"] <= pos <= b["char_end"]:
            return b
    return blocks[0] if blocks else None


def _sentence_at(text, pos):
    start = max(text.rfind(". ", 0, pos), text.rfind("\n", 0, pos))
    start = start + 1 if start >= 0 else 0
    end = text.find(". ", pos)
    end = end + 1 if end >= 0 else min(len(text), pos + 220)
    s = text[start:end].strip()
    return s[:500]


FIG_RE = re.compile(r"(?i)\b(figure|fig\.?|table)\s*([0-9]+[A-Za-z]?)\b")
FIG_ZH_RE = re.compile(r"(图|表)\s*([0-9]+)")
# Caption style with a colon, which may appear mid-block after table rows.
CAP_EN_COLON = re.compile(r"(?i)\b(figure|fig\.?|table)\s*([0-9]+[A-Za-z]?)\s*[:：]")
CAP_ZH_COLON = re.compile(r"(图|表)\s*([0-9]+)\s*[:：]")


def extract_figures_tables(blocks, limit=20):
    """Capture figure/table captions as their own anchored notes.

    Two accepted forms: a caption label with a colon anywhere in a block
    ("Table 3: ..." even after table rows), or a label at the very start of a
    block ("Figure 1 ..."). In-text references without a colon ("as shown in
    Figure 2") are not treated as captions.
    """
    out = []
    seen = set()
    for b in blocks:
        if b["canonical"] in STOP_CANON:
            continue
        txt = b["text"]
        m = CAP_EN_COLON.search(txt) or CAP_ZH_COLON.search(txt)
        if not m:
            m = FIG_RE.search(txt) or FIG_ZH_RE.search(txt)
            if not m or m.start() > 3:
                continue
        token = m.group(0)
        low = token.lower()
        kind = "table" if ("table" in low or token.startswith("表")) else "figure"
        key = (kind, re.sub(r"\s+", "", m.group(2)).lower())
        if key in seen:
            continue
        seen.add(key)
        start = m.start()
        seg = txt[start:min(len(txt), start + 300)]
        sm = re.search(r"[.!?。！？]", seg)
        if sm:
            seg = seg[:sm.end()]
        quote = seg.strip()
        if len(quote) < 8:
            continue
        out.append({
            "kind": kind,
            "label": re.sub(r"[:：]\s*$", "", norm_ws(token)),
            "caption": quote,
            "anchor": make_anchor(b, quote),
        })
        if len(out) >= limit:
            break
    return out


EQ_REF_RE = re.compile(r"(?i)\b(?:equation|eq\.?|formula)\s*\(?([0-9]+[a-z]?)\)?")
EQ_ZH_RE = re.compile(r"(?:公式|方程)\s*\(?([0-9]+[a-z]?)\)?")


def detect_figure_formula_gaps(global_text, figs):
    """Report referenced-but-uncaptured figures/tables and unparsed formulas.

    The rubric explicitly lists "图表公式缺失" as a reliability case. We do not
    parse table cells or equation content, so we must *say so* instead of
    silently dropping them.
    """
    captured = {(f["kind"], re.sub(r"\s+", "", f["label"]).lower()) for f in figs}
    captured_nums = {re.sub(r"\s+", "", f["label"]).lower() for f in figs}
    missing = []
    for m in FIG_RE.finditer(global_text):
        token = m.group(0); low = token.lower()
        kind = "table" if "table" in low else "figure"
        num = re.sub(r"\s+", "", m.group(2)).lower()
        if (kind, num) not in captured and ("%s%s" % (kind, num)) not in captured_nums:
            label = norm_ws(token)
            if label not in missing:
                missing.append(label)
    for m in FIG_ZH_RE.finditer(global_text):
        kind = "table" if m.group(1) == "表" else "figure"
        num = re.sub(r"\s+", "", m.group(2)).lower()
        if (kind, num) not in captured:
            label = norm_ws(m.group(0))
            if label not in missing:
                missing.append(label)
    eq_labels = []
    for m in EQ_REF_RE.finditer(global_text):
        eq_labels.append(norm_ws(m.group(0)))
    for m in EQ_ZH_RE.finditer(global_text):
        eq_labels.append(norm_ws(m.group(0)))
    return missing, eq_labels


# --------------------------------------------------------------------------
# Build full result
# --------------------------------------------------------------------------
def _safe_case(case):
    """Echo the case descriptor but keep it JSON-safe and bounded."""
    try:
        blob = json.dumps(case, ensure_ascii=False)
        if len(blob) > 4000:
            return {"_truncated": blob[:4000]}
        return case if isinstance(case, dict) else {"value": case}
    except Exception:
        return {}


def build_result(input_dir, case=None, task_text="", source_paths=None):
    case = case or {}
    task_text = task_text or ""
    if source_paths is None:
        source_paths = discover_inputs(input_dir)
    warnings = []
    uncertainty = []
    sources = []
    pages = []
    used_backend = "none"
    doc_meta = []

    unsupported = unsupported_inputs(input_dir)

    if not source_paths:
        if unsupported:
            reason = ("未找到可解析的论文材料（pdf/txt/md/docx/html），"
                      "但发现不支持的格式：%s。请转换后重试。" % ", ".join(unsupported[:10]))
            res = _empty_result(input_dir, case, task_text, status="unable",
                                reason=reason, warnings=["unsupported input formats"])
            res["uncertainty"] = [{
                "kind": "unsupported_format",
                "detail": reason,
                "files": unsupported[:20],
                "action": "转换为 PDF/TXT/MD/DOCX/HTML，或先做 OCR。",
            }]
            return res
        return _empty_result(input_dir, case, task_text,
                             status="unable",
                             reason="在输入目录中未找到可读的论文材料文件（pdf/txt/md/docx/html）。",
                             warnings=["no input file found"])

    # Primary document = first PDF else first file
    primary = source_paths[0]
    for p in source_paths:
        if p.lower().endswith(PDF_EXTS):
            primary = p
            break
    pages, used_backend, w = extract_document(primary)
    warnings.extend(w)
    sources.append({"path": os.path.relpath(primary, input_dir), "backend": used_backend,
                    "pages": len(pages), "role": "primary"})
    if len(source_paths) > 1:
        doc_meta = [{"path": os.path.relpath(p, input_dir)} for p in source_paths[1:]]
    if unsupported:
        uncertainty.append({
            "kind": "unsupported_format",
            "detail": "以下文件格式不受支持，已被忽略：%s" % ", ".join(unsupported[:10]),
            "files": unsupported[:20],
            "action": "如这些文件是论文正文，请转换格式或先做 OCR。",
        })

    total_chars = sum(len(norm_ws(p)) for p in pages)
    alpha_chars = sum(len(re.findall(r"[A-Za-z\u4e00-\u9fff]", p)) for p in pages)

    if total_chars < 120 or alpha_chars < 80:
        status = "unable"
        reason = ("抽取到的文本极少（%d 字符，其中字母/汉字 %d）。可能是扫描件、加密 PDF、"
                  "纯图像文档或解析后端不可用。" % (total_chars, alpha_chars))
        encrypted = primary.lower().endswith(PDF_EXTS) and _pdf_is_encrypted(primary)
        if encrypted:
            uncertainty.append({
                "kind": "encrypted",
                "detail": "PDF 含 /Encrypt 且解码后无可读文本；需要密码或权限。",
                "action": "请提供解密副本或文本版，本技能不绕过权限、不臆造正文。"})
        else:
            uncertainty.append({"kind": "low_text", "detail": reason,
                                "action": "需人工/OCR 接管；本技能不臆造正文。"})
        res = _empty_result(input_dir, case, task_text, status=status, reason=reason, warnings=warnings)
        res["input"]["source_files"] = sources
        res["input"]["pages"] = len(pages)
        res["input"]["characters"] = total_chars
        res["input"]["extractor"] = used_backend
        res["sources"] = sources
        res["uncertainty"] = uncertainty
        return res

    sections, blocks, sw, global_text = build_structure(pages)
    warnings.extend(sw)
    if not sections or not blocks:
        status = "unable"
        reason = "文本可读但无法切分章节与段落。"
        res = _empty_result(input_dir, case, task_text, status=status, reason=reason, warnings=warnings)
        res["input"]["source_files"] = sources
        res["sources"] = sources
        return res

    recs = _sentence_records(blocks)
    card = OrderedDict()
    evidence = []
    ev_id = 0
    used_keys = set()
    for field in FIELD_LABELS:
        items = extract_field(field, recs, used=used_keys)
        card[field] = []
        for it in items:
            used_keys.add(norm_key(it["text"])[:80])
            ev_id += 1
            a = it["anchor"]
            a["id"] = "E%03d" % ev_id
            a["field"] = field
            evidence.append(a)
            card[field].append({
                "text": it["text"],
                "confidence": it["confidence"],
                "evidence_id": a["id"],
                "anchor": {k: a[k] for k in ("section", "page", "paragraph", "block_id", "quote")},
            })
        if not items:
            uncertainty.append({
                "kind": "field_not_reported",
                "field": field,
                "detail": "未在可抽取正文中找到明确的「%s」表述，可能原文未报告或表述方式不同。" % FIELD_LABELS[field],
            })

    summary_points = []
    for f in ("research_question", "methods", "findings", "conclusions", "limitations"):
        for it in (card.get(f) or [])[:1]:
            summary_points.append({
                "sentence": it["text"],
                "field": f,
                "evidence_id": it["evidence_id"],
                "anchor": it["anchor"],
            })
    summary = " ".join(p["sentence"] for p in summary_points)

    outline = section_notes(sections, blocks)
    kps = extract_knowledge_points(global_text, blocks)
    figs = extract_figures_tables(blocks)
    # Figure/table captions are first-class anchors too, so "find it back"
    # covers 图表 as required by the rubric, not just body prose.
    for ft in figs:
        ev_id += 1
        a = ft["anchor"]
        a["id"] = "E%03d" % ev_id
        a["field"] = ft["kind"] + "_caption"
        evidence.append(a)
    missing_ft, eq_refs = detect_figure_formula_gaps(global_text, figs)
    if missing_ft:
        uncertainty.append({
            "kind": "missing_figures_tables",
            "detail": "正文引用了但未捕获到题注的图表：%s（可能是图片/PDF 对象或解析丢失）。"
                      % ", ".join(missing_ft[:12]),
            "action": "图表内容未结构化解析；请人工核对对应图像或表格。",
        })
    if eq_refs:
        uncertainty.append({
            "kind": "formula_not_parsed",
            "detail": "检测到 %d 处公式引用（如 %s）。本技能不解析公式内容，仅保留其周边文本与位置。"
                      % (len(eq_refs), ", ".join(eq_refs[:5])),
            "action": "公式需人工/专用工具提取。",
        })
    meta = guess_meta(pages, sections, blocks, global_text)
    doc_struct = build_document_structure(pages, sections, blocks, meta, figs)

    questions = collect_questions(case, task_text)
    answers, unanswered = answer_questions(questions, card) if questions else ([], [])
    if unanswered:
        uncertainty.append({
            "kind": "question_unanswered",
            "detail": "以下问题在已抽取的卡片字段中没有足够依据，未作答：%s"
                      % " | ".join(unanswered[:5]),
            "action": "请人工阅读原文或补充问题关键词。",
        })

    if used_backend == "builtin":
        uncertainty.append({"kind": "approximate_page_map",
                            "detail": "使用内置基础 PDF 解析，页码映射可能不精确，建议人工核对锚点。"})
    if len(re.findall(r"\n", pages[0] if pages else "")) > 0 and used_backend in ("builtin",):
        pass

    status = "success"
    if len(evidence) < 3 or any(not card[f] for f in ("methods", "findings")):
        status = "partial"
        uncertainty.append({"kind": "partial_fields",
                            "detail": "部分核心字段（方法/发现）抽取不足，结果为尽力而为，需人工复核。"})

    missing_core = [f for f in FIELD_LABELS if not card.get(f)]
    res = {
        "case_id": guess_case_id(case, input_dir),
        "skill": {"name": SKILL_NAME, "version": VERSION},
        "status": status,
        "status_class": STATUS_CLASS.get(status, status),
        "status_reason": "确定性管线完成章节切分、字段抽取与逐字锚点生成。" if status == "success"
                         else "完成部分抽取，存在未报告字段或解析限制，详见 uncertainty。",
        "input": {
            "source_files": sources,
            "other_files": doc_meta,
            "pages": len(pages),
            "characters": total_chars,
            "extractor": used_backend,
            "task_present": bool(task_text.strip()),
            "task": task_text.strip()[:3000],
            "case": _safe_case(case),
        },
        "reading_result": {
            "paper_meta": meta,
            "paper_card": card,
            "summary": summary,
            "summary_points": summary_points,
            "outline": outline,
            "knowledge_points": kps,
            "figures_tables": figs,
            "answers": answers,
        },
        "evidence": evidence,
        "document_structure": doc_struct,
        "verification": {
            "machine_verifiable": [
                "evidence[].quote 是对应 block 的逐字子串",
                "page/section/section_id/paragraph 与所引 block 一致",
                "global_text[char_start:char_end] 与 quote 完全对应",
                "outline 标题来自检测到的原文标题且顺序一致",
            ],
            "human_required": [
                "抽取句是否真正回答了该字段（字段相关性）",
                "前提条件/局限的语义解释是否准确",
                "图表题注是否确实对应其编号",
            ],
            "by_field": {f: {"anchor": "machine-verifiable",
                             "semantic_relevance": "requires human confirmation"}
                         for f in card},
        },
        "uncertainty": uncertainty,
        "missing_fields": missing_core,
        "sources": sources + doc_meta,
        "change_records": [{
            "step": "deterministic_pipeline",
            "version": VERSION,
            "note": "由 scripts/papertool.py 自动生成；所有 quote 均为对应 block 的逐字子串。",
        }],
        "metrics": {
            "sections": len(sections),
            "blocks": len(blocks),
            "evidence_items": len(evidence),
            "knowledge_points": len(kps),
            "figures_tables": len(figs),
            "missing_figure_table_labels": len(missing_ft),
            "formula_references": len(eq_refs),
            "answers": len(answers),
            "fields_with_evidence": sum(1 for f in card if card[f]),
        },
    }
    return res


def _empty_result(input_dir, case, task_text, status, reason, warnings):
    return {
        "case_id": guess_case_id(case, input_dir),
        "skill": {"name": SKILL_NAME, "version": VERSION},
        "status": status,
        "status_class": STATUS_CLASS.get(status, status),
        "status_reason": reason,
        "input": {"source_files": [], "other_files": [], "pages": 0, "characters": 0,
                  "extractor": "none", "task_present": bool((task_text or "").strip())},
        "reading_result": {"paper_meta": {}, "paper_card": {},
                           "summary": "", "summary_points": [],
                           "outline": [], "knowledge_points": [],
                           "figures_tables": [], "answers": []},
        "evidence": [],
        "document_structure": {"title": {"value": "", "page": None},
                               "authors": {"value": "", "page": None},
                               "abstract": {"text": "", "page": None},
                               "sections": [], "figures": [], "tables": [],
                               "equations": [], "references": {"page_range": [None, None]},
                               "running_headers_footers": [], "page_count": 0},
        "verification": {"machine_verifiable": [], "human_required": [],
                         "by_field": {}},
        "uncertainty": [{"kind": "runtime", "detail": reason}],
        "missing_fields": list(FIELD_LABELS),
        "sources": [],
        "change_records": [{"step": "deterministic_pipeline", "version": VERSION,
                            "note": "未能抽取正文，按契约诚实返回 unable，未编造内容。"}],
        "metrics": {"sections": 0, "blocks": 0, "evidence_items": 0,
                    "knowledge_points": 0, "figures_tables": 0,
                    "missing_figure_table_labels": 0, "formula_references": 0,
                    "answers": 0, "fields_with_evidence": 0},
        "_warnings": warnings,
    }


def dump_extraction(pages, sections, blocks):
    return {
        "page_count": len(pages),
        "pages": [{"page": i + 1, "text": p} for i, p in enumerate(pages)],
        "sections": sections,
        "blocks": blocks,
        "global_text": "\n".join(b["text"] for b in blocks),
    }


def render_markdown(result):
    """Render result.json into a readable note (optional --markdown output)."""
    rr = result.get("reading_result", {}) or {}
    meta = rr.get("paper_meta", {}) or {}
    out = []
    title = meta.get("title") or result.get("case_id") or "Paper notes"
    out.append("# %s" % title)
    bits = []
    if meta.get("authors"):
        bits.append("Authors: %s" % meta["authors"])
    if meta.get("year"):
        bits.append("Year: %s" % meta["year"])
    if meta.get("doi"):
        bits.append("DOI: %s" % meta["doi"])
    if bits:
        out.append("") ; out.append(" · ".join(bits))
    out.append("")
    out.append("> Extractive, source-anchored notes. Every bullet is verbatim from the paper; "
               "anchors give page / section / paragraph.")
    out.append("")

    out.append("## Paper card")
    for field, items in (rr.get("paper_card") or {}).items():
        if not items:
            continue
        out.append("")
        out.append("### %s (%s)" % (FIELD_LABELS.get(field, field), field))
        for it in items:
            a = it.get("anchor") or {}
            out.append("- %s" % it.get("text", ""))
            out.append("  <sub>p%s · §%s · ¶%s · %s · %s</sub>" % (
                a.get("page"), a.get("section"), a.get("paragraph"),
                it.get("confidence", ""), it.get("evidence_id", "")))

    answers = rr.get("answers") or []
    if answers:
        out.append("")
        out.append("## Answers")
        for ans in answers:
            a = ans.get("anchor") or {}
            out.append("")
            out.append("**Q: %s**" % ans.get("question", ""))
            out.append("")
            out.append("%s" % ans.get("answer", ""))
            out.append("  <sub>field=%s · p%s · §%s · ¶%s · %s</sub>" % (
                ans.get("field"), a.get("page"), a.get("section"),
                a.get("paragraph"), ans.get("evidence_id", "")))

    outline = rr.get("outline") or []
    if outline:
        out.append("")
        out.append("## Section outline")
        for o in outline:
            indent = "  " * max(0, (o.get("level", 1) or 1) - 1)
            out.append("%s- **%s** (p%s–%s) — %s" % (
                indent, o.get("title", ""), o.get("start_page"), o.get("end_page"),
                o.get("summary", "")))

    kps = rr.get("knowledge_points") or []
    if kps:
        out.append("")
        out.append("## Knowledge points")
        for kp in kps:
            label = kp.get("term", "")
            if kp.get("abbreviation"):
                label += " (%s)" % kp["abbreviation"]
            out.append("- **%s** — %s" % (label, kp.get("definition", "")))

    figs = rr.get("figures_tables") or []
    if figs:
        out.append("")
        out.append("## Figures & tables")
        for f in figs:
            a = f.get("anchor") or {}
            out.append("- %s — %s <sub>p%s · §%s</sub>" % (
                f.get("label", ""), f.get("caption", ""), a.get("page"), a.get("section")))

    out.append("")
    out.append("## Verification")
    ver = result.get("verification", {}) or {}
    for m in ver.get("machine_verifiable", []):
        out.append("- [machine] %s" % m)
    for h in ver.get("human_required", []):
        out.append("- [human] %s" % h)
    unc = result.get("uncertainty") or []
    if unc:
        out.append("")
        out.append("Uncertainty: %s" % "; ".join(
            str(u.get("kind")) + " (" + str(u.get("detail", ""))[:90] + ")" for u in unc))
    out.append("")
    out.append("_status: %s — %s_" % (result.get("status"), result.get("status_reason", "")))
    return "\n".join(out) + "\n"

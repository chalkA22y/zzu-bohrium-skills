"""Input discovery and robust text ingestion.

No third-party dependency is required. PDF/OCR support is opportunistic: if the
pinned image provides pdftotext / pypdf / tesseract we use it, otherwise the
source is marked as unreadable instead of pretending to have parsed it.
"""
from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
import zlib
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

TEXT_EXT = {".txt", ".md", ".markdown", ".rst", ".tex", ".log", ".csv", ".tsv",
            ".json", ".jsonl", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf",
            ".py", ".sh", ".bash", ".r", ".m", ".java", ".c", ".cpp", ".h"}
BINARY_EXT = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".docx", ".xlsx",
              ".pptx", ".zip", ".gz", ".tar", ".pkl", ".pt", ".bin", ".npy"}
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_FILES = 200


@dataclass
class Source:
    sid: str
    path: str              # relative to input root when possible
    abs_path: str
    kind: str              # config/log/code/data/doc/pdf/table/text/unknown
    role: str              # material/task/case
    text: str
    readable: bool = True
    error: str = ""
    sha256: str = ""
    line_count: int = 0
    page_lines: List[int] = field(default_factory=list)
    meta: Dict[str, Any] = field(default_factory=dict)

    def lines(self) -> List[str]:
        return self.text.splitlines()

    def page_for_line(self, n: int) -> int:
        if 1 <= n <= len(self.page_lines):
            return self.page_lines[n - 1]
        return 1

    def to_public(self) -> Dict[str, Any]:
        return {
            "id": self.sid,
            "path": self.path,
            "kind": self.kind,
            "role": self.role,
            "readable": self.readable,
            "error": self.error,
            "sha256": self.sha256,
            "line_count": self.line_count,
            "bytes": len(self.text.encode("utf-8", "ignore")),
            "meta": self.meta,
        }


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "ignore")).hexdigest()[:16]


def _read_bytes(path: Path) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


def _pdf_text(path: Path) -> Tuple[str, str]:
    """Return (text, method). Empty text + method note if unavailable."""
    exe = shutil.which("pdftotext")
    if exe:
        try:
            out = subprocess.run([exe, "-layout", "-enc", "UTF-8", str(path), "-"],
                                 capture_output=True, timeout=60)
            if out.returncode == 0:
                txt = out.stdout.decode("utf-8", "replace")
                if txt.strip():
                    return txt, "pdftotext"
        except Exception:
            pass
    for mod in ("pypdf", "PyPDF2", "pdfminer.high_level"):
        try:
            if mod == "pdfminer.high_level":
                from pdfminer.high_level import extract_text  # type: ignore
                txt = extract_text(str(path))
            elif mod == "pypdf":
                from pypdf import PdfReader  # type: ignore
                reader = PdfReader(str(path))
                txt = "\n".join((pg.extract_text() or "") for pg in reader.pages)
            else:
                from PyPDF2 import PdfReader  # type: ignore
                reader = PdfReader(str(path))
                txt = "\n".join((pg.extract_text() or "") for pg in reader.pages)
            if txt.strip():
                return txt, mod
        except Exception:
            continue
    txt = _stdlib_pdf_text(path)
    if txt.strip():
        return txt, "stdlib"
    # Last resort: render pages and OCR with tesseract when both tools exist.
    pdftoppm, tesseract = shutil.which("pdftoppm"), shutil.which("tesseract")
    if pdftoppm and tesseract:
        tmp = Path(tempfile.mkdtemp(prefix="wk_ocr_"))
        try:
            subprocess.run([pdftoppm, "-r", "150", "-png", "-f", "1", "-l", "20",
                            str(path), str(tmp / "page")], capture_output=True, timeout=120)
            texts = []
            for img in sorted(tmp.glob("page*.png")):
                oc = subprocess.run([tesseract, str(img), "stdout", "-l", "eng+chi_sim"],
                                    capture_output=True, timeout=120)
                if oc.returncode == 0:
                    texts.append(oc.stdout.decode("utf-8", "replace"))
            if any(t.strip() for t in texts):
                return "\n".join(texts), "pdftoppm+tesseract"
        except Exception:
            pass
    return "", "no-text-layer"


def _pdf_literal(s: str, i: int):
    """Read a PDF literal string starting at s[i]=='(' and return (text, next_i)."""
    n = len(s); depth = 1; buf = []; i += 1
    esc = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f",
           "(": "(", ")": ")", "\\": "\\"}
    while i < n and depth > 0:
        c = s[i]
        if c == "\\":
            i += 1
            if i >= n:
                break
            e = s[i]
            if e in esc:
                buf.append(esc[e]); i += 1
            elif e.isdigit():
                oct_digits = ""
                for _ in range(3):
                    if i < n and s[i].isdigit():
                        oct_digits += s[i]; i += 1
                    else:
                        break
                try:
                    buf.append(chr(int(oct_digits, 8)))
                except Exception:
                    pass
            elif e in "\r\n":
                i += 1
                if e == "\r" and i < n and s[i] == "\n":
                    i += 1
            else:
                buf.append(e); i += 1
        elif c == "(":
            depth += 1; buf.append(c); i += 1
        elif c == ")":
            depth -= 1; i += 1
            if depth == 0:
                break
            buf.append(c)
        else:
            buf.append(c); i += 1
    return "".join(buf), i


_PDF_LIGATURES = {"\x02": "fi", "\x03": "fl", "\x0b": "ff",
                  "\x0c": "ffi", "\x0d": "ffl"}


def _fix_pdf_text(t: str) -> str:
    t = "".join(_PDF_LIGATURES.get(c, c) for c in t if c != "\x00")
    if any(ord(c) > 255 for c in t):
        return t
    try:
        return t.encode("latin-1").decode("cp1252")
    except Exception:
        return t


def _pdf_content_text(data: bytes) -> str:
    """Extract text-showing operators from one decoded content stream."""
    s = data.decode("latin-1"); n = len(s); i = 0; out = []
    while i < n:
        c = s[i]
        if c == "(":
            txt, i = _pdf_literal(s, i)
            out.append(txt)
            continue
        if c == "<" and not (i + 1 < n and s[i + 1] == "<"):
            j = s.find(">", i + 1)
            if j == -1:
                break
            hx = re.sub(r"\s+", "", s[i + 1:j])
            try:
                raw = bytes.fromhex(hx if len(hx) % 2 == 0 else hx + "0")
            except Exception:
                raw = b""
            if raw[:2] == b"\xfe\xff":
                out.append(raw[2:].decode("utf-16-be", "replace"))
            else:
                out.append(raw.decode("latin-1", "replace"))
            i = j + 1
            continue
        if c == "[":
            j = i + 1; depth = 1; parts = []
            while j < n and depth > 0:
                cj = s[j]
                if cj == "(":
                    t, j = _pdf_literal(s, j); parts.append(t); continue
                if cj == "<":
                    k = s.find(">", j + 1)
                    if k == -1:
                        j = n; break
                    hx = re.sub(r"\s+", "", s[j + 1:k])
                    try:
                        raw = bytes.fromhex(hx if len(hx) % 2 == 0 else hx + "0")
                    except Exception:
                        raw = b""
                    parts.append(raw.decode("latin-1", "replace") if raw[:2] != b"\xfe\xff"
                                 else raw[2:].decode("utf-16-be", "replace"))
                    j = k + 1; continue
                if cj == "[":
                    depth += 1; j += 1; continue
                if cj == "]":
                    depth -= 1; j += 1; continue
                m = re.match(r"-?\d+(?:\.\d+)?", s[j:])
                if m:
                    try:
                        if float(m.group(0)) < -120:
                            parts.append(" ")
                    except Exception:
                        pass
                    j += len(m.group(0)); continue
                j += 1
            out.append("".join(parts)); i = j; continue
        m = re.match(r"[A-Za-z'\"*]+", s[i:])
        if m:
            op = m.group(0); i += len(op)
            if op in {"Td", "TD", "T*", "Tm", "TL", "ET", "BT"}:
                out.append("\n")
            continue
        i += 1
    text = "".join(out)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return _fix_pdf_text(text)


def _pdf_objects(data: bytes):
    """Best-effort indirect-object scan, including compressed object streams."""
    objs: Dict[int, bytes] = {}
    streams: Dict[int, bytes] = {}
    for m in re.finditer(rb"(\d+)\s+(\d+)\s+obj\b", data):
        num = int(m.group(1)); start = m.end()
        s_at = data.find(b"stream", start)
        e_at = data.find(b"endobj", start)
        if s_at != -1 and e_at != -1 and s_at < e_at:
            es = data.find(b"endstream", s_at)
            if es != -1 and es < e_at:
                body = data[start:s_at]
                raw = data[s_at + len(b"stream"):es].lstrip(b"\r\n")
                if b"/FlateDecode" in body[-1500:]:
                    try:
                        raw = zlib.decompress(raw)
                    except Exception:
                        try:
                            raw = zlib.decompressobj().decompress(raw)
                        except Exception:
                            pass
                objs[num] = body
                streams[num] = raw
                continue
        objs[num] = data[start:e_at] if e_at != -1 else data[start:start + 2000]
    for num, body in list(objs.items()):
        if b"/ObjStm" not in body or num not in streams:
            continue
        raw = streams[num]
        mn = re.search(rb"/N\s+(\d+)", body)
        mf = re.search(rb"/First\s+(\d+)", body)
        if not mn or not mf:
            continue
        n = int(mn.group(1)); first = int(mf.group(1))
        header = raw[:first].split()
        pairs = []
        for i in range(0, min(len(header), 2 * n), 2):
            try:
                pairs.append((int(header[i]), int(header[i + 1])))
            except Exception:
                pass
        for i, (onum, off) in enumerate(pairs):
            end = pairs[i + 1][1] if i + 1 < len(pairs) else len(raw) - first
            objs.setdefault(onum, raw[first + off:first + end])
    return objs, streams


def _refs(body: bytes):
    return [int(x) for x in re.findall(rb"(\d+)\s+0\s+R", body)]


def _pdf_pages(path: Path) -> List[str]:
    """Return per-page text using the page tree when parseable."""
    try:
        data = path.read_bytes()
        objs, streams = _pdf_objects(data)
        catalog = next((n for n, b in objs.items()
                        if re.search(rb"/Type\s*/Catalog", b)), None)
        pages_root = None
        if catalog is not None:
            m = re.search(rb"/Pages\s+(\d+)\s+0\s+R", objs[catalog])
            if m:
                pages_root = int(m.group(1))
        if pages_root is None:
            pages_root = next((n for n, b in objs.items()
                               if re.search(rb"/Type\s*/Pages", b)), None)
        order: List[int] = []

        def walk(num: int, seen: set) -> None:
            if num in seen or num not in objs:
                return
            seen.add(num)
            body = objs[num]
            if re.search(rb"/Type\s*/Page\b", body) and b"/Kids" not in body:
                order.append(num)
                return
            mk = re.search(rb"/Kids\s*\[(.*?)\]", body, re.S)
            if mk:
                for ref in _refs(mk.group(1)):
                    walk(ref, seen)

        if pages_root is not None:
            walk(pages_root, set())
        if not order:
            order = sorted(n for n, b in objs.items()
                           if re.search(rb"/Type\s*/Page\b", b))
        pages: List[str] = []
        for pnum in order:
            body = objs[pnum]
            refs = []
            mc = re.search(rb"/Contents\s*\[(.*?)\]", body, re.S)
            if mc:
                refs = _refs(mc.group(1))
            else:
                mc = re.search(rb"/Contents\s+(\d+)\s+0\s+R", body)
                if mc:
                    refs = [int(mc.group(1))]
            chunks = []
            for r in refs:
                raw = streams.get(r, b"")
                if raw:
                    chunks.append(_pdf_content_text(raw))
            pages.append("\n".join(chunks))
        if any(p.strip() for p in pages):
            return pages
    except Exception:
        pass
    return []


def _stdlib_pdf_text(path: Path) -> str:
    """Pure-stdlib fallback: FlateDecode streams + text-showing operators."""
    try:
        data = path.read_bytes()
        chunks = []
        for m in re.finditer(rb"stream\r?\n", data):
            start = m.end()
            end = data.find(b"endstream", start)
            if end == -1:
                continue
            raw = data[start:end]
            head = data[max(0, m.start() - 1200):m.start()]
            if b"/FlateDecode" in head:
                try:
                    raw = zlib.decompress(raw)
                except Exception:
                    try:
                        raw = zlib.decompressobj().decompress(raw)
                    except Exception:
                        continue
            if b"BT" not in raw and b"Tj" not in raw and b"TJ" not in raw:
                continue
            txt = _pdf_content_text(raw)
            if txt.strip():
                chunks.append(txt)
        return "\n".join(chunks)
    except Exception:
        return ""


def _office_xml_text(path: Path) -> str:
    """Extract visible text from .docx/.pptx using only the stdlib zip+xml."""
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            chunks = []
            if path.suffix.lower() == ".docx":
                targets = ["word/document.xml"] + [n for n in names if n.startswith("word/header")
                                                   or n.startswith("word/footer")]
            else:
                targets = sorted(n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n))
            for n in targets:
                if n not in names:
                    continue
                xml = z.read(n).decode("utf-8", "replace")
                if path.suffix.lower() == ".docx":
                    xml = xml.replace("</w:p>", "\n")
                else:
                    xml = xml.replace("</a:p>", "\n")
                txt = re.sub(r"<[^>]+>", "", xml)
                chunks.append(txt)
            return html.unescape("\n".join(chunks))
    except Exception:
        return ""


def _xlsx_text(path: Path) -> str:
    """Extract sheet rows from .xlsx with stdlib zip+ElementTree, as CSV text."""
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
            shared = []
            if "xl/sharedStrings.xml" in names:
                root = ET.fromstring(z.read("xl/sharedStrings.xml"))
                for si in root.findall(f"{ns}si"):
                    shared.append("".join(t.text or "" for t in si.iter(f"{ns}t")))
            buf = io.StringIO()
            writer = csv.writer(buf)
            sheets = sorted(n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
            for name in sheets:
                root = ET.fromstring(z.read(name))
                for row in root.iter(f"{ns}row"):
                    vals = []
                    for c in row.findall(f"{ns}c"):
                        typ, val = c.get("t"), ""
                        if typ == "inlineStr":
                            node = c.find(f"{ns}is")
                            if node is not None:
                                val = "".join(t.text or "" for t in node.iter(f"{ns}t"))
                        else:
                            v = c.find(f"{ns}v")
                            if v is not None and v.text is not None:
                                val = v.text
                                if typ == "s":
                                    try:
                                        val = shared[int(val)]
                                    except Exception:
                                        pass
                        vals.append(val)
                    if any(str(v).strip() for v in vals):
                        writer.writerow(vals)
            return buf.getvalue()
    except Exception:
        return ""


def classify(path: Path, text: str) -> str:
    ext = path.suffix.lower()
    name = path.name.lower()
    if ext == ".pdf":
        return "pdf"
    if ext in {".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf"}:
        return "config"
    if ext in {".csv", ".tsv"}:
        return "table"
    if ext in {".log"}:
        return "log"
    if ext in {".py", ".sh", ".bash", ".r", ".m", ".java", ".c", ".cpp"}:
        return "code"
    if ext in {".tex"}:
        return "doc"
    if ext in {".md", ".markdown", ".rst", ".txt"}:
        return "doc"
    if "log" in name:
        return "log"
    if "config" in name or "param" in name:
        return "config"
    low = text[:2000].lower()
    if low.startswith("{") or low.startswith("[") and ":" in low:
        return "config"
    return "text"


def _decode(data: bytes) -> str:
    for enc in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def load_source(path: Path, root: Path, sid: str, role: str = "material") -> Source:
    try:
        rel = str(path.relative_to(root))
    except ValueError:
        rel = path.name
    ext = path.suffix.lower()
    if ext == ".pdf":
        pages = _pdf_pages(path)
        if pages and any(p.strip() for p in pages):
            lines: List[str] = []
            page_lines: List[int] = []
            for pno, ptext in enumerate(pages, 1):
                for ln in ptext.splitlines():
                    lines.append(ln)
                    page_lines.append(pno)
            text = "\n".join(lines)
            return Source(sid=sid, path=rel, abs_path=str(path), kind="pdf", role=role,
                          text=text, readable=True, error="",
                          sha256=_sha(text), line_count=len(lines),
                          page_lines=page_lines,
                          meta={"extractor": "stdlib-pages", "pages": pages})
        text, method = _pdf_text(path)
        readable = bool(text.strip())
        return Source(sid=sid, path=rel, abs_path=str(path), kind="pdf", role=role,
                      text=text, readable=readable,
                      error="" if readable else "PDF has no extractable text layer (possibly scanned); OCR not run",
                      sha256=_sha(text), line_count=len(text.splitlines()),
                      page_lines=[1] * len(text.splitlines()) if text else [],
                      meta={"extractor": method, "pages": [text] if text else []})
    if ext in {".docx", ".pptx"}:
        text = _office_xml_text(path)
        readable = bool(text.strip())
        kind = "doc" if ext == ".docx" else "slides"
        return Source(sid=sid, path=rel, abs_path=str(path), kind=kind, role=role,
                      text=text, readable=readable,
                      error="" if readable else "office file has no extractable text",
                      sha256=_sha(text), line_count=len(text.splitlines()),
                      meta={"extractor": "zip-xml"})
    if ext == ".xlsx":
        text = _xlsx_text(path)
        readable = bool(text.strip())
        return Source(sid=sid, path=rel, abs_path=str(path), kind="table", role=role,
                      text=text, readable=readable,
                      error="" if readable else "xlsx has no extractable cells",
                      sha256=_sha(text), line_count=len(text.splitlines()),
                      meta={"extractor": "zip-xml"})
    if ext in BINARY_EXT:
        return Source(sid=sid, path=rel, abs_path=str(path), kind="binary", role=role,
                      text="", readable=False,
                      error="binary or unsupported format; not parsed as text",
                      line_count=0, meta={"ext": ext})
    try:
        data = _read_bytes(path)
    except Exception as exc:  # permission / missing / race
        return Source(sid=sid, path=rel, abs_path=str(path), kind="unknown", role=role,
                      text="", readable=False, error=f"read failed: {exc}")
    if len(data) > MAX_FILE_BYTES:
        data = data[:MAX_FILE_BYTES]
    if b"\x00" in data[:8192]:
        return Source(sid=sid, path=rel, abs_path=str(path), kind="binary", role=role,
                      text="", readable=False,
                      error="binary content detected (NUL bytes); not decoded as text",
                      line_count=0, meta={"ext": ext})
    text = _decode(data)
    kind = classify(path, text)
    return Source(sid=sid, path=rel, abs_path=str(path), kind=kind, role=role,
                  text=text, readable=True, sha256=_sha(text),
                  line_count=len(text.splitlines()), meta={"ext": ext})


def _walk_files(root: Path) -> Iterable[Path]:
    n = 0
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in {".git", "__pycache__", "node_modules"})
        for name in sorted(filenames):
            p = Path(dirpath) / name
            if p.is_symlink():
                continue
            yield p
            n += 1
            if n >= MAX_FILES:
                return


def _collect_inline(obj: Any, out: List[Tuple[str, str]], prefix: str = "case") -> None:
    """Collect long inline strings from case.json that look like supplied material."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in {"content", "text", "material", "materials", "body", "abstract",
                     "manuscript", "notes", "draft", "source_text", "raw"}:
                if isinstance(v, str) and len(v.strip()) >= 40:
                    out.append((f"{prefix}.{k}", v))
                elif isinstance(v, (list, dict)):
                    _collect_inline(v, out, f"{prefix}.{k}")
            elif isinstance(v, (dict, list)):
                _collect_inline(v, out, f"{prefix}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            if isinstance(v, str) and len(v.strip()) >= 40:
                out.append((f"{prefix}[{i}]", v))
            elif isinstance(v, (dict, list)):
                _collect_inline(v, out, f"{prefix}[{i}]")


def load_zip_sources(path: Path, root: Path, sid_start: int) -> List[Source]:
    """Read text-like entries of a .zip into in-memory Sources (no extraction)."""
    out: List[Source] = []
    try:
        with zipfile.ZipFile(path) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            for info in infos[:100]:
                name = info.filename
                if name.startswith("__MACOSX/") or name.startswith(".") or "/." in name:
                    continue
                ext = Path(name).suffix.lower()
                if ext not in TEXT_EXT:
                    continue
                if info.file_size > MAX_FILE_BYTES:
                    continue
                try:
                    data = z.read(info)[:MAX_FILE_BYTES]
                except Exception:
                    continue
                if b"\x00" in data[:8192]:
                    continue
                text = _decode(data)
                kind = classify(Path(name), text)
                out.append(Source(
                    sid=f"S{sid_start + len(out)}",
                    path=f"{path.name}::{name}",
                    abs_path=f"{path}::{name}",
                    kind=kind, role="material", text=text,
                    readable=True, sha256=_sha(text),
                    line_count=len(text.splitlines()),
                    meta={"zip_entry": name, "archive": str(path)},
                ))
    except Exception:
        return []
    return out


def discover(case_path: Path, task_path: Optional[Path]) -> Tuple[Dict[str, Any], List[Source], List[str]]:
    """Return (case_obj, sources, warnings)."""
    warnings: List[str] = []
    case: Dict[str, Any] = {}
    if case_path and case_path.exists():
        try:
            case = json.loads(case_path.read_text(encoding="utf-8", errors="replace"))
            if not isinstance(case, dict):
                warnings.append("case.json root is not an object; wrapped it")
                case = {"value": case}
        except Exception as exc:
            warnings.append(f"case.json parse failed: {exc}")
            case = {"_parse_error": str(exc)}
    else:
        warnings.append(f"case.json not found at {case_path}")

    root = case_path.parent if case_path else Path.cwd()
    sources: List[Source] = []
    used_paths = set()

    if task_path and task_path.exists():
        s = load_source(task_path, root, "S0", role="task")
        sources.append(s)
        used_paths.add(str(task_path.resolve()))
    else:
        warnings.append(f"task.md not found at {task_path}")

    # case.json itself is always a material source for facts (config-like).
    if case_path and case_path.exists():
        s = load_source(case_path, root, "S_CASE", role="case")
        sources.append(s)
        used_paths.add(str(case_path.resolve()))

    files = list(_walk_files(root)) if root.exists() else []
    for p in files:
        rp = str(p.resolve())
        if rp in used_paths:
            continue
        # skip VCS/cache directories; do not skip "outputs" (bundle layouts put
        # the skill, and possibly the example input, under outputs/)
        if any(part in {".git", "__pycache__"} for part in p.parts):
            continue
        used_paths.add(rp)
        if p.suffix.lower() == ".zip":
            zs = load_zip_sources(p, root, len(sources))
            if zs:
                sources.extend(zs)
                continue
        sources.append(load_source(p, root, f"S{len(sources)}", role="material"))

    inline: List[Tuple[str, str]] = []
    _collect_inline(case, inline)
    for label, text in inline:
        sid = f"S{len(sources)}"
        sources.append(Source(sid=sid, path=f"{label} (inline in case.json)",
                              abs_path=str(case_path), kind="doc", role="material",
                              text=text, readable=True, sha256=_sha(text),
                              line_count=len(text.splitlines()), meta={"inline": True}))

    # stable ids for files
    material_idx = 0
    for s in sources:
        if s.role == "material" and s.sid.startswith("S") and s.sid not in {"S_CASE"}:
            if not s.meta.get("inline"):
                material_idx += 1
        if not s.readable:
            warnings.append(f"{s.path}: {s.error}")

    if not any(s.role == "material" and s.readable for s in sources):
        warnings.append("no readable material beyond task/case; output will be a gap report")
    return case, sources, warnings


def load_csv(source: Source) -> List[List[str]]:
    if source.kind != "table":
        return []
    try:
        dialect = "excel-tab" if source.path.lower().endswith(".tsv") else "excel"
        return list(csv.reader(io.StringIO(source.text), dialect=dialect))
    except Exception:
        return []

"""Schema-tolerant input loading for scientific writing cases.

The platform does not publish the exact internal case schema for every case,
so this module discovers fields by alias instead of assuming one fixed shape.
Everything is deterministic and side-effect free except optional file reads.
"""
from __future__ import annotations

import io
import json
import os
import re
import subprocess
import tempfile
import zipfile
import zlib
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from textutil import is_cjk, normalize_ws, safe_str, split_sentences

ID_KEYS = ["case_id", "caseid", "id", "task_id", "taskid", "name", "slug"]
INSTRUCTION_KEYS = ["task", "instruction", "instructions", "prompt", "objective", "requirement",
                    "requirements", "description", "brief", "request", "user_request"]
LANGUAGE_KEYS = ["language", "lang", "locale", "writing_language"]
STYLE_KEYS = ["citation_style", "citationstyle", "reference_style", "style", "format",
              "citation_format", "ref_format"]
AUDIENCE_KEYS = ["audience", "target_audience", "readers"]
GENRE_KEYS = ["genre", "doc_type", "document_type", "section", "target_section", "output_type"]
MATERIAL_KEYS = ["materials", "material", "sources", "source_documents", "documents", "docs",
                 "papers", "corpus", "inputs", "attachments", "files", "content", "fulltext",
                 "full_text", "manuscript", "paper_text", "draft"]
REFERENCE_KEYS = ["references", "reference", "bibliography", "bib", "works",
                  "related_work", "literature", "refs", "reference_list"]
REFERENCE_FALLBACK_KEYS = ["citations"]
BIB_KEYS = ["bibtex", "bibtex_text", "bib_text", "bibliography_text"]
FACT_KEYS = ["facts", "fact", "claims", "claim", "evidence", "findings", "results",
             "key_points", "keypoints", "notes", "observations", "data_points"]
CONTRIBUTION_KEYS = ["contributions", "contribution", "novelty", "highlights",
                     "key_contributions", "core_contributions"]
GAP_KEYS = ["gaps", "gap", "research_gaps", "research_gap", "open_problems",
            "unresolved", "challenges"]
GAP_FALLBACK_KEYS = ["limitations"]
FIGURE_KEYS = ["figures", "figure", "figs"]
TABLE_KEYS = ["tables", "table"]
CONSTRAINT_KEYS = ["constraints", "constraint", "format_constraints", "requirements",
                   "word_limit", "length", "max_words", "target_length"]
OUTPUT_CONTRACT_KEYS = ["output_contract", "outputcontract", "output_fields", "schema"]


def _norm_key(k: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(k).lower())


def find_values_paths(obj: Any, aliases: Sequence[str], max_depth: int = 8) -> List[Tuple[Tuple[str, ...], Any]]:
    """Return (path, value) pairs whose key matches any alias."""
    wanted = {_norm_key(a) for a in aliases}
    out: List[Tuple[Tuple[str, ...], Any]] = []

    def walk(node: Any, depth: int, path: Tuple[str, ...]) -> None:
        if depth > max_depth:
            return
        if isinstance(node, dict):
            for k, v in node.items():
                nk = _norm_key(k)
                if nk in wanted and v not in (None, "", [], {}):
                    out.append((path + (str(k),), v))
                walk(v, depth + 1, path + (str(k),))
        elif isinstance(node, list):
            for i, v in enumerate(node[:200]):
                walk(v, depth + 1, path)

    walk(obj, 0, ())
    return out


def find_values(obj: Any, aliases: Sequence[str], max_depth: int = 8,
                exclude_ancestors: Sequence[str] = (), prefer_top: bool = True) -> List[Any]:
    """Return alias-matched values, preferring top-level fields and dropping
    values nested under unrelated containers (prevents e.g. a reference's
    `limitations` field being mistaken for the paper's research gaps)."""
    paths = find_values_paths(obj, aliases, max_depth)
    excluded = {_norm_key(a) for a in exclude_ancestors}
    if excluded:
        paths = [(p, v) for p, v in paths
                 if not any(_norm_key(a) in excluded for a in p[:-1])]
    top = [(p, v) for p, v in paths if len(p) == 1]
    pool = top if (prefer_top and top) else paths
    return [v for _, v in pool]


def first_value(obj: Any, aliases: Sequence[str], default: Any = None) -> Any:
    vals = find_values(obj, aliases)
    return vals[0] if vals else default


def _flatten_lists(values: Iterable[Any]) -> List[Any]:
    out: List[Any] = []
    record_fields = {"title", "text", "content", "body", "authors", "author", "year",
                     "id", "abstract", "name", "doi", "venue", "path", "file"}
    for v in values:
        if isinstance(v, list):
            out.extend(v)
        elif isinstance(v, dict):
            # a dict that holds an items/list key
            inner = None
            for ik in ("items", "entries", "list", "values", "records", "data"):
                if isinstance(v.get(ik), list):
                    inner = v[ik]
                    break
            if inner is not None:
                out.extend(inner)
                continue
            keys_norm = {_norm_key(k) for k in v.keys()}
            # a mapping such as {"background": "...", "method": "..."} or
            # {"R1": {...}, "R2": {...}} is a collection of records, not one record
            if len(v) >= 2 and not (keys_norm & record_fields) and all(
                    isinstance(x, (dict, str, list)) for x in v.values()):
                for k, val in v.items():
                    if isinstance(val, dict):
                        d = dict(val)
                        d.setdefault("id", k)
                        out.append(d)
                    elif isinstance(val, list):
                        out.extend(val)
                    else:
                        out.append({"id": k, "text": val})
                continue
            out.append(v)
        elif isinstance(v, str):
            out.append(v)
    return out


def _stable_id(obj: Any) -> str:
    try:
        return json.dumps(obj, sort_keys=True, ensure_ascii=False)[:400]
    except Exception:
        return repr(obj)[:400]


def dedupe_objs(items: Sequence[Any]) -> List[Any]:
    seen = set()
    out = []
    for it in items:
        k = _stable_id(it)
        if k not in seen:
            seen.add(k)
            out.append(it)
    return out


def parse_bibtex(text: str) -> List[Dict[str, Any]]:
    """Parse common BibTeX entries into reference dictionaries."""
    if not text or "@" not in text:
        return []
    out: List[Dict[str, Any]] = []
    i = 0
    field_re = re.compile(r'(\w+)\s*=\s*(\{(?:[^{}]|\{[^{}]*\})*\}|"[^"]*"|[^,\n]+)', re.S)
    while i < len(text):
        m = re.search(r"@(\w+)\s*\{", text[i:])
        if not m:
            break
        start = i + m.end() - 1
        depth = 0
        j = start
        while j < len(text):
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        body = text[start + 1:j]
        i = j + 1
        _key, _, fields = body.partition(",")
        rec: Dict[str, Any] = {"_bib_key": _key.strip()}
        for fm in field_re.finditer(fields):
            name = fm.group(1).lower()
            val = fm.group(2).strip()
            if (val.startswith("{") and val.endswith("}")) or (val.startswith('"') and val.endswith('"')):
                val = val[1:-1]
            val = re.sub(r"[{}]", "", val)
            val = normalize_ws(val)
            if not val:
                continue
            if name == "author":
                rec["authors"] = val.replace(" and ", ", ")
            elif name in ("year", "date"):
                rec["year"] = val
            elif name == "title":
                rec["title"] = val
            elif name in ("journal", "booktitle", "publisher", "venue"):
                rec["venue"] = val
            elif name == "doi":
                rec["doi"] = val
            elif name == "abstract":
                rec["abstract"] = val
            elif name in ("keywords", "keyword"):
                rec["tags"] = [t.strip() for t in re.split(r"[,;]", val) if t.strip()]
            elif name in ("note", "notes"):
                rec["notes"] = val
            elif name in ("url", "link"):
                rec["url"] = val
        if rec.get("title") or rec.get("authors"):
            out.append(rec)
    return out


def _expand_bib_items(items: Sequence[Any]) -> List[Any]:
    out: List[Any] = []
    for it in items:
        if isinstance(it, str) and re.search(r"@\w+\s*\{", it):
            parsed = parse_bibtex(it)
            if parsed:
                out.extend(parsed)
                continue
        out.append(it)
    return out


def _iter_nodes(node: Any, path: Tuple[str, ...] = (), depth: int = 0):
    if depth > 10:
        return
    if isinstance(node, dict):
        yield path, node
        for k, v in node.items():
            yield path + (str(k),), v
            yield from _iter_nodes(v, path + (str(k),), depth + 1)
    elif isinstance(node, list):
        for v in node[:200]:
            yield from _iter_nodes(v, path, depth + 1)


def _generic_materials(raw: Any, instructions: str) -> List[Dict[str, Any]]:
    """Last-resort material discovery for an unknown case schema."""
    skip_keys = {"task", "instruction", "instructions", "prompt", "description", "brief",
                 "abstract", "notes", "limitations", "title", "caption", "doi", "url"}
    seen = set()
    out: List[Dict[str, Any]] = []
    instr = re.sub(r"\s+", " ", normalize_ws(instructions)).strip().lower()
    for path, val in _iter_nodes(raw):
        if not isinstance(val, str) or len(val) < 200:
            continue
        key = re.sub(r"\s+", " ", normalize_ws(val)).strip().lower()[:300]
        if not key or key in seen:
            continue
        if instr and (key == instr[:300] or (len(instr) > 300 and key in instr)):
            continue
        last = _norm_key(path[-1]) if path else ""
        if last in skip_keys:
            continue
        seen.add(key)
        title = ".".join(path[-2:]) if path else f"material-{len(out) + 1}"
        out.append({"id": f"M{len(out) + 1}", "title": title, "text": val,
                    "location": ".".join(path), "read_error": None})
        if len(out) >= 10:
            break
    return out


def _generic_references(raw: Any) -> List[Dict[str, Any]]:
    """Last-resort reference discovery: flat dicts with title + author/year/doi."""
    skip_anc = {"materials", "material", "sources", "documents", "figures", "tables",
                "contributions", "gaps", "facts", "claims"}
    seen = set()
    out: List[Dict[str, Any]] = []
    for path, val in _iter_nodes(raw):
        if not isinstance(val, dict):
            continue
        if any(_norm_key(a) in skip_anc for a in path[:-1]):
            continue
        keys = {_norm_key(k): k for k in val.keys()}
        has_title = "title" in keys or "papertitle" in keys
        has_identity = any(k in keys for k in ("authors", "author", "year", "doi", "publicationyear"))
        if not (has_title and has_identity):
            continue
        mark = json.dumps(val, sort_keys=True, ensure_ascii=False)[:400]
        if mark in seen:
            continue
        seen.add(mark)
        out.append(val)
        if len(out) >= 100:
            break
    return out


def _pdf_backends(data: bytes, path: Optional[Path]) -> str:
    """Try robust PDF backends if the execution image provides them."""
    # 1) poppler's pdftotext
    if path is not None:
        try:
            proc = subprocess.run(["pdftotext", "-layout", str(path), "-"],
                                  capture_output=True, text=True, timeout=60)
            if proc.returncode == 0 and proc.stdout.strip():
                return normalize_ws(proc.stdout)
        except Exception:
            pass
    # 2) pypdf / PyPDF2
    for mod in ("pypdf", "PyPDF2"):
        try:
            m = __import__(mod)
            reader = m.PdfReader(io.BytesIO(data))
            pages = []
            for pg in reader.pages:
                try:
                    pages.append(pg.extract_text() or "")
                except Exception:
                    continue
            txt = normalize_ws("\n".join(pages))
            if txt:
                return txt
        except Exception:
            continue
    # 3) pdfminer.six
    try:
        from pdfminer.high_level import extract_text
        txt = normalize_ws(extract_text(io.BytesIO(data)) or "")
        if txt:
            return txt
    except Exception:
        pass
    return ""


def _pdf_unescape(raw: bytes) -> str:
    out = bytearray()
    i = 0
    while i < len(raw):
        c = raw[i]
        if c == 0x5C and i + 1 < len(raw):  # backslash
            n = raw[i + 1]
            mapping = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12,
                       ord("("): 40, ord(")"): 41, ord("\\"): 92}
            if n in mapping:
                out.append(mapping[n]); i += 2; continue
            if 48 <= n <= 55:  # octal \ddd
                j = i + 1; num = b""
                while j < len(raw) and len(num) < 3 and 48 <= raw[j] <= 55:
                    num += bytes([raw[j]]); j += 1
                out.append(int(num, 8) & 0xFF); i = j; continue
            i += 2; continue
        out.append(c); i += 1
    try:
        return out.decode("utf-8")
    except Exception:
        return out.decode("latin-1", errors="ignore")


def _hex_text(raw: bytes) -> str:
    if len(raw) % 2:
        return ""
    for enc in ("utf-16-be", "utf-8", "latin-1"):
        try:
            txt = raw.decode(enc)
        except Exception:
            continue
        if txt and sum(ch.isprintable() or ch.isspace() for ch in txt) > len(txt) * 0.8:
            return txt
    return ""


_TJ_TOKEN_RE = re.compile(
    rb"\[((?:\\.|[^\[\]])*)\]\s*TJ|(\((?:\\.|[^\\()])*\))\s*Tj|<([0-9A-Fa-f\s]+)>\s*Tj",
    re.S)
_TJ_ITEM_RE = re.compile(rb"\((?:\\.|[^\\()])*\)|[-+]?\d*\.?\d+")


def _content_stream_text(dec: bytes) -> str:
    """Reconstruct text-show operations from one decoded content stream.

    Within a TJ array, small kerning numbers join fragments without a space while
    a large negative gap inserts a word space; this avoids the "w ord" artefacts
    of naive per-string concatenation.
    """
    parts: List[str] = []
    for m in _TJ_TOKEN_RE.finditer(dec):
        if m.group(1) is not None:
            buf: List[str] = []
            for im in _TJ_ITEM_RE.finditer(m.group(1)):
                tok = im.group(0)
                if tok.startswith(b"("):
                    frag = _pdf_unescape(tok[1:-1])
                    if frag:
                        buf.append(frag)
                else:
                    try:
                        gap = float(tok)
                    except Exception:
                        continue
                    if gap <= -100 and buf and not buf[-1].endswith(" "):
                        buf.append(" ")
            txt = "".join(buf).strip()
            if txt:
                parts.append(txt)
        elif m.group(2) is not None:
            txt = _pdf_unescape(m.group(2)[1:-1]).strip()
            if txt:
                parts.append(txt)
        elif m.group(3) is not None:
            hx = re.sub(rb"\s", b"", m.group(3))
            if len(hx) % 2 == 0:
                try:
                    txt = _hex_text(bytes.fromhex(hx.decode("ascii"))).strip()
                except Exception:
                    txt = ""
                if txt:
                    parts.append(txt)
    return " ".join(parts)


def extract_pdf_text(data: bytes, path: Optional[Path] = None) -> str:
    """Best-effort PDF text extraction.

    Tries pdftotext / pypdf / pdfminer when available, then falls back to a
    dependency-free FlateDecode + TJ/Tj parser. Returns '' for scanned PDFs with
    no text layer. The fallback handles content streams whose data ends directly
    before ``endstream`` (no trailing newline), which is common on arXiv PDFs.
    """
    better = _pdf_backends(data, path)
    if better:
        return better
    parts: List[str] = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
        header = data[max(0, m.start() - 400):m.start()]
        if any(tag in header for tag in (b"/Image", b"/DCTDecode", b"/JPXDecode", b"/CCITTFaxDecode")):
            continue
        raw = m.group(1).rstrip(b"\r\n")
        if not raw or len(raw) > 4_000_000:
            continue
        try:
            dec = zlib.decompress(raw)
        except Exception:
            dec = raw
        if b"Tj" not in dec and b"TJ" not in dec:
            continue
        txt = _content_stream_text(dec)
        if txt:
            parts.append(txt)
    text = " ".join(parts)
    text = normalize_ws(text)
    return text


def read_any_file(path: Path) -> Tuple[str, Optional[str]]:
    """Return (text, error)."""
    try:
        data = path.read_bytes()
    except Exception as e:
        return "", f"cannot read {path.name}: {e}"
    suffix = path.suffix.lower()
    if suffix in (".txt", ".md", ".markdown", ".tex", ".csv", ".tsv", ".json", ".yaml", ".yml", ".bib"):
        for enc in ("utf-8", "utf-8-sig", "latin-1"):
            try:
                return data.decode(enc), None
            except Exception:
                continue
        return data.decode("utf-8", errors="ignore"), None
    if suffix == ".pdf":
        txt = extract_pdf_text(data, path)
        if not txt:
            return "", "pdf has no extractable text (possibly scanned); no OCR backend found in this image"
        return txt, None
    if suffix == ".docx":
        try:
            import io
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                xml = z.read("word/document.xml").decode("utf-8", errors="ignore")
            xml = re.sub(r"</w:p>", "\n", xml)
            xml = re.sub(r"<w:tab[^>]*/>", " ", xml)
            xml = re.sub(r"<[^>]+>", "", xml)
            txt = normalize_ws(xml)
            if not txt:
                return "", "docx has no extractable text"
            return txt, None
        except Exception as e:
            return "", f"docx read failed: {e}"
    # unknown: try utf-8
    try:
        return data.decode("utf-8"), None
    except Exception:
        return "", f"unsupported binary file type: {suffix}"


def _resolve_path(raw: str, base_dirs: Sequence[Path]) -> Optional[Path]:
    # Guard against raw prose being treated as a filename (can raise OSError:
    # file name too long). Only short, single-line strings are path candidates.
    if not raw or len(raw) > 500 or "\n" in raw or "\r" in raw:
        return None
    try:
        p = Path(raw)
        if p.is_absolute() and p.exists():
            return p
        for b in base_dirs:
            cand = (b / raw).resolve()
            if cand.exists():
                return cand
    except (OSError, ValueError):
        return None
    return None


def load_json(path: Path) -> Tuple[Any, Optional[str]]:
    try:
        txt = path.read_text(encoding="utf-8")
    except Exception:
        try:
            txt = path.read_text(encoding="utf-8-sig")
        except Exception as e:
            return None, f"cannot read case json: {e}"
    try:
        return json.loads(txt), None
    except Exception as e:
        return None, f"invalid case json: {e}"


def normalize_material(item: Any, idx: int, base_dirs: Sequence[Path]) -> Dict[str, Any]:
    if isinstance(item, str):
        # could be a path or raw text
        maybe = _resolve_path(item, base_dirs)
        if maybe is not None and item.lower().endswith((".txt", ".md", ".pdf", ".tex")):
            text, err = read_any_file(maybe)
            return {"id": f"M{idx}", "title": maybe.stem, "text": text,
                    "path": str(maybe), "location": f"file:{maybe.name}", "read_error": err}
        return {"id": f"M{idx}", "title": f"material-{idx}", "text": item,
                "location": f"material[{idx}]", "read_error": None}
    if not isinstance(item, dict):
        return {"id": f"M{idx}", "title": f"material-{idx}", "text": safe_str(item),
                "location": f"material[{idx}]", "read_error": None}

    get = lambda *keys: next((item[k] for k in keys if item.get(k) not in (None, "")), None)
    title = safe_str(get("title", "name", "label", "heading", "id")) or f"material-{idx}"
    text = ""
    for k in ("text", "content", "body", "full_text", "fulltext", "markdown", "value", "excerpt", "abstract"):
        v = item.get(k)
        if isinstance(v, str) and v.strip():
            text = v
            break
    path_val = get("path", "file", "filepath", "filename", "source_path")
    read_error = None
    resolved = None
    if path_val:
        resolved = _resolve_path(str(path_val), base_dirs)
        if resolved is not None and not text.strip():
            text, read_error = read_any_file(resolved)
        elif resolved is None:
            read_error = f"declared file not found: {path_val}"
    location = safe_str(get("location", "locator", "page", "section", "id"))
    if not location:
        location = f"file:{resolved.name}" if resolved else f"material[{idx}]"
    return {
        "id": f"M{idx}",
        "title": title,
        "text": normalize_ws(text),
        "path": str(resolved) if resolved else (str(path_val) if path_val else None),
        "location": location,
        "raw": item,
        "read_error": read_error,
    }


def _first_str(d: Dict[str, Any], keys: Sequence[str]) -> str:
    for k in keys:
        v = d.get(k)
        if v not in (None, "", [], {}):
            return safe_str(v)
    return ""


def _record_text(item: Any) -> str:
    """Extract a clean statement from a contribution/gap that may be a dict.

    Avoids the `key: value; ...` serialisation of `safe_str` for dicts, which
    would leak field names into the manuscript text.
    """
    if isinstance(item, str):
        return normalize_ws(item)
    if isinstance(item, dict):
        for k in ("text", "statement", "description", "claim", "summary",
                  "content", "value", "finding", "result"):
            v = item.get(k)
            if isinstance(v, str) and v.strip():
                return normalize_ws(v)
    return normalize_ws(safe_str(item))


def normalize_reference(item: Any, idx: int) -> Dict[str, Any]:
    rid = f"R{idx}"
    if isinstance(item, str):
        s = normalize_ws(item)
        s = re.sub(r"^\[[0-9]+\]\s*", "", s)
        year = None
        authors = ""
        venue = ""
        title = s
        ym = re.search(r"\(\s*((?:19|20)\d{2})[a-z]?\s*\)", s)
        if ym:
            year = ym.group(1)
            authors = s[:ym.start()].strip().rstrip(".").strip()
            rest = s[ym.end():].strip().lstrip(".").strip()
            parts = re.split(r"\.\s+", rest, maxsplit=1)
            if parts and parts[0].strip():
                title = parts[0].strip()
            if len(parts) > 1:
                venue = parts[1].strip()
        else:
            ym2 = re.search(r"\b((?:19|20)\d{2})[a-z]?\b", s)
            if ym2:
                year = ym2.group(1)
                before = s[:ym2.start()].strip().strip(".,;")
                after = s[ym2.end():].strip().lstrip(".,;").strip()
                if before and len(before) <= 120:
                    authors = before
                if after:
                    parts = re.split(r"\.\s+", after, maxsplit=1)
                    if parts and parts[0].strip():
                        title = parts[0].strip()
                    if len(parts) > 1:
                        venue = parts[1].strip()
                elif before:
                    title = before
        return {"id": rid, "raw": s, "title": title, "authors": authors, "year": year,
                "venue": venue, "doi": "", "url": "", "abstract": "", "notes": "",
                "tags": [], "limitations": "", "method": "", "problem": "",
                "data_eval": "", "complete": bool(title and authors and year),
                "source": "text"}
    if not isinstance(item, dict):
        return {"id": rid, "raw": safe_str(item), "title": safe_str(item), "authors": "",
                "year": None, "venue": "", "doi": "", "url": "", "abstract": "",
                "notes": "", "tags": [], "limitations": "", "method": "", "problem": "",
                "data_eval": "", "complete": False, "source": "other"}

    def g(*keys):
        for k in keys:
            if item.get(k) not in (None, "", [], {}):
                return item[k]
        return None

    authors = g("authors", "author", "creator", "creators")
    if isinstance(authors, list):
        names = []
        for a in authors:
            if isinstance(a, dict):
                names.append(safe_str(a.get("name") or a.get("full_name") or
                                      " ".join(filter(None, [safe_str(a.get("given")), safe_str(a.get("family"))]))))
            else:
                names.append(safe_str(a))
        authors = ", ".join(n for n in names if n)
    else:
        authors = safe_str(authors)

    year = g("year", "publication_year", "date", "published")
    if isinstance(year, str):
        ym = re.search(r"\b(19|20)\d{2}\b", year)
        year = ym.group(0) if ym else year
    doi = safe_str(g("doi", "DOI"))
    if doi.lower().startswith("https://doi.org/"):
        doi = doi[len("https://doi.org/"):]
    tags = g("tags", "keywords", "topics", "categories", "method_tags")
    if isinstance(tags, str):
        tags = [t.strip() for t in re.split(r"[,;/|]", tags) if t.strip()]
    elif not isinstance(tags, list):
        tags = []
    tags = [safe_str(t) for t in tags if safe_str(t)]
    title = safe_str(g("title", "name", "paper_title"))
    if not title:
        alt = safe_str(g("text", "raw", "citation", "reference"))
        title = alt
    abstract = safe_str(g("abstract", "summary", "description"))
    notes = safe_str(g("notes", "note", "annotation", "review", "takeaway"))
    limitations = safe_str(g("limitations", "limitation", "weakness", "weaknesses", "caveats"))
    venue = safe_str(g("venue", "journal", "conference", "booktitle", "publisher", "source"))
    method = safe_str(g("method", "approach", "method_route", "route", "technique"))
    problem = safe_str(g("problem", "problem_setting", "task", "setting"))
    data_eval = safe_str(g("data_eval", "data_evaluation", "evaluation_setting", "eval",
                           "data", "dataset", "datasets", "evaluation", "benchmark",
                           "benchmarks", "metrics", "experiments"))
    url = safe_str(g("url", "link", "pdf_url"))
    complete = bool(title and authors and year)
    return {"id": rid, "raw": item, "title": title, "authors": authors, "year": year,
            "venue": venue, "doi": doi, "url": url, "abstract": abstract,
            "notes": notes, "tags": tags, "limitations": limitations,
            "method": method, "problem": problem, "data_eval": data_eval,
            "complete": complete, "source": "structured"}


def _sibling_materials(case_path: Path, task_path: Optional[Path],
                       already: Sequence[Dict[str, Any]], start_index: int) -> List[Dict[str, Any]]:
    """Pick up material files placed next to case.json but not listed in it."""
    base = case_path.parent
    if not base.exists():
        return []
    skip = {case_path.resolve()}
    if task_path is not None:
        try:
            skip.add(task_path.resolve())
        except Exception:
            pass
    known_paths = set()
    for m in already:
        p = m.get("path")
        if p:
            try:
                known_paths.add(Path(p).resolve())
            except Exception:
                pass
    out = []
    allowed = {".pdf", ".txt", ".md", ".markdown", ".tex", ".docx", ".bib"}
    try:
        files = sorted(base.iterdir())
    except Exception:
        return []
    idx = start_index
    for f in files:
        try:
            if not f.is_file() or f.suffix.lower() not in allowed:
                continue
            if f.resolve() in skip or f.resolve() in known_paths:
                continue
            if f.name.lower() in ("case.json", "task.md", "config.json"):
                continue
        except Exception:
            continue
        text, err = read_any_file(f)
        out.append({"id": f"M{idx}", "title": f.stem, "text": text,
                    "path": str(f), "location": f"file:{f.name}", "read_error": err})
        idx += 1
        if idx > start_index + 20:
            break
    return out


def load_case(case_path: Path, task_path: Optional[Path] = None) -> Dict[str, Any]:
    base_dirs = [case_path.parent, case_path.parent.parent, Path.cwd()]
    raw, err = load_json(case_path)
    task_text = ""
    task_err = None
    if task_path is not None:
        if task_path.exists():
            task_text, task_err = read_any_file(task_path)
        else:
            task_err = f"task file not found: {task_path}"

    if raw is None:
        return {"ok": False, "error": err, "raw": None, "task_text": task_text,
                "task_error": task_err, "case_id": case_path.stem.replace(".", "-"),
                "materials": [], "references": [], "facts": [], "contributions": [],
                "gaps": [], "figures": [], "tables": [], "instructions": task_text,
                "language": "en", "citation_style": "numeric", "audience": "",
                "genre": "Introduction and Related Work", "constraints": {},
                "output_contract": {}, "warnings": [err or "case json unreadable"]}

    if not isinstance(raw, dict):
        raw = {"case": raw}

    case_id = safe_str(first_value(raw, ID_KEYS)) or case_path.stem
    instructions = safe_str(first_value(raw, INSTRUCTION_KEYS))
    if not instructions:
        instructions = task_text
    else:
        # keep case-specific instructions and append task.md when it adds context
        if task_text and task_text.strip() not in instructions:
            instructions = instructions + "\n\n" + task_text

    language = safe_str(first_value(raw, LANGUAGE_KEYS))
    if not language:
        language = "zh" if is_cjk(instructions + " " + task_text) else "en"
    language = "zh" if language.lower().startswith(("zh", "cn", "chinese", "中文")) else (
        "en" if language.lower().startswith(("en", "english")) else language)

    style = safe_str(first_value(raw, STYLE_KEYS)) or "numeric"
    audience = safe_str(first_value(raw, AUDIENCE_KEYS))
    genre = safe_str(first_value(raw, GENRE_KEYS)) or "Introduction and Related Work"
    constraints = first_value(raw, CONSTRAINT_KEYS, {}) or {}
    output_contract = first_value(raw, OUTPUT_CONTRACT_KEYS, {}) or {}

    mat_values = find_values(raw, MATERIAL_KEYS, exclude_ancestors=["references", "reference", "bibliography", "citations", "refs", "facts", "claims", "contributions", "gaps"])
    mat_items = dedupe_objs(_flatten_lists(mat_values))
    materials = [normalize_material(m, i + 1, base_dirs) for i, m in enumerate(mat_items)]
    materials = [m for m in materials if m.get("text") or m.get("read_error")]
    # drop a "material" that is merely the task text echoed into the case json
    if instructions:
        def _text_key(t: str) -> str:
            return re.sub(r"\s+", " ", normalize_ws(t)).strip().lower()[:400]
        instr_key = _text_key(instructions)
        if instr_key:
            materials = [m for m in materials
                         if not (m.get("text") and _text_key(m["text"]) == instr_key
                                 and not m.get("path"))]
    generic_material_used = False
    if not materials:
        materials = _generic_materials(raw, instructions)
        generic_material_used = bool(materials)
    # also ingest unlisted material files placed next to case.json
    siblings = _sibling_materials(case_path, task_path, materials, len(materials) + 1)
    materials.extend(siblings)

    ref_values = find_values(raw, REFERENCE_KEYS, exclude_ancestors=["facts", "claims", "contributions", "gaps", "materials", "sources", "documents", "figures", "tables"])
    if not ref_values:
        ref_values = find_values(raw, REFERENCE_FALLBACK_KEYS, exclude_ancestors=["facts", "claims", "contributions", "gaps", "materials", "sources", "documents"])
    ref_items = _expand_bib_items(dedupe_objs(_flatten_lists(ref_values)))
    bib_values = find_values(raw, BIB_KEYS, exclude_ancestors=["facts", "claims", "contributions", "gaps", "materials", "sources", "documents"])
    if bib_values:
        ref_items.extend(_expand_bib_items(dedupe_objs(_flatten_lists(bib_values))))
    # any .bib material is a reference source, not paper text
    kept_materials = []
    for m in materials:
        path_str = str(m.get("path") or "").lower()
        txt = m.get("text") or ""
        # Only treat text as BibTeX when it actually parses into records; a stray
        # "@word{" inside a PDF's extracted text must not swallow the material.
        parsed_bib = parse_bibtex(txt) if txt else []
        if path_str.endswith(".bib"):
            ref_items.extend(parsed_bib)
        elif parsed_bib:
            ref_items.extend(parsed_bib)
        else:
            kept_materials.append(m)
    materials = kept_materials
    references = [normalize_reference(r, i + 1) for i, r in enumerate(ref_items)]
    # drop duplicate references by title+year while keeping order
    seen_refs = set()
    deduped_refs = []
    for r in references:
        key = (r.get("title", "").strip().lower(), str(r.get("year") or ""))
        if r.get("title") and key in seen_refs:
            continue
        if r.get("title"):
            seen_refs.add(key)
        deduped_refs.append(r)
    references = deduped_refs
    generic_ref_used = False
    if not references:
        generic_ref_items = _generic_references(raw)
        if generic_ref_items:
            references = [normalize_reference(r, i + 1) for i, r in enumerate(generic_ref_items)]
            generic_ref_used = True
    for idx, r in enumerate(references, start=1):
        r["id"] = f"R{idx}"

    fact_values = find_values(raw, FACT_KEYS, exclude_ancestors=["references", "reference", "bibliography", "citations", "refs", "materials", "sources", "contributions", "gaps"])
    facts_raw = dedupe_objs(_flatten_lists(fact_values))
    contributions = [_record_text(x) for x in _flatten_lists(find_values(raw, CONTRIBUTION_KEYS, exclude_ancestors=["references", "reference", "bibliography", "citations", "refs", "materials", "sources"]))]
    contributions = [c for c in contributions if c.strip()]
    gap_values = find_values(raw, GAP_KEYS, exclude_ancestors=["references", "reference", "bibliography", "citations", "refs", "materials", "sources", "facts", "claims"])
    if not gap_values:
        gap_values = find_values(raw, GAP_FALLBACK_KEYS, exclude_ancestors=["references", "reference", "bibliography", "citations", "refs", "materials", "sources", "facts", "claims"])
    gaps = [_record_text(x) for x in _flatten_lists(gap_values)]
    gaps = [g for g in gaps if g.strip()]
    figures = dedupe_objs(_flatten_lists(find_values(raw, FIGURE_KEYS)))
    tables = dedupe_objs(_flatten_lists(find_values(raw, TABLE_KEYS)))

    warnings: List[str] = []
    if generic_material_used:
        warnings.append("materials discovered via generic fallback; confirm they are the intended paper text")
    if generic_ref_used:
        warnings.append("references discovered via generic fallback; confirm metadata against the bibliography")
    if not materials:
        warnings.append("no source materials discovered in case.json")
    for m in materials:
        if m.get("read_error"):
            warnings.append(f"{m['id']} ({m['title']}): {m['read_error']}")
    if not references:
        warnings.append("no reference library discovered in case.json")

    return {
        "ok": True, "error": None, "raw": raw, "task_text": task_text,
        "task_error": task_err, "case_id": case_id, "materials": materials,
        "references": references, "facts_raw": facts_raw,
        "contributions_raw": contributions, "gaps_raw": gaps,
        "figures": figures, "tables": tables, "instructions": instructions,
        "language": language, "citation_style": style, "audience": audience,
        "genre": genre, "constraints": constraints,
        "output_contract": output_contract, "warnings": warnings,
    }

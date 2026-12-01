"""Input discovery and tolerant parsing for literature cases.

The evaluation platform supplies /input/case.json plus material files.  The exact
file shapes have varied between revisions of this challenge, so this module does
not hard-code a single layout.  It discovers known filenames, follows relative
paths declared by the case, and parses JSON / JATS XML / plain text into a stable
paper + paragraph representation.

Every paragraph keeps the identifier that the source itself exposes.  If a source
has no paragraph identifier we generate one and mark ``id_source="generated"`` so
downstream evidence never pretends a generated id is an organizer JATS id.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import xml.etree.ElementTree as ET

from . import pdftext

KNOWN_FILES = [
    "corpus-manifest.json",
    "material.json",
    "primary-material.json",
    "secondary-material.json",
    "task.md",
]

# Files that are inputs-by-role or produced by this skill, never standalone papers.
# Skipping them prevents re-ingesting our own result/exports or the case's lexicon
# and output-contract files as if they were papers.
SKIP_FILES = {
    "case.json", "task.md", "corpus-manifest.json", "corpus_manifest.json",
    "manifest.json",
    "entities.json", "lexicon.json",
    "output_contract.json", "output-contract.json", "output_schema.json",
    "result.json", "graph.json", "nodes.csv", "edges.csv",
    "graph_report.md", "graph.dot", "graph.mmd",
}

ROLE_BY_FILENAME = {
    "primary-material.json": "primary",
    "secondary-material.json": "secondary",
    "primary-material.xml": "primary",
    "secondary-material.xml": "secondary",
    "primary-publisher.txt": "primary",
    "secondary-publisher.txt": "secondary",
    "primary.xml": "primary",
    "secondary.xml": "secondary",
    "primary.json": "primary",
    "secondary.json": "secondary",
}

_TEXT_KEYS = ("text", "content", "paragraph", "body", "plain_text", "raw_text",
              "caption", "fig_caption", "figure_caption", "table_caption")
_ID_KEYS = (
    "paragraph_id", "paragraphId", "para_id", "pid", "jats_id",
    "xml_id", "id", "p_id",
)
_TITLE_KEYS = ("title", "article_title", "articleTitle", "name", "paper_title")
_DOI_KEYS = ("doi", "DOI", "Doi")
_AUTHOR_KEYS = ("authors", "author", "contributors", "creator", "creators")
_SEC_KEYS = ("section", "section_title", "sec", "heading", "chapter")
_LICENSE_KEYS = ("license", "licence", "rights", "copyright")


def _read_json(path):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return json.load(fh)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


def _clean_text(value) -> str:
    if not isinstance(value, str):
        return ""
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    # JSON/text materials sometimes embed inline JATS/HTML tags; keep the text.
    value = re.sub(r"<[A-Za-z/][^>\n]{0,200}>", "", value)
    # Drop control characters that break CSV/Excel exports; keep newline/tab.
    value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", value)
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


def _author_name(item) -> str:
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, dict):
        for key in ("name", "full_name", "fullName"):
            if isinstance(item.get(key), str) and item[key].strip():
                return item[key].strip()
        given = item.get("given") or item.get("given-names") or ""
        family = item.get("family") or item.get("surname") or ""
        joined = (" ".join([str(given).strip(), str(family).strip()])).strip()
        if joined:
            return joined
        for key in ("literal", "text"):
            if isinstance(item.get(key), str) and item[key].strip():
                return item[key].strip()
    return ""


def _authors(value) -> list:
    if isinstance(value, str):
        parts = re.split(r"[;,]\s*(?:and\s+)?", value)
        return [p.strip() for p in parts if p.strip()]
    out = []
    if isinstance(value, list):
        for item in value:
            name = _author_name(item)
            if name:
                out.append(name)
    elif isinstance(value, dict):
        # {"given": ..., "family": ...} or nested list
        name = _author_name(value)
        if name:
            out.append(name)
        else:
            for key in ("list", "items", "value"):
                if key in value:
                    out.extend(_authors(value[key]))
    return out


def _first(obj, keys, default=None):
    if not isinstance(obj, dict):
        return default
    for key in keys:
        if key in obj and obj[key] not in (None, "", [], {}):
            return obj[key]
    return default


def _looks_like_paragraph(item) -> bool:
    if isinstance(item, str):
        return len(item.strip()) >= 20
    if isinstance(item, dict):
        return any(isinstance(item.get(k), str) and len(item[k].strip()) >= 20
                   for k in _TEXT_KEYS)
    return False


def _paragraph_from_item(item, fallback_index, section=None, source_hint=""):
    if isinstance(item, str):
        text = _clean_text(item)
        pid = None
        id_source = "generated"
    elif isinstance(item, dict):
        text = ""
        for key in _TEXT_KEYS:
            if isinstance(item.get(key), str) and item[key].strip():
                text = _clean_text(item[key])
                break
        pid = None
        id_source = "source"
        for key in _ID_KEYS:
            val = item.get(key)
            if val is not None and str(val).strip():
                pid = str(val).strip()
                break
        if pid is None:
            id_source = "generated"
        if section is None:
            section = _first(item, _SEC_KEYS)
        source_hint = _first(item, ("source_id", "sourceId", "paper_id", "doi"), source_hint)
    else:
        return None
    if not text:
        return None
    pid = pid or "p%04d" % (fallback_index + 1)
    return {
        "paragraph_id": pid,
        "id_source": id_source,
        "section": section or "",
        "text": text,
        "source_hint": source_hint or "",
    }


def _walk_paragraphs(obj, out, section=None, source_hint="", depth=0):
    """Collect paragraph-like items from arbitrary nested JSON."""
    if depth > 8 or obj is None:
        return
    if isinstance(obj, list):
        for item in obj:
            if _looks_like_paragraph(item):
                para = _paragraph_from_item(item, len(out), section, source_hint)
                if para:
                    out.append(para)
            elif isinstance(item, (list, dict)):
                local_sec = section
                local_hint = source_hint
                if isinstance(item, dict):
                    maybe_sec = _first(item, _SEC_KEYS)
                    if isinstance(maybe_sec, str):
                        local_sec = maybe_sec
                    local_hint = _first(
                        item, ("source_id", "sourceId", "paper_id", "doi"), local_hint)
                _walk_paragraphs(item, out, local_sec, local_hint, depth + 1)
        return
    if isinstance(obj, dict):
        # Mapping paragraph-id -> text is a common aggregate representation.
        for key in _SEC_KEYS:
            val = obj.get(key)
            if isinstance(val, str) and val.strip():
                section = val.strip()
        source_hint = _first(
            obj, ("source_id", "sourceId", "paper_id", "doi"), source_hint)
        container_keys = (
            "paragraphs", "body", "sections", "content", "text", "materials",
            "papers", "articles", "documents", "items", "data", "records", "index",
        )
        handled = False
        for key in container_keys:
            if key in obj and obj[key] is not obj:
                handled = True
                _walk_paragraphs(obj[key], out, section, source_hint, depth + 1)
        if handled:
            return
        # dict of id->text
        textual = {k: v for k, v in obj.items() if isinstance(v, str) and len(v.strip()) >= 20}
        if textual and len(textual) >= max(1, len(obj) - 2):
            for key, val in obj.items():
                if not (isinstance(val, str) and len(val.strip()) >= 20):
                    continue
                out.append({
                    "paragraph_id": str(key),
                    "id_source": "source",
                    "section": section or "",
                    "text": _clean_text(val),
                    "source_hint": source_hint or "",
                })
            return
        if _looks_like_paragraph(obj):
            para = _paragraph_from_item(obj, len(out), section, source_hint)
            if para:
                out.append(para)


def _parse_jats(path):
    """Parse JATS-like XML into a paper dict."""
    with open(path, "rb") as fh:
        raw = fh.read()
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return None
    tag = lambda el: el.tag.split("}")[-1] if isinstance(el.tag, str) else ""

    def text_of(el):
        if el is None:
            return ""
        return _clean_text("".join(el.itertext()))

    title = ""
    for el in root.iter():
        if tag(el) in ("article-title", "title"):
            title = text_of(el)
            if title:
                break
    authors = []
    for el in root.iter():
        if tag(el) in ("contrib", "author"):
            parts = []
            for sub in el.iter():
                if tag(sub) in ("given-names", "given", "surname", "family"):
                    if text_of(sub):
                        parts.append(text_of(sub))
            name = " ".join(parts).strip()
            if name and name not in authors:
                authors.append(name)
    doi = ""
    for el in root.iter():
        if tag(el) in ("article-id",):
            kind = (el.get("pub-id-type") or el.get("id-type") or "").lower()
            val = text_of(el)
            if val and (kind == "doi" or val.startswith("10.")):
                doi = val
                break
    if not doi:
        for el in root.iter():
            if tag(el) in ("doi",):
                doi = text_of(el)
                if doi:
                    break
    license_txt = ""
    for el in root.iter():
        if tag(el) in ("license", "copyright-statement"):
            license_txt = text_of(el)
            if license_txt:
                break
    paragraphs = []
    counter = 0

    def add(text, pid, section, id_source):
        nonlocal counter
        text = _clean_text(text)
        if len(text) < 20:
            return
        counter += 1
        paragraphs.append({
            "paragraph_id": str(pid) if pid else "p%04d" % counter,
            "id_source": "source" if pid else "generated",
            "section": section or "",
            "text": text,
            "source_hint": "",
        })

    def walk(el, section=""):
        nonlocal counter
        for child in list(el):
            ct = tag(child)
            if ct == "sec":
                sec_title = ""
                for sub in child:
                    if tag(sub) in ("title", "label"):
                        sec_title = text_of(sub)
                        if sec_title:
                            break
                walk(child, sec_title or section)
            elif ct in ("p", "para"):
                pid = child.get("id") or child.get("xml:id")
                add("".join(child.itertext()), pid, section, bool(pid))
            elif ct in ("body", "article-body", "abstract", "trans-abstract"):
                walk(child, section)
            elif ct in ("list", "list-item", "boxed-text", "disp-quote"):
                walk(child, section)
            elif ct in ("table-wrap", "table", "fig", "figure"):
                # Table/figure captions are legitimate evidence locations too.
                cap = ""
                for sub in child.iter():
                    if tag(sub) in ("caption", "label", "title"):
                        cap = text_of(sub)
                        if cap:
                            break
                pid = child.get("id") or child.get("xml:id")
                if cap:
                    add(cap, pid, (section + " / " + ct).strip(" /"), bool(pid))

    # Abstract paragraphs are legitimate evidence; include them before the body.
    for el in root.iter():
        if tag(el) in ("abstract", "trans-abstract"):
            walk(el, "Abstract")
    body = None
    for el in root.iter():
        if tag(el) in ("body", "article-body"):
            body = el
            break
    if body is not None:
        walk(body)
    if not paragraphs:
        # fall back to every <p> in document order
        for el in root.iter():
            if tag(el) in ("p", "para"):
                add("".join(el.itertext()), el.get("id") or el.get("xml:id"), "", bool(el.get("id")))
    return {
        "title": title,
        "doi": doi,
        "authors": authors,
        "license": license_txt,
        "paragraphs": paragraphs,
        "raw_file": os.path.basename(path),
        "source_hash": hashlib.sha256(raw).hexdigest(),
    }


def _paper_meta(obj):
    if not isinstance(obj, dict):
        return {}
    meta = {}
    for key in ("paper", "article", "document", "metadata", "meta", "record"):
        if isinstance(obj.get(key), dict):
            meta.update(_paper_meta(obj[key]))
    meta["title"] = _first(obj, _TITLE_KEYS, meta.get("title", ""))
    meta["doi"] = _first(obj, _DOI_KEYS, meta.get("doi", ""))
    authors = _first(obj, _AUTHOR_KEYS)
    if authors is not None:
        parsed = _authors(authors)
        if parsed:
            meta["authors"] = parsed
    meta["license"] = _first(obj, _LICENSE_KEYS, meta.get("license", ""))
    meta["publication_year"] = _first(
        obj, ("year", "publication_year", "pub_year", "published"), meta.get("publication_year", ""))
    meta["journal"] = _first(
        obj, ("journal", "journal_title", "venue", "source"), meta.get("journal", ""))
    return meta


def _parse_json_paper(path):
    obj = _read_json(path)
    paras = []
    _walk_paragraphs(obj, paras)
    meta = _paper_meta(obj)
    return {
        "title": _clean_text(meta.get("title") or ""),
        "doi": str(meta.get("doi") or "").strip(),
        "authors": list(meta.get("authors") or []),
        "license": _clean_text(str(meta.get("license") or "")),
        "publication_year": meta.get("publication_year") or "",
        "journal": meta.get("journal") or "",
        "paragraphs": paras,
        "raw_file": os.path.basename(path),
        "source_hash": _sha256_text(json.dumps(obj, ensure_ascii=False, sort_keys=True)),
    }


def _parse_text_paper(path):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        raw = fh.read()
    paragraphs = []
    blocks = re.split(r"\n\s*\n", raw)
    counter = 0
    for block in blocks:
        text = _clean_text(block)
        if len(text) < 20:
            continue
        counter += 1
        paragraphs.append({
            "paragraph_id": "p%04d" % counter,
            "id_source": "generated",
            "section": "",
            "text": text,
            "source_hint": "",
        })
    first_line = next((b.strip() for b in blocks if b.strip()), "")
    return {
        "title": first_line[:200],
        "doi": "",
        "authors": [],
        "license": "",
        "paragraphs": paragraphs,
        "raw_file": os.path.basename(path),
        "source_hash": _sha256_text(raw),
    }


def _parse_any(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xml", ".jats", ".nxml"):
        parsed = _parse_jats(path)
        if parsed is not None:
            return parsed
        return _parse_text_paper(path)
    if ext == ".json":
        try:
            return _parse_json_paper(path)
        except (ValueError, OSError):
            return None
    if ext in (".txt", ".md", ".text", ".xml"):
        return _parse_text_paper(path)
    if ext == ".pdf":
        return _parse_pdf(path)
    return None


def _parse_pdf(path):
    """Best-effort PDF text extraction; never raises.

    Uses the system ``pdftotext`` when present, otherwise a bundled stdlib
    extractor.  The engine that ran is recorded as ``pdf_engine``.
    """
    import shutil
    import subprocess

    blocks = []
    engine = ""
    error = ""
    tool = shutil.which("pdftotext")
    if tool:
        engine = "pdftotext"
        try:
            proc = subprocess.run(
                [tool, "-layout", path, "-"], capture_output=True, timeout=120, check=False)
            text = proc.stdout.decode("utf-8", "replace")
            blocks = [b for b in re.split(r"\n\s*\n", text) if len(_clean_text(b)) >= 20]
        except (OSError, subprocess.SubprocessError) as exc:
            error = "pdf_extract_failed:%s" % type(exc).__name__
            engine = ""
    if not blocks:
        engine = "stdlib"
        std_blocks, std_error = pdftext.extract_blocks(path)
        if std_blocks:
            blocks = std_blocks
            error = ""
        elif not error:
            error = std_error or "no_extractable_text"

    paragraphs = []
    for i, block in enumerate(blocks):
        cleaned = _clean_text(block)
        if len(cleaned) >= 20:
            paragraphs.append({
                "paragraph_id": "p%04d" % (i + 1),
                "id_source": "generated",
                "section": "",
                "text": cleaned,
                "source_hint": "",
            })
    try:
        with open(path, "rb") as fh:
            source_hash = hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        source_hash = ""
    parsed = {
        "title": os.path.basename(path), "doi": "", "authors": [], "license": "",
        "paragraphs": paragraphs, "raw_file": os.path.basename(path),
        "source_hash": source_hash, "pdf_engine": engine or "none",
    }
    if not paragraphs:
        parsed["parse_error"] = (
            "no_extractable_text_possibly_scanned_or_image_pdf"
            if engine else (error or "no_pdf_engine_available"))
    return parsed


def _normalise_manifest(obj):
    """Return list of metadata records from a corpus manifest."""
    records = []
    if isinstance(obj, list):
        candidates = obj
    elif isinstance(obj, dict):
        candidates = None
        for key in ("papers", "materials", "documents", "articles", "corpus", "files", "items"):
            if isinstance(obj.get(key), list):
                candidates = obj[key]
                break
        if candidates is None:
            # single record or mapping title->record
            if any(k in obj for k in ("doi", "title", "source_hash")):
                candidates = [obj]
            else:
                candidates = [v for v in obj.values() if isinstance(v, dict)]
    else:
        candidates = []
    for item in candidates:
        if isinstance(item, dict):
            rec = dict(item)
            rec["authors"] = _authors(_first(item, _AUTHOR_KEYS))
            records.append(rec)
    return records


def _role_for(path, case_obj, index):
    base = os.path.basename(path).lower()
    if base in ROLE_BY_FILENAME:
        return ROLE_BY_FILENAME[base]
    for key in ("primary_material", "primary-material"):
        val = case_obj.get(key) if isinstance(case_obj, dict) else None
        if isinstance(val, str) and os.path.basename(val).lower() == base:
            return "primary"
    for key in ("secondary_material", "secondary-material"):
        val = case_obj.get(key) if isinstance(case_obj, dict) else None
        if isinstance(val, str) and os.path.basename(val).lower() == base:
            return "secondary"
    return "primary" if index == 0 else "secondary"


def _declared_paths(case_obj, input_dir):
    paths = []
    if not isinstance(case_obj, dict):
        return paths
    keys = (
        "materials", "files", "inputs", "sources", "primary_material",
        "primary-material", "secondary_material", "secondary-material",
        "material", "corpus_manifest", "corpus-manifest", "primary", "secondary",
    )
    for key in keys:
        val = case_obj.get(key)
        if isinstance(val, str):
            paths.append(val)
        elif isinstance(val, dict):
            for sub in val.values():
                if isinstance(sub, str) and os.path.splitext(sub)[1].lower() in (
                        ".json", ".xml", ".txt", ".md", ".pdf", ".jats", ".nxml"):
                    paths.append(sub)
                elif isinstance(sub, dict):
                    for sub2 in sub.values():
                        if isinstance(sub2, str) and os.path.splitext(sub2)[1].lower() in (
                                ".json", ".xml", ".txt", ".md", ".pdf", ".jats", ".nxml"):
                            paths.append(sub2)
        elif isinstance(val, list):
            for sub in val:
                if isinstance(sub, str):
                    paths.append(sub)
                elif isinstance(sub, dict):
                    for v in sub.values():
                        if isinstance(v, str) and os.path.splitext(v)[1].lower() in (
                                ".json", ".xml", ".txt", ".md", ".pdf", ".jats", ".nxml"):
                            paths.append(v)
    resolved = []
    for p in paths:
        if not isinstance(p, str):
            continue
        cand = p if os.path.isabs(p) else os.path.join(input_dir, p)
        if os.path.exists(cand) and os.path.isfile(cand):
            resolved.append(os.path.abspath(cand))
    return resolved


def _merge_manifest_meta(paper, records, allow_single=True):
    if not records:
        return paper
    doi = (paper.get("doi") or "").lower()
    title = (paper.get("title") or "").lower()
    best = None
    for rec in records:
        rdoi = str(rec.get("doi") or "").lower()
        rtitle = str(rec.get("title") or "").lower()
        if doi and rdoi and doi == rdoi:
            best = rec
            break
        if title and rtitle and (title in rtitle or rtitle in title):
            best = rec
            break
    if best is None and allow_single and len(records) == 1:
        best = records[0]
    if best is None:
        # match by file name / source file field
        raw = paper.get("raw_file", "").lower()
        for rec in records:
            for key in ("file", "path", "filename", "source", "material"):
                val = rec.get(key)
                if isinstance(val, str) and raw and os.path.basename(val).lower() == raw:
                    best = rec
                    break
            if best:
                break
    if best is None:
        paper = dict(paper)
        paper["manifest_matched"] = False
        return paper
    paper = dict(paper)
    paper["manifest_matched"] = True
    for key in ("title", "doi", "license", "publication_year", "journal"):
        if not paper.get(key) and best.get(key):
            paper[key] = best[key]
    if not paper.get("authors"):
        paper["authors"] = _authors(_first(best, _AUTHOR_KEYS))
    for key in ("source_hash", "license", "authors"):
        if best.get(key) and not paper.get(key):
            paper[key] = best[key]
    for key in ("sample", "dataset", "condition", "topic"):
        if best.get(key):
            paper.setdefault(key, best[key])
    return paper


def load_case(case_path):
    """Load a case directory into a normalised structure.

    Returns dict with keys: case, input_dir, papers, manifest, task_md, warnings.
    """
    case_path = os.path.abspath(case_path)
    input_dir = os.path.dirname(case_path)
    warnings = []
    try:
        case_obj = _read_json(case_path)
    except (OSError, ValueError) as exc:
        case_obj = {}
        warnings.append("case_json_unreadable:%s" % type(exc).__name__)

    task_md = ""
    task_path = os.path.join(input_dir, "task.md")
    if os.path.exists(task_path):
        try:
            with open(task_path, "r", encoding="utf-8", errors="replace") as fh:
                task_md = fh.read()
        except OSError:
            warnings.append("task_md_unreadable")

    manifest = []
    for name in ("corpus-manifest.json", "corpus_manifest.json", "manifest.json"):
        p = os.path.join(input_dir, name)
        if os.path.exists(p):
            try:
                manifest = _normalise_manifest(_read_json(p))
            except (OSError, ValueError):
                warnings.append("manifest_unreadable")
            break

    # Discover files: declared first, then known filenames, then any scientific
    # file in the directory.  Skip the case file, task, manifest and our outputs.
    paths = _declared_paths(case_obj, input_dir)
    for name in KNOWN_FILES:
        p = os.path.join(input_dir, name)
        if os.path.exists(p) and p not in paths:
            paths.append(p)
    if os.path.isdir(input_dir):
        for name in sorted(os.listdir(input_dir)):
            ext = os.path.splitext(name)[1].lower()
            if ext not in (".json", ".xml", ".jats", ".nxml", ".txt", ".md", ".pdf"):
                continue
            lowered = name.lower()
            if lowered in SKIP_FILES:
                continue
            p = os.path.abspath(os.path.join(input_dir, name))
            if p not in paths:
                paths.append(p)

    papers = []
    seen = set()
    paper_index = 0
    candidate_paths = []
    other_material_present = any(
        os.path.basename(p).lower() not in (
            "case.json", "task.md", "corpus-manifest.json", "corpus_manifest.json",
            "manifest.json", "material.json")
        for p in paths)
    for path in paths:
        base = os.path.basename(path).lower()
        if base in SKIP_FILES:
            continue
        if base == "material.json" and other_material_present:
            continue
        candidate_paths.append(path)

    for path in paths:
        base = os.path.basename(path).lower()
        if base in SKIP_FILES:
            continue
        if base == "material.json" and other_material_present:
            # material.json is an aggregate paragraph index; primary/secondary
            # files carry the authoritative paragraphs and ids.
            warnings.append("material_index_skipped_using_primary_secondary")
            continue
        parsed = _parse_any(path)
        if not parsed:
            warnings.append("unparsed_file:%s" % os.path.basename(path))
            continue
        if parsed.get("parse_error"):
            warnings.append("parse_error:%s:%s" % (
                os.path.basename(path), parsed["parse_error"]))
        if not parsed.get("paragraphs"):
            warnings.append("no_paragraphs:%s" % os.path.basename(path))
        parsed = _merge_manifest_meta(parsed, manifest, allow_single=(len(candidate_paths) == 1))
        role = _role_for(path, case_obj, paper_index)
        parsed["role"] = role
        parsed["input_path"] = path
        # Deduplicate the same paper supplied in several formats.  Prefer the
        # richest paragraph set rather than duplicating nodes.
        key = (str(parsed.get("doi") or "").lower().strip(),
               str(parsed.get("title") or "").lower().strip())
        dedup_key = None
        if key[0]:
            dedup_key = key[0]
        elif key[1]:
            dedup_key = key[1]
        if dedup_key and dedup_key in seen:
            # keep the version with more paragraphs
            for existing in papers:
                ekey = str(existing.get("doi") or existing.get("title") or "").lower().strip()
                if ekey == dedup_key and len(parsed["paragraphs"]) > len(existing["paragraphs"]):
                    existing["paragraphs"] = parsed["paragraphs"]
                    existing["raw_file"] = parsed["raw_file"]
            warnings.append("duplicate_material_collapsed:%s" % os.path.basename(path))
            continue
        if dedup_key:
            seen.add(dedup_key)
        papers.append(parsed)
        paper_index += 1

    # Primary material must be processed first so that root DOI/title/authors
    # stay bound to the first paper and incremental node ids are stable.
    role_priority = {"primary": 0, "secondary": 1}
    papers.sort(key=lambda p: role_priority.get(p.get("role", ""), 2))
    if papers and all(p.get("role") != "primary" for p in papers):
        papers[0]["role"] = "primary"
    for p in papers[1:]:
        if p.get("role") == "primary":
            p["role"] = "secondary"

    # `material.json` is an aggregate index; if it duplicated another paper the
    # dedupe above already kept the richest copy.  If it is the only source it
    # stays as a paper.
    for i, paper in enumerate(papers):
        pid = paper.get("doi") or "paper_%d" % (i + 1)
        source_id = str(pid)
        paper["paper_id"] = "P%d" % (i + 1)
        paper["source_id"] = source_id
        for j, para in enumerate(paper["paragraphs"]):
            if not para.get("source_hint"):
                para["source_hint"] = source_id
            para["source_id"] = source_id
            para["paper_id"] = paper["paper_id"]
            para["role"] = paper.get("role", "")
            if para.get("id_source") != "source":
                warnings.append("generated_paragraph_id:%s:%s" % (
                    paper["paper_id"], para["paragraph_id"]))

    return {
        "case": case_obj,
        "case_path": case_path,
        "input_dir": input_dir,
        "papers": papers,
        "manifest": manifest,
        "task_md": task_md,
        "warnings": warnings,
    }

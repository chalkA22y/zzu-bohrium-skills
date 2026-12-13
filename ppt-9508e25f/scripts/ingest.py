"""Ingest a case: parse case.json + extract the material text.

Input contract (per runtime): /input/case.json (and /input/task.md). The case
dict's exact shape is unknown until runtime, so every part is probed
defensively and never hard-coded to one key name.
"""
import os
import re
import json
from pathlib import Path

from . import common


# ---------------------------------------------------------------------------
# Case parsing: walk the whole dict for known slots, plus collect prose.
# ---------------------------------------------------------------------------
_CASE_ID_KEYS = ("case_id", "caseId", "case-id", "id")
_TASK_KEYS = ("task", "task_description", "taskDescription", "instructions",
              "instruction", "requirement", "requirements", "question",
              "prompt", "brief", "objective", "goal")
_MATERIAL_KEYS = ("material", "materials", "source", "sources", "paper",
                  "papers", "document", "documents", "input", "inputs",
                  "text", "content", "data", "evidence", "article")
_CONSTRAINT_KEYS = ("constraint", "constraints", "audience", "time",
                    "minutes", "duration", "slides", "slide_count",
                    "slideCount", "slide_number", "template", "format",
                    "style", "length", "language")
_CONTRACT_KEYS = ("output_contract", "outputContract", "outputs",
                  "contract", "expected_output", "expectedOutput")


def _flatten(obj, prefix="", out=None):
    """Return a list of (dotted_key, value) for scalar values and dict/list
    leaves, recursing into nested structures."""
    if out is None:
        out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            _flatten(v, prefix + str(k) + ".", out)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _flatten(v, prefix + str(i) + ".", out)
    else:
        out.append((prefix.rstrip("."), obj))
    return out


def parse_case(case_path):
    """Read case.json and return a normalized dict."""
    data = common.load_json(case_path)
    raw = data

    flat = _flatten(data)

    case_id = None
    for k, v in flat:
        key = k.split(".")[-1].lower()
        if key in _CASE_ID_KEYS and isinstance(v, str):
            case_id = v
            break
    if case_id is None:
        # fallback: top-level id
        case_id = data.get("id") if isinstance(data, dict) else None
    if case_id is None:
        case_id = "unknown-case"

    task_texts = []
    material_specs = []
    constraints = {}
    contract = None
    contract_src = None

    # output_contract may live at top level or nested; find dict values whose
    # parent key matches contract keys.
    def _find_contract(obj, path=""):
        nonlocal contract
        if contract is not None:
            return
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in _CONTRACT_KEYS and isinstance(v, dict):
                    contract = v
                    return
                _find_contract(v, path + k + "/")
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                _find_contract(v, path + str(i) + "/")
    _find_contract(data)

    def _tok_match(full_key, keyset):
        """True if ANY dot-separated token of full_key matches keyset."""
        toks = {t.lower() for t in full_key.split(".")}
        return bool(toks & set(keyset))

    for full_key, v in flat:
        if not isinstance(v, (str, int, float)):
            continue

        # task text: any string under a task-ish key, plus long prose.
        if isinstance(v, str) and len(v.strip()) > 0 and _tok_match(full_key, _TASK_KEYS):
            task_texts.append(v.strip())
        elif isinstance(v, str) and len(v.strip()) > 40 and _looks_like_task(v):
            task_texts.append(v.strip())

        # material specs: paths / inline text / list members
        if _tok_match(full_key, _MATERIAL_KEYS):
            material_specs.append(v)

        # constraints
        if _tok_match(full_key, _CONSTRAINT_KEYS):
            constraints[full_key] = v

    # Deduplicate and join task text.
    seen = set()
    task_lines = []
    for t in task_texts:
        tn = common.norm(t)
        if tn not in seen and tn:
            seen.add(tn)
            task_lines.append(t)
    task = "\n\n".join(task_lines)

    return {
        "case_id": case_id,
        "task": task,
        "material_specs": material_specs,
        "constraints": constraints,
        "output_contract": contract,
        "case_path": os.path.abspath(case_path),
        "raw": raw,
    }


_TASK_HINTS = ("organize", "organise", "presentation", "slides", "slide",
               "academic", "paper", "research", "audience", "outline",
               "汇报", "学术", "演示", "幻灯", "论文", "组织", "大纲",
               "要点", "提取", "生成")


def _looks_like_task(text):
    t = text.lower()
    return any(h in t for h in _TASK_HINTS)


# ---------------------------------------------------------------------------
# Material extraction: text/txt/md/json inline or files; PDF via fitz.
# ---------------------------------------------------------------------------
def _read_text_file(path):
    raw = open(path, "rb").read()
    # try UTF-8 first, then GB18030 (Chinese logs/thesis), then latin-1.
    for enc in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return raw.decode("utf-8", "replace")


def _extract_pdf(path):
    """Extract per-page text from a PDF. Returns {'pages': [...], 'full_text': ...}."""
    try:
        import fitz  # PyMuPDF (classic alias)
    except Exception:
        try:
            import pymupdf as fitz  # newer PyMuPDF metapackage
        except Exception as e:
            return {"pages": [], "full_text": "", "error": "pymupdf unavailable: %s" % e}
    pages = []
    full = []
    try:
        doc = fitz.open(path)
        for pno in range(doc.page_count):
            page = doc[pno]
            txt = page.get_text("text") or ""
            pages.append(txt)
            full.append(txt)
        doc.close()
    except Exception as e:
        return {"pages": pages, "full_text": "\n".join(full),
                "error": "pdf parse error: %s" % e}
    return {"pages": pages, "full_text": "\n".join(full)}


def _material_to_documents(specs, base_dir):
    """Turn material specs into a list of documents: {path, kind, pages, full_text}."""
    docs = []
    for spec in specs:
        if spec is None:
            continue
        if isinstance(spec, dict):
            # could be {path: ...} / {text: ...} / {content: ...}
            for k, v in spec.items():
                docs.extend(_material_to_documents([v], base_dir))
            continue
        if isinstance(spec, list):
            docs.extend(_material_to_documents(spec, base_dir))
            continue
        if not isinstance(spec, str):
            continue
        s = spec.strip()
        if not s:
            continue
        # inline long text
        if len(s) > 300 or "\n" in s:
            docs.append({"path": "(inline)", "kind": "inline",
                         "pages": [s], "full_text": s})
            continue
        # otherwise treat as a file path (absolute, or relative to base dir)
        p = s
        if not os.path.isabs(p):
            p = os.path.join(base_dir, p)
        if not os.path.isfile(p):
            docs.append({"path": p, "kind": "missing",
                         "pages": [], "full_text": "",
                         "error": "material file not found: %s" % s})
            continue
        ext = os.path.splitext(p)[1].lower()
        if ext == ".pdf":
            r = _extract_pdf(p)
            r["path"] = p
            r["kind"] = "pdf"
            docs.append(r)
        elif ext in (".txt", ".md", ".json", ".tsv", ".csv", ".bib", ".yaml", ".yml", ".tex", ".xml"):
            try:
                txt = _read_text_file(p)
            except Exception as e:
                txt = ""
                err = "read error: %s" % e
            docs.append({"path": p, "kind": "text",
                         "pages": [txt], "full_text": txt, "error": None})
        else:
            # unknown extension: try text; if it fails, record error.
            try:
                txt = _read_text_file(p)
                docs.append({"path": p, "kind": "text",
                             "pages": [txt], "full_text": txt})
            except Exception as e:
                docs.append({"path": p, "kind": "unsupported",
                             "pages": [], "full_text": "", "error": str(e)})
    return docs


def extract_material(case, work_dir):
    """Return {documents, full_text, errors} from a parsed case."""
    base_dir = os.path.dirname(case["case_path"])
    specs = case["material_specs"]
    docs = _material_to_documents(specs, base_dir)

    # If no material specs gave text, scan the case for any long text blocks
    # embedded directly (e.g. a long "text" field, or a "content" prose).
    if not docs or all(not d.get("full_text") for d in docs):
        flat = _flatten(case["raw"])
        for k, v in flat:
            if isinstance(v, str) and len(v.strip()) > 200:
                docs.append({"path": "(inline:%s)" % k, "kind": "inline",
                             "pages": [v.strip()], "full_text": v.strip()})
                break

    # Fallback: a pre-extracted text file dropped into the work dir (e.g. the
    # agent used the platform PDF tool and saved the text). Look for
    # material.txt / source.txt / fulltext.txt / *.txt (largest non-case text).
    if not docs or all(not d.get("full_text") for d in docs) or \
            any(d.get("error") and not d.get("full_text") for d in docs):
        extra = _discover_workdir_text(work_dir)
        for p in extra:
            docs.append({"path": p, "kind": "text",
                         "pages": [_read_text_file(p)],
                         "full_text": _read_text_file(p)})
            # avoid reading twice
            docs[-1]["pages"] = [docs[-1]["full_text"]]

    full = []
    errors = []
    for d in docs:
        if d.get("error"):
            errors.append((d.get("path"), d["error"]))
        if d.get("full_text"):
            full.append(d["full_text"])
    return {
        "documents": docs,
        "full_text": "\n\n".join(full),
        "errors": errors,
    }


def _discover_workdir_text(work_dir):
    """Return candidate pre-extracted text files in work_dir."""
    if not work_dir or not os.path.isdir(work_dir):
        return []
    names = ["material.txt", "source.txt", "fulltext.txt", "full_text.txt",
             "paper.txt", "extracted.txt"]
    found = []
    for n in names:
        p = os.path.join(work_dir, n)
        if os.path.isfile(p):
            found.append(p)
    if found:
        return found
    # any *.txt / *.md other than task.md
    try:
        for fn in sorted(os.listdir(work_dir)):
            if fn == "task.md":
                continue
            if fn.lower().endswith((".txt", ".md")):
                p = os.path.join(work_dir, fn)
                if os.path.isfile(p) and os.path.getsize(p) > 200:
                    found.append(p)
    except OSError:
        pass
    return found
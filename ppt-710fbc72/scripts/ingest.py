"""Defensive parsing of /input/case.json into a normalized structure.

The frozen cases are not documented field-by-field, so every reader probes
multiple plausible key names and never fabricates content it cannot read.
"""
import os
import re

from . import common

_TEXT_EXT = (".txt", ".md", ".tex", ".tsv", ".csv")
_PDF_EXT = ".pdf"
_IMG_EXT = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff")


def _is_filelike(s):
    return isinstance(s, str) and (s.lower().endswith(_TEXT_EXT + (_PDF_EXT,)) or
                                   os.path.isfile(s))


def _resolve(path, base_dir):
    """Resolve a possibly-relative material path against the case dir, /input,
    then cwd."""
    if os.path.isabs(path) and os.path.isfile(path):
        return path
    for d in ([base_dir] if base_dir else []) + ["/input", os.getcwd()]:
        if d:
            cand = os.path.join(d, path)
            if os.path.isfile(cand):
                return cand
    return path


def _read_text_file(path):
    for enc in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as f:
                return f.read()
        except (UnicodeDecodeError, UnicodeError):
            continue
        except OSError as e:
            return ("", ["cannot read %s: %s" % (path, e)])
    return ("", ["cannot decode %s" % path])


def _read_pdf(path):
    """Return (text, errors). Uses PyMuPDF if present; otherwise honest fallback."""
    try:
        import pymupdf as fitz  # PyMuPDF >= 1.24 recommended import
    except Exception:
        try:
            import fitz  # legacy alias (supports 1.20-1.28)
        except Exception:
            return ("", ["PyMuPDF unavailable; cannot parse PDF %s" % path])
    try:
        doc = fitz.open(path)
        parts = []
        for page in doc:
            parts.append(page.get_text("text"))
        doc.close()
        return ("\n".join(parts), [])
    except Exception as e:
        return ("", ["PDF parse error %s: %s" % (path, e)])


def _walk_strings(obj, out, depth=0):
    """Collect leaf strings under plausible material keys (recursive, capped)."""
    if depth > 6:
        return
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, list):
        for x in obj:
            _walk_strings(x, out, depth + 1)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("material", "materials", "text", "content", "paper",
                     "fulltext", "body", "abstract", "sections", "source",
                     "source_text"):
                _walk_strings(v, out, depth + 1)


def extract_material_text(case, base_dir=None):
    """Best-effort extraction of the source text. Returns (text, meta, errors,
    sources). Never fabricates: empty text is reported honestly."""
    errors = []
    sources = []
    text = ""
    meta = {}

    # direct text-ish keys
    for key in ("text", "fulltext", "content", "paper_text", "abstract"):
        v = case.get(key)
        if isinstance(v, str) and v.strip():
            text = v
            sources.append("case.%s (inline)" % key)
            break

    # material field
    if not text:
        mat = case.get("material") or case.get("materials") or case.get("source") \
            or case.get("source_text")
        if isinstance(mat, str):
            if _is_filelike(mat):
                resolved = _resolve(mat, base_dir)
                if mat.lower().endswith(_PDF_EXT):
                    t, e = _read_pdf(resolved)
                    text, errors = t, e
                    if t:
                        sources.append("case.material (PDF: %s)" % mat)
                else:
                    t, e = _read_text_file(resolved)
                    text, errors = (text + "\n" + t).strip() if text else t, errors
                    if t:
                        sources.append("case.material (file: %s)" % mat)
            elif mat.strip():
                text = mat
                sources.append("case.material (inline)")
        elif isinstance(mat, list):
            chunks = []
            for item in mat:
                if isinstance(item, str):
                    if _is_filelike(item):
                        resolved = _resolve(item, base_dir)
                        if item.lower().endswith(_PDF_EXT):
                            t, e = _read_pdf(resolved); chunks.append(t); errors += e
                            if t:
                                sources.append("materials[] PDF %s" % item)
                        else:
                            t, e = _read_text_file(resolved); chunks.append(t); errors += e
                            if t:
                                sources.append("materials[] file %s" % item)
                    elif item.strip():
                        chunks.append(item)
                elif isinstance(item, dict):
                    t, _, e, s = extract_material_text(item, base_dir=base_dir)
                    chunks.append(t); errors += e; sources += s
            text = "\n\n".join(x for x in chunks if x)

    # walk whole case for strings under material-ish keys (last resort)
    if not text:
        acc = []
        _walk_strings(case, acc)
        joined = "\n\n".join(x for x in acc if x and len(x.strip()) > 20)
        if joined:
            text = joined
            sources.append("walk of case material-ish keys")

    # meta detection (top-level and nested inside `material`)
    mat_for_meta = case.get("material") or case.get("materials")
    meta_srcs = [case]
    if isinstance(mat_for_meta, dict):
        meta_srcs.append(mat_for_meta)
    elif isinstance(mat_for_meta, list):
        meta_srcs += [m for m in mat_for_meta if isinstance(m, dict)]
    for src in meta_srcs:
        for key in ("title", "paper_title"):
            if src.get(key) and "title" not in meta:
                meta["title"] = str(src[key])
        for key in ("authors", "author"):
            if src.get(key) and "authors" not in meta:
                meta["authors"] = src[key]
        for key in ("venue", "journal"):
            if src.get(key) and "venue" not in meta:
                meta["venue"] = str(src[key])
        for key in ("year", "venue_year"):
            if src.get(key) and "year" not in meta:
                meta["year"] = str(src[key])

    return text, meta, errors, sources


def extract_figures(case):
    """Collect figure/image paths declared in the case (never invents)."""
    figs = []
    for key in ("figures", "images", "figure_paths", "image_paths", "charts"):
        v = case.get(key)
        if isinstance(v, str):
            if v.lower().endswith(_IMG_EXT):
                figs.append(v)
        elif isinstance(v, list):
            for item in v:
                if isinstance(item, str) and item.lower().endswith(_IMG_EXT):
                    figs.append(item)
    # nested material dirs
    mat = case.get("material") or case.get("materials")
    if isinstance(mat, dict):
        for k, v in mat.items():
            if isinstance(v, str) and v.lower().endswith(_IMG_EXT):
                figs.append(v)
    # de-dupe preserving order
    seen, out = set(), []
    for f in figs:
        if f not in seen:
            seen.add(f); out.append(f)
    return out


def parse_case(case_path):
    """Return the normalized case structure (dict)."""
    case = {}
    errors = []
    if not os.path.isfile(case_path):
        errors.append("case file not found: %s" % case_path)
    else:
        try:
            case = common.load_json(case_path)
        except Exception as e:
            errors.append("case JSON parse error: %s" % e)
            case = {}
    if not isinstance(case, dict):
        errors.append("case is not a JSON object")
        case = {}

    text, meta, e2, sources = extract_material_text(case, base_dir=os.path.dirname(
        os.path.abspath(case_path)))
    errors += e2

    constraints = case.get("constraints") or {}
    if not isinstance(constraints, dict):
        constraints = {}
    # tolerate constraints also at top level (audience/time/slides keys)
    for k in ("audience", "time_minutes", "slides", "target_slides", "template"):
        if k in case and k not in constraints:
            constraints[k] = case[k]

    task = case.get("task") or case.get("task_description") or case.get("instruction") or {}

    out_contract = case.get("output_contract") or case.get("contract") or {}
    if not isinstance(out_contract, dict):
        out_contract = {}

    plan = case.get("content_plan") or case.get("slides_plan") or case.get("plan")
    if isinstance(plan, str):
        try:
            plan = common.load_json(plan)
        except Exception:
            plan = None
    if not isinstance(plan, dict):
        plan = None

    return {
        "case_id": case.get("case_id") or case.get("id") or
                   os.path.splitext(os.path.basename(case_path))[0],
        "task": task,
        "constraints": constraints,
        "template_field": case.get("template") or case.get("template_spec") or
                          constraints.get("template"),
        "material_text": text,
        "material_meta": meta,
        "figures": extract_figures(case),
        "output_contract": out_contract,
        "provided_plan": plan,
        "raw": case,
        "sources": sources,
        "errors": errors,
    }
"""Discover case metadata and the LaTeX project inside /input."""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

from . import util


CASE_ID_KEYS = ("case_id", "caseId", "id", "input_id", "inputId")
TASK_KEYS = ("task", "instruction", "instructions", "prompt", "description",
             "request", "question")


def load_case(input_dir: Path) -> dict:
    case = {}
    p = input_dir / "case.json"
    if p.exists():
        try:
            case = json.loads(util.read_text(p))
            if not isinstance(case, dict):
                case = {"raw": case}
        except Exception as e:
            case = {"_parse_error": str(e)}
    task_md = ""
    tp = input_dir / "task.md"
    if tp.exists():
        task_md = util.read_text(tp)
    case_id = ""
    for k in CASE_ID_KEYS:
        v = case.get(k)
        if isinstance(v, (str, int)) and str(v).strip():
            case_id = str(v).strip()
            break
    if not case_id:
        case_id = "case-" + input_dir.resolve().name
    task = ""
    for k in TASK_KEYS:
        v = case.get(k)
        if isinstance(v, str) and v.strip():
            task = v.strip()
            break
    if not task:
        task = task_md.strip()
    contract = case.get("output_contract") or case.get("outputContract") or {}
    constraints = case.get("constraints") or case.get("limits") or {}
    materials = case.get("materials") or case.get("files") or case.get("inputs") or []
    return {
        "case_id": case_id,
        "case": case,
        "task_md": task_md,
        "task": task,
        "output_contract": contract,
        "constraints": constraints,
        "materials": materials,
        "parse_error": case.get("_parse_error"),
    }


def copy_project(input_dir: Path, work_dir: Path) -> Path:
    """Copy case inputs into a writable project dir. Never follow symlinks.

    Carrier names are restored on the way in (`main.tex.txt` -> `main.tex`), so the
    project tree is byte-identical to what a real `.tex` input would produce and the
    engine/selectors below only ever deal with true LaTeX names.
    """
    proj = work_dir / "project"
    if proj.exists():
        try:
            shutil.rmtree(proj)
        except Exception:
            proj = work_dir / ("project_" + str(os.getpid()))
    proj.mkdir(parents=True, exist_ok=True)
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        rel = p.relative_to(input_dir)
        if rel.parts and rel.parts[0] in ("output", ".git"):
            continue
        rel = Path(*[util.strip_carrier_suffix(part) for part in rel.parts])
        dst = proj / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copy2(p, dst)
        except Exception:
            try:
                dst.write_bytes(p.read_bytes())
            except Exception:
                pass
    return proj


def _tex_score(p: Path, text: str, input_paths: list[str]) -> int:
    low = text
    score = 0
    if "\\documentclass" in low:
        score += 100
    if "\\begin{document}" in low:
        score += 100
    if re.search(r"\\documentclass(\[[^\]]*\])?\{", low):
        score += 10
    if p.stem.lower() in ("main", "paper", "article", "manuscript", "thesis",
                          "ms", "document", "root"):
        score += 30
    score += min(len(text) // 2000, 20)
    try:
        import difflib
        for ip in input_paths:
            if p.name and difflib.SequenceMatcher(None, p.name, ip).ratio() > 0.95:
                score += 5
    except Exception:
        pass
    return score


def find_main_tex(project: Path, hint_paths=None) -> Path | None:
    texs = [p for p in project.rglob("*.tex") if p.is_file() and not p.is_symlink()]
    texs += [p for p in project.rglob("*.ltx") if p.is_file() and not p.is_symlink()]
    if not texs:
        return None
    hint_paths = [str(x) for x in (hint_paths or [])]
    scored = []
    for p in texs:
        try:
            text = util.read_text(p, limit=200000)
        except Exception:
            text = ""
        scored.append((_tex_score(p, text, hint_paths), len(text), str(p), p))
    scored.sort(reverse=True)
    return scored[0][3]


def find_project_files(project: Path) -> dict:
    files = [p for p in project.rglob("*") if p.is_file() and not p.is_symlink()]
    by_ext = {}
    for p in files:
        by_ext.setdefault(p.suffix.lower(), []).append(p)
    return {
        "all": files,
        "tex": sorted(by_ext.get(".tex", []) + by_ext.get(".ltx", [])),
        "bib": sorted(by_ext.get(".bib", [])),
        "cls": sorted(by_ext.get(".cls", [])),
        "sty": sorted(by_ext.get(".sty", [])),
        "images": sorted(p for p in files if p.suffix.lower() in util.IMAGE_EXTS),
        "pdf": sorted(by_ext.get(".pdf", [])),
        "by_ext": by_ext,
    }


def read_material_texts(input_dir: Path, project: Path, limit_chars=400000) -> list[dict]:
    """Index text materials plus optional PDF text extraction (no OCR fabrication).

    Paths are reported under their real (carrier-stripped) name, exactly as the build
    project sees them; that keeps the "a project's own .tex is not the source of its
    own claims" exclusion in `provenance.audit_numbers` valid for carrier inputs too.
    """
    out = []
    total = 0
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        if p.name == "case.json":
            continue
        ext = p.suffix.lower()
        rel = util.carrier_rel_str(util.safe_rel(p, input_dir))
        if ext in util.TEXT_EXTS:
            try:
                text = util.read_text(p, limit=limit_chars)
            except Exception:
                continue
            out.append({"path": rel, "kind": "text",
                        "chars": len(text), "text": text})
            total += len(text)
            if total > limit_chars * 3:
                break
        elif ext == ".pdf":
            extracted = extract_pdf_text(p)
            out.append({"path": rel, "kind": "pdf",
                        "chars": len(extracted.get("text", "")),
                        "text": extracted.get("text", ""),
                        "extraction": extracted.get("method"),
                        "is_scanned_like": extracted.get("is_scanned_like", None)})
    return out


def extract_pdf_text(p: Path) -> dict:
    """Use whatever is available; report honestly when nothing is."""
    import shutil
    import subprocess
    if shutil.which("pdftotext"):
        try:
            r = subprocess.run(["pdftotext", "-layout", str(p), "-"],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               timeout=60)
            text = r.stdout.decode("utf-8", "replace")
            return {"text": text, "method": "pdftotext",
                    "is_scanned_like": len(text.strip()) < 40}
        except Exception:
            pass
    for mod in ("pypdf", "PyPDF2", "fitz"):
        try:
            m = __import__(mod)
            if mod == "fitz":
                doc = m.open(str(p))
                text = "\n".join(page.get_text() for page in doc)
            elif mod == "pypdf":
                text = "\n".join(pg.extract_text() or "" for pg in m.PdfReader(str(p)).pages)
            else:
                text = "\n".join(pg.extract_text() or "" for pg in m.PdfFileReader(str(p)).pages)
            return {"text": text, "method": mod,
                    "is_scanned_like": len(text.strip()) < 40}
        except Exception:
            continue
    return {"text": "", "method": None, "is_scanned_like": None,
            "note": "no PDF text tool available (pdftotext/pypdf/fitz)"}

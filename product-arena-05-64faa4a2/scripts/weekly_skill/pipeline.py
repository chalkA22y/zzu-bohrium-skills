"""End-to-end pipeline: ingest -> extract -> compose -> write result.json."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .ingest import discover, Source, load_csv
from .extract import extract, Extraction
from .compose import compose

_MISSING = object()
SKILL_NAME = "weekly-skill"
SKILL_VERSION = "1.2.0"


def _cjk_ratio(text: str) -> float:
    if not text:
        return 0.0
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    letters = len(re.findall(r"[A-Za-z]", text))
    total = cjk + letters
    return cjk / total if total else 0.0


def detect_language(case: Dict[str, Any], task_text: str, sources: List[Source]) -> Tuple[str, bool]:
    blob = task_text + "\n" + json.dumps(case, ensure_ascii=False)[:20000]
    lang = "zh" if _cjk_ratio(blob) >= 0.15 else "en"
    low = blob.lower()
    bilingual = False
    for m in re.finditer(r"bilingual", low):
        pre = low[max(0, m.start() - 40):m.start()]
        if re.search(r"\b(no|not|non|without|avoid|skip)\b", pre):
            continue
        bilingual = True
        break
    if not bilingual and any(k in low for k in ("双语", "中英对照", "中英双语")):
        if not re.search(r"(不|无需|不要|禁止|非|免)\s*(双语|中英)", low):
            bilingual = True
    return lang, bilingual


def detect_format(case: Dict[str, Any], task_text: str) -> str:
    blob = (json.dumps(case, ensure_ascii=False) + "\n" + task_text).lower()
    if any(k in blob for k in ("latex", ".tex", "\\begin{document}", "论文模板")):
        return "latex"
    if any(k in blob for k in ("docx", "word 文档", "word文档")):
        return "docx"
    if any(k in blob for k in ("pptx", "slide", "幻灯片")):
        return "pptx"
    return "markdown"


def _case_id(case: Dict[str, Any], case_path: Path) -> str:
    for k in ("case_id", "caseId", "id", "task_id", "input_id"):
        v = case.get(k)
        if isinstance(v, (str, int)) and str(v).strip():
            return str(v).strip()
    return case_path.stem or "case"


def _task_text(case: Dict[str, Any], task_path: Optional[Path], sources: List[Source]) -> str:
    if task_path and task_path.exists():
        try:
            return task_path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            pass
    for s in sources:
        if s.role == "task":
            return s.text
    return json.dumps(case, ensure_ascii=False)


def _input_hash(sources: List[Source]) -> str:
    h = hashlib.sha256()
    for s in sorted(sources, key=lambda x: x.path):
        h.update(s.path.encode("utf-8", "ignore"))
        h.update(s.text.encode("utf-8", "ignore"))
    return h.hexdigest()[:20]


def _safe_write(path: Path, text: str) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return str(path)


_CONTRACT_WRAPPERS = {"fields", "required", "required_fields", "requiredFields",
                     "properties", "schema", "items", "output_contract", "outputContract"}
_CONTRACT_NAME_KEYS = ("name", "field", "field_name", "fieldName", "key")


def _contract_keys(contract: Any) -> List[str]:
    """Collect field names from the many shapes an output_contract can take:
    a list of strings, a mapping field->spec, {"fields": ...}, {"properties":...},
    a list of {"name"/"field": ...} objects, or a nested {"schema": ...}."""
    keys: List[str] = []

    def walk(obj: Any) -> None:
        if obj is None:
            return
        if isinstance(obj, str):
            keys.append(obj)
        elif isinstance(obj, dict):
            if any(k in obj for k in _CONTRACT_NAME_KEYS) and not any(
                    k in obj for k in _CONTRACT_WRAPPERS):
                for nk in _CONTRACT_NAME_KEYS:
                    if isinstance(obj.get(nk), str):
                        keys.append(obj[nk])
                        return
            for k, v in obj.items():
                if k in _CONTRACT_WRAPPERS:
                    walk(v)
                else:
                    keys.append(k)
        elif isinstance(obj, (list, tuple)):
            for it in obj:
                walk(it)
        else:
            keys.append(str(obj))

    walk(contract)
    out: List[str] = []
    for k in keys:
        k = str(k).strip()
        if k and k not in out and k not in _CONTRACT_WRAPPERS:
            out.append(k)
    return out


def _safe_write_bytes(path: Path, data: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    return str(path)


def _xml_escape(v: Any) -> str:
    return (str(v).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _docx_paragraph(text: str, heading: bool = False) -> str:
    rpr = ('<w:rPr><w:b/><w:sz w:val="30"/></w:rPr>' if heading
           else '')
    return (f'<w:p><w:r>{rpr}<w:t xml:space="preserve">'
            f'{_xml_escape(text)}</w:t></w:r></w:p>')


def _docx_bytes(markdown_text: str) -> bytes:
    """Build a real, editable .docx from the grounded Markdown with stdlib only.

    Headings become bold paragraphs, table rows become 'cell | cell' paragraphs,
    and all other lines become paragraphs (inline Markdown is intentionally kept
    visible). This is a deterministic rendering, not a fabricated Office result.
    """
    body: List[str] = []
    for raw in str(markdown_text).splitlines():
        st = raw.strip()
        if not st:
            continue
        if st.startswith("#"):
            body.append(_docx_paragraph(st.lstrip("#").strip(), heading=True))
        elif st.startswith("|"):
            if re.match(r"^\|?[\s:|-]+\|?$", st):
                continue
            cells = [c.strip() for c in st.strip("|").split("|")]
            body.append(_docx_paragraph(" | ".join(cells)))
        else:
            body.append(_docx_paragraph(st))
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body>' + "".join(body) +
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/></w:sectPr>'
        '</w:body></w:document>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/></Relationships>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", document)
    return buf.getvalue()


_NUM = re.compile(r"(?<![\w.])[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?(?![\w.])")


def _empty(v: Any) -> bool:
    return v is None or (isinstance(v, (str, list, dict, tuple)) and len(v) == 0)


def _norm_space(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v)).strip()


def _contract_entries(case: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Read required fields from output_contract_resolution when present.

    Only the declared ``field`` is used as the key; ``key``/``result_key`` (if the
    platform provides it) is used as an explicit source key. Field names are never
    interpreted by substring to guess semantics."""
    entries: List[Dict[str, Any]] = []

    def walk(obj: Any) -> None:
        if isinstance(obj, dict):
            if isinstance(obj.get("field"), str):
                e = {"field": obj["field"]}
                for k in ("key", "source", "result_key", "from"):
                    if isinstance(obj.get(k), str):
                        e["key"] = obj[k]
                        break
                entries.append(e)
            else:
                for v in obj.values():
                    walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)
        elif isinstance(obj, str):
            entries.append({"field": obj})

    resolution = case.get("output_contract_resolution")
    if resolution is not None:
        walk(resolution)
    if not entries:
        contract = case.get("output_contract")
        if contract is None:
            contract = case.get("outputContract")
        if contract is None:
            for k in ("output_schema", "expected_output", "result_contract"):
                if k in case:
                    contract = case[k]
                    break
        entries = [{"field": k} for k in _contract_keys(contract)]
    seen = set(); out = []
    for e in entries:
        if e["field"] in seen:
            continue
        seen.add(e["field"]); out.append(e)
    return out


def _apply_contract(result: Dict[str, Any], case: Dict[str, Any]):
    entries = _contract_entries(case)
    missing: List[Dict[str, Any]] = []
    for e in entries:
        field = e["field"]
        value = result.get(field)
        if _empty(value) and e.get("key") and not _empty(result.get(e["key"])):
            value = result[e["key"]]
        if _empty(value):
            result[field] = None
            missing.append({"field": field, "declared_key": e.get("key", "")})
        else:
            result[field] = value
    return [e["field"] for e in entries], missing


def _source_pages(source: Source) -> List[str]:
    pages = source.meta.get("pages") if source.meta else None
    if isinstance(pages, list) and pages:
        return pages
    return [source.text] if source.text else []


def _evidence_check(facts: List[Dict[str, Any]], sources: List[Source]):
    by_sid = {s.sid: s for s in sources}
    answers = []
    q_checked = q_ok = n_checked = n_ok = t_checked = t_ok = 0
    failures = []
    for f in facts:
        src = by_sid.get(f.get("source_id"))
        page = int(f.get("page") or 1)
        quote = str(f.get("quote") or "")
        value = str(f.get("value") or "")
        pages = _source_pages(src) if src else []
        page_text = pages[page - 1] if 1 <= page <= len(pages) else (src.text if src else "")
        same = bool(quote) and quote in page_text
        if not same and quote:
            same = _norm_space(quote) in _norm_space(page_text)
        q_checked += 1; q_ok += 1 if same else 0
        q_tokens = set(_NUM.findall(quote))
        v_tokens = set(_NUM.findall(value))
        nums_ok = all(t in q_tokens for t in v_tokens)
        n_checked += 1; n_ok += 1 if nums_ok else 0
        table_info = None; table_ok = True
        loc = str(f.get("locator") or "")
        if src is not None and src.kind == "table" and re.match(r"R\d+:", loc):
            m = re.match(r"R(\d+):(.+)$", loc)
            rows = load_csv(src)
            if m:
                idx = int(m.group(1)) - 1
                col = m.group(2)
                header = rows[0] if rows else []
                row = rows[idx] if 0 <= idx < len(rows) else []
                ci = next((i for i, h in enumerate(header) if str(h).strip() == col), None)
                cell = row[ci] if ci is not None and ci < len(row) else ""
                table_ok = (ci is not None and str(cell) == value)
                table_info = {"table": src.path, "row": m.group(1),
                              "column": col, "value": value, "cell": cell,
                              "consistent": table_ok}
                t_checked += 1; t_ok += 1 if table_ok else 0
        status = "pass" if (same and nums_ok and table_ok) else "fail"
        if status == "fail" and len(failures) < 20:
            failures.append({"fact_id": f.get("fact_id"), "name": f.get("name"),
                             "page": page, "locator": f.get("locator"),
                             "quote_ok": same, "numbers_ok": nums_ok,
                             "table_ok": table_ok})
        answers.append({
            "fact_id": f.get("fact_id"), "type": f.get("type"), "name": f.get("name"),
            "value": value, "page": page, "quote": quote,
            "quote_verified": same, "numbers_verified": nums_ok,
            "table": table_info, "status": status,
        })
    return {
        "checked": len(facts), "verified": sum(1 for a in answers if a["status"] == "pass"),
        "quote_checked": q_checked, "quote_verified": q_ok,
        "numbers_checked": n_checked, "numbers_verified": n_ok,
        "table_checked": t_checked, "table_verified": t_ok,
        "failures": failures,
    }, answers


def _document_structure(case: Dict[str, Any], sources: List[Source],
                        manuscript: str) -> Dict[str, Any]:
    pdf = next((s for s in sources if s.kind == "pdf" and s.readable), None)
    pages = _source_pages(pdf) if pdf else [manuscript]
    page_count = max(1, len(pages))
    page_lines = []
    for pno, ptext in enumerate(pages, 1):
        for ln in ptext.splitlines():
            if ln.strip():
                page_lines.append((pno, ln.strip()))

    title = ""
    if case.get("title"):
        title = str(case["title"])
    elif page_lines:
        title = page_lines[0][1][:160]
    authors = []
    if pdf and page_lines:
        for pno, ln in page_lines[1:5]:
            if pno == 1 and 5 <= len(ln) <= 120 and not re.search(r"\d{3,}", ln):
                authors.append({"text": ln, "page": pno})
    abstract = None
    for pno, ln in page_lines:
        if re.match(r"(?i)^abstract\b", ln):
            abstract = {"page": pno, "text": ln[:300]}
            break
    sections = []
    for pno, ln in page_lines:
        m = re.match(r"^(\d+(?:\.\d+)*)\.?\s+([A-Z][A-Za-z0-9 ,\-:]{2,80})$", ln)
        if m:
            sections.append({"level": m.group(1).count(".") + 1,
                             "title": f"{m.group(1)} {m.group(2)}".strip(), "page": pno})
            continue
        if re.match(r"^(Introduction|Related Work|Methods?|Experiments?|Results|Discussion|"
                    r"Conclusion|References|Acknowledg)", ln, re.I) and len(ln) < 60:
            sections.append({"level": 1, "title": ln, "page": pno})
    if not sections and not pdf:
        for ln in manuscript.splitlines():
            m = re.match(r"^#{2,6}\s+(.+)$", ln.strip())
            if m:
                sections.append({"level": 2, "title": m.group(1), "page": 1})
    figures = [{"caption": ln[:160], "page": pno} for pno, ln in page_lines
               if re.match(r"(?i)^(figure|fig\.)\s*\d+", ln)]
    tables = [{"caption": ln[:160], "page": pno} for pno, ln in page_lines
              if re.match(r"(?i)^table\s*\d+", ln)]
    equations = []
    for pno, ln in page_lines:
        m = re.search(r"\((\d+)\)\s*$", ln)
        if m and len(ln) < 80:
            equations.append({"number": int(m.group(1)), "page": pno})
    ref_page = None; ref_count = 0
    for i, (pno, ln) in enumerate(page_lines):
        if re.match(r"(?i)^(references|bibliography)\s*$", ln):
            ref_page = pno
            tail = page_lines[i + 1:]
            ref_count = sum(1 for _, t in tail
                            if re.match(r"^\[?\d+\]?[.)]?\s", t) or t.endswith("."))
            break
    counts: Dict[str, set] = {}
    for pno, ln in page_lines:
        if 3 <= len(ln) <= 100:
            counts.setdefault(_norm_space(ln).lower(), set()).add(pno)
    headers = [{"text": k, "pages": sorted(v)} for k, v in counts.items()
               if len(v) >= max(3, (page_count + 1) // 2)][:20]
    return {
        "method": "heuristic", "source": pdf.path if pdf else "manuscript",
        "page_count": page_count,
        "title": {"text": title, "page": 1 if title else None},
        "authors": authors, "abstract": abstract,
        "sections": sections, "figures": figures, "tables": tables,
        "equations": equations,
        "references": {"page": ref_page, "count": ref_count},
        "headers_footers": headers,
    }


def _verification(required: List[str], missing: List[Dict[str, Any]],
                  evidence: Dict[str, Any], structure: Dict[str, Any],
                  facts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    checks = []
    checks.append({"check": "required_fields_nonempty",
                   "status": "pass" if not missing else "fail",
                   "detail": f"{len(required) - len(missing)}/{len(required)} required fields have values"})
    checks.append({"check": "contract_coverage",
                   "status": "pass" if not missing else "fail",
                   "detail": f"fields={required}"})
    pages_ok = all(1 <= int(f.get("page") or 1) <= structure.get("page_count", 1)
                   for f in facts)
    checks.append({"check": "page_range_valid",
                   "status": "pass" if pages_ok else "fail",
                   "detail": f"page_count={structure.get('page_count')}"})
    checks.append({"check": "quotes_verbatim",
                   "status": "pass" if evidence["quote_verified"] == evidence["quote_checked"] else "fail",
                   "detail": f"{evidence['quote_verified']}/{evidence['quote_checked']}"})
    checks.append({"check": "numbers_in_quote",
                   "status": "pass" if evidence["numbers_verified"] == evidence["numbers_checked"] else "fail",
                   "detail": f"{evidence['numbers_verified']}/{evidence['numbers_checked']}"})
    t_status = "pass" if evidence["table_verified"] == evidence["table_checked"] else "fail"
    checks.append({"check": "table_row_column_value",
                   "status": t_status,
                   "detail": f"{evidence['table_verified']}/{evidence['table_checked']}"})
    checks.append({"check": "missing_information_declared",
                   "status": "pass",
                   "detail": f"{len(missing)} missing fields declared"})
    return checks


def run(case_path: Path, task_path: Optional[Path], out_dir: Path,
        title: Optional[str] = None, fmt: Optional[str] = None,
        emit_latex: bool = False) -> Dict[str, Any]:
    t0 = time.time()
    out_dir.mkdir(parents=True, exist_ok=True)
    case, sources, warnings = discover(case_path, task_path)
    task_text = _task_text(case, task_path, sources)
    lang, bilingual = detect_language(case, task_text, sources)
    out_fmt = fmt or detect_format(case, task_text)

    extraction_error = ""
    try:
        ext = extract(sources)
    except Exception as exc:  # last-resort guard so a result is still written
        extraction_error = str(exc)
        ext = Extraction()
        ext.warnings.append(f"extraction crashed: {exc}")

    meta = {
        "title": title or case.get("title") or case.get("section_title"),
        "title_en": case.get("title_en"),
        "bilingual": bilingual,
    }
    if bilingual and lang == "en":
        lang = "zh"  # bilingual renderer emits zh first

    parts = compose(ext, sources, meta, lang=lang)

    # status policy
    readable_materials = [s for s in sources if s.role == "material" and s.readable]
    high_gaps = [g for g in ext.gaps if g.get("severity") == "high"]
    if extraction_error:
        status = "failed" if not parts["manuscript"] else "partial"
    elif not readable_materials:
        status = "partial"
    elif ext.gaps or ext.conflicts:
        status = "partial"
    else:
        status = "success"

    # artifacts
    outputs: List[Dict[str, Any]] = []
    manuscript_path = out_dir / "manuscript.md"
    _safe_write(manuscript_path, parts["manuscript"])
    outputs.append({"path": str(manuscript_path), "role": "editable_manuscript", "format": "markdown"})

    target_path, target_format = manuscript_path, "markdown"
    if out_fmt == "docx":
        docx_path = out_dir / "manuscript.docx"
        _safe_write_bytes(docx_path, _docx_bytes(parts["manuscript"]))
        outputs.append({"path": str(docx_path), "role": "editable_manuscript",
                        "format": "docx"})
        target_path, target_format = docx_path, "docx"

    p_csv = out_dir / "parameter_table.csv"
    _safe_write(p_csv, parts["parameter_table_csv"])
    outputs.append({"path": str(p_csv), "role": "parameter_table", "format": "csv"})

    p_md = out_dir / "parameter_table.md"
    _safe_write(p_md, "# 参数表\n\n" + parts["parameter_table_markdown"] + "\n")
    outputs.append({"path": str(p_md), "role": "parameter_table", "format": "markdown"})

    e_csv = out_dir / "elements.csv"
    _safe_write(e_csv, parts["elements_csv"])
    outputs.append({"path": str(e_csv), "role": "elements_table", "format": "csv"})

    sm_path = out_dir / "source_map.json"
    _safe_write(sm_path, json.dumps(parts["source_map"], ensure_ascii=False, indent=2))
    outputs.append({"path": str(sm_path), "role": "fact_source_map", "format": "json"})

    gap_path = out_dir / "gaps.json"
    _safe_write(gap_path, json.dumps({"gaps": parts["gaps"], "conflicts": parts["conflicts"]},
                                     ensure_ascii=False, indent=2))
    outputs.append({"path": str(gap_path), "role": "gaps_and_conflicts", "format": "json"})

    if out_fmt == "pptx":
        warnings.append("pptx output is not generated; the editable artifact is "
                        "Markdown and no Office/PDF preview is fabricated.")

    if emit_latex or out_fmt == "latex":
        tex = _to_latex(parts["manuscript"])
        tex_path = out_dir / "manuscript.tex"
        _safe_write(tex_path, tex)
        outputs.append({"path": str(tex_path), "role": "editable_manuscript", "format": "latex"})
        if out_fmt == "latex":
            target_path, target_format = tex_path, "latex"

    # result assembly
    coverage = ext.coverage()
    gap_cats = {g.get("category") for g in ext.gaps}
    sub = lambda el, name: bool(((coverage.get(el) or {}).get("subitems") or {}).get(name))
    rq = [
        ("材料可获取（名称/规格/供应商）", sub("datasets", "dataset_name"), "dataset"),
        ("仪器型号与关键附件", sub("experimental_setup", "hardware"), "hardware"),
        ("软件名称/版本/运行环境", sub("experimental_setup", "software_and_environment"), "software"),
        ("随机种子与重复次数", sub("experimental_setup", "random_seed") and
         sub("experimental_setup", "repetitions"), "seed"),
        ("样本量 n 与排除规则", sub("datasets", "size_or_preprocessing"), "dataset"),
        ("分组/随机化方式", sub("datasets", "split_randomisation"), "split_randomisation"),
        ("每步输入/操作/输出/判据", sub("steps", "ordered_steps"), "reproducibility"),
        ("关键中间量（温度/时间/浓度/压力/流量）", sub("parameters", "parameter_table"), "dataset"),
        ("数据划分与防泄漏", sub("datasets", "split_ratio"), "dataset_split"),
        ("统计方法与误差表示", sub("baselines", "evaluation_metric") and
         "metric_statistics" not in gap_cats, "metric_statistics"),
        ("对照同条件/同预算", sub("baselines", "same_budget_or_data"), "baseline_protocol"),
        ("代码版本/命令/数据获取", sub("reproducibility_and_limitations", "code_version") and
         sub("reproducibility_and_limitations", "commands") and
         sub("reproducibility_and_limitations", "data_access"), "code_version"),
    ]
    repro_checklist = []
    for i, (q, ok, cat) in enumerate(rq, 1):
        repro_checklist.append({
            "id": f"R{i:02d}", "question": q,
            "state": "ok" if ok else ("ambiguous" if cat in gap_cats else "missing"),
            "ref": "" if ok else cat,
        })
    change_log = [
        {"step": 1, "action": "ingest",
         "detail": f"discovered {len(sources)} sources; readable materials={len(readable_materials)}"},
        {"step": 2, "action": "extract",
         "detail": f"facts={len(ext.facts)}, parameters={len(ext.parameters)}, "
                   f"datasets={len(ext.datasets)}, splits={len(ext.splits)}, "
                   f"baselines={len(ext.baselines)}, metrics={len(ext.metrics)}, "
                   f"commands={len(ext.commands)}"},
        {"step": 3, "action": "validate",
         "detail": f"conflicts={len(ext.conflicts)}, gaps={len(ext.gaps)}, "
                   f"gap_elements={sorted({g.get('element','') for g in ext.gaps if g.get('element')})}, "
                   f"warnings={len(ext.warnings)}"},
        {"step": 4, "action": "compose",
         "detail": f"language={lang}, bilingual={bilingual}, format={out_fmt}, "
                   f"manuscript_chars={len(parts['manuscript'])}"},
        {"step": 5, "action": "write",
         "detail": f"artifacts={len(outputs)}"},
    ]

    uncertainty = {
        "level": "high" if (status == "failed" or not readable_materials)
                 else ("medium" if (high_gaps or ext.conflicts) else "low"),
        "unreadable_sources": [s.to_public() for s in sources if not s.readable],
        "conflict_count": len(ext.conflicts),
        "gap_count": len(ext.gaps),
        "high_severity_gap_count": len(high_gaps),
        "assumptions": [
            "Parameter values are copied verbatim from the cited source; no value is imputed.",
            "Derived steps only reorganise facts already present in the material and are marked as derived.",
            "A missing category is reported as a gap, not filled with textbook defaults.",
        ],
        "manual_confirmation_required": [g["question"] for g in ext.gaps],
    }

    human_items = [{"id": f"Q{i}", "category": g["category"], "severity": g["severity"],
                    "question": g["question"], "evidence": g.get("evidence", ""),
                    "requires_author_confirmation": True}
                   for i, g in enumerate(ext.gaps, 1)]

    result: Dict[str, Any] = {
        "case_id": _case_id(case, case_path),
        "input_id": _input_hash(sources),
        "skill": {"name": SKILL_NAME, "version": SKILL_VERSION},
        "status": status,
        "language": lang,
        "bilingual": bilingual,
        "requested_format": out_fmt,
        "target_artifact": {
            "type": "methods_and_experiments_section",
            "format": target_format,
            "language": lang,
            "path": str(target_path),
            "content": parts["manuscript"],
        },
        "manuscript": {
            "format": "markdown",
            "language": lang,
            "path": str(manuscript_path),
            "content": parts["manuscript"],
        },
        "sections": [
            {"id": "3.1", "title": "方法概览"},
            {"id": "3.2", "title": "数据与划分"},
            {"id": "3.3", "title": "实验设置"},
            {"id": "3.4", "title": "训练与评测步骤"},
            {"id": "3.5", "title": "参数配置"},
            {"id": "3.6", "title": "基线与评价指标"},
            {"id": "3.7", "title": "可复现性清单"},
            {"id": "3.8", "title": "限制条件与失效场景"},
            {"id": "3.9", "title": "待作者确认与材料缺口"},
        ],
        "parameter_table": parts["parameter_table"],
        "parameter_table_markdown": parts["parameter_table_markdown"],
        "datasets": parts["datasets"],
        "splits": parts["splits"],
        "baselines": parts["baselines"],
        "metrics": parts["metrics"],
        "baseline_metrics": parts.get("baseline_metrics", []),
        "hardware": parts["hardware"],
        "software": parts["software"],
        "seeds": parts["seeds"],
        "commands": parts["commands"],
        "steps": parts["steps"],
        "limitations": parts["limitations"],
        "source_map": parts["source_map"],
        "provenance": [{k: f.get(k) for k in ("fact_id", "type", "name", "value",
                                              "unit", "source_id", "locator", "status",
                                              "value_source_level", "page", "verified", "verification")}
                       for f in parts["source_map"]],
        "provenance_check": ext.provenance_check,
        "sources": parts["source_legend"],
        "conflicts": parts["conflicts"],
        "gaps": parts["gaps"],
        "human_confirmation": human_items,
        "coverage": coverage,
        "repro_checklist": repro_checklist,
        "uncertainty": uncertainty,
        "change_log": change_log,
        "version_and_boundary": {
            "changes": change_log,
            "human_confirmation": human_items,
            "material_gaps": parts["gaps"],
            "conflicts": parts["conflicts"],
            "editable": True,
            "notes": "Editable Markdown draft; unresolved items are explicitly marked in 3.9.",
        },
        "artifacts": outputs,
        "outputs": outputs,
        "warnings": warnings + ext.warnings,
        "runtime": {
            "engine": "deterministic-python",
            "model_requests": 0,
            "elapsed_seconds": round(time.time() - t0, 3),
            "python": os.sys.version.split()[0],
        },
        "result": {
            "summary": f"Methods/experiments draft with {len(parts['parameter_table'])} parameters, "
                       f"{len(parts['source_map'])} traced facts, {len(ext.gaps)} gaps, "
                       f"{len(ext.conflicts)} conflicts.",
            "status": status,
        },
    }
    # compatibility aliases for common output-contract naming
    result["run_status"] = status
    result["main_result"] = result["result"]
    result["fact_source_mapping"] = result["provenance"]
    result["modifications"] = change_log
    result["deliverables"] = outputs
    result["evidence"] = parts["source_legend"]
    result.setdefault("error", None)

    material = [s for s in sources if s.role == "material"]
    readable_material = [s for s in material if s.readable]
    if not material or not readable_material:
        parse_status = "failed"
    elif len(readable_material) < len(material):
        parse_status = "partial"
    else:
        parse_status = "ok"

    structure = _document_structure(case, sources, parts["manuscript"])
    evidence_check, answers = _evidence_check(parts["source_map"], sources)
    required_fields, missing = _apply_contract(result, case)
    missing_information = []
    for m in missing:
        missing_information.append({
            "field": m["field"],
            "reason": "parse_failed" if parse_status == "failed" else "object_not_present",
            "detail": ("no readable source to answer this field"
                       if parse_status == "failed"
                       else "no result object matched the declared contract field"),
        })
    verification = _verification(required_fields, missing, evidence_check,
                                 structure, parts["source_map"])
    evidence_failed = any(c["status"] == "fail" for c in verification)
    if parse_status == "failed":
        case_status = "failed"
    elif missing:
        case_status = "blocked"
    elif evidence_failed or ext.gaps or ext.conflicts:
        case_status = "incomplete"
    else:
        case_status = "complete"
    top_status = {"complete": "success", "incomplete": "partial",
                  "blocked": "blocked", "failed": "failed"}[case_status]

    result["parse"] = {
        "status": parse_status,
        "sources": len(sources),
        "readable_materials": len(readable_material),
        "unreadable_materials": [s.path for s in material if not s.readable],
        "pages": structure.get("page_count", 1),
    }
    result["case_status"] = case_status
    result["status"] = top_status
    result["run_status"] = top_status
    result["required_fields"] = required_fields
    result["missing_information"] = missing_information
    result["missing_fields"] = [m["field"] for m in missing]
    result["answers"] = answers
    result["evidence_check"] = evidence_check
    result["document_structure"] = structure
    result["verification"] = verification
    if missing:
        result["warnings"].append("missing required contract fields: " +
                                  ", ".join(result["missing_fields"]))
    # contract fields stay mirrored at the root; status/case_status are final now
    for f in required_fields:
        if f in {"status", "case_status", "parse"}:
            result[f] = result.get(f)

    result_path = out_dir / "result.json"
    _safe_write(result_path, json.dumps(result, ensure_ascii=False, indent=2))
    result["_result_path"] = str(result_path)
    return result


def _to_latex(md: str) -> str:
    """Markdown -> LaTeX for editable .tex output (headings, lists, tables)."""
    lines = str(md).splitlines()
    out = ["\\documentclass{article}", "\\usepackage[utf8]{inputenc}",
           "\\usepackage{booktabs}", "\\begin{document}", ""]
    i = 0
    while i < len(lines):
        ln = lines[i]
        st = ln.strip()
        if st.startswith("|"):
            rows: List[List[str]] = []
            j = i
            while j < len(lines) and lines[j].strip().startswith("|"):
                cells = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                if not (cells and all(set(c) <= set("-: ") for c in cells)):
                    rows.append(cells)
                j += 1
            if rows:
                ncol = max(len(r) for r in rows)
                out.append("\\begin{tabular}{" + "l" * ncol + "}")
                out.append("\\toprule")
                for k, row in enumerate(rows):
                    out.append(" & ".join(_tex_inline(c) for c in row) + " \\\\")
                    if k == 0:
                        out.append("\\midrule")
                out.append("\\bottomrule")
                out.append("\\end{tabular}")
                out.append("")
            i = j
            continue
        if st.startswith("- "):
            out.append("\\begin{itemize}")
            while i < len(lines) and lines[i].strip().startswith("- "):
                out.append("\\item " + _tex_inline(lines[i].strip()[2:]))
                i += 1
            out.append("\\end{itemize}")
            continue
        if re.match(r"^\d+\. ", st):
            out.append("\\begin{enumerate}")
            while i < len(lines) and re.match(r"^\d+\. ", lines[i].strip()):
                out.append("\\item " + _tex_inline(re.sub(r"^\d+\. ", "", lines[i].strip())))
                i += 1
            out.append("\\end{enumerate}")
            continue
        if st.startswith("### "):
            out.append("\\subsubsection*{" + _tex_inline(st[4:]) + "}")
        elif st.startswith("## "):
            out.append("\\subsection*{" + _tex_inline(st[3:]) + "}")
        elif st.startswith("# "):
            out.append("\\section*{" + _tex_inline(st[2:]) + "}")
        elif st.startswith(">"):
            out.append(_tex_inline(st.lstrip("> ")))
        elif st == "":
            out.append("")
        else:
            out.append(_tex_inline(st))
        i += 1
    out += ["", "\\end{document}", ""]
    return "\n".join(out)


_TEX_MAP = {"\\": "\\textbackslash{}", "&": "\\&", "%": "\\%", "$": "\\$",
            "#": "\\#", "_": "\\_", "{": "\\{", "}": "\\}", "~": "\\textasciitilde{}",
            "^": "\\textasciicircum{}"}


def _tex_escape(s: str) -> str:
    return "".join(_TEX_MAP.get(ch, ch) for ch in str(s))


def _tex_inline(s: str) -> str:
    t = _tex_escape(s)
    t = re.sub(r"\*\*(.+?)\*\*", r"\\textbf{\1}", t)
    t = re.sub(r"`([^`]+)`", r"\\texttt{\1}", t)
    return t

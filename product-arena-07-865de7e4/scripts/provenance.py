"""Number/fact provenance audit: every number in the artifact should trace to input material."""
from __future__ import annotations

import re
from pathlib import Path

from . import util

NUM_RX = re.compile(r"(?<![\w.])[-+]?\d+(?:[.,]\d+)*(?:\s*(?:%|\\%|‰|\\textperthousand))?")
SRC_RX = re.compile(r"%\s*(?:SRC|SOURCE|来源)\s*[:：]\s*([^\s#]+)(?:#L(\d+))?", re.I)


def _norm_num(s: str) -> str:
    s = s.strip()
    s = re.sub(r"\s*\\?%$", "", s)
    s = s.strip().rstrip("\\")
    return s.replace(",", "")


def build_source_index(materials: list[dict], project: Path) -> list[dict]:
    idx = []
    for m in materials:
        text = m.get("text") or ""
        entry = {
            "path": m["path"],
            "kind": m.get("kind"),
            "chars": len(text),
            "sha256": None,
            "lines": text.count("\n") + 1 if text else 0,
            "extraction": m.get("extraction"),
            "is_scanned_like": m.get("is_scanned_like"),
            "excerpt": util.trim(text.strip()[:300], 300),
        }
        try:
            p = project.parent / "input_snapshot" / m["path"]
            if p.exists():
                entry["sha256"] = util.sha256_file(p)
        except Exception:
            pass
        idx.append(entry)
    return idx


def _source_lines(materials):
    corpus = []
    for m in materials:
        text = m.get("text") or ""
        for i, line in enumerate(text.split("\n"), 1):
            corpus.append((m["path"], i, line))
    return corpus


def audit_numbers(project: Path, main: Path | None, materials: list[dict]) -> dict:
    # never use the audited project's own .tex/.bib as the "source" of its claims
    own = set()
    if project.exists():
        for p in project.rglob("*"):
            if p.is_file() and p.suffix.lower() in (".tex", ".ltx", ".bib"):
                own.add(util.safe_rel(p, project))
    materials = [m for m in materials
                 if not (m.get("kind") == "text" and m.get("path") in own)]
    corpus = _source_lines(materials)
    results = []
    seen = set()
    src_annotations = []
    if not main or not main.exists():
        return {"numbers_found": 0, "matched": 0, "unmatched": [], "unmatched_count": 0,
                "match_rate": None, "allowed_nonclaim": 0, "matched_sample": [],
                "source_annotations": [], "records": [], "note": "no main tex"}
    text = util.read_text(main)
    lines = text.split("\n")
    body_start = next((i for i, l in enumerate(lines, 1) if "\\begin{document}" in l), 1)
    # collect SRC annotations per line and next line
    annotated = {}
    for i, line in enumerate(lines, 1):
        for m in SRC_RX.finditer(line):
            src_annotations.append({"line": i, "source": m.group(1),
                                    "source_line": int(m.group(2)) if m.group(2) else None})
            annotated[i] = (m.group(1), int(m.group(2)) if m.group(2) else None)
            annotated.setdefault(i + 1, (m.group(1), int(m.group(2)) if m.group(2) else None))
    for i, line in enumerate(lines, 1):
        if i < body_start:
            continue
        # Blank URLs and inline verbatim before comment stripping so a `%` inside
        # them is not treated as a comment start (which would expose their digits
        # as fake claims).
        pre = util.blank_urls(util.blank_inline_verbatim(line))
        code = util.strip_comments(pre)
        # remove refs, citations, packages, labels, urls, lengths contexts
        scan = code
        scan = re.sub(r"\\(label|ref|eqref|autoref|cref|Cref|pageref|nameref|cite\w*|nocite|"
                      r"usepackage|documentclass|input|include|includegraphics|url|href|"
                      r"bibliography|bibliographystyle|setlength|addtolength|"
                      r"vspace|hspace|rule|fontsize|documentclass)\*?(?:\[[^\]]*\])*\{[^}]*\}", " ", scan)
        scan = re.sub(r"\\[A-Za-z@]+", " ", scan)
        scan = re.sub(r"#[0-9A-Fa-f]{3,8}", " ", scan)
        for m in NUM_RX.finditer(scan):
            tok = m.group(0).strip()
            norm = _norm_num(tok)
            key = (i, tok, m.start())
            if key in seen:
                continue
            seen.add(key)
            ctx = util.trim(scan[max(0, m.start() - 40):m.start() + 50], 120)
            # skip pure dimension/version/option-like numbers
            tail = scan[m.end():m.end() + 22]
            head = scan[max(0, m.start() - 12):m.start()]
            allowed_reason = None
            if re.match(r"(pt|bp|mm|cm|em|ex|sp|px)\b", tail) or \
               re.match(r"\\,\s*(pt|bp|mm|cm|em|ex)\b", tail) or \
               re.match(r"in\b", tail):
                allowed_reason = "dimension"
            elif re.search(r"(width|height|scale|linewidth|textwidth|columnwidth|"
                           r"fontsize|baselineskip|parskip|vspace|hspace|opacity|"
                           r"angle|radius|thickness)\s*$", head):
                allowed_reason = "layout_dimension"
            if norm in ("0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10") and allowed_reason:
                pass
            if allowed_reason:
                results.append({"line": i, "token": tok, "context": ctx,
                                "status": "allowed_nonclaim", "reason": allowed_reason})
                continue
            # annotated?
            ann = annotated.get(i)
            if ann:
                results.append({"line": i, "token": tok, "context": ctx, "status": "annotated",
                                "source": ann[0], "source_line": ann[1]})
                continue
            # search corpus for exact token
            hit = None
            tok_plain = re.sub(r"\\?%$", "", tok).strip().rstrip("\\")
            variants = {tok, tok_plain, tok_plain.replace(",", ""), tok_plain.replace(".", ",")}
            for sp, sl, sline in corpus:
                for v in variants:
                    if v and v in sline:
                        hit = (sp, sl, sline.strip())
                        break
                if hit:
                    break
            if hit:
                results.append({"line": i, "token": tok, "context": ctx, "status": "matched",
                                "source": hit[0], "source_line": hit[1],
                                "source_excerpt": util.trim(hit[2], 160)})
            else:
                results.append({"line": i, "token": tok, "context": ctx,
                                "status": "unmatched",
                                "reason": "number not found in provided material; possible new/unverified fact"})
    matched = sum(1 for r in results if r["status"] in ("matched", "annotated"))
    claims = [r for r in results if r["status"] not in ("allowed_nonclaim",)]
    unmatched = [r for r in results if r["status"] == "unmatched"]
    return {
        "numbers_found": len(claims),
        "matched": matched,
        "unmatched_count": len(unmatched),
        "match_rate": round(matched / len(claims), 3) if claims else None,
        "allowed_nonclaim": sum(1 for r in results if r["status"] == "allowed_nonclaim"),
        "unmatched": unmatched,
        "matched_sample": [r for r in results if r["status"] in ("matched", "annotated")][:50],
        "source_annotations": src_annotations,
        "records": results[:500],
    }


TABLE_RX = re.compile(
    r"\\begin\{(tabularx|tabular\*|tabular|longtable|array)\}"
    r"(?:\[[^\]]*\])?(?:\{[^}]*\})?(?:\{[^}]*\})?"
    r"(.*?)\\end\{\1\}", re.S)


def _split_rows(body: str):
    rows = []
    cur = []
    depth = 0
    i = 0
    while i < len(body):
        c = body[i]
        if c == "\\":
            if i + 1 < len(body) and body[i + 1] == "\\" and depth == 0:
                rows.append("".join(cur))
                cur = []
                i += 2
                if i < len(body) and body[i] == "[":
                    close = body.find("]", i)
                    if close >= 0:
                        i = close + 1
                continue
            cur.append(body[i:i + 2])
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth = max(0, depth - 1)
        cur.append(c)
        i += 1
    if "".join(cur).strip():
        rows.append("".join(cur))
    return rows


def _split_cells(row: str):
    cells = []
    cur = []
    depth = 0
    i = 0
    while i < len(row):
        c = row[i]
        if c == "\\":
            cur.append(row[i:i + 2])
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth = max(0, depth - 1)
        elif c == "&" and depth == 0:
            cells.append("".join(cur))
            cur = []
            i += 1
            continue
        cur.append(c)
        i += 1
    cells.append("".join(cur))
    return cells


def audit_table_values(project: Path, materials: list[dict]) -> dict:
    """Check every numeric cell value in every table (including included files)
    against the supplied material. Each record carries table/row/column/value and a
    verbatim cell quote, so the result is re-checkable, not just counted.

    Structural digits (column counts, rule widths, row spacing) and dimension tails
    (pt/cm/...) are ignored.
    """
    own = set()
    if project.exists():
        for p in project.rglob("*"):
            if p.is_file() and p.suffix.lower() in (".tex", ".ltx", ".bib"):
                own.add(util.safe_rel(p, project))
    mats = [m for m in materials
            if not (m.get("kind") == "text" and m.get("path") in own)]
    corpus = _source_lines(mats)
    records = []
    table_count = 0
    for p in sorted(project.rglob("*")):
        if not (p.is_file() and p.suffix.lower() in (".tex", ".ltx")):
            continue
        try:
            text = util.read_text(p)
        except Exception:
            continue
        for m in TABLE_RX.finditer(text):
            table_count += 1
            body = m.group(2)
            lab = re.search(r"\\label\{([^}]*)\}", body)
            if not lab:
                window = text[m.end():m.end() + 400]
                lab = re.search(r"\\label\{([^}]*)\}", window)
            label = lab.group(1).strip() if lab else None
            body = re.sub(r"\\multicolumn\s*\{\d+\}", "", body)
            body = re.sub(r"\\cmidrule(?:\([^)]*\))?\{[^}]*\}", "", body)
            body = re.sub(r"\\(?:top|mid|bottom)rule(?:\[[^\]]*\])?", "", body)
            body = re.sub(r"\\addlinespace(?:\[[^\]]*\])?", "", body)
            body = re.sub(r"\\hline", "", body)
            table_line = text.count("\n", 0, m.start()) + 1
            row_i = 0
            for row in _split_rows(body):
                if not row.strip():
                    continue
                row_i += 1
                for col_i, cell in enumerate(_split_cells(row), 1):
                    if not cell.strip():
                        continue
                    vi = 0
                    for nm in NUM_RX.finditer(cell):
                        vi += 1
                        tok = nm.group(0).strip()
                        tail = cell[nm.end():nm.end() + 8]
                        if re.match(r"\s*(?:pt|bp|mm|cm|em|ex|sp)\b", tail):
                            continue
                        tok_plain = re.sub(r"\\?%$", "", tok).strip().rstrip("\\")
                        variants = {tok, tok_plain, tok_plain.replace(",", ""),
                                    tok_plain.replace(".", ",")}
                        hit = None
                        for sp, sl, sline in corpus:
                            for v in variants:
                                if v and v in sline:
                                    hit = (sp, sl, sline.strip())
                                    break
                            if hit:
                                break
                        rec = {"file": util.safe_rel(p, project),
                               "table_index": table_count, "table_line": table_line,
                               "label": label, "row": row_i, "column": col_i,
                               "value_index": vi,
                               "value": tok, "quote": cell.strip()[:300],
                               "status": "matched" if hit else "unmatched"}
                        if hit:
                            rec.update({"source": hit[0], "source_line": hit[1],
                                        "source_excerpt": util.trim(hit[2], 160)})
                        records.append(rec)
    matched = sum(1 for r in records if r["status"] == "matched")
    unmatched = [r for r in records if r["status"] == "unmatched"]
    return {
        "tables": table_count,
        "values_found": len(records),
        "matched": matched,
        "unmatched_count": len(unmatched),
        "match_rate": round(matched / len(records), 3) if records else None,
        "unmatched": unmatched[:30],
        "records": records[:300],
    }


def build_fact_map(case: dict, materials, changes, provenance, lint, main_rel: str) -> list[dict]:
    out = []
    # explicit facts supplied by case.json
    for key in ("facts", "claims", "sources", "references", "source_map"):
        val = case.get(key)
        if isinstance(val, list):
            for it in val:
                if isinstance(it, dict):
                    out.append({"origin": "case.json:" + key, **it})
                else:
                    out.append({"origin": "case.json:" + key, "value": str(it)})
        elif isinstance(val, dict):
            for k, v in val.items():
                out.append({"origin": "case.json:" + key, "claim": str(k), "source": str(v)})
    for c in changes:
        out.append({
            "origin": "change_ledger:" + c.get("id", "?"),
            "claim": c.get("rule"),
            "source": f"{c.get('file')}#L{c.get('line')}",
            "evidence": c.get("evidence"),
            "confidence": c.get("confidence"),
        })
    for a in provenance.get("source_annotations", []):
        out.append({"origin": "tex_annotation", "claim": f"artifact line {a['line']}",
                    "source": a["source"] + (f"#L{a['source_line']}" if a.get("source_line") else ""),
                    "location": f"{main_rel}#L{a['line']}", "kind": "declared_source"})
    for r in provenance.get("matched_sample", []):
        out.append({"origin": "numeric_provenance", "claim": f"number {r['token']}",
                    "source": f"{r.get('source')}#L{r.get('source_line')}",
                    "location": f"{main_rel}#L{r['line']}", "kind": "number"})
    # template fields
    tpl = (lint or {}).get("template", {})
    for f, present in (tpl.get("fields") or {}).items():
        out.append({"origin": "template_audit", "claim": f"field:{f}",
                    "present": present, "location": main_rel})
    return out


def build_uncertainty(provenance, lint, compile_result, materials, main):
    uncertain = []
    for r in provenance.get("unmatched", [])[:30]:
        uncertain.append({"kind": "unverified_number", "line": r["line"],
                          "value": r["token"], "context": r["context"],
                          "action": "人工确认该数字是否来自材料；技能未改写成任何新值"})
    for m in materials:
        if m.get("kind") == "pdf" and m.get("is_scanned_like"):
            uncertain.append({"kind": "scanned_or_empty_pdf", "file": m["path"],
                              "action": "无可提取文本层；需 OCR 或提供源文本，未据此编造内容"})
        if m.get("kind") == "pdf" and not m.get("text"):
            uncertain.append({"kind": "pdf_not_extracted", "file": m["path"],
                              "note": m.get("extraction") or m.get("note"),
                              "action": "安装 pdftotext/pypdf 或提供文本"})
    for u in (lint or {}).get("unresolved_refs", [])[:20]:
        uncertain.append({"kind": "unresolved_reference", **u})
    for u in (lint or {}).get("unresolved_citations", [])[:20]:
        uncertain.append({"kind": "unresolved_citation", **u})
    for u in (lint or {}).get("template", {}).get("missing", []):
        uncertain.append({"kind": "template_field_missing", "field": u,
                          "action": "模板必填项可能缺失；需作者提供真实值，未编造"})
    for m in (lint or {}).get("math_issues", [])[:40]:
        if m.get("severity") == "info":
            continue
        uncertain.append({"kind": "math_issue", "issue_kind": m.get("kind"),
                          "file": m.get("file"), "line": m.get("line"),
                          "severity": m.get("severity"), "message": m.get("message"),
                          "action": m.get("suggestion")})
    seen = set()
    out = []
    for u in uncertain:
        k = util.trim(str(sorted((str(kk), str(vv)) for kk, vv in u.items())), 300)
        if k in seen:
            continue
        seen.add(k)
        out.append(u)
    return out[:100]

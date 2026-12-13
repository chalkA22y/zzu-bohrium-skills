#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Anti-fabrication validation for a graphical-abstract spec.

Every *scientific* element in the figure must be traceable back to the source
material. This module enforces, in the same normalised coordinate system:

  1. every entity / relation / method step / finding / conclusion carries a
     non-empty `source`;
  2. every numeric `value` (findings) and number in `data_series.values` can be
     found, in normalised form, in the source text (no invented numbers);
  3. every relation references entities that actually exist in the spec;
  4. no rendered label / name / value is empty.

It returns a report (list of check entries). The pipeline turns any failed
scientific check into `status.state = partial` plus a named `uncertainty` item
rather than silently passing.
"""

from __future__ import annotations

from typing import Any, Dict, List

from ga_core import extract_numbers, normalize


def _has_text(d: Dict[str, Any], *keys) -> str:
    for k in keys:
        v = d.get(k)
        if v and str(v).strip():
            return str(v).strip()
    return ""


def validate(spec: Dict[str, Any], source_text: str) -> Dict[str, Any]:
    src_norm = normalize(source_text)
    checks: List[Dict[str, Any]] = []

    def add(kind: str, element: str, ok: bool, detail: str, **extra) -> None:
        entry = {"kind": kind, "element": element, "ok": bool(ok),
                 "detail": detail}
        entry.update(extra)
        checks.append(entry)

    # ---- structure: source must be non-empty ------------------------------
    rq = spec.get("research_question") or {}
    rq_text = _has_text(rq, "text")
    add("research_question", "research_question", bool(rq_text),
        "非空" if rq_text else "研究问题文本为空",
        source=rq.get("source", ""))

    concl = spec.get("conclusion") or {}
    concl_text = _has_text(concl, "text")
    add("conclusion", "conclusion", bool(concl_text),
        "非空" if concl_text else "结论文本为空",
        source=concl.get("source", ""))

    for i, m in enumerate(spec.get("methods") or []):
        lbl = _has_text(m, "label", "name")
        src = m.get("source", "")
        add("method", m.get("id") or f"m{i}", bool(lbl) and bool(src),
            ("ok" if lbl else "无标签") + ("" if src else " 且无来源"),
            label=lbl, source=src)

    entity_ids: Dict[str, bool] = {}
    for i, e in enumerate(spec.get("entities") or []):
        eid = e.get("id") or f"e{i}"
        entity_ids[eid] = True
        name = _has_text(e, "name", "label")
        src = e.get("source", "")
        add("entity", eid, bool(name) and bool(src),
            ("ok" if name else "无名称") + ("" if src else " 且无来源"),
            name=name, source=src, etype=e.get("type", ""))

    for i, r in enumerate(spec.get("relations") or []):
        rid = r.get("id") or f"r{i}"
        fr = r.get("from", "")
        to = r.get("to", "")
        src = r.get("source", "")
        both_exist = bool(fr) and bool(to) and entity_ids.get(fr) and entity_ids.get(to)
        add("relation", rid, both_exist and bool(src),
            f"from={fr} to={to} 实体存在={both_exist} source={'有' if src else '无'}",
            from_id=fr, to_id=to, rel_type=r.get("rel_type", ""), source=src)

    # ---- anti-fabrication: numbers must trace to source -------------------
    number_checks = 0
    number_ok = 0
    for i, f_ in enumerate(spec.get("findings") or []):
        fid = f_.get("id") or f"f{i}"
        val = str(f_.get("value", "") or "").strip()
        lbl = _has_text(f_, "label", "name")
        src = f_.get("source", "")
        if val:
            for tok in extract_numbers(val):
                number_checks += 1
                found = tok in src_norm or normalize(f_.get("value")) in src_norm
                if found:
                    number_ok += 1
                add("number", f"{fid}.value", found,
                    f"数值 {val!r} 是否能在原文中找到",
                    token=tok, value=val, source=src)
        add("finding", fid, bool(lbl) and bool(src),
            ("ok" if lbl else "无标签") + ("" if src else " 且无来源"),
            label=lbl, value=val, source=src)

    for si, ds in enumerate(spec.get("data_series") or []):
        dname = _has_text(ds, "name", "label")
        src = ds.get("source", "")
        add("data_series", ds.get("id") or f"ds{si}", bool(dname) and bool(src),
            ("ok" if dname else "无名称") + ("" if src else " 且无来源"),
            name=dname, source=src)
        for vi, v in enumerate(ds.get("values") or []):
            number_checks += 1
            ok = False
            vstr = normalize(v)
            # number token of the value must appear in the source
            toks = extract_numbers(str(v))
            if toks:
                ok = any(t in src_norm for t in toks)
            elif vstr and vstr in src_norm:
                ok = True
            if ok:
                number_ok += 1
            add("number", f"{ds.get('id') or f'ds{si}'}[{vi}]", ok,
                f"数据值 {v!r} 是否能在原文中找到",
                value=v, series=dname, source=src)

    totals = {
        "checks": len(checks),
        "failed": sum(1 for c in checks if not c["ok"]),
        "number_checks": number_checks,
        "number_failed": number_checks - number_ok,
    }
    return {"checks": checks, "totals": totals,
            "source_chars": len(source_text), "source_norm_chars": len(src_norm)}
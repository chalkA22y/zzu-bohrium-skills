#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Traceability records: every figure element -> its source in the material.

The SVG embeds `data-kind` / `data-source` attributes per element; this module
produces the machine-readable counterpart (a JSON list) that maps each element
id back to its source text, so a reviewer can verify "this box / arrow / number
comes from the paper" without loading the SVG.
"""

from __future__ import annotations

from typing import Any, Dict, List

from ga_core import combine_val_unit


def _has(d: Dict[str, Any], *keys) -> str:
    for k in keys:
        v = d.get(k)
        if v is not None and str(v).strip():
            return str(v).strip()
    return ""


def build_trace(spec: Dict[str, Any], validation: Dict[str, Any]) -> List[Dict[str, Any]]:
    trace: List[Dict[str, Any]] = []
    vmap = {(c.get("kind"), c.get("element")): c for c in validation.get("checks", [])}

    rq = spec.get("research_question") or {}
    trace.append(_rec("research_question", _has(rq, "text"), _has(rq, "source"),
                      vmap.get(("research_question", "research_question"))))

    for i, m in enumerate(spec.get("methods") or []):
        iid = m.get("id") or f"m{i}"
        trace.append(_rec("method", iid, _has(m, "label", "name"),
                          _has(m, "source", ""), vmap.get(("method", iid))))

    for i, e in enumerate(spec.get("entities") or []):
        iid = e.get("id") or f"e{i}"
        trace.append(_rec("entity", iid, _has(e, "name", "label"),
                          _has(e, "source", ""), vmap.get(("entity", iid)),
                          extra={"type": e.get("type", "")}))

    for i, r in enumerate(spec.get("relations") or []):
        rid = r.get("id") or f"r{i}"
        label = f"{_has(r, 'from')} {_has(r, 'rel_type', 'type', 'label')} {_has(r, 'to')}"
        trace.append(_rec("relation", rid, label, _has(r, "source", ""),
                          vmap.get(("relation", rid)),
                          extra={"from": _has(r, "from"), "to": _has(r, "to"),
                                 "rel_type": _has(r, "rel_type")}))

    for i, f_ in enumerate(spec.get("findings") or []):
        fid = f_.get("id") or f"f{i}"
        lbl = _has(f_, "label", "name")
        val = combine_val_unit(_has(f_, "value"), _has(f_, "unit"))
        if val:
            lbl = f"{lbl}: {val}"
        trace.append(_rec("finding", fid, lbl, _has(f_, "source", ""),
                          vmap.get(("finding", fid)),
                          extra={"value": _has(f_, "value"), "unit": _has(f_, "unit")}))

    for i, ds in enumerate(spec.get("data_series") or []):
        did = ds.get("id") or f"ds{i}"
        trace.append(_rec("data_series", did, _has(ds, "name", "label"),
                          _has(ds, "source", ""),
                          vmap.get(("data_series", did)),
                          extra={"values": ds.get("values") or [],
                                 "unit": _has(ds, "unit")}))

    concl = spec.get("conclusion") or {}
    trace.append(_rec("conclusion", _has(concl, "text"), _has(concl, "source"),
                      vmap.get(("conclusion", "conclusion"))))

    return trace


def _rec(kind: str, element: str, label: str, source: str,
         vcheck=None, extra=None) -> Dict[str, Any]:
    rec = {
        "element_id": element,
        "kind": kind,
        "label": label,
        "source": source,
        "source_present": bool(source),
    }
    if vcheck is not None:
        rec["validated"] = bool(vcheck.get("ok"))
        rec["validation_detail"] = vcheck.get("detail", "")
    if extra:
        rec.update(extra)
    return rec
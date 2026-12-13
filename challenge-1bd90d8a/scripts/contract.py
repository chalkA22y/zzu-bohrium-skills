"""Output-contract resolution and result.json assembly.

The platform passes an ``output_contract`` inside ``case.json`` whose concrete
field names are unknown until runtime.  ``build_result`` resolves each contract
field to one of this skill's canonical producers by keyword scoring over the
field name and its description, fills matched fields with real values and
leaves an honest ``{"status": "not_matched", ...}`` object otherwise (never an
empty list pretending to be a result).
"""


def _iter_contract(contract):
    if isinstance(contract, dict):
        for k, v in contract.items():
            yield str(k), (str(v) if v is not None else "")
    elif isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                yield item, ""
            elif isinstance(item, dict):
                name = item.get("field") or item.get("name") or item.get("key")
                desc = item.get("description") or item.get("desc") or ""
                if name:
                    yield str(name), str(desc)


_PRODUCERS = {
    "figure_svg": {
        "keywords": {"svg": 4, "editable": 4, "figure": 2, "chart": 2,
                     "plot": 2, "图": 2, "image_source": 3, "source_file": 3,
                     "稿": 2, "vector": 2},
    },
    "figure_png": {
        "keywords": {"png": 8, "preview": 4, "raster": 4, "bitmap": 4,
                     "render": 3, "预览": 3, "渲染": 2},
    },
    "figure_pdf": {
        "keywords": {"pdf": 8, "print": 3, "排版": 2, "投稿": 2},
    },
    "data_mapping": {
        "keywords": {"mapping": 4, "trace": 3, "溯源": 4, "映射": 4, "图元": 4,
                     "对应": 3, "数据映射": 4, "traceability": 4,
                     "correspondence": 3, "data_map": 4, "source_map": 4,
                     "字段映射": 4},
    },
    "verification": {
        "keywords": {"verif": 4, "check": 3, "valid": 3, "校验": 4, "核验": 4,
                     "验证": 3, "检查": 3, "consistency": 3, "audit": 3},
    },
    "source_data": {
        "keywords": {"table": 4, "extract": 3, "tabular": 4, "原始": 3,
                     "提取": 4, "data_table": 4, "源数据": 4, "source_data": 4,
                     "dataset": 3, "数据表": 4, "table_data": 4, "records": 2},
    },
    "sources": {
        "keywords": {"source": 3, "provenance": 4, "出处": 4, "来源": 4,
                     "依据": 3, "reference": 2, "version": 2, "引用": 2},
    },
    "uncertainty": {
        "keywords": {"uncertain": 4, "不确定性": 4, "存疑": 4, "待确认": 4,
                     "confirmation": 3, "空值": 3, "warning": 2, "缺失": 3},
    },
    "change_records": {
        "keywords": {"change": 4, "modif": 4, "修改": 4, "变更": 4, "diff": 3,
                     "edit": 3, "改动": 4, "记录": 2, "log": 2},
    },
}


def _match(field, desc):
    text = (field + " " + desc).lower()
    best = None
    best_score = 0
    best_kws = []
    for producer, meta in _PRODUCERS.items():
        score = 0
        kws = []
        for kw, w in meta["keywords"].items():
            if kw in text:
                score += w
                kws.append(kw)
        if score > best_score:
            best = producer
            best_score = score
            best_kws = kws
    return best, best_score, best_kws


def build_result(case, case_id, table, spec, figure_result, diagnostics,
                 work_dir, output_dir):
    contract = case.get("output_contract") if isinstance(case, dict) else None

    resolution = []
    body = {}

    # what each producer can hand out
    def produce(name):
        if name == "figure_svg":
            p = figure_result.get("files", {}).get("svg")
            return p if p else {"status": "no_figure"}
        if name == "figure_png":
            p = figure_result.get("files", {}).get("png")
            return p if p else {"status": "no_png"}
        if name == "figure_pdf":
            p = figure_result.get("files", {}).get("pdf")
            return p if p else {"status": "no_pdf"}
        if name == "data_mapping":
            m = figure_result.get("mapping")
            return m if m else {"status": "no_mapping"}
        if name == "verification":
            v = figure_result.get("verification")
            return v if v else {"status": "no_verification"}
        if name == "source_data":
            return table if table else {"status": "no_table"}
        if name == "sources":
            return body.get("_sources", [])
        if name == "uncertainty":
            return body.get("_uncertainty", [])
        if name == "change_records":
            return body.get("_change_records", [])
        return {"status": "unproduced"}

    if contract is not None:
        for field, desc in _iter_contract(contract):
            producer, score, kws = _match(field, desc)
            resolution.append({
                "field": field,
                "matched_producer": producer,
                "score": score,
                "matched_keywords": kws,
            })
            if producer and score > 0:
                body[field] = produce(producer)
            else:
                body[field] = {
                    "status": "not_matched",
                    "reason": "no producer matched contract field %r" % field,
                }

    # canonical self-describing outputs (always present, independent of contract)
    status = figure_result.get("status", "failed")
    body["case_id"] = case_id
    body["status"] = status
    body["figure"] = {
        "chart_type": spec.get("chart_type"),
        "files": figure_result.get("files", {}),
        "stats": figure_result.get("stats", {}),
    }
    body["data_mapping"] = figure_result.get("mapping", [])
    body["verification"] = figure_result.get("verification", {})
    body["source_table"] = table
    body["output_contract_resolution"] = resolution

    # provenance / uncertainty / change records
    sources = [{
        "kind": "source_table",
        "origin": table.get("origin") if table else None,
        "columns": table.get("header") if table else [],
        "row_count": len(table.get("rows", [])) if table else 0,
    }]
    if spec.get("detection"):
        sources.append({"kind": "figure_spec", "detection": spec["detection"]})
    for d in diagnostics:
        if d:
            sources.append({"kind": "diagnostic", "note": d})

    uncertainty = []
    for w in figure_result.get("warnings", []):
        uncertainty.append({"kind": "warning", "note": w})
    for e in figure_result.get("errors", []):
        uncertainty.append({"kind": "error", "note": e})
    v = figure_result.get("verification", {})
    if v.get("failed_items"):
        uncertainty.append({"kind": "verify_mismatch",
                            "items": v["failed_items"]})
    if v.get("unmapped_source_cells"):
        uncertainty.append({"kind": "unmapped_source_cells",
                            "items": v["unmapped_source_cells"]})
    if not uncertainty:
        uncertainty.append({"kind": "none", "note": "no anomalies detected"})

    change_records = [{
        "step": "figure generation",
        "action": "drew %d elements of chart type %r from source table %s" % (
            len(figure_result.get("mapping", [])),
            spec.get("chart_type"),
            table.get("origin") if table else "?",
        ),
        "before": None,
        "after": "generated from source (no manual edits)",
    }]

    body["_sources"] = sources
    body["_uncertainty"] = uncertainty
    body["_change_records"] = change_records

    # second pass: fill sources/uncertainty/change_records producers (they may
    # have been referenced before the lists were built)
    for prod in ("sources", "uncertainty", "change_records"):
        for r in resolution:
            if r["matched_producer"] == prod and r["field"] in body:
                body[r["field"]] = produce(prod)

    body["sources"] = sources
    body["uncertainty"] = uncertainty
    body["change_records"] = change_records

    body.pop("_sources", None)
    body.pop("_uncertainty", None)
    body.pop("_change_records", None)
    return body
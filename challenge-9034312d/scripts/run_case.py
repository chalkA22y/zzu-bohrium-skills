#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""案例编排器（run_case.py）：把 SKILL.md 描述的流水线串起来。

子命令：
  --scaffold      立刻落一份 status=partial 的骨架 result.json（防超时 0 交付）
  --list-contract 打印 case.json 的 output_contract 字段清单
  --init-scene    生成一份空场景模板 scene.json，交给 Agent 填写语义
  --assemble      读 scene + 材料 → 布局/渲染 SVG·PNG·PDF → 核验 → 写完整 result.json

一份 case 可以同时出「装置图 + 技术路线图」：scene.json 顶层放 `figures` 列表，
每张图独立布局/渲染/核验，产物落 diagram.svg（单图）或 figure-1.svg/…（多图）。

result.json 严格按题面：保留输入标识（case_id）、主结果（可编辑 SVG + 导出件）、
证据/来源定位（traceability + verification）、运行状态（status/case_status）、
不确定性（uncertainty），以及原始 output_contract 的全部字段（运行时读，不预设）。
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List, Optional

try:
    import scene as scene_mod
    import layout as layout_mod
    import render as render_mod
    import validate as validate_mod
    import extract as extract_mod
except Exception:  # noqa: BLE001
    _here = os.path.dirname(os.path.abspath(__file__))
    if _here not in sys.path:
        sys.path.insert(0, _here)
    import scene as scene_mod
    import layout as layout_mod
    import render as render_mod
    import validate as validate_mod
    import extract as extract_mod


SKILL_NAME = "apparatus-route-diagram"
SKILL_VERSION = "1.0.0"

_PRODUCERS = [
    (("svg", "editable", "source_file", "矢量"), "svg_path"),
    (("png", "image", "preview", "预览", "raster"), "png_path"),
    (("pdf",), "pdf_path"),
    (("entity", "component", "node", "part", "组件", "部件", "单元", "装置"), "entities"),
    (("connection", "edge", "link", "relation", "管路", "连接", "接口"), "connections"),
    (("step", "procedure", "步骤"), "steps"),
    (("phase", "stage", "milestone", "阶段", "里程碑"), "phases"),
    (("flow", "流向", "物质流", "材料流向"), "flows"),
    (("legend", "图例"), "legend"),
    (("trace", "provenance", "溯源", "来源"), "traceability"),
    (("order", "sequence", "顺序", "先后"), "order"),
]


def load_case(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def case_id(case: Dict[str, Any]) -> str:
    return case.get("case_id") or case.get("id") or case.get("case") or "unknown"


def output_contract(case: Dict[str, Any]) -> Dict[str, Any]:
    oc = case.get("output_contract")
    if isinstance(oc, dict) and oc:
        return oc
    props = (case.get("output_schema") or {}).get("properties")
    if isinstance(props, dict) and props:
        return {k: (v.get("description", "") if isinstance(v, dict) else str(v))
                for k, v in props.items()}
    return {}


# ---------------------------------------------------------------------------
# 骨架 / 模板
# ---------------------------------------------------------------------------

def scaffold(case_path: Optional[str], out_path: str) -> Dict[str, Any]:
    case = load_case(case_path) if case_path and os.path.isfile(case_path) else {}
    skeleton = {
        "case_id": case_id(case),
        "skill": SKILL_NAME,
        "skill_version": SKILL_VERSION,
        "status": "partial",
        "case_status": "incomplete",
        "case_status_reason": "骨架占位，尚未完成提取与渲染",
        "uncertainty": "骨架产物；实体/连接/流向尚未从材料抽取。",
        "change_records": [{"step": "scaffold", "detail": "写入骨架 result.json"}],
    }
    _write_json(out_path, skeleton)
    return skeleton


def scene_template() -> Dict[str, Any]:
    node = {
        "id": "E1", "label": "（部件/步骤/阶段名，必须来自材料原词）",
        "kind": "tank",
        "source": {"locator": "（材料段落/句定位，如 §2 第1句）",
                   "quote": "（材料里逐字引用的一句话，validate 会核这句是否真的在材料里）"},
        "x": None, "y": None}
    edge = {
        "id": "F1", "from": "E1", "to": "E2", "kind": "pipe",
        "direction": "forward", "label": "（线上标注）",
        "source": {"locator": "（定位）", "quote": "（逐字引文）"}}
    figure = {
        "diagram_type": "route", "orientation": "tb",
        "title": "（图名，来自材料）", "notes": "（可选：图中未说明的关系/待人工确认项）",
        "nodes": [node], "edges": [edge],
        "legend": {"pipe": "管线", "flow": "物料流", "energy": "能量流",
                   "signal": "信号", "sequence": "先后", "recycle": "回流"}}
    return {"title": "（案例图，可含多张图）", "figures": [figure]}


def init_scene(out_path: str) -> None:
    _write_json(out_path, scene_template(), indent=2)
    print("scene template -> %s" % out_path)


# ---------------------------------------------------------------------------
# 契约路由
# ---------------------------------------------------------------------------

def _route_field(name: str, description: str) -> Optional[str]:
    hay = (name + " " + description).lower()
    for keywords, producer in _PRODUCERS:
        if any(k in hay for k in keywords):
            return producer
    if any(k in name.lower() for k in ("diagram", "figure", "schematic", "graph", "chart")):
        return "svg_path"
    return None


def _ordered_ids(fig: Dict[str, Any], rank: Dict[str, int]) -> List[str]:
    nodes = fig["nodes"]
    by_rank = sorted(nodes, key=lambda n: (rank.get(n["id"], 0), _input_idx(fig, n["id"])))
    return [n["id"] for n in by_rank]


def _input_idx(fig: Dict[str, Any], nid: str) -> int:
    for i, n in enumerate(fig.get("nodes") or []):
        if n["id"] == nid:
            return i
    return 0


def _ordered_nodes(fig: Dict[str, Any], rank: Dict[str, int], kinds) -> List[Dict[str, Any]]:
    sel = [n for n in fig["nodes"] if n.get("kind") in kinds]
    sel.sort(key=lambda n: (rank.get(n["id"], 0), _input_idx(fig, n["id"])))
    return [{"id": n["id"], "label": n["label"], "kind": n.get("kind"),
             "order": i + 1, "source": n.get("source") or {}}
            for i, n in enumerate(sel)]


# ---------------------------------------------------------------------------
# 装配主流程（支持多图）
# ---------------------------------------------------------------------------

def assemble(case: Dict[str, Any], scene: Dict[str, Any], source_paths: List[str],
             out_dir: str, out_json: str, work_dir: str) -> Dict[str, Any]:
    cid = case_id(case)
    os.makedirs(work_dir, exist_ok=True)
    os.makedirs(out_dir, exist_ok=True)

    # 1) 材料 → source.txt
    source_txt = extract_mod.collect_text(source_paths or ["/input"])
    source_file = os.path.join(work_dir, "source.txt")
    with open(source_file, "w", encoding="utf-8") as f:
        f.write(source_txt)

    figs = list(scene_mod.iter_figures(scene))
    n_fig = len(figs)

    fig_results: List[Dict[str, Any]] = []
    all_reports: List[Dict[str, Any]] = []
    all_artifacts: List[Dict[str, Any]] = []
    all_nodes = []
    all_edges = []
    for i, fig in enumerate(figs):
        name = "diagram" if n_fig == 1 else "figure-%d" % (i + 1)
        svg_path = os.path.join(out_dir, name + ".svg")
        png_path = os.path.join(out_dir, name + ".png")
        pdf_path = os.path.join(out_dir, name + ".pdf")
        ld = layout_mod.layout(fig)
        try:
            artifacts = render_mod.render_all(fig, svg_path, png_path, pdf_path)
        except Exception as e:  # noqa: BLE001
            artifacts = {"svg": svg_path, "error": "%s: %s" % (type(e).__name__, e)}
        report = validate_mod.validate(fig, [source_file])
        report["ranks"] = ld.get("rank", {})
        all_reports.append(report)
        all_artifacts.append(artifacts)
        all_nodes.extend(fig["nodes"])
        all_edges.extend(fig["edges"])
        fig_results.append({
            "index": i + 1, "name": name,
            "diagram_type": fig.get("diagram_type"),
            "title": fig.get("title"),
            "artifacts": artifacts,
            "verification": report["verdict"],
            "counts": report["counts"],
        })

    merged = _merge_reports(all_reports)
    # 聚合 traceability
    traceability = {
        "nodes": [t for r in all_reports for t in r["traceability"]["nodes"]],
        "edges": [t for r in all_reports for t in r["traceability"]["edges"]],
        "verified_nodes": sum(r["verified_nodes"] for r in all_reports),
        "total_nodes": sum(r["total_nodes"] for r in all_reports),
        "verified_edges": sum(r["verified_edges"] for r in all_reports),
        "total_edges": sum(r["total_edges"] for r in all_reports),
    }

    # 2) 契约路由（图名字段 + 实体列表等聚合）
    report_ranks = [r.get("ranks", {}) for r in all_reports]
    producers = _aggregate_producers(figs, fig_results, traceability, report_ranks)
    oc = output_contract(case)
    contract_fields: Dict[str, Any] = {}
    missing: List[Dict[str, Any]] = []
    resolution: List[Dict[str, Any]] = []
    for field, desc in oc.items():
        prod = _route_field(field, str(desc))
        if prod and prod in producers and producers[prod] is not None:
            contract_fields[field] = producers[prod]
            resolution.append({"field": field, "matched_producer": prod, "score": 1.0})
        else:
            contract_fields[field] = {"status": "not_found",
                                      "reason": "未匹配到可产出该字段的生产者"}
            missing.append({"field": field, "description": str(desc), "kind": "not_routed"})
            resolution.append({"field": field, "matched_producer": None, "score": 0.0})

    # 3) 状态
    render_ok = all(("error" not in a) for a in all_artifacts) and len(all_artifacts) > 0
    rv = merged["verdict"]
    if rv == "pass" and render_ok:
        status, case_status = "complete", "complete"
    elif render_ok and merged.get("failures"):
        hard = [f for f in merged["failures"]
                if f.get("reason", "").startswith(("无可比对", "source.quote 为空", "label 为空", "不存在", "成环"))]
        status, case_status = "partial", ("blocked" if hard else "incomplete")
    else:
        status, case_status = "partial", "incomplete"
    reasons = ["%s: %s" % (f.get("id"), f.get("reason")) for f in merged["failures"]]
    uncertain = _build_uncertainty(merged, all_artifacts, n_fig)

    result = {
        "case_id": cid,
        "skill": SKILL_NAME,
        "skill_version": SKILL_VERSION,
        "status": status,
        "case_status": case_status,
        "case_status_reason": ("；".join(reasons) if reasons else "全部核验通过"),
        "fields": contract_fields,
        "missing_fields": [m["field"] for m in missing],
        "missing_information": missing,
        "title": scene.get("title") or (figs[0].get("title") if figs else ""),
        "diagram_count": n_fig,
        "figures": fig_results,
        "artifacts": all_artifacts if n_fig > 1 else (all_artifacts[0] if all_artifacts else {}),
        "export_checks": [_export_checks(a) for a in all_artifacts],
        "traceability": traceability,
        "verification": {"checks": merged["checks"], "verdict": rv,
                         "counts": merged["counts"]},
        "sources": [{"path": source_file, "chars": len(source_txt)}],
        "uncertainty": uncertain,
        "change_records": [
            {"step": "extract", "detail": "材料落成 source.txt（%d 字符）" % len(source_txt)},
            {"step": "render", "detail": "渲染 %d 张图，节点 %d 边 %d"
             % (n_fig, len(all_nodes), len(all_edges))},
            {"step": "validate", "detail": "核验 %s（通过 %d 警告 %d 失败 %d）"
             % (rv, merged["counts"]["pass"], merged["counts"]["warn"], merged["counts"]["fail"])},
            {"step": "assemble", "detail": "按 output_contract 路由字段并写 result.json"},
        ],
        "output_contract_resolution": resolution,
    }
    result.update(contract_fields)   # 顶层镜像
    _write_json(out_json, result)
    return result


def _aggregate_producers(figs, fig_results, traceability, report_ranks) -> Dict[str, Any]:
    def _file_or_reason(artifacts, key):
        d = artifacts.get(key) or {}
        if d.get(key):
            return d[key]
        return {"status": "not_produced", "reason": d.get("error", "后端不可用")}

    if len(fig_results) == 1:
        svg = fig_results[0]["artifacts"].get("svg")
        png = _file_or_reason(fig_results[0]["artifacts"], "png")
        pdf = _file_or_reason(fig_results[0]["artifacts"], "pdf")
    else:
        svg = [r["artifacts"].get("svg") for r in fig_results]
        png = [_file_or_reason(r["artifacts"], "png") for r in fig_results]
        pdf = [_file_or_reason(r["artifacts"], "pdf") for r in fig_results]

    entities, connections, flows, steps, phases, order = [], [], [], [], [], []
    for idx, (fig, r) in enumerate(zip(figs, fig_results)):
        ra = report_ranks[idx] if idx < len(report_ranks) else {}
        entities += [{"id": n["id"], "label": n["label"], "kind": n.get("kind"),
                      "figure": r["name"], "source": n.get("source") or {}}
                     for n in fig["nodes"]]
        connections += [{"id": e["id"], "from": e["from"], "to": e["to"], "kind": e.get("kind"),
                         "direction": e.get("direction", "forward"), "label": e.get("label"),
                         "figure": r["name"], "source": e.get("source") or {}}
                        for e in fig["edges"]]
        flows += [{"id": e["id"], "from": e["from"], "to": e["to"], "label": e.get("label"),
                   "kind": e.get("kind"), "figure": r["name"]}
                  for e in fig["edges"] if e.get("kind") in ("pipe", "flow", "energy", "signal")]
        steps += _ordered_nodes(fig, ra, {"step", "process", "stage", "decision",
                                          "start", "end", "output", "result", "milestone"})
        phases += [{"id": n["id"], "label": n["label"], "figure": r["name"],
                    "source": n.get("source") or {}}
                   for n in fig["nodes"] if n.get("kind") in ("stage", "milestone")]
        order += _ordered_ids(fig, ra)

    return {
        "svg_path": svg, "png_path": png, "pdf_path": pdf,
        "entities": entities, "connections": connections, "flows": flows,
        "steps": steps, "phases": phases,
        "legend": _merged_legend(figs),
        "traceability": traceability, "order": order,
    }


def _merged_legend(figs) -> Dict[str, str]:
    out = {}
    for fig in figs:
        for k, v in (fig.get("legend") or {}).items():
            out.setdefault(k, v)
    return out


def _merge_reports(reports: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not reports:
        return {"verdict": "fail", "checks": [], "failures": [],
                "warnings": [], "counts": {"checks": 0, "pass": 0, "warn": 0, "fail": 1},
                "verified_nodes": 0, "total_nodes": 0, "verified_edges": 0, "total_edges": 0,
                "corpus_present": False, "ranks": {}}
    checks = []
    failures = []
    warnings = []
    corpus = all(r.get("corpus_present") for r in reports)
    ranks = {}
    for r in reports:
        checks.extend(r["checks"])
        failures.extend(r["failures"])
        warnings.extend(r["warnings"])
        ranks.update(r.get("ranks", {}))
    n_pass = sum(1 for c in checks if c["result"] == "pass")
    n_warn = sum(1 for c in checks if c["result"] == "warn")
    n_fail = sum(1 for c in checks if c["result"] == "fail")
    verdict = "pass" if (n_fail == 0 and not failures) else "fail"
    return {"verdict": verdict, "checks": checks, "failures": failures,
            "warnings": warnings,
            "counts": {"checks": len(checks), "pass": n_pass, "warn": n_warn, "fail": n_fail},
            "corpus_present": corpus, "ranks": ranks}


def _build_uncertainty(merged: Dict[str, Any], artifacts: List[Dict[str, Any]],
                       n_fig: int) -> List[str]:
    u: List[str] = []
    if not merged.get("corpus_present"):
        u.append("未获得可用于逐字比对的材料文本，引文核验降级为 unverified")
    for w in merged.get("warnings", []):
        u.append("警告: %s %s" % (w.get("type"), w.get("reason")))
    for f in merged.get("failures", []):
        u.append("未核验: %s %s" % (f.get("type"), f.get("reason")))
    for a in artifacts:
        png = a.get("png") or {}
        if png.get("font") == "missing_cjk" and not any("中文字体" in x for x in u):
            u.append("PNG 渲染未找到中文字体，CJK 可能显示为方框；以 SVG/PDF 为准（PDF 用内置 CID 字体、中文正确）")
        if a.get("error"):
            u.append("渲染异常: " + a["error"])
    return u


def _export_checks(artifacts: Dict[str, Any]) -> Dict[str, Any]:
    png = artifacts.get("png") or {}
    pdf = artifacts.get("pdf") or {}
    return {
        "svg_produced": bool(artifacts.get("svg")),
        "png": {"produced": bool(png.get("png")), "width": png.get("width"),
                "height": png.get("height"), "font": png.get("font")},
        "pdf": {"produced": bool(pdf.get("pdf")), "font": pdf.get("font")},
        "render_error": artifacts.get("error"),
    }


def re_safe(s: str) -> str:
    import re
    return re.sub(r"[^0-9A-Za-z._-]+", "_", s) or "case"


def _write_json(path: str, data: Any, indent: int = 2) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=indent)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="实验装置与技术路线图 案例编排器")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/app/output/result.json")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--scene", default=None)
    ap.add_argument("--sources", nargs="*", default=None)
    ap.add_argument("--scaffold", action="store_true")
    ap.add_argument("--list-contract", action="store_true")
    ap.add_argument("--init-scene", action="store_true")
    ap.add_argument("--assemble", action="store_true")
    args = ap.parse_args(argv)

    if args.scaffold:
        scaffold(args.case if os.path.isfile(args.case) else None, args.out)
        return 0
    if args.list_contract:
        case = load_case(args.case)
        oc = output_contract(case)
        print("case_id=%s" % case_id(case))
        print("output_contract fields (%d):" % len(oc))
        for k, v in oc.items():
            print("  - %s : %s" % (k, str(v)[:120]))
        return 0
    if args.init_scene:
        init_scene(args.scene or os.path.join(args.work, "scene.json"))
        return 0
    if args.assemble:
        case = load_case(args.case)
        scene_path = args.scene or os.path.join(args.work, "scene.json")
        if not os.path.isfile(scene_path):
            print("error: scene.json 不存在: %s（先 --init-scene 填语义，或 --scene 指定）" % scene_path)
            return 3
        with open(scene_path, "r", encoding="utf-8") as f:
            scene = json.load(f)
        src = args.sources if args.sources is not None else []
        out_dir = os.path.dirname(args.out) or "/app/output"
        assemble(case, scene, src, out_dir, args.out, args.work)
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
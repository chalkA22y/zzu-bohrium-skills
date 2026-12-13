# -*- coding: utf-8 -*-
"""端到端装配：case.json + diagram spec → 可编辑 SVG + PNG/PDF + 追溯清单 + result.json。

职责（语言模型只负责「抽取 spec」，这里负责其余全部确定性步骤）：
  1. 读 case.json（case_id / output_contract / 材料摘要）；
  2. 校验 spec（结构 + 词表 + 图例一致性）；
  3. 布局 → 发 SVG → 渲 PNG/PDF → 追溯清单；
  4. 按 output_contract 的字段名**模糊匹配**到规范产物槽位填值（绝不硬编码字段名）；
  5. 写 result.json（含 case_id + 全部契约字段 + status/sources/uncertainty/change records）。

可复现性：本模块不写时间戳、不引入随机数，同一输入 → 同一产物（换行符除外）。
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List

import layout
import model
import render
import svg_emit
import traceability

# 规范产物槽位名 → 关键词（用于把 output_contract 字段名/描述 映射到产物）
PRODUCER_KEYWORDS: Dict[str, List[str]] = {
    "editable_svg": ["svg", "editable", "vector", "source file", "源文件", "可编辑", "矢量"],
    "preview_png": ["png", "raster", "preview image", "bitmap", "预览图", "位图", "渲染图"],
    "preview_pdf": ["pdf", "export", "print", "打印", "导出", "pdf预览"],
    "entities": ["entit", "node", "element", "component", "实体", "元素", "节点", "部件"],
    "relations": ["relation", "edge", "interaction", "link", "connection", "关系", "交互", "连接", "边"],
    "legend": ["legend", "color mapping", "data mapping", "palette", "symbol", "图例", "颜色映射", "色板"],
    "sources": ["source", "provenance", "traceab", "manifest", "evidence", "来源", "追溯", "出处"],
    "change_records": ["change", "edit", "history", "revision", "修改", "变更", "编辑记录"],
    "uncertainty": ["uncertain", "caveat", "limitation", "warning", "note", "不确定", "限制", "保留"],
    "summary": ["summary", "overview", "description", "摘要", "概述", "说明"],
    "status": ["status", "state", "状态", "结论"],
}


def _load_json(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _match_contract_field(field: str, description: str) -> Dict[str, Any]:
    """把一个契约字段模糊匹配到规范槽位：字段名命中权重大于描述，避免歧义。"""
    name = (field or "").lower()
    desc = (description or "").lower()
    best_prod = None
    best_score = 0
    matched: List[str] = []
    for prod, kws in PRODUCER_KEYWORDS.items():
        score = 0
        hits = []
        for kw in kws:
            k = kw.lower()
            if not k:
                continue
            if k in name:
                score += 3
                hits.append(kw)
            elif k in desc:
                score += 1
                hits.append(kw)
        if score > best_score:
            best_prod, best_score, matched = prod, score, hits
    return {"field": field, "matched_producer": best_prod, "score": best_score,
            "matched_keywords": matched}


def _producers(result: Dict[str, Any]) -> Dict[str, Any]:
    """可填进契约字段的规范产物映射。"""
    return {
        "editable_svg": result["assets"]["svg"],
        "preview_png": result["assets"]["png"],
        "preview_pdf": result["assets"]["pdf"],
        "entities": result["manifest"]["entities"],
        "relations": result["manifest"]["relations"],
        "legend": result["manifest"]["legend"],
        "sources": result["sources"],
        "change_records": result["change_records"],
        "uncertainty": result["uncertainty"],
        "summary": result["summary"],
        "status": result["status"],
    }


def run(case_path: str, spec: Any, out_dir: str, work_dir: str,
        dpi: int = 300, font_family: str = "", assets_prefix: str = "diagram") -> Dict[str, Any]:
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(work_dir, exist_ok=True)

    case: Dict[str, Any] = {}
    if case_path and os.path.isfile(case_path):
        case = _load_json(case_path)
    case_id = case.get("case_id", case.get("id", "unknown"))
    output_contract = case.get("output_contract", case.get("output_contract_fields", {}))
    if not isinstance(output_contract, dict):
        output_contract = {}

    # resolve spec：dict 直接用；str 当作路径读；否则回退 case 内嵌 / 实体键
    resolved = spec
    if isinstance(resolved, str):
        resolved = _load_json(resolved) if os.path.isfile(resolved) else None
    if not isinstance(resolved, dict):
        for key in ("diagram_spec", "spec", "figure_spec"):
            if isinstance(case.get(key), dict):
                resolved = case[key]
                break
    if not isinstance(resolved, dict) and isinstance(case.get("entities"), list):
        resolved = case  # case.json 自身以实体/关系键承载 spec（内嵌示例形态）
    if not isinstance(resolved, dict):
        return _blocked(case_id, output_contract,
                        "找不到 diagram spec（未内嵌、未给 --spec、工作目录无 diagram_spec.json）")
    validation = model.validate_spec(resolved)
    geometric = layout.compute_layout(validation, font_family=font_family)

    # 资产文件名
    svg_path = os.path.join(out_dir, "%s.svg" % assets_prefix)
    png_path = os.path.join(out_dir, "%s.png" % assets_prefix)
    pdf_path = os.path.join(out_dir, "%s.pdf" % assets_prefix)
    manifest_path = os.path.join(out_dir, "%s.manifest.json" % assets_prefix)
    spec_path = os.path.join(out_dir, "%s.spec.json" % assets_prefix)

    # 只要有一个实体，就发 SVG（即使有别的关系错误）
    svg_bytes = svg_emit.write_svg(geometric, svg_path)

    png_ok = render_ok = False
    render_warnings: List[str] = []
    if validation["entity_ids"]:
        render_ok, render_warnings = render.render_png_pdf(geometric, png_path, pdf_path, dpi=dpi)
    else:
        render_warnings.append("无有效实体，跳过 PNG/PDF 渲染")

    manifest = traceability.build_manifest(validation, geometric)
    manifest_md = traceability.manifest_to_markdown(manifest)
    with open(manifest_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
    with open(spec_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(validation["spec"], fh, ensure_ascii=False, indent=2)

    # 状态与不确定性
    errors = validation["errors"]
    warnings = [w for w in validation["warnings"]]
    if not validation["entity_ids"]:
        status = "blocked"
    elif errors:
        status = "partial"
    else:
        status = "success"

    uncertainty: List[Dict[str, Any]] = []
    for e in errors:
        uncertainty.append({"kind": "error", "code": e.get("code"), "message": e.get("message"),
                            "where": e.get("where")})
    for w in warnings:
        uncertainty.append({"kind": "warning", "code": w.get("code"), "message": w.get("message"),
                            "where": w.get("where")})
    for rw in render_warnings:
        uncertainty.append({"kind": "render_warning", "message": rw})

    # 修改记录（不写时间戳，保证可复现）
    change_records: List[Dict[str, Any]] = [
        {"step": "validate", "detail": "spec 校验通过：%d 错误 / %d 警告" % (len(errors), len(warnings))},
        {"step": "layout", "detail": "布局：%s flow，%d 列，画布 %.0f x %.0f"
          % (geometric["orientation"], len(geometric["ordered_categories"]),
             geometric["canvas"]["w"], geometric["canvas"]["h"])},
        {"step": "export_svg", "detail": "已导出可编辑 SVG（%d 字节）" % svg_bytes},
        {"step": "export_raster", "detail": "PNG/PDF 渲染 %s" % ("ok" if render_ok else "部分失败")},
    ]
    if status == "partial":
        change_records.append({"step": "note", "detail": "存在 %d 条关系/结构错误，已在图中跳过并如实标注" % len(errors)})

    summary = _build_summary(case, validation, geometric, status)

    result: Dict[str, Any] = {
        "case_id": case_id,
        "status": status,
        "summary": summary,
        "sources": {
            "provenance_markdown": manifest_md,
            "manifest": manifest,
            "assets": {
                "svg": os.path.basename(svg_path),
                "png": os.path.basename(png_path),
                "pdf": os.path.basename(pdf_path),
                "manifest_json": os.path.basename(manifest_path),
                "spec_json": os.path.basename(spec_path),
            },
            "material_hint": _material_hint(case),
        },
        "uncertainty": uncertainty,
        "change_records": change_records,
        "assets": {
            "svg": os.path.basename(svg_path),
            "png": os.path.basename(png_path),
            "pdf": os.path.basename(pdf_path),
            "manifest_json": os.path.basename(manifest_path),
            "spec_json": os.path.basename(spec_path),
            "svg_exists": os.path.isfile(svg_path),
            "png_exists": os.path.isfile(png_path),
            "pdf_exists": os.path.isfile(pdf_path),
        },
        "manifest": manifest,
        "entities": manifest["entities"],
        "relations": manifest["relations"],
        "legend": manifest["legend"],
        "diagram_type": manifest["diagram_type"],
    }

    # 填 output_contract 字段（模糊匹配到规范槽位）
    resolution: List[Dict[str, Any]] = []
    producers = _producers(result)
    for field, desc in output_contract.items():
        m = _match_contract_field(str(field), str(desc))
        m["filled"] = (m["matched_producer"] is not None)
        if m["matched_producer"] and m["matched_producer"] in producers:
            result[str(field)] = producers[m["matched_producer"]]
        else:
            result[str(field)] = {"status": "not_applicable",
                                  "reason": "未匹配到可产出的字段（字段名：%s）" % field}
        resolution.append(m)
    result["output_contract_resolution"] = resolution

    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    return result


def _material_hint(case: Dict[str, Any]) -> Dict[str, Any]:
    """材料定位提示（不做内容抽取，只转录材料来源标识）。"""
    hint = {}
    for key in ("material", "materials", "source", "figure", "input"):
        if key in case and case[key] is not None:
            v = case[key]
            if isinstance(v, str):
                hint[key] = v[:80] + ("…" if len(v) > 80 else "")
            elif isinstance(v, list):
                hint[key] = "列表，%d 项" % len(v)
            elif isinstance(v, dict):
                hint[key] = {k: (str(vv)[:40] if not isinstance(vv, (dict, list)) else type(vv).__name__)
                             for k, vv in list(v.items())[:6]}
            else:
                hint[key] = str(v)[:60]
            break
    return hint


def _build_summary(case, validation, geometric, status) -> str:
    parts = []
    parts.append("图稿类型：%s" % validation["spec"].get("diagram_type", "relationship_schematic"))
    parts.append("布局：%s flow；实体 %d 个，关系 %d 个，容器 %d 个"
                 % (geometric["orientation"], len(validation["entity_ids"]),
                    validation["spec"].get("relations") and len(validation["spec"]["relations"]) or 0,
                    len(geometric["containers"])))
    parts.append("状态：%s" % status)
    return "；".join(parts)


def _blocked(case_id, output_contract, reason):
    err = {"status": "blocked", "reason": reason, "case_id": case_id}
    if isinstance(output_contract, dict):
        for f in output_contract:
            err[f] = {"status": "not_applicable", "reason": reason}
    return err


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="科研关系示意图：case.json + spec → SVG/PNG/PDF/result.json")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--spec", default=None, help="diagram spec JSON 路径（语言模型抽取结果）")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--font-family", default="")
    ap.add_argument("--list-contract", action="store_true")
    args = ap.parse_args(argv)

    if args.list_contract:
        case = _load_json(args.case) if os.path.isfile(args.case) else {}
        oc = case.get("output_contract", case.get("output_contract_fields", {}))
        if isinstance(oc, dict):
            print("output_contract fields (%d):" % len(oc))
            for k, v in oc.items():
                print("  - %s: %s" % (k, v))
        else:
            print("output_contract: 未找到或不是 dict")
        return 0

    # spec 发现：--spec 优先；否则工作目录 diagram_spec.json
    spec: Any = None
    if args.spec:
        if os.path.isfile(args.spec):
            spec = _load_json(args.spec)
        else:
            print("error: spec file not found: %s" % args.spec, file=sys.stderr)
            return 2
    else:
        for cand in (os.path.join(args.work, "diagram_spec.json"),
                     os.path.join(args.out, "diagram.spec.json")):
            if os.path.isfile(cand):
                spec = _load_json(cand)
                break

    # 若 spec 仍为空且有 case 内嵌，run() 里会再尝试内嵌/实体键
    run(args.case, spec, args.out, args.work, dpi=args.dpi, font_family=args.font_family)
    out_res = os.path.join(args.out, "result.json")
    print("wrote %s" % out_res)
    return 0


if __name__ == "__main__":
    sys.exit(main())
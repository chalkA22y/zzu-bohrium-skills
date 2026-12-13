# -*- coding: utf-8 -*-
"""run_deck.py -- end-to-end orchestrator: case.json -> editable .pptx + evidence + result.json.

Layout-agnostic: it only needs common.py next to it (imports are relative to this
module). Paths for input/output are passed in, defaulting to the platform contract:

    /input/case.json  +  optional /input/task.md
    /app/work
    /app/output  (result.json, deck.pptx, evidence_map.json, previews/)

A slide plan may be supplied three ways (highest priority first):
  1. `--plan FILE` (a curated slides_plan.json the agent wrote);
  2. case["slides_plan"] inline or case["slides"];
  3. deterministic `auto_outline` fallback.

The pipeline is honest: verification violations are REPORTED, never silently rewritten.
If the paper text is missing/empty, the run returns status=error with an explicit reason.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time

from build_deck import build_deck
from common import read_json, resolve_scripts, write_json, make_refdir
from contract import resolve as resolve_contract
from paper_model import PaperModel, load_paper_text
from plan import auto_outline, normalize_plan
from render_preview import render_previews
from verify import verify_plan, violation_summary

SKILL_NAME = "paper2ppt"
SKILL_VERSION = "1.0.0"


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _file_manifest(path):
    return {"file": os.path.basename(path), "bytes": os.path.getsize(path),
            "sha256": _sha256(path)}


def make_outline(model: PaperModel) -> dict:
    """Deterministic mainline extraction: problem / method / results / conclusion / limits."""
    def first_sent(p, kw=()):
        for sent in re.split(r"(?<=[.!?。！？])\s+", p["text"]):
            if kw and not any(k in sent.lower() for k in kw):
                continue
            return sent.strip()
        return p["text"][:160]

    intro = model.paragraphs_in("introduction")
    meth = model.paragraphs_in("method")
    res = model.paragraphs_in("results")
    concl = model.paragraphs_in("conclusion")
    disc = model.paragraphs_in("discussion")

    problem = ""
    for p in intro:
        s = first_sent(p, ("gap", "however", "remain", "degrad", "infeas", "expensiv", "still"))
        if s:
            problem = s
            break
    method = first_sent(meth[0], ("propose", "key idea", "we", "replace", "attention")) if meth else ""
    results = []
    for p in res:
        for mm in model.numbers:
            if mm["kind"] == "measurement" and mm["unit"] == "%" and mm["section"] == p["section"]:
                s = first_sent(p)
                if s and s not in results:
                    results.append(s)
        if len(results) >= 2:
            break
    conclusion = first_sent(concl[0]) if concl else ""
    limitation = ""
    for p in disc:
        s = first_sent(p, ("limit", "degrad", "did not", "attribute"))
        if s:
            limitation = s
            break
    return {
        "problem": problem[:400],
        "method": method[:400],
        "results": results[:3],
        "conclusion": conclusion[:400],
        "limitations": limitation[:400],
        "title": model.title,
    }


def _sources_report(model: PaperModel) -> dict:
    hq = [n for n in model.numbers if n["kind"] == "measurement"]
    return {
        "policy": "每个数字/图表都给出了章节、段落（或图/表编号）定位；status=unchanged 表示逐字来自原文。",
        "figures": [{"label": f["label"], "caption": f["caption"], "section": f["section"]}
                    for f in model.figures],
        "tables": [{"label": t["label"], "caption": t["caption"], "section": t["section"]}
                   for t in model.tables],
        "headline_numbers": [{"value": n["value"], "unit": n["unit"], "display": n["display"],
                              "section": n["section"], "para": n["para"]} for n in hq[:40]],
        "counts": {"figures": len(model.figures), "tables": len(model.tables),
                   "numbers": len(model.numbers), "references": len(model.references)},
    }


def _uncertainty_report(model: PaperModel, has_pdf_image: bool) -> dict:
    items = []
    if model.figures and not has_pdf_image:
        items.append({
            "item_id": "U001", "kind": "material_gap", "severity": "warn",
            "message": "仅拿到论文文本（无栅格图/位图），图页用图注+编号占位：图内容应以论文原图为准，未把示意图当实验数据。",
            "action_required": "human_review",
        })
    if not model.abstract:
        items.append({"item_id": "U002", "kind": "material_gap", "severity": "warn",
                      "message": "未检出摘要段，背景页由引言段落替代。", "action_required": "human_review"})
    if not model.references:
        items.append({"item_id": "U003", "kind": "material_gap", "severity": "warn",
                      "message": "未检出参考文献条目。", "action_required": "human_review"})
    return {"policy": "材料缺失、无法判断、运行失败分开标注；只记录真实存在的不确定性。",
            "total": len(items), "items": items}


def run_case(case: dict, work_dir: str, out_dir: str, plan=None, changes=None,
             has_pdf_image: bool = False, paper_path: str | None = None) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    case_id = case.get("id") or case.get("case_id") or "case"

    if paper_path and os.path.isfile(paper_path):
        with open(paper_path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        source_name = os.path.basename(paper_path)
    else:
        text, source_name = load_paper_text(case, work_dir)

    if not text or len(text.strip()) < 40:
        result = {
            "case_id": case_id,
            "status": {"state": "error",
                       "detail": "未能从 /input/case.json 里读到论文正文（text/material 均为空或过短）。",
                       "reason": "paper_text_missing"},
            "sources": [], "uncertainty": {"total": 1, "items": [
                {"item_id": "U000", "kind": "material_missing", "severity": "error",
                 "message": "输入材料缺失，无法生成 PPT。", "action_required": "human_review"}]},
            "change_records": [],
            "deck": None,
            "artifacts": [],
        }
        write_json(os.path.join(out_dir, "result.json"), result)
        return result

    model = PaperModel(text, source_name)

    # ---- plan resolution ----
    plan_source = "auto_outline"
    if plan:
        src_plan = plan
        plan_source = "provided"
    elif case.get("slides_plan"):
        src_plan = case["slides_plan"]
        plan_source = "case.slides_plan"
    elif case.get("slides"):
        src_plan = {"deck_title": model.title, "slides": case["slides"]}
        plan_source = "case.slides"
    else:
        src_plan = auto_outline(model)

    plan, warnings = normalize_plan(src_plan, model)
    vreport = verify_plan(plan, model)

    # ---- build ----
    out_pptx = os.path.join(out_dir, "deck.pptx")
    build_deck(plan, out_pptx)

    preview_dir = os.path.join(out_dir, "previews")
    previews = render_previews(plan, preview_dir)

    # ---- evidence map + speaker notes ----
    evidence_map = vreport.get("slides", [])
    speaker_notes = [{"page": i + 1, "kind": s.get("kind", ""), "title": s.get("title", ""),
                      "notes": s.get("notes", ""), "transition": s.get("transition", "")}
                     for i, s in enumerate(plan.get("slides") or [])]

    outline = make_outline(model)
    sources = _sources_report(model)
    uncertainty = _uncertainty_report(model, has_pdf_image)

    state = "ok" if vreport["overall_pass"] else "partial"
    if not vreport["overall_pass"]:
        state_detail = "生成了可编辑 PPT，但核验发现 %d 处硬违规（%s），已在 verification/evidence_map 中逐条点名，未自动篡改内容。" % (
            vreport["hard_violations"], violation_summary(vreport))
    else:
        state_detail = "PPT 生成完成，全部数字/单位/图表引用核验通过。"

    status = {
        "state": state,
        "detail": state_detail,
        "slide_count": len(plan.get("slides", [])),
        "hard_violations": vreport["hard_violations"],
        "soft_violations": vreport["soft_violations"],
        "plan_source": plan_source,
        "plan_warnings": warnings,
    }

    if changes:
        change_records = changes
    else:
        change_records = [
            {"step": "parse", "detail": "论文正文来源=%s，段落数=%d，图表=%d/%d，数字=%d" % (
                source_name, len(model.paragraphs), len(model.figures), len(model.tables), len(model.numbers))},
            {"step": "plan", "detail": "页计划来源=%s，共 %d 页" % (plan_source, len(plan.get("slides", [])))},
            {"step": "verify", "detail": "硬违规=%d 软违规=%d（%s）" % (
                vreport["hard_violations"], vreport["soft_violations"], violation_summary(vreport))},
            {"step": "build", "detail": "生成 deck.pptx + %d 张预览 PNG" % len(previews)},
        ]

    artifacts = {
        "deck": {"file": "deck.pptx", "path": out_pptx, "slide_count": len(plan.get("slides", [])) + 1,
                 "editable": True, "template": "内置 16:9 学术母版（无外部模板时）",
                 "fonts": {"latin": "Calibri", "east_asian": "Microsoft YaHei"}},
        "evidence_map": evidence_map,
        "sources": sources,
        "uncertainty": uncertainty,
        "status": status,
        "summary": "把论文「%s」重组为 %d 页可编辑学术 PPT（页级主张 + 图表证据 + 讲稿备注），全部数字/图表可回溯到论文原文。" % (
            model.title[:60], len(plan.get("slides", []))),
        "change_records": change_records,
        "outline": outline,
        "verification": vreport,
        "speaker_notes": speaker_notes,
        "artifacts": [
            _file_manifest(out_pptx),
        ] + [_file_manifest(p) for p in previews] + [
            {"file": "evidence_map.json", "purpose": "页级证据映射（本 result.json 的 evidence_map 字段同源落盘）"},
        ],
    }

    # ---- result.json assembly ----
    contract = case.get("output_contract") or case.get("output_contract_resolution")
    refdir = make_refdir(resolve_scripts())
    resolved, trace = resolve_contract(contract, artifacts, refdir)

    result = {
        "case_id": case_id,
        "skill": {"name": SKILL_NAME, "version": SKILL_VERSION,
                  "method": "paper-model -> evidence-mapped slide plan -> python-pptx deck -> anti-fabrication verify -> preview",
                  "deterministic": True},
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "output_contract_resolution": trace,
    }
    result.update(resolved)

    # force the honest mandatory fields onto the top level (even if no contract declared)
    for key, val in (("status", status), ("sources", sources), ("uncertainty", uncertainty),
                     ("change_records", change_records)):
        result.setdefault(key, val)
    result.setdefault("artifacts", artifacts["artifacts"])
    result["evidence_map"] = evidence_map
    result["deck"] = artifacts["deck"]
    result["speaker_notes"] = speaker_notes
    result["verification"] = vreport
    result["outline"] = outline
    result["diagnostics"] = artifacts

    write_json(os.path.join(out_dir, "result.json"), result)
    write_json(os.path.join(out_dir, "evidence_map.json"),
               {"case_id": case_id, "policy": "页级证据映射：每页内容 -> 论文图/表/章节/段落定位。",
                "slides": evidence_map})
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="paper2ppt end-to-end runner")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--plan", default=None, help="optional curated slides_plan.json")
    ap.add_argument("--changes", default=None, help="optional change-records JSON")
    ap.add_argument("--paper", default=None, help="optional pre-extracted paper text file (overrides case)")
    args = ap.parse_args(argv)

    case = read_json(args.case, {})
    if not case:
        sys.stderr.write("error: cannot read case %s\n" % args.case)
        return 2

    plan = None
    if args.plan and os.path.isfile(args.plan):
        plan = read_json(args.plan)
    changes = None
    if args.changes and os.path.isfile(args.changes):
        changes = read_json(args.changes)

    res = run_case(case, args.work, args.out, plan=plan, changes=changes,
                   paper_path=args.paper)
    st = res.get("status", {})
    print("paper2ppt: case=%s status=%s slides=%s hard=%s soft=%s" % (
        res["case_id"], st.get("state"), st.get("slide_count"),
        st.get("hard_violations"), st.get("soft_violations")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
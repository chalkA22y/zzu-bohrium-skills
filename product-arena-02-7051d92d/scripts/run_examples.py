#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一键自检：跑完所有示例、跑核验器、验证负样本必被抓到、校验输出契约字段覆盖与包规格。

用法:
  python scripts/run_examples.py                       # 默认输出到 <包目录>/../example-runs
  python scripts/run_examples.py --outdir D:\\out
  python scripts/run_examples.py --negative-only        # 只跑负样本断言
  python scripts/run_examples.py --skip-spec

退出码: 0 全部断言通过, 2 有断言未通过。
"""
import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
EX = os.path.join(ROOT, "examples")


def _run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or ""), (p.stderr or "")


def _read_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _contract_coverage(result):
    """Every declared contract field must resolve to a non-empty value."""
    trace = result.get("output_contract_resolution") or []
    rows = []
    for t in trace:
        val = result.get(t.get("field"))
        if isinstance(val, (list, dict, str)):
            nonempty = len(val) > 0
        else:
            nonempty = val is not None
        rows.append({"field": t.get("field"), "producer": t.get("producer"),
                     "score": t.get("score"), "non_empty": nonempty})
    return rows


# --------------------------------------------------------------- blocked case
# Generated here on purpose: the package has a hard 50-file budget, so the
# "input readable but a required field cannot be answered" fixture is written
# into the run output directory instead of being shipped as extra files.
BLOCKED_CASE_JSON = {
    "case_id": "blocked-input-readable",
    "output_contract": {
        "polished_text": "润色后的全文（保留数字、单位、引用与结论）",
        "sentence_edits": "逐句修改记录：原句、改句、位置",
        "reviewer_response_letter": "给审稿人的逐条回复信",
        "funding_ethics_certificate_id": "资助与伦理审批材料编号",
    },
}

BLOCKED_DRAFT = """--- page 1 ---
# Single-cell metabolic heterogeneity in tumours

Abstract

We analysed 12.5 GB of scRNA-seq data from 386 tumours [4]. The metabolic
heterogeneity of the profiled cells was significant (p = 0.003).

--- page 2 ---
Methods

The samples were profiled with 5mL microfluidic chambers in 2021.

--- page 3 ---
Results

A total of 1,024 cells were retained after quality control.
"""

BLOCKED_TASK = """# Task

请对稿件做学术语言润色。

- 不得改变数字、单位、引用与结论
- 保留原有章节结构
"""


def write_blocked_case(dirpath):
    os.makedirs(dirpath, exist_ok=True)
    with open(os.path.join(dirpath, "case.json"), "w", encoding="utf-8") as fh:
        json.dump(BLOCKED_CASE_JSON, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(dirpath, "draft.md"), "w", encoding="utf-8") as fh:
        fh.write(BLOCKED_DRAFT)
    with open(os.path.join(dirpath, "task.md"), "w", encoding="utf-8") as fh:
        fh.write(BLOCKED_TASK)
    return dirpath


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default=os.path.join(os.path.dirname(ROOT), "example-runs"))
    ap.add_argument("--negative-only", action="store_true")
    ap.add_argument("--skip-spec", action="store_true")
    args = ap.parse_args()
    os.makedirs(args.outdir, exist_ok=True)

    py = sys.executable
    assertions = []

    def ok(name, cond, detail):
        assertions.append({"assertion": name, "pass": bool(cond), "detail": detail})
        print("   [%s] %s -- %s" % ("PASS" if cond else "FAIL", name, detail))

    cases = sorted(d for d in os.listdir(EX)
                   if os.path.isdir(os.path.join(EX, d)) and not d.startswith("_"))
    summary = {"skill": "academic-language-polish", "cases": [], "assertions": assertions,
               # host paths stay out of the shipped record; the run identity is the timestamp
               "outdir": "<run-outdir>",
               "package_root": "<skill-root>"}
    print("== 正样本：%d 个示例 ==" % len(cases))

    for case in ([] if args.negative_only else cases):
        cdir = os.path.join(EX, case)
        odir = os.path.join(args.outdir, case)
        os.makedirs(odir, exist_ok=True)
        code, out, err = _run([py, os.path.join(HERE, "polish.py"), "--input", cdir,
                               "--output", odir, "--mark-example"])
        res_path = os.path.join(odir, "result.json")
        row = {"case": case, "exit_code": code, "stderr": err.strip()[-300:]}
        if code != 0 or not os.path.isfile(res_path):
            ok("%s/run" % case, False, "polish.py 退出码 %s，stderr=%s" % (code, err.strip()[-200:]))
            summary["cases"].append(row)
            continue
        res = _read_json(res_path)
        cov = _contract_coverage(res)
        missing = [c["field"] for c in cov if not c["non_empty"]]
        edits_field = None
        for t in (res.get("output_contract_resolution") or []):
            if t.get("matched_producer") == "edits":
                edits_field = t.get("field")
                break
        edits_obj = res.get(edits_field) if edits_field else (res.get("diagnostics") or {}).get("edits")
        row.update({"fields": cov, "missing": missing, "edits_field": edits_field,
                    "edits": len(edits_obj or []),
                    "example_marked": bool(res.get("EXAMPLE_OUTPUT"))})
        # preservation summary (top-level only when the contract asked for it,
        # otherwise the engine always carries it under diagnostics)
        pres = None
        for v in res.values():
            if isinstance(v, dict) and "checks" in v and "overall_pass" in v:
                pres = v
                break
        if pres is None:
            pres = (res.get("diagnostics") or {}).get("preservation")
        row["preservation_pass"] = bool(pres and pres.get("overall_pass"))
        row["preservation_failures"] = (pres or {}).get("failure_count")
        summary["cases"].append(row)

        ok("%s/run" % case, True, "退出码 0，%d 条修改" % row["edits"])
        ok("%s/contract-coverage" % case, not missing,
           "声明字段 %d 个全部非空" % len(cov) if not missing else "空字段: %s" % missing)
        ok("%s/preservation" % case, row["preservation_pass"],
           "保真检查 %s（failures=%s）" % ("全部通过" if row["preservation_pass"] else "未通过",
                                        row["preservation_failures"]))
        ok("%s/example-marked" % case, row["example_marked"], "输出带 EXAMPLE_OUTPUT 标注（非正式案例结果）")

        # ---- completeness / rigour layer（五字段：parse.status / case_status /
        # missing_information / answer_evidence / verification / document_structure）
        ok("%s/five-fields-present" % case,
           all(k in res for k in ("parse", "case_status", "missing_information", "answer_evidence",
                                  "verification", "document_structure"))
           and all(res[k] for k in ("parse", "case_status", "answer_evidence",
                                    "verification", "document_structure")),
           "顶层含 parse/case_status/missing_information/answer_evidence/verification/document_structure，"
           "除 missing_information（本例应为空）外均非空")
        ok("%s/case-status-not-optimistic" % case,
           res["case_status"]["status"] == "complete"
           and res["parse"]["status"] in ("ok", "partial")
           and not res["missing_information"]
           and res["case_status"]["answered_fields"] == res["case_status"]["required_fields"],
           "parse.status=%s / case_status=%s（全部 %s 个必填字段都有值且通过证据校验才写 complete）" % (
               res["parse"]["status"], res["case_status"]["status"],
               res["case_status"]["required_fields"]))
        vchk = res["verification"].get("checks") or []
        ok("%s/verification-executed" % case,
           res["verification"]["executed"] >= 5 and len(vchk) >= 5
           and all(c.get("what_was_run") and c.get("detail") for c in vchk),
           "实际执行并逐条记录 %d 项检查（pass %d / fail %d），每项含 what_was_run 与实测 detail" % (
               res["verification"]["executed"], res["verification"]["passed"], res["verification"]["failed"]))
        est = res.get("evidence_stats") or {}
        ok("%s/evidence-actually-ran" % case,
           est.get("quote_checked", 0) > 0
           and est.get("quote_verified") == est.get("quote_checked")
           and est.get("numbers_traced") == est.get("numbers_checked")
           and est.get("fields_answered") == est.get("fields_total"),
           "实测通过率：逐字引用 checked=%s verified=%s；数字溯源 checked=%s traced=%s；"
           "字段作答 %s/%s" % (est.get("quote_checked"), est.get("quote_verified"),
                            est.get("numbers_checked"), est.get("numbers_traced"),
                            est.get("fields_answered"), est.get("fields_total")))
        bad_rows = [r["field"] for r in res["answer_evidence"]
                    if not r.get("answered") or not r.get("verified") or not r.get("verification_reason")]
        ok("%s/answer-evidence-complete" % case, not bad_rows,
           "answer_evidence %d 个字段，每个都带 answered/verified/verification_reason"
           "（未过项的字段: %s）" % (len(res["answer_evidence"]), bad_rows or "无"))
        undloc = [m["name"] for m in res["document_structure"]["materials"]
                  if any("locator" not in h or not h["locator"] for h in m["headings"])
                  or any("locator" not in p or not p["locator"] for p in m["paragraphs"])
                  or not m.get("title")]
        ok("%s/document-structure-locators" % case,
           bool(res["document_structure"]["materials"]) and not undloc,
           "document_structure：%s；标题/章节/段落逐条带 locator（缺 locator 的材料: %s）" % (
               json.dumps(res["document_structure"]["totals"], ensure_ascii=False), undloc or "无"))
        trace_fields = [t.get("field") for t in (res.get("output_contract_resolution") or [])]
        mirror = res.get("contract_fields") or {}
        ok("%s/contract-fields-mirrored" % case,
           all(f in mirror and mirror[f] == res.get(f) for f in trace_fields) and bool(trace_fields),
           "contract_fields 镜像 %d 个契约字段，且 trace 的 field 就是结果顶层真键" % len(trace_fields))

        # ---- 本轮修复的回归护栏（每条都对应一个已修缺陷）----
        diag = res.get("diagnostics") or {}
        nhc = diag.get("needs_human_confirmation") or {}
        hc_items = nhc.get("items") or []
        ok("%s/needs-hc" % case,
           nhc.get("total") == len(hc_items) and len(hc_items) > 0
           and all(it.get("location") and it.get("confirm_question") for it in hc_items),
           "需作者确认 %d 条（%s），每条带定位与具体问题" % (
               len(hc_items), ", ".join("%s=%d" % kv for kv in sorted((nhc.get("by_kind") or {}).items()))))
        fid = diag.get("fidelity_declaration") or {}
        ok("%s/fidelity" % case,
           bool(fid.get("statement")) and (fid.get("counts") or {}).get("total") == len(fid.get("blocks") or [])
           and fid.get("all_verbatim") is True,
           (fid.get("statement") or "(缺失)")[:90])
        rnote = res.get("rejected_edits_note") or {}
        rej = res.get("rejected_edits") or []
        ok("%s/rejected-ledger" % case,
           rnote.get("total") == len(rej)
           and ((bool(rej) and all(r.get("rule_id") and r.get("reason") for r in rej))
                or bool(rnote.get("empty_reason"))),
           "拒绝台账 %d 条，note.total=%s%s" % (
               len(rej), rnote.get("total"),
               "" if rej else "（空台账必须写明理由，不许留空壳）"))
        terms = diag.get("terminology") or []
        ok("%s/terminology" % case, bool(terms) and all(t.get("kind") for t in terms),
           "术语表 %d 行（%s）" % (len(terms), ", ".join(sorted({str(t.get("kind")) for t in terms}))))
        # 落盘文件本身不能是 2 字节空壳（空台账/空术语表必须带理由）
        tpath = os.path.join(odir, "terminology.json")
        rpath = os.path.join(odir, "rejected_edits.json")
        tfile = rfile = None
        try:
            with open(tpath, encoding="utf-8") as fh:
                tfile = json.load(fh)
            with open(rpath, encoding="utf-8") as fh:
                rfile = json.load(fh)
        except Exception:  # noqa: BLE001
            pass
        ok("%s/artifact-files" % case,
           isinstance(tfile, list) and len(tfile) > 0 and os.path.getsize(tpath) > 2
           and isinstance(rfile, dict) and rfile.get("total") == len(rfile.get("items") or [])
           and (bool(rfile.get("items")) or bool(rfile.get("empty_reason")))
           and os.path.getsize(rpath) > 2,
           "terminology.json %d B / rejected_edits.json %d B（空台账带 empty_reason）" % (
               os.path.getsize(tpath) if os.path.exists(tpath) else 0,
               os.path.getsize(rpath) if os.path.exists(rpath) else 0))
        if case.startswith(("case-02", "case-04")):
            ok("%s/terminology-zh" % case, any(t.get("kind") != "audit" for t in terms),
               "中文材料的术语表不是占位行：登记 %d 项（%s）" % (
                   sum(1 for t in terms if t.get("kind") != "audit"),
                   ", ".join(str(t.get("canonical")) for t in terms if t.get("kind") != "audit")))
        if case == "case-02-zh-thesis":
            pol_file = next((f for f in sorted(os.listdir(odir)) if f.startswith("polished_")), None)
            pol = ""
            if pol_file:
                with open(os.path.join(odir, pol_file), encoding="utf-8") as fh:
                    pol = fh.read()
            ok("case-02/mixed-language-fixed", "固定了随机种子" in pol and "fix了" not in pol,
               "中英混用已改为「固定了随机种子」，且无英文动词残留")
            ok("case-02/bracket-style-unified",
               "（a）" in pol and "（b）" in pol and "(b)" not in pol and "（a） " not in pol,
               "同一句内（a）与（b）风格统一为全角，且括注两侧无多余空格")
            ok("case-02/degree-preserved", "非常重要的意义" in pol,
               "程度副词「非常」按结论强度守恒原则保留（未被削弱）")
            ok("case-02/anomaly-flagged",
               any(it.get("kind") == "material_anomaly" and "温度" in (it.get("message") or "")
                   for it in hc_items),
               "材料可疑值「训练温度 25℃」已标注为需作者确认，且原文未改")

        # independent audit: original material vs polished material
        mats = sorted(f for f in os.listdir(cdir) if f.lower().endswith((".md", ".txt"))
                      and f not in ("task.md",))
        pairs = []
        for m in mats:
            pol = os.path.join(odir, "polished_" + m)
            if os.path.isfile(pol):
                pairs.append({"original": os.path.join(cdir, m), "candidate": pol})
        if pairs:
            # The pair list needs absolute paths for audit_external.py, so it is a
            # transient hand-off file, not part of the run record: it is deleted
            # afterwards, which also keeps host paths out of the shipped output.
            pj = os.path.join(odir, "_audit_pairs.json")
            with open(pj, "w", encoding="utf-8") as fh:
                json.dump(pairs, fh, ensure_ascii=False, indent=1)
            code2, out2, err2 = _run([py, os.path.join(HERE, "audit_external.py"),
                                      "--pairs", pj, "--json",
                                      "--edits", os.path.join(odir, "edits.json")])
            try:
                os.remove(pj)
            except OSError:
                pass
            try:
                rep = json.loads(out2)
            except Exception:  # noqa: BLE001
                rep = None
            passed = bool(rep) and all((r["pass"] for r in (rep if isinstance(rep, list) else [rep])))
            row["audit_pass"] = passed
            with open(os.path.join(odir, "audit_report.json"), "w", encoding="utf-8") as fh:
                json.dump(rep, fh, ensure_ascii=False, indent=1)
            ok("%s/audit" % case, passed,
               "独立核验器对 %d 份材料判定 %s" % (len(pairs), "全部不变量通过" if passed else "存在未通过项"))

    # ---- 阻塞样本：输入读得了，但必填项答不出（parse.status 与 case_status 必须分开）
    print("== 阻塞样本：解析成功但必填项答不出 ==")
    if not args.negative_only:
        bdir = write_blocked_case(os.path.join(args.outdir, "_blocked-case"))
        bodir = os.path.join(args.outdir, "_blocked-case-out")
        os.makedirs(bodir, exist_ok=True)
        code5, out5, err5 = _run([py, os.path.join(HERE, "polish.py"), "--input", bdir,
                                  "--output", bodir, "--mark-example"])
        bres_path = os.path.join(bodir, "result.json")
        if code5 != 0 or not os.path.isfile(bres_path):
            ok("blocked/run", False, "polish.py 退出码 %s，stderr=%s" % (code5, err5.strip()[-200:]))
        else:
            bres = _read_json(bres_path)
            bmiss = bres.get("missing_information") or []
            bkinds = sorted({m.get("kind") for m in bmiss})
            ok("blocked/run", True, "退出码 0（运行本身成功；被阻塞的是案例，不是运行）")
            ok("blocked/parse-status-ok", bres["parse"]["status"] == "ok",
               "parse.status=%s（输入读得了）；case_json=%s task.md=%s 材料 %d 份" % (
                   bres["parse"]["status"], bres["parse"]["case_json_present"],
                   bres["parse"]["task_md_present"], len(bres["parse"]["materials_read"])))
            ok("blocked/case-status-blocked", bres["case_status"]["status"] == "blocked",
               "case_status=%s —— 不是 ok、不是 complete，也不是 failed（读得了但没答完）" % (
                   bres["case_status"]["status"]))
            ok("blocked/statuses-are-two-fields",
               bres["parse"]["status"] == "ok" and bres["case_status"]["status"] == "blocked",
               "同一份 result.json 里 parse.status=ok 且 case_status=blocked，两个字段互不替代")
            ok("blocked/missing-declared", bool(bmiss)
               and all(m.get("field") and m.get("kind") and m.get("detail") and m.get("hint") for m in bmiss)
               and all(m["kind"] in ("object_not_present", "not_reported_in_source", "parse_failed")
                       for m in bmiss),
               "missing_information %d 条，kind=%s，每条含 field/kind/detail/hint" % (len(bmiss), bkinds))
            ok("blocked/missing-kinds-classified", len(bkinds) >= 2,
               "缺项被区分为 %d 类：%s（匹配不到任何生产者=object_not_present；"
               "匹配到但本次无产出=not_reported_in_source）" % (len(bkinds), bkinds))
            unanswered = [r["field"] for r in bres["answer_evidence"] if not r.get("answered")]
            ok("blocked/evidence-marks-unanswered",
               len(unanswered) == len(bmiss)
               and all(r["verified"] is False for r in bres["answer_evidence"] if not r["answered"]),
               "answer_evidence 中 %d 个字段 answered=false 且 verified=false，与 missing_information 一一对应" % len(unanswered))
            bchecks = {c["id"]: c for c in (bres["verification"].get("checks") or [])}
            ok("blocked/verification-reports-the-gap",
               "contract.required_fields_non_empty" in bchecks
               and bchecks["contract.required_fields_non_empty"]["pass"] is False
               and "status.missing_information_consistent" in bchecks
               and bchecks["status.missing_information_consistent"]["pass"] is True,
               "verification 如实报出 contract.required_fields_non_empty=FAIL 且 "
               "status.missing_information_consistent=PASS（缺项与 blocked 一致）")
            pages = [r.get("page") for r in bres["answer_evidence"] if r.get("page") is not None]
            ok("blocked/pages-real-not-invented",
               bres["document_structure"]["page_scheme"] == ["explicit_markers"]
               and bool(pages) and all(isinstance(p, int) and p >= 1 for p in pages),
               "输入带显式分页标记 -> page_scheme=%s，证据里拿到真实页码 %s（无标记时该字段为 null）" % (
                   bres["document_structure"]["page_scheme"], sorted(set(pages))))
            ok("blocked/exit-code-is-zero", code5 == 0,
               "退出码 %s：案例被 blocked 不等于运行失败，CLI 仍返回 0" % code5)
            summary["blocked_case"] = {
                "parse_status": bres["parse"]["status"],
                "case_status": bres["case_status"]["status"],
                "missing_fields": [m["field"] for m in bmiss],
                "missing_kinds": bkinds,
                "page_scheme": bres["document_structure"]["page_scheme"],
                "verification": {"executed": bres["verification"]["executed"],
                                 "passed": bres["verification"]["passed"],
                                 "failed": bres["verification"]["failed"]},
            }

    # negative control: the auditor must reject the injected-defect manuscript
    print("== 负样本：核验器必须抓错 ==")
    neg = os.path.join(EX, "_negative", "injected-defects.md")
    base = os.path.join(EX, "case-01-en-abstract", "draft.md")
    if os.path.isfile(neg) and os.path.isfile(base):
        code3, out3, err3 = _run([py, os.path.join(HERE, "audit_external.py"),
                                  "--original", base, "--candidate", neg, "--json"])
        try:
            nrep = json.loads(out3)
        except Exception:  # noqa: BLE001
            nrep = None
        failed_items = [c["item"] for c in (nrep or {}).get("checks", []) if not c["pass"]]
        ok("negative-control/rejected", code3 == 2 and bool(failed_items),
           "退出码 %d，抓到不通过项 %s" % (code3, failed_items))
        summary["negative"] = {"exit_code": code3, "failed_items": failed_items}
        with open(os.path.join(args.outdir, "audit_report.negative.json"), "w", encoding="utf-8") as fh:
            json.dump(nrep, fh, ensure_ascii=False, indent=1)
    else:
        ok("negative-control/rejected", False, "缺少负样本文件")

    # Chinese negative control: 中英混用 / 括号风格不一致 / 程度副词被误删 必须各自被抓到
    negzh = os.path.join(EX, "_negative", "zh-injected-defects.md")
    basezh = os.path.join(EX, "_negative", "zh-clean.md")
    if os.path.isfile(negzh) and os.path.isfile(basezh):
        code5, out5, err5 = _run([py, os.path.join(HERE, "audit_external.py"),
                                  "--original", basezh, "--candidate", negzh, "--json"])
        try:
            zrep = json.loads(out5)
        except Exception:  # noqa: BLE001
            zrep = None
        zfailed = [c["item"] for c in (zrep or {}).get("checks", []) if not c["pass"]]
        ok("negative-zh/rejected", code5 == 2 and bool(zfailed),
           "退出码 %d，抓到不通过项 %s" % (code5, zfailed))
        need = {"mixed_language", "bracket_style", "degree"}
        ok("negative-zh/specific-defects", need <= set(zfailed),
           "中英混用/括号风格/程度副词三项必须各自被抓到；实际命中 %s%s" % (
               sorted(need & set(zfailed)), "" if need <= set(zfailed) else "，缺 %s" % sorted(need - set(zfailed))))
        summary["negative_zh"] = {"exit_code": code5, "failed_items": zfailed}
        with open(os.path.join(args.outdir, "audit_report.negative-zh.json"), "w", encoding="utf-8") as fh:
            json.dump(zrep, fh, ensure_ascii=False, indent=1)
    else:
        ok("negative-zh/rejected", False, "缺少中文负样本文件")

    # ---------------------------------------------------------------- contract
    # Regression guard for the contract matcher. These are the exact field names
    # that a plural-only keyword table dropped in r3 (each one silently removed a
    # whole piece of evidence from the deliverable), plus one macro-shaped key
    # that must be recognised as manuscript text.
    print("== 契约字段匹配 ==")
    sys.path.insert(0, HERE)
    import pl_case as _pl_case
    import pl_contract as _pl_contract

    refdir = os.path.join(ROOT, "references")
    probe = {"polished_text": "润色后的完整正文。", "edits": [], "terminology": [],
             "preservation": {"checks": []}, "sources": [], "uncertainty": [],
             "status": {}, "needs_human_confirmation": {}, "fidelity_declaration": {},
             "metrics": {}, "summary": "", "artifacts": [], "requirements": [],
             "bilingual": {}, "style_report": {}, "paragraphs": [], "sentences": [],
             "annotated_text": "", "review_response": {}, "section_structure": {},
             "full_artifact_bundle": {"bundle": True}}
    expect = {
        "invariant_audit": "preservation",
        "citation_map": "sources",
        "open_items": "uncertainty",
        "modification_records": "edits",
        "clean_manuscript": "polished_text",
        "term_base": "terminology",
        "run_meta": "status",
        "change_log": "edits",
    }
    contract_probe = {k: "" for k in expect}
    resolved, trace = _pl_contract.resolve(contract_probe, probe, refdir)
    got = {t["field"]: t.get("matched_producer") for t in trace}
    bad = {k: got.get(k) for k, v in expect.items() if got.get(k) != v}
    ok("contract/unseen-field-names", not bad,
       "8 个未见过的字段名必须各自解析到正确 producer；实际 %s" % (
           json.dumps({k: got.get(k) for k in expect}, ensure_ascii=False) if not bad
           else "错配 %s" % json.dumps(bad, ensure_ascii=False)))
    ok("contract/no-empty-placeholder", all(
        not (isinstance(resolved.get(t["field"]), (list, dict, str)) and len(resolved.get(t["field"])) == 0)
        for t in trace),
       "解析结果不得出现空列表/空字符串占位（未命中必须是带 reason 的 not_found 对象）")
    ok("contract/material-key-forms",
       all(_pl_case._is_material_key(k) for k in
           ("manuscript_text", "source_text", "materials", "draft", "sections")),
       "manuscript_text / source_text 等复合键必须被识别为稿件正文")
    ok("contract/material-key-excludes-metadata",
       not any(_pl_case._is_material_key(k) for k in
               ("task_text", "output_contract", "case_id", "glossary", "instruction_text")),
       "task_text / output_contract / case_id / glossary 不得被当作稿件正文")

    # Truncated case.json: the case_id must still be reported (the run is graded
    # per case, so silently dropping the id loses the attribution), and the
    # glossary declared AFTER output_contract must still be found.
    import tempfile
    probe_dir = tempfile.mkdtemp(prefix="pl-case-", dir=args.outdir)
    with open(os.path.join(probe_dir, "case.json"), "w", encoding="utf-8") as fh:
        fh.write('{"case_id": "truncated-42", "output_contract": {"polished_text": "润色后的完整正文。"},'
                 ' "glossary": [{"term": "data set", "canonical": "dataset"}], "materials": [')
    with open(os.path.join(probe_dir, "draft.md"), "w", encoding="utf-8") as fh:
        fh.write("# Title\n\n" + "The data set is used here and the result is quite clear. " * 4 + "\n")
    cinfo = _pl_case.load_case(probe_dir)
    ok("contract/case-id-salvage", cinfo.get("case_id") == "truncated-42",
       "截断的 case.json 仍须报出 case_id；实际 %r（来源 %s）" % (
           cinfo.get("case_id"), cinfo.get("case_id_source")))
    ok("contract/keywalk-not-aborted",
       bool(cinfo.get("contract")) and len(cinfo.get("materials") or []) >= 1,
       "扫描不得因先遇到 output_contract 就整体中断；contract=%d 字段, materials=%d 份" % (
           len(cinfo.get("contract") or {}), len(cinfo.get("materials") or [])))

    # Deliverables must not carry the author's local layout: a shipped result.json
    # that names E:\... or C:\... both leaks the author's machine and reads wrong
    # once the Skill is installed elsewhere (e.g. /skills/weekly-skill).
    _LEAK = re.compile(r"(?<![A-Za-z0-9+.\-])[A-Za-z]:[\\/]{1,2}|(?<![A-Za-z0-9+.\-])/(?:root|home|Users)/")
    leaked = []
    for _dp, _dn, _fn in os.walk(args.outdir):
        for _f in _fn:
            _p = os.path.join(_dp, _f)
            if os.path.getsize(_p) > 2_000_000:
                continue
            try:
                _t = open(_p, encoding="utf-8", errors="ignore").read()
            except Exception:  # noqa: BLE001
                continue
            if _LEAK.search(_t):
                leaked.append(os.path.relpath(_p, args.outdir))
    ok("package/no-host-paths", not leaked,
       "运行产物中不得出现本机绝对路径；命中 %s" % (leaked or "无"))

    if not args.skip_spec:
        print("== 包规格 ==")
        code4, out4, err4 = _run([py, os.path.join(HERE, "spec_check.py"), "--root", ROOT,
                                  "--exclude", os.path.abspath(args.outdir), "--json"])
        try:
            srep = json.loads(out4)
        except Exception:  # noqa: BLE001
            srep = None
        ok("spec/compliant", code4 == 0, "退出码 %d；%s" % (
            code4, json.dumps((srep or {}).get("counts"), ensure_ascii=False)))
        summary["spec"] = srep

    summary["pass"] = all(a["pass"] for a in assertions)
    with open(os.path.join(args.outdir, "SELFTEST.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=1)
    print("=> %s（断言 %d 条，失败 %d 条）" % (
        "全部通过" if summary["pass"] else "存在失败",
        len(assertions), sum(1 for a in assertions if not a["pass"])))
    print("   报告: %s" % os.path.join(args.outdir, "SELFTEST.json"))
    return 0 if summary["pass"] else 2


if __name__ == "__main__":
    sys.exit(main())

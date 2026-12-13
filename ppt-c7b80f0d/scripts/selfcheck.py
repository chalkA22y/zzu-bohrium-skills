# -*- coding: utf-8 -*-
"""selfcheck.py -- self-test that proves the paper2ppt pipeline is not empty.

Runs the bundled example in three modes, asserts the invariants, and prints the actual
numbers. It deliberately writes every output to a temporary directory so that running
the self-check does NOT change the skill package file count.

Checks (each produces a real assertion line):
  1. deterministic auto_outline path -> status ok, hard violations = 0
  2. curated plan path             -> status ok, hard violations = 0
  3. negative control (fabricated number + dangling figure) -> hard violations > 0
  4. positive control (real number) -> no false flag
  5. contract resolution maps every declared example field
  6. the .pptx opens with python-pptx and has the expected slide count

Exit 0 iff every check passes.
"""
from __future__ import annotations

import os
import sys
import tempfile

sys.dont_write_bytecode = True  # self-check must not pollute the package with .pyc

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def _check(name, cond, detail=""):
    print("[%s] %s %s" % ("ok" if cond else "FAIL", name, detail))
    return bool(cond)


def main(argv=None) -> int:
    import json

    from paper_model import PaperModel
    from plan import auto_outline
    from run_deck import run_case
    from verify import verify_plan

    examples = os.path.join(PARENT, "examples")
    paper_path = os.path.join(examples, "paper.txt")
    case_path = os.path.join(examples, "case.json")
    plan_path = os.path.join(examples, "slides_plan.example.json")

    results = []

    case = json.load(open(case_path, encoding="utf-8"))
    paper_text = open(paper_path, encoding="utf-8").read()
    model = PaperModel(paper_text)
    plan_json = json.load(open(plan_path, encoding="utf-8"))

    tmp = tempfile.mkdtemp(prefix="paper2ppt-selftest-")

    # 1. auto outline path
    try:
        r1 = run_case(case, examples, os.path.join(tmp, "auto"), changes=None)
        ok = r1["status"]["state"] == "ok" and r1["status"]["hard_violations"] == 0
        results.append(_check("auto_outline path", ok,
                              "status=%s hard=%s slides=%s" % (
                                  r1["status"]["state"], r1["status"]["hard_violations"],
                                  r1["status"]["slide_count"])))
    except Exception as exc:  # noqa: BLE001
        results.append(_check("auto_outline path", False, "exception %s: %s" % (type(exc).__name__, exc)))

    # 2. curated plan path
    try:
        r2 = run_case(case, examples, os.path.join(tmp, "plan"), plan=plan_json, changes=None)
        ok = r2["status"]["state"] == "ok" and r2["status"]["hard_violations"] == 0
        results.append(_check("curated plan path", ok,
                              "status=%s hard=%s slides=%s" % (
                                  r2["status"]["state"], r2["status"]["hard_violations"],
                                  r2["status"]["slide_count"])))
    except Exception as exc:  # noqa: BLE001
        results.append(_check("curated plan path", False, "exception %s: %s" % (type(exc).__name__, exc)))

    # 3. negative control: fabricated number + dangling figure must be flagged
    neg = {"deck_title": "t", "slides": [{"kind": "content", "title": "bad", "bullets": [
        {"text": "achieves 99.9% accuracy", "source": {"kind": "section", "heading": "3 Results"}},
        {"text": "see Figure 9", "source": {"kind": "section", "heading": "3 Results"}}]}]}
    vneg = verify_plan(neg, model)
    results.append(_check("negative control flagged", vneg["hard_violations"] >= 2,
                          "hard=%d (expect >=2)" % vneg["hard_violations"]))

    # 4. positive control: real number must NOT be flagged
    pos = {"deck_title": "t", "slides": [{"kind": "content", "title": "good", "bullets": [
        {"text": "reduces RMSE by 17.3% at 10-day lead time",
         "source": {"kind": "section", "heading": "1 Introduction"}}]}]}
    vpos = verify_plan(pos, model)
    results.append(_check("positive control clean", vpos["hard_violations"] == 0,
                          "hard=%d (expect 0)" % vpos["hard_violations"]))

    # 5. contract resolution
    contract_fields = set(case.get("output_contract", {}).keys())
    matched = {r["field"] for r in r2.get("output_contract_resolution", []) if r.get("matched_producer")}
    results.append(_check("contract resolution", contract_fields.issubset(matched),
                          "declared=%d matched=%d" % (len(contract_fields), len(matched))))

    # 6. pptx reopens with python-pptx
    try:
        from pptx import Presentation
        deck_path = os.path.join(tmp, "plan", "deck.pptx")
        prs = Presentation(deck_path)
        n = len(prs.slides._sldIdLst)
        results.append(_check("pptx opens + editable", n == len(plan_json["slides"]) + 1,
                              "slides=%d (expect %d + thank-you)" % (n, len(plan_json["slides"]))))
    except Exception as exc:  # noqa: BLE001
        results.append(_check("pptx opens + editable", False, "exception %s: %s" % (type(exc).__name__, exc)))

    # 7. Chinese paper: figures/tables/references extraction + outline verify clean
    zh = ("# 基于网格注意力的长程气象预报方法\n## 摘要\n本文提出 GridFormer，10 天 RMSE 比 IFS 降低 17.3%。\n"
          "## 1 引言\n学习式模型 7 天后精度退化 [1]。\n## 2 方法\n见图 1 与表 1。\n## 3 结果\n10 天 RMSE 为 421.7。\n"
          "## 4 讨论\n局限在于极端降水。\n## 5 结论\n更低 RMSE。\n## 图\n图 1. 结构总览。\n## 表\n表 1. 超参 18 层。\n"
          "## 参考文献\n[1] Pathak, J. arXiv 2022.\n")
    zmodel = PaperModel(zh)
    zok = (zmodel.title != "" and zmodel.figure_labels() == {"Figure 1"}
           and zmodel.table_labels() == {"Table 1"} and len(zmodel.references) == 1)
    results.append(_check("chinese paper model", zok,
                          "title=%r fig=%s tab=%s refs=%d" % (
                              zmodel.title[:20], zmodel.figure_labels(),
                              zmodel.table_labels(), len(zmodel.references))))

    passed = sum(results)
    total = len(results)
    print("SELF-CHECK %d/%d" % (passed, total))
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
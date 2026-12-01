#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""离线自检：不需要正式案例、不需要 PDF，用合成数据验证版面逻辑。

跑法：  python3 scripts/selfcheck.py
成功标志：末行打印  SELFCHECK PASS n/n
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import layout  # noqa: E402

CHECKS = []


def check(name):
    def deco(fn):
        CHECKS.append((name, fn))
        return fn
    return deco


def mkword(text, x0, x1, y0, y1, size=10.0):
    return {"text": text, "x0": x0, "x1": x1, "y0": y0, "y1": y1, "size": size}


def two_column_page():
    """造一页标准双栏：左右各 3 行，中间留大空白走廊。"""
    words = []
    # 跨栏大标题
    words.append(mkword("A Study of Two Column Layout", 150, 450, 740, 760, 16))
    # 左栏
    for i, y in enumerate([700, 680, 660]):
        words.append(mkword("LEFT-%d" % i, 60, 240, y, y + 10))
    # 右栏
    for i, y in enumerate([700, 680, 660]):
        words.append(mkword("RIGHT-%d" % i, 330, 520, y, y + 10))
    return {"page": 1, "width": 612.0, "height": 792.0, "words": words}


@check("detect_columns 识别出双栏")
def _c1():
    page = two_column_page()
    cols = layout.detect_columns(page["words"], page["width"])
    assert len(cols) == 2, "expected 2 columns, got %d: %r" % (len(cols), cols)
    assert cols[0][1] <= cols[1][0] + 1, "columns overlap: %r" % (cols,)
    return "columns=%r" % ([(round(a), round(b)) for a, b in cols],)


@check("order_page 左栏读完再读右栏（不交错）")
def _c2():
    page = two_column_page()
    cols, ordered = layout.page_layout(page["words"], page["width"], page["height"])
    assert len(cols) == 2, "columns=%d" % len(cols)
    seq = [l["text"] for l in ordered]
    left = [i for i, t in enumerate(seq) if t.startswith("LEFT")]
    right = [i for i, t in enumerate(seq) if t.startswith("RIGHT")]
    assert len(left) == 3 and len(right) == 3, "line count wrong: %r" % (seq,)
    assert max(left) < min(right), "columns interleaved: %r" % (seq,)
    assert seq.index("A Study of Two Column Layout") < min(left), "title not first: %r" % (seq,)
    return "order=%r" % (seq,)


@check("单栏页面不被误判成多栏")
def _c3():
    words = [mkword("single column text line %d" % i, 72, 540, 700 - i * 20, 710 - i * 20)
             for i in range(5)]
    cols = layout.detect_columns(words, 612.0)
    assert len(cols) == 1, "single column misdetected as %d" % len(cols)
    return "columns=1"


@check("页眉页脚跨页剔除")
def _c4():
    pages = []
    for p in range(3):
        lines = [
            {"top": 20.0, "bottom": 30.0, "text": "Journal of Testing Vol. 1", "words": []},
            {"top": 200.0, "bottom": 210.0, "text": "body page %d" % p, "words": []},
            {"top": 760.0, "bottom": 770.0, "text": "page %d" % (p + 1), "words": []},
        ]
        pages.append((lines, 792.0))
    cleaned, removed = layout.strip_headers_footers(pages)
    texts = [l["text"] for lines, _ in cleaned for l in lines]
    assert not any("Journal of Testing" in t for t in texts), "header not stripped: %r" % texts
    assert not any(t.startswith("page ") for t in texts), "footer not stripped: %r" % texts
    assert sum(1 for t in texts if t.startswith("body")) == 3, "body lost: %r" % texts
    return "removed=%d body_kept=3" % len(removed)


@check("中文同行拼接不加空格")
def _c5():
    words = [mkword("文献", 60, 80, 700, 710), mkword("解析", 80, 100, 700, 710),
             mkword("结果", 100, 120, 700, 710)]
    line = layout.group_lines(words, 792.0)[0]
    assert line["text"] == "文献解析结果", "got %r" % line["text"]
    return "text=%s" % line["text"]


@check("英文同行拼接保留空格")
def _c6():
    words = [mkword("literature", 60, 100, 700, 710), mkword("parsing", 104, 140, 700, 710)]
    line = layout.group_lines(words, 792.0)[0]
    assert line["text"] == "literature parsing", "got %r" % line["text"]
    return "text=%s" % line["text"]


@check("上下标不把一行拆开")
def _c7():
    words = [mkword("H", 60, 70, 700, 710), mkword("2", 70, 74, 698, 704),
             mkword("O", 74, 84, 700, 710)]
    lines = layout.group_lines(words, 792.0)
    assert len(lines) == 1, "superscript split the line: %d" % len(lines)
    return "lines=1 text=%s" % lines[0]["text"]


@check("章节标题被识别为 heading")
def _c8():
    lines = [
        {"top": 100, "text": "1 Introduction", "words": [{"text": "1 Introduction", "size": 12}]},
        {"top": 120, "text": "This is body text with no heading.", "words": [{"text": "x", "size": 10}]},
        {"top": 140, "text": "2.1 Data Collection", "words": [{"text": "2.1 Data Collection", "size": 12}]},
    ]
    kinds = [layout.classify_line(l, 10.0) for l in lines]
    assert kinds[0] == "heading", "got %r" % kinds
    assert kinds[1] == "body", "got %r" % kinds
    assert kinds[2] == "heading", "got %r" % kinds
    return "kinds=%r" % (kinds,)


@check("图表题注被识别为 caption")
def _c9():
    for text in ("Figure 3. Architecture of the model", "表 2 实验参数",
                 "Table 1: Comparison results"):
        line = {"top": 0, "text": text, "words": [{"text": text, "size": 9}]}
        got = layout.classify_line(line, 10.0)
        assert got == "caption", "%r -> %r" % (text, got)
    return "captions ok"


@check("无坐标降级路径不崩且如实标记")
def _c10():
    doc = {"degraded": True, "pages": [
        {"page": 1, "text": "line one\n\nline two\nline three", "height": 792}]}
    out = layout.analyze(doc)
    assert out["degraded"] is True
    assert len(out["lines"]) == 3, "got %d lines" % len(out["lines"])
    return "lines=3 degraded=True"


@check("analyze 端到端产出结构字段")
def _c11():
    doc = {"degraded": False, "pages": [two_column_page()]}
    out = layout.analyze(doc)
    for key in ("pages", "lines", "sections", "stats"):
        assert key in out, "missing %s" % key
    assert out["stats"]["lines"] >= 6, "too few lines: %r" % out["stats"]
    json.dumps(out, ensure_ascii=False)  # 必须可序列化
    return "lines=%d sections=%d" % (out["stats"]["lines"], out["stats"]["sections"])


@check("表格候选行能被识别")
def _c12():
    words = []
    for i, y in enumerate([700, 690, 680]):
        for j, x in enumerate([60, 200, 340]):
            words.append(mkword("c%d%d" % (i, j), x, x + 40, y, y + 8))
    lines = layout.group_lines(words, 792.0)
    blocks = layout.detect_table_rows(lines, [(0, 612)])
    assert blocks, "no table candidate detected"
    return "blocks=%d" % len(blocks)


def _fake_analysis():
    """一页两行的最小分析结果，给交付审计层做离线用例。"""
    return {
        "degraded": False,
        "pages": [{"page": 1, "width": 612.0, "height": 792.0, "columns": 1,
                   "column_edges": [0.0, 612.0], "lines": []}],
        "lines": [
            {"page": 1, "ordinal": 1, "top": 100.0, "bbox": [50.0, 100.0, 550.0, 112.0],
             "size": 12.0, "column": 0, "text": "1 Introduction", "kind": "heading"},
            {"page": 1, "ordinal": 2, "top": 120.0, "bbox": [50.0, 120.0, 550.0, 132.0],
             "size": 10.0, "column": 0,
             "text": "Bidirectional encoders are pre-trained on unlabeled text.",
             "kind": "body"},
        ],
        "sections": [],
        "table_candidates": [],
        "removed_headers_footers": [],
        "stats": {"pages": 1, "lines": 2, "sections": 0, "table_candidates": 0,
                  "columns_by_page": [1], "body_size": 10.0,
                  "bbox_convention": "top-left origin (y grows downward)"},
    }


@check("读得进但答不出 → parse ok + case blocked")
def _c13():
    import audit
    analysis = _fake_analysis()
    contract = {"sections": "章节列表，逐条带页码", "formulas": "公式与编号"}
    filled = {
        "sections": {"count": 1, "status": "ok",
                     "items": [{"page": 1, "level": 1, "title": "1 Introduction"}]},
        "formulas": {"count": 0, "items": [], "status": "empty", "note": "未检出公式"},
    }
    meta = audit.audit(contract=contract, filled=filled, resolution=[
        {"field": "sections", "matched_producer": "sections", "score": 1.0, "matched_keywords": ["section"]},
        {"field": "formulas", "matched_producer": "equations", "score": 1.0, "matched_keywords": ["formula"]},
    ], analysis=analysis)
    assert meta["parse"]["status"] == "ok", "parse.status should be ok, got %r" % (meta["parse"],)
    assert meta["case_status"] == "blocked", "case_status should be blocked, got %r" % (meta["case_status"],)
    kinds = [m["kind"] for m in meta["missing_information"]]
    assert kinds == ["object_not_present"], "missing kinds=%r" % (kinds,)
    assert meta["document_structure"]["page_index"][0]["page"] == 1, "结构项必须带页码"
    return "parse=%s case=%s missing=%r" % (meta["parse"]["status"], meta["case_status"],
                                            [m["field"] for m in meta["missing_information"]])


@check("逐字引用核验会拒绝编造的答案")
def _c14():
    import audit
    analysis = _fake_analysis()
    real = "Bidirectional encoders are pre-trained on unlabeled text."
    good = audit.audit(contract={"summary": "摘要"},
                       filled={"summary": {"page": 1, "text": real}},
                       resolution=[{"field": "summary", "matched_producer": "summary", "score": 1.0,
                                    "matched_keywords": ["summary"]}],
                       analysis=analysis)
    fake_text = "Multimodal diffusion transformers reach 99.9% accuracy on ImageNet."
    bad = audit.audit(contract={"summary": "摘要"},
                      filled={"summary": {"page": 1, "text": fake_text}},
                      resolution=[{"field": "summary", "matched_producer": "summary", "score": 1.0,
                                   "matched_keywords": ["summary"]}],
                      analysis=analysis)
    assert good["answer_evidence"]["verified"] == 1, "真实引用应通过：%r" % (good["answer_evidence"],)
    assert bad["answer_evidence"]["verified"] == 0, "编造引用不应通过：%r" % (bad["answer_evidence"],)
    assert bad["case_status"] == "incomplete", "编造引用时 case_status 必须降级：%r" % (bad["case_status"],)
    return "verified(real)=1 verified(fake)=0"


@check("七个元字段被放到结果根上")
def _c15():
    import run_case
    contract = {"sections": "章节列表", "formulas": "公式"}
    payload = {"sections": {"count": 1, "status": "ok",
                            "items": [{"page": 1, "level": 1, "title": "1 Introduction"}]},
               "formulas": {"count": 0, "items": [], "status": "empty", "note": "未检出公式"},
               "case_status": "blocked", "parse": {"status": "ok"},
               "missing_information": [{"field": "formulas", "kind": "object_not_present",
                                        "detail": "未检出公式"}],
               "document_structure": {"source": {"parsed": True}},
               "answer_evidence": {"checked": 0, "verified": 0},
               "verification": {"checks": [], "verdict": {}},
               "output_contract_resolution": []}
    result = run_case.build_result({"case_id": "offline-001"}, "pdf-layout-parser", contract, payload)
    for key in ("parse", "case_status", "missing_information", "document_structure",
                "answer_evidence", "verification", "output_contract_resolution"):
        assert key in result, "结果根缺少 %s" % key
    assert "formulas" in (result.get("missing_fields") or []), \
        "missing_fields 必须与 missing_information 一致：%r" % (result.get("missing_fields"),)
    assert result["status"] == "partial", "blocked 只能报 partial，得到 %r" % (result["status"],)
    json.dumps(result, ensure_ascii=False)
    return "root keys ok, missing_fields=%r status=%s" % (result["missing_fields"], result["status"])


def main() -> int:
    passed, failed = 0, []
    for name, fn in CHECKS:
        try:
            detail = fn()
            passed += 1
            print("  PASS  %-40s %s" % (name, detail or ""))
        except AssertionError as exc:
            failed.append((name, str(exc)))
            print("  FAIL  %-40s %s" % (name, exc))
        except Exception as exc:  # noqa: BLE001
            failed.append((name, "%s: %s" % (type(exc).__name__, exc)))
            print("  ERROR %-40s %s: %s" % (name, type(exc).__name__, exc))

    total = len(CHECKS)
    print("")
    if failed:
        for name, why in failed:
            print("FAILED: %s -> %s" % (name, why))
        print("SELFCHECK FAIL %d/%d" % (passed, total))
        return 1
    print("SELFCHECK PASS %d/%d" % (passed, total))
    return 0


if __name__ == "__main__":
    sys.exit(main())

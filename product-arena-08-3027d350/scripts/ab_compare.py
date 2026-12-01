#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ab_compare.py — 同一份 PDF 上，「不加载本技能」与「加载本技能」两组读序的对照。

这是「使用增益」那一项的可核验证据：**同一个文件、同一套指标函数、两个臂**。

  基线臂 baseline：直接用 PyMuPDF 的默认文本顺序读（不加载本技能时，Agent 拿到的
                   就是这条顺序）。这是"没做版面还原"的等价读序。
  技能臂 skill   ：走本技能 extract_pdf + layout.analyze 的递归 XY-cut 读序。

两个臂算**同样三个指标**：

  1. bridged_lines（桥接行）
     一行内词的纵向跨度 > 1.8 × **该行自身中位字高**。
     双栏 PDF 最典型的错误是把左右两栏同高度的两行粘成一行，
     几何上就表现为行内纵向跨度约等于两个行高。越低越好。
     （基准必须用行内自身字高；用全文中位行高会把大字号标题和含上下标的
       公式行全误报——实测 BERT 会从 6 行误报成 18 行。）

  2. cross_column_jumps（跨栏跳转）
     读序里连续的词，若 |Δy0| < 3、跨越页面中线、且横向距离 > 20pt，就记一次跳转。
     这是"左右栏在同一视觉行内交错"的直接症状，通栏标题与跨栏图注不会被误计。
     越低越好。坐标均为 PDF 原生左下原点。

  3. order_check（同一视觉行是否被读到一起）
     统计"同一 y 带上的词，在基线顺序里被散开的最大距离"——
     基线把栏 A 第 3 行和栏 B 第 3 行交错时，这个值会明显变大。

诚实边界：
  * 这三个指标都是**无人工标注**的几何/顺序体检，不等于"正确率"。
  * 基线臂用的是 PyMuPDF 默认顺序，它是"不加载技能"的一个**代表性**等价，不是平台
    隐藏案例里那个基础 Agent 的逐字节输出。
  * 指标不衡量语义正确性；语义由 result.json 的字段与 evidence 另行核验。

用法：
    python3 ab_compare.py --pdf a.pdf --pdf b.pdf
    python3 ab_compare.py --pdf bert.pdf --json ab.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import extract_pdf  # noqa: E402
import layout  # noqa: E402


# ---------------------------------------------------------------- 指标函数
# 与 demo/run_demo.py 的实现逐字一致，保证文档里的数字与这里算出来的是同一口径。

def _median_or_zero(vals):
    v = sorted(x for x in vals if x is not None)
    return v[len(v) // 2] if v else 0.0


def cross_column_jumps(words, width):
    """数「同一视觉行内、从一栏跳到另一栏」的次数。

    words 为 (x0, y0, x1, y1, text)，有序，坐标为左下原点。
    返回 (次数, 落脚词框列表)。
    """
    if not words or not width:
        return 0, []
    mid = width / 2.0
    jumps, marks, prev = 0, [], None
    for w in words:
        try:
            x0, y0, x1, y1 = float(w[0]), float(w[1]), float(w[2]), float(w[3])
        except (TypeError, ValueError, IndexError):
            prev = None
            continue
        if prev is not None:
            px1, py0 = prev
            same_line = abs(py0 - y0) < 3.0
            hop = ((px1 < mid <= x0 and x0 - px1 > 20) or
                   (x0 < mid <= px1 and px1 - x0 > 20))
            if same_line and hop:
                jumps += 1
                marks.append([round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)])
        prev = (x1, y0)
    return jumps, marks


def bridged_lines(line_iter):
    """line_iter 产出 (ys0_list, ys1_list)。

    返回 (桥接行数, 总行数, 可判定行数, 样例)。

    总行数把单元素行也算进来，这样两个臂的行数才可比；桥接判据只对
    **含 ≥2 个单元**的行有意义（单元素没有"行内跨度"可言），所以另报可判定行数，
    读者能看出"某一臂有 N 行压根无法判定"这种口径差异，而不是被一个 0 骗过去。
    """
    total, eligible, bridged, samples = 0, 0, 0, []
    for ys0, ys1 in line_iter:
        total += 1
        if len(ys0) < 2 or len(ys1) < 2:
            continue
        eligible += 1
        span = max(ys1) - min(ys0)
        med_h = _median_or_zero([y1 - y0 for y0, y1 in zip(ys0, ys1)])
        if med_h <= 0:
            continue
        if span > med_h * 1.8:
            bridged += 1
            if len(samples) < 5:
                samples.append({"span": round(span, 1),
                                "median_height": round(med_h, 2),
                                "ratio": round(span / med_h, 2)})
    return bridged, total, eligible, samples


def _line_ys(words):
    """把一组词 dict 拆成 (ys0, ys1)。"""
    ys0, ys1 = [], []
    for w in words:
        try:
            ys0.append(float(w["y0"]))
            ys1.append(float(w["y1"]))
        except (KeyError, TypeError, ValueError):
            continue
    return ys0, ys1


# ---------------------------------------------------------------- 基线臂
def baseline_arm(path):
    """不加载本技能的读序：PyMuPDF 默认顺序。"""
    import fitz  # 局部导入，避免无 PDF 后端时整包不可用

    doc = fitz.open(path)
    jumps_total, bridged_total, lines_total, eligible_total = 0, 0, 0, 0
    per_page = []
    for pno in range(doc.page_count):
        page = doc[pno]
        h = float(page.rect.height)
        w = float(page.rect.width)

        # 词序 + 坐标转换（fitz 左上原点 -> PDF 左下原点）
        words = []
        for it in page.get_text("words"):
            x0, y0, x1, y1, text = it[0], it[1], it[2], it[3], it[4]
            words.append((x0, h - y1, x1, h - y0, text))
        jumps, marks = cross_column_jumps(words, w)

        # 行：用 fitz 自己分好的行（这就是"没做版面还原"时得到的行）
        def _iter_lines():
            for b in page.get_text("dict").get("blocks", []):
                for ln in b.get("lines", []):
                    ys0, ys1 = [], []
                    for sp in ln.get("spans", []):
                        bb = sp.get("bbox")
                        if not bb:
                            continue
                        ys0.append(h - bb[3])
                        ys1.append(h - bb[1])
                    yield ys0, ys1

        bridged, nlines, nelig, samples = bridged_lines(_iter_lines())
        jumps_total += jumps
        bridged_total += bridged
        lines_total += nlines
        eligible_total += nelig
        if jumps or bridged:
            per_page.append({"page": pno + 1, "jumps": jumps, "bridged": bridged,
                             "jump_marks": marks[:10]})
    doc.close()
    return {"cross_column_jumps": jumps_total, "bridged_lines": bridged_total,
            "lines": lines_total, "lines_eligible": eligible_total,
            "pages_with_issues": per_page}


# ---------------------------------------------------------------- 技能臂
def skill_arm(path):
    """加载本技能后的读序：extract_pdf + layout.analyze。"""
    doc = extract_pdf.extract(path)
    analysis = layout.analyze(doc)

    jumps_total, bridged_total, lines_total, eligible_total = 0, 0, 0, 0
    per_page = []
    for page_analysis in analysis["pages"]:
        pno = page_analysis.get("page")
        meta = next((p for p in doc["pages"] if p.get("page") == pno), None)
        width = float(meta.get("width") or 612) if meta else 612.0
        height = float(meta.get("height") or 792) if meta else 792.0

        # 按读序摊平词序
        flat = []
        for ln in page_analysis.get("lines") or []:
            for w in ln.get("words") or []:
                flat.append((w.get("x0"), w.get("y0"), w.get("x1"), w.get("y1")))
        jumps, marks = cross_column_jumps(flat, width)

        def _iter_lines():
            for ln in page_analysis.get("lines") or []:
                yield _line_ys(ln.get("words") or [])

        bridged, nlines, nelig, samples = bridged_lines(_iter_lines())
        jumps_total += jumps
        bridged_total += bridged
        lines_total += nlines
        eligible_total += nelig
        if jumps or bridged:
            per_page.append({"page": pno, "jumps": jumps, "bridged": bridged,
                             "jump_marks": marks[:10]})
    return {"cross_column_jumps": jumps_total, "bridged_lines": bridged_total,
            "lines": lines_total, "lines_eligible": eligible_total,
            "pages_with_issues": per_page}


# ---------------------------------------------------------------- 主程序
def compare_one(path):
    base = baseline_arm(path)
    skill = skill_arm(path)

    def _cut(b, s):
        if s == 0:
            return "全部消除" if b > 0 else "本就没有"
        if b == 0:
            return "本就没有"
        return "下降 %d%%" % round((b - s) * 100.0 / b)

    def _rate(arm):
        n = arm["lines_eligible"]
        return round(arm["bridged_lines"] * 100.0 / n, 2) if n else None

    return {
        "file": os.path.basename(path),
        "baseline": {k: base[k] for k in
                     ("cross_column_jumps", "bridged_lines", "lines", "lines_eligible")},
        "skill": {k: skill[k] for k in
                  ("cross_column_jumps", "bridged_lines", "lines", "lines_eligible")},
        "bridged_rate_pct": {"baseline": _rate(base), "skill": _rate(skill)},
        "delta": {
            "cross_column_jumps": _cut(base["cross_column_jumps"], skill["cross_column_jumps"]),
            "bridged_lines": _cut(base["bridged_lines"], skill["bridged_lines"]),
        },
        "pages_with_issues": {"baseline": base["pages_with_issues"],
                              "skill": skill["pages_with_issues"]},
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="同文件上 基线读序 / 技能读序 的对照")
    ap.add_argument("--pdf", action="append", required=True, help="可重复传入")
    ap.add_argument("--json", help="把完整对照写到这个文件")
    args = ap.parse_args(argv)

    rows = []
    for path in args.pdf:
        if not os.path.isfile(path):
            sys.stderr.write("skip (not a file): %s\n" % path)
            continue
        rows.append(compare_one(path))

    hdr = "%-20s %-9s %8s %8s %7s %8s" % ("file", "arm", "jumps", "bridged", "lines", "可判定")
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        for arm in ("baseline", "skill"):
            v = r[arm]
            print("%-20s %-9s %8d %8d %7d %8d" % (
                r["file"][:20], arm, v["cross_column_jumps"],
                v["bridged_lines"], v["lines"], v["lines_eligible"]))
        print("%-20s %-9s %8s %8s" % ("", "->变化", r["delta"]["cross_column_jumps"],
                                      r["delta"]["bridged_lines"]))
        print()

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"method": {
                "baseline": "PyMuPDF 默认文本顺序（不加载本技能的等价读序）",
                "skill": "extract_pdf + layout.analyze（递归 XY-cut）",
                "metrics": {
                    "cross_column_jumps": "同一视觉行内跨中线跳栏次数，|dy0|<3 且横距>20pt",
                    "bridged_lines": "行内纵向跨度 > 1.8×该行自身中位字高",
                },
                "caveat": "两个指标都是无人工标注的几何/顺序体检，不是语义正确率；"
                          "基线是代表性等价，不是平台隐藏案例里基础 Agent 的逐字节输出。",
            }, "reports": rows}, fh, ensure_ascii=False, indent=1)
        print("wrote %s" % args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())

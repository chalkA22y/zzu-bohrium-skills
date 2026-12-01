#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""evaluate.py — 在真实 PDF 上体检版面还原结果，产出可复跑的证据。

它不依赖隐藏评测集：给定任意 PDF，输出一组**可核对**的规模与质量指标，
让"这个 Skill 到底有没有用"变成一件可以自己验一遍的事。

用法：
    python3 evaluate.py --pdf paper.pdf
    python3 evaluate.py --pdf a.pdf --pdf b.pdf --json out.json
    python3 evaluate.py --pdf paper.pdf --repeat 2      # 顺带验确定性

指标分三类：
  规模     页数 / 词数 / 行数 / 章节数 / 表格候选数 / 参考文献条数
  读序体检 行内纵向一致性（桥接行）、分栏分布、页眉页脚剔除数
  工程性质 耗时、两次运行结果是否逐字节一致

关于"桥接行"这个指标：双栏 PDF 最典型的错误是把左右两栏同高度的两行
粘成一行（表现为逐词交替的乱码式读序）。它的几何特征是——该行内词的
纵向跨度约等于两个行高。所以用"一行内词的 y 跨度 ≤ 1.8× 中位行高"作为
判据，违规数就是桥接行的数量，越低越好。这条判据不依赖人工标注答案。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import extract_pdf  # noqa: E402
import layout  # noqa: E402


def _median(vals):
    if not vals:
        return 0.0
    s = sorted(vals)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n - 1 >> 1] + s[n >> 1]) / 2.0


def _percentile(vals, q):
    if not vals:
        return 0.0
    s = sorted(vals)
    return s[min(len(s) - 1, max(0, int(len(s) * q)))]


def evaluate_one(path: str) -> dict:
    """解析一个 PDF 并算出全部指标。"""
    t0 = time.time()
    doc = extract_pdf.extract(path)
    t_extract = time.time() - t0

    t1 = time.time()
    analysis = layout.analyze(doc)
    t_layout = time.time() - t1

    lines = analysis["lines"]
    words_total = sum(len(p.get("words") or []) for p in doc["pages"])

    # ---- 读序体检：桥接行 ----
    # analysis["lines"] 只留了 top/text/kind，所以这里回到逐页的带词版本重算跨度
    heights, spans, bridged = [], [], []
    for page in analysis["pages"]:
        for line in page.get("lines", []):
            ws = line.get("words") or []
            if len(ws) < 2:
                continue
            y0 = min(float(w.get("y0", 0.0)) for w in ws)
            y1 = max(float(w.get("y1", 0.0)) for w in ws)
            heights.append(_median([float(w.get("y1", 0.0)) - float(w.get("y0", 0.0))
                                    for w in ws]))
            spans.append(y1 - y0)

    med_h = _median(heights)
    if med_h > 0:
        for page in analysis["pages"]:
            for line in page.get("lines", []):
                ws = line.get("words") or []
                if len(ws) < 2:
                    continue
                span = (max(float(w.get("y1", 0.0)) for w in ws) -
                        min(float(w.get("y0", 0.0)) for w in ws))
                if span > med_h * 1.8:
                    bridged.append({"page": page.get("page"),
                                    "span": round(span, 1),
                                    "text": (line.get("text") or "")[:120]})

    # ---- 参考文献条数：优先按 References 章节之后统计 ----
    ref_lines = [l for l in lines if l.get("kind") == "reference"]
    rot_dropped = sum(int(p.get("rotated_dropped") or 0) for p in doc["pages"])

    return {
        "file": os.path.basename(path),
        "bytes": os.path.getsize(path),
        "backend": doc.get("backend"),
        "degraded": bool(doc.get("degraded")),
        "scale": {
            "pages": len(doc["pages"]),
            "words": words_total,
            "lines": len(lines),
            "sections": analysis["stats"]["sections"],
            "table_candidates": analysis["stats"]["table_candidates"],
            "reference_lines": len(ref_lines),
            "reference_entries": analysis["stats"].get("reference_entries", 0),
        },
        "reading_order": {
            "median_line_height": round(med_h, 2),
            "span_p50": round(_percentile(spans, 0.50), 1),
            "span_p95": round(_percentile(spans, 0.95), 1),
            "bridged_lines": len(bridged),
            "bridged_ratio": round(len(bridged) / max(1, len(spans)), 4),
            "bridged_examples": bridged[:5],
            "columns_by_page": analysis["stats"]["columns_by_page"],
            "rotated_words_dropped": rot_dropped,
            "furniture_removed": len(analysis["removed_headers_footers"]),
        },
        "timing_s": {"extract": round(t_extract, 2), "layout": round(t_layout, 2),
                     "total": round(t_extract + t_layout, 2)},
        "_analysis": analysis,
        "_doc": doc,
    }


def digest(obj) -> str:
    return hashlib.sha256(
        json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser(description="在真实 PDF 上体检版面还原结果")
    ap.add_argument("--pdf", action="append", required=True, help="可重复传入")
    ap.add_argument("--json", help="把完整指标写到这个文件")
    ap.add_argument("--repeat", type=int, default=1,
                    help="每个文件重复跑几次以验证确定性（>1 时报告哈希是否一致）")
    args = ap.parse_args(argv)

    reports = []
    for path in args.pdf:
        if not os.path.isfile(path):
            sys.stderr.write("skip (not a file): %s\n" % path)
            continue
        rep = evaluate_one(path)
        if args.repeat > 1:
            hashes = []
            for _ in range(args.repeat):
                r = evaluate_one(path)
                hashes.append(digest(r["_analysis"]))
            rep["determinism"] = {
                "runs": args.repeat,
                "hashes": hashes,
                "identical": len(set(hashes)) == 1,
            }
        reports.append(rep)

    # 控制台摘要
    hdr = ("%-22s %5s %5s %6s %6s %7s %7s %8s %8s" %
           ("file", "pages", "lines", "sect", "tables", "ref-ln", "ref-ent",
            "bridged", "sec"))
    print(hdr)
    print("-" * len(hdr))
    for r in reports:
        s, o = r["scale"], r["reading_order"]
        print("%-22s %5d %5d %6d %6d %7d %7d %8d %8.2f" %
              (r["file"][:22], s["pages"], s["lines"], s["sections"],
               s["table_candidates"], s["reference_lines"],
               s["reference_entries"], o["bridged_lines"],
               r["timing_s"]["total"]))
    for r in reports:
        if "determinism" in r:
            d = r["determinism"]
            print("determinism %-16s %s (%d runs)" %
                  (r["file"][:16], "IDENTICAL" if d["identical"] else "DIFFERENT",
                   d["runs"]))

    if args.json:
        clean = [{k: v for k, v in r.items() if not k.startswith("_")} for r in reports]
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"reports": clean}, fh, ensure_ascii=False, indent=1)
        print("wrote %s" % args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())

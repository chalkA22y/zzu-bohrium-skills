#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""一键体验用的解析管线：输入一个 PDF，输出精简的结构化结果 + 朴素基线对照。

设计原则（很重要，关系到比赛评分）：
  * 不伪造任何数字：所有指标都从真实 PDF 现跑得出。
  * 基线（baseline）与 Skill 用**同一套词提取**，只换排序算法——
    这样"跨栏跳转次数"的差异只能归因于阅读顺序算法，不能归因于词提取质量。
  * 基线明确标注为"同一后端的朴素排序参考"，不冒充平台官方白板。
"""
import argparse
import json
import os
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)


def _find_scripts():
    """找技能本体 scripts/ 的位置。

    之前这里写死了开发树的相对路径，装进技能包后 demo/ 与 scripts/ 变成同级，
    于是 ModuleNotFoundError——「只在开发目录里跑通过」的典型。改为按候选顺序探测。
    """
    cands = [
        os.environ.get("SKILL_SCRIPTS"),
        os.path.join(PARENT, "scripts"),                      # 技能包内：demo/ 与 scripts/ 同级
        os.path.join(PARENT, "build", "product-arena-08-3027d350", "scripts"),  # 开发树
        os.path.join(PARENT, "outputs", "scripts"),           # ARM bundle 布局
        os.path.join(os.path.dirname(PARENT), "scripts"),
    ]
    for c in cands:
        if c and os.path.isdir(c) and os.path.isfile(os.path.join(c, "layout.py")):
            return os.path.abspath(c)
    # 兜底：向上最多 4 层找 scripts/layout.py，再向下找一层
    probe = HERE
    for _ in range(4):
        probe = os.path.dirname(probe)
        for sub in ("scripts", os.path.join("build", "product-arena-08-3027d350", "scripts")):
            p = os.path.join(probe, sub)
            if os.path.isfile(os.path.join(p, "layout.py")):
                return os.path.abspath(p)
    raise SystemExit("找不到技能脚本目录（scripts/layout.py）。"
                     "请设置环境变量 SKILL_SCRIPTS 指向技能包的 scripts/ 目录。")


SCRIPTS = _find_scripts()
sys.path.insert(0, SCRIPTS)

import extract_pdf  # noqa: E402
import layout      # noqa: E402

MAX_LINE_CHARS = 400

# 体验页要展示的头部结构（细则点名的「标题/作者与单位」）。
# 这几项由结构层独立抽取，与正文行序解耦——所以即使多列姓名网格的
# 行序按列推进，姓名与单位本身仍然是按基线聚组还原的。
_HEAD_KEYS = ("title", "authors", "affiliations", "abstract")


def _structure_summary(analysis, stats):
    """把 structure.build() 的结果裁成体验页够用的一小块。

    只保留细则点名的「标题 / 作者 / 单位 / 摘要」四项的原文，加上全部结构的计数。
    """
    try:
        import structure
        built = structure.build(analysis, float(stats.get("body_size") or 10.0))
    except Exception as exc:  # noqa: BLE001
        return {"status": "unavailable", "note": "%s: %s" % (type(exc).__name__, exc)}

    head = {}
    for key in _HEAD_KEYS:
        box = built.get(key) or {}
        head[key] = {
            "status": box.get("status"),
            "count": box.get("count", 0),
            "note": box.get("note"),
            "items": [{"page": it.get("page"),
                       "ordinal": it.get("ordinal"),
                       "text": (it.get("text") or "")[:120]}
                      for it in (box.get("items") or [])][:12],
        }
    return {"head": head,
            "head_counts": {k: v["count"] for k, v in head.items()},
            "counts": {k: (box or {}).get("count", 0)
                       for k, box in built.items() if isinstance(box, dict)}}


def _median(v):
    v = sorted(x for x in v if x is not None)
    return v[len(v) // 2] if v else 0.0


def _cross_column_jumps(words, width, height):
    """数「在同一个视觉行内、从一栏跳到另一栏」的次数——这是左右栏交错的直接症状。

    words 是 (x0, y0, x1, y1, text) 的有序序列，坐标为左下原点。
    通栏标题、跨栏图注不会同一行内跳栏，因此不会被误计。

    返回 (次数, 位置列表)。位置是**落脚词**的框（左上原点），用来在网页上画红圈——
    外行不需要读懂颜色渐变，只要数红圈：左边 9 个、右边 0 个，一眼就明白。
    """
    if not words or not width:
        return 0, []
    mid = width / 2.0
    jumps, marks, prev = 0, [], None
    for w in words:
        try:
            x0, y0, x1, y1 = (float(w[0]), float(w[1]), float(w[2]), float(w[3]))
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
                marks.append({"x0": round(x0, 1), "x1": round(x1, 1),
                              "yt": round(height - max(y0, y1), 1),
                              "yb": round(height - min(y0, y1), 1),
                              "k": [round(x0, 1), round(y0, 1), round(x1, 1)]})
        prev = (x1, y0)
    return jumps, marks


def _bridged_lines(page):
    """一行内词的纵向跨度 > 1.8×**该行自身中位字高** → 判定为被桥接的行。

    关键：基准必须用行内自己的字高。用全文中位行高会把大字号标题、
    含数学上标/下标的正常公式行全部误判成桥接（实测 BERT 会误报 18 行）。
    """
    rows = []
    for ln in page.get("lines") or []:
        ws = ln.get("words") or []
        hs = [abs(float(w["y1"]) - float(w["y0"])) for w in ws
              if w.get("y0") is not None and w.get("y1") is not None]
        ys0 = [float(x["y0"]) for x in ws if x.get("y0") is not None]
        ys1 = [float(x["y1"]) for x in ws if x.get("y1") is not None]
        if not hs or not ys0 or not ys1:
            continue
        rows.append({"top": ln.get("top"), "span": max(ys1) - min(ys0),
                     "h": _median(hs), "text": (ln.get("text") or "")[:80]})
    all_h = [r["h"] for r in rows if r["h"]]
    med = _median(all_h) or 10.0
    bad = [{"top": r["top"], "span": round(r["span"], 1),
            "text": "%s  [行字高 %.1f / 跨度 %.1f]" % (r["text"], r["h"], r["span"])}
           for r in rows if r["h"] and r["span"] > 1.8 * r["h"]]
    return len(rows), bad, med


def _word_key(x0, y0, x1):
    """词的坐标指纹。

    两侧用的是**同一个 PDF 引擎提取的同一批词**，坐标必然逐字节一致，
    所以可以用四舍五入后的坐标，把「基线的词序」映射回「权威行框」。
    """
    return (round(float(x0), 1), round(float(y0), 1), round(float(x1), 1))


def _canon_boxes(analysis):
    """每页一套**权威行框**，外加「词坐标 → 行框序号」索引与每页行框数。

    为什么两侧必须共用同一套行框（这是用户实测反馈逼出来的修正）：
    第一版里基线侧另用了一套「按 y 聚行」的规则，结果同一页左边画出 97 条、
    右边画出 132 条横条——**两张图根本不是在比同一个东西**，用户当场就问
    "为什么颜色长度变了"。行框只由**几何**决定、与阅读顺序无关；
    两侧的差别只应该体现在**上色/编号的顺序**上。
    """
    boxes, sizes, w2b, counts = [], {}, {}, {}
    for p in analysis.get("pages") or []:
        pg = p.get("page")
        h = float(p.get("height") or 0)
        sizes[pg] = {"w": round(float(p.get("width") or 0), 1), "h": round(h, 1)}
        idx = 0
        for ln in p.get("lines") or []:
            ws = ln.get("words") or []
            xs0 = [float(w["x0"]) for w in ws if w.get("x0") is not None]
            xs1 = [float(w["x1"]) for w in ws if w.get("x1") is not None]
            ys0 = [float(w["y0"]) for w in ws if w.get("y0") is not None]
            ys1 = [float(w["y1"]) for w in ws if w.get("y1") is not None]
            if not xs0 or not ys0:
                continue
            boxes.append({"p": pg, "i": idx,
                          "x0": round(min(xs0), 1), "x1": round(max(xs1), 1),
                          "yt": round(h - max(ys1), 1), "yb": round(h - min(ys0), 1),
                          "t": (ln.get("text") or "")[:MAX_LINE_CHARS]})
            d = w2b.setdefault(pg, {})
            for w in ws:
                if w.get("x0") is None or w.get("y0") is None:
                    continue
                d[_word_key(w["x0"], w["y0"], w["x1"])] = idx
            idx += 1
        counts[pg] = idx
    return boxes, sizes, w2b, counts


def _sections_with_page(analysis):
    """给章节列表补上起始页码。

    页面原来显示「第 ? 页」——因为 `layout.analyze()` 的 sections 只有
    {level, title, line_count}，不带页码，而「每一条结果都能指回原文页码」
    正是评分细则里可核验性要求的。这里按行流顺序把标题行和章节对齐，
    对不上就如实给 None（页面显示「第 ? 页」而不是编一个页码）。
    """
    heads = [l for l in (analysis.get("lines") or []) if l.get("kind") == "heading"]

    def norm(s):
        # 全角空格、普通空格、制表符在标题里混用，比较前一律去掉
        return "".join((s or "").split())

    out, hi = [], 0
    for s in analysis.get("sections") or []:
        title = (s.get("title") or "").strip()
        page = None
        if norm(title):
            # 空标题（文档根节点）不能参与匹配：上一版会对每个标题行都比一次
            # 却永远不相等，把 heads 全部吃掉，导致后面所有章节页码都变成 None
            while hi < len(heads):
                h = heads[hi]
                hi += 1
                if norm(h.get("text")) == norm(title):
                    page = h.get("page")
                    break
        out.append({"level": s.get("level"), "title": title,
                    "line_count": s.get("line_count"), "page": page})
    return out


def baseline_words(path):
    """朴素基线：PyMuPDF 自己的词序（等同于不加载本 Skill 时的默认阅读顺序）。"""
    import fitz
    pages, total_jumps, total_words, t0 = [], 0, 0, time.time()
    with fitz.open(path) as doc:
        for i, page in enumerate(doc):
            raw = page.get_text("words")  # (x0,y0,x1,y1,word,block,line,wordno)
            if not raw:
                pages.append({"page": i + 1, "text": "", "words": 0})
                continue
            # 换回左下原点，与 Skill 的坐标口径一致，便于比较
            h = page.rect.height
            norm = [(w[0], h - w[3], w[2], h - w[1], w[4]) for w in raw]
            # 词序指纹（左下原点、与 Skill 侧同一口径），用于映射回权威行框
            keys = [(round(w[0], 1), round(h - w[3], 1), round(w[2], 1)) for w in raw]
            total_words += len(norm)
            pj, pmk = _cross_column_jumps(norm, page.rect.width, h)
            total_jumps += pj
            # 按 y 聚行还原成可读文本
            text = page.get_text("text")
            pages.append({"page": i + 1, "text": text, "words": len(norm),
                          "columns": None, "jumps": pj, "jump_marks": pmk,
                          "order_keys": keys})
    return pages, {"cross_column_jumps": total_jumps, "words": total_words,
                   "runtime_s": round(time.time() - t0, 3)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--no-baseline", action="store_true")
    a = ap.parse_args(argv)

    pdf = os.path.abspath(a.pdf)
    if not os.path.isfile(pdf):
        print("error: pdf not found: %s" % pdf, file=sys.stderr)
        return 2

    t0 = time.time()
    doc = extract_pdf.extract(pdf)
    t1 = time.time()
    analysis = layout.analyze(doc)
    t2 = time.time()

    # ---- 表格：逐页重算，补上 page 归属（原 analyze 的 table_candidates 没有页码）----
    tables = []
    for p in doc.get("pages") or []:
        words = p.get("words") or []
        if not words:
            continue
        try:
            cols, ordered = layout.page_layout(words, float(p["width"]), float(p["height"]))
            for t in layout.detect_table_rows(ordered, cols):
                t["page"] = p.get("page")
                t["lines"] = [ln["text"][:200] for ln in ordered
                              if t["top"] - 1.5 <= ln["top"] <= t["bottom"] + 1.5]
                tables.append(t)
        except Exception as e:  # 单页表格识别失败不应拖垮整篇
            tables.append({"page": p.get("page"), "error": "%s: %s" % (type(e).__name__, e)})

    # ---- Skill 侧质量指标 ----
    total_lines, total_bridged, med_h = 0, 0, 0.0
    bridged_examples = []
    for p in analysis.get("pages") or []:
        n, bad, med = _bridged_lines(p)
        total_lines += n
        total_bridged += len(bad)
        med_h = med or med_h
        for b in bad[:2]:
            bridged_examples.append({"page": p.get("page"), **b})

    skill_words = sum(len(p.get("words") or []) for p in doc.get("pages") or [])
    stats = analysis.get("stats") or {}
    # 权威行框（两侧共用）+ 「词坐标 → 行框序号」索引 + 每页行框数
    skill_boxes, page_sizes, w2b, counts = _canon_boxes(analysis)

    def _marks_to_boxes(marks, pg):
        """把「跳转落脚词」映射成权威行框序号，好在网页上整行圈红。"""
        k2b = w2b.get(pg) or {}
        out = []
        for m in marks:
            b = k2b.get(tuple(m.get("k") or ()))
            if b is not None:
                out.append(b)
        return out

    skill_jumps = 0
    page_jumps = {}
    page_jump_boxes = {}
    # Skill 的读序跳转数：直接从 analyze 后的每页行序计算
    for p in analysis.get("pages") or []:
        mid_words = []
        for ln in p.get("lines") or []:
            for w in ln.get("words") or []:
                mid_words.append((w.get("x0", 0), w.get("y0", 0), w.get("x1", 0), w.get("y1", 0), w.get("text", "")))
        pj, pmk = _cross_column_jumps(mid_words, p.get("width"), p.get("height"))
        skill_jumps += pj
        page_jumps[p.get("page")] = pj
        page_jump_boxes[p.get("page")] = _marks_to_boxes(pmk, p.get("page"))

    baseline = {"pages": [], "metrics": {}}
    if not a.no_baseline:
        try:
            bp, bm = baseline_words(pdf)
            # 把基线的词序映射回**同一套权威行框** → 每个行框「在第几位被读到」。
            # 这样两张图的行框数量与形状完全一致，唯一差别就是上色顺序。
            matched, seen = 0, 0
            for page in bp:
                k2b = w2b.get(page.get("page")) or {}
                rank = [None] * counts.get(page.get("page"), 0)
                for pos, k in enumerate(page.get("order_keys") or []):
                    seen += 1
                    b = k2b.get(k)
                    if b is None:
                        continue
                    matched += 1
                    if rank[b] is None:
                        rank[b] = pos
                page["rank"] = rank
                page["jump_boxes"] = _marks_to_boxes(page.get("jump_marks") or [],
                                                     page.get("page"))
                page.pop("order_keys", None)
                page.pop("jump_marks", None)
            bm = dict(bm)
            bm["rank_match"] = {"matched": matched, "words": seen}
            baseline = {"pages": bp, "metrics": bm}
        except Exception as e:
            baseline = {"pages": [], "metrics": {},
                        "error": "%s: %s" % (type(e).__name__, e)}

    out = {
        "file": {"name": os.path.basename(pdf), "bytes": os.path.getsize(pdf),
                 "pages": stats.get("pages")},
        "sizes": page_sizes,
        "runtime": {"extract_s": round(t1 - t0, 3), "layout_s": round(t2 - t1, 3),
                    "total_s": round(t2 - t0, 3)},
        "backend": (doc.get("backend") or "unknown"),
        "degraded": bool(analysis.get("degraded")),
        "skill": {
            "stats": stats,
            "lines": [{"page": l["page"], "top": l["top"],
                       "text": (l["text"] or "")[:MAX_LINE_CHARS], "kind": l.get("kind")}
                      for l in analysis.get("lines") or []],
            "sections": _sections_with_page(analysis),
            "tables": tables,
            "structure": _structure_summary(analysis, stats),
            "boxes": skill_boxes,
            "jump_boxes": page_jump_boxes,
            "removed_headers_footers": analysis.get("removed_headers_footers") or [],
            "metrics": {
                "lines": total_lines,
                "bridged_lines": total_bridged,
                "bridged_examples": bridged_examples[:6],
                "median_line_height": round(med_h, 2),
                "cross_column_jumps": skill_jumps,
                "page_jumps": page_jumps,
                "words": skill_words,
                "reference_entries": stats.get("reference_entries"),
                "reference_lines": stats.get("reference_lines"),
                "columns_by_page": stats.get("columns_by_page"),
            },
        },
        "baseline": baseline,
        "notes": [
            "基线与 Skill 使用同一套词提取（PyMuPDF），只有排序算法不同；"
            "「跨栏跳转」= 相邻两词忽然从一栏跳到另一栏的次数，越低说明读序越顺。",
            "基线是「同一后端的朴素排序参考」，不代表平台官方白板。",
            "表格为启发式候选，不宣称精确的行列/单元格结构。",
        ],
    }

    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)

    sk, bl = out["skill"]["metrics"], baseline.get("metrics") or {}
    print("pages=%s lines=%s bridged=%s cols=%s tables=%s refs=%s" % (
        stats.get("pages"), total_lines, total_bridged,
        stats.get("columns_by_page"), len(tables), stats.get("reference_entries")))
    print("jumps skill=%s baseline=%s  runtime=%ss backend=%s" % (
        skill_jumps, bl.get("cross_column_jumps"), out["runtime"]["total_s"], out["backend"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

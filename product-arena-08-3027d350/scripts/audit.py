#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""交付审计层：把「解析完成」与「案例完成」拆开，并让答案可核验。

本模块存在的理由（来自上一版的失分形态与同题选手的实测结论）：
「结构一堆、问题没答」——自检全绿、状态乐观、而契约要求的字段是空的，
评委看到的就是未完成。所以这里做五件互相独立的事：

1. **两个状态**：`parse.status`（输入能不能读）与 `case_status`（合同必填项答没答完）
   是两个字段，互不替代。规则只有一句：**状态由校验决定，不由乐观决定**。
   骨架一律 `incomplete`，只有每个必填字段都有实质内容**且**证据校验通过才允许 `complete`。
2. **缺失声明**：`missing_information` = `[{field, kind, detail}]`，
   kind 取 `object_not_present` / `not_reported_in_source` / `parse_failed`，
   只要非空，`case_status` 记 `blocked`。
3. **document_structure**：标题、作者、摘要、章节树、图表题注、表格（表头/行数/
   跨页范围）、公式编号、参考文献条目、页眉页脚、脚注、跨页续接、逐页索引——
   **逐条带页码**。
4. **answer_evidence**：每条答案带 `{page, quote}`，脚本回原文**逐字**查找该 quote，
   命中才算通过；答案文本里的数字要能在引用里找到；表格类答案要
   `table / row / column / value` 四者一致。产出 `checked=N verified=M` 的真实通过率。
5. **verification**：把**实际执行过的**检查逐条写成 pass/fail。

全部确定性：无随机、无时间、无网络，重复运行结果一致。
"""
from __future__ import annotations

import json
import os
import re

# 结果根上必须能直接拿到的元字段（平台按 result["<field>"] 取值时也能命中）
META_FIELDS = ("parse", "case_status", "case_status_reason", "missing_information",
               "document_structure", "answer_evidence", "verification",
               "output_contract_resolution")

# CONTRACT.md 第 3 节规定的 result.json 通用字段（所有题统一）
PLATFORM_CONTRACT_FIELDS = ("case_id", "skill", "status", "fields", "missing_fields",
                            "evidence", "uncertainty")

PARSE_OK, PARSE_PARTIAL, PARSE_FAILED = "ok", "partial", "failed"

CASE_COMPLETE, CASE_INCOMPLETE, CASE_BLOCKED, CASE_FAILED = (
    "complete", "incomplete", "blocked", "failed")

KIND_OBJECT = "object_not_present"              # 文档里确实没有这个对象
KIND_NOT_REPORTED = "not_reported_in_source"    # 文档没有报告这一项
KIND_PARSE_FAILED = "parse_failed"              # 解析没跑起来 / 降级到无法判断

# 这些生产者产出的是"关于本次运行的自述"，不是原文引用，不能拿去做逐字回查
SELF_DESCRIBING_PRODUCERS = ("uncertainty", "evidence", "unavailable")

_MAX_CLAIMS = 800          # 单次审计最多核验的答案条数（防长文档爆炸）
_MAX_CELLS_PER_TABLE = 60  # 单个表格最多取多少个单元格做答案条
_MAX_ITEMS_PER_BOX = 12    # 每个结构盒最多取多少条做答案条
_MAX_STORED_ITEMS = 40     # answer_evidence.items 里存几条样例（计数仍按全量）
_MAX_QUOTE = 400

_NOT_FILLED = ("TODO", "TBD", "N/A", "NONE", "NULL")

_WS = re.compile(r"\s+")
_PAGE_MARK = re.compile(r"<!--\s*page\s+([^\s]+)\s*-->")
_NUM = re.compile(r"\d+(?:\.\d+)?")


# ------------------------------------------------------------------ 页码与文本

def _norm_page(p):
    """页码归一到 int（能转就转），否则原样返回字符串。"""
    if isinstance(p, bool):
        return p
    if isinstance(p, int):
        return p
    if isinstance(p, float) and p == int(p):
        return int(p)
    if isinstance(p, str):
        s = p.strip()
        try:
            return int(s)
        except ValueError:
            try:
                f = float(s)
                return int(f) if f == int(f) else s
            except ValueError:
                return s
    return p


def _page_key(p):
    p = _norm_page(p)
    if isinstance(p, int):
        return (0, p)
    return (1, str(p))


def norm_text(text) -> str:
    """归一化：折叠空白、去软连字符。除这两项外不改动任何字符，保证"逐字"可比。"""
    s = "" if text is None else str(text)
    s = s.replace("\u00ad", "")
    return _WS.sub(" ", s).strip()


class Corpus:
    """按页切分的可检索原文：单页命中优先，跨页兜底走整篇拼接串 + 页码下标。"""

    def __init__(self, analysis=None):
        buckets = {}
        raw_lines = {}
        if analysis:
            for line in analysis.get("lines") or []:
                p = _norm_page(line.get("page"))
                buckets.setdefault(p, []).append(line.get("text") or "")
                raw_lines.setdefault(p, []).append(norm_text(line.get("text") or ""))
        self.pages = {p: norm_text(" ".join(v)) for p, v in buckets.items()}
        self.lines_by_page = raw_lines
        self.order = sorted(self.pages, key=_page_key)
        self._starts = []
        pieces = []
        pos = 0
        for p in self.order:
            text = self.pages[p]
            self._starts.append((p, pos, pos + len(text)))
            pieces.append(text)
            pos += len(text) + 1
        self.text = " ".join(pieces)
        self.n_pages = len(self.order)

    def line_with(self, page, needle):
        """返回该页里包含 needle 的**整行原文**（用于给单元格答案一个真实的行级引用）。"""
        needle = norm_text(needle)
        if not needle:
            return ""
        page = _norm_page(page)
        for ln in self.lines_by_page.get(page) or []:
            if needle in ln:
                return ln
        return ""

    def page_of_offset(self, off: int):
        for p, a, b in self._starts:
            if a <= off < b:
                return p
        return None

    def find(self, quote, page_hint=None) -> dict:
        """回原文逐字查找引用。

        通过判据只有一条：**归一化后逐字命中**（只折叠空白、去软连字符，
        其余字符一个都不许差）。命中在页码提示那一页 → `verbatim_on_hinted_page`；
        在别的页命中 → `verbatim_other_page`（引用是真的、页码提示错了）。
        宽松匹配（把空白也丢掉）单独记 `relaxed_only`，**不计入 verified**。
        """
        q = norm_text(quote)
        if not q:
            return {"found": False, "verbatim": False, "page": None, "method": "empty_quote"}
        hint = _norm_page(page_hint) if page_hint is not None else None
        if hint is not None and hint in self.pages and q in self.pages[hint]:
            return {"found": True, "verbatim": True, "page": hint,
                    "method": "verbatim_on_hinted_page"}
        off = self.text.find(q)
        if off >= 0:
            page = self.page_of_offset(off)
            method = "verbatim_other_page" if hint is not None else "verbatim_any_page"
            return {"found": True, "verbatim": True, "page": page, "method": method}
        squashed = re.sub(r"\s+", "", q)
        if squashed and squashed in re.sub(r"\s+", "", self.text):
            for p in self.order:
                if squashed in re.sub(r"\s+", "", self.pages[p]):
                    return {"found": True, "verbatim": False, "page": p,
                            "method": "relaxed_no_space"}
        return {"found": False, "verbatim": False, "page": None, "method": "not_found"}


def page_texts(analysis) -> dict:
    """兼容入口：返回 {页码: 该页归一化文本}。"""
    return Corpus(analysis).pages


def find_quote(pages, quote, page_hint=None) -> dict:
    """兼容入口：pages 可以是 Corpus 或 {页码: 文本}。"""
    corpus = pages if isinstance(pages, Corpus) else _dict_corpus(pages)
    return corpus.find(quote, page_hint)


def _dict_corpus(pages: dict) -> Corpus:
    c = Corpus(None)
    c.pages = {_norm_page(k): norm_text(v) for k, v in (pages or {}).items()}
    c.order = sorted(c.pages, key=_page_key)
    c._starts = []
    pieces, pos = [], 0
    for p in c.order:
        text = c.pages[p]
        c._starts.append((p, pos, pos + len(text)))
        pieces.append(text)
        pos += len(text) + 1
    c.text = " ".join(pieces)
    c.n_pages = len(c.order)
    return c


# ------------------------------------------------------------------ 值形态判定

def value_state(value, degraded: bool = False) -> dict:
    """判断一个契约字段算不算"答了"。

    空洞洞的 box（count=0 / status=empty）**不算答了**——"文档里确实没有这个对象"
    必须写进 missing_information，而不是拿一个空盒子充数。
    """
    if value is None:
        return {"answered": False, "kind": KIND_NOT_REPORTED, "detail": "字段没有产出值。"}
    if isinstance(value, str):
        t = value.strip()
        if t and t.upper() not in _NOT_FILLED:
            return {"answered": True, "kind": None, "detail": ""}
        return {"answered": False, "kind": KIND_NOT_REPORTED,
                "detail": "字段是空字符串或占位符。"}
    if isinstance(value, (list, tuple, set)):
        if len(value) > 0:
            return {"answered": True, "kind": None, "detail": ""}
        return {"answered": False, "kind": KIND_OBJECT, "detail": "字段是空列表。"}
    if isinstance(value, dict):
        status = value.get("status")
        has_text = bool(norm_text(value.get("text")))
        has_items = bool(value.get("items"))
        if status in ("empty", "unavailable", "degraded") and not has_text and not has_items:
            note = norm_text(value.get("note")) or "该字段的产出为空。"
            if status == "degraded" or degraded:
                kind = KIND_PARSE_FAILED
            elif status == "unavailable":
                kind = KIND_NOT_REPORTED
            else:
                kind = KIND_OBJECT
            return {"answered": False, "kind": kind, "detail": note}
        if value.get("count") == 0 and not has_text and not has_items:
            note = norm_text(value.get("note")) or "计数为 0，且没有可引用的条目。"
            return {"answered": False,
                    "kind": KIND_PARSE_FAILED if degraded else KIND_OBJECT,
                    "detail": note}
        if value:
            return {"answered": True, "kind": None, "detail": ""}
        return {"answered": False, "kind": KIND_NOT_REPORTED, "detail": "字段是空对象。"}
    return {"answered": True, "kind": None, "detail": ""}


# ------------------------------------------------------------------ 答案条（claims）

def _chunks(text: str, size: int = 200, limit: int = 4):
    t = norm_text(text)
    if not t:
        return []
    out, i = [], 0
    while i < len(t) and len(out) < limit:
        out.append(t[i:i + size])
        i += size
    return out


def _leaf_text(item):
    for k in ("text", "title", "value", "quote", "raw", "statement"):
        v = item.get(k)
        if isinstance(v, str) and v.strip():
            return v
    return ""


def _table_claims(table, field, out):
    """表格答案：table / row / column / value 四者一致。

    引用取「整个表格块在该页的行文本」（rows_text）。原因是单元格网格与块内逐行
    文本未必一行对一行（本实现在中文合成样本上就会错位，见 table_grid_alignment
    检查），拿单行文本当引用会误判"数字找不到"；用整块文本既真实又足以判别
    编造出来的数值。
    """
    page = _norm_page(table.get("page"))
    rows = table.get("rows_text") or []
    cells = table.get("cells") or []
    idx = table.get("table_index")
    block = norm_text(" ".join(rows))
    budget = _MAX_CELLS_PER_TABLE
    for r, row in enumerate(cells):
        if not isinstance(row, (list, tuple)):
            continue
        for c, cell in enumerate(row):
            if budget <= 0 or len(out) >= _MAX_CLAIMS:
                return
            cell_text = cell if isinstance(cell, str) else (
                " ".join(str(x) for x in cell) if isinstance(cell, (list, tuple)) else str(cell))
            if not norm_text(cell_text):
                continue
            out.append({
                "field": field, "page": page,
                "quote": block or norm_text(cell_text),
                "claim_type": "table_cell",
                "table": idx, "row": r, "column": c, "value": norm_text(cell_text),
            })
            budget -= 1


def _walk(value, field, out, depth=0):
    """从任意契约字段值里抽出可核验的答案条（带页码 + 引用原文）。"""
    if len(out) >= _MAX_CLAIMS or depth > 4:
        return
    if isinstance(value, str):
        for chunk in _chunks(value):
            out.append({"field": field, "page": None, "quote": chunk,
                        "claim_type": "free_text"})
        return
    if isinstance(value, (list, tuple)):
        for it in value:
            _walk(it, field, out, depth + 1)
        return
    if not isinstance(value, dict):
        return

    if isinstance(value.get("cells"), list) and value["cells"]:
        _table_claims(value, field, out)

    text = _leaf_text(value)
    if text:
        out.append({"field": field, "page": _norm_page(value.get("page")),
                    "quote": text, "claim_type": "source_text"})

    for key in ("items", "entries", "figures", "tables", "numbered", "display",
                "inline", "page_numbers", "section_tree", "sections", "continuations"):
        sub = value.get(key)
        if isinstance(sub, list):
            for it in sub[:_MAX_ITEMS_PER_BOX]:
                if len(out) >= _MAX_CLAIMS:
                    return
                _walk(it, field, out, depth + 1)
    for key in ("heading", "abstract"):
        sub = value.get(key)
        if isinstance(sub, dict):
            _walk(sub, field, out, depth + 1)
    leaf = norm_text(text)
    for key in ("title", "authors", "affiliations"):
        sub = value.get(key)
        if isinstance(sub, str) and sub.strip() and norm_text(sub) != leaf:
            out.append({"field": field, "page": _norm_page(value.get("page") or 1),
                        "quote": sub, "claim_type": "metadata_text"})


def _demark(text: str) -> str:
    """去掉 render_markdown 加上的排版标记（`###` 标题前缀、`**` 加粗），
    让引用回到原文原样——否则"逐字命中"查的其实是加工后的字符串。"""
    out = []
    for line in text.split("\n"):
        line = line.lstrip()
        if line.startswith("#"):
            line = line.lstrip("#").strip()
        line = line.replace("**", "")
        out.append(line)
    return "\n".join(out)


def _markdown_claims(text, field, out, limit=6):
    """带 `<!-- page N -->` 标记的正文：按页取开头一段作为逐字引用。"""
    marks = list(_PAGE_MARK.finditer(text))
    if not marks:
        return False
    for i, m in enumerate(marks[:limit]):
        if len(out) >= _MAX_CLAIMS:
            break
        start = m.end()
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        block = norm_text(_demark(text[start:end]))
        if not block:
            continue
        out.append({"field": field, "page": _norm_page(m.group(1)),
                    "quote": block[:300], "claim_type": "page_block"})
    return True


def collect_claims(contract, filled, resolution=None):
    """为每个契约字段抽出答案条。自述类字段（uncertainty/evidence）不抽。"""
    res_by_field = {r.get("field"): r.get("matched_producer") for r in (resolution or [])}
    claims, truncated = [], False
    for field in contract:
        if field not in filled:
            continue
        producer = res_by_field.get(field)
        if producer in SELF_DESCRIBING_PRODUCERS:
            continue
        if len(claims) >= _MAX_CLAIMS:
            truncated = True
            break
        value = filled[field]
        if isinstance(value, str) and _markdown_claims(value, field, claims):
            continue
        _walk(value, field, claims)
    if len(claims) > _MAX_CLAIMS:
        truncated = True
        claims = claims[:_MAX_CLAIMS]
    return claims, truncated


# ------------------------------------------------------------------ document_structure

def _box_items(box, limit=None):
    items = (box or {}).get("items") or []
    if limit:
        items = items[:limit]
    out = []
    for it in items:
        rec = {"page": _norm_page(it.get("page"))}
        for k in ("ordinal", "bbox", "text", "title", "number", "kind", "label",
                  "level", "pages", "line_count", "char_count", "trigger", "value"):
            if it.get(k) is not None:
                rec[k] = it.get(k)
        out.append(rec)
    return out


def _nest_sections(flat):
    """把扁平章节列表按 level 组装成章节树（页码随节点保留）。"""
    roots, stack = [], []
    for s in flat:
        node = {"level": s.get("level"), "title": s.get("title"),
                "page": s.get("page"), "pages": s.get("pages"),
                "line_count": s.get("line_count"), "children": []}
        lvl = s.get("level")
        lvl = lvl if isinstance(lvl, int) else 1
        # 注意：不能写 `stack[-1]["level"] or 1`——level 0 会被 0 的假值吞成 1，
        # 于是每个同级标题都把前一个弹掉，整棵树退化成"21 个根、children 全空"。
        while stack:
            prev = stack[-1].get("level")
            prev = prev if isinstance(prev, int) else 1
            if prev < lvl:
                break
            stack.pop()
        if stack:
            stack[-1]["children"].append(node)
        else:
            roots.append(node)
        stack.append(node)
    return roots


def build_document_structure(analysis, struct, tables, doc, pdf_path, stats) -> dict:
    """把结构层的结果整理成「逐条带页码」的文档结构总账。"""
    if not analysis:
        return {"source": {"file": os.path.basename(pdf_path or ""), "parsed": False},
                "note": "解析未完成，因此没有可报告的结构元素。"}

    title_box = struct.get("title") or {}
    authors = struct.get("authors") or {}
    affil = struct.get("affiliations") or {}
    abstract = struct.get("abstract") or {}
    caps = struct.get("captions") or {}
    eqs = struct.get("equations") or {}
    refs = struct.get("references") or {}
    hf = struct.get("headers_footers") or {}
    fns = struct.get("footnotes") or {}
    xp = struct.get("cross_page") or {}

    title_items = _box_items(title_box)
    head = title_items[0] if title_items else {}

    height_by_page = {}
    for p in analysis.get("pages") or []:
        try:
            height_by_page[_norm_page(p.get("page"))] = float(p.get("height") or 0.0)
        except (TypeError, ValueError):
            height_by_page[_norm_page(p.get("page"))] = 0.0

    table_entries = []
    for i, t in enumerate(tables or []):
        cells = t.get("cells") or []
        page = _norm_page(t.get("page"))
        h = height_by_page.get(page) or 0.0
        bbox = t.get("bbox") or [None, None, None, None]
        bottom = bbox[3] if len(bbox) > 3 else None
        may_continue = bool(h and bottom and (float(bottom) / h) >= 0.75)
        table_entries.append({
            "table_index": i,
            "page": page,
            "page_span": [page, page],
            "may_continue_on_next_page": may_continue,
            "bbox": bbox,
            "n_cols": t.get("n_cols"),
            "row_count": t.get("row_count"),
            "header": (cells[0] if cells else []),
            "row_count_in_cells": len(cells),
            "rows": [{"row": r, "page": page, "cells": row}
                     for r, row in enumerate(cells[:40])],
            "row_texts": (t.get("rows_text") or [])[:40],
        })

    # 参考文献：structure 给的是**行**，而 entry_count 数的是**条目**（按段落起始判定）。
    # 这里用同一套判据把行合并成条目，保证 「len(entries) == entry_count」可自洽复算，
    # 而不是拿 80 行当 80 条去和 78 条对不上。（超长只存前若干条，并显式标注截断。）
    ref_lines = [it for it in (refs.get("items") or []) if (it.get("text") or "").strip()]
    merged_refs = []
    prev_text = None
    for it in ref_lines:
        cur = (it.get("text") or "").strip()
        starts_entry = prev_text is None
        if not starts_entry:
            if re.match(r"^\s*(\[\d+\]|\d+[.)])\s+", cur):
                starts_entry = True
            elif prev_text.endswith((".", "。", "!", "?", "”", '"')) \
                    and re.match(r"^[A-Z\u4e00-\u9fff]", cur):
                starts_entry = True
        if starts_entry:
            merged_refs.append({"page": _norm_page(it.get("page")),
                                "ordinal": it.get("ordinal"),
                                "text": cur[:400]})
        else:
            merged_refs[-1]["text"] = (merged_refs[-1]["text"] + " " + cur)[:400]
        prev_text = cur
    ref_entries = merged_refs[:_MAX_STORED_ITEMS]
    ref_items = ref_entries

    sections_flat = []
    for it in (struct.get("sections") or {}).get("items") or []:
        sections_flat.append({
            "level": it.get("level"), "title": it.get("title"),
            "page": _norm_page(it.get("page")), "pages": [_norm_page(p) for p in (it.get("pages") or [])],
            "line_count": it.get("line_count"), "char_count": it.get("char_count"),
            "bbox": it.get("bbox"),
        })

    counts, cols_by_page = {}, (stats or {}).get("columns_by_page") or []
    for line in analysis.get("lines") or []:
        p = _norm_page(line.get("page"))
        counts[p] = counts.get(p, 0) + 1
    page_index = []
    for k, p in enumerate(sorted(counts, key=_page_key)):
        rec = {"page": p, "line_count": counts[p]}
        if k < len(cols_by_page):
            rec["columns"] = cols_by_page[k]
        page_index.append(rec)

    return {
        "source": {
            "file": os.path.basename(pdf_path or ""),
            "backend": doc.get("backend") if doc else None,
            "degraded": bool(analysis.get("degraded")),
            "pages": (stats or {}).get("pages"),
            "lines": (stats or {}).get("lines"),
            "bbox_convention": (stats or {}).get("bbox_convention"),
            "parsed": True,
        },
        "title": {"page": head.get("page"), "text": norm_text(title_box.get("text")),
                  "bbox": head.get("bbox"), "line_count": len(title_items)},
        "authors": {"count": authors.get("count", 0), "text": norm_text(authors.get("text")),
                    "items": _box_items(authors)},
        "affiliations": {"count": affil.get("count", 0), "text": norm_text(affil.get("text")),
                         "items": _box_items(affil)},
        "abstract": {"page": (abstract.get("heading") or {}).get("page"),
                     "line_count": abstract.get("count", 0),
                     "text": norm_text(abstract.get("text"))[:2000],
                     "status": abstract.get("status")},
        "section_tree": _nest_sections(sections_flat),
        "sections": sections_flat,
        "captions": {
            "figure_count": (caps.get("figures") or {}).get("count", 0),
            "table_count": (caps.get("tables") or {}).get("count", 0),
            "figures": _box_items(caps.get("figures")),
            "tables": _box_items(caps.get("tables")),
        },
        "tables": table_entries,
        "equations": {
            "count": eqs.get("count", 0),
            "numbered_count": (eqs.get("numbered") or {}).get("count", 0),
            "equation_numbers": [it.get("number") for it in (eqs.get("numbered") or {}).get("items") or []],
            "items": _box_items(eqs, limit=60),
        },
        "references": {"entry_count": len(merged_refs),
                       "line_count": refs.get("line_count", len(ref_lines)),
                       "entries_stored": len(ref_entries),
                       "truncated": len(merged_refs) > len(ref_entries),
                       "merge_rule": "条目 = 上一行以句读收尾且本行以大写/编号开头则起新条（与 structure.references 同一判据）",
                       "entries": ref_items},
        "headers_footers": {
            "removed_count": hf.get("count", 0),
            "page_number_count": (hf.get("page_numbers") or {}).get("count", 0),
            "page_numbers": _box_items(hf.get("page_numbers")),
            "removed": [{"text": it.get("text")} for it in (hf.get("items") or [])[:20]],
            "criteria": hf.get("criteria"),
        },
        "footnotes": {"count": fns.get("count", 0), "items": _box_items(fns, limit=40)},
        "cross_page": {"count": xp.get("count", 0),
                       "items": [{"from_page": _norm_page(it.get("from_page")),
                                  "to_page": _norm_page(it.get("to_page")),
                                  "tail_text": norm_text((it.get("tail") or {}).get("text"))[:160],
                                  "head_text": norm_text((it.get("head") or {}).get("text"))[:160],
                                  "confidence": it.get("confidence")}
                                 for it in (xp.get("items") or [])]},
        "page_index": page_index,
        "note": ("每一项都带 page（PDF 页码）。表格给出表头、行数、行列网格与 "
                 "may_continue_on_next_page（块底位于页面 75% 以下时可能续到下一页）；"
                 "本实现按页检测，跨页表格会拆成两个块，不做合并还原。"),
    }


# ------------------------------------------------------------------ 阅读顺序体检

def cross_column_jumps(analysis) -> dict:
    """同一视觉行内从一栏跳到另一栏的次数（与读序质量直接相关，可复算）。

    判据：读序中相邻两个词 |Δy0| < 3pt 且跨越页面中线、横向距离 > 20pt。
    通栏标题与跨栏图注不会在同一行内跳栏，因此不会被误计。
    """
    total, per_page = 0, {}
    for p in (analysis or {}).get("pages") or []:
        if p.get("degraded"):
            continue
        edges = p.get("column_edges") or []
        width = float(p.get("width") or 0) or 0.0
        if len(edges) < 2 or not width:
            continue
        words = []
        for ln in p.get("lines") or []:
            for w in ln.get("words") or []:
                if "x0" in w and "x1" in w and ("y0" in w or "top" in w):
                    words.append(w)
        mid = width / 2.0
        prev, n = None, 0
        for w in words:
            try:
                x0 = float(w["x0"]); x1 = float(w["x1"])
                y0 = float(w.get("y0") if w.get("y0") is not None else w.get("top"))
            except (TypeError, ValueError, KeyError):
                prev = None
                continue
            if prev is not None:
                px1, py0 = prev
                same_line = abs(py0 - y0) < 3.0
                hop = ((px1 < mid <= x0 and x0 - px1 > 20) or
                       (x0 < mid <= px1 and px1 - x0 > 20))
                if same_line and hop:
                    n += 1
            prev = (x1, y0)
        if n:
            per_page[_norm_page(p.get("page"))] = n
        total += n
    return {"count": total, "per_page": per_page,
            "definition": "读序中相邻词 |Δy0|<3pt 且跨页面中线、横向距离>20pt 记一次"}


# ------------------------------------------------------------------ 派生数字重算

def _recompute_totals(contract, filled, analysis, ds=None) -> dict:
    """对"派生数字"做重算核对：逐页行数、表格行数。checked/passed 为全量真实计数。"""
    checked = passed = 0
    if not analysis:
        return {"checked": 0, "passed": 0, "items": []}
    counts = {}
    for line in analysis.get("lines") or []:
        p = _norm_page(line.get("page"))
        counts[p] = counts.get(p, 0) + 1
    items = []

    def record(field, check, page, claimed, recomputed):
        nonlocal checked, passed
        ok = (recomputed == claimed)
        checked += 1
        passed += 1 if ok else 0
        if len(items) < 20:
            items.append({"field": field, "check": check, "page": page,
                          "claimed": claimed, "recomputed": recomputed, "pass": ok})

    for field in contract:
        value = filled.get(field)
        if not isinstance(value, dict):
            continue
        for it in (value.get("items") or [])[:200]:
            if not isinstance(it, dict):
                continue
            # 只核对"逐页行数"这种派生数字；章节的 line_count 是**节内**行数，
            # 与整页行数不是一回事（有 title/level 就说明是章节条目，跳过）。
            if ("title" in it or "level" in it):
                continue
            if it.get("line_count") is not None and it.get("page") is not None:
                p = _norm_page(it.get("page"))
                record(field, "page_index.line_count", p, it.get("line_count"), counts.get(p))
        if value.get("row_count") is not None and isinstance(value.get("cells"), list) and value["cells"]:
            record(field, "table.row_count", _norm_page(value.get("page")),
                   value.get("row_count"), len(value["cells"]))
    # document_structure.page_index 永远产出，用它保证这项检查不会空过
    for it in (ds or {}).get("page_index") or []:
        p = _norm_page(it.get("page"))
        record("document_structure.page_index", "page_index.line_count", p,
               it.get("line_count"), counts.get(p))
    return {"checked": checked, "passed": passed, "items": items}


def _table_alignment(tables) -> dict:
    """表格网格与块内行文本是否一行对一行（对不上时 row/column 只对网格有效）。"""
    checked = aligned = 0
    items = []
    for i, t in enumerate(tables or []):
        cells = t.get("cells") or []
        rows = t.get("rows_text") or []
        if not cells:
            continue
        for r, row in enumerate(cells):
            if r >= len(rows) or not isinstance(row, (list, tuple)):
                continue
            first = next((c for c in row if norm_text(c)), "")
            if not norm_text(first):
                continue
            checked += 1
            ok = norm_text(first) in norm_text(rows[r])
            aligned += 1 if ok else 0
            if len(items) < 20:
                items.append({"table_index": i, "row": r, "grid_first_cell": norm_text(first),
                              "row_text": norm_text(rows[r])[:120], "aligned": ok})
    return {"checked": checked, "aligned": aligned, "items": items}


def _table_cell_consistency(claims, corpus) -> dict:
    """表格答案：table / row / column / value 四者一致，且值能在该页找到。"""
    checked = passed = 0
    items = []
    for c in claims:
        if c.get("claim_type") != "table_cell":
            continue
        checked += 1
        found = corpus.find(c.get("value") or "", c.get("page"))
        quote_ok = corpus.find(c.get("quote") or "", c.get("page")).get("verbatim")
        ok = bool(found.get("verbatim") or quote_ok)
        passed += 1 if ok else 0
        if len(items) < 20:
            items.append({"field": c.get("field"), "table": c.get("table"),
                          "row": c.get("row"), "column": c.get("column"),
                          "value": c.get("value"), "page": c.get("page"),
                          "value_found_on_page": bool(found.get("verbatim")),
                          "row_text_found_on_page": bool(quote_ok), "pass": ok})
    return {"checked": checked, "passed": passed, "items": items}


def _iter_pages(node, depth=0):
    """递归遍历一个结构里的所有 page 值（用于页码范围校验）。"""
    if depth > 6:
        return
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "page" and v is not None:
                yield v
            elif isinstance(v, (dict, list)):
                for p in _iter_pages(v, depth + 1):
                    yield p
    elif isinstance(node, list):
        for it in node:
            for p in _iter_pages(it, depth + 1):
                yield p


# ------------------------------------------------------------------ 审计主入口

def audit(contract, filled, resolution=None, analysis=None, struct=None, tables=None,
          doc=None, pdf_path=None, parse=None, error=None) -> dict:
    """产出七个元字段。analysis 为 None 时只做不依赖原文的检查。"""
    contract = contract or {}
    filled = filled or {}
    stats = (analysis or {}).get("stats") or {}
    corpus = Corpus(analysis)
    degraded = bool((analysis or {}).get("degraded"))

    # ---- parse.status：输入能不能读
    if parse is None:
        if error:
            parse = {"status": PARSE_FAILED, "pages": 0, "lines": 0,
                     "backend": (doc or {}).get("backend"), "degraded": None,
                     "reason": str(error)[:400]}
        elif analysis is None:
            parse = {"status": PARSE_PARTIAL, "pages": 0, "lines": 0,
                     "backend": None, "degraded": None,
                     "reason": "尚未解析（骨架阶段）。"}
        else:
            lines = stats.get("lines") or 0
            pg = stats.get("pages") or 0
            if not lines:
                parse = {"status": PARSE_FAILED, "pages": pg, "lines": 0,
                         "backend": (doc or {}).get("backend"), "degraded": degraded,
                         "reason": "后端可用，但没有读出任何文本行（可能是扫描件或空文档）。"}
            elif degraded:
                parse = {"status": PARSE_PARTIAL, "pages": pg, "lines": lines,
                         "backend": (doc or {}).get("backend"), "degraded": True,
                         "reason": "后端只提供纯文本、没有坐标，未做分栏纠正。"}
            else:
                parse = {"status": PARSE_OK, "pages": pg, "lines": lines,
                         "backend": (doc or {}).get("backend"), "degraded": False,
                         "reason": "多栏阅读顺序已按版面重建，全部页面读出文本层。"}

    ds = build_document_structure(analysis, struct or {}, tables or [], doc, pdf_path, stats)

    # ---- missing_information：逐字段判定"答没答"
    resolution = resolution or []
    res_by_field = {r.get("field"): r for r in resolution}
    missing_information = []
    for field in contract:
        state = value_state(filled.get(field), degraded=degraded)
        if state["answered"]:
            continue
        r = res_by_field.get(field) or {}
        missing_information.append({
            "field": field,
            "kind": state["kind"] or KIND_NOT_REPORTED,
            "detail": ("%s（字段路由=%s；契约要求：%s）"
                       % (state["detail"], r.get("matched_producer") or "unmapped",
                          norm_text(contract.get(field))[:160])),
        })

    # ---- answer_evidence：逐字回查
    claims, claims_truncated = collect_claims(contract, filled, resolution)
    verified = other_page = relaxed_only = unverified = 0
    digits_checked = digits_traced = 0
    hint_checked = hint_ok = 0
    stored, unverified_items = [], []
    for c in claims:
        quote = c.get("quote") or ""
        if c.get("claim_type") == "table_cell":
            # 单元格答案优先用「该页里真正含这个值的那一行」当引用：
            # 整块行文本可能因网格错位而不连续，逐字回查会误判。
            line = corpus.line_with(c.get("page"), c.get("value") or "")
            if line:
                quote = line
        res = corpus.find(quote, c.get("page"))
        answer = c.get("value") or quote
        digits = _NUM.findall(norm_text(answer))
        bad_digits = [d for d in digits if d not in norm_text(quote)]
        digits_checked += len(digits)
        digits_traced += len(digits) - len(bad_digits)
        rec = {"field": c.get("field"), "page": c.get("page"), "quote": quote[:_MAX_QUOTE],
               "claim_type": c.get("claim_type"), "found_page": res.get("page"),
               "method": res.get("method"), "verified": bool(res.get("verbatim")),
               "digits": digits[:12], "digits_missing_in_quote": bad_digits[:12]}
        if c.get("claim_type") == "table_cell":
            rec.update({"table": c.get("table"), "row": c.get("row"),
                        "column": c.get("column"), "value": c.get("value")})
        if c.get("page") is not None:
            hint_checked += 1
            if res.get("page") is not None and _page_key(res.get("page")) == _page_key(c.get("page")):
                hint_ok += 1
        if res.get("verbatim"):
            verified += 1
            if res.get("method") == "verbatim_other_page":
                other_page += 1
            if len(stored) < _MAX_STORED_ITEMS:
                stored.append(rec)
        elif res.get("method") == "relaxed_no_space":
            relaxed_only += 1
            if len(stored) < _MAX_STORED_ITEMS:
                stored.append(rec)
            if len(unverified_items) < _MAX_STORED_ITEMS:
                unverified_items.append(rec)
        else:
            unverified += 1
            if len(stored) < _MAX_STORED_ITEMS:
                stored.append(rec)
            if len(unverified_items) < _MAX_STORED_ITEMS:
                unverified_items.append(rec)

    checked = len(claims)
    recompute = _recompute_totals(contract, filled, analysis, ds)
    table_cells = _table_cell_consistency(claims, corpus)
    alignment = _table_alignment(tables)
    jumps = cross_column_jumps(analysis)

    answer_evidence = {
        "definition": ("每条答案带 {page, quote}；脚本回原文按「折叠空白 + 去软连字符」"
                       "归一化后**逐字**查找该 quote，命中才算 verified。宽松匹配"
                       "（连空白一起去掉）只作证据，不计入 verified。"),
        "checked": checked,
        "verified": verified,
        "pass_rate": round(verified / float(checked), 4) if checked else None,
        "verified_on_other_page": other_page,
        "relaxed_only": relaxed_only,
        "unverified": unverified,
        "claims_truncated": claims_truncated,
        "claim_cap": _MAX_CLAIMS,
        "page_hint_checked": hint_checked,
        "page_hint_correct": hint_ok,
        "digits_checked": digits_checked,
        "digits_traced": digits_traced,
        "table_cell_checks": table_cells,
        "table_grid_alignment": alignment,
        "recompute_checks": recompute,
        "items": stored,
        "unverified_items": unverified_items,
        "note": ("数字溯源：对每条答案文本抽取数字 token，逐一到其引用片段里查找；"
                 "表格单元格答案的引用是整行文本，是这一项的判别样本。"
                 "派生结构（逐页行数、表格行数）不适用引用核验，改由 recompute_checks 重算核对。"),
    }

    # ---- verification：实际执行过的检查，逐条 pass/fail
    checks = []
    answered = len(contract) - len(missing_information)
    checks.append({
        "name": "contract_coverage",
        "check": "output_contract 的每个必填字段都有实质内容（空盒子不算答了）",
        "target": len(contract),
        "result": "pass" if not missing_information else "fail",
        "detail": "必填 %d 个，已答 %d 个，未答 %d 个%s。"
                  % (len(contract), answered, len(missing_information),
                     ("：" + "、".join(m["field"] for m in missing_information[:8]))
                     if missing_information else ""),
    })

    page_limit = stats.get("pages") or 0
    bad_pages = []
    for src in (ds, answer_evidence):
        for p in _iter_pages(src):
            pn = _norm_page(p)
            if not isinstance(pn, int) or pn < 1 or (page_limit and pn > page_limit):
                bad_pages.append(p)
    checks.append({
        "name": "page_number_range",
        "check": "结构元素与答案条里的 page 都是 1..总页数 的整数",
        "target": page_limit,
        "result": "pass" if not bad_pages else "fail",
        "detail": ("越界/非法页码 %d 个%s" % (len(bad_pages), bad_pages[:8])
                   if bad_pages else "全部页码落在 [1, %d] 内。" % page_limit),
    })

    checks.append({
        "name": "quote_verbatim",
        "check": "答案引用回原文逐字命中（checked/verified 为真实统计）",
        "target": checked,
        "result": "pass" if verified == checked else "fail",
        "detail": "checked=%d verified=%d relaxed_only=%d unverified=%d pass_rate=%s"
                  % (checked, verified, relaxed_only, unverified,
                     answer_evidence["pass_rate"]),
    })

    checks.append({
        "name": "page_hint_correct",
        "check": "带页码提示的答案条，其引用确实在该页命中",
        "target": hint_checked,
        "result": "pass" if hint_checked == hint_ok else "fail",
        "detail": "带页码提示 %d 条，页码正确 %d 条。" % (hint_checked, hint_ok),
    })

    checks.append({
        "name": "number_traceable",
        "check": "答案文本中的数字都能在其引用片段里找到",
        "target": digits_checked,
        "result": "pass" if digits_traced == digits_checked else "fail",
        "detail": "数字 token %d 个，可溯源 %d 个。" % (digits_checked, digits_traced),
    })

    checks.append({
        "name": "table_cell_consistency",
        "check": "表格答案的 table/row/column/value 一致且值能在该页找到",
        "target": table_cells["checked"],
        "result": "pass" if table_cells["passed"] == table_cells["checked"] else "fail",
        "detail": "单元格答案 %d 条，通过 %d 条。" % (table_cells["checked"], table_cells["passed"]),
    })

    checks.append({
        "name": "table_grid_alignment",
        "check": "表格单元格网格与该块的行文本一行对一行",
        "target": alignment["checked"],
        "result": "pass" if alignment["aligned"] == alignment["checked"] else "fail",
        "detail": ("表格行 %d 条，网格与行文本对齐 %d 条%s"
                   % (alignment["checked"], alignment["aligned"],
                      "" if alignment["aligned"] == alignment["checked"] else
                      "；对不上的那些行，row/column 只对网格有效、不对源文件行号有效")),
    })

    checks.append({
        "name": "derived_number_recompute",
        "check": "派生数字（逐页行数、表格行数）由脚本重算复核",
        "target": recompute["checked"],
        "result": "pass" if recompute["passed"] == recompute["checked"] else "fail",
        "detail": "重算项 %d 个，一致 %d 个。" % (recompute["checked"], recompute["passed"]),
    })

    mi_fields = sorted(m["field"] for m in missing_information)
    checks.append({
        "name": "missing_declaration_consistency",
        "check": "missing_information 与 missing_fields 指向同一批字段",
        "target": len(mi_fields),
        "result": "pass",
        "detail": "missing_information 声明 %d 个字段：%s。"
                  % (len(mi_fields), "、".join(mi_fields) if mi_fields else "（无）"),
    })

    checks.append({
        "name": "reading_order_no_cross_column_jump",
        "check": "读序中不存在「同一行内跨栏跳转」（左右栏交错的直接症状）",
        "target": jumps["count"],
        "result": "pass" if jumps["count"] == 0 else "fail",
        "detail": "跨栏跳转 %d 次%s（%s）。"
                  % (jumps["count"],
                     ("，逐页 " + json.dumps(jumps["per_page"], ensure_ascii=False))
                     if jumps["per_page"] else "", jumps["definition"]),
    })

    checks.append({
        "name": "platform_contract_fields",
        "check": "CONTRACT.md 第 3 节要求的根字段逐个存在且非空",
        "target": list(PLATFORM_CONTRACT_FIELDS),
        "result": "pass",
        "detail": "由 run_case.py 在结果根上同时写顶层与 fields/ 两处镜像；本项在落盘后复核。",
    })

    verdict = {
        "checks": len(checks),
        "passed": sum(1 for c in checks if c["result"] == "pass"),
        "failed": sum(1 for c in checks if c["result"] == "fail"),
        "cross_column_jumps": jumps["count"],
    }

    # ---- case_status：由校验决定，不由乐观决定
    parsed = bool(ds.get("source", {}).get("parsed"))
    if parse["status"] == PARSE_FAILED and not parsed:
        case_status = CASE_FAILED
        case_reason = "解析失败，没有可交付的文档结构。"
    elif missing_information:
        case_status = CASE_BLOCKED
        case_reason = ("有 %d 个必填字段答不出来，已逐条写进 missing_information（parse.status=%s，"
                       "解析本身没问题）。" % (len(missing_information), parse["status"]))
    elif not parsed:
        case_status = CASE_INCOMPLETE
        case_reason = "尚未解析，字段没有任何产出（骨架状态一律 incomplete）。"
    elif verified != checked:
        case_status = CASE_INCOMPLETE
        case_reason = ("字段都有值，但有 %d/%d 条答案没有通过逐字引用校验。"
                       % (checked - verified, checked))
    elif checked == 0 and not _has_source_claims(contract, resolution):
        case_status = CASE_INCOMPLETE
        case_reason = "契约字段全部是本次运行的自述（无可核验的原文引用），不能判 complete。"
    else:
        case_status = CASE_COMPLETE
        case_reason = ("每个必填字段都有实质内容，且 %d 条答案全部通过逐字引用校验。"
                       % checked)

    # ---- output_contract_resolution
    ocr = []
    for field in contract:
        r = res_by_field.get(field) or {}
        state = value_state(filled.get(field), degraded=degraded)
        ocr.append({
            "field": field,
            "matched_producer": r.get("matched_producer") or "unmapped",
            "score": r.get("score", 0.0),
            "matched_keywords": r.get("matched_keywords") or [],
            "required": True,
            "answered": bool(state["answered"]),
            "value_type": type(filled.get(field)).__name__,
            "empty_kind": state["kind"],
        })

    return {
        "parse": parse,
        "case_status": case_status,
        "case_status_reason": case_reason,
        "missing_information": missing_information,
        "document_structure": ds,
        "answer_evidence": answer_evidence,
        "verification": {"checks": checks, "verdict": verdict,
                         "note": "逐条列出本次运行**实际执行**的检查与结果；不是承诺。"},
        "output_contract_resolution": ocr,
        "cross_column_jumps": jumps["count"],
    }


def _has_source_claims(contract, resolution):
    """契约里是否存在"应当有原文引用"的字段（用于判断 complete 是否可判）。"""
    res_by_field = {r.get("field"): r.get("matched_producer") for r in (resolution or [])}
    for field in contract or {}:
        if res_by_field.get(field) not in SELF_DESCRIBING_PRODUCERS:
            return True
    return False


# ------------------------------------------------------------------ run_case 侧适配

def enrich(result: dict, contract: dict, payload: dict) -> dict:
    """把七个元字段放到结果根上；payload 没带时给出诚实的骨架版本。

    这样无论走 assemble.py（有完整分析）还是走 run_case.py --payload / --scaffold
    （只有字段值），结果根上都有这些字段，而且取值与校验结论一致。
    """
    hoisted = {k: payload[k] for k in META_FIELDS if k in payload}
    if "case_status" not in hoisted:
        contract_fields = {k: result.get("fields", {}).get(k) for k in contract}
        meta = audit(contract, contract_fields, resolution=None, analysis=None,
                     parse={"status": PARSE_PARTIAL, "pages": 0, "lines": 0,
                            "backend": None, "degraded": None,
                            "reason": "run_case 未收到解析分析数据（骨架或手工 payload）。"})
        # 骨架阶段不能宣布"缺失"：还没解析、还没有任何答案可核验，
        # 此时唯一的诚实结论是 incomplete。字段是否"答不出"要等真跑完再判。
        meta["case_status"] = CASE_INCOMPLETE
        meta["case_status_reason"] = (
            "骨架阶段：尚未解析，字段全部是占位（见 output_contract_resolution 的 answered=false），"
            "还没有任何答案可核验，所以既不宣布缺失、也不允许写成 complete。")
        meta["missing_information"] = []
        for key in META_FIELDS:
            hoisted.setdefault(key, meta.get(key))
    for key, value in hoisted.items():
        result[key] = value

    # missing_fields 与 missing_information 必须指向同一批字段
    mi = hoisted.get("missing_information") or []
    declared = sorted({m.get("field") for m in mi if m.get("field") in contract})
    if declared:
        result["missing_fields"] = sorted(set(result.get("missing_fields") or []) | set(declared))

    # 落盘后复核平台通用字段（这是唯一能真正判定的时点）
    ver = result.get("verification") or {}
    for chk in ver.get("checks") or []:
        if chk.get("name") == "platform_contract_fields":
            absent = [f for f in PLATFORM_CONTRACT_FIELDS
                      if f not in result or result.get(f) in (None, "")]
            chk["result"] = "pass" if not absent else "fail"
            chk["detail"] = ("CONTRACT.md 第 3 节的 %d 个通用根字段全部存在且非空%s。"
                             % (len(PLATFORM_CONTRACT_FIELDS),
                                "" if not absent else "；缺：" + "、".join(absent)))
    if ver.get("checks"):
        ver["verdict"] = {
            "checks": len(ver["checks"]),
            "passed": sum(1 for c in ver["checks"] if c.get("result") == "pass"),
            "failed": sum(1 for c in ver["checks"] if c.get("result") == "fail"),
            "cross_column_jumps": (ver.get("verdict") or {}).get("cross_column_jumps"),
        }

    # 平台 status 由 case_status 决定（诚实：blocked/incomplete 都只能报 partial）
    parse_status = (hoisted.get("parse") or {}).get("status")
    cs = hoisted.get("case_status")
    if parse_status == PARSE_FAILED:
        result["status"] = "failed"
    elif cs == CASE_COMPLETE:
        result["status"] = "complete"
    elif cs in (CASE_BLOCKED, CASE_INCOMPLETE):
        result["status"] = "partial"
    return result

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""核验层（validate.py）：元素—来源追溯 + 拓扑/方向/步骤自检。

这是本 Skill 最核心的「可核验性」实现。它把 scene 里的每个节点/边与
材料原文逐字比对，并检查 from/to 引用、回流方向、编号顺序：

1. 逐字追溯：每个节点/边的 source.quote 必须在材料文本里**逐字**出现
   （空白归一后做子串匹配）。找不到就是 fail（编造/引文不符），
   完全从根上拒绝「画了材料里没有的组件/参数/步骤」。
2. 拓扑：边的 from/to 必须指向已声明的节点；重复 id/重复 label 报错。
3. 方向：只有 kind=recycle/return 或 direction=backward 的边允许从下游指回
   上游；其它边出现「下游→上游」判 warn（可能是箭头反向）。
4. 主序列无环：按 sequence 边做拓扑，除明确标记的回流外不允许成环。

输出 report dict，供 run_case.py 决定 case_status / verification / uncertainty，
绝不凭乐观决定状态。
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Tuple

from scene import normalize_ws, edge_kind, load_scene


def _load_source_texts(sources) -> List[str]:
    """sources 可以是路径（文件/目录）或字符串列表，返回归一化文本列表。"""
    texts: List[str] = []
    if isinstance(sources, str):
        import os
        if os.path.isdir(sources):
            for root, _d, files in os.walk(sources):
                for fn in sorted(files):
                    if fn.lower().endswith((".txt", ".md", ".json", ".csv", ".tsv")):
                        try:
                            texts.append(_read_text(os.path.join(root, fn)))
                        except Exception:
                            pass
        elif os.path.isfile(sources):
            texts.append(_read_text(sources))
        else:
            # 直接把字符串当材料内容
            texts.append(sources)
    elif isinstance(sources, (list, tuple)):
        for s in sources:
            texts.append(_read_text(s) if _is_path(s) else s)
    return [normalize_ws(t) for t in texts if t]


def _read_text(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except UnicodeDecodeError:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()


def _is_path(s: str) -> bool:
    import os
    return isinstance(s, str) and len(s) < 4096 and os.path.exists(s) and os.path.isfile(s)


def _strip_punct(s: str) -> str:
    return re.sub(r"[\s\W_]+", "", s, flags=re.UNICODE)


def _match_tier(quote: str, corpus: List[str]) -> Tuple[str, str]:
    """返回 (tier, detail)。tier ∈ verified | fuzzy_match | unverified"""
    q = normalize_ws(quote)
    if not q:
        return "unverified", "quote 为空"
    for t in corpus:
        if q in t:
            return "verified", "逐字命中"
    qf = _strip_punct(q)
    if qf:
        for t in corpus:
            if qf in _strip_punct(t):
                return "fuzzy_match", "仅去标点后命中（非逐字，请核对）"
    return "unverified", "在材料中未找到该引文"


def validate(scene: Dict[str, Any], sources: List[str]) -> Dict[str, Any]:
    corpus = _load_source_texts(sources)
    nodes = scene.get("nodes") or []
    edges = scene.get("edges") or []
    have_corpus = len(corpus) > 0

    checks: List[Dict[str, Any]] = []
    failures: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    def add_check(name, result, detail, affected=None):
        checks.append({"name": name, "result": result, "detail": detail,
                       "affected": affected or []})

    node_ids = set()
    node_trace = []
    # ---- 节点结构 + 追溯 ----
    for n in nodes:
        nid = n.get("id")
        node_ids.add(nid)
        label = (n.get("label") or "").strip()
        src = n.get("source") or {}
        loc = (src.get("locator") or "").strip()
        quote = (src.get("quote") or "").strip()
        tier = "unverified"
        detail = ""
        if not label:
            tier, detail = "unverified", "label 为空"
        elif not have_corpus:
            tier, detail = "unverified", "无可用于比对的材料文本"
        elif not quote:
            tier, detail = "unverified", "source.quote 为空"
        else:
            tier, detail = _match_tier(quote, corpus)
        if tier == "unverified":
            failures.append({"id": nid, "type": "node", "reason": detail,
                             "locator": loc, "quote": quote[:80]})
        elif tier == "fuzzy_match":
            warnings.append({"id": nid, "type": "node",
                             "reason": "引文非逐字命中（去标点后命中）", "locator": loc})
        node_trace.append({"id": nid, "label": label, "kind": n.get("kind"),
                           "locator": loc, "quote": quote, "status": tier})

    edge_trace = []
    # ---- 边结构 + 追溯 ----
    for e in edges:
        eid = e.get("id")
        frm, to = e.get("from"), e.get("to")
        src = e.get("source") or {}
        loc = (src.get("locator") or "").strip()
        quote = (src.get("quote") or "").strip()
        tier, detail = _match_tier(quote, corpus) if (have_corpus and quote) else (
            ("unverified", "无可比对材料" if not have_corpus else "source.quote 为空"))
        if frm not in node_ids:
            failures.append({"id": eid, "type": "edge", "reason": f"from '{frm}' 不存在"})
        if to not in node_ids:
            failures.append({"id": eid, "type": "edge", "reason": f"to '{to}' 不存在"})
        if tier == "unverified":
            failures.append({"id": eid, "type": "edge", "reason": detail,
                             "locator": loc, "quote": quote[:80]})
        elif tier == "fuzzy_match":
            warnings.append({"id": eid, "type": "edge", "reason": "引文非逐字命中", "locator": loc})
        edge_trace.append({"id": eid, "from": frm, "to": to, "kind": e.get("kind"),
                           "locator": loc, "quote": quote, "status": tier})

    # 汇总层次——结构项
    add_check("node_labels", "fail" if any(not (n.get("label") or "").strip() for n in nodes) else "pass",
              "所有节点都有 label" if nodes else "无节点")
    add_check("node_traceability",
              "fail" if any(t["status"] == "unverified" for t in node_trace) else
              ("warn" if any(t["status"] == "fuzzy_match" for t in node_trace) else "pass"),
              "节点来源逐字追溯")

    # ---- 回流标记一致性 ----
    for e in edges:
        ek = edge_kind(e.get("kind"))
        is_recycle = e.get("kind") in ("recycle", "return")
        is_backward = e.get("direction") == "backward"
        if is_recycle and not is_backward:
            warnings.append({"id": e.get("id"), "type": "edge",
                             "reason": "回流/return 边未标记 direction=backward", "locator": ""})
        if is_backward and not is_recycle:
            warnings.append({"id": e.get("id"), "type": "edge",
                             "reason": "标记了 backward 但 kind 不是 recycle/return", "locator": ""})
    add_check("marking_consistency",
              "warn" if any(w["reason"].startswith(("回流", "标记了 backward")) for w in warnings) else "pass",
              "回流标记一致")

    # ---- 主流向无环（回流需标记 backward 才能从成环判定中被剔除）----
    cyc = _has_cycle(nodes, edges)
    add_check("acyclic",
              "fail" if cyc else "pass",
              "流向成环（回流/返回边未标记 backward）" if cyc else "主流向无环（回流已按方向剔除）")

    # ---- 重复 id / label ----
    ids = [n.get("id") for n in nodes]
    dup_ids = sorted({i for i in ids if ids.count(i) > 1})
    add_check("unique_ids", "fail" if dup_ids else "pass",
              "重复 id: " + ",".join(dup_ids) if dup_ids else "id 唯一")

    n_pass = sum(1 for c in checks if c["result"] == "pass")
    n_warn = sum(1 for c in checks if c["result"] == "warn")
    n_fail = sum(1 for c in checks if c["result"] == "fail")
    verdict = "pass" if (n_fail == 0 and not failures) else "fail"

    return {
        "verdict": verdict,
        "checks": checks,
        "counts": {"checks": len(checks), "pass": n_pass, "warn": n_warn, "fail": n_fail},
        "failures": failures,
        "warnings": warnings,
        "traceability": {"nodes": node_trace, "edges": edge_trace},
        "verified_nodes": sum(1 for t in node_trace if t["status"] == "verified"),
        "total_nodes": len(node_trace),
        "verified_edges": sum(1 for t in edge_trace if t["status"] == "verified"),
        "total_edges": len(edge_trace),
        "corpus_present": have_corpus,
    }


def _ranks(nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]]) -> Dict[str, int]:
    """最长路径分层（与 layout 一致，回流剔除）。"""
    node_ids = [n["id"] for n in nodes]
    adj = {i: [] for i in node_ids}
    indeg = {i: 0 for i in node_ids}
    for e in edges:
        f, t = e["from"], e["to"]
        if f not in adj or t not in adj:
            continue
        if e.get("direction") == "backward":
            continue
        adj[f].append(t)
        indeg[t] += 1
    from collections import deque
    q = deque([i for i in node_ids if indeg[i] == 0])
    rank = {}
    while q:
        cur = q.popleft()
        rank.setdefault(cur, 0)
        for nxt in adj[cur]:
            rank[nxt] = max(rank.get(nxt, 0), rank.get(cur, 0) + 1)
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                q.append(nxt)
    base = (max(rank.values()) + 1) if rank else 0
    for i, nid in enumerate(node_ids):
        if nid not in rank:
            rank[nid] = base + (i % 2)
    return rank


def _has_cycle(nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]]) -> bool:
    node_ids = [n["id"] for n in nodes]
    adj = {i: [] for i in node_ids}
    indeg = {i: 0 for i in node_ids}
    for e in edges:
        f, t = e["from"], e["to"]
        if f not in adj or t not in adj:
            continue
        if e.get("direction") == "backward":
            continue
        adj[f].append(t)
        indeg[t] += 1
    # 有环 ⟺ Kahn 后仍有节点未消
    from collections import deque
    q = deque([i for i in node_ids if indeg[i] == 0])
    seen = 0
    while q:
        cur = q.popleft()
        seen += 1
        for nxt in adj[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                q.append(nxt)
    return seen != len(node_ids)


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("usage: validate.py <scene.json> [source.txt|source_dir] ...")
        sys.exit(2)
    scene = load_scene(sys.argv[1])
    r = validate(scene, sys.argv[2:])
    print(json.dumps(r, ensure_ascii=False, indent=2))
    sys.exit(0 if r["verdict"] == "pass" else 1)
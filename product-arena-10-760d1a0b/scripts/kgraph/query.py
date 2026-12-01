"""Real, deterministic graph queries.  Every query is executed at build time and
records its result subgraph plus the supporting evidence rows."""

from __future__ import annotations

from collections import Counter
import re


def _edge_evidence(edges, limit=20):
    out = []
    for e in edges[:limit]:
        out.append({
            "source_id": e["source_id"],
            "paper_id": e["paper_id"],
            "paragraph_id": e["paragraph_id"],
            "locator": e["locator"],
            "quote": e["quote"],
            "relation": e["type"],
            "subject": e["subject_label"],
            "object": e["object_label"],
            "condition": e.get("condition", ""),
            "attribution": e.get("attribution", ""),
            "strength": e.get("evidence_strength", ""),
        })
    return out


def _node_evidence(nodes, limit=20):
    out = []
    for n in nodes[:limit]:
        for s in n["sources"][:3]:
            out.append({
                "node_id": n["id"],
                "node": n["label"],
                "source_id": s["source_id"],
                "paper_id": s["paper_id"],
                "paragraph_id": s["paragraph_id"],
                "locator": s.get("locator", ""),
                "quote": s["quote"],
            })
    return out


def q_cross_paper(graph, papers):
    nodes = graph["nodes"]
    per_paper = {p["paper_id"]: 0 for p in papers}
    for n in nodes:
        if n["type"] in ("PAPER",):
            continue
        for pid in n["paper_ids"]:
            per_paper[pid] = per_paper.get(pid, 0) + 1
    merged = [n for n in nodes if n["type"] != "PAPER" and len(n["paper_ids"]) > 1]
    type_counts = Counter(n["type"] for n in nodes if n["type"] != "PAPER")
    result = {
        "entities_per_paper": per_paper,
        "entity_type_counts": dict(sorted(type_counts.items())),
        "cross_paper_merged_entities": [
            {"id": n["id"], "type": n["type"], "label": n["label"],
             "paper_ids": n["paper_ids"], "aliases": n["aliases"]}
            for n in merged
        ],
        "not_merged_count": len(graph["not_merged"]),
        "conflict_count": len(graph["conflicts"]),
    }
    uncertainty = []
    if not merged:
        uncertainty.append(
            "两篇论文之间没有满足合并规则的实体；不强行合并，跨篇关系为 0 条。")
    return {
        "id": "Q1",
        "question": "两篇论文各自贡献了哪些实体？哪些概念被跨篇合并、哪些被明确保留为不同对象？",
        "method": "按 paper_id 统计节点，并列出 paper_ids 长度 >1 的合并节点与 not_merged 记录。",
        "status": "answered",
        "result": result,
        "evidence": _node_evidence(merged, 12),
        "uncertainty": uncertainty,
    }


def q_relation(graph, relation_type=None):
    edges = graph["edges"]
    counts = Counter(e["type"] for e in edges)
    if relation_type is None:
        relation_type = counts.most_common(1)[0][0] if counts else None
    selected = [e for e in edges if e["type"] == relation_type]
    if not selected:
        return {
            "id": "Q2",
            "question": "图谱中某个关系类型的全部有证据边及其方向是什么？",
            "method": "按关系类型过滤 edges；要求每条边都有显式线索词与原文短引。",
            "status": "no_result",
            "result": {"relation_type": relation_type, "edge_count": 0,
                       "available_relation_types": dict(counts)},
            "evidence": [],
            "uncertainty": ["该关系类型在图谱中没有带证据的边，不能回答。"],
        }
    subnodes = sorted({e["subject"] for e in selected} | {e["object"] for e in selected})
    by_paper = Counter(e["paper_id"] for e in selected)
    weak = [e["id"] for e in selected if e.get("evidence_strength") == "weak"]
    return {
        "id": "Q2",
        "question": "关系“%s”在哪些实体之间成立，方向和适用条件是什么？" % relation_type,
        "method": "过滤 edges.type == %s；每条边保留 cue、condition、source_id#paragraph_id 与原文短引。" % relation_type,
        "status": "answered",
        "result": {
            "relation_type": relation_type,
            "edge_count": len(selected),
            "edges_per_paper": dict(by_paper),
            "subgraph_nodes": subnodes,
            "edges": [
                {"id": e["id"], "subject": e["subject"], "object": e["object"],
                 "subject_label": e["subject_label"], "object_label": e["object_label"],
                 "condition": e.get("condition", ""), "cue": e["cue"],
                 "attribution": e.get("attribution", ""),
                 "paper_id": e["paper_id"], "paragraph_id": e["paragraph_id"],
                 "strength": e.get("evidence_strength", "")}
                for e in selected
            ],
        },
        "evidence": _edge_evidence(selected, 25),
        "uncertainty": (["其中 %d 条边所在句含 hedge 词（may/suggest 等），证据强度标为 weak。" % len(weak)]
                        if weak else []),
    }


def q_neighborhood(graph, node_id=None):
    nodes = {n["id"]: n for n in graph["nodes"]}
    edges = graph["edges"]
    if node_id is None:
        candidates = [n for n in graph["nodes"] if n["type"] != "PAPER"]
        candidates.sort(key=lambda n: (-n.get("degree", 0), n["id"]))
        if not candidates:
            return {
                "id": "Q3",
                "question": "某个实体的邻接子图是什么？",
                "method": "按 degree 选择中心节点并取其一跳邻居。",
                "status": "no_result",
                "result": {"node": None},
                "evidence": [],
                "uncertainty": ["图谱中没有可查询的非 PAPER 实体。"],
            }
        node_id = candidates[0]["id"]
    center = nodes.get(node_id)
    if center is None:
        return {
            "id": "Q3",
            "question": "实体 %s 的邻接子图是什么？" % node_id,
            "method": "按 node_id 查找中心节点并取一跳邻居。",
            "status": "no_result",
            "result": {"node": node_id},
            "evidence": [],
            "uncertainty": ["该 node_id 不在图谱中。"],
        }
    incident = [e for e in edges if e["subject"] == node_id or e["object"] == node_id]
    neighbor_ids = sorted({e["object"] if e["subject"] == node_id else e["subject"]
                           for e in incident})
    neighbors = [{"id": nodes[i]["id"], "type": nodes[i]["type"], "label": nodes[i]["label"]}
                 for i in neighbor_ids if i in nodes]
    weak = [e["id"] for e in incident if e.get("evidence_strength") == "weak"]
    return {
        "id": "Q3",
        "question": "实体“%s”（%s）的邻接子图、关系方向与支撑证据是什么？" % (
            center["label"], center["type"]),
        "method": "以该节点为中心取所有 subject/object 命中它的边，并读取两端节点。",
        "status": "answered" if incident else "no_result",
        "result": {
            "center": {"id": center["id"], "type": center["type"], "label": center["label"],
                       "aliases": center["aliases"], "paper_ids": center["paper_ids"]},
            "neighbors": neighbors,
            "edges": [
                {"id": e["id"], "type": e["type"], "subject": e["subject"],
                 "object": e["object"], "condition": e.get("condition", ""),
                 "attribution": e.get("attribution", ""),
                 "paper_id": e["paper_id"], "paragraph_id": e["paragraph_id"]}
                for e in incident
            ],
        },
        "evidence": _edge_evidence(incident, 25) + _node_evidence([center], 1),
        "uncertainty": (["邻接边中有 %d 条为 hedge 语气，不能当作确定结论。" % len(weak)]
                        if weak else []),
    }


def q_alignment(graph):
    conflicts = graph["conflicts"]
    not_merged = graph["not_merged"]
    decisions = graph["merge_decisions"]
    merged = [d for d in decisions if d["decision"] == "merged"]
    ev = []
    for item in (conflicts + not_merged)[:12]:
        for e in item.get("evidence", [])[:2]:
            ev.append({
                "source_id": e.get("source_id"), "paper_id": e.get("paper_id"),
                "paragraph_id": e.get("paragraph_id"),
                "locator": e.get("locator", ""), "quote": e.get("quote", ""),
                "note": item.get("reason", ""),
            })
    for d in merged[:6]:
        for e in d.get("evidence", [])[:1]:
            ev.append({
                "source_id": e.get("source_id"), "paper_id": e.get("paper_id"),
                "paragraph_id": e.get("paragraph_id"),
                "locator": e.get("locator", ""), "quote": e.get("quote", ""),
                "note": "merge basis: " + d.get("basis", ""),
            })
    return {
        "id": "Q4",
        "question": "哪些别名被合并、依据是什么？哪些同名或通用术语必须保留为不同对象？",
        "method": "读取 align 阶段生成的 merge_decisions / conflicts / not_merged。",
        "status": "answered" if (decisions or conflicts) else "no_result",
        "result": {
            "merged_decisions": [
                {"canonical_key": d["canonical_key"], "type": d["type"],
                 "papers": d["papers"], "basis": d["basis"], "node_id": d.get("node_id")}
                for d in merged
            ],
            "conflicts": conflicts,
            "not_merged": [
                {"canonical_key": n["canonical_key"], "type": n["type"],
                 "papers": n["papers"], "basis": n["basis"], "reason": n["reason"]}
                for n in not_merged
            ],
        },
        "evidence": ev,
        "uncertainty": ([c["reason"] for c in conflicts] +
                        ["通用术语未合并：%d 组。" % len(not_merged)] if not_merged else []),
    }


def q_conclusions(graph):
    nodes = [n for n in graph["nodes"] if n["type"] == "CONCLUSION"]
    return {
        "id": "Q5",
        "question": "论文作者自述的结论有哪些，分别出自哪一段原文？",
        "method": "检索 type=CONCLUSION 的节点；仅收录含第一人称/作者主语 + 结论动词的句子。",
        "status": "answered" if nodes else "no_result",
        "result": {
            "conclusion_count": len(nodes),
            "conclusions": [
                {"id": n["id"], "label": n["label"], "paper_ids": n["paper_ids"],
                 "attribution": n.get("attribution", "")}
                for n in nodes
            ],
            "note": "结论按句子唯一编号，跨篇不合并，避免把不同论文的条件/样本合成为一个结论。",
        },
        "evidence": _node_evidence(nodes, 20),
        "uncertainty": ([] if nodes else ["未发现带第一人称结论线索的句子；不推断结论。"]),
    }


def q_no_result(graph, probe="未在语料中出现的对照条件"):
    """A deliberately absent query, to show graceful no-result handling."""
    hits = 0
    for n in graph["nodes"]:
        if probe.lower() in (n.get("label") or "").lower():
            hits += 1
    status = "no_result" if hits == 0 else "answered"
    return {
        "id": "Q6",
        "question": "语料是否报告了“%s”这一实体或关系？" % probe,
        "method": "在图谱节点标签与来源短引中做精确子串检索。",
        "status": status,
        "result": {"probe": probe, "matches": hits},
        "evidence": [],
        "uncertainty": (["没有找到该实体；图谱不据此补全或猜测。"]
                        if hits == 0 else []),
    }


def q_undetermined(graph, limit=15):
    """Report relations that the evidence does NOT let us assert.

    Three independent kinds are surfaced so a reader can see the boundary of the
    graph rather than only the edges that happened to be extracted:
    * entity pairs that co-occur in the same evidence sentence but have no explicit
      relation cue (plain co-occurrence is deliberately never promoted to an edge);
    * existing edges whose sentence is hedged (may / might / suggest ...);
    * edges whose endpoints could not be materialised, and cross-paper terms whose
      identity was deliberately not merged.
    """
    non_paper = [n for n in graph["nodes"] if n["type"] != "PAPER"]
    edges = graph["edges"]

    linked = set()
    for e in edges:
        linked.add((e["paper_id"], e["paragraph_id"], e["subject"], e["object"]))
        linked.add((e["paper_id"], e["paragraph_id"], e["object"], e["subject"]))

    groups = {}
    for n in non_paper:
        for s in n.get("sources", []):
            quote = s.get("quote") or ""
            if not quote:
                continue
            key = (s.get("paper_id"), str(s.get("paragraph_id")), quote)
            groups.setdefault(key, {})[n["id"]] = (n, s)

    cooccur = []
    seen = set()
    for (pid, para, quote), members in groups.items():
        ids = sorted(members)
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                a, b = ids[i], ids[j]
                na, sa = members[a]
                nb, sb = members[b]
                if na["canonical_key"] == nb["canonical_key"]:
                    continue
                if (pid, para, a, b) in linked or (pid, para, b, a) in linked:
                    continue
                sig = (pid, para, quote, a, b)
                if sig in seen:
                    continue
                seen.add(sig)
                cooccur.append({
                    "source_id": sa.get("source_id", ""),
                    "paper_id": pid,
                    "paragraph_id": para,
                    "locator": sa.get("locator", ""),
                    "subject_id": a, "subject_label": na["label"],
                    "subject_type": na["type"],
                    "object_id": b, "object_label": nb["label"],
                    "object_type": nb["type"],
                    "reason": "同句共现但无显式关系线索词，不能据此建立关系。",
                    "quote": quote,
                })
    cooccur.sort(key=lambda c: (c["paper_id"], c["paragraph_id"],
                                c["subject_label"], c["object_label"]))
    cooccur = cooccur[:limit]

    weak_edges = [
        {"id": e["id"], "type": e["type"], "subject_label": e["subject_label"],
         "object_label": e["object_label"], "cue": e["cue"],
         "source_id": e.get("source_id", ""), "paper_id": e["paper_id"],
         "paragraph_id": e["paragraph_id"], "locator": e.get("locator", ""),
         "quote": e["quote"]}
        for e in edges if e.get("evidence_strength") == "weak"
    ][:limit]
    unresolved = graph.get("unresolved_edges", [])[:limit]
    cross_sep = [
        {"canonical_key": n["canonical_key"], "type": n["type"],
         "papers": n["papers"], "basis": n["basis"], "reason": n["reason"]}
        for n in graph.get("not_merged", [])
    ][:limit]
    edge_conflicts = graph.get("edge_conflicts", [])[:limit]
    negated = graph.get("negated_relations", [])[:limit]

    total = (len(cooccur) + len(weak_edges) + len(unresolved) + len(cross_sep)
             + len(edge_conflicts) + len(negated))
    evidence = []
    for c in cooccur[:8]:
        evidence.append({
            "source_id": c.get("source_id", ""), "paper_id": c["paper_id"],
            "paragraph_id": c["paragraph_id"],
            "locator": c.get("locator", "%s#%s" % (c["paper_id"], c["paragraph_id"])),
            "quote": c["quote"],
            "note": "co-occurrence only: %s / %s" % (c["subject_label"], c["object_label"]),
        })
    for e in weak_edges[:8]:
        evidence.append({
            "source_id": e.get("source_id", ""), "paper_id": e["paper_id"],
            "paragraph_id": e["paragraph_id"],
            "locator": e.get("locator", "%s#%s" % (e["paper_id"], e["paragraph_id"])),
            "quote": e["quote"], "relation": e["type"],
            "subject": e["subject_label"], "object": e["object_label"],
            "note": "hedged relation (weak evidence), not a confirmed fact",
        })
    for c in edge_conflicts[:6]:
        for e in c.get("edges", [])[:2]:
            evidence.append({
                "source_id": e.get("source_id", ""), "paper_id": e.get("paper_id", ""),
                "paragraph_id": e.get("paragraph_id", ""),
                "locator": e.get("locator", ""), "quote": e.get("quote", ""),
                "relation": e.get("type", ""),
                "subject": c.get("subject_label", ""), "object": c.get("object_label", ""),
                "note": "conflicting relation evidence (%s)" % c.get("kind", ""),
            })
    for n in negated[:8]:
        evidence.append({
            "source_id": n.get("source_id", ""), "paper_id": n.get("paper_id", ""),
            "paragraph_id": n.get("paragraph_id", ""),
            "locator": n.get("locator", ""), "quote": n.get("quote", ""),
            "relation": n.get("type", ""),
            "subject": n.get("subject_canonical", ""),
            "object": n.get("object_canonical", ""),
            "note": "negated relation: not written as a positive edge",
        })

    uncertainty = []
    if cooccur:
        uncertainty.append("有 %d 组实体同句共现但无线索词，未建立关系。" % len(cooccur))
    if weak_edges:
        uncertainty.append("有 %d 条已建边所在句含 hedge 词，证据强度为 weak。" % len(weak_edges))
    if unresolved:
        uncertainty.append("有 %d 条候选边端点未能物化，未写入图谱。" % len(unresolved))
    if cross_sep:
        uncertainty.append("有 %d 组跨篇同名术语按规则未合并，跨篇关系无法确定。" % len(cross_sep))
    if edge_conflicts:
        uncertainty.append("有 %d 组关系证据互相冲突，已保留双方并标记，未强行择一。" % len(edge_conflicts))
    if negated:
        uncertainty.append("有 %d 条关系被原句否定（如 did not outperform），未写入正向边。" % len(negated))
    if not uncertainty:
        uncertainty.append("没有发现无法确定的关系；这不等于语料穷尽了所有关系。")

    return {
        "id": "Q7",
        "question": "哪些关系是证据无法确定的（共现、弱证据、端点缺失、跨篇同名未合并、证据冲突、否定）？",
        "method": ("按同一 evidence 短引对实体分组找出无连线共现；读取 evidence_strength=weak 的边、"
                   "unresolved_edges、not_merged 与 edge_conflicts 记录；这些都不写成事实。"),
        "status": "answered" if total else "no_result",
        "result": {
            "undetermined_total": total,
            "cooccurrence_without_cue_count": len(cooccur),
            "cooccurrence_without_cue": cooccur,
            "weak_edge_count": len(weak_edges),
            "weak_edges": weak_edges,
            "unresolved_edge_count": len(unresolved),
            "unresolved_edges": unresolved,
            "cross_paper_not_merged_count": len(cross_sep),
            "cross_paper_not_merged": cross_sep,
            "edge_conflict_count": len(edge_conflicts),
            "edge_conflicts": edge_conflicts,
            "negated_relation_count": len(negated),
            "negated_relations": negated,
        },
        "evidence": evidence,
        "uncertainty": uncertainty,
    }


def run_all(graph, papers, task_md="", case_obj=None):
    base = [
        q_cross_paper(graph, papers),
        q_relation(graph),
        q_neighborhood(graph),
        q_alignment(graph),
        q_conclusions(graph),
        q_no_result(graph),
        q_undetermined(graph),
    ]
    return base + task_queries(graph, task_md, case_obj)

# --------------------------------------------------------------------------
# Task-driven questions supplied by case.json / task.md
# --------------------------------------------------------------------------
_QUESTION_WORDS = (
    "what", "which", "who", "whom", "whose", "when", "where", "why", "how",
    "does", "do", "did", "is", "are", "can", "could", "should", "compare",
    "list", "summar", "describe", "explain",
)
_KW_STOP = {
    "the", "and", "for", "with", "from", "that", "this", "these", "those",
    "what", "which", "who", "whom", "whose", "when", "where", "why", "how",
    "does", "did", "are", "was", "were", "can", "could", "should", "would",
    "list", "give", "show", "explain", "describe", "summarize", "compare",
    "between", "according", "paper", "papers", "material", "materials",
    "study", "studies", "result", "results", "report", "reported",
}


def _collect_questions(task_md, case_obj):
    items = []
    if isinstance(case_obj, dict):
        for key in ("questions", "queries", "research_questions", "tasks", "qa"):
            val = case_obj.get(key)
            if isinstance(val, str):
                items.append(val)
            elif isinstance(val, list):
                for v in val:
                    if isinstance(v, str):
                        items.append(v)
                    elif isinstance(v, dict):
                        for k in ("question", "text", "query", "q", "title"):
                            if isinstance(v.get(k), str):
                                items.append(v[k])
                                break
    if task_md:
        for line in task_md.splitlines():
            line = line.strip()
            line = re.sub(r"^(?:[-*]|\d+[.)])\s+", "", line)
            if ("?" in line or "？" in line) and 8 <= len(line) <= 300:
                items.append(line)
    out, seen = [], set()
    for q in items:
        q = " ".join(q.split())
        if len(q) < 6 or q in seen:
            continue
        seen.add(q)
        out.append(q)
    return out[:4]


# Small, explicit Chinese -> English hints so a Chinese task.md can still drive
# queries against English paper text.  This is a translation lexicon, not a model.
_ZH_TERMS = {
    "准确率": ["accuracy"], "精度": ["accuracy", "precision"], "精确率": ["precision"],
    "召回率": ["recall"], "f1": ["f1"], "鲁棒性": ["stability"],
    "分类": ["classification"], "检测": ["detection"], "分割": ["segmentation"],
    "预测": ["prediction"], "识别": ["recognition"], "检索": ["retrieval"],
    "翻译": ["translation"], "摘要": ["summarization"], "对齐": ["alignment"],
    "问答": ["question answering"], "抽取": ["extraction"],
}
_ZH_TYPE_HINTS = {
    "方法": "METHOD", "模型": "METHOD", "算法": "METHOD",
    "材料": "MATERIAL", "样品": "MATERIAL",
    "任务": "TASK", "指标": "METRIC", "数据集": "DATASET",
    "结论": "CONCLUSION", "作者": "RESEARCHER", "研究者": "RESEARCHER",
}


def _zh_terms(question):
    out = []
    q = (question or "").lower()
    for zh, terms in _ZH_TERMS.items():
        if zh in q:
            for t in terms:
                if t not in out:
                    out.append(t)
    return out


def _zh_type_hints(question):
    q = question or ""
    return {typ for zh, typ in _ZH_TYPE_HINTS.items() if zh in q}


def _keywords(question):
    words = re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}", question)
    kws = []
    for w in words:
        lw = w.lower().strip("-")
        if lw in _KW_STOP or len(lw) < 3:
            continue
        if lw not in kws:
            kws.append(lw)
    for t in _zh_terms(question):
        if t not in kws:
            kws.append(t)
    return kws


def q_task_question(graph, question, index):
    nodes = {n["id"]: n for n in graph["nodes"]}
    edges = graph["edges"]
    kws = _keywords(question)
    type_hints = _zh_type_hints(question)
    matched = set()
    for n in graph["nodes"]:
        if n.get("type") == "PAPER":
            continue
        hay = " ".join([n.get("label", "")] + (n.get("aliases") or [])).lower()
        if (any(k in hay for k in kws)) or n.get("type") in type_hints:
            matched.add(n["id"])
    # also match via paragraph evidence containing the keywords
    if not matched and kws:
        for n in graph["nodes"]:
            for src in n.get("sources", []):
                if any(k in (src.get("quote") or "").lower() for k in kws):
                    matched.add(n["id"])
                    break
    matched_nodes = [nodes[i] for i in sorted(matched) if i in nodes]
    incident = [e for e in edges if e["subject"] in matched or e["object"] in matched]
    status = "answered" if matched_nodes else "no_result"
    if not kws and not type_hints:
        uncertainty = ["问题未能提取出可检索的英文关键词或实体类型；不做语义猜测，返回无结果。"]
    elif not matched_nodes:
        uncertainty = ["图谱中没有与该问题关键词匹配的实体；不据此补造答案。"]
    else:
        uncertainty = []
    return {
        "id": "Q%d" % index,
        "question": question,
        "method": ("从 case.json/task.md 读取显式问题，提取英文关键词/中文领域词/中文实体类型提示，与节点 label/aliases "
                   "及来源短引做匹配，再取匹配节点的入射边作为结果子图。"),
        "status": status,
        "result": {
            "keywords": kws,
            "type_hints": sorted(type_hints),
            "matched_node_count": len(matched_nodes),
            "matched_nodes": [
                {"id": n["id"], "type": n["type"], "label": n["label"],
                 "paper_ids": n["paper_ids"]}
                for n in matched_nodes[:20]
            ],
            "result_edges": [
                {"id": e["id"], "type": e["type"], "subject_label": e["subject_label"],
                 "object_label": e["object_label"], "paper_id": e["paper_id"],
                 "paragraph_id": e["paragraph_id"]}
                for e in incident[:30]
            ],
        },
        "evidence": _node_evidence(matched_nodes, 12) + _edge_evidence(incident, 12),
        "uncertainty": uncertainty,
    }


def task_queries(graph, task_md="", case_obj=None):
    questions = _collect_questions(task_md, case_obj)
    return [q_task_question(graph, q, 8 + i) for i, q in enumerate(questions)]


"""Orchestrate loading, extraction, alignment, queries, incremental log, export."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import platform
import re
import sys
import time
from collections import Counter

from . import __version__, loader
from .align import align
from .extract import PaperExtractor, build_lexicon
from .query import run_all


def _sha256_file(path):
    try:
        with open(path, "rb") as fh:
            h = hashlib.sha256()
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
            return h.hexdigest()
    except OSError:
        return ""


def _load_case_lexicon(input_dir, case_obj):
    candidates = []
    for name in ("entities.json", "lexicon.json"):
        candidates.append(os.path.join(input_dir, name))
    if isinstance(case_obj, dict):
        for key in ("lexicon", "entities", "entity_lexicon"):
            if isinstance(case_obj.get(key), (dict, list)):
                return case_obj[key]
            if isinstance(case_obj.get(key), str):
                candidates.insert(0, os.path.join(input_dir, case_obj[key]))
    for path in candidates:
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    return json.load(fh)
            except (OSError, ValueError):
                continue
    return None


def _case_id(case_obj, case_path):
    if isinstance(case_obj, dict):
        for key in ("case_id", "caseId", "id", "slug", "name"):
            val = case_obj.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return os.path.splitext(os.path.basename(case_path))[0]


def _incremental(papers, graph):
    """Incremental log computed from per-paper local concepts.

    A key introduced by the primary paper keeps its node id when later papers
    share it: merged concepts gain sources on the same node, generic / conflicting
    concepts stay separate.
    """
    edges = graph["edges"]
    local = graph.get("local", {})
    key_to_node = graph.get("key_to_node", {})
    prefix = []
    introduced = set()
    steps = []
    for paper in papers:
        pid = paper["paper_id"]
        prefix.append(pid)
        local_keys = set(local.get(pid, {}).keys())
        new_keys = local_keys - introduced
        shared_keys = local_keys & introduced
        new_node_ids = sorted({
            key_to_node.get((pid, k)) for k in new_keys if key_to_node.get((pid, k))})
        shared_node_ids = sorted({
            key_to_node.get((pid, k)) for k in shared_keys if key_to_node.get((pid, k))})
        step_merges = [
            {"canonical_key": d["canonical_key"], "basis": d["basis"],
             "node_id": d.get("node_id"), "papers": d["papers"]}
            for d in graph["merge_decisions"]
            if d["decision"] == "merged" and len(d["papers"]) > 1
            and pid in d["papers"] and set(d["papers"]) <= set(prefix)
        ]
        step_kept_separate = [
            {"canonical_key": n["canonical_key"], "basis": n["basis"],
             "papers": n["papers"], "reason": n["reason"]}
            for n in graph["not_merged"]
            if pid in n["papers"] and set(n["papers"]) <= set(prefix)
        ]
        step_conflicts = [
            c for c in graph["conflicts"]
            if pid in c["papers"] and set(c["papers"]) <= set(prefix)
        ]
        step_edges = [e for e in edges if e["paper_id"] == pid]
        introduced |= local_keys
        steps.append({
            "step": len(steps) + 1,
            "paper_id": pid,
            "source_id": paper["source_id"],
            "raw_file": paper.get("raw_file", ""),
            "new_concepts": sorted(new_keys)[:300],
            "new_node_ids": new_node_ids[:300],
            "new_node_count": len(new_node_ids),
            "concepts_shared_with_previous_papers": sorted(shared_keys)[:300],
            "shared_node_ids": shared_node_ids[:300],
            "merged_with_previous": step_merges,
            "kept_separate": step_kept_separate,
            "conflicts": step_conflicts,
            "edges_added": len(step_edges),
            "edges_added_ids": [e["id"] for e in step_edges],
            "cumulative_unique_concepts": len(introduced),
            "id_stability": ("此前步骤的节点编号保持不变；本篇只新增节点或向既有合并节点"
                             "追加来源，通用术语/同名冲突保持分离。"),
        })
    return {
        "policy": ("按论文顺序增量构建；节点 id 由类型+规范化名称哈希得到，"
                   "主论文节点在加入后续论文时编号不变。新增概念建新节点，"
                   "可核验的跨篇同一概念向既有节点追加来源，通用术语/同名冲突保持分离。"),
        "papers_processed": [p["paper_id"] for p in papers],
        "steps": steps,
    }


def _export(out_dir, graph, result):
    os.makedirs(out_dir, exist_ok=True)
    written = []

    def _write(name, text):
        path = os.path.join(out_dir, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        written.append(name)

    try:
        _write("graph.json", json.dumps(
            {"nodes": graph["nodes"], "edges": graph["edges"]},
            ensure_ascii=False, indent=2))
        # CSV nodes
        npath = os.path.join(out_dir, "nodes.csv")
        with open(npath, "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, escapechar="\\")
            w.writerow(["id", "type", "label", "paper_ids", "aliases", "degree", "mention_count"])
            for n in graph["nodes"]:
                w.writerow([n["id"], n["type"], n["label"], ";".join(n["paper_ids"]),
                            "|".join(n["aliases"]), n.get("degree", 0), n.get("mention_count", 0)])
        written.append("nodes.csv")
        epath = os.path.join(out_dir, "edges.csv")
        with open(epath, "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, escapechar="\\")
            w.writerow(["id", "type", "subject", "object", "paper_id", "source_id",
                        "paragraph_id", "condition", "strength", "quote"])
            for e in graph["edges"]:
                w.writerow([e["id"], e["type"], e["subject"], e["object"], e["paper_id"],
                            e["source_id"], e["paragraph_id"], e.get("condition", ""),
                            e.get("evidence_strength", ""), e["quote"]])
        written.append("edges.csv")
        # DOT
        dot = ["digraph literature_kg {", '  rankdir="LR";',
               '  node [shape=box, style="rounded", fontsize=10];']
        for n in graph["nodes"]:
            label = "%s\\n(%s)" % (n["label"].replace('"', "'")[:60], n["type"])
            dot.append('  "%s" [label="%s"];' % (n["id"], label))
        for e in graph["edges"]:
            dot.append('  "%s" -> "%s" [label="%s"];' % (
                e["subject"], e["object"], e["type"]))
        dot.append("}")
        _write("graph.dot", "\n".join(dot) + "\n")
        # Mermaid
        mm = ["graph LR"]
        for n in graph["nodes"]:
            label = "%s [%s]" % (n["label"].replace('"', "'")[:50], n["type"])
            mm.append('  %s["%s"]' % (n["id"], label))
        for e in graph["edges"]:
            mm.append('  %s -->|%s| %s' % (e["subject"], e["type"], e["object"]))
        _write("graph.mmd", "\n".join(mm) + "\n")
        _write("result.json", json.dumps(result, ensure_ascii=False, indent=2))
        # human-readable report
        lines = ["# Knowledge graph export", "",
                 "- case: %s" % result.get("case_id"),
                 "- status: %s" % result.get("status"),
                 "- nodes: %d" % len(graph["nodes"]),
                 "- edges: %d" % len(graph["edges"]),
                 "- queries: %d" % len(result.get("queries", [])), ""]
        for q in result.get("queries", []):
            lines.append("## %s %s" % (q["id"], q["question"]))
            lines.append("- status: %s" % q["status"])
            lines.append("- evidence rows: %d" % len(q.get("evidence", [])))
            lines.append("")
        _write("graph_report.md", "\n".join(lines))
    except OSError as exc:
        return {"written": written, "error": "export_failed:%s" % type(exc).__name__}
    return {"written": written}


_CONTRACT_ALIASES = {
    "case_id": "case_id", "id": "case_id",
    "status": "status", "run_status": "run_status",
    "answer": "reading_result", "result": "reading_result",
    "reading_result": "reading_result", "parsing_result": "reading_result",
    "graph": "graph", "knowledge_graph": "graph",
    "nodes": "entities", "entities": "entities",
    "edges": "relations", "relations": "relations",
    "queries": "queries", "query_results": "queries",
    "evidence": "evidence", "sources": "sources", "source_bindings": "sources",
    "uncertainty": "uncertainty", "limitations": "limitations",
    "status_reason": "run_status",
    "change_records": "change_records", "changes": "change_records",
    "incremental_update": "incremental_update",
    "alignment": "alignment", "merge_decisions": "alignment",
    "conflicts": "alignment", "not_merged": "alignment",
    "provenance": "provenance", "input_summary": "input_summary",
    "task": "task", "coverage": "coverage", "missing_fields": "missing_fields",
    "verification": "verification", "document_structure": "document_structure",
    "answers": "answers", "parse": "parse", "case_status": "case_status",
    "missing_information": "missing_information",
}


def _contract_key(name, result):
    """Return the exact result key for a contract field, or None if unknown.

    Only exact known names are accepted; we never infer semantics from a substring
    such as "page" or "table" in an unknown field name.
    """
    key = _CONTRACT_ALIASES.get(str(name).lower())
    if key and key in result:
        return key
    if name in result:
        return name
    return None


def _resolve_contract_field(name, result):
    key = _contract_key(name, result)
    if key is not None:
        return result[key]
    return {"available": False,
            "note": "字段 %s 未被本技能识别；未编造内容，请从 graph/queries/evidence 读取。" % name}


def _norm_text(text):
    return re.sub(r"\s+", " ", (text or "").replace("\u2026", "...")).strip().lower()


def _numbers(text):
    return re.findall(r"\d[\d,]*(?:\.\d+)?%?", text or "")


def _answer_entries(queries, paragraph_index, limit=40):
    answers = []
    for q in queries:
        if q.get("status") != "answered":
            continue
        for ev in (q.get("evidence") or [])[:8]:
            quote = ev.get("quote") or ""
            pid = ev.get("paragraph_id")
            if not quote or not pid:
                continue
            relation = ev.get("relation")
            subject = ev.get("subject")
            obj = ev.get("object")

            def _label(x):
                # A paper subject is sometimes shown as its DOI; keep the answer
                # free of source-id digits so number tracing checks content only.
                return "paper" if re.match(r"^10\.\d{4,9}/\S+$", x or "") else x

            subject, obj = _label(subject), _label(obj)
            if relation and subject and obj:
                value = "%s %s %s" % (subject, relation, obj)
            elif ev.get("node"):
                value = ev["node"]
            else:
                value = q.get("question", "")
            src = paragraph_index.get("%s#%s" % (ev.get("source_id"), pid), {})
            verified = _norm_text(quote.rstrip("\u2026")) in _norm_text(src.get("text", ""))
            nums_in_answer = _numbers(value)
            quote_numbers = _numbers(quote)
            traced = all(n in quote for n in nums_in_answer)
            answers.append({
                "field": "queries",
                "query_id": q.get("id"),
                "answer_kind": "evidence",
                "value": value,
                "page": None,
                "paragraph_id": pid,
                "locator": ev.get("locator") or "%s#%s" % (ev.get("source_id"), pid),
                "source_id": ev.get("source_id"),
                "quote": quote,
                "numbers_in_answer": nums_in_answer,
                "numbers_in_quote": quote_numbers,
                "quote_verbatim": verified,
                "numbers_traced": traced,
            })
            if len(answers) >= limit:
                return answers
    return answers


def _document_structure(papers, paragraph_index):
    structure = {
        "title": "", "authors": [], "abstract": [],
        "sections": [], "tables": [], "figures": [], "equations": [],
        "references": [], "headers_footers": [],
        "page": None,
        "position_basis": "paragraph_id_or_generated_block_id",
        "page_numbers_available": False,
        "note": "材料没有可核对的原 PDF 页码；locator 是段落 id / 生成的 PDF 文本块 id，不冒充页码。",
    }
    seen_sections = set()
    for i, paper in enumerate(papers):
        if i == 0:
            structure["title"] = paper.get("title", "")
            structure["authors"] = list(paper.get("authors") or [])
        is_pdf = str(paper.get("raw_file", "")).lower().endswith(".pdf")
        for para in paper.get("paragraphs", []):
            loc = "%s#%s" % (paper.get("source_id"), para.get("paragraph_id"))
            text_low = (para.get("text") or "").lstrip().lower()
            section = para.get("section") or ""
            if not section and is_pdf:
                section = "PDF text block %s" % para.get("paragraph_id")
            sec_low = section.lower()
            entry = {"locator": loc, "paragraph_id": para.get("paragraph_id"),
                     "page": None, "section": section}
            if "abstract" in sec_low or text_low.startswith("abstract"):
                structure["abstract"].append(entry)
            if section and section not in seen_sections:
                seen_sections.add(section)
                structure["sections"].append({"title": section, "locator": loc,
                                              "paragraph_id": para.get("paragraph_id"),
                                              "page": None})
            if "table" in sec_low or para.get("text", "").lstrip().lower().startswith("table "):
                structure["tables"].append({"caption": para.get("text", "")[:200],
                                            "locator": loc, "page": None})
            if "fig" in sec_low or para.get("text", "").lstrip().lower().startswith("figure "):
                structure["figures"].append({"caption": para.get("text", "")[:200],
                                             "locator": loc, "page": None})
            if "reference" in sec_low or text_low.startswith("references"):
                structure["references"].append({"locator": loc, "page": None})
            if "equation" in text_low or re.search(r"\(\d+\)\s*$", text_low):
                structure["equations"].append({"locator": loc, "page": None,
                                               "label": "equation"})
    return structure


def _contract_fields(case_obj, input_dir):
    spec = None
    if isinstance(case_obj, dict):
        for key in ("output_contract", "outputContract", "output_schema",
                    "outputSchema", "result_contract", "resultContract"):
            if case_obj.get(key):
                spec = case_obj[key]
                break
        resolution = case_obj.get("output_contract_resolution")
        if not spec and isinstance(resolution, (list, dict)):
            if isinstance(resolution, list):
                names = [r.get("field") for r in resolution if isinstance(r, dict)]
            else:
                names = resolution.get("fields") or resolution.get("field")
            if names:
                return [n for n in (names if isinstance(names, list) else [names])
                        if isinstance(n, str)]
    if spec is None:
        for name in ("output_contract.json", "output-contract.json",
                     "output_schema.json"):
            cand = os.path.join(input_dir, name)
            if os.path.exists(cand):
                try:
                    with open(cand, "r", encoding="utf-8") as fh:
                        spec = json.load(fh)
                    break
                except (OSError, ValueError):
                    spec = None
    fields = []
    if isinstance(spec, dict):
        if isinstance(spec.get("properties"), dict):
            fields = list(spec["properties"].keys())
        elif isinstance(spec.get("required"), list):
            fields = [f for f in spec["required"] if isinstance(f, str)]
        elif isinstance(spec.get("fields"), list):
            fields = [f for f in spec["fields"] if isinstance(f, str)]
        else:
            fields = [f for f in spec.keys() if isinstance(f, str)]
    elif isinstance(spec, list):
        fields = [f for f in spec if isinstance(f, str)]
    if not fields:
        fields = ["case_id", "status", "graph", "queries", "evidence", "uncertainty"]
    return fields


def build_result(case_path, out_dir=None, write_exports=True):
    started = time.time()
    loaded = loader.load_case(case_path)
    case_obj = loaded["case"]
    input_dir = loaded["input_dir"]
    papers = loaded["papers"]
    warnings = list(loaded["warnings"])
    extra_lex = _load_case_lexicon(input_dir, case_obj)
    lex = build_lexicon(extra_lex)

    extractors = [PaperExtractor(p, lex).run() for p in papers]
    graph = align(papers, extractors) if papers else {
        "nodes": [], "edges": [], "merge_decisions": [], "conflicts": [],
        "not_merged": [], "unresolved_edges": [], "edge_conflicts": [],
        "negated_relations": [], "key_to_node": {}, "local": {},
    }
    queries = run_all(graph, papers, loaded.get("task_md", ""), case_obj) if papers else []

    # ------------------------------------------------------------- status
    total_paras = sum(len(p.get("paragraphs", [])) for p in papers)
    generated_ids = sum(
        1 for p in papers for para in p.get("paragraphs", [])
        if para.get("id_source") != "source")
    if not papers:
        parse_status = "failed"
        status_reason = "输入目录没有可解析的论文材料。"
    elif total_paras == 0:
        parse_status = "partial"
        status_reason = "论文材料存在但没有可解析的正文段落。"
    else:
        parse_status = "ok"
        status_reason = "已解析全部材料、抽取带证据实体与关系并执行查询。"
    status = "success" if parse_status == "ok" and graph["edges"] else (
        "partial" if parse_status != "failed" else "failed")

    uncertainty = []
    limitations = []
    if generated_ids:
        uncertainty.append(
            "有 %d 个段落缺少源段落 ID，使用了生成的段落编号；这些编号不能当作组织方 JATS 段落 ID。" % generated_ids)
        limitations.append("部分 evidence.locator 的段落 ID 为生成值，已在 id_source 标注。")
    if loaded["manifest"]:
        uncertainty.append(
            "根 DOI/标题/作者仅归属于 corpus-manifest 中匹配到的那一篇论文；第二篇使用其自身元数据。")
        unmatched = [p["paper_id"] for p in papers
                     if p.get("manifest_matched") is False]
        if unmatched:
            uncertainty.append(
                "以下论文未能与 corpus-manifest 记录匹配：%s；其 DOI/作者可能缺失，未从别的记录硬套。"
                % ", ".join(unmatched))
    else:
        uncertainty.append("未找到 corpus-manifest.json，论文元数据可能来自正文或文件名，已标注来源。")
    for q in queries:
        for u in q.get("uncertainty", []):
            if u and u not in uncertainty:
                uncertainty.append(u)
    if graph["conflicts"]:
        limitations.append("存在 %d 组同名不同指的实体，已保留为不同节点。" % len(graph["conflicts"]))
    if graph["not_merged"]:
        limitations.append("存在 %d 组跨篇同名但按规则不合并的实体（通用术语/短名）。" % len(graph["not_merged"]))
    if graph.get("edge_conflicts"):
        limitations.append("存在 %d 组关系证据冲突（支持/矛盾、互称优于或数值不一致），已保留原始边并标记。" % len(graph["edge_conflicts"]))
        uncertainty.append("关系证据存在冲突，未强行择一；详见 alignment.edge_conflicts。")
    if graph.get("negated_relations"):
        limitations.append("存在 %d 条被否定的关系（如 “did not outperform”），未写入正向边。" % len(graph["negated_relations"]))
    if any(str(p.get("raw_file", "")).lower().endswith(".pdf") for p in papers):
        engines = sorted({p.get("pdf_engine") or "none" for p in papers
                          if str(p.get("raw_file", "")).lower().endswith(".pdf")})
        uncertainty.append(
            "PDF 文本由 %s 抽取；段落 ID 为生成的文本块编号，不是原 PDF 页码。"
            % "/".join(engines))
    limitations.append("位置使用输入提供的段落 ID，不推断 PDF 页码；无图像的像素或补充数据。")
    limitations.append("关系只覆盖带显式线索词的句子，未出现的关系统计为无法确定而非事实。")
    limitations.extend(warnings[:40])

    # -------------------------------------------------------------- inputs
    input_files = []
    seen_paths = set()
    for p in papers:
        path = p.get("input_path")
        if path and path not in seen_paths:
            seen_paths.add(path)
            input_files.append({
                "file": os.path.basename(path),
                "role": p.get("role", ""),
                "sha256": _sha256_file(path),
                "paragraphs": len(p.get("paragraphs", [])),
            })
    manifest_path = None
    for name in ("corpus-manifest.json", "corpus_manifest.json", "manifest.json"):
        cand = os.path.join(input_dir, name)
        if os.path.exists(cand):
            manifest_path = cand
            break
    if manifest_path:
        input_files.append({"file": os.path.basename(manifest_path), "role": "manifest",
                            "sha256": _sha256_file(manifest_path)})
    input_files.append({"file": os.path.basename(case_path), "role": "case",
                        "sha256": _sha256_file(case_path)})

    paper_summary = []
    for p in papers:
        paper_summary.append({
            "paper_id": p["paper_id"],
            "source_id": p["source_id"],
            "role": p.get("role", ""),
            "doi": p.get("doi", ""),
            "title": p.get("title", ""),
            "authors": p.get("authors", []),
            "license": p.get("license", ""),
            "raw_file": p.get("raw_file", ""),
            "paragraph_count": len(p.get("paragraphs", [])),
            "paragraph_id_sources": sorted({para.get("id_source", "source")
                                            for para in p.get("paragraphs", [])}),
            "manifest_matched": p.get("manifest_matched"),
            "pdf_engine": p.get("pdf_engine", ""),
            "position_basis": ("pdf_generated_block_id"
                               if str(p.get("raw_file", "")).lower().endswith(".pdf")
                               else "source_paragraph_id"),
        })

    source_index = {}
    paragraph_index = {}
    for p in papers:
        for para in p.get("paragraphs", []):
            paragraph_index["%s#%s" % (p["source_id"], para["paragraph_id"])] = {
                "source_id": p["source_id"],
                "paper_id": p["paper_id"],
                "paragraph_id": para["paragraph_id"],
                "id_source": para.get("id_source", "source"),
                "section": para.get("section", ""),
                "text": para["text"],
            }
    for n in graph["nodes"]:
        for s in n["sources"]:
            source_index.setdefault(s["source_id"], {
                "source_id": s["source_id"], "paper_id": s["paper_id"],
                "locator": s.get("locator", "")})

    type_counts = dict(sorted(Counter(n["type"] for n in graph["nodes"]).items()))
    relation_counts = dict(sorted(Counter(e["type"] for e in graph["edges"]).items()))

    required_entity_types = ["RESEARCHER", "MATERIAL", "METHOD", "TASK",
                             "METRIC", "CONCLUSION"]
    required_relation_types = ["USES", "USED_FOR", "BASED_ON", "OUTPERFORMS",
                               "COMPARES_WITH", "SUPPORTS", "CONTRADICTS",
                               "PROPOSES", "EVALUATES_WITH", "ACHIEVES"]
    missing_entity_types = [t for t in required_entity_types if t not in type_counts]
    missing_relation_types = [r for r in required_relation_types
                              if r not in relation_counts]
    coverage = {
        "required_entity_types": required_entity_types,
        "observed_entity_types": sorted(type_counts),
        "not_observed_entity_types": missing_entity_types,
        "required_relation_types": required_relation_types,
        "observed_relation_types": sorted(relation_counts),
        "not_observed_relation_types": missing_relation_types,
        "note": "未出现的类型按未报告处理，不补造；关系类型缺失只表示本批材料未出现该线索。",
    }
    if missing_entity_types:
        uncertainty.append(
            "本批材料未出现以下必需实体类型：%s；未据此补造节点。"
            % ", ".join(missing_entity_types))

    incremental = _incremental(papers, graph)

    task_md = loaded.get("task_md", "")
    result = {
        "skill": {"name": "lit-kg-evidence", "version": __version__},
        "case_id": _case_id(case_obj, case_path),
        "status": status,
        "run_status": {"status": status, "reason": status_reason},
        "parse": {"status": parse_status, "reason": status_reason,
                  "paragraphs_total": total_paras,
                  "papers_parsed": len(papers)},
        "case_status": "incomplete",
        "case_status_reason": "骨架：契约必填项尚未逐条通过证据校验。",
        "missing_information": [],
        "answers": [],
        "document_structure": {},
        "verification": [],
        "output_contract_resolution": {},
        "mirrored_fields": [],
        "task": {
            "task_md_present": bool(task_md),
            "task_md_sha256": hashlib.sha256(task_md.encode("utf-8", "replace")).hexdigest() if task_md else "",
            "task_excerpt": task_md[:600],
            "case_keys": sorted(case_obj.keys()) if isinstance(case_obj, dict) else [],
        },
        "input_summary": {
            "case_path": os.path.basename(case_path),
            "input_dir": os.path.basename(input_dir.rstrip(os.sep)) or ".",
            "files": input_files,
            "papers": paper_summary,
            "manifest_records": len(loaded.get("manifest", [])),
        },
        "reading_result": {
            "papers": paper_summary,
            "graph_stats": {
                "node_count": len(graph["nodes"]),
                "edge_count": len(graph["edges"]),
                "entity_type_counts": type_counts,
                "relation_type_counts": relation_counts,
                "merge_decision_count": len(graph["merge_decisions"]),
                "conflict_count": len(graph["conflicts"]),
                "not_merged_count": len(graph["not_merged"]),
                "unresolved_edge_count": len(graph["unresolved_edges"]),
                "edge_conflict_count": len(graph.get("edge_conflicts", [])),
                "negated_relation_count": len(graph.get("negated_relations", [])),
            },
            "coverage": coverage,
        },
        "coverage": coverage,
        "graph": {
            "nodes": graph["nodes"],
            "edges": graph["edges"],
            "schema": {
                "node_types": ["PAPER", "RESEARCHER", "MATERIAL", "METHOD",
                               "TASK", "METRIC", "DATASET", "CONCLUSION", "CONCEPT"],
                "relation_types": ["USES", "USED_FOR", "BASED_ON", "OUTPERFORMS",
                                   "COMPARES_WITH", "SUPPORTS", "CONTRADICTS", "PROPOSES",
                                   "EVALUATES_WITH", "ACHIEVES"],
                "evidence_fields": ["source_id", "paper_id", "paragraph_id",
                                    "locator", "quote", "id_source", "evidence_strength",
                                    "attribution", "condition", "cue", "voice"],
                "attribution_values": ["author_self", "reported_by_other",
                                       "paper_statement"],
            },
        },
        "entities": graph["nodes"],
        "relations": graph["edges"],
        "queries": queries,
        "sources": list(source_index.values()),
        "evidence": {
            "note": ("每个节点/边的来源均由 source_id + paragraph_id + 原文短引组成；"
                     "locator 形如 source_id#paragraph_id。paragraph_id 若 id_source=generated，"
                     "表示源文件未提供段落 ID，不能视为 JATS 段落 ID。"),
            "paragraph_index": paragraph_index,
            "source_files": input_files,
        },
        "alignment": {
            "merge_decisions": graph["merge_decisions"],
            "conflicts": graph["conflicts"],
            "not_merged": graph["not_merged"],
            "unresolved_edges": graph["unresolved_edges"],
            "edge_conflicts": graph.get("edge_conflicts", []),
            "negated_relations": graph.get("negated_relations", []),
        },
        "incremental_update": incremental,
        "uncertainty": uncertainty,
        "limitations": limitations,
        "change_records": incremental["steps"],
        "provenance": {
            "script": "src/reproduce.py",
            "pipeline_version": __version__,
            "python": platform.python_version(),
            "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "deterministic": True,
            "model_requests": 0,
            "elapsed_seconds": None,
        },
    }

    # Convenience top-level aliases so a contract that names these fields
    # directly finds them without digging into nested structures.
    result["answer"] = result["reading_result"]
    result["parsing_result"] = result["reading_result"]
    result["source_bindings"] = result["sources"]
    result["knowledge_graph"] = result["graph"]

    # ------------------------------ answers + document_structure (pre-contract)
    result["document_structure"] = _document_structure(papers, paragraph_index)
    result["answers"] = _answer_entries(queries, paragraph_index)

    # ------------------------------------------------- output_contract fill
    spec = None
    if isinstance(case_obj, dict):
        for key in ("output_contract", "outputContract", "output_schema",
                    "outputSchema", "result_contract", "resultContract"):
            if case_obj.get(key):
                spec = case_obj[key]
                break
    if spec is None:
        for name in ("output_contract.json", "output-contract.json",
                     "output_schema.json"):
            cand = os.path.join(input_dir, name)
            if os.path.exists(cand):
                try:
                    with open(cand, "r", encoding="utf-8") as fh:
                        spec = json.load(fh)
                    break
                except (OSError, ValueError):
                    spec = None
    fields = _contract_fields(case_obj, input_dir)
    deferred = {"case_status", "verification", "missing_information",
                "output_contract_resolution", "parse", "answers",
                "document_structure", "missing_fields"}
    filled = {}
    resolution = {}
    missing_fields = []
    missing_information = []
    for field in fields:
        value = _resolve_contract_field(field, result)
        key = _contract_key(field, result)
        unavailable = isinstance(value, dict) and value.get("available") is False
        empty = value is None or value == ""
        is_deferred = str(field).lower() in deferred
        filled_ok = is_deferred or (not unavailable and not empty)
        resolution[field] = {
            "field": field,
            "filled": bool(filled_ok),
            "source": ("result[%s]" % key) if key else None,
            "value_kind": type(value).__name__,
        }
        if not filled_ok:
            missing_fields.append(field)
            mi = {
                "field": field,
                "type": ("parse_failed" if parse_status == "failed"
                         else "not_reported_in_source"),
                "detail": ("合同必填字段 %s 无法从本批材料与抽取结果给出；未编造。"
                           % field),
            }
            missing_information.append(mi)
            resolution[field]["missing_information"] = mi
            value = {"available": False, "note": mi["detail"]}
        filled[field] = value
        if field not in result:
            result[field] = value
    result["output_contract"] = filled
    result["output_contract_spec"] = spec
    result["missing_fields"] = missing_fields
    result["missing_information"] = missing_information
    result["output_contract_resolution"] = resolution

    # --------------------------------------------------- verification (actual)
    answers = result["answers"]
    checks = []

    def _chk(name, ok, detail):
        checks.append({"check": name, "status": "pass" if ok else "fail",
                       "detail": detail})

    total_fields = len(fields)
    filled_n = sum(1 for f in fields if resolution[f]["filled"])
    _chk("required_fields_present", filled_n == total_fields,
         "filled=%d/%d" % (filled_n, total_fields))
    _chk("contract_coverage", total_fields > 0 and filled_n == total_fields,
         "%d/%d fields resolved" % (filled_n, total_fields))
    quote_checked = len(answers)
    quote_ok = sum(1 for a in answers if a["quote_verbatim"])
    _chk("quote_verbatim", quote_checked > 0 and quote_ok == quote_checked,
         "checked=%d verified=%d" % (quote_checked, quote_ok))
    num_checked = sum(1 for a in answers if a["numbers_in_answer"])
    num_ok = sum(1 for a in answers
                 if a["numbers_in_answer"] and a["numbers_traced"])
    _chk("number_provenance", num_checked == num_ok,
         "checked=%d verified=%d" % (num_checked, num_ok))
    loc_ok = sum(1 for a in answers if a["paragraph_id"] and a["locator"])
    _chk("locator_present", loc_ok == quote_checked,
         "with_locator=%d/%d" % (loc_ok, quote_checked))
    table_answers = [a for a in answers if a.get("answer_kind") == "table"]
    _chk("table_consistency",
         all(a.get("table_row_consistent") for a in table_answers),
         "%d table answer(s)" % len(table_answers))
    _chk("missing_information_declared",
         all(any(mi["field"] == f for mi in missing_information)
             for f in missing_fields),
         "missing=%d declared=%d" % (len(missing_fields),
                                     len(missing_information)))
    result["verification"] = checks
    all_checks_pass = all(c["status"] == "pass" for c in checks)

    # ------------------------------------------------------- case_status rule
    if parse_status == "failed":
        case_status = "failed"
        case_reason = "输入无法解析，合同必填项无法回答。"
    elif missing_information:
        case_status = "blocked"
        case_reason = "有合同必填项缺失：%s。" % ", ".join(missing_fields)
    elif not all_checks_pass:
        case_status = "incomplete"
        case_reason = "必填项已填，但有证据检查未通过。"
    else:
        case_status = "complete"
        case_reason = "全部必填项已填，且逐字引用/数字溯源等检查通过。"
    result["case_status"] = case_status
    result["case_status_reason"] = case_reason
    result["parse"]["status"] = parse_status
    legacy_status = ("success" if case_status == "complete"
                     else "failed" if case_status == "failed" else "partial")
    result["status"] = legacy_status
    result["run_status"] = {"status": legacy_status, "reason": case_reason}

    # Refresh deferred contract values now that they are final, and mirror keys.
    for field in fields:
        if str(field).lower() in deferred or str(field).lower() == "status":
            result["output_contract"][field] = _resolve_contract_field(field, result)
        if field not in result:
            result[field] = result["output_contract"][field]
    result["mirrored_fields"] = [f for f in fields if f in result]

    result["provenance"]["elapsed_seconds"] = round(time.time() - started, 4)

    if write_exports and out_dir:
        result["artifacts"] = _export(out_dir, graph, result)
    return result


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="Build an evidence-bound literature knowledge graph")
    parser.add_argument("--case", default="/input/case.json", help="path to case.json")
    parser.add_argument("--out", default="/app/output", help="output directory")
    parser.add_argument("--no-exports", action="store_true", help="only write result.json")
    args = parser.parse_args(argv)
    if not os.path.exists(args.case):
        reason = "未找到 case.json：%s。已写出失败结果。" % args.case
        print("WARNING: case file not found: %s" % args.case, file=sys.stderr)
        result = {
            "skill": {"name": "lit-kg-evidence", "version": __version__},
            "case_id": os.path.splitext(os.path.basename(args.case))[0] or "unknown",
            "status": "failed",
            "run_status": {"status": "failed", "reason": reason},
            "parse": {"status": "failed", "reason": reason,
                      "paragraphs_total": 0, "papers_parsed": 0},
            "case_status": "failed", "case_status_reason": reason,
            "missing_information": [], "answers": [], "document_structure": {},
            "verification": [], "output_contract_resolution": {},
            "mirrored_fields": [],
            "task": {"task_md_present": False}, "input_summary": {"files": [], "papers": []},
            "reading_result": {"papers": [], "graph_stats": {
                "node_count": 0, "edge_count": 0, "entity_type_counts": {},
                "relation_type_counts": {}, "merge_decision_count": 0,
                "conflict_count": 0, "not_merged_count": 0,
                "unresolved_edge_count": 0, "edge_conflict_count": 0}},
            "coverage": {"not_observed_entity_types": [], "note": "no papers parsed"},
            "graph": {"nodes": [], "edges": [], "schema": {}},
            "entities": [], "relations": [], "queries": [], "sources": [],
            "evidence": {"paragraph_index": {}},
            "alignment": {"merge_decisions": [], "conflicts": [], "not_merged": [],
                          "unresolved_edges": [], "edge_conflicts": []},
            "incremental_update": {"steps": []}, "uncertainty": [reason],
            "limitations": ["未找到 case.json，未读取任何材料。"],
            "change_records": [], "provenance": {"model_requests": 0},
            "output_contract": {}, "missing_fields": [],
        }
        os.makedirs(args.out, exist_ok=True)
        with open(os.path.join(args.out, "result.json"), "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
        print("case_id=%s status=failed nodes=0 edges=0 queries=0" % result["case_id"])
        return 0
    result = build_result(args.case, args.out, write_exports=not args.no_exports)
    os.makedirs(args.out, exist_ok=True)
    target = os.path.join(args.out, "result.json")
    if not os.path.exists(target) or not args.no_exports:
        with open(target, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
    stats = result["reading_result"]["graph_stats"]
    print("case_id=%s status=%s nodes=%d edges=%d queries=%d" % (
        result["case_id"], result["status"], stats["node_count"],
        stats["edge_count"], len(result["queries"])))
    print("result=%s" % target)
    return 0

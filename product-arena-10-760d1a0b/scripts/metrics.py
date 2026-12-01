#!/usr/bin/env python3
"""Compute reproducible quality metrics from two result.json files.

Usage:
    python scripts/metrics.py --a skill/result.json --b baseline/result.json --out comparison.json

All metrics are simple functions of the result JSON so anyone can recompute them.
"""

from __future__ import annotations

import argparse
import json
import re

REQUIRED_TYPES = {"RESEARCHER", "MATERIAL", "METHOD", "TASK", "METRIC", "CONCLUSION"}


def _norm(text):
    text = (text or "").lower()
    text = re.sub(r"[\u2010-\u2015]", "-", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _graph(result):
    g = result.get("graph") or {}
    nodes = g.get("nodes") or result.get("entities") or []
    edges = g.get("edges") or result.get("relations") or []
    return nodes, edges


def compute(result):
    nodes, edges = _graph(result)
    pidx = (result.get("evidence") or {}).get("paragraph_index") or {}
    non_paper = [n for n in nodes if n.get("type") != "PAPER"]
    types = {n.get("type") for n in non_paper}
    type_coverage = len(types & REQUIRED_TYPES) / float(len(REQUIRED_TYPES))

    nodes_with_evidence = 0
    for n in non_paper:
        srcs = n.get("sources") or []
        if any(s.get("source_id") and s.get("paragraph_id") and s.get("quote")
               for s in srcs):
            nodes_with_evidence += 1
    node_evidence_rate = (nodes_with_evidence / float(len(non_paper))) if non_paper else 0.0

    edges_with_evidence = 0
    verifiable = 0
    for e in edges:
        if e.get("source_id") and e.get("paragraph_id") and e.get("quote"):
            edges_with_evidence += 1
            key = "%s#%s" % (e.get("source_id"), e.get("paragraph_id"))
            para = pidx.get(key)
            if para and _norm(e["quote"]) and _norm(e["quote"]) in _norm(para.get("text", "")):
                verifiable += 1
    edge_evidence_rate = (edges_with_evidence / float(len(edges))) if edges else 0.0
    verifiable_edge_rate = (verifiable / float(len(edges))) if edges else 0.0

    alignment = result.get("alignment") or {}
    merge_decisions = alignment.get("merge_decisions") or []
    conflicts = alignment.get("conflicts") or []
    not_merged = alignment.get("not_merged") or []
    merged_nodes = [n for n in non_paper if len(n.get("paper_ids") or []) > 1]
    cross_paper_merged = len(merged_nodes)

    queries = result.get("queries") or []
    q_with_evidence = sum(1 for q in queries if q.get("evidence"))
    no_result_handled = any(q.get("status") == "no_result" for q in queries)

    labels = [(n.get("type"), _norm(n.get("label"))) for n in non_paper]
    duplicate_labels = len(labels) - len(set(labels))

    relation_types = {e.get("type") for e in edges}
    directed_cued = sum(
        1 for e in edges
        if e.get("direction") == "subject->object" and e.get("cue"))
    steps = (result.get("incremental_update") or {}).get("steps") or []

    def _has_subgraph(q):
        r = q.get("result") or {}
        for key in ("edges", "result_edges", "neighbors", "subgraph_nodes",
                    "matched_nodes", "cross_paper_merged_entities", "conclusions"):
            val = r.get(key)
            if isinstance(val, list) and val:
                return True
        return False

    queries_with_subgraph = sum(1 for q in queries if _has_subgraph(q))
    queries_with_uncertainty = sum(1 for q in queries if q.get("uncertainty"))
    undetermined_total = sum(
        int((q.get("result") or {}).get("undetermined_total") or 0) for q in queries)
    has_undetermined_query = any(
        "undetermined_total" in (q.get("result") or {}) for q in queries)
    attribution_edges = sum(1 for e in edges if e.get("attribution"))
    passive_edges = sum(1 for e in edges if e.get("voice") == "passive")
    edge_conflict_count = len(alignment.get("edge_conflicts") or [])
    negated_relation_count = len(alignment.get("negated_relations") or [])
    coverage = result.get("coverage") or {}
    not_observed_entity_types = len(coverage.get("not_observed_entity_types") or [])
    manifest_matched_papers = sum(
        1 for p in ((result.get("input_summary") or {}).get("papers") or [])
        if p.get("manifest_matched"))
    has_incremental_id_stability = any(s.get("id_stability") for s in steps)

    out = {
        "status": result.get("status"),
        "node_count": len(nodes),
        "non_paper_node_count": len(non_paper),
        "edge_count": len(edges),
        "entity_type_count": len(types),
        "required_type_coverage": round(type_coverage, 4),
        "node_evidence_rate": round(node_evidence_rate, 4),
        "edge_evidence_rate": round(edge_evidence_rate, 4),
        "verifiable_edge_rate": round(verifiable_edge_rate, 4),
        "alignment_record_count": len(merge_decisions) + len(conflicts) + len(not_merged),
        "merge_decision_count": len(merge_decisions),
        "conflict_count": len(conflicts),
        "not_merged_count": len(not_merged),
        "cross_paper_merged_nodes": cross_paper_merged,
        "query_count": len(queries),
        "queries_with_evidence": q_with_evidence,
        "queries_with_subgraph": queries_with_subgraph,
        "queries_with_uncertainty": queries_with_uncertainty,
        "has_at_least_3_queries": len(queries) >= 3,
        "has_undetermined_query": has_undetermined_query,
        "undetermined_total": undetermined_total,
        "no_result_handled": no_result_handled,
        "relation_type_count": len(relation_types),
        "directed_cued_edges": directed_cued,
        "cued_edge_rate": round((directed_cued / float(len(edges))) if edges else 0.0, 4),
        "undirected_cooccurrence_edges": sum(
            1 for e in edges if e.get("evidence_strength") == "cooccurrence"),
        "duplicate_label_count": duplicate_labels,
        "incremental_steps": len(steps),
        "has_incremental_id_stability": has_incremental_id_stability,
        "edge_conflict_count": edge_conflict_count,
        "negated_relation_count": negated_relation_count,
        "attribution_edges": attribution_edges,
        "passive_edges": passive_edges,
        "not_observed_entity_type_count": not_observed_entity_types,
        "manifest_matched_papers": manifest_matched_papers,
        "uncertainty_count": len(result.get("uncertainty") or []),
    }
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", required=True, help="skill result.json")
    ap.add_argument("--b", required=True, help="baseline result.json")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    with open(args.a, "r", encoding="utf-8") as fh:
        a = json.load(fh)
    with open(args.b, "r", encoding="utf-8") as fh:
        b = json.load(fh)
    ma, mb = compute(a), compute(b)
    keys = list(ma.keys())
    comparison = {
        "skill_result": args.a,
        "baseline_result": args.b,
        "skill": ma,
        "baseline": mb,
        "delta": {k: (round(ma[k] - mb[k], 4) if isinstance(ma[k], (int, float))
                      and isinstance(mb[k], (int, float)) else None) for k in keys},
    }
    text = json.dumps(comparison, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""A transparent LOCAL proxy baseline for the 'no-skill' condition.

This is NOT the platform's hidden baseline.  It is a deterministic script that
imitates a plain agent doing flat, per-sentence extraction with the same generic
surface lexicon but WITHOUT the skill's pipeline capabilities:

  * entities are keyed by (paper, exact surface), so aliases such as GO vs
    "graphene oxide" are never merged, even inside one paper;
  * relations are undirected RELATED_TO co-occurrence edges, not evidence-cued
    directed relations;
  * no cross-paper alignment, no conflict record, no incremental log;
  * one flat entity-listing query.

It exists only so RESULTS.md can show a reproducible same-input comparison with
a script the reader can run.  The official comparison is produced by the platform.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from kgraph import loader  # noqa: E402
from kgraph.extract import build_lexicon, split_sentences, _find_surface  # noqa: E402

STOP = {
    "The", "This", "These", "Those", "We", "Our", "Their", "In", "On", "For",
    "With", "And", "But", "However", "Although", "Therefore", "Results",
    "Methods", "Introduction", "Conclusion", "Figure", "Table", "Section",
    "Study", "Paper", "Article", "Author", "Data", "All", "No", "A", "An",
}


def _h(text):
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:12]


def _paragraph_mentions(text, lex):
    mentions = []
    taken = []
    for surface, (typ, _canon) in lex.items():
        for s, e, actual in _find_surface(text, surface):
            if any(not (e <= a or s >= b) for a, b in taken):
                continue
            taken.append((s, e))
            mentions.append({"start": s, "end": e, "surface": actual, "type": typ})
    for m in re.finditer(r"\b[A-Z][A-Za-z]{2,}\b", text):
        surface = m.group(0)
        if surface in STOP:
            continue
        s, e = m.start(), m.end()
        if any(not (e <= a or s >= b) for a, b in taken):
            continue
        taken.append((s, e))
        mentions.append({"start": s, "end": e, "surface": surface, "type": "MENTION"})
    mentions.sort(key=lambda m: m["start"])
    return mentions


def run(case_path, out_dir):
    loaded = loader.load_case(case_path)
    papers = loaded["papers"]
    lex = build_lexicon()
    nodes = {}
    edges = []
    seen_edge = set()
    for paper in papers:
        pid = paper["paper_id"]
        sid = paper["source_id"]
        for author in paper.get("authors") or []:
            nid = "n_" + _h(pid + "|RESEARCHER|" + author.lower())
            nodes.setdefault(nid, {
                "id": nid, "type": "RESEARCHER", "label": author,
                "aliases": [author], "paper_ids": [pid],
                "sources": [{"source_id": sid, "paper_id": pid,
                             "paragraph_id": "manifest", "locator": "manifest#" + sid,
                             "quote": author, "surface": author, "id_source": "manifest"}],
            })
        for para in paper.get("paragraphs", []):
            text = para["text"]
            mentions = _paragraph_mentions(text, lex)
            for sent_start, sent_end, sent in split_sentences(text):
                local = []
                for m in mentions:
                    if not (sent_start <= m["start"] < sent_end):
                        continue
                    surface = m["surface"]
                    nid = "n_" + _h(pid + "|" + m["type"] + "|" + surface.lower())
                    nodes.setdefault(nid, {
                        "id": nid, "type": m["type"], "label": surface,
                        "aliases": [surface], "paper_ids": [pid],
                        "sources": [{"source_id": sid, "paper_id": pid,
                                     "paragraph_id": para["paragraph_id"],
                                     "locator": "%s#%s" % (sid, para["paragraph_id"]),
                                     "quote": sent, "surface": surface,
                                     "id_source": para.get("id_source", "source")}],
                    })
                    if nid not in local:
                        local.append(nid)
                for i in range(len(local) - 1):
                    a, b = local[i], local[i + 1]
                    if a == b:
                        continue
                    key = (a, b, para["paragraph_id"], sent)
                    if key in seen_edge:
                        continue
                    seen_edge.add(key)
                    edges.append({
                        "id": "edge_" + _h("|".join(key)),
                        "type": "RELATED_TO", "subject": a, "object": b,
                        "subject_label": nodes[a]["label"],
                        "object_label": nodes[b]["label"],
                        "direction": "undirected", "cue": "",
                        "paper_id": pid, "source_id": sid,
                        "paragraph_id": para["paragraph_id"],
                        "locator": "%s#%s" % (sid, para["paragraph_id"]),
                        "quote": sent,
                        "id_source": para.get("id_source", "source"),
                        "evidence_strength": "cooccurrence",
                    })
    node_list = list(nodes.values())
    pidx = {}
    for paper in papers:
        for para in paper.get("paragraphs", []):
            pidx["%s#%s" % (paper["source_id"], para["paragraph_id"])] = {
                "source_id": paper["source_id"], "paper_id": paper["paper_id"],
                "paragraph_id": para["paragraph_id"],
                "id_source": para.get("id_source", "source"),
                "text": para["text"][:1200],
            }
    result = {
        "skill": {"name": "baseline-naive-local-proxy", "version": "0.2"},
        "case_id": str(loaded["case"].get("case_id") or "case"),
        "status": "success" if node_list else "partial",
        "run_status": {"status": "success" if node_list else "partial",
                       "reason": "local naive co-occurrence baseline"},
        "reading_result": {"graph_stats": {
            "node_count": len(node_list), "edge_count": len(edges),
            "entity_type_counts": {t: sum(1 for n in node_list if n["type"] == t)
                                   for t in sorted({n["type"] for n in node_list})},
            "relation_type_counts": {"RELATED_TO": len(edges)},
        }},
        "graph": {"nodes": node_list, "edges": edges},
        "entities": node_list,
        "relations": edges,
        "queries": [{
            "id": "Q1", "question": "列出所有实体。", "status": "answered",
            "result": {"entities": [n["label"] for n in node_list[:30]]},
            "evidence": [{"source_id": e["source_id"], "paragraph_id": e["paragraph_id"],
                          "locator": e["locator"], "quote": e["quote"]}
                         for e in edges[:20]],
            "uncertainty": [],
        }],
        "alignment": {"merge_decisions": [], "conflicts": [], "not_merged": []},
        "incremental_update": {"steps": [], "policy": "not implemented in baseline"},
        "uncertainty": [],
        "limitations": ["Local proxy baseline: exact-surface nodes, co-occurrence edges, "
                        "no alignment, no incremental update."],
        "change_records": [],
        "evidence": {"paragraph_index": pidx, "note": "baseline"},
        "provenance": {"generator": "scripts/baseline_naive.py", "deterministic": True},
    }
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    return result


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/tmp/kg_baseline")
    args = ap.parse_args(argv)
    if not os.path.exists(args.case):
        print("ERROR: case not found: %s" % args.case, file=sys.stderr)
        return 2
    r = run(args.case, args.out)
    gs = r["reading_result"]["graph_stats"]
    print("baseline case_id=%s nodes=%d edges=%d queries=%d" % (
        r["case_id"], gs["node_count"], gs["edge_count"], len(r["queries"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())

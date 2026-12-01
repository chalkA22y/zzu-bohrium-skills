"""Cross-paper entity alignment with explicit, auditable decisions.

Rules (deliberately conservative):
* Normalise case, whitespace, unicode dashes and punctuation before comparing.
* Merge across papers only when the normalised canonical form is identical and
  the term is not a generic scientific term (see lexicon.GENERIC_CROSS_PAPER).
* Same abbreviation used for two different expansions in different papers is a
  same-name conflict and must NOT be merged.
* A merge is always accompanied by the abbreviation definitions / source spans
  that justify it.
"""

from __future__ import annotations

import hashlib

from . import lexicon
from .extract import _quote, norm_key


def _hash(text: str, n: int = 12) -> str:
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:n]


def node_id_for(typ: str, canonical_key: str, paper_id=None):
    base = "ent_%s_%s" % (typ.lower(), _hash(typ + "|" + canonical_key))
    if paper_id:
        base += "_" + _hash(paper_id, 6)
    return base


def paper_node_id(source_id: str) -> str:
    return "paper_" + _hash(source_id)


def _source_from_mention(mention, locator_prefix=""):
    src = {
        "source_id": mention["source_id"],
        "paper_id": mention["paper_id"],
        "paragraph_id": mention["paragraph_id"],
        "section": mention.get("section", ""),
        "quote": _quote(mention.get("sentence") or mention.get("surface") or ""),
        "surface": mention.get("surface", ""),
        "id_source": mention.get("id_source", "source"),
        "evidence_strength": "strong" if mention.get("via") in (
            "lexicon", "abbreviation_definition", "chemical_formula") else "moderate",
    }
    if mention.get("value"):
        src["value"] = mention["value"]
    if mention.get("attribution"):
        src["attribution"] = mention["attribution"]
    if mention["paragraph_id"] == "manifest":
        src["locator"] = "corpus-manifest.json#" + str(mention["source_id"])
    else:
        src["locator"] = "%s#%s" % (mention["source_id"], mention["paragraph_id"])
    return src


def build_local_entities(papers, extractors):
    """{paper_id: {canonical_key: entity}} for non-PAPER entities."""
    local = {}
    for paper, ext in zip(papers, extractors):
        pid = paper["paper_id"]
        bucket = local.setdefault(pid, {})
        for mention in ext.mentions:
            if mention["type"] == "PAPER":
                continue
            key = mention["canonical_key"]
            ent = bucket.get(key)
            if ent is None:
                ent = {
                    "type": mention["type"],
                    "canonical": mention["canonical"],
                    "canonical_key": key,
                    "surfaces": set(),
                    "mentions": [],
                    "values": [],
                }
                bucket[key] = ent
            ent["surfaces"].add(mention["surface"])
            ent["mentions"].append(mention)
            if mention.get("value") and mention["value"] not in ent["values"]:
                ent["values"].append(mention["value"])
        # conclusions are never cross-paper merged; key already unique per sentence
        for con in ext.conclusions:
            bucket[con["canonical_key"]] = {
                "type": "CONCLUSION",
                "canonical": con["canonical"],
                "canonical_key": con["canonical_key"],
                "surfaces": {con["surface"]},
                "mentions": [con],
                "values": [],
                "conclusion": True,
            }
    return local


def _same_name_conflicts(local, extractors):
    """Find surface forms mapped to different canonical keys across papers."""
    surface_map = {}
    for paper, ext in zip(local.keys(), extractors):
        for alias in ext.aliases:
            surface = norm_key(alias["abbreviation"])
            if not surface:
                continue
            surface_map.setdefault(surface, {}).setdefault(
                norm_key(alias["expansion"]), []).append(paper)
        for mention in ext.mentions:
            if mention["type"] in ("PAPER", "RESEARCHER"):
                continue
            surface = norm_key(mention["surface"])
            if not surface:
                continue
            surface_map.setdefault(surface, {}).setdefault(
                mention["canonical_key"], []).append(paper)
    conflicts = []
    for surface, canon_map in surface_map.items():
        papers_for = {}
        for canon, plist in canon_map.items():
            for p in plist:
                papers_for.setdefault(p, set()).add(canon)
        if len(canon_map) > 1 and len(papers_for) > 1:
            # only call it a real conflict when different papers disagree
            all_canons = set(canon_map.keys())
            if len(all_canons) > 1:
                conflicts.append({
                    "kind": "SAME_NAME_DIFFERENT_REFERENT",
                    "surface": surface,
                    "canonical_candidates": sorted(all_canons),
                    "papers": sorted(papers_for.keys()),
                    "decision": "not_merged",
                    "reason": "同一缩写/表面形式在不同论文中展开为不同概念，合并会制造错误同一性。",
                })
    return conflicts


def _ambiguous_acronym(per_paper, paper_ids, mentions, key):
    """Short all-caps token with no expansion evidence across papers.

    A bare acronym like "ABC" appearing in two papers is not enough evidence that
    it is the same object.  Without a lexicon entry, an abbreviation definition or
    an inferred expansion, keep the two papers' nodes separate.
    """
    if len(paper_ids) < 2:
        return False
    canon = per_paper[paper_ids[0]].get("canonical") or ""
    if not (canon.isupper() and 2 <= len(canon) <= 6):
        return False
    known = {"lexicon", "abbreviation_definition", "abbreviation_use",
             "abbreviation_propagated", "acronym_inference", "chemical_formula",
             "corpus_manifest"}
    vias = {m.get("via") for m in mentions}
    return not (vias & known)


def align(papers, extractors):
    local = build_local_entities(papers, extractors)
    conflicts = _same_name_conflicts(local, extractors)
    conflict_keys = set()
    for c in conflicts:
        conflict_keys.update(c["canonical_candidates"])

    # group canonical keys across papers
    groups = {}
    for pid, bucket in local.items():
        for key, ent in bucket.items():
            groups.setdefault(key, {})[pid] = ent

    nodes = {}
    decisions = []
    not_merged = []
    paper_lookup = {p["paper_id"]: p for p in papers}
    key_to_node = {}  # (paper_id, key) -> node id

    for key, per_paper in sorted(groups.items()):
        types = sorted({e["type"] for e in per_paper.values()})
        paper_ids = sorted(per_paper.keys())
        mentions = [m for e in per_paper.values() for m in e["mentions"]]
        aliases = sorted({s for e in per_paper.values() for s in e["surfaces"]})
        values = sorted({v for e in per_paper.values() for v in e["values"]})
        sources = []
        seen_src = set()
        for m in mentions:
            src = _source_from_mention(m)
            sig = (src["source_id"], src["paragraph_id"], src["quote"], src["surface"])
            if sig in seen_src:
                continue
            seen_src.add(sig)
            sources.append(src)
        sources.sort(key=lambda s: (s["paper_id"], s["paragraph_id"], s["quote"]))

        decision = "merged"
        basis = ""
        reason = ""
        if len(paper_ids) == 1:
            decision = "single_paper"
            basis = "only_one_paper"
        elif len(types) > 1:
            decision = "not_merged"
            basis = "type_conflict"
            reason = "同一规范化名称在不同论文中被归为不同实体类型：%s。" % ", ".join(types)
        elif key in conflict_keys:
            decision = "not_merged"
            basis = "same_name_conflict"
            reason = "同名/同缩写在不同论文中指向不同展开，禁止合并。"
        elif _ambiguous_acronym(per_paper, paper_ids, mentions, key):
            decision = "not_merged"
            basis = "ambiguous_acronym_cross_paper"
            reason = ("短全大写缩写在两篇论文中都没有可核验的展开定义；同名缩写可能指向"
                      "不同对象，因此不合并，保留为按论文区分的节点。")
        elif key in lexicon.GENERIC_CROSS_PAPER:
            decision = "not_merged"
            basis = "generic_term_cross_paper"
            reason = ("通用术语跨篇出现不代表同一物理样品/模型实例/数据集/实验条件，"
                      "保留为按论文区分的节点。")
        elif len(key) < 3:
            decision = "not_merged"
            basis = "too_short"
            reason = "规范化名称过短，无法可靠判定同一性。"
        else:
            decision = "merged"
            shared_aliases = set()
            for pid, ent in per_paper.items():
                shared_aliases |= {norm_key(s) for s in ent["surfaces"]}
            ext_aliases = []
            for ext in extractors:
                for a in ext.aliases:
                    ext_aliases.append(a)
            has_abbrev = any(norm_key(a["expansion"]) == key for a in ext_aliases)
            basis = ("shared_abbreviation_expansion" if has_abbrev
                     else "same_normalised_canonical")
            reason = ("同一规范化名称在多篇论文中一致出现，且不属于通用术语、无同名词义冲突。"
                      if not has_abbrev else
                      "论文中的全称/缩写定义指向同一规范化名称，属于可核验的别名合并。")

        if decision == "merged":
            nid = node_id_for(types[0], key)
            node = nodes.get(nid)
            if node is None:
                node = {
                    "id": nid,
                    "type": types[0],
                    "label": per_paper[paper_ids[0]]["canonical"],
                    "canonical": per_paper[paper_ids[0]]["canonical"],
                    "canonical_key": key,
                    "aliases": [],
                    "paper_ids": [],
                    "sources": [],
                    "reported_values": [],
                    "mention_count": 0,
                }
                nodes[nid] = node
            node["aliases"] = sorted(set(node["aliases"]) | set(aliases))
            node["paper_ids"] = sorted(set(node["paper_ids"]) | set(paper_ids))
            node["sources"].extend(sources)
            node["reported_values"] = sorted(set(node["reported_values"]) | set(values))
            node["mention_count"] += len(mentions)
            for pid in paper_ids:
                key_to_node[(pid, key)] = nid
            decisions.append({
                "canonical_key": key,
                "type": types[0],
                "decision": "merged",
                "basis": basis,
                "papers": paper_ids,
                "node_id": nid,
                "aliases": aliases,
                "evidence": sources[:6],
                "reason": reason,
            })
        else:
            if decision == "single_paper":
                pid = paper_ids[0]
                nid = node_id_for(types[0], key)
                node = {
                    "id": nid,
                    "type": types[0],
                    "label": per_paper[pid]["canonical"],
                    "canonical": per_paper[pid]["canonical"],
                    "canonical_key": key,
                    "aliases": aliases,
                    "paper_ids": [pid],
                    "sources": sources,
                    "reported_values": values,
                    "mention_count": len(mentions),
                }
                if per_paper[pid].get("conclusion"):
                    node["attribution"] = per_paper[pid]["mentions"][0].get("attribution", "")
                nodes[nid] = node
                key_to_node[(pid, key)] = nid
            else:
                first_pid = paper_ids[0]
                for pid in paper_ids:
                    ent = per_paper[pid]
                    # Keep the first (primary) paper's node id stable across
                    # incremental runs; later papers get a per-paper id.
                    nid = (node_id_for(types[0] if types else ent["type"], key)
                           if pid == first_pid
                           else node_id_for(types[0] if types else ent["type"], key, pid))
                    node_sources = [s for s in sources if s["paper_id"] == pid]
                    node = {
                        "id": nid,
                        "type": ent["type"],
                        "label": ent["canonical"],
                        "canonical": ent["canonical"],
                        "canonical_key": key,
                        "aliases": sorted(ent["surfaces"]),
                        "paper_ids": [pid],
                        "sources": node_sources,
                    "reported_values": ent["values"],
                    "mention_count": len(ent["mentions"]),
                }
                    nodes[nid] = node
                    key_to_node[(pid, key)] = nid
                not_merged.append({
                    "canonical_key": key,
                    "type": types[0] if types else "",
                    "papers": paper_ids,
                    "basis": basis,
                    "reason": reason,
                    "node_ids": [
                        (node_id_for(types[0] if types else per_paper[p]["type"], key)
                         if p == paper_ids[0]
                         else node_id_for(types[0] if types else per_paper[p]["type"], key, p))
                        for p in paper_ids],
                })
                decisions.append({
                    "canonical_key": key,
                    "type": types[0] if types else "",
                    "decision": "not_merged",
                    "basis": basis,
                    "papers": paper_ids,
                    "node_ids": [
                        (node_id_for(types[0] if types else per_paper[p]["type"], key)
                         if p == paper_ids[0]
                         else node_id_for(types[0] if types else per_paper[p]["type"], key, p))
                        for p in paper_ids],
                    "aliases": aliases,
                    "evidence": sources[:6],
                    "reason": reason,
                })

    # ------------------------------------------------------------- paper nodes
    for paper in papers:
        nid = paper_node_id(paper["source_id"])
        authors = paper.get("authors") or []
        nodes[nid] = {
            "id": nid,
            "type": "PAPER",
            "label": paper.get("title") or paper["source_id"],
            "canonical": paper["source_id"],
            "canonical_key": "paper:" + paper["source_id"],
            "aliases": [paper.get("title") or ""] + authors,
            "paper_ids": [paper["paper_id"]],
            "sources": [{
                "source_id": paper["source_id"],
                "paper_id": paper["paper_id"],
                "paragraph_id": "manifest",
                "section": "metadata",
                "quote": (paper.get("title") or "") + (
                    " | authors: " + ", ".join(authors) if authors else ""),
                "surface": paper.get("title") or paper["source_id"],
                "id_source": "manifest",
                "locator": "corpus-manifest.json#" + str(paper["source_id"]),
                "evidence_strength": "strong",
            }],
            "reported_values": [],
            "mention_count": 1,
            "doi": paper.get("doi", ""),
            "authors": authors,
            "role": paper.get("role", ""),
            "raw_file": paper.get("raw_file", ""),
            "license": paper.get("license", ""),
        }
        key_to_node[(paper["paper_id"], "paper:" + paper["source_id"])] = nid

    # ---------------------------------------------------------------- edges
    edges = []
    seen = set()
    unresolved = []
    for paper, ext in zip(papers, extractors):
        pid = paper["paper_id"]
        for raw in ext.edges:
            subj_key = raw["subject_key"]
            obj_key = raw["object_key"]
            subj_id = key_to_node.get((pid, subj_key))
            obj_id = key_to_node.get((pid, obj_key))
            if not subj_id or not obj_id:
                unresolved.append({
                    "paper_id": pid,
                    "type": raw["type"],
                    "subject": raw["subject_canonical"],
                    "object": raw["object_canonical"],
                    "paragraph_id": raw["paragraph_id"],
                    "reason": "endpoint_not_materialised",
                })
                continue
            sig = (raw["type"], subj_id, obj_id, pid, raw["paragraph_id"], raw["quote"])
            if sig in seen:
                continue
            seen.add(sig)
            edge = {
                "id": "edge_" + _hash("|".join(map(str, sig))),
                "type": raw["type"],
                "subject": subj_id,
                "object": obj_id,
                "subject_label": raw["subject_canonical"],
                "object_label": raw["object_canonical"],
                "subject_type": raw["subject_type"],
                "object_type": raw["object_type"],
                "direction": "subject->object",
                "voice": raw.get("voice", "active"),
                "cue": raw["cue"],
                "condition": raw["condition"],
                "attribution": raw.get("attribution", ""),
                "paper_id": pid,
                "source_id": raw["source_id"],
                "paragraph_id": raw["paragraph_id"],
                "section": raw.get("section", ""),
                "quote": raw["quote"],
                "locator": "%s#%s" % (raw["source_id"], raw["paragraph_id"]),
                "id_source": raw.get("id_source", "source"),
                "evidence_strength": raw["evidence_strength"],
            }
            if raw.get("value"):
                edge["value"] = raw["value"]
            edges.append(edge)

    # degree + source dedupe
    for node in nodes.values():
        dedup = {}
        for s in node["sources"]:
            dedup[(s["source_id"], s["paragraph_id"], s["quote"], s["surface"])] = s
        node["sources"] = sorted(
            dedup.values(), key=lambda s: (s["paper_id"], str(s["paragraph_id"]), s["quote"]))
        node["mention_count"] = max(node["mention_count"], len(node["sources"]))
    deg = {nid: 0 for nid in nodes}
    for e in edges:
        deg[e["subject"]] = deg.get(e["subject"], 0) + 1
        deg[e["object"]] = deg.get(e["object"], 0) + 1
    for nid, d in deg.items():
        nodes[nid]["degree"] = d

    edges.sort(key=lambda e: (e["paper_id"], e["type"], e["subject"], e["object"]))
    for nid in nodes:
        nodes[nid]["aliases"] = sorted({a for a in nodes[nid]["aliases"] if a})
    node_list = sorted(nodes.values(), key=lambda n: (n["type"], n["label"], n["id"]))

    edge_conflicts = _edge_conflicts(edges, nodes)

    negated_relations = []
    seen_negated = set()
    for paper, ext in zip(papers, extractors):
        for n in getattr(ext, "negated", []):
            sig = (n["paper_id"], n["type"], norm_key(n["subject_canonical"]),
                   norm_key(n["object_canonical"]), n["paragraph_id"], n["quote"])
            if sig in seen_negated:
                continue
            seen_negated.add(sig)
            rec = dict(n)
            rec["locator"] = "%s#%s" % (n["source_id"], n["paragraph_id"])
            negated_relations.append(rec)
    negated_relations.sort(key=lambda n: (n["paper_id"], n["paragraph_id"],
                                          n["type"], n["subject_canonical"]))

    return {
        "nodes": node_list,
        "edges": edges,
        "merge_decisions": decisions,
        "conflicts": conflicts,
        "not_merged": not_merged,
        "unresolved_edges": unresolved,
        "edge_conflicts": edge_conflicts,
        "negated_relations": negated_relations,
        "key_to_node": key_to_node,
        "local": local,
    }


def _edge_conflicts(edges, nodes):
    """Surface relations whose evidence disagrees, instead of silently keeping both.

    Detected cases (all evidence-backed, never inferred):
    * the same ordered pair has both SUPPORTS and CONTRADICTS edges;
    * the same unordered pair has OUTPERFORMS edges in both directions;
    * the same ordered pair ACHIEVES two different reported values.
    """
    label = lambda nid: nodes.get(nid, {}).get("label", nid)
    by_pair = {}
    for e in edges:
        by_pair.setdefault((e["subject"], e["object"]), []).append(e)
    conflicts = []
    seen = set()

    def _add(kind, subj, obj, involved, reason):
        sig = (kind, subj, obj)
        if sig in seen:
            return
        seen.add(sig)
        conflicts.append({
            "kind": kind,
            "subject": subj, "subject_label": label(subj),
            "object": obj, "object_label": label(obj),
            "reason": reason,
            "edges": [
                {"id": e["id"], "type": e["type"], "paper_id": e["paper_id"],
                 "paragraph_id": e["paragraph_id"], "quote": e["quote"],
                 "value": e.get("value", "")}
                for e in involved
            ],
        })

    for (subj, obj), group in by_pair.items():
        types = {e["type"] for e in group}
        if "SUPPORTS" in types and "CONTRADICTS" in types:
            _add("SUPPORT_VS_CONTRADICT", subj, obj,
                 [e for e in group if e["type"] in ("SUPPORTS", "CONTRADICTS")],
                 "同一实体对同时有支持与矛盾的证据，无法据此判定，保留双方并标冲突。")
        made = [e for e in group if e["type"] == "ACHIEVES" and e.get("value")]
        values = {e["value"] for e in made}
        if len(values) > 1:
            _add("VALUE_MISMATCH", subj, obj, made,
                 "同一实体对报告了不同数值，未做跨篇合并或平均。")
    # reverse-direction OUTPERFORMS
    for (subj, obj), group in by_pair.items():
        if subj >= obj:
            continue
        reverse = by_pair.get((obj, subj), [])
        fwd_out = [e for e in group if e["type"] == "OUTPERFORMS"]
        rev_out = [e for e in reverse if e["type"] == "OUTPERFORMS"]
        if fwd_out and rev_out:
            _add("MUTUAL_OUTPERFORM", subj, obj, fwd_out + rev_out,
                 "同一实体对在两篇/两处互相声称优于对方，方向冲突，不做合并。")
    return conflicts

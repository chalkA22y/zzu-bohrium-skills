"""Deterministic analysis: facts, citation binding, grouping, gaps, contributions."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from textutil import (CONTRIBUTION_MARKERS, LIMITATION_MARKERS, PROBLEM_MARKERS,
                      first_informative_sentence, has_any, key_tokens, normalize_ws,
                      sentence_score, shorten, similarity, split_sentences, top_keywords)

NUM_CITE_RE = re.compile(r"\[(\d+(?:\s*[,;\-–]\s*\d+)*)\]")
AUTHOR_YEAR_RE = re.compile(
    r"\(([A-Z][A-Za-zÀ-ÖØ-öø-ÿ'\-]+(?:\s+(?:et\s+al\.?|and|&)(?:\s+[A-Za-zÀ-ÖØ-öø-ÿ'\-]+)?)?\s*,?\s*(?:19|20)\d{2}[a-z]?)\)"
)
NARRATIVE_CITE_RE = re.compile(
    r"([A-Z][A-Za-zÀ-ÖØ-öø-ÿ'\-]+(?:\s+(?:et\s+al\.?|and|&)(?:\s+[A-Za-zÀ-ÖØ-öø-ÿ'\-]+)?)?)\s*\((?:19|20)\d{2}[a-z]?\)"
)

ROUTE_LEXICON = [
    ("deep-learning", ["neural", "deep learning", "transformer", "cnn", "rnn", "lstm", "graph neural",
                        "gnn", "attention", "embedding", "representation learning", "diffusion model",
                        "大模型", "神经网络", "深度学习", "图神经"]),
    ("statistical-model", ["bayesian", "probabilistic", "statistical", "regression", "gaussian process",
                            "hidden markov", "maximum likelihood", "causal inference", "贝叶斯", "统计", "概率"]),
    ("optimization", ["optimization", "integer programming", "linear programming", "genetic algorithm",
                      "heuristic", "search", "reinforcement", "scheduling", "求解器", "优化", "启发式"]),
    ("theory-analysis", ["theoretical", "proof", "bound", "convergence", "complexity", "identifiability",
                          "guarantee", "理论", "证明", "收敛", "复杂度"]),
    ("empirical-benchmark", ["benchmark", "dataset", "empirical study", "evaluation", "survey of",
                              "comparison", "reproduc", "基准", "数据集", "实证", "评测"]),
    ("simulation-modeling", ["simulation", "finite element", "molecular dynamics", "monte carlo",
                              "numerical", "pde", "fluid", "仿真", "数值", "有限元"]),
    ("experimental", ["experiment", "assay", "in vitro", "in vivo", "clinical", "patient", "sample",
                      "spectroscopy", "microscopy", "实验", "临床", "样本"]),
    ("survey-review", ["survey", "review", "taxonomy", "overview", "综述", "回顾"]),
]

DIMENSIONS = ["problem", "method", "data_eval", "limitation"]


def detect_citation_markers(text: str) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    for m in NUM_CITE_RE.finditer(text or ""):
        out.append({"raw": m.group(0), "kind": "numeric", "value": m.group(1)})
    for m in AUTHOR_YEAR_RE.finditer(text or ""):
        out.append({"raw": m.group(0), "kind": "author-year", "value": m.group(1)})
    for m in NARRATIVE_CITE_RE.finditer(text or ""):
        out.append({"raw": m.group(0), "kind": "narrative", "value": m.group(1)})
    return out


def _fact_from_item(item: Any, idx: int) -> Optional[Dict[str, Any]]:
    if isinstance(item, str):
        text = normalize_ws(item)
        return {"text": text, "citations": [], "location": f"facts[{idx}]",
                "material_id": None, "kind": "explicit_fact"} if len(text) >= 12 else None
    if not isinstance(item, dict):
        text = normalize_ws(str(item))
        return {"text": text, "citations": [], "location": f"facts[{idx}]",
                "material_id": None, "kind": "explicit_fact"} if len(text) >= 12 else None
    text = ""
    for k in ("text", "claim", "statement", "fact", "content", "value", "finding", "result", "description"):
        if isinstance(item.get(k), str) and item[k].strip():
            text = normalize_ws(item[k])
            break
    if not text or len(text) < 12:
        return None
    cites = item.get("citations") or item.get("refs") or item.get("references") or item.get("sources") or []
    if isinstance(cites, str):
        cites = [cites]
    cite_ids = []
    for c in cites:
        if isinstance(c, dict):
            c = c.get("id") or c.get("ref_id") or c.get("doi") or c.get("title") or ""
        if c:
            cite_ids.append(str(c))
    loc = item.get("location") or item.get("page") or item.get("section") or f"facts[{idx}]"
    return {"text": text, "citations": cite_ids, "location": str(loc),
            "material_id": item.get("material_id"), "kind": "explicit_fact",
            "raw": item}


def build_facts(case: Dict[str, Any], max_sentences_per_material: int = 120) -> List[Dict[str, Any]]:
    facts: List[Dict[str, Any]] = []
    for i, item in enumerate(case.get("facts_raw", [])):
        f = _fact_from_item(item, i + 1)
        if f:
            facts.append(f)

    for m in case.get("materials", []):
        text = m.get("text") or ""
        if not text:
            continue
        sents = split_sentences(text)[:max_sentences_per_material]
        for j, s in enumerate(sents):
            if len(s) < 12:
                continue
            facts.append({
                "text": s,
                "citations": [],
                "location": f"{m.get('location') or m['id']} : sentence {j + 1}",
                "material_id": m["id"],
                "material_title": m.get("title"),
                "kind": "material_sentence",
            })

    # de-duplicate identical sentences, keep first
    seen = set()
    out = []
    for f in facts:
        k = re.sub(r"\s+", " ", f["text"].lower())[:300]
        if k and k not in seen:
            seen.add(k)
            out.append(f)
    counter = 1
    for f in out:
        f["id"] = f"F{counter}"
        counter += 1 // 1  # noqa: keep simple
        counter = counter
        f.setdefault("explicit_citations", detect_citation_markers(f["text"]))
    for idx, f in enumerate(out, start=1):
        f["id"] = f"F{idx}"
    return out


def _author_last(authors: str) -> str:
    if not authors:
        return ""
    first = re.split(r";|,| and | & ", authors)[0].strip()
    parts = first.split()
    return parts[-1] if parts else first


def _author_year_label(ref: Dict[str, Any]) -> str:
    last = _author_last(ref.get("authors", ""))
    year = ref.get("year") or "n.d."
    if not last:
        return f"Anon., {year}"
    many = "," in (ref.get("authors") or "") or "et al" in (ref.get("authors") or "") or " and " in (ref.get("authors") or "")
    return f"{last} et al., {year}" if many else f"{last}, {year}"


def reference_numbering(refs: Sequence[Dict[str, Any]], citations_in_order: Sequence[List[str]]) -> Dict[str, int]:
    """Numeric labels assigned by citation order, then remaining refs in library order."""
    order: List[str] = []
    seen = set()
    for group in citations_in_order:
        for rid in group:
            if rid in {r["id"] for r in refs} and rid not in seen:
                seen.add(rid)
                order.append(rid)
    for r in refs:
        if r["id"] not in seen:
            seen.add(r["id"])
            order.append(r["id"])
    return {rid: i + 1 for i, rid in enumerate(order)}


def format_citation(ids: Sequence[str], style: str, refs_by_id: Dict[str, Dict[str, Any]],
                    numbering: Dict[str, int]) -> str:
    ids = [i for i in ids if i in refs_by_id]
    if not ids:
        return ""
    style_l = (style or "").lower()
    author_year = any(k in style_l for k in ("apa", "harvard", "author", "chicago", "mla", "author-year"))
    if author_year:
        labels = [_author_year_label(refs_by_id[i]) for i in ids]
        return "(" + "; ".join(labels) + ")"
    nums = sorted(numbering.get(i, 0) for i in ids)
    # compress consecutive ranges
    parts: List[str] = []
    i = 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        if j - i >= 2:
            parts.append(f"{nums[i]}-{nums[j]}")
        else:
            parts.extend(str(n) for n in nums[i:j + 1])
        i = j + 1
    return "[" + ",".join(parts) + "]"


def _canonical_route(ref: Dict[str, Any]) -> str:
    hay = " ".join([ref.get("method", ""), " ".join(ref.get("tags") or []),
                    ref.get("title", ""), ref.get("abstract", ""), ref.get("notes", "")]).lower()
    for name, kws in ROUTE_LEXICON:
        if any(k in hay for k in kws):
            return name
    return ""


def _route_for_ref(ref: Dict[str, Any]) -> str:
    if ref.get("method"):
        ref["route_basis"] = "explicit method/route field in reference metadata"
        return shorten(ref["method"], 60)
    tags = ref.get("tags") or []
    if tags:
        ref["route_basis"] = "first supplied tag/keyword"
        return shorten(str(tags[0]), 60)
    canon = _canonical_route(ref)
    if canon:
        ref["route_basis"] = "canonical method-route lexicon match on title/abstract/tags"
        return canon
    toks = [t for t in key_tokens(ref.get("title", "")) if len(t) > 3]
    if toks:
        ref["route_basis"] = "title keyword fallback"
        return toks[0]
    ref["route_basis"] = "unclassified"
    return "unclassified"


def _group_basis(members: Sequence[Dict[str, Any]]) -> str:
    bases = [m.get("route_basis", "unknown") for m in members]
    unique = list(dict.fromkeys(bases))
    return unique[0] if len(unique) == 1 else "mixed: " + "; ".join(unique)


def group_references(refs: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    for r in refs:
        r["route"] = _route_for_ref(r)
    groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in refs:
        groups[r["route"]].append(r)
    # If every supplied route is a singleton, fall back to broader canonical
    # method routes so that the section still supports comparison.
    if len(groups) > 3 and len(groups) > len(refs) // 2:
        canon_groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for r in refs:
            c = _canonical_route(r)
            if c:
                canon_groups[c].append(r)
        if len(canon_groups) >= 2 and len(canon_groups) < len(groups):
            groups = canon_groups
            for r in refs:
                r["route"] = _canonical_route(r) or r["route"]
                r["route_basis"] = "canonical method-route lexicon fallback (singleton regroup)"
    out = []
    for name, members in groups.items():
        out.append({"route": name, "members": members, "size": len(members),
                    "basis": _group_basis(members)})
    out.sort(key=lambda g: (-g["size"], g["route"]))
    return out


def bind_citations(facts: Sequence[Dict[str, Any]], refs: Sequence[Dict[str, Any]],
                   raw_case: Dict[str, Any]) -> Dict[str, Any]:
    by_num: Dict[str, Dict[str, Any]] = {}
    by_author_year: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in refs:
        by_author_year[_author_year_label(r).lower()].append(r)
        by_author_year[f"{_author_last(r.get('authors','')).lower()}, {r.get('year','')}".lower()].append(r)
        by_author_year[f"{_author_last(r.get('authors','')).lower()} et al., {r.get('year','')}".lower()].append(r)

    # numeric markers refer to case-level reference ordering if present
    for i, r in enumerate(refs, start=1):
        by_num[str(i)] = r

    explicit_map: Dict[str, str] = {}
    for r in refs:
        for key in ("id", "doi", "title"):
            v = str(r.get(key) or "").strip().lower()
            if v:
                explicit_map[v] = r["id"]

    def resolve(token: str) -> List[str]:
        t = token.strip().strip("[]()").lower()
        if t in by_num:
            return [by_num[t]["id"]]
        if t in explicit_map:
            return [explicit_map[t]]
        if t in by_author_year:
            return [r["id"] for r in by_author_year[t]]
        # fuzzy author-year
        for key, rs in by_author_year.items():
            if t and (t in key or key.split(",")[0] in t):
                return [r["id"] for r in rs]
        return []

    unmatched_markers: List[Dict[str, str]] = []
    bindings: Dict[str, List[str]] = {}
    match_basis: Dict[str, str] = {}

    for f in facts:
        ids: List[str] = []
        basis = None
        for c in f.get("explicit_citations", []):
            resolved = resolve(c["value"])
            if resolved:
                ids.extend(resolved)
                basis = "explicit citation marker in source"
            else:
                unmatched_markers.append({"fact_id": f["id"], "marker": c["raw"],
                                          "location": f["location"]})
        for c in f.get("citations", []):
            resolved = resolve(str(c))
            if resolved:
                ids.extend(resolved)
                basis = "explicit citation field in structured fact"
        if not ids and refs:
            # lexical fallback: compare fact text to reference metadata
            scored = []
            for r in refs:
                base = " ".join([r.get("title", ""), r.get("abstract", ""), r.get("notes", ""),
                                 " ".join(r.get("tags") or [])])
                sim = similarity(f["text"], base)
                if sim >= 0.26:
                    scored.append((sim, r["id"]))
            scored.sort(reverse=True)
            if scored:
                top = scored[0][0]
                ids = [rid for s, rid in scored if s >= max(0.26, top - 0.06)][:3]
                basis = f"lexical similarity to reference metadata (top={top:.2f})"
        ids = list(dict.fromkeys(ids))
        bindings[f["id"]] = ids
        f["bound_refs"] = ids
        if ids:
            match_basis[f["id"]] = basis or "citation match"
    return {"bindings": bindings, "basis": match_basis, "unmatched_markers": unmatched_markers}


def _evidence_units(case: Dict[str, Any], facts: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    units: List[Dict[str, Any]] = []
    n = 1
    for kind, items in (("figure", case.get("figures", [])), ("table", case.get("tables", []))):
        for it in items:
            if isinstance(it, dict):
                label = it.get("label") or it.get("id") or it.get("name") or f"{kind} {n}"
                text = " ".join(str(it.get(k, "")) for k in ("title", "caption", "text", "description", "summary"))
            else:
                label = f"{kind} {n}"
                text = str(it)
            units.append({"id": f"E{n}", "kind": kind, "label": str(label),
                          "text": normalize_ws(text), "location": str(label)})
            n += 1
    # result-like sentences from materials count as checkable evidence too
    result_markers = ["we show", "we find", "we observe", "results show", "result shows",
                      "reduces", "increases", "improves", "outperforms", "ablation",
                      "expected calibration error", "mean absolute error", "p <", "p=",
                      "shows that", "demonstrates that", "证明", "表明", "结果", "提升", "降低"]
    for f in facts:
        if f.get("kind") != "material_sentence":
            continue
        text = f.get("text", "")
        if 30 <= len(text) <= 420 and has_any(text, result_markers):
            units.append({"id": f"E{n}", "kind": "result",
                          "label": f"reported result {f['id']}",
                          "text": normalize_ws(text), "location": f["location"]})
            n += 1
        if n > 40:
            break
    # method-like sentences from materials let method contributions align to the
    # actual described method, not only to figures/tables/results.
    method_markers = ["we propose", "we present", "we introduce", "we design",
                      "we develop", "our method", "our model", "the proposed",
                      "we train", "we build", "architecture", "framework",
                      "我们提出", "本文提出", "所提方法", "模型结构", "方法"]
    for f in facts:
        if f.get("kind") != "material_sentence":
            continue
        text = f.get("text", "")
        if 30 <= len(text) <= 500 and has_any(text, method_markers):
            units.append({"id": f"E{n}", "kind": "method",
                          "label": f"method statement {f['id']}",
                          "text": normalize_ws(text), "location": f["location"]})
            n += 1
        if n > 60:
            break
    return units


def derive_gaps(case: Dict[str, Any], facts: Sequence[Dict[str, Any]],
                refs: Sequence[Dict[str, Any]], contributions: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    gaps: List[Dict[str, Any]] = []
    # 1) explicit gaps supplied by the case
    for i, g in enumerate(case.get("gaps_raw", [])):
        gaps.append({
            "id": f"G{i+1}",
            "statement": g,
            "basis": "explicit gap supplied in case input",
            "evidence_refs": [],
            "source_locations": [],
            "linked_contributions": [],
            "confidence": "high",
        })

    explicit_texts = [g["statement"] for g in gaps]
    # 2) limitations stated in reference metadata / abstracts / notes
    limitation_units: List[Dict[str, Any]] = []
    for r in refs:
        texts = []
        if r.get("limitations"):
            texts.append((r["limitations"], "reference.limitations field"))
        for field in ("abstract", "notes"):
            for s in split_sentences(r.get(field) or ""):
                if has_any(s, LIMITATION_MARKERS) and len(s) > 30:
                    texts.append((s, f"reference.{field}"))
        for text, loc in texts:
            limitation_units.append({"ref": r["id"], "text": normalize_ws(text), "location": loc})

    # merge nearly identical limitations and keep citations
    used = set()
    for idx, lu in enumerate(limitation_units):
        if idx in used:
            continue
        group = [lu]
        used.add(idx)
        for jdx in range(idx + 1, len(limitation_units)):
            if jdx in used:
                continue
            if similarity(lu["text"], limitation_units[jdx]["text"]) >= 0.42:
                group.append(limitation_units[jdx])
                used.add(jdx)
        ref_ids = sorted({g["ref"] for g in group})
        stmt = group[0]["text"]
        if any(similarity(stmt, ex) >= 0.6 for ex in explicit_texts):
            continue
        gid = f"G{len(gaps) + 1}"
        if len(ref_ids) > 1:
            stmt = f"A recurring limitation across the cited work is: {stmt}"
        gaps.append({
            "id": gid,
            "statement": stmt,
            "basis": "derived from limitation statements in cited reference metadata",
            "evidence_refs": ref_ids,
            "source_locations": sorted({g["location"] for g in group}),
            "linked_contributions": [],
            "confidence": "medium" if len(ref_ids) == 1 else "high",
        })

    # keep the most strongly supported derived gaps when there are many
    explicit_count = sum(1 for g in gaps if g["basis"].startswith("explicit"))
    if len(gaps) - explicit_count > 5:
        explicit = [g for g in gaps if g["basis"].startswith("explicit")]
        derived = [g for g in gaps if not g["basis"].startswith("explicit")]
        derived.sort(key=lambda g: (-len(g.get("evidence_refs", [])), g["id"]))
        gaps = explicit + derived[:5]

    # 3) fallback: honest statement that no gap evidence was supplied
    if not gaps:
        gaps.append({
            "id": "G1",
            "statement": "No explicit research gap or limitation statement was present in the supplied reference metadata; the gap must be confirmed by the author against the cited full texts.",
            "basis": "no gap evidence in input (flagged, not invented)",
            "evidence_refs": [],
            "source_locations": [],
            "linked_contributions": [],
            "confidence": "low",
            "needs_human_confirmation": True,
        })

    # link gaps to contributions by lexical overlap
    for g in gaps:
        links = []
        for c in contributions:
            if similarity(g["statement"], c.get("text", "")) >= 0.10:
                links.append(c["id"])
        g["linked_contributions"] = links
    return gaps


def build_contributions(case: Dict[str, Any], facts: Sequence[Dict[str, Any]],
                        evidence_units: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    raw = list(case.get("contributions_raw", []))
    source = "explicit contributions in case input"
    if not raw:
        # pull contribution-like sentences from materials, prefixed by contribution sections
        candidates = []
        for f in facts:
            if has_any(f["text"], CONTRIBUTION_MARKERS) and 30 <= len(f["text"]) <= 500:
                candidates.append(f["text"])
        raw = candidates[:6]
        source = "extracted from contribution-like sentences in materials (author confirmation advised)"

    out = []
    for i, text in enumerate(raw, start=1):
        text = normalize_ws(str(text))
        if not text:
            continue
        aligned = []
        for e in evidence_units:
            label_hit = bool(e["label"] and e["label"].lower() in text.lower())
            if label_hit or similarity(text, e["text"]) >= 0.25:
                aligned.append(e["id"])
        out.append({
            "id": f"C{i}",
            "text": text,
            "source": source,
            "evidence_units": aligned,
            "alignment_status": "aligned to supplied figure/table/result/method" if aligned else "no explicit figure/table/result/method found in input",
            "needs_human_confirmation": not aligned,
        })
    if not out:
        out.append({
            "id": "C1",
            "text": "No contribution statement was supplied; please state the paper's concrete contributions.",
            "source": "missing contribution input (flagged, not invented)",
            "evidence_units": [],
            "alignment_status": "missing input",
            "needs_human_confirmation": True,
        })
    return out


def select_background_facts(facts: Sequence[Dict[str, Any]], instructions: str,
                            limit: int = 5,
                            allowed_material_ids: Optional[Sequence[str]] = None) -> List[Dict[str, Any]]:
    terms = key_tokens(instructions)[:80]
    scored = []
    n = len(facts)
    allowed = set(allowed_material_ids) if allowed_material_ids else None
    for i, f in enumerate(facts):
        if allowed is not None and f.get("material_id") and f["material_id"] not in allowed:
            continue
        if f.get("kind") == "explicit_fact":
            bonus = 0.5
        else:
            bonus = 0.0
        s = sentence_score(f["text"], terms, i, n) + bonus
        mtitle = (f.get("material_title") or "").lower()
        if has_any(mtitle, ["background", "introduction", "motivation", "related"]):
            s += 1.0
        if has_any(mtitle, ["result", "method", "experiment", "ablation"]):
            s -= 1.0
        # prefer non-result, non-method sentences for background
        if has_any(f["text"], ["we propose", "our method", "our model", "the proposed model",
                               "experiment shows", "experiments show", "table ", "figure ",
                               "we evaluate", "we show", "ablation", "reduces", "improves",
                               "outperform", "results show", "on the scaffold split",
                               "is trained", "trained with", "we train", "auxiliary objective",
                               "temperature-scaled", "the model is", "our experiments"]):
            s -= 1.8
        if has_any(f["text"], ["background", "motivat", "challenge", "remains", "gap", "problem"]):
            s += 0.7
        scored.append((s, i, f))
    scored.sort(key=lambda x: (-x[0], x[1]))
    chosen = []
    used_materials = Counter()
    # Supplied explicit facts are authoritative; take them first, then fill from
    # material sentences. This keeps key explicit claims in the background.
    pools = ([x for x in scored if x[2].get("kind") == "explicit_fact"],
             [x for x in scored if x[2].get("kind") != "explicit_fact"])
    for pool in pools:
        for s, i, f in pool:
            if len(chosen) >= limit:
                break
            mid = f.get("material_id") or "explicit"
            if used_materials[mid] >= 2:
                continue
            if any(similarity(f["text"], c["text"]) > 0.75 for c in chosen):
                continue
            chosen.append(f)
            used_materials[mid] += 1
        if len(chosen) >= limit:
            break
    chosen.sort(key=lambda f: (f.get("material_id") or "", f["id"]))
    return chosen


def _background_material_ids(case: Dict[str, Any]) -> Optional[List[str]]:
    markers = ["background", "introduction", "intro", "abstract", "motivation", "related", "背景", "引言"]
    ids = []
    for m in case.get("materials", []):
        title = (m.get("title") or "").lower()
        if has_any(title, markers):
            ids.append(m["id"])
    return ids or None


def _enrich_reference_fields(refs: Sequence[Dict[str, Any]]) -> None:
    """Fill a missing `limitations` field from an explicit limitation sentence in
    supplied notes/abstract, so comparisons work for BibTeX-style records too."""
    for r in refs:
        if r.get("limitations"):
            continue
        for field in ("notes", "abstract"):
            for s in split_sentences(r.get(field) or ""):
                if len(s) >= 20 and has_any(s, LIMITATION_MARKERS):
                    r["limitations"] = normalize_ws(s)
                    r["limitations_basis"] = f"{field} limitation sentence"
                    break
            if r.get("limitations"):
                break


def build_analysis(case: Dict[str, Any]) -> Dict[str, Any]:
    facts = build_facts(case)
    refs = [dict(r) for r in case.get("references", [])]
    _enrich_reference_fields(refs)
    evidence_units = _evidence_units(case, facts)
    bind = bind_citations(facts, refs, case)
    groups = group_references(refs)
    contributions = build_contributions(case, facts, evidence_units)
    gaps = derive_gaps(case, facts, refs, contributions)

    # citations in order of appearance for numbering
    in_order = [f.get("bound_refs", []) for f in facts]
    numbering = reference_numbering(refs, in_order)

    return {
        "facts": facts,
        "references": refs,
        "refs_by_id": {r["id"]: r for r in refs},
        "bindings": bind,
        "groups": groups,
        "evidence_units": evidence_units,
        "contributions": contributions,
        "gaps": gaps,
        "numbering": numbering,
        "background_facts": select_background_facts(
            facts, case.get("instructions", ""), limit=3,
            allowed_material_ids=_background_material_ids(case)),
    }

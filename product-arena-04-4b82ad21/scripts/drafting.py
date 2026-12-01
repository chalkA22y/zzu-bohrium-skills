"""Manuscript assembly with claim-level provenance.

All factual sentences are reused from supplied materials or from supplied
reference metadata. Connective templates only describe that supplied content;
they do not introduce new empirical claims.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from analysis import format_citation, reference_numbering
from textutil import has_any, normalize_ws, shorten, similarity, split_sentences

SECTIONS_EN = [
    ("background", "1. Research Background"),
    ("related_work", "2. Related Work"),
    ("research_gap", "3. Research Gap"),
    ("contributions", "4. Contributions"),
]
SECTIONS_ZH = [
    ("background", "1. 研究背景"),
    ("related_work", "2. 相关工作"),
    ("research_gap", "3. 研究空白"),
    ("contributions", "4. 贡献"),
]

CONNECT_EN = {
    "rw_intro": "The cited work is grouped by method route so that studies are compared on the same dimensions rather than listed chronologically.",
    "rw_group": "This route contains {n} cited work(s).",
    "rw_compare_eval": "On the reported evaluation setting, {a} uses {a_eval}, whereas {b} uses {b_eval}.",
    "rw_compare_problem": "On problem setting, {a} targets {a_problem}, whereas {b} targets {b_problem}.",
    "rw_compare_method": "On method route, {a} uses {a_method}, whereas {b} uses {b_method}.",
    "rw_compare_limit": "Their stated limitations differ: {a} reports {a_lim}; {b} reports {b_lim}.",
    "rw_singleton": "Only one supplied work falls on this route, so no within-route cross-work comparison is possible; its problem, data/evaluation and stated limitation are recorded in the comparison table instead.",
    "rw_detail_label": "Cited works in this route, in detail:",
    "rw_group_limit": "The common limitation reported in this route is: {lim} {cites}",
    "gap_link": "This gap is addressed by {cites}, which states: {ctext}",
    "gap_nolink": "The link between this gap and a specific contribution is not established by the supplied materials and is flagged for author confirmation.",
    "contrib_evidence": "Evidence: {evidence}.",
    "contrib_no_evidence": "No matching figure, table, result, or method statement was found in the supplied input for this contribution; author confirmation is required.",
    "background_note": "Background statements below are reused from the supplied materials; locations are listed in the provenance table.",
}
CONNECT_ZH = {
    "rw_intro": "以下按方法路线分组，以便在同一维度上比较各工作，而不是按时间顺序罗列。",
    "rw_group": "该路线包含 {n} 篇被引工作。",
    "rw_compare_eval": "在各自报告的评测设置上，{a} 使用 {a_eval}，而 {b} 使用 {b_eval}。",
    "rw_compare_problem": "在问题设定上，{a} 针对 {a_problem}，而 {b} 针对 {b_problem}。",
    "rw_compare_method": "在方法路线上，{a} 采用 {a_method}，而 {b} 采用 {b_method}。",
    "rw_compare_limit": "两者陈述的局限不同：{a} 指出 {a_lim}；{b} 指出 {b_lim}。",
    "rw_singleton": "该路线只有一篇所给工作，无法在路线内做跨工作比较；其问题、数据/评价与已述局限记录在对照表中。",
    "rw_detail_label": "本路线被引工作明细：",
    "rw_group_limit": "该路线共同报告的局限是：{lim} {cites}",
    "gap_link": "该空白由 {cites} 回应，其表述为：{ctext}",
    "gap_nolink": "所给材料未建立该空白与具体贡献的对应关系，需作者确认。",
    "contrib_evidence": "证据：{evidence}。",
    "contrib_no_evidence": "在所给输入中未找到与该贡献对应的图、表、结果或方法描述，需作者确认。",
    "background_note": "以下背景陈述复用所给材料，逐条来源见溯源表。",
}


def _tpl(lang: str) -> Dict[str, str]:
    return CONNECT_ZH if lang == "zh" else CONNECT_EN


def _as_marker(lang: str) -> str:
    """Visible marker for author synthesis so assertions are not read as sourced facts."""
    return "（作者综合判断）" if lang == "zh" else " (author synthesis)"


def _ref_short(ref: Dict[str, Any]) -> str:
    authors = (ref.get("authors") or "").strip()
    first = re.split(r";|,| and | & ", authors)[0].strip() if authors else ""
    last = first.split()[-1] if first else ""
    year = ref.get("year") or "n.d."
    return f"{last} ({year})" if last else f"[{ref['id']}] ({year})"


def _cmp_label(ref: Dict[str, Any], style: str, cite: str) -> str:
    """Label used inside comparison sentences: numeric label for numeric styles,
    author-year for author-year styles, so in-text citations match the style."""
    style_l = (style or "").lower()
    author_year = any(k in style_l for k in ("apa", "harvard", "author", "chicago", "mla", "author-year"))
    return _ref_short(ref) if author_year else (cite or _ref_short(ref))


def _ref_sentence(ref: Dict[str, Any], lang: str, cite: str) -> str:
    bits = []
    if ref.get("authors"):
        bits.append(ref["authors"])
    if ref.get("year"):
        bits.append(f"({ref['year']})")
    head = " ".join(bits).strip()
    title = (ref.get("title", "") or "").rstrip(".")
    if lang == "zh":
        title_part = ("《" + title + "》") if title else ""
        s = f"{cite} {head}，{title_part}"
    else:
        title_part = (', "' + title + '"') if title else ""
        s = f"{cite} {head}{title_part}"
    details = []
    if ref.get("problem"):
        details.append(("研究问题" if lang == "zh" else "problem") + (f"：{ref['problem'].rstrip('.')}" if lang == "zh" else f": {ref['problem'].rstrip('.')}"))
    if ref.get("method"):
        details.append(("方法路线" if lang == "zh" else "method route") + (f"：{ref['method'].rstrip('.')}" if lang == "zh" else f": {ref['method'].rstrip('.')}"))
    if ref.get("data_eval"):
        details.append(("数据/评价" if lang == "zh" else "data/evaluation") + (f"：{ref['data_eval'].rstrip('.')}" if lang == "zh" else f": {ref['data_eval'].rstrip('.')}"))
    if ref.get("limitations"):
        details.append(("局限" if lang == "zh" else "stated limitation") + (f"：{ref['limitations'].rstrip('.')}" if lang == "zh" else f": {ref['limitations'].rstrip('.')}"))
    if details:
        s += ("；" if lang == "zh" else "; ") + ("；".join(details) if lang == "zh" else "; ".join(details)) + ("。" if lang == "zh" else ".")
    else:
        abstract = ref.get("abstract") or ref.get("notes") or ""
        if abstract:
            first = split_sentences(abstract)[0] if split_sentences(abstract) else abstract
            s += (" 该工作报告：" if lang == "zh" else " The reported work states: ") + shorten(first, 260)
        else:
            s += ("。" if lang == "zh" else ".")
    return s


def _cite_for(ids: Sequence[str], style: str, refs_by_id: Dict[str, Dict[str, Any]],
              numbering: Dict[str, int]) -> str:
    return format_citation(ids, style, refs_by_id, numbering)


def _clean_spacing(text: str) -> str:
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    text = re.sub(r"\[\s*\]", "", text)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip()


def _fact_text(fact: Dict[str, Any], lang: str, style: str, refs_by_id, numbering) -> Tuple[str, str]:
    text = normalize_ws(fact["text"])
    ids = fact.get("bound_refs") or []
    cite = _cite_for(ids, style, refs_by_id, numbering)
    markers = fact.get("explicit_citations", [])
    # A narrative citation ("Nakamura and Silva (2020) report ...") is part of
    # the sentence grammar; removing it would strand the verb. Keep it and do
    # not append a second citation for the same sentence.
    if any(m.get("kind") == "narrative" for m in markers):
        return _clean_spacing(text), ""
    if cite:
        # normalise any citation markers already present in the reused sentence,
        # then append one formatted citation string (avoids double-citing)
        for m in markers:
            text = text.replace(m["raw"], "")
        text = _clean_spacing(text)
        if text.endswith((".", "!", "?", "。")):
            end = text[-1]
            text = text[:-1].rstrip(" ,;:，；：") + " " + cite + end
        else:
            text = text.rstrip(" ,;:，；：") + " " + cite + "."
    return _clean_spacing(text), cite


def _background_framing(case: Dict[str, Any], analysis: Dict[str, Any],
                        lang: str) -> Optional[Dict[str, Any]]:
    """A short problem-focus sentence built only from supplied gap/reference text.

    This orients the background towards a concrete unsolved problem instead of a
    generic "recently attracted attention" opening. It adds no new empirical
    claim: it restates a supplied/derived gap or a supplied reference problem.
    """
    problem = ""
    ref_ids: List[str] = []
    source: Dict[str, Any] = {}
    for g in analysis.get("gaps", []):
        if str(g.get("basis", "")).startswith("no gap evidence"):
            continue
        stmt = normalize_ws(g.get("statement", ""))
        if len(stmt) >= 24:
            problem = shorten(stmt.rstrip(" .。"), 240)
            ref_ids = list(g.get("evidence_refs", []))
            source = {"gap_id": g.get("id"), "basis": g.get("basis")}
            break
    if not problem:
        for r in analysis.get("references", []):
            if r.get("problem"):
                problem = shorten(str(r["problem"]).rstrip(" .。"), 200)
                ref_ids = [r["id"]]
                source = {"reference_id": r["id"], "location": "reference.problem field"}
                break
    if not problem:
        return None
    if lang == "zh":
        text = (f"本文所针对的具体问题是：{problem}。"
                "以下背景陈述均可回溯到所给来源，用来说明该问题为何仍未解决。")
    else:
        text = (f"The concrete problem this paper addresses is: {problem}. "
                "The background statements below are traceable to supplied sources "
                "and establish why this problem remains open.")
    text += _as_marker(lang)
    return {"text": text, "ref_ids": ref_ids, "source": source}


def _route_synthesis(members: Sequence[Dict[str, Any]], route: str, lang: str) -> str:
    """Route-level comparison sentence derived only from supplied metadata fields."""
    dims = [("problem", "problem setting" if lang != "zh" else "问题设定"),
            ("method", "method route" if lang != "zh" else "方法路线"),
            ("data_eval", "data/evaluation" if lang != "zh" else "数据/评价"),
            ("limitations", "stated limitation" if lang != "zh" else "已述局限")]
    varying: List[str] = []
    fully_missing: List[str] = []
    partial_missing: List[str] = []
    for field, label in dims:
        vals = [m.get(field) for m in members]
        present = [v for v in vals if v]
        if len(set(present)) >= 2:
            varying.append(label)
        if not present:
            fully_missing.append(label)
        elif len(present) < len(members):
            partial_missing.append(label)
    if lang == "zh":
        if varying:
            s = f"本路线内各工作在{'、'.join(varying)}上存在差异，这些维度构成其取舍。"
        else:
            s = "本路线内所给元数据未能区分这些工作。"
        if fully_missing:
            s += f"其中{'、'.join(fully_missing)}所有工作均未给出，按“未提供”处理。"
        if partial_missing:
            s += f"{'、'.join(partial_missing)}仅部分给出，缺失处按“未提供”处理。"
        return s + _as_marker(lang)
    if varying:
        s = f"Within this route, the works differ on {', '.join(varying)}; these dimensions define their trade-offs."
    else:
        s = "Within this route, the supplied metadata does not distinguish these works."
    if fully_missing:
        s += f" Not supplied for any work: {', '.join(fully_missing)}."
    if partial_missing:
        s += f" Missing for some works: {', '.join(partial_missing)}."
    return s + _as_marker(lang)


def build_manuscript(case: Dict[str, Any], analysis: Dict[str, Any]) -> Dict[str, Any]:
    lang = case.get("language", "en")
    style = case.get("citation_style", "numeric")
    refs = analysis["references"]
    refs_by_id = analysis["refs_by_id"]
    groups = analysis["groups"]
    facts = analysis["facts"]
    gaps = analysis["gaps"]
    contributions = analysis["contributions"]
    evidence_units = analysis["evidence_units"]
    T = _tpl(lang)
    sections = SECTIONS_ZH if lang == "zh" else SECTIONS_EN

    # establish citation order from manuscript construction order
    order: List[str] = []
    bg_facts = analysis["background_facts"]
    for f in bg_facts:
        for rid in f.get("bound_refs", []):
            order.append(rid)
    for g in groups:
        for r in g["members"]:
            order.append(r["id"])
    for g in gaps:
        for rid in g.get("evidence_refs", []):
            order.append(rid)
    numbering = reference_numbering(refs, [order])

    provenance: List[Dict[str, Any]] = []
    uncertainty: List[Dict[str, Any]] = []
    change_log: List[Dict[str, Any]] = []
    section_data: Dict[str, Any] = {}
    claim_counter = 0

    # ---------------- Background ----------------
    bg_paras: List[str] = []
    bg_claims: List[Dict[str, Any]] = []
    framing = _background_framing(case, analysis, lang)
    if framing:
        bg_paras.append(framing["text"])
        provenance.append({
            "claim_id": None, "section": "background", "text": framing["text"],
            "source": framing["source"],
            "citation_ids": framing.get("ref_ids", []),
            "citation_basis": "restates a supplied/derived gap or reference problem (framing, not an empirical claim)",
            "confidence": "medium",
        })
        change_log.append({"action": "added_problem_framing",
                           "detail": "background opens with a concrete problem statement derived only from supplied gap/reference text"})
    for f in bg_facts:
        text, cite = _fact_text(f, lang, style, refs_by_id, numbering)
        claim_counter += 1
        cid = f"S{claim_counter}"
        bg_claims.append({"claim_id": cid, "text": text, "ref_ids": f.get("bound_refs", []),
                          "fact_id": f["id"], "source_location": f["location"],
                          "citation_basis": analysis["bindings"]["basis"].get(f["id"], "no citation bound")})
        provenance.append({
            "claim_id": cid, "section": "background", "text": text,
            "source": {"fact_id": f["id"], "material_id": f.get("material_id"),
                       "location": f["location"]},
            "citation_ids": f.get("bound_refs", []),
            "citation_basis": analysis["bindings"]["basis"].get(f["id"], "no citation bound"),
            "confidence": "high" if f.get("bound_refs") else "medium",
        })
        if not f.get("bound_refs"):
            uncertainty.append({"kind": "uncited_background_claim", "claim_id": cid,
                                "detail": "no supplied citation could be bound to this background sentence",
                                "action": "author should add a supporting citation or confirm it is the paper's own motivation"})
        bg_paras.append(text)
    if not bg_paras:
        bg_paras = ["The supplied materials did not contain text usable for the research background; this section is intentionally left as a placeholder rather than fabricated." if lang != "zh"
                    else "所给材料中没有可用于研究背景的文本；本节留作占位，未编造内容。"]
        uncertainty.append({"kind": "empty_background", "detail": "no background sentences available",
                            "action": "provide source materials"})
    section_data["background"] = {"heading": sections[0][1], "text": "\n\n".join(bg_paras),
                                  "paragraphs": bg_paras, "claims": bg_claims,
                                  "citation_ids": list(dict.fromkeys(r for c in bg_claims for r in c["ref_ids"]))}
    change_log.append({"action": "assembled_research_background", "detail": f"{len(bg_paras)} paragraph(s) from {len(bg_claims)} source sentence(s); every sentence has a provenance row"})

    # ---------------- Related work ----------------
    rw_parts: List[str] = [T["rw_intro"]]
    rw_claims: List[Dict[str, Any]] = []
    comparison: List[Dict[str, Any]] = []
    for g in groups:
        rw_parts.append(f"### {g['route']}" if lang != "zh" else f"### {g['route']}")
        rw_parts.append(T["rw_group"].format(n=g["size"]))
        if g.get("basis"):
            basis_txt = (f"Grouping basis: {g['basis']}." if lang != "zh"
                         else f"分组依据：{g['basis']}。")
            rw_parts.append(basis_txt)
        members = g["members"]
        detail_parts: List[str] = []
        # Multi-work routes get ONE compact citation anchor naming every work, so
        # each work appears (and is traceable) without duplicating the comparison.
        if len(members) >= 2:
            anchors = []
            style_l = (style or "").lower()
            author_year = any(k in style_l for k in ("apa", "harvard", "author", "chicago", "mla", "author-year"))
            for m in members:
                if author_year:
                    anchors.append(_ref_short(m))
                else:
                    cite = _cite_for([m["id"]], style, refs_by_id, numbering)
                    anchors.append(f"{cite} {_ref_short(m)}")
            anchor_text = (("Cited works in this route: " if lang != "zh" else "本路线被引工作：")
                           + "; ".join(anchors) + ("." if lang != "zh" else "。"))
            claim_counter += 1
            cid = f"S{claim_counter}"
            rw_claims.append({"claim_id": cid, "text": anchor_text,
                              "ref_ids": [m["id"] for m in members],
                              "source_location": "reference metadata (group)"})
            provenance.append({"claim_id": cid, "section": "related_work", "text": anchor_text,
                               "source": {"reference_ids": [m["id"] for m in members],
                                          "location": "reference metadata"},
                               "citation_ids": [m["id"] for m in members],
                               "citation_basis": "group citation anchor for grouped works",
                               "confidence": "high"})
            rw_parts.append(anchor_text)
        for r in members:
            cite = _cite_for([r["id"]], style, refs_by_id, numbering)
            sent = _ref_sentence(r, lang, cite)
            if len(members) < 2:
                claim_counter += 1
                cid = f"S{claim_counter}"
                rw_claims.append({"claim_id": cid, "ref_id": r["id"], "text": sent,
                                  "source_location": f"reference {r['id']} metadata"})
                provenance.append({
                    "claim_id": cid, "section": "related_work", "text": sent,
                    "source": {"reference_id": r["id"], "location": "reference metadata",
                               "title": r.get("title", "")},
                    "citation_ids": [r["id"]], "citation_basis": "reference is the subject of this sentence",
                    "confidence": "high" if r.get("complete") else "medium",
                })
                detail_parts.append(sent)
            comparison.append({
                "ref_id": r["id"], "citation": cite, "route": g["route"],
                "authors": r.get("authors", ""), "year": r.get("year", ""),
                "title": r.get("title", ""), "venue": r.get("venue", ""),
                "doi": r.get("doi", ""), "problem": r.get("problem", "") or "not supplied",
                "method": r.get("method", "") or g["route"],
                "data_eval": r.get("data_eval", "") or "not supplied",
                "limitation": r.get("limitations", "") or "not supplied",
            })
        # route-level synthesis so the section reads as a comparison, not a list
        if len(members) >= 2:
            synth = _route_synthesis(members, g["route"], lang)
            rw_parts.append(synth)
            provenance.append({"claim_id": None, "section": "related_work", "text": synth,
                               "source": {"reference_ids": [m["id"] for m in members],
                                          "location": "reference metadata fields"},
                               "citation_ids": [m["id"] for m in members],
                               "citation_basis": "route-level synthesis of supplied metadata fields (derived, not empirical)",
                               "confidence": "medium"})
        # within-group comparison on every supplied dimension, over consecutive
        # pairs so that each work after the first is explicitly compared with a
        # peer rather than silently listed.
        if len(members) >= 2:
            emitted = 0
            for a, b in zip(members, members[1:]):
                a_lbl = _cmp_label(a, style, _cite_for([a["id"]], style, refs_by_id, numbering))
                b_lbl = _cmp_label(b, style, _cite_for([b["id"]], style, refs_by_id, numbering))
                pairs = [
                    ("problem", "rw_compare_problem", "problem", "problem",
                     "reference problem fields"),
                    ("data_eval", "rw_compare_eval", "data_eval", "evaluation",
                     "reference data/evaluation fields"),
                    ("method", "rw_compare_method", "method", "method",
                     "reference method fields"),
                    ("limitation", "rw_compare_limit", "limitations", "limitation",
                     "reference limitation fields"),
                ]
                for dim, tpl_key, field, label, loc in pairs:
                    av, bv = a.get(field), b.get(field)
                    if not (av and bv) or av == bv:
                        continue
                    if tpl_key == "rw_compare_eval":
                        txt = T[tpl_key].format(a=a_lbl, b=b_lbl,
                                                a_eval=av, b_eval=bv)
                    elif tpl_key == "rw_compare_problem":
                        txt = T[tpl_key].format(a=a_lbl, b=b_lbl,
                                                a_problem=av, b_problem=bv)
                    elif tpl_key == "rw_compare_method":
                        txt = T[tpl_key].format(a=a_lbl, b=b_lbl,
                                                a_method=av, b_method=bv)
                    else:
                        txt = T[tpl_key].format(a=a_lbl, b=b_lbl,
                                                a_lim=av.rstrip("."), b_lim=bv.rstrip("."))
                    rw_parts.append(txt)
                    provenance.append({"claim_id": None, "section": "related_work", "text": txt,
                                       "source": {"reference_ids": [a["id"], b["id"]],
                                                  "location": loc, "dimension": dim},
                                       "citation_ids": [a["id"], b["id"]],
                                       "citation_basis": f"comparison of supplied {label} fields",
                                       "confidence": "high"})
                    emitted += 1
                    if emitted >= 4:
                        break
                if emitted >= 4:
                    break
        else:
            rw_parts.append(T["rw_singleton"])
        # For multi-work routes the synthesis + pairwise comparisons already carry
        # the comparison; per-work summaries would duplicate it and inflate the
        # draft (hurting length limits). Keep details only for single-work routes.
        if detail_parts and len(members) < 2:
            rw_parts.append(T["rw_detail_label"])
            rw_parts.extend(detail_parts)
        # group-level limitations: only cite works that actually share the statement
        lim_members = [m for m in members if m.get("limitations")]
        clusters: List[List[Dict[str, Any]]] = []
        for m in lim_members:
            placed = False
            for cl in clusters:
                if similarity(cl[0]["limitations"], m["limitations"]) >= 0.55:
                    cl.append(m)
                    placed = True
                    break
            if not placed:
                clusters.append([m])
        for cl in clusters:
            ids = [m["id"] for m in cl]
            if len(ids) < 2:
                continue
            label = "The common limitation reported in this route is: "
            txt = label + cl[0]["limitations"].rstrip(".") + " " + _cite_for(ids, style, refs_by_id, numbering)
            rw_parts.append(txt)
            provenance.append({"claim_id": None, "section": "related_work", "text": txt,
                               "source": {"reference_ids": ids, "location": "reference limitation fields"},
                               "citation_ids": ids, "citation_basis": "limitation stated in supplied metadata",
                               "confidence": "high" if len(ids) > 1 else "medium"})
    if not groups:
        rw_parts.append("No reference library was supplied, so a grouped related-work section could not be produced. This is recorded as a material gap rather than filled with invented citations." if lang != "zh"
                        else "未提供文献库，无法生成分组的相关工作部分；此处记为材料缺口，未编造引用。")
        uncertainty.append({"kind": "empty_reference_library", "detail": "no references in case input",
                            "action": "provide a bibliography"})
    section_data["related_work"] = {"heading": sections[1][1], "text": "\n\n".join(rw_parts),
                                    "groups": [{"route": g["route"], "size": g["size"],
                                                "basis": g.get("basis", ""),
                                                "ref_ids": [m["id"] for m in g["members"]],
                                                "comparison_dimensions": ["problem", "method", "data_eval", "limitation"],
                                                "synthesis": _route_synthesis(g["members"], g["route"], lang) if g["size"] >= 2 else "",
                                                "summary": _group_summary(g, lang)} for g in groups],
                                    "comparison_table": comparison,
                                    "claims": rw_claims,
                                    "citation_ids": [r["id"] for r in refs]}
    change_log.append({"action": "assembled_related_work", "detail": f"{len(groups)} route group(s); {len(refs)} reference(s) placed; comparison table has {len(comparison)} row(s)"})

    # ---------------- Research gap ----------------
    gap_parts: List[str] = []
    gap_claims: List[Dict[str, Any]] = []
    for g in gaps:
        claim_counter += 1
        cid = f"S{claim_counter}"
        ids = g.get("evidence_refs", [])
        cite = _cite_for(ids, style, refs_by_id, numbering)
        text = g["statement"]
        if str(g.get("basis", "")).startswith("derived from limitation") and not text.lower().startswith("a recurring limitation"):
            text = (("由已引文献的局限推出：" if lang == "zh" else "Derived from the cited limitation: ") + text)
        if cite:
            text = text.rstrip() + " " + cite
        gap_claims.append({"claim_id": cid, "gap_id": g["id"], "text": text,
                           "ref_ids": ids, "basis": g["basis"]})
        provenance.append({
            "claim_id": cid, "section": "research_gap", "text": text,
            "source": {"gap_id": g["id"], "locations": g.get("source_locations", []),
                       "basis": g["basis"]},
            "citation_ids": ids, "citation_basis": g["basis"],
            "confidence": g.get("confidence", "medium"),
        })
        gap_parts.append(text)
        linked = g.get("linked_contributions") or []
        if linked:
            c = next((x for x in contributions if x["id"] == linked[0]), None)
            if c:
                gtxt = T["gap_link"].format(cites=c["id"], ctext=shorten(c["text"], 220)) + _as_marker(lang)
                gap_parts.append(gtxt)
                provenance.append({"claim_id": None, "section": "research_gap", "text": gtxt,
                                   "source": {"gap_id": g["id"], "contribution_id": c["id"],
                                              "locations": g.get("source_locations", [])},
                                   "citation_ids": ids,
                                   "citation_basis": "author synthesis linking a supplied gap to a supplied contribution",
                                   "confidence": "medium"})
        else:
            gap_parts.append(T["gap_nolink"])
            uncertainty.append({"kind": "gap_without_linked_contribution", "gap_id": g["id"],
                                "detail": "no contribution had sufficient lexical overlap with the gap",
                                "action": "author should state explicitly how the paper fills this gap"})
        if g.get("needs_human_confirmation"):
            uncertainty.append({"kind": "unverified_gap", "gap_id": g["id"],
                                "detail": g["basis"], "action": "confirm against cited full texts"})
    section_data["research_gap"] = {"heading": sections[2][1], "text": "\n\n".join(gap_parts),
                                    "derivation": gaps, "claims": gap_claims,
                                    "citation_ids": list(dict.fromkeys(r for g in gaps for r in g.get("evidence_refs", [])))}
    change_log.append({"action": "derived_research_gap", "detail": f"{len(gaps)} gap item(s); each carries a basis and evidence reference list"})

    # ---------------- Contributions ----------------
    cont_parts: List[str] = []
    cont_claims: List[Dict[str, Any]] = []
    ev_by_id = {e["id"]: e for e in evidence_units}
    for c in contributions:
        claim_counter += 1
        cid = f"S{claim_counter}"
        text = f"{c['id']}. {c['text']}"
        if c.get("evidence_units"):
            ev_parts: List[str] = []
            details: List[Dict[str, Any]] = []
            for e in c["evidence_units"]:
                unit = ev_by_id.get(e, {})
                label = unit.get("label", e)
                snippet = shorten(unit.get("text", ""), 140).strip()
                ev_parts.append(f'{label}: "{snippet}"' if snippet else str(label))
                details.append({"id": e, "label": label,
                                "location": unit.get("location", ""),
                                "snippet": snippet})
            c["evidence_details"] = details
            text += " " + T["contrib_evidence"].format(evidence="; ".join(ev_parts))
        else:
            text += " " + T["contrib_no_evidence"]
            uncertainty.append({"kind": "contribution_without_evidence", "contribution_id": c["id"],
                                "detail": "no figure/table/result/method matched this contribution",
                                "action": "link it to a specific figure, table, or result before submission"})
        cont_parts.append(text)
        cont_claims.append({"claim_id": cid, "contribution_id": c["id"], "text": text,
                            "evidence_units": c.get("evidence_units", [])})
        provenance.append({
            "claim_id": cid, "section": "contributions", "text": text,
            "source": {"contribution_id": c["id"], "source": c["source"],
                       "evidence_units": c.get("evidence_units", [])},
            "citation_ids": [], "citation_basis": "contribution statement supplied by case input",
            "confidence": "high" if c.get("evidence_units") else "medium",
        })
    section_data["contributions"] = {"heading": sections[3][1], "text": "\n\n".join(cont_parts),
                                     "items": contributions, "claims": cont_claims}
    change_log.append({"action": "assembled_contributions", "detail": f"{len(contributions)} contribution item(s); evidence alignment recorded per item"})

    # ---------------- Full markdown ----------------
    md_lines = []
    for key, _ in sections:
        sec = section_data[key]
        md_lines.append(f"## {sec['heading']}")
        md_lines.append("")
        md_lines.append(sec["text"])
        md_lines.append("")
    full_md = "\n".join(md_lines).strip() + "\n"

    # reference list (supplied metadata only)
    ref_lines = ["## References", ""]
    ref_entries = []
    ordered_refs = sorted(refs, key=lambda r: numbering.get(r["id"], 999))
    for r in ordered_refs:
        n = numbering.get(r["id"], 0)
        if any(k in (style or "").lower() for k in ("apa", "harvard", "author", "chicago", "mla")):
            label = _author_year_label_safe(r)
            entry = _ref_entry(r)
            ref_lines.append(f"- {entry}")
            ref_entries.append({"ref_id": r["id"], "label": label, "text": entry,
                                "complete": r.get("complete", False)})
        else:
            entry = _ref_entry(r)
            ref_lines.append(f"- [{n}] {entry}")
            ref_entries.append({"ref_id": r["id"], "label": f"[{n}]", "text": entry,
                                "complete": r.get("complete", False)})
    if not refs:
        ref_lines.append("No reference metadata was supplied; reference list intentionally empty.")
    # The comparison matrix is an internal check, so it is kept OUT of the
    # submission-ready manuscript and written as a separate artifact.
    comparison_lines: List[str] = []
    if comparison:
        comparison_lines = ["# Comparison matrix (internal check; not for submission)", "",
                            "| Ref | Route | Problem | Data/eval | Stated limitation |",
                            "|-|-|-|-|-|"]
        for row in comparison:
            vals = [row["citation"], row["route"], row["problem"], row["data_eval"], row["limitation"]]
            comparison_lines.append("| " + " | ".join(str(v).replace("|", "/") for v in vals) + " |")
        comparison_lines.append("")
    comparison_md = "\n".join(comparison_lines) + ("\n" if comparison_lines else "")
    full_md_with_refs = full_md + "\n" + "\n".join(ref_lines) + "\n"

    # ---------------- LaTeX ----------------
    tex = _to_latex(section_data, sections, ref_entries, style, lang)

    section_data["full_markdown"] = full_md_with_refs
    section_data["full_latex"] = tex
    section_data["references"] = ref_entries

    marker = _as_marker(lang)
    authorial_synthesis = [
        {"section": p.get("section"), "text": p.get("text", ""),
         "basis": p.get("citation_basis", "")}
        for p in provenance
        if marker in str(p.get("text", ""))
    ]
    return {"sections": section_data, "provenance": provenance,
            "uncertainty": uncertainty, "change_log": change_log,
            "authorial_synthesis": authorial_synthesis, "comparison_markdown": comparison_md,
            "numbering": numbering, "markdown": full_md_with_refs, "latex": tex}


def _author_year_label_safe(r: Dict[str, Any]) -> str:
    authors = r.get("authors") or ""
    first = re.split(r";|,| and | & ", authors)[0].strip()
    last = first.split()[-1] if first else "Anon."
    many = "," in authors or " and " in authors or " et al" in authors
    return f"{last} et al., {r.get('year') or 'n.d.'}" if many else f"{last}, {r.get('year') or 'n.d.'}"


def _ref_entry(r: Dict[str, Any]) -> str:
    parts = []
    if r.get("authors"):
        parts.append(r["authors"].rstrip("."))
    if r.get("year"):
        parts.append(f"({r['year']})")
    if r.get("title"):
        parts.append(r["title"].rstrip("."))
    if r.get("venue"):
        parts.append(str(r["venue"]).rstrip("."))
    if r.get("doi"):
        parts.append(f"doi:{r['doi']}")
    if not parts:
        return r.get("raw") if isinstance(r.get("raw"), str) else r.get("id", "")
    return ". ".join(parts) + "."


def _group_summary(g: Dict[str, Any], lang: str) -> str:
    ids = ", ".join(m["id"] for m in g["members"])
    lims = [m["limitations"] for m in g["members"] if m.get("limitations")]
    base = (f"Route '{g['route']}' covers {g['size']} work(s): {ids}." if lang != "zh"
            else f"路线“{g['route']}”包含 {g['size']} 篇工作：{ids}。")
    if g.get("basis"):
        base += (f" Grouping basis: {g['basis']}." if lang != "zh"
                 else f" 分组依据：{g['basis']}。")
    if lims:
        base += (" Common reported limitation: " + lims[0]) if lang != "zh" else (" 共同局限：" + lims[0])
    return base


def _tex_escape(s: str) -> str:
    s = s or ""
    repl = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#",
            "_": r"\_", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}
    return "".join(repl.get(ch, ch) for ch in s)


def _to_latex(section_data: Dict[str, Any], sections: Sequence[Tuple[str, str]],
              ref_entries: Sequence[Dict[str, Any]], style: str, lang: str) -> str:
    out = ["% Draft assembled by intro-related-work skill. Verify citations before submission.",
           r"\documentclass[11pt]{article}", r"\usepackage[utf8]{inputenc}",
           r"\usepackage[T1]{fontenc}", r"\usepackage{hyperref}", r"\begin{document}", ""]
    for key, heading in sections:
        title = re.sub(r"^\d+\.\s*", "", heading)
        out.append(r"\section{" + _tex_escape(title) + "}")
        text = section_data[key]["text"]
        for para in [p for p in text.split("\n\n") if p.strip()]:
            para = re.sub(r"^###\s*(.+)$", r"\\subsection{\1}", para, flags=re.M)
            out.append(_tex_escape(para) if not para.startswith(r"\subsection") else para)
            out.append("")
    out.append(r"\section*{References}")
    out.append(r"\begin{thebibliography}{99}")
    for e in ref_entries:
        cite_key = re.sub(r"[^A-Za-z0-9]", "", e["ref_id"])
        out.append(r"\bibitem{" + cite_key + "} " + _tex_escape(e["text"]))
    out.append(r"\end{thebibliography}")
    out.append(r"\end{document}")
    return "\n".join(out) + "\n"

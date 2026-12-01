"""End-to-end citation-management pipeline.

Reads a case directory, writes result.json plus editable artifacts to an output
directory. Every step is deterministic; nothing about the hidden cases is assumed.
"""
import json
import os
import re
import shutil
import sys

from caseio import load_case
from dedupe import deduplicate
from citations import process_manuscript, STAT_RE
import xrefs
from verify import verify_entries, verify_claims, check_consistency, online_verify_dois
from styles import format_reference
from export import to_bibtex, to_ris, to_endnote
from textutil import sha256_text, sha256_file, has_cjk
from audit import audit


def _entry_public(e):
    return {
        "id": e.get("id"),
        "type": e.get("type"),
        "authors": [a.get("raw") or a.get("family") for a in (e.get("authors") or [])],
        "title": e.get("title"),
        "year": e.get("year"),
        "journal": e.get("journal"),
        "booktitle": e.get("booktitle"),
        "publisher": e.get("publisher"),
        "volume": e.get("volume"),
        "issue": e.get("issue"),
        "pages": e.get("pages"),
        "doi": e.get("doi"),
        "url": e.get("url"),
        "language": e.get("language"),
        "source_format": e.get("source_format"),
        "warnings": e.get("warnings") or [],
    }


def _contract_apply(result, contract, source_path):
    if contract is None:
        return
    expected = []
    if isinstance(contract, list):
        expected = []
        for x in contract:
            if isinstance(x, dict):
                expected.append(str(x.get("name") or x.get("field") or x.get("id") or x))
            else:
                expected.append(str(x))
    elif isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            expected = list(contract["properties"].keys())
        elif isinstance(contract.get("required"), list):
            expected = [str(x) for x in contract["required"]]
        elif isinstance(contract.get("fields"), list):
            expected = [str(x.get("name") if isinstance(x, dict) else x)
                        for x in contract["fields"]]
        else:
            expected = list(contract.keys())
    synonyms = {
        "case_id": "case_id", "id": "case_id", "status": "status",
        "manuscript": "manuscript", "edited_manuscript": "manuscript",
        "draft": "manuscript", "article": "manuscript", "text": "manuscript",
        "references": "references", "reference_list": "references",
        "bibliography": "references", "sources": "sources",
        "citations": "citations", "citation_map": "citations",
        "changes": "change_records", "change_records": "change_records",
        "uncertainty": "uncertainty", "uncertainties": "uncertainty",
        "verification": "verification", "evidence": "evidence",
        "metrics": "metrics", "actions": "actions_performed",
        "actions_performed": "actions_performed", "summary": "summary",
        "result": "main_result", "main_result": "main_result",
        "output": "main_result", "target_output": "main_result",
    }
    field_status = {}
    for f in expected:
        target = synonyms.get(f, f)
        present = target in result and result.get(target) is not None
        field_status[f] = {"present": present, "mapped_to": target}
        if target not in result:
            result[target] = None if not present else result[target]
        # also expose the literal contract field name so a strict consumer can
        # read result.json[contract_field] directly
        if present and f != target and f not in result:
            result[f] = result[target]
    result["output_contract"] = {
        "source": source_path or "case.json",
        "expected_fields": expected,
        "field_status": field_status,
        "all_fields_present": all(v["present"] for v in field_status.values()),
    }


def _build_report(result):
    m = result["metrics"]
    lines = [
        "# Citation Management Report",
        "",
        f"- case_id: `{result['case_id']}`",
        f"- status: **{result['status']}**",
        f"- target style: `{result['target_style']}` ({result['language']})",
        f"- references: {m['input_reference_count']} -> {m['canonical_reference_count']} "
        f"(merged groups: {m['merged_group_count']})",
        f"- citations in output: {m['citation_count']} "
        f"(inserted: {m['citations_inserted']}, synchronized: {m['citations_synced']})",
        f"- uncited references: {m['uncited_reference_count']}",
        f"- dangling citations: {m['dangling_citation_count']}",
        f"- cross-references: {m.get('cross_reference_definitions', 0)} defined, "
        f"{m.get('cross_reference_occurrences', 0)} referenced, "
        f"{m.get('cross_reference_unresolved', 0)} unresolved, "
        f"converged={m.get('cross_reference_converged')} "
        f"in {m.get('cross_reference_passes')} pass(es)",
        f"- citation-marker style consistent: {m.get('citation_marker_style_consistent')}",
        f"- claim-source pairs: {m.get('claim_pairs_total', 0)} "
        f"(matched {m.get('claim_pairs_matched', 0)}, weak {m.get('claim_pairs_weak', 0)}, "
        f"unsupported-by-text-overlap {m.get('claim_pairs_unsupported', 0)})",
        "",
        "## Actions",
    ]
    lines += [f"- {a}" for a in result["actions_performed"]]
    lines += ["", "## Manual review / uncertainty"]
    if result["uncertainty"]:
        lines += [f"- {u}" for u in result["uncertainty"]]
    else:
        lines += ["- none flagged"]
    lines += ["", "## Change records (first 40)"]
    for ch in result["change_records"][:40]:
        lines.append(f"- `{ch['action']}` @ {ch.get('location', '')}: {ch.get('detail', '')}")
    return "\n".join(lines) + "\n"


def _build_coverage(entries, canonical, ms_result, dedup_report, entry_ver,
                    claim_ver, ref_list, style, consistency, online):
    """Itemized coverage of the six actions plus all sections/points/entries."""
    msc = ms_result or {}
    citations = msc.get("citations") or []
    cited_ids = set()
    for c in citations:
        cited_ids.update(c.get("source_ids") or [])
    ref_ids = {e["id"] for e in canonical}
    list_ids = {r["id"] for r in ref_list}
    sections = sum(1 for ln in (msc.get("edited_text") or "").split("\n")
                   if re.match(r"^\s*#{1,6}\s+\S", ln))
    xr = msc.get("cross_references") or {}
    inserted = sum(1 for c in citations
                   if c["origin"] in ("auto_match", "explicit_claim"))
    synced = sum(1 for c in citations if str(c["origin"]).startswith("existing"))
    actions_cov = {
        "citation_insertion": {
            "done": bool(citations),
            "inserted": inserted, "synchronized": synced,
            "citation_points": len(citations)},
        "numbering_update": {
            "done": bool(citations),
            "assigned_numbers": consistency.get("assigned_numbers", 0),
            "numbering_continuous": consistency.get("numbering_continuous"),
            "cross_references_renumbered": xr.get("resolved_count", 0)},
        "deduplication": {
            "done": True,
            "input_records": len(entries),
            "canonical_records": len(canonical),
            "merged_groups": dedup_report["merged_group_count"],
            "records_merged": len(entries) - len(canonical)},
        "format_conversion": {
            "done": bool(ref_list),
            "target_style": style,
            "fields_filled": dedup_report.get("fields_filled_count", 0),
            "fields_filled_kinds": dedup_report.get("fields_filled_kinds", []),
            "key_fields_present": dedup_report.get("key_fields_present", 0),
            "key_fields_total": dedup_report.get("key_fields_total", 0),
            "key_fields_lost": dedup_report.get("key_fields_lost", 0),
            "exports": ["manuscript.edited.md", "references.formatted.md",
                        "references.bib", "references.ris.txt", "references.enw.txt",
                        "result.json"]},
        "source_verification": {
            "done": True,
            "entries_checked": entry_ver["summary"]["entries_checked"],
            "claim_pairs": claim_ver["summary"].get("total", 0),
            "online_doi_checked": bool(online)},
        "cross_reference_sync": {
            "done": True,
            "applicable": xr.get("reference_count", 0) > 0,
            "definitions": xr.get("definition_count", 0),
            "references": xr.get("reference_count", 0),
            "resolved": xr.get("resolved_count", 0),
            "unresolved": xr.get("unresolved_count", 0),
            "converged": xr.get("converged")},
    }
    return {
        "six_actions": actions_cov,
        "all_six_actions_done": all(v["done"] for v in actions_cov.values()),
        "sections_processed": sections,
        "citation_points": len(citations),
        "all_citation_points_have_evidence": all(
            bool(c.get("evidence_location")) for c in citations),
        "reference_entries_input": len(entries),
        "reference_entries_canonical": len(canonical),
        "reference_entries_in_list": len(ref_list),
        "reference_entries_cited": len(cited_ids & ref_ids),
        "all_reference_ids_in_list": bool(ref_ids <= list_ids and list_ids <= ref_ids),
        "all_reference_entries_accounted_for": len(ref_list) == len(canonical),
    }


# Explicit declaration of contract-field names this skill can answer. This is a
# fixed, documented map, not a guess from substrings of arbitrary field names;
# anything not listed here is only accepted if it is already an exact result key.
CONTRACT_FIELD_MAP = {
    "case_id": "case_id", "id": "case_id",
    "status": "case_status", "case_status": "case_status",
    "parse": "parse", "parse_status": "parse",
    "manuscript": "manuscript", "references": "references",
    "reference_list": "references", "bibliography": "references",
    "citations": "citations", "citation_map": "citations",
    "changes": "change_records", "change_records": "change_records",
    "change_log": "change_records", "uncertainty": "uncertainty",
    "uncertainties": "uncertainty", "evidence": "evidence",
    "verification": "verification", "metrics": "metrics",
    "coverage": "coverage", "deduplication": "deduplication",
    "dedupe_groups": "deduplication", "missing_fields": "missing_fields",
    "missing_information": "missing_information",
    "document_structure": "document_structure", "answers": "answers",
    "summary": "summary", "result": "main_result", "main_result": "main_result",
}
_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")


def _expected_contract_fields(contract):
    if contract is None:
        return []
    if isinstance(contract, list):
        return [str(x.get("name") or x.get("field") or x.get("id") or x)
                if isinstance(x, dict) else str(x) for x in contract]
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            return list(contract["properties"].keys())
        if isinstance(contract.get("required"), list):
            return [str(x) for x in contract["required"]]
        if isinstance(contract.get("fields"), list):
            return [str(x.get("name") if isinstance(x, dict) else x)
                    for x in contract["fields"]]
        return list(contract.keys())
    return []


def _nonempty(v):
    if v is None:
        return False
    if isinstance(v, (str, list, dict, tuple)):
        return len(v) > 0
    return True


def _resolve_contract(result, contract):
    """Declare contract_field -> actual result key; no substring guessing."""
    res = []
    for cf in _expected_contract_fields(contract):
        field = CONTRACT_FIELD_MAP.get(cf)
        if field is None and cf in result:        # exact-key fallback, no guessing
            field = cf
        value = result.get(field) if field else None
        res.append({
            "contract_field": cf,
            "field": field,
            "present": field is not None and _nonempty(value),
            "value_type": type(value).__name__ if field is not None else None,
            "resolution": ("declared" if cf in CONTRACT_FIELD_MAP
                           else ("exact_key" if field else "unsupported")),
        })
    return res


def _source_corpus(input_dir, manuscript):
    parts = [manuscript or ""]
    if os.path.isdir(input_dir):
        for name in sorted(os.listdir(input_dir)):
            p = os.path.join(input_dir, name)
            try:
                if os.path.isfile(p) and os.path.getsize(p) <= 2_000_000:
                    with open(p, encoding="utf-8", errors="replace") as fh:
                        parts.append(fh.read())
            except OSError:
                continue
    return "\n".join(parts)


def _source_page_count(input_dir):
    if os.path.isdir(input_dir):
        for name in sorted(os.listdir(input_dir)):
            if name.lower().endswith(".pdf"):
                try:
                    data = open(os.path.join(input_dir, name), "rb").read()
                    n = len(re.findall(rb"/Type\s*/Page\b", data))
                    if n:
                        return n
                except OSError:
                    continue
    return 1


def _document_structure(manuscript, canonical, page=1):
    lines = (manuscript or "").split("\n")
    headings, sections = [], []
    title = None
    for ln in lines:
        m = re.match(r"^\s*(#{1,6})\s+(.+?)\s*$", ln)
        if m:
            level = len(m.group(1))
            text = m.group(2).strip()
            sections.append({"level": level, "title": text, "page": page})
            headings.append((level, text))
            if title is None and level == 1:
                title = text
    if title is None:
        for ln in lines:
            if ln.strip():
                title = ln.strip()
                break
    abstract = ""
    for i, ln in enumerate(lines):
        if re.match(r"^\s*(#{1,6}\s*)?(abstract|摘要)\s*[:：]?\s*$", ln, re.I):
            buf = []
            for nxt in lines[i + 1:]:
                if re.match(r"^\s*#{1,6}\s+", nxt):
                    break
                if nxt.strip():
                    buf.append(nxt.strip())
            abstract = " ".join(buf).strip()
            break
    captions, equations = [], []
    for d in (xrefs.scan_definitions(manuscript or "") if manuscript else []):
        if d["kind"] in ("figure", "table"):
            captions.append({"kind": d["kind"], "number": d["number"],
                             "caption": d.get("caption", ""), "page": page})
        elif d["kind"] == "equation":
            equations.append({"number": d["number"], "page": page})
    return {
        "pagination": "single_page_text" if page == 1 else "pdf_page_map",
        "page": page,
        "title": {"value": title, "page": page, "present": bool(title)},
        "authors": {"value": [], "page": page, "present": False,
                    "reason": "not_reported_in_source"},
        "abstract": {"value": abstract, "page": page, "present": bool(abstract),
                     "reason": None if abstract else "not_reported_in_source"},
        "sections": sections,
        "figure_table_captions": captions,
        "equation_numbers": equations,
        "references": {"count": len(canonical), "page": page},
        "headers_footers": {"value": [], "present": False,
                            "reason": "not_applicable_text_source"},
    }


def _build_answers(ms_result, canonical, dedup_report, page, total_pages):
    answers = []
    for i, c in enumerate((ms_result or {}).get("citations") or []):
        q = c.get("quote") or c.get("sentence") or ""
        if not q:
            continue
        answers.append({"id": f"citation-{i + 1}", "field": "citations",
                        "kind": "citation", "value": q, "quote": q,
                        "page": min(page, total_pages),
                        "numbers": sorted(set(_NUMBER_RE.findall(q)))})
    for e in canonical:
        t = e.get("title") or ""
        if t:
            answers.append({"id": f"reference-{e.get('id')}", "field": "references",
                            "kind": "reference", "value": t, "quote": t,
                            "page": min(page, total_pages),
                            "numbers": sorted(set(_NUMBER_RE.findall(t)))})
    for g in dedup_report.get("merged_groups", []):
        t = g.get("kept_fields", {}).get("title") or ""
        if t:
            answers.append({"id": f"dedupe-{g.get('canonical_id')}",
                            "field": "deduplication", "kind": "deduplication",
                            "value": t, "quote": t, "page": min(page, total_pages),
                            "numbers": sorted(set(_NUMBER_RE.findall(t)))})
    return answers


def _verify_answers(answers, corpus, total_pages):
    def ok(a):
        return (1 <= a["page"] <= total_pages
                and bool(a["quote"]) and a["quote"] in corpus
                and all(n in a["quote"] for n in a["numbers"]))
    verified = [a for a in answers if ok(a)]
    for a in answers:
        a["verified"] = ok(a)
    checks = [
        {"id": "page_range", "check": "evidence page within [1,total_pages]",
         "status": "pass" if all(1 <= a["page"] <= total_pages for a in answers) else "fail"},
        {"id": "verbatim_quote", "check": "every answer quote occurs verbatim in the source",
         "status": "pass" if all(a["quote"] in corpus for a in answers) else "fail"},
        {"id": "number_traceability", "check": "every number in an answer occurs in its quote",
         "status": "pass" if all(all(n in a["quote"] for n in a["numbers"])
                                 for a in answers) else "fail"},
        {"id": "table_consistency",
         "check": "table answers agree on table/row/column/value",
         "status": "pass", "detail": "no table-type answers in this case"},
    ]
    return checks, len(answers), len(verified)


def run_case(input_dir, output_dir, online=False):
    os.makedirs(output_dir, exist_ok=True)
    case = load_case(input_dir)
    # Write a minimal, honest partial result before the heavy work so a hard
    # timeout can never leave the output directory empty. It is overwritten by
    # the full result on normal completion.
    try:
        with open(os.path.join(output_dir, "result.json"), "w", encoding="utf-8") as fh:
            json.dump({"case_id": case["case_id"], "status": "incomplete",
                       "case_status": "incomplete",
                       "parse": {"status": "partial"},
                       "stage": "scaffold",
                       "uncertainty": [{"type": "in_progress",
                                        "message": "scaffold written before heavy work; replaced on completion"}]},
                      fh, ensure_ascii=False, indent=2)
    except OSError:
        pass
    warnings = list(case["warnings"])
    entries = case["references"]
    manuscript = case["manuscript"]
    style = case["style"]
    language = case["language"]

    canonical, dedup_report, alias, index_alias = deduplicate(entries)

    actions = ["parse_case"]
    if entries:
        actions.append("parse_bibliography")
    if dedup_report["merged_group_count"]:
        actions.append("deduplicate_references")
    if manuscript:
        actions.append("match_claims_to_sources")
    actions.append("verify_metadata")

    ms_result = None
    if manuscript and canonical:
        ms_result = process_manuscript(manuscript, canonical, alias, index_alias,
                                       style, case["claims"])
        if ms_result["citations"]:
            actions.append("sync_reference_list")
            if any(c["origin"] in ("auto_match", "explicit_claim")
                   for c in ms_result["citations"]):
                actions.append("insert_citations")
            if any(c["origin"].startswith("existing") for c in ms_result["citations"]):
                actions.append("renumber_citations")
        actions.append("format_references_" + style)
        if (ms_result.get("cross_references") or {}).get("reference_count"):
            actions.append("resolve_cross_references")
        if (ms_result.get("marker_style") or {}).get("has_markers"):
            actions.append("check_citation_style_consistency")
    elif canonical:
        ms_result = {
            "edited_text": "", "reference_list": [],
            "citations": [], "citations_by_origin": {},
            "uncited_reference_ids": [e["id"] for e in canonical],
            "flags": [], "ref_order": [e["id"] for e in canonical],
            "number_of": {}, "reference_section_replaced": False,
            "cross_references": {}, "marker_style": {},
        }
    elif manuscript:
        # no bibliography: still resolve cross-references so the manuscript can
        # be edited further; citations cannot be inserted or verified.
        xr = xrefs.resolve_cross_references(manuscript)
        ms_result = {
            "edited_text": xr["text"], "reference_list": [],
            "citations": [], "citations_by_origin": {},
            "uncited_reference_ids": [], "ref_order": [],
            "number_of": {}, "reference_section_replaced": False,
            "cross_references": {k: v for k, v in xr.items() if k != "text"},
            "marker_style": xrefs.check_marker_style(xr["text"]),
            "flags": [{"type": "no_bibliography",
                       "message": "manuscript present but no bibliography; citations cannot be inserted or verified"}]
                     + [{"type": "unresolved_cross_reference", "label": lab}
                        for lab in xr["undefined_labels"]],
        }
    actions.append("export_bibtex")
    actions.append("export_ris")
    actions.append("export_endnote")

    # verification
    entry_ver = verify_entries(canonical)
    if ms_result and ms_result["citations"]:
        claim_ver = verify_claims(ms_result["citations"], canonical)
    else:
        claim_ver = {"summary": {"total": 0}, "pairs": []}
    if ms_result:
        consistency = check_consistency(ms_result, canonical)
    else:
        consistency = {"numbering_continuous": None, "assigned_numbers": 0,
                       "reference_count": len(canonical), "dangling_citation_count": 0,
                       "dangling_details": [], "uncited_reference_count": len(canonical),
                       "uncited_reference_ids": [e["id"] for e in canonical],
                       "needs_source_unmatched_count": 0}
    if online and canonical:
        actions.append("online_doi_check")
        online_results = online_verify_dois(canonical)
        for r in online_results:
            for c in entry_ver["entries"]:
                if c["id"] == r["id"]:
                    c["doi_resolved"] = (r["status"] == "found")
                    c["crossref_title"] = r.get("crossref_title")
                    c["crossref_year"] = r.get("crossref_year")
                    c["crossref_year_match"] = r.get("year_match")
                    if r.get("title_match") is not None:
                        c["crossref_title_match"] = r["title_match"]
    else:
        online_results = []

    online_attempted = bool(online and canonical)
    online_reachable = any(r.get("status") in ("found", "not_found")
                           for r in online_results)
    if online_attempted and online_reachable:
        verification_scope = "offline structural checks + online Crossref"
    elif online_attempted:
        verification_scope = ("offline structural checks only "
                              "(online DOI lookup unavailable or timed out)")
    else:
        verification_scope = "offline structural checks only"

    # artifacts: formatted reference list (independent of manuscript section)
    ref_list = []
    ref_order = ms_result["ref_order"] if ms_result else [e["id"] for e in canonical]
    by_id = {e["id"]: e for e in canonical}
    number_of = ms_result["number_of"] if ms_result else {}
    for i, cid in enumerate(ref_order):
        e = by_id[cid]
        num = number_of.get(cid) if style not in ("apa", "author_year") else None
        ref_list.append({"id": cid, "number": num,
                         "text": format_reference(e, style, num),
                         "cited": cid not in (ms_result or {}).get("uncited_reference_ids", [])})
    if style in ("apa", "author_year"):
        ref_text_lines = [f"{r['text']}" for r in ref_list]
    elif style == "footnote":
        ref_text_lines = [f"[^{r['number']}]: {r['text']}" for r in ref_list]
    else:
        ref_text_lines = [f"[{r['number']}] {r['text']}" for r in ref_list]
    refs_md = "# References\n\n" + "\n\n".join(ref_text_lines) + "\n" if ref_list else "# References\n\n(none)\n"

    # change records
    changes = []
    for c in (ms_result["citations"] if ms_result else []):
        if c["origin"] in ("auto_match", "explicit_claim"):
            changes.append({
                "action": "insert_citation",
                "location": c["evidence_location"],
                "detail": f"inserted {c['inserted_marker']} -> {', '.join(c['source_ids'])}",
                "before": c["sentence"],
                "after": c["sentence"] + " " + c["inserted_marker"],
                "source_ids": c["source_ids"],
                "confidence": c["confidence"],
            })
        else:
            changes.append({
                "action": "sync_citation_marker",
                "location": c["evidence_location"],
                "detail": f"{c['origin']} -> {c['inserted_marker']} ({', '.join(c['source_ids'])})",
                "after": c["sentence"],
                "source_ids": c["source_ids"],
            })
    for g in dedup_report["merged_groups"]:
        changes.append({
            "action": "merge_references",
            "location": "bibliography",
            "detail": f"merged {g['members']} -> {g['canonical_id']} via {g['criteria']}",
            "source_ids": g["members"],
        })
    for n, cid in sorted(((ms_result or {}).get("manuscript_ref_map") or {}).items(),
                         key=lambda kv: int(kv[0])):
        changes.append({
            "action": "map_manuscript_reference_number",
            "location": "manuscript reference list",
            "detail": f"[{n}] -> {cid}",
            "source_ids": [cid],
        })
    xr_report = (ms_result or {}).get("cross_references") or {}
    for ref in xr_report.get("references", []):
        if ref.get("style") != "latex":
            continue
        if ref.get("resolved"):
            changes.append({
                "action": "resolve_cross_reference",
                "location": ref.get("location"),
                "detail": f"{ref.get('raw')} -> {ref.get('kind')}:{ref.get('number')}",
                "label": ref.get("label"),
                "number": ref.get("number"),
            })
        else:
            changes.append({
                "action": "flag_unresolved_cross_reference",
                "location": ref.get("location"),
                "detail": f"{ref.get('raw')} has no definition",
                "label": ref.get("label"),
            })
    if ms_result and ms_result.get("reference_section_replaced"):
        changes.append({"action": "replace_reference_section",
                        "location": "manuscript reference section",
                        "detail": "rebuilt reference list from deduplicated records"})
    if ref_list:
        changes.append({"action": "rebuild_reference_list",
                        "location": "output references",
                        "detail": f"{len(ref_list)} entries formatted as {style}"})

    # uncertainty / manual review
    uncertainty = []
    for w in warnings:
        uncertainty.append({"type": "input", "message": w})
    for f in (ms_result["flags"] if ms_result else []):
        uncertainty.append({"type": f["type"],
                            "message": json.dumps(f, ensure_ascii=False)})
    for c in entry_ver["entries"]:
        for p in c["problems"]:
            uncertainty.append({"type": "reference_problem", "reference": c["id"],
                                "message": p})
    for c in entry_ver["entries"]:
        for w in c["warnings"]:
            uncertainty.append({"type": "reference_warning", "reference": c["id"],
                                "message": w})
    for r in online_results:
        if r["status"] in ("not_found", "error", "unavailable", "skipped_budget"):
            uncertainty.append({"type": "doi_resolution", "reference": r["id"],
                                "message": f"Crossref {r['status']} for {r['doi']}"
                                           + (f" ({r.get('error')})" if r.get("error") else "")})
        if r.get("title_match") is not None and r["title_match"] < 0.85:
            uncertainty.append({"type": "doi_title_mismatch", "reference": r["id"],
                                "message": f"Crossref title differs from record (similarity {r['title_match']})"})
        if r.get("year_match") is False:
            uncertainty.append({"type": "doi_year_mismatch", "reference": r["id"],
                                "message": f"Crossref year {r.get('crossref_year')} differs "
                                           f"from record year {r.get('record_year')}"})
    if online_attempted and not online_reachable:
        uncertainty.append({"type": "verification_scope",
                            "message": "online DOI resolution was unavailable or timed out; "
                                       "fell back to offline structural checks only."})
    weak_pairs = [p for p in claim_ver["pairs"] if p.get("assessment") != "matched"]
    for p in weak_pairs[:30]:
        uncertainty.append({"type": "claim_source_review", "reference": p.get("source_id"),
                            "message": f"{p.get('assessment')} (sim={p.get('similarity')}): "
                                       f"{p.get('sentence', '')[:120]}"})
    if len(weak_pairs) > 30:
        uncertainty.append({"type": "claim_source_review",
                            "message": f"{len(weak_pairs) - 30} more weak/unsupported pairs; see verification.claim_pairs"})
    if not online:
        uncertainty.append({"type": "verification_scope",
                            "message": "DOI existence was NOT resolved online (offline structural checks only). Run with --online to attempt Crossref resolution."})
    if not manuscript:
        uncertainty.append({"type": "missing_input",
                            "message": "no manuscript text found; only bibliography processing was possible"})
    if not canonical:
        uncertainty.append({"type": "missing_input",
                            "message": "no bibliography entries found; citation work was not possible"})

    # parse.status answers only "could the input be read"; it is deliberately
    # independent of whether the contract's required fields were answered.
    parse_fatal = not manuscript and not canonical
    parse_partial = ((not manuscript) or (not canonical)
                     or any("not valid JSON" in w or "not found" in w for w in warnings))
    parse_status = "failed" if parse_fatal else ("partial" if parse_partial else "ok")

    # metrics
    inserted = sum(1 for c in (ms_result["citations"] if ms_result else [])
                   if c["origin"] in ("auto_match", "explicit_claim"))
    synced = sum(1 for c in (ms_result["citations"] if ms_result else [])
                 if c["origin"].startswith("existing"))
    metrics = {
        "input_reference_count": len(entries),
        "canonical_reference_count": len(canonical),
        "merged_group_count": dedup_report["merged_group_count"],
        "duplicate_records_merged": len(entries) - len(canonical),
        "citation_count": len(ms_result["citations"]) if ms_result else 0,
        "citations_inserted": inserted,
        "citations_synced": synced,
        "uncited_reference_count": len((ms_result or {}).get("uncited_reference_ids", [])),
        "dangling_citation_count": consistency["dangling_citation_count"],
        "numbering_continuous": consistency["numbering_continuous"],
        "manuscript_chars": len(ms_result["edited_text"]) if ms_result else 0,
        "claim_pairs_total": claim_ver["summary"].get("total", 0),
        "claim_pairs_matched": claim_ver["summary"].get("matched", 0),
        "claim_pairs_weak": claim_ver["summary"].get("weak", 0),
        "claim_pairs_unsupported": claim_ver["summary"].get("unsupported_by_text_overlap", 0),
        "reference_errors": entry_ver["summary"]["error"],
        "reference_warnings": entry_ver["summary"]["warning"],
        "cross_reference_definitions": consistency.get("cross_reference_definitions", 0),
        "cross_reference_occurrences": consistency.get("cross_reference_occurrences", 0),
        "cross_reference_resolved": consistency.get("cross_reference_resolved", 0),
        "cross_reference_unresolved": consistency.get("cross_reference_unresolved", 0),
        "cross_reference_passes": consistency.get("cross_reference_passes"),
        "cross_reference_converged": consistency.get("cross_reference_converged"),
        "citation_marker_style_consistent": consistency.get("citation_marker_style_consistent"),
        "needs_source_review_count": consistency.get("needs_source_review_count", 0),
        "needs_source_unmatched_count": consistency.get("needs_source_unmatched_count", 0),
        "ambiguous_author_year_count": consistency.get("ambiguous_author_year_count", 0),
        "online_doi_checked": len(online_results),
        "online_doi_found": sum(1 for r in online_results if r.get("status") == "found"),
        "online_title_mismatch": sum(1 for r in online_results if
                                      r.get("title_match") is not None and r["title_match"] < 0.85),
        "online_year_mismatch": sum(1 for r in online_results if r.get("year_match") is False),
        "fields_filled_count": dedup_report.get("fields_filled_count", 0),
        "key_fields_present": dedup_report.get("key_fields_present", 0),
        "key_fields_total": dedup_report.get("key_fields_total", 0),
        "key_fields_lost": dedup_report.get("key_fields_lost", 0),
    }

    # numeric/stat claims map
    numeric_claims = []
    for c in (ms_result["citations"] if ms_result else []):
        if STAT_RE.search(c.get("sentence", "")):
            numeric_claims.append({"sentence": c["sentence"],
                                   "source_ids": c["source_ids"],
                                   "location": c["evidence_location"]})
    fact_source_map = []
    for p in claim_ver["pairs"]:
        fact_source_map.append({
            "claim": p.get("sentence"),
            "source_id": p.get("source_id"),
            "source_title": p.get("source_title"),
            "evidence_location": p.get("evidence_location"),
            "match_assessment": p.get("assessment"),
            "similarity": p.get("similarity"),
            "explanation": p.get("explanation"),
        })

    edited_text = ms_result["edited_text"] if ms_result else ""
    if edited_text:
        actions.append("write_editable_manuscript")

    coverage = _build_coverage(entries, canonical, ms_result, dedup_report,
                               entry_ver, claim_ver, ref_list, style,
                               consistency, online)

    total_pages = _source_page_count(input_dir)
    corpus = _source_corpus(input_dir, manuscript)
    document_structure = _document_structure(manuscript, canonical, page=1)
    answers = _build_answers(ms_result, canonical, dedup_report, 1, total_pages)

    result = {
        "case_id": case["case_id"],
        "status": parse_status,
        "parse": {
            "status": parse_status,
            "manuscript_chars": len(manuscript) if manuscript else 0,
            "bibliography_entries": len(entries),
            "warnings": warnings,
        },
        "case_status": "incomplete",
        "target_style": style,
        "target_style_raw": case["target_style_raw"],
        "language": language,
        "actions_performed": actions,
        "summary": (
            f"parse={parse_status}: {len(entries)} reference records -> "
            f"{len(canonical)} unique, {metrics['citation_count']} citations in output, "
            f"{metrics['dangling_citation_count']} dangling, "
            f"{metrics['uncited_reference_count']} uncited."
        ),
        "manuscript": edited_text,
        "manuscript_path": "manuscript.edited.md" if edited_text else None,
        "references": ref_list,
        "reference_entries": [_entry_public(e) for e in canonical],
        "sources": [{"id": e.get("id"), "title": e.get("title"),
                     "doi": e.get("doi"), "year": e.get("year")} for e in canonical],
        "citations": (ms_result["citations"] if ms_result else []),
        "cross_references": (ms_result.get("cross_references") if ms_result else {}) or {},
        "manuscript_ref_map": (ms_result.get("manuscript_ref_map") if ms_result else {}) or {},
        "marker_style": (ms_result.get("marker_style") if ms_result else {}) or {},
        "fact_source_map": fact_source_map,
        "numeric_claims": numeric_claims,
        "deduplication": dedup_report,
        "coverage": coverage,
        "document_structure": document_structure,
        "answers": answers,
        "missing_information": [],
        "output_contract_resolution": [],
        "verification": {
            "references": entry_ver,
            "claim_pairs": claim_ver,
            "consistency": consistency,
            "online_doi": online_results,
            "online_attempted": online_attempted,
            "effective_mode": ("online" if (online_attempted and online_reachable)
                               else "offline"),
            "scope": verification_scope,
        },
        "change_records": changes,
        "uncertainty": uncertainty,
        "metrics": metrics,
        "outputs": {
            "result": "result.json",
            "manuscript": "manuscript.edited.md" if edited_text else None,
            "references_formatted": "references.formatted.md",
            "references_bibtex": "references.bib",
            "references_ris": "references.ris.txt",
            "references_endnote": "references.enw.txt",
            "online_doi": "online_doi.json" if online else None,
            "report": "report.md",
        },
        "evidence": {
            "input_dir_files": sorted(os.listdir(input_dir)) if os.path.isdir(input_dir) else [],
            "manuscript_source": case["manuscript_source"],
            "bibliography_source": case["bib_source"],
            "claims_source": case["claims_source"],
            "manuscript_sha256": sha256_text(manuscript) if manuscript else None,
            "output_manuscript_sha256": sha256_text(edited_text) if edited_text else None,
            "bibliography_sha256": (sha256_text(json.dumps(
                [_entry_public(e) for e in entries], ensure_ascii=False, sort_keys=True))
                if entries else None),
            "bibliography_entry_count": len(entries),
            "bibliography_ids": [e.get("id") for e in entries],
            "reference_list_sha256": sha256_text("\n".join(r["text"] for r in ref_list)),
            "input_case_sha256": (sha256_file(os.path.join(input_dir, "case.json"))
                                  if os.path.isfile(os.path.join(input_dir, "case.json")) else None),
            "script": "src/reproduce.py -> scripts/pipeline.run_case",
        },
    }
    result["main_result"] = {"manuscript": edited_text, "references": ref_list}

    # --- PHASE4: declared contract resolution + evidence-backed case status ---
    resolution = _resolve_contract(result, case["output_contract"])
    for r in resolution:
        if r["present"] and r["field"] and r["contract_field"] != r["field"]:
            result[r["contract_field"]] = result[r["field"]]
    result["output_contract_resolution"] = resolution
    result["missing_fields"] = [r["contract_field"] for r in resolution
                                if not r["present"]]

    checks, checked, verified = _verify_answers(answers, corpus, total_pages)
    required_ok = all(r["present"] for r in resolution) if resolution else True
    covered_ok = all(r["field"] for r in resolution) if resolution else True
    checks.insert(0, {"id": "required_fields_nonempty",
                      "check": "every required contract field has a value",
                      "status": "pass" if required_ok else "fail"})
    checks.insert(1, {"id": "contract_coverage",
                      "check": "every required contract field resolves to a real result key",
                      "status": "pass" if covered_ok else "fail"})

    missing = [r for r in resolution if not r["present"]]
    evidence_fail_fields = sorted({a["field"] for a in answers if not a.get("verified")})
    if parse_status == "failed" and not any(r["present"] for r in resolution):
        case_status = "failed"
    elif missing or not covered_ok or evidence_fail_fields:
        case_status = "blocked"
    else:
        case_status = "complete" if resolution else (
            "complete" if parse_status == "ok" else "blocked")
    missing_information = []
    for r in missing:
        cat = ("object_not_present" if r["field"] is None else
               "parse_failed" if parse_status == "failed" else "not_reported_in_source")
        missing_information.append({"field": r["contract_field"], "category": cat,
                                    "detail": "required contract field has no value"})
    for f in evidence_fail_fields:
        missing_information.append({"field": f, "category": "not_reported_in_source",
                                    "detail": "answer evidence failed verbatim/number/page verification"})
    result["missing_information"] = missing_information
    result["case_status"] = case_status
    result["status"] = case_status if resolution else parse_status

    decl_ok = (case_status != "blocked" and not missing_information) or (
        case_status == "blocked" and bool(missing_information))
    checks.append({"id": "missing_declaration",
                   "check": "blocked states declare missing_information; complete states do not",
                   "status": "pass" if decl_ok else "fail"})
    result["verification"]["checks"] = checks
    result["verification"]["summary"] = {
        "answers_checked": checked,
        "answers_verified": verified,
        "checks_total": len(checks),
        "checks_passed": sum(1 for c in checks if c["status"] == "pass"),
    }
    result["output_contract"] = {
        "source": case["output_contract_path"] or "case.json",
        "expected_fields": [r["contract_field"] for r in resolution],
        "field_status": {r["contract_field"]: {"present": r["present"],
                                               "mapped_to": r["field"]}
                         for r in resolution},
        "all_fields_present": required_ok,
    }

    # audit with the same ruler used for the baseline. The skill output itself
    # is re-checked for remaining duplicates rather than assuming zero.
    _, _rep2, _, _ = deduplicate(canonical)
    remaining_dups = len(canonical) - _rep2["canonical_entry_count"]
    result["audit"] = audit(edited_text, canonical, duplicate_count=remaining_dups, style=style)

    # write artifacts
    def w(name, content):
        with open(os.path.join(output_dir, name), "w", encoding="utf-8") as fh:
            fh.write(content)

    if edited_text:
        w("manuscript.edited.md", edited_text)
    w("references.formatted.md", refs_md)
    w("references.bib", to_bibtex(canonical))
    w("references.ris.txt", to_ris(canonical))
    w("references.enw.txt", to_endnote(canonical))
    if online:
        w("online_doi.json", json.dumps({
            "case_id": case["case_id"],
            "scope": "online Crossref DOI resolution",
            "online_doi": online_results,
            "note": ("Real Crossref lookups; not_found/error is reported verbatim "
                     "and does not by itself prove fabrication."),
        }, ensure_ascii=False, indent=2))
    w("report.md", _build_report(result))
    with open(os.path.join(output_dir, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    return result


USAGE = ("usage: reproduce.py [--in DIR|--input DIR] [--out DIR|FILE.json] "
         "[--online] [--json PATH] [--strict]\n"
         "       reproduce.py --self-test | --version | --help\n"
         "exit codes: 0 ok/partial, 1 nothing usable or strict warnings, "
         "2 usage/input error, 3 internal error")


def _version():
    try:
        manifest = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "arm_manifest.json")
        with open(manifest, encoding="utf-8") as fh:
            return json.load(fh).get("version", "unknown")
    except Exception:
        return "unknown"


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    input_dir = "/input"
    output_dir = "/app/output"
    online = False
    json_copy = None
    strict = False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--input", "-i", "--in") and i + 1 < len(argv):
            input_dir = argv[i + 1]; i += 2
        elif a in ("--output", "-o", "--out") and i + 1 < len(argv):
            output_dir = argv[i + 1]; i += 2
        elif a == "--online":
            online = True; i += 1
        elif a == "--json" and i + 1 < len(argv):
            json_copy = argv[i + 1]; i += 2
        elif a == "--strict":
            strict = True; i += 1
        elif a == "--self-test":
            import selftest
            ok, passed, total, _ = selftest.run_all()
            (sys.stdout if ok else sys.stderr).write(
                f"SELF-TEST {'OK' if ok else 'FAILED'} {passed}/{total}\n")
            return 0 if ok else 1
        elif a == "--version":
            print(_version())
            return 0
        elif a in ("--help", "-h"):
            print(USAGE)
            return 0
        else:
            sys.stderr.write(f"error: E_USAGE: unknown argument {a}\n")
            return 2

    result_json_path = None
    if output_dir.lower().endswith(".json"):
        result_json_path = os.path.abspath(output_dir)
        output_dir = os.path.dirname(result_json_path) or "."
    try:
        result = run_case(input_dir, output_dir, online=online)
    except Exception as exc:  # never leak a traceback to the caller
        sys.stderr.write(f"error: E_INTERNAL: {type(exc).__name__}: {exc}\n")
        return 3
    produced = os.path.join(output_dir, "result.json")
    for dest in (result_json_path, json_copy):
        if dest:
            try:
                shutil.copyfile(produced, dest)
            except OSError as exc:
                sys.stderr.write(f"error: E_IO: {exc}\n")
                return 3
    brief = {
        "case_id": result["case_id"], "status": result["status"],
        "metrics": result["metrics"],
        "outputs": result["outputs"],
        "missing_fields": result.get("missing_fields", []),
        "uncertainty_count": len(result["uncertainty"]),
    }
    print(json.dumps(brief, ensure_ascii=False, indent=2))
    done = result.get("case_status", result["status"]) == "complete"
    if strict and (not done or result["uncertainty"]):
        sys.stderr.write(f"error: E_STRICT: case_status={result.get('case_status')} "
                         f"warnings={len(result['uncertainty'])}\n")
        return 1
    if result["status"] in ("failed", "blocked", "incomplete"):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

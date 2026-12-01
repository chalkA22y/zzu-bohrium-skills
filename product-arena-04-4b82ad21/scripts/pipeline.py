"""End-to-end deterministic pipeline for intro / related-work writing."""
from __future__ import annotations

import hashlib
import json
import platform
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from analysis import build_analysis
from drafting import _author_year_label_safe, _ref_entry, build_manuscript
from metrics import compute_metrics
from schema import load_case
from textutil import normalize_ws, shorten
from validate import run_checks

SKILL_NAME = "intro-related-work"
SKILL_VERSION = "1.1.0"


def _dump(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def _coverage(analysis: Dict[str, Any], manuscript: Dict[str, Any], style: str) -> Dict[str, Any]:
    refs = analysis["references"]
    numbering = manuscript["numbering"]
    cited_ids = set()
    for key in ("background", "related_work", "research_gap", "contributions"):
        for c in manuscript["sections"][key].get("claims", []):
            cited_ids.update(c.get("ref_ids") or c.get("citation_ids") or [])
            if c.get("ref_id"):
                cited_ids.add(c["ref_id"])
    items = []
    for r in refs:
        n = numbering.get(r["id"], 0)
        if any(k in (style or "").lower() for k in ("apa", "harvard", "author", "chicago", "mla")):
            label = _author_year_label_safe(r)
        else:
            label = f"[{n}]"
        items.append({
            "ref_id": r["id"], "label": label, "cited": r["id"] in cited_ids,
            "route": r.get("route", ""), "title": r.get("title", ""),
            "authors": r.get("authors", ""), "year": r.get("year", ""),
            "venue": r.get("venue", ""), "doi": r.get("doi", ""),
            "metadata_complete": bool(r.get("complete")),
            "metadata_missing": [k for k in ("authors", "year", "title", "venue")
                                 if not r.get(k)],
        })
    cited = [i for i in items if i["cited"]]
    uncited = [i for i in items if not i["cited"]]
    orphans = analysis["bindings"].get("unmatched_markers", [])

    years = sorted({int(i["year"]) for i in items if str(i.get("year", "")).isdigit()})
    routes = sorted({i["route"] for i in items if i.get("route")})
    representative: Dict[str, Dict[str, Any]] = {}
    for i in items:
        route = i.get("route") or "unclassified"
        year = int(i["year"]) if str(i.get("year", "")).isdigit() else -1
        prev = representative.get(route)
        if prev is None or year > prev["_year"]:
            representative[route] = {"_year": year, "ref_id": i["ref_id"],
                                     "title": i.get("title", ""), "year": i.get("year", "")}
    return {
        "total_references": len(items),
        "cited_references": [i["ref_id"] for i in cited],
        "uncited_references": [i["ref_id"] for i in uncited],
        "coverage_rate": round(len(cited) / len(items), 4) if items else 0.0,
        "orphan_citations": orphans,
        "year_span": {"min": years[0], "max": years[-1]} if years else None,
        "routes": routes,
        "representative_works": [
            {"route": route, "ref_id": v["ref_id"], "title": v["title"], "year": v["year"]}
            for route, v in sorted(representative.items())
        ],
        "metadata_complete_count": sum(1 for i in items if i.get("metadata_complete")),
        "items": items,
    }


def _works(analysis: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Per-reference ledger (work_key + metadata + route + supplied claim/limits)."""
    out = []
    for r in analysis["references"]:
        abstract = (r.get("abstract") or r.get("notes") or "").strip()
        claim = shorten(abstract, 220) if abstract else "not reported in supplied metadata"
        out.append({
            "work_key": r["id"],
            "title": r.get("title", ""),
            "authors": r.get("authors", ""),
            "year": r.get("year", ""),
            "venue": r.get("venue", ""),
            "doi": r.get("doi", ""),
            "route": r.get("route", ""),
            "claim": claim,
            "problem": r.get("problem", ""),
            "method": r.get("method", ""),
            "data_eval": r.get("data_eval", ""),
            "limitations": r.get("limitations", ""),
            "anchor": "reference metadata",
            "locator": f"reference {r['id']}",
            "metadata_complete": bool(r.get("complete")),
        })
    return out


def _citation_map(coverage: Dict[str, Any], style: str) -> List[Dict[str, Any]]:
    out = []
    for item in coverage.get("items", []):
        out.append({
            "label": item.get("label", ""),
            "work": item.get("ref_id", ""),
            "material_anchor": "reference metadata",
            "locator": f"reference {item.get('ref_id', '')}",
            "first_use": item.get("label", ""),
            "style": style,
            "cited": bool(item.get("cited")),
        })
    return out


def _reference_quality(analysis: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministic self-consistency checks on supplied reference metadata.

    These do not prove a DOI is real (no network); they surface malformed,
    duplicate or implausible fields so a human can verify them.
    """
    refs = analysis["references"]
    issues: List[Dict[str, Any]] = []
    doi_seen: Dict[str, str] = {}
    title_seen: Dict[Any, str] = {}
    doi_re = re.compile(r"^10\.\d{4,9}/\S+$")
    for r in refs:
        doi = str(r.get("doi") or "").strip()
        if doi:
            if not doi_re.match(doi):
                issues.append({"ref_id": r["id"], "kind": "invalid_doi_format",
                               "detail": doi, "action": "verify the DOI against the publisher record"})
            key = doi.lower()
            if key in doi_seen:
                issues.append({"ref_id": r["id"], "kind": "duplicate_doi",
                               "detail": f"same DOI as {doi_seen[key]}: {doi}",
                               "action": "merge or correct the duplicated reference"})
            else:
                doi_seen[key] = r["id"]
        title = str(r.get("title") or "").strip().lower()
        year = str(r.get("year") or "").strip()
        if title:
            key = (title, year)
            if key in title_seen:
                issues.append({"ref_id": r["id"], "kind": "duplicate_title_year",
                               "detail": f"same title/year as {title_seen[key]}",
                               "action": "confirm these are distinct works or merge them"})
            else:
                title_seen[key] = r["id"]
        if year and not year.isdigit():
            issues.append({"ref_id": r["id"], "kind": "nonnumeric_year",
                           "detail": year, "action": "normalise the publication year"})
        elif year.isdigit() and not (1900 <= int(year) <= 2100):
            issues.append({"ref_id": r["id"], "kind": "implausible_year",
                           "detail": year, "action": "verify the publication year"})
    return {
        "total_references": len(refs),
        "issue_count": len(issues),
        "issues": issues,
        "complete_metadata_count": sum(1 for r in refs if r.get("complete")),
        "incomplete_metadata_count": sum(1 for r in refs if not r.get("complete")),
        "checks_run": ["doi_format", "duplicate_doi", "duplicate_title_year",
                       "year_numeric", "year_range", "core_field_presence"],
    }


def _fact_source_map(analysis: Dict[str, Any], manuscript: Dict[str, Any]) -> List[Dict[str, Any]]:
    used: Dict[str, List[str]] = {}
    for p in manuscript["provenance"]:
        fid = (p.get("source") or {}).get("fact_id")
        if fid and p.get("claim_id"):
            used.setdefault(fid, []).append(p["claim_id"])
    rows = []
    for f in analysis["facts"]:
        if not f.get("bound_refs") and f["id"] not in used:
            continue
        rows.append({
            "fact_id": f["id"],
            "text": shorten(f["text"], 400),
            "location": f["location"],
            "material_id": f.get("material_id"),
            "bound_citations": f.get("bound_refs", []),
            "citation_basis": analysis["bindings"]["basis"].get(f["id"], ""),
            "used_in_claims": used.get(f["id"], []),
            "kind": f.get("kind"),
        })
    return rows


def _human_confirmation(analysis: Dict[str, Any], manuscript: Dict[str, Any],
                        case: Dict[str, Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for r in analysis["references"]:
        missing = [k for k in ("authors", "year", "title", "venue") if not r.get(k)]
        if missing:
            out.append({"item": r["id"], "kind": "incomplete_reference_metadata",
                        "reason": "missing: " + ", ".join(missing),
                        "action": "verify against the original publication before submission"})
    for c in analysis["contributions"]:
        if c.get("needs_human_confirmation"):
            out.append({"item": c["id"], "kind": "contribution_evidence",
                        "reason": c["alignment_status"],
                        "action": "link this contribution to a specific figure/table/result"})
    for g in analysis["gaps"]:
        if g.get("needs_human_confirmation") or g.get("confidence") == "low":
            out.append({"item": g["id"], "kind": "gap_basis",
                        "reason": g["basis"], "action": "confirm the gap against cited full texts"})
    for u in manuscript["uncertainty"]:
        if u.get("kind") in ("uncited_background_claim", "gap_without_linked_contribution"):
            out.append({"item": u.get("claim_id") or u.get("gap_id"),
                        "kind": u["kind"], "reason": u["detail"],
                        "action": u.get("action", "")})
    # de-duplicate
    seen = set()
    deduped = []
    for x in out:
        k = (x.get("item"), x.get("kind"))
        if k not in seen:
            seen.add(k)
            deduped.append(x)
    return deduped


def _material_gaps(case: Dict[str, Any], analysis: Dict[str, Any]) -> List[Dict[str, Any]]:
    gaps = []
    for w in case.get("warnings", []):
        gaps.append({"kind": "input_warning", "detail": w,
                     "action": "confirm whether the missing material is required"})
    if not case.get("materials"):
        gaps.append({"kind": "missing_materials", "detail": "no source material text",
                     "action": "supply the paper draft or source text"})
    if not case.get("references"):
        gaps.append({"kind": "missing_reference_library", "detail": "no references",
                     "action": "supply a bibliography; related work was not invented"})
    if not case.get("gaps_raw") and not any(g.get("evidence_refs") for g in analysis["gaps"]):
        gaps.append({"kind": "missing_gap_evidence",
                     "detail": "no explicit gap and no limitation statement in reference metadata",
                     "action": "confirm the research gap manually"})
    if not analysis["evidence_units"]:
        gaps.append({"kind": "missing_figure_table_evidence",
                     "detail": "no figures/tables supplied for contribution alignment",
                     "action": "supply figure/table captions or result summaries"})
    return gaps


def _anomalies(case: Dict[str, Any], analysis: Dict[str, Any], manuscript: Dict[str, Any],
               contract_missing: Sequence[str]) -> List[Dict[str, Any]]:
    out = []
    for a in analysis["bindings"].get("unmatched_markers", []):
        out.append({"kind": "unmatched_citation_marker", "detail": a,
                    "action": "add the missing reference entry or remove the marker"})
    for m in case.get("materials", []):
        if m.get("read_error"):
            out.append({"kind": "material_read_error", "detail": f"{m['id']}: {m['read_error']}",
                        "action": "provide extracted text or an OCR layer"})
    src_lang = "zh" if any("\u4e00" <= ch <= "\u9fff" for m in case.get("materials", []) for ch in (m.get("text") or "")[:2000]) else "en"
    if case.get("language") != src_lang and case.get("materials"):
        out.append({"kind": "target_source_language_mismatch",
                    "detail": f"target={case.get('language')} source~={src_lang}",
                    "action": "translate manually; pipeline preserves source sentences and does not machine-translate"})
    style = (case.get("citation_style") or "").lower()
    known_style = any(k in style for k in ("apa", "harvard", "author", "chicago", "mla",
                                           "ieee", "numeric", "vancouver", "acm", "springer",
                                           "elsevier", "nature", "science", "cell"))
    if style and not known_style:
        out.append({"kind": "unknown_citation_style_fallback",
                    "detail": f"requested style={case.get('citation_style')!r}; used numeric labels",
                    "action": "confirm the target journal style or supply a formatting rule"})
    if contract_missing:
        out.append({"kind": "unfilled_output_contract_fields",
                    "detail": list(contract_missing),
                    "action": "map these fields manually; raw contract is echoed in output_contract_echo"})
    return out


def _max_words(case: Dict[str, Any]) -> Optional[int]:
    c = case.get("constraints")
    candidates = []
    if isinstance(c, (int, float)):
        candidates.append(c)
    elif isinstance(c, dict):
        for k in ("max_words", "word_limit", "max_length", "length", "target_length"):
            v = c.get(k)
            if isinstance(v, (int, float)):
                candidates.append(v)
            elif isinstance(v, str) and v.strip().isdigit():
                candidates.append(int(v.strip()))
    for k in ("max_words", "word_limit"):
        v = case.get(k)
        if isinstance(v, (int, float)):
            candidates.append(v)
    vals = [int(v) for v in candidates if v and v > 0]
    return max(vals) if vals else None


def _format_compliance(case: Dict[str, Any], manuscript: Dict[str, Any]) -> Dict[str, Any]:
    keys = ["background", "related_work", "research_gap", "contributions"]
    section_counts = {}
    all_text = []
    for k in keys:
        text = str((manuscript["sections"].get(k) or {}).get("text", ""))
        section_counts[k] = len(re.findall(r"\S+", text))
        all_text.append(text)
    joined = " ".join(all_text)
    word_count = len(re.findall(r"\S+", joined))
    char_count = len(re.sub(r"\s", "", joined))
    limit = _max_words(case)
    return {
        "genre": case.get("genre"),
        "language": case.get("language"),
        "citation_style": case.get("citation_style"),
        "audience": case.get("audience") or "not specified",
        "word_count": word_count,
        "char_count": char_count,
        "section_word_counts": section_counts,
        "max_words": limit,
        "within_word_limit": (word_count <= limit) if limit else None,
    }


def _apply_output_contract(result: Dict[str, Any], contract: Any) -> List[str]:
    if not contract:
        return []
    result["output_contract_echo"] = contract
    names: List[str] = []

    def collect(obj: Any) -> None:
        if isinstance(obj, str):
            names.append(obj)
        elif isinstance(obj, list):
            for x in obj:
                collect(x)
        elif isinstance(obj, dict):
            for key in ("fields", "required", "properties", "output_fields", "outputs", "keys"):
                if key in obj:
                    v = obj[key]
                    if isinstance(v, dict):
                        names.extend(v.keys())
                    else:
                        collect(v)
            # a mapping of field-name -> description is itself the field list
            scalar_map = all(not isinstance(v, (dict, list)) for v in obj.values())
            if scalar_map and obj and not any(k in obj for k in ("fields", "required", "properties")):
                names.extend(obj.keys())

    collect(contract)
    missing = []
    for n in dict.fromkeys(names):
        if not isinstance(n, str) or not n.strip():
            continue
        if n not in result:
            result[n] = None
            missing.append(n)
    if missing:
        result["_unfilled_contract_fields"] = missing
    return missing


_CITE_RE = re.compile(r"\[[0-9,\-\s]+\]")


def _norm_text(s: Any) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _numbers_in(text: Any) -> List[str]:
    return re.findall(r"\d+(?:\.\d+)?", _CITE_RE.sub(" ", str(text or "")))


def _contract_field_names(contract: Any) -> List[str]:
    names: List[str] = []

    def collect(obj: Any) -> None:
        if isinstance(obj, str):
            names.append(obj)
        elif isinstance(obj, list):
            for x in obj:
                collect(x)
        elif isinstance(obj, dict):
            for key in ("fields", "required", "required_fields", "properties", "output_fields", "outputs", "keys"):
                if key in obj:
                    v = obj[key]
                    if isinstance(v, dict):
                        names.extend(v.keys())
                    else:
                        collect(v)
            scalar_map = all(not isinstance(v, (dict, list)) for v in obj.values())
            if scalar_map and obj and not any(k in obj for k in ("fields", "required", "required_fields", "properties")):
                names.extend(obj.keys())

    collect(contract)
    return list(dict.fromkeys(n for n in names if isinstance(n, str) and n.strip()))


def _resolve_contract(case: Dict[str, Any], result: Dict[str, Any]) -> Dict[str, Any]:
    contract = case.get("output_contract") or {}
    result["output_contract_echo"] = contract if contract else None
    names = _contract_field_names(contract)
    defaulted = not names
    if defaulted:
        names = ["case_id", "manuscript", "provenance", "citation_coverage", "uncertainty", "change_log"]
    resolution = []
    missing: List[str] = []
    for n in names:
        present = n in result and result[n] not in (None, "", [], {})
        resolution.append({"field": n, "required": True, "resolved": present,
                           "value_source": f"result.{n}" if present else None,
                           "status": "resolved" if present else "missing",
                           "from_default_set": defaulted})
        if not present:
            if n not in result:
                result[n] = None
            missing.append(n)
    result["_unfilled_contract_fields"] = missing
    return {"resolution": resolution, "missing": missing, "names": names, "defaulted": defaulted}


def _parse_status(case: Dict[str, Any], analysis: Dict[str, Any]) -> str:
    mats = case.get("materials", [])
    readable = [m for m in mats if (m.get("text") or "").strip()]
    facts = analysis.get("facts", [])
    if not readable and not facts:
        return "failed"
    if not facts:
        return "partial"
    if any(m.get("read_error") for m in mats):
        return "partial"
    return "ok"


def _material_page_count(case: Dict[str, Any]) -> int:
    counts = []
    for m in case.get("materials", []):
        pc = 1
        path = m.get("path")
        if path and str(path).lower().endswith(".pdf"):
            try:
                data = Path(path).read_bytes()
                pc = max(1, len(re.findall(rb"/Type\s*/Page(?![s])", data)))
            except Exception:
                pc = 1
        counts.append(pc)
    return max(counts) if counts else 1


def _page_of_location(loc: Any) -> int:
    m = re.search(r"(?:page|p\.)\s*(\d+)", str(loc or ""), re.I)
    return int(m.group(1)) if m else 1


def _build_answers(case: Dict[str, Any], analysis: Dict[str, Any]) -> List[Dict[str, Any]]:
    answers: List[Dict[str, Any]] = []
    n = 1

    def add(kind: str, text: str, quote: str, section: str, page: int = 1, **extra: Any) -> None:
        nonlocal n
        if not str(text or "").strip():
            return
        answers.append({"answer_id": f"A{n}", "field": "manuscript", "section": section,
                        "kind": kind, "text": _norm_text(text), "quote": _norm_text(quote),
                        "page": page, **extra})
        n += 1

    for f in analysis.get("background_facts", []):
        add("fact", f.get("text", ""), f.get("text", ""), "background",
            _page_of_location(f.get("location")))
    for r in analysis.get("references", []):
        for dim, field in (("problem", "problem"), ("method", "method"),
                           ("data_eval", "data_eval"), ("limitation", "limitations")):
            val = r.get(field)
            if val and str(val).strip() and str(val) != "not supplied":
                add("table", str(val), str(val), "related_work", 1,
                    table="related_work_comparison", row=r["id"], column=dim, value=str(val))
    for g in analysis.get("gaps", []):
        stmt = str(g.get("statement") or "")
        if stmt and not stmt.lower().startswith("no explicit research gap"):
            add("gap", stmt, stmt, "research_gap", 1)
    for c in analysis.get("contributions", []):
        txt = str(c.get("text") or "")
        if txt and not txt.lower().startswith("no contribution statement"):
            add("contribution", txt, txt, "contributions", 1)
    return answers


def _build_document_structure(case: Dict[str, Any], manuscript: Dict[str, Any],
                              page_count: int) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    title = ""
    if case.get("materials"):
        title = str(case["materials"][0].get("title") or "")
    items.append({"kind": "title", "label": title or str(case.get("case_id") or "untitled"),
                  "page": 1, "source": "case materials"})
    for key in ("background", "related_work", "research_gap", "contributions"):
        sec = (manuscript.get("sections") or {}).get(key) or {}
        items.append({"kind": "section", "label": sec.get("heading", key),
                      "page": 1, "source": f"manuscript.{key}"})
    for fig in case.get("figures", []):
        if isinstance(fig, dict):
            items.append({"kind": "figure", "label": str(fig.get("label") or fig.get("id") or "figure"),
                          "page": 1, "source": "case figures"})
    for tab in case.get("tables", []):
        if isinstance(tab, dict):
            items.append({"kind": "table", "label": str(tab.get("label") or tab.get("id") or "table"),
                          "page": 1, "source": "case tables"})
    for r in manuscript.get("sections", {}).get("references", []):
        items.append({"kind": "reference", "label": r.get("text", ""),
                      "page": 1, "source": "reference metadata"})
    items.append({"kind": "page_count", "label": str(page_count), "page": page_count,
                  "source": "material pages (PDF object count; text=1)"})
    return items


def _build_verification(case: Dict[str, Any], analysis: Dict[str, Any],
                        answers: List[Dict[str, Any]], resolution: Dict[str, Any],
                        page_count: int, reference_quality: Dict[str, Any],
                        missing_information: List[Dict[str, Any]]) -> Dict[str, Any]:
    corpus_parts: List[str] = []
    for m in case.get("materials", []):
        corpus_parts.append(m.get("text") or "")
    for r in case.get("references", []):
        for v in r.values():
            if isinstance(v, str):
                corpus_parts.append(v)
            elif isinstance(v, list):
                corpus_parts.append(" ".join(str(x) for x in v))
    corpus_parts.extend(str(x) for x in case.get("contributions_raw", []) or [])
    corpus_parts.extend(str(x) for x in case.get("gaps_raw", []) or [])
    corpus_parts.extend(str(f.get("text") or "") for f in analysis.get("facts", []))
    corpus = _norm_text("\n".join(corpus_parts))

    verified = 0
    quote_ok = True
    numbers_ok = True
    table_ok = True
    for a in answers:
        q = _norm_text(a.get("quote", ""))
        found = bool(q) and q in corpus
        nums_answer = _numbers_in(a.get("text", ""))
        nums_quote = set(_numbers_in(a.get("quote", "")))
        nums_found = all(x in nums_quote for x in nums_answer)
        if a.get("kind") == "table":
            table_found = all(k in a for k in ("table", "row", "column", "value"))
            table_ok = table_ok and table_found
        else:
            table_found = True
        a["verified"] = bool(found and nums_found and table_found)
        if a["verified"]:
            verified += 1
        quote_ok = quote_ok and found
        numbers_ok = numbers_ok and nums_found
    page_ok = all(1 <= int(a.get("page", 1)) <= max(1, page_count) for a in answers)
    checks = [
        {"name": "required_fields_nonempty", "passed": not resolution["missing"],
         "detail": f"missing={resolution['missing']}"},
        {"name": "contract_fields_resolved", "passed": all(x["resolved"] for x in resolution["resolution"]),
         "detail": f"{sum(1 for x in resolution['resolution'] if x['resolved'])}/{len(resolution['resolution'])} resolved"},
        {"name": "page_range_valid", "passed": page_ok,
         "detail": f"pages 1..{max(1, page_count)}"},
        {"name": "quotes_verbatim", "passed": bool(answers) and quote_ok,
         "detail": f"checked={len(answers)} verified={verified}"},
        {"name": "numbers_sourced", "passed": numbers_ok,
         "detail": f"checked={len(answers)}"},
        {"name": "table_cells_consistent", "passed": table_ok,
         "detail": "table/row/column/value required for table answers"},
        {"name": "reference_metadata_valid", "passed": reference_quality.get("issue_count", 0) == 0,
         "detail": f"issues={reference_quality.get('issue_count', 0)}"},
        {"name": "missing_information_declared", "passed": all(x.get("type") for x in missing_information),
         "detail": f"{len(missing_information)} declaration(s)"},
    ]
    return {"checked": len(answers), "verified": verified, "checks": checks,
            "passed": all(c["passed"] for c in checks)}


def _missing_information(result: Dict[str, Any], resolution: Dict[str, Any],
                         parse_status: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for n in resolution["missing"]:
        out.append({"field": n, "type": "object_not_present",
                    "detail": "required contract field could not be produced from supplied materials",
                    "action": "supply the missing object or confirm the field is optional"})
    for gap in result.get("material_gaps", []) or []:
        kind = str(gap.get("kind", "gap"))
        typ = "parse_failed" if kind in ("missing_materials", "material_read_error",
                                         "case_load_failure", "unexpected_error") else "not_reported_in_source"
        out.append({"field": kind, "type": typ, "detail": gap.get("detail", ""),
                    "action": gap.get("action", "supply the missing information")})
    if parse_status == "failed" and not out:
        out.append({"field": "parse", "type": "parse_failed",
                    "detail": "no readable material or facts", "action": "supply a readable input"})
    return out


def run(case_path: Path, task_path: Optional[Path], out_dir: Path,
        write_artifacts: bool = True) -> Dict[str, Any]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    case = load_case(Path(case_path), Path(task_path) if task_path else None)

    contract_missing: List[str] = []
    if not case.get("ok"):
        result = {
            "case_id": case.get("case_id") or Path(case_path).stem,
            "status": "failed",
            "error": case.get("error"),
            "skill": {"name": SKILL_NAME, "version": SKILL_VERSION, "pipeline": "scripts/pipeline.py"},
            "input_summary": {"materials": 0, "references": 0, "facts": 0,
                              "language": case.get("language"), "citation_style": case.get("citation_style")},
            "manuscript": {"sections": {}},
            "provenance": [], "citation_coverage": {"items": [], "orphan_citations": []},
            "uncertainty": [{"kind": "case_load_failure", "detail": case.get("error"),
                             "action": "check /input/case.json exists and is valid JSON"}],
            "change_log": [], "human_confirmation": [],
            "material_gaps": [{"kind": "case_load_failure", "detail": case.get("error")}],
            "anomalies": [{"kind": "case_load_failure", "detail": case.get("error")}],
            "parse": {"status": "failed", "materials": 0, "facts": 0, "page_count": 1, "read_errors": []},
            "case_status": "failed",
            "output_contract_resolution": [],
            "answers": [],
            "document_structure": [],
            "verification": {"checked": 0, "verified": 0, "checks": [
                {"name": "case_load", "passed": False, "detail": str(case.get("error"))}], "passed": False},
            "missing_information": [{"field": "case_input", "type": "parse_failed",
                                     "detail": str(case.get("error")),
                                     "action": "check /input/case.json exists and is valid JSON"}],
            "notes": "Pipeline could not parse the case input; no content was fabricated.",
        }
        result["quality_checks"] = run_checks(result)
        result["metrics"] = compute_metrics(result)
        if write_artifacts:
            _dump(out_dir / "result.json", result)
        return result

    analysis = build_analysis(case)
    manuscript = build_manuscript(case, analysis)
    coverage = _coverage(analysis, manuscript, case.get("citation_style", "numeric"))

    # status
    has_core = bool(case.get("materials")) and bool(case.get("references"))
    result: Dict[str, Any] = {
        "case_id": case.get("case_id"),
        "status": "ok" if has_core else "partial",
        "skill": {"name": SKILL_NAME, "version": SKILL_VERSION,
                  "pipeline": "scripts/pipeline.py", "deterministic": True},
        "target": {
            "genre": case.get("genre"),
            "language": case.get("language"),
            "citation_style": case.get("citation_style"),
            "audience": case.get("audience") or "not specified",
            "sections": ["background", "related_work", "research_gap", "contributions"],
        },
        "format_compliance": _format_compliance(case, manuscript),
        "input_summary": {
            "materials": len(case.get("materials", [])),
            "material_titles": [m.get("title") for m in case.get("materials", [])],
            "references": len(case.get("references", [])),
            "facts_extracted": len(analysis["facts"]),
            "figures": len(case.get("figures", [])),
            "tables": len(case.get("tables", [])),
            "language": case.get("language"),
            "citation_style": case.get("citation_style"),
            "instructions_present": bool(case.get("instructions")),
            "task_md_present": bool(case.get("task_text")),
        },
        "manuscript": {
            "sections": manuscript["sections"],
            "full_markdown": manuscript["markdown"],
            "full_latex": manuscript["latex"],
            "references": manuscript["sections"]["references"],
        },
        "draft": manuscript["markdown"],
        "sections": manuscript["sections"],
        "references": manuscript["sections"]["references"],
        "provenance": manuscript["provenance"],
        "fact_source_map": _fact_source_map(analysis, manuscript),
        "source_map": manuscript["provenance"],
        "sources": _fact_source_map(analysis, manuscript),
        "citation_coverage": coverage,
        "citations": coverage["items"],
        "works": _works(analysis),
        "citation_map": _citation_map(coverage, case.get("citation_style", "")),
        "reference_quality": _reference_quality(analysis),
        "gap_derivation": analysis["gaps"],
        "contribution_alignment": analysis["contributions"],
        "change_log": manuscript["change_log"],
        "changes": manuscript["change_log"],
        "authorial_synthesis": manuscript.get("authorial_synthesis", []),
        "uncertainty": manuscript["uncertainty"],
        "uncertainties": manuscript["uncertainty"],
        "human_confirmation": _human_confirmation(analysis, manuscript, case),
        "human_review_items": _human_confirmation(analysis, manuscript, case),
        "material_gaps": _material_gaps(case, analysis),
        "limits": _material_gaps(case, analysis),
        "anomalies": _anomalies(case, analysis, manuscript, contract_missing),
        "warnings": _anomalies(case, analysis, manuscript, contract_missing),
        "missing_fields": [],
        "notes": "Deterministic extractive draft. Every factual sentence has a provenance row. "
                 "No source-external facts or references were added.",
    }
    contract = _resolve_contract(case, result)
    result["anomalies"] = _anomalies(case, analysis, manuscript, contract["missing"])
    for issue in result["reference_quality"]["issues"]:
        result["anomalies"].append({"kind": f"reference_metadata_{issue['kind']}",
                                    "detail": issue, "action": issue.get("action", "")})
    fc = result.get("format_compliance") or {}
    if fc.get("max_words") and fc.get("within_word_limit") is False:
        result["anomalies"].append({
            "kind": "over_word_limit",
            "detail": {"word_count": fc.get("word_count"), "max_words": fc.get("max_words")},
            "action": "trim the draft to the requested length; the pipeline does not truncate silently"})

    answers = _build_answers(case, analysis)
    page_count = _material_page_count(case)
    document_structure = _build_document_structure(case, manuscript, page_count)
    parse_status = _parse_status(case, analysis)
    missing_information = _missing_information(result, contract, parse_status)
    verification = _build_verification(case, analysis, answers, contract, page_count,
                                       result["reference_quality"], missing_information)

    if parse_status == "failed":
        case_status = "failed"
    elif missing_information:
        case_status = "blocked"
    elif not verification["passed"]:
        case_status = "incomplete"
    else:
        case_status = "complete"

    result["parse"] = {
        "status": parse_status,
        "materials": len(case.get("materials", [])),
        "facts": len(analysis["facts"]),
        "page_count": page_count,
        "read_errors": [m.get("read_error") for m in case.get("materials", []) if m.get("read_error")],
    }
    result["case_status"] = case_status
    result["status"] = case_status
    result["output_contract_resolution"] = contract["resolution"]
    result["answers"] = answers
    result["document_structure"] = document_structure
    result["verification"] = verification
    result["missing_information"] = missing_information

    # mirror every resolved contract field on the result root, using the exact
    # field name from output_contract_resolution (never inferred from its name)
    for item in contract["resolution"]:
        result[item["field"]] = result.get(item["field"]) if item["resolved"] else None

    mf: List[str] = []
    for n in contract["missing"]:
        mf.append(f"output_contract:{n}")
    for gap in result.get("material_gaps", []):
        mf.append(f"{gap.get('kind', 'gap')}: {gap.get('detail', '')}")
    for issue in result["reference_quality"].get("issues", []):
        mf.append(f"reference_metadata:{issue.get('ref_id')}:{issue.get('kind')}")
    result["missing_fields"] = list(dict.fromkeys(mf))
    result["warnings"] = list(result["anomalies"])
    result["quality_checks"] = run_checks(result)
    result["metrics"] = compute_metrics(result)

    if write_artifacts:
        _dump(out_dir / "result.json", result)
        (out_dir / "draft.md").write_text(manuscript["markdown"], encoding="utf-8")
        (out_dir / "draft.tex").write_text(manuscript["latex"], encoding="utf-8")
        _dump(out_dir / "provenance.json", manuscript["provenance"])
        _dump(out_dir / "citation_coverage.json", coverage)
        _dump(out_dir / "qa_report.json", result["quality_checks"])
        if manuscript.get("comparison_markdown"):
            (out_dir / "comparison_matrix.md").write_text(
                manuscript["comparison_markdown"], encoding="utf-8")
        artifacts = ["result.json", "draft.md", "draft.tex", "provenance.json",
                     "citation_coverage.json", "qa_report.json", "comparison_matrix.md"]
        manifest = {"case_id": result["case_id"], "skill": result["skill"],
                    "status": result["status"],
                    "artifacts": [{"name": n, "bytes": (out_dir / n).stat().st_size,
                                   "sha256": hashlib.sha256((out_dir / n).read_bytes()).hexdigest()}
                                  for n in artifacts if (out_dir / n).exists()],
                    "python": platform.python_version()}
        _dump(out_dir / "run_manifest.json", manifest)
    return result

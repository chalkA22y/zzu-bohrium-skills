"""Verification: metadata integrity, citation consistency, claim-source matching."""
import json
import re
import time
import urllib.request
import urllib.error
import urllib.parse

from textutil import doi_is_valid, normalize_doi, title_similarity, find_years
from citations import _match_score

REQUIRED = {
    "article": ["title", "authors", "year", "journal"],
    "book": ["title", "authors", "year", "publisher"],
    "inproceedings": ["title", "authors", "year", "booktitle"],
    "incollection": ["title", "authors", "year", "booktitle", "publisher"],
    "thesis": ["title", "authors", "year"],
    "report": ["title", "year"],
    "web": ["title", "url"],
    "misc": ["title", "year"],
}
SUSPICIOUS_DOI = re.compile(r"(xxxx|example\.com|10\.0000|1234/|doi\.org$)", re.I)


def verify_entries(canonical):
    checks = []
    for e in canonical:
        problems, warnings = [], []
        req = REQUIRED.get(e.get("type"), ["title"])
        missing = [f for f in req if not e.get(f) and not (f == "authors" and e.get("authors"))]
        if missing:
            warnings.append("missing required fields: " + ", ".join(missing))
        if not e.get("authors") and not e.get("year") and not e.get("publisher"):
            problems.append("no authors, year or publisher: cannot confirm this is a real record")
        if e.get("title") and len(e["title"]) < 4:
            problems.append("title is implausibly short")
        if e.get("doi"):
            if not doi_is_valid(e["doi"]):
                problems.append(f"DOI fails syntax check: {e['doi']}")
            if SUSPICIOUS_DOI.search(e["doi"]):
                problems.append(f"DOI looks like a placeholder: {e['doi']}")
        else:
            warnings.append("no DOI; existence not machine-verifiable offline")
        y = e.get("year") or ""
        if y and not re.fullmatch(r"(1[5-9]\d{2}|20\d{2}|n\.d\.)", y):
            warnings.append(f"unusual year value: {y}")
        if not e.get("title"):
            problems.append("missing title")
        status = "ok" if not problems else ("error" if problems else "warning")
        if not problems and warnings:
            status = "warning"
        checks.append({
            "id": e.get("id"),
            "type": e.get("type"),
            "doi_syntax_valid": (doi_is_valid(e.get("doi")) if e.get("doi") else None),
            "doi_resolved": None,
            "status": status,
            "problems": problems,
            "warnings": warnings,
        })
    summary = {
        "entries_checked": len(checks),
        "ok": sum(1 for c in checks if c["status"] == "ok"),
        "warning": sum(1 for c in checks if c["status"] == "warning"),
        "error": sum(1 for c in checks if c["status"] == "error"),
        "with_doi": sum(1 for e in canonical if e.get("doi")),
        "mode": "offline structural checks only; DOI resolution not performed unless --online",
    }
    return {"summary": summary, "entries": checks}


def verify_claims(citations, canonical):
    by_id = {e["id"]: e for e in canonical}
    rows = []
    counts = {"matched": 0, "weak": 0, "unsupported_by_text_overlap": 0}
    for c in citations:
        for cid in c.get("source_ids", []):
            e = by_id.get(cid)
            if not e:
                rows.append({"source_id": cid, "assessment": "missing_reference",
                             "sentence": c.get("sentence", ""),
                             "evidence_location": c.get("evidence_location")})
                continue
            score, basis = _match_score(c.get("sentence", ""), e)
            if score >= 0.22:
                label = "matched"
            elif score >= 0.10:
                label = "weak"
            else:
                label = "unsupported_by_text_overlap"
            counts[label] += 1
            explanation = (
                f"shared terms: {', '.join(basis.get('shared_terms', [])) or 'none'}; "
                f"author mentioned={basis.get('author_mentioned')}; "
                f"year match={basis.get('year_match')}; title-in-sentence={basis.get('title_in_sentence')}"
            )
            rows.append({
                "source_id": cid,
                "source_title": e.get("title"),
                "sentence": c.get("sentence", ""),
                "evidence_location": c.get("evidence_location"),
                "origin": c.get("origin"),
                "similarity": round(score, 3),
                "assessment": label,
                "explanation": explanation,
            })
    summary = dict(counts)
    summary["total"] = len(rows)
    summary["note"] = ("'unsupported_by_text_overlap' flags that the wording does not "
                       "lexically echo the source; it does not prove the citation is wrong. "
                       "Review those pairs manually.")
    return {"summary": summary, "pairs": rows}


def check_consistency(manuscript_result, canonical):
    nums = manuscript_result.get("number_of", {})
    values = sorted(nums.values())
    continuous = (values == list(range(1, len(canonical) + 1)))
    flags = manuscript_result.get("flags", [])
    dangling = [f for f in flags if f["type"] in
                ("dangling_numeric_citation", "unresolved_placeholder")]
    uncited = manuscript_result.get("uncited_reference_ids", [])
    xr = manuscript_result.get("cross_references") or {}
    style = manuscript_result.get("marker_style") or {}
    return {
        "numbering_continuous": continuous,
        "assigned_numbers": len(values),
        "reference_count": len(canonical),
        "dangling_citation_count": len(dangling),
        "dangling_details": dangling,
        "uncited_reference_count": len(uncited),
        "uncited_reference_ids": uncited,
        "needs_source_unmatched_count": sum(
            1 for f in flags if f["type"] == "needs_source_unmatched"),
        "needs_source_review_count": sum(
            1 for f in flags if f["type"] == "needs_source_review"),
        "ambiguous_author_year_count": sum(
            1 for f in flags if f["type"] == "ambiguous_author_year"),
        "cross_reference_definitions": xr.get("definition_count", 0),
        "cross_reference_occurrences": xr.get("reference_count", 0),
        "cross_reference_resolved": xr.get("resolved_count", 0),
        "cross_reference_unresolved": xr.get("unresolved_count", 0),
        "cross_reference_undefined_labels": xr.get("undefined_labels", []),
        "cross_reference_passes": xr.get("passes"),
        "cross_reference_converged": xr.get("converged"),
        "citation_marker_style_consistent": style.get("consistent"),
        "citation_marker_styles": style.get("styles", []),
        "superscript_citation_count": style.get("superscript_count", 0),
    }


def online_verify_dois(entries, timeout=8, max_n=20, total_budget=30):
    """Optional Crossref DOI resolution. Never fabricates: returns real statuses.

    Hard limits: each request is capped at ``timeout`` seconds and the whole
    lookup at ``total_budget`` seconds, so a missing network cannot hang the
    caller's overall budget. Records not reached are marked ``skipped_budget``
    and the caller reports an offline fallback.
    """
    results = []
    start = time.monotonic()
    for e in entries:
        doi = normalize_doi(e.get("doi"))
        if not doi:
            continue
        if len(results) >= max_n:
            break
        remaining = total_budget - (time.monotonic() - start)
        if remaining <= 0.5:
            results.append({"id": e["id"], "doi": doi, "status": "skipped_budget",
                            "crossref_title": None, "title_match": None,
                            "http_status": None, "record_year": e.get("year") or None,
                            "year_match": None, "crossref_year": None,
                            "error": "total time budget exceeded"})
            continue
        rec = {"id": e["id"], "doi": doi, "status": "error", "crossref_title": None,
               "title_match": None, "http_status": None,
               "record_year": e.get("year") or None, "year_match": None,
               "crossref_year": None}
        per_req = max(1, min(timeout, remaining))
        try:
            req = urllib.request.Request(
                "https://api.crossref.org/works/" + urllib.parse.quote(doi),
                headers={"User-Agent": "citation-audit-skill/1.0 (offline-first)"})
            with urllib.request.urlopen(req, timeout=per_req) as resp:
                rec["http_status"] = resp.status
                data = json.loads(resp.read().decode("utf-8", "replace"))
            msg = data.get("message", {})
            title = (msg.get("title") or [""])[0]
            rec["crossref_title"] = title
            rec["status"] = "found"
            rec["title_match"] = round(title_similarity(title, e.get("title", "")), 3)
            rec["crossref_year"] = ((msg.get("issued", {}).get("date-parts") or [[None]])[0][0])
            ry = e.get("year")
            rec["year_match"] = (str(rec["crossref_year"]) == str(ry)
                                 if (rec["crossref_year"] is not None and ry) else None)
        except urllib.error.HTTPError as exc:
            rec["http_status"] = exc.code
            rec["status"] = "not_found" if exc.code == 404 else "error"
            if exc.code != 404:
                rec["error"] = f"HTTP {exc.code}"
        except Exception as exc:  # network unavailable, timeout, parse error
            rec["status"] = "unavailable"
            rec["error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
        results.append(rec)
    return results

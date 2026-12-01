"""Generic, skill-independent manuscript/reference auditor.

Used to score BOTH the naive baseline and the skill output with the same ruler,
so the comparison in RESULTS.md is reproducible from code.
"""
import re

from textutil import sentence_split, normalize_title
from citations import (
    REF_HEAD, PH_PATTERNS, NUM_RE, FOOTNOTE_RE, AY_RE, _looks_like_claim,
    _split_keys, _num_marker_ids, _resolve_author_year,
)
from verify import REQUIRED
import xrefs


def _is_heading(body):
    return bool(REF_HEAD.match(body.strip())) or body.strip().startswith("#")


def audit(text, entries, duplicate_count=0, style="gb7714"):
    ids = {str(e.get("id")) for e in entries}
    alias = {}
    for e in entries:
        alias[str(e.get("id"))] = e.get("id")
        alias[str(e.get("id")).lower()] = e.get("id")
    index_alias = {}
    entries_sorted = list(entries)
    for i, e in enumerate(entries_sorted):
        index_alias[i] = e.get("id")

    lines = (text or "").split("\n")
    ref_start = None
    for i, ln in enumerate(lines):
        if REF_HEAD.match(ln):
            ref_start = i
            break
    body_text = "\n".join(lines[:ref_start] if ref_start is not None else lines)

    claims_total = 0
    claims_without_citation = 0
    dangling = []
    unresolved_ph = []
    ay_unresolved = []
    cited_numbers = []
    citation_occurrences = 0
    raw_placeholders_remaining = 0

    for block in re.split(r"\n\s*\n|\n", body_text):
        if not block.strip():
            continue
        for sp in sentence_split(block):
            body = sp.get("body", sp["text"])
            if not body.strip() or _is_heading(body):
                continue
            has_cite = False
            for pat in PH_PATTERNS:
                for m in pat.finditer(body):
                    has_cite = True
                    citation_occurrences += 1
                    raw_placeholders_remaining += 1
                    for k in _split_keys(m.group(1)):
                        cid = alias.get(k) or alias.get(k.lower())
                        if not cid:
                            unresolved_ph.append(k)
            for m in FOOTNOTE_RE.finditer(body):
                has_cite = True
                citation_occurrences += 1
                n = int(m.group(1))
                cited_numbers.append(n)
                if n < 1 or n > len(entries_sorted):
                    dangling.append(n)
            for m in NUM_RE.finditer(body):
                has_cite = True
                citation_occurrences += 1
                cids, unres, nums = _num_marker_ids(m.group(1), index_alias, alias)
                cited_numbers.extend(nums)
                for n in nums:
                    if n < 1 or n > len(entries_sorted):
                        dangling.append(n)
            for m in AY_RE.finditer(body):
                if _resolve_author_year(m, entries_sorted):
                    has_cite = True
                    citation_occurrences += 1
                else:
                    # only count as unresolved if it looks like a citation (comma+year)
                    ay_unresolved.append(m.group(0))
            if _looks_like_claim(body):
                claims_total += 1
                if not has_cite:
                    claims_without_citation += 1

    distinct = sorted(set(cited_numbers))
    if distinct:
        numbering_continuous = (distinct == list(range(1, len(distinct) + 1))
                                and max(distinct) <= len(entries_sorted))
    else:
        numbering_continuous = None

    missing_fields = 0
    entries_with_missing = 0
    for e in entries:
        req = REQUIRED.get(e.get("type"), ["title"])
        miss = [f for f in req if not e.get(f) and not (f == "authors" and e.get("authors"))]
        if miss:
            entries_with_missing += 1
            missing_fields += len(miss)

    xr = xrefs.audit_xrefs(body_text)

    metrics = {
        "reference_record_count": len(entries),
        "duplicate_reference_records": duplicate_count,
        "citation_occurrences": citation_occurrences,
        "dangling_numeric_citations": len(dangling),
        "dangling_numbers": dangling,
        "unresolved_placeholders": len(unresolved_ph),
        "raw_placeholders_remaining": raw_placeholders_remaining,
        "unresolved_placeholder_keys": unresolved_ph,
        "unresolved_author_year": len(ay_unresolved),
        "claims_total": claims_total,
        "claims_without_citation": claims_without_citation,
        "numbering_continuous": numbering_continuous,
        "entries_with_missing_required_fields": entries_with_missing,
        "missing_required_field_count": missing_fields,
        "unresolved_cross_references": xr["unresolved_cross_references"],
        "cross_reference_occurrences": xr["cross_reference_occurrences"],
        "undefined_cross_reference_labels": xr["undefined_labels"],
        "citation_marker_style_consistent": xr["citation_marker_style_consistent"],
        "citation_marker_styles": xr["citation_marker_styles"],
    }
    metrics["manual_fix_estimate"] = (
        metrics["duplicate_reference_records"]
        + metrics["dangling_numeric_citations"]
        + metrics["unresolved_placeholders"]
        + metrics["raw_placeholders_remaining"]
        + metrics["unresolved_author_year"]
        + metrics["claims_without_citation"]
        + metrics["entries_with_missing_required_fields"]
        + metrics["unresolved_cross_references"]
        + (0 if metrics["citation_marker_style_consistent"] else 1)
    )
    return metrics

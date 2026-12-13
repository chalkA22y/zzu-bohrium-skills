"""Assemble the per-page evidence mapping (JSON + human-readable Markdown).

This is the literal "evidence mapping" deliverable the task title promises:
each slide -> its claim -> list of source locators (page / fig / table / verbatim
quote + verified status). The `verified` flag is computed by validate_plan.
"""
from . import common


def _loc_label(loc):
    if not loc:
        return ""
    parts = []
    if loc.get("document"):
        parts.append(str(loc["document"]))
    if loc.get("page") is not None:
        parts.append("page %s" % loc["page"])
    if loc.get("match"):
        parts.append("(%s)" % loc["match"])
    return " ".join(parts)


def build(plan, validation):
    pages = []
    evidence = validation.get("evidence", [])
    # evidence list is flat; re-group by slide id
    by_slide = {}
    for e in evidence:
        by_slide.setdefault(e["slide"], []).append(e)

    n = 0
    for si, section in enumerate(plan.get("sections", [])):
        for sli, slide in enumerate(section.get("slides", [])):
            n += 1
            sid = "s%d-p%d" % (si + 1, sli + 1)
            items = []
            for ev in by_slide.get(sid, []):
                items.append({
                    "source_id": ev.get("source_id", ""),
                    "kind": ev.get("kind", ""),
                    "quote": ev.get("quote", ""),
                    "locator": _loc_label(ev.get("locator")) or "NOT LOCATED",
                    "verified": bool(ev.get("verified")),
                    "match": ev.get("match", "none"),
                    "unverified_ref": bool(ev.get("unverified_ref")),
                    "note": ev.get("note", ""),
                })
            pages.append({
                "slide_no": n,
                "section": section.get("heading", ""),
                "title": slide.get("title", ""),
                "claim": slide.get("claim", ""),
                "figure_refs": slide.get("figure_refs", []),
                "evidence": items,
            })

    return {
        "pages": pages,
        "summary": {
            "slides": n,
            "evidence_items": validation["stats"]["evidence_total"],
            "verified": validation["stats"]["verified"],
            "fuzzy": validation["stats"]["fuzzy"],
            "unverified": validation["stats"]["unverified"],
            "unverified_numbers": validation["stats"]["unverified_numbers"],
        },
        "issues": validation["issues"],
        "unverified_numbers": validation["unverified_numbers"],
    }


def to_markdown(evidence_map):
    lines = ["# Evidence map (traceability)",
             "",
             "Each slide maps back to source locators. `verified` = the verbatim "
             "quote was located in the source material.",
             ""]
    for p in evidence_map["pages"]:
        lines.append("## Slide %d — %s" % (p["slide_no"], p["title"]))
        if p["section"]:
            lines.append("- section: %s" % p["section"])
        if p["claim"]:
            lines.append("- claim: %s" % p["claim"])
        if p["figure_refs"]:
            lines.append("- figures: %s" % ", ".join(p["figure_refs"]))
        if p["evidence"]:
            lines.append("- evidence:")
            for e in p["evidence"]:
                flag = "OK" if e["verified"] else ("fuzzy" if e["match"] == "fuzzy"
                                                   else "UNVERIFIED")
                lines.append("  - [%s] %s | locator: %s | quote: %s" % (
                    flag, e["source_id"], e["locator"],
                    (e["quote"] or "")[:90]))
        lines.append("")
    s = evidence_map["summary"]
    lines.append("## Summary")
    lines.append("- slides=%d evidence=%d verified=%d fuzzy=%d unverified=%d "
                 "unverified_numbers=%d" % (
                     s["slides"], s["evidence_items"], s["verified"],
                     s["fuzzy"], s["unverified"], s["unverified_numbers"]))
    if evidence_map["issues"]:
        lines.append("\n## Issues (please fix)")
        for i in evidence_map["issues"]:
            lines.append("- %s" % i)
    return "\n".join(lines)
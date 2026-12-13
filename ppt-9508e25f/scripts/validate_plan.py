"""Validate a content_plan against the source material.

This is the anti-fabrication layer. It does NOT judge the science; it only
checks *traceability*:

  * every evidence item's `quote` must occur in the source (verbatim) or be
    flagged `unverified`; a near verbatim hit downgrades to `fuzzy`.
  * every `figure_refs` / evidence `source_id` of form fig:N / tab:N should
    match a located caption; a missing ref is recorded as `unverified_ref`.
  * metric-like numbers in claims/bullets that are NOT in the source are
    recorded as `unverified_number` (potential invention), never silently kept.

Output is appended back onto the plan as `validation`.
"""
import re

from . import common, source_index

_METRIC_NUM = re.compile(
    r'\d{1,3}(?:,\d{3})+(?:\.\d+)?%|\d+(?:\.\d+)?%'       # percentages
    r'|\d+\.\d{2,}'                                        # decimals >= 2 dp
    r'|\d+(?:\.\d+)?\s*[x\u00d7]'                          # "2x" / "3.5x"
)


def _metric_numbers(text):
    out = []
    for m in _METRIC_NUM.finditer(text or ""):
        out.append(m.group(0))
    return out


def _fig_tab_ids(s):
    ids = set()
    for tok in re.findall(r'\b(?:fig|tab):\d+\b', (s or "").lower()):
        ids.add(tok)
    return ids


def validate_plan(plan, material, index):
    """Return a validation dict describing traceability of the whole plan."""
    full_norm = common.norm(material["full_text"])
    fig_ids = {f["id"] for f in index["figures"]}
    tab_ids = {t["id"] for t in index["tables"]}
    known_ref_ids = fig_ids | tab_ids

    evidence_items = []
    issues = []
    n_verified = 0
    n_unverified = 0
    n_fuzzy = 0
    unverified_numbers = []

    for si, section in enumerate(plan.get("sections", [])):
        for sli, slide in enumerate(section.get("slides", [])):
            slide_title = slide.get("title", "")
            sid = "s%d-p%d" % (si + 1, sli + 1)

            # --- evidence items ---
            for ei, ev in enumerate(slide.get("evidence", [])):
                quote = ev.get("quote", "")
                entry = {
                    "slide": sid,
                    "title": slide_title,
                    "source_id": ev.get("source_id", ""),
                    "kind": ev.get("kind", "sentence"),
                    "quote": quote,
                    "note": ev.get("note", ""),
                    "verified": False,
                    "match": "none",
                    "locator": None,
                }
                loc = source_index.find_quote(quote, material)
                if loc:
                    entry["verified"] = True
                    entry["match"] = "verbatim"
                    entry["locator"] = loc
                    n_verified += 1
                else:
                    # fuzzy downgrade (honest: paraphrase not silently accepted)
                    fz, ratio = source_index.fuzzy_find(quote, index)
                    if fz and ratio >= 0.85:
                        entry["match"] = "fuzzy"
                        entry["locator"] = fz
                        n_fuzzy += 1
                    else:
                        entry["verified"] = False
                        entry["match"] = "unverified"
                        n_unverified += 1
                        issues.append("unverified quote on '%s': %r"
                                      % (slide_title, quote[:80]))

                # source_id must be a known figure/table or a section marker
                sidx = ev.get("source_id", "")
                if sidx and re.match(r'^(fig|tab):\d+$', sidx.lower()) \
                        and sidx.lower() not in known_ref_ids:
                    entry["unverified_ref"] = True
                    entry["note"] = ((entry["note"] + " | " if entry["note"] else "") +
                                     "source_id %s has no located caption" % sidx)
                    issues.append("ref %s on '%s' not located in source"
                                  % (sidx, slide_title))

                evidence_items.append(entry)

            # --- figure refs ---
            for fr in slide.get("figure_refs", []):
                fl = fr.lower()
                if re.match(r'^(fig|tab):\d+$', fl) and fl not in known_ref_ids:
                    issues.append("figure_ref %s on '%s' not located" % (fr, slide_title))

            # --- numeric traceability of claim + bullets ---
            text_blocks = [slide.get("claim", "")] + list(slide.get("bullets", []))
            for tb in text_blocks:
                for num in _metric_numbers(tb):
                    if common.norm(num) not in full_norm:
                        unverified_numbers.append({
                            "slide": sid, "title": slide_title,
                            "number": num, "context": tb[:120],
                        })

    stats = {
        "evidence_total": len(evidence_items),
        "verified": n_verified,
        "fuzzy": n_fuzzy,
        "unverified": n_unverified,
        "unverified_numbers": len(unverified_numbers),
        "issues": len(issues),
    }
    return {
        "evidence": evidence_items,
        "issues": issues,
        "unverified_numbers": unverified_numbers,
        "stats": stats,
        "source_docs": [d.get("path", "") for d in material["documents"]],
        "figures_located": sorted(fig_ids),
        "tables_located": sorted(tab_ids),
    }
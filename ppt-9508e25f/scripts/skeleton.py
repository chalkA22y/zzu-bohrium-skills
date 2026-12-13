"""Deterministic skeleton: build a content_plan from the source index alone.

This is the no-LLM fallback so the pipeline always produces a valid, editable
deck + evidence map even if the agent does not author a content_plan. It is a
*structural* extraction (sections -> slides, figure captions -> refs, sentences
-> bullets with verbatim quotes); it does NOT pretend to understand the science
and marks its own status accordingly.
"""
import re

from . import common


_END_MARKERS = ("References", "Bibliography", "Acknowledg", "Appendix",
                "Appendices", "Supplementary", "参考资料", "参考文献", "附录")


def _title_from(material, index):
    """Guess a title: first non-empty line > 20 chars and not a section.""" 
    full = material["full_text"]
    for ln in full.splitlines():
        s = ln.strip()
        if 20 < len(s) < 160 and not s.endswith(('.', ',', ';', ':')):
            # title-like: short phrase, capitalised
            return s
    return "(untitled presentation)"


def _section_of(line_idx, sections):
    # sections are (heading, page); order by page then line is lossy, so we
    # just track last section seen up to the current page.
    pass


def build_skeleton(material, index, constraints=None):
    """Return a content_plan dict suitable for validation + rendering."""
    constraints = constraints or {}
    metas = {}
    if "audience" in constraints:
        metas["audience"] = str(constraints["audience"])
    for k in ("slides", "slide_count", "slideCount"):
        if k in constraints:
            metas["target_slides"] = constraints[k]
            break
    for k in ("time", "minutes", "duration"):
        if k in constraints:
            metas["time_minutes"] = constraints[k]
            break

    sections_idx = index["sections"]
    figures = index["figures"]
    tables = index["tables"]
    sentences = index["sentences"]

    title = _title_from(material, index)

    # build sections grouped by heading order; attach following sentences.
    secs = []
    current = None
    for s in sections_idx:
        heading = s["heading"]
        # skip reference/ack markers when they open a trailing section
        clean = re.sub(r'^\d+(\.\d+)*\s*', '', heading).strip()
        if clean in _END_MARKERS or clean.lower().startswith("reference"):
            continue
        secs.append({"heading": heading, "page": s["page"], "gpos": s.get("gpos", 0),
                     "slides": []})
    if not secs:
        # no headings found: fall back to a single "Material overview" section
        secs = [{"heading": "Material Overview", "page": 1, "gpos": 0, "slides": []}]

    # one slide per section, holding a few representative sentences + its refs.
    # Assign by GLOBAL char position (gpos) so inline/txt material (single
    # "page") still maps sentences and figures to the correct section.
    for i, sec in enumerate(secs):
        page = sec.get("page", 1)
        start = sec.get("gpos", 0)
        end = secs[i + 1].get("gpos", 10 ** 18) if i + 1 < len(secs) else 10 ** 18
        sents = [s["text"] for s in sentences
                 if start <= s.get("gpos", 0) < end][:4]

        refs = [f["id"] for f in figures if start <= f.get("gpos", 0) < end]
        tabs = [t["id"] for t in tables if start <= t.get("gpos", 0) < end]
        fig_refs = refs + tabs

        bullets = [common.strip_ws(x)[:220] for x in sents] if sents else \
                  ["(this section has no sentence in the indexed range)"]
        evidence = []
        for _idx, s in enumerate(sents):
            evidence.append({
                "source_id": "sec:%s" % sec["heading"][:60],
                "kind": "sentence",
                "quote": s[:300],
                "note": "auto-extracted sentence (skeleton)",
            })
        sec["slides"] = [{
            "title": re.sub(r'^\d+(\.\d+)*\s*', '', sec["heading"]).strip() or sec["heading"],
            "claim": "This section presents source content found in the material.",
            "bullets": bullets,
            "figure_refs": fig_refs,
            "evidence": evidence,
            "speaker_notes": ("Deterministic skeleton card for section '%s' "
                              "(page %d). Replace with authored narration."
                              % (sec["heading"], page)),
            "transition": "",
        }]

    # references slide if a reference list was detected
    ref_sents = [s for s in sentences if re.match(
        r'^\s*\[\d+\]|^\s*[A-Z][A-Za-z\'\- ]+,?\s+(19|20)\d{2}', s["text"])]
    if ref_sents:
        secs.append({
            "heading": "References (extracted)",
            "page": ref_sents[0]["page"],
            "slides": [{
                "title": "References",
                "claim": "Source entries located in the material.",
                "bullets": [common.strip_ws(s["text"])[:220] for s in ref_sents[:6]],
                "figure_refs": [],
                "evidence": [{"source_id": "sec:References", "kind": "sentence",
                              "quote": s["text"][:200],
                              "note": "reference entry"} for s in ref_sents[:6]],
                "speaker_notes": "Reference list extracted from source.",
                "transition": "",
            }],
        })

    return {
        "meta": {
            "title": title,
            "narrative_line": "Deterministic structural extraction (skeleton): "
                              "sections and figures mapped verbatim to source.",
            "research_question": "",
            "paper_title": title,
            "authors": "",
            "venue_year": "",
            "generation": "skeleton",
            "audience": metas.get("audience", ""),
            "time_minutes": metas.get("time_minutes", None),
            "target_slides": metas.get("target_slides", None),
        },
        "sections": secs,
        "uncertainty": [
            "skeleton mode: content is structured by extraction only; "
            "research question / methods / results / limitations were NOT "
            "semantically identified. Marked honestly as draft, not final."
        ],
        "change_records": [],
    }
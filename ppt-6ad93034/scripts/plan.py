"""Page planning: turn extracted claims into a slide outline where every page
carries an explicit narrative role, a bullet budget, and real evidence
references. This is the "取舍与重排" step that a baseline agent skips.
"""
from pkgroute import pkg_import
C = pkg_import("claims")

ROLE_META = {
    "title": {"label": "Title", "bullets_max": 0},
    "overview": {"label": "Overview", "bullets_max": 4},
    "question": {"label": "Research question", "bullets_max": 3},
    "method": {"label": "Method", "bullets_max": 4},
    "result": {"label": "Results", "bullets_max": 3},
    "limitation": {"label": "Limitations", "bullets_max": 3},
    "conclusion": {"label": "Conclusion", "bullets_max": 3},
    "figure": {"label": "Figure", "bullets_max": 1},
}

ROLE_SECTIONS = {
    "question": "question",
    "method": "method",
    "result": "result",
    "limitation": "limitation",
    "conclusion": "claim",
}


def plan_deck(doc, constraints, fig_captions, tables, title=None):
    """Return {title, slides:[SlidePlan], warnings:[]}."""
    warnings = []
    roles = C.extract_claims(doc)
    slides = []

    def _claim(role, i):
        lst = roles.get(ROLE_SECTIONS.get(role, role), [])
        return lst[i] if i < len(lst) else None

    # Title slide
    title_text = title or first_sentence_title(doc)
    slides.append({
        "role": "title",
        "title": title_text,
        "bullets": [],
        "evidence": [],
        "notes": [],
    })

    # Overview: verbatim abstract sentences (the paper's own summary).
    ov = C.abstract_bullets(doc, n=4) or (roles.get("claim", []) +
                                           roles.get("question", []))[:4]
    slides.append({
        "role": "overview", "title": "Overview",
        "bullets": [_bullet(c) for c in ov],
        "evidence": [_ev(c) for c in ov],
        "notes": [],
    })

    # Research question
    q = roles.get("question", [])
    slides.append({
        "role": "question", "title": "Research question",
        "bullets": [_bullet(c) for c in q[:3]],
        "evidence": [_ev(c) for c in q[:3]],
        "notes": [],
    })
    if not q:
        warnings.append("no research-question claims detected")

    # Method (one or two pages)
    meth = roles.get("method", [])
    if meth:
        slides.append({
            "role": "method", "title": "Method",
            "bullets": [_bullet(c) for c in meth[:4]],
            "evidence": [_ev(c) for c in meth[:4]],
            "notes": [],
        })
        if len(meth) > 4:
            slides.append({
                "role": "method", "title": "Method (cont.)",
                "bullets": [_bullet(c) for c in meth[4:8]],
                "evidence": [_ev(c) for c in meth[4:8]],
                "notes": [],
            })
    else:
        warnings.append("no method claims detected")

    # Results pages (one per result claim cluster).
    res = roles.get("result", [])
    if res:
        for idx in range(0, len(res), 3):
            chunk = res[idx:idx + 3]
            slides.append({
                "role": "result",
                "title": "Results%s" % (
                    "" if len(res) <= 3 else " (%d)" % (idx // 3 + 1)),
                "bullets": [_bullet(c) for c in chunk],
                "evidence": [_ev(c) for c in chunk],
                "notes": [],
            })
    else:
        slides.append({
            "role": "result", "title": "Results",
            "bullets": [], "evidence": [], "notes": [],
        })
        warnings.append("no result claims detected")

    # Figure/table slides: reference real captions, never fake images.
    for f in fig_captions[:4]:
        slides.append({
            "role": "figure",
            "title": "Figure %s" % f["number"],
            "bullets": [{"text": f["caption"], "source_start": f["start"],
                         "source_end": f["end"], "verbatim": True,
                         "ref_kind": f["kind"], "ref_number": f["number"]}],
            "evidence": [_ev_fig(f)],
            "notes": [],
        })

    # Limitation
    lim = roles.get("limitation", [])
    concl = roles.get("claim", [])[-2:] or []
    slides.append({
        "role": "limitation", "title": "Limitations & future work",
        "bullets": [_bullet(c) for c in lim[:3]],
        "evidence": [_ev(c) for c in lim[:3]],
        "notes": [],
    })
    if not lim:
        warnings.append("no limitation claims detected; page left as placeholder")

    # Conclusion: prefer a dedicated concluding claim, else the paper's abstract.
    concl_pool = roles.get("claim", [])[:2] or C.abstract_bullets(doc, n=2)
    slides.append({
        "role": "conclusion", "title": "Conclusion",
        "bullets": [_bullet(c) for c in concl_pool],
        "evidence": [_ev(c) for c in concl_pool],
        "notes": [],
    })

    # Honour an explicit slide-count constraint. Keep the essential story:
    # drop redundant method-cont., figure, and result pages before cutting
    # the conclusion.
    target = constraints.get("slide_count")
    if target and len(slides) > target:
        drop_order = ["method", "figure", "result"]
        while len(slides) > target and drop_order:
            role = drop_order[0]
            removable = [i for i, s in enumerate(slides)
                         if s["role"] == role and s["role"] not in
                         ("title", "overview", "question", "limitation",
                          "conclusion")]
            if removable:
                slides.pop(removable[-1])
            else:
                drop_order = drop_order[1:]
        if len(slides) > target:
            warnings.append("requested %d slides but plan still has %d; "
                            "kept full story, review manually" % (
                                target, len(slides)))
            slides = slides[:target]

    return {"title": title_text, "slides": slides, "warnings": warnings}


def first_sentence_title(doc):
    for line in doc.text.split("\n"):
        t = line.strip()
        if len(t) > 12 and len(t) < 180:
            return t
    return "Academic presentation"


def _bullet(c):
    return {"text": c.text, "source_start": c.start, "source_end": c.end,
            "verbatim": c.verbatim}


def _ev(c):
    return {"text": c.text, "start": c.start, "end": c.end,
            "section": c.section, "verbatim": c.verbatim}


def _ev_fig(f):
    return {"text": f["caption"], "start": f["start"], "end": f["end"],
            "section": "figure", "verbatim": True,
            "ref_kind": f["kind"], "ref_number": f["number"]}
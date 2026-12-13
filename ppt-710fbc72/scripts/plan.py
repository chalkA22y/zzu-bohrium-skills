"""Derive a page-level content plan (研究问题→方法→结果→局限) from source text.

Two modes:
  * deterministic skeleton (no LLM): excerpt verbatim sentences into a
    title/cover + sections + conclusion. Quotes are the excerpted sentences
    themselves, so '未改写事实' holds by construction.
  * provided plan (Agent-written): validated and used as-is when present.
"""
import re

from . import common

_SECTION_HINTS = re.compile(
    r"^\s*(?:(\d+(?:\.\d+)*[\.、\)]?\s*)"
    r"|(abstract|introduction|background|related work|method|methods|"
    r"experiment|experiments|evaluation|results?|discussion|conclusion|"
    r"conclusions?|references?|limitations?|future work|summary|摘要|引言|绪论|"
    r"方法|实验|结果|讨论|结论|局限|展望|参考文献)\b)",
    re.IGNORECASE)

_QUESTION_RE = re.compile(r"[\u4e00-\u9fffA-Za-z0-9].*[?？]\s*$")
_FIGTAB = re.compile(r"(Figure|Fig\.?|Table|图|表)\s*([0-9A-Za-z][0-9A-Za-z\-]*)")


def _is_heading(line):
    s = line.strip()
    if not s or len(s) > 80:
        return False
    # short, no ending punctuation, contains alpha/CJK
    if not re.search(r"[\u4e00-\u9fffA-Za-z]", s):
        return False
    if s.endswith((".", "。", ",", "，", ":", "：")):
        return False
    if _SECTION_HINTS.match(s):
        return True
    return False


def _split_sentences(text, max_chars=220):
    """Naive sentence splitter adequate for excerpting bullets."""
    text = text or ""
    parts = re.split(r"(?<=[。！？.!?])\s+|\n+", text)
    out = []
    for p in parts:
        p = common.strip_ws(p)
        if not p:
            continue
        while len(p) > max_chars:
            cut = max_chars
            idx = p.rfind(" ", 0, cut)
            if idx < 0:
                idx = cut
            out.append(p[:idx].strip())
            p = p[idx:].strip()
        if p:
            out.append(p)
    return [x for x in out if x]


def _split_sections(text):
    """Return [(heading, body)] by splitting on heading lines. Heading may be
    None for a lead paragraph before the first section."""
    lines = [ln.rstrip() for ln in (text or "").split("\n")]
    sections = []
    cur_head = None
    cur_body = []
    for ln in lines:
        if _is_heading(ln):
            if cur_body or cur_head:
                sections.append((cur_head, "\n".join(cur_body)))
            cur_head = common.strip_ws(ln)
            cur_body = []
        else:
            cur_body.append(ln)
    if cur_body or cur_head:
        sections.append((cur_head, "\n".join(cur_body)))
    # drop an empty trailing section
    sections = [(h, b.strip()) for (h, b) in sections if (b.strip() or h)]
    return sections


def _extract_figrefs(body):
    seen, out = set(), []
    for m in _FIGTAB.finditer(body or ""):
        ref = "fig:" + m.group(2)
        if ref.lower() not in seen:
            seen.add(ref.lower()); out.append(ref)
    # dedupe by numeric core
    cores, result = set(), []
    for r in out:
        core = re.sub(r"[^0-9a-z]", "", r.lower())
        if core in cores:
            continue
        cores.add(core); result.append(r)
    return result[:4]


def _first_line(text):
    for ln in (text or "").split("\n"):
        s = ln.strip()
        if s:
            return s
    return ""


def skeleton_plan(case):
    """Build a deterministic content outline from extracted material text.
    Never invents: bullets/claims are verbatim excerpts. Returns (plan, notes)."""
    text = case.get("material_text", "")
    meta = dict(case.get("material_meta", {}))
    constraints = case.get("constraints", {})
    notes = []

    title = meta.get("title") or _first_line(text) or "(Untitled)"
    research_q = None
    # find a sentence ending in '?' (may be mid-line, and CJK '？')
    for sent in _split_sentences(text, max_chars=400):
        if sent.endswith("?") or sent.endswith("？"):
            research_q = sent
            break
    if research_q is None:
        for ln in (text or "").split("\n"):
            if _QUESTION_RE.match(ln.strip()):
                research_q = common.strip_ws(ln)
                break

    sections = _split_sections(text)
    slides = []

    def cover():
        sub = []
        if meta.get("authors"):
            sub.append("Authors: " + common.strip_ws(str(meta["authors"])))
        if meta.get("venue") or meta.get("year"):
            sub.append(common.strip_ws(" ".join(x for x in
                      [str(meta.get("venue", "")), str(meta.get("year", ""))] if x)))
        return {
            "role": "title", "title": title,
            "claim": research_q or "Research overview",
            "bullets": sub,
            "figure_refs": [], "evidence": [],
            "speaker_notes": "Opening: introduce the work and its one-line narrative."
        }

    slides.append(cover())

    if research_q:
        slides.append({
            "role": "content", "title": "研究问题 / Research Question",
            "claim": research_q, "bullets": [research_q],
            "figure_refs": [],
            "evidence": [{"quote": research_q, "source_id": "sec:question"}],
            "speaker_notes": "State the research question this work answers."
        })

    max_b = int(constraints.get("max_bullets") or 6)
    for head, body in sections:
        if not body.strip():
            continue
        # a cover-ish first section heading may duplicate title
        sents = _split_sentences(body)[:max_b]
        if not sents:
            continue
        heading = head or common.strip_ws(meta.get("title") or sents[0][:50])
        slides.append({
            "role": "content", "title": heading,
            "claim": sents[0],
            "bullets": sents[:max_b],
            "figure_refs": _extract_figrefs(body),
            "evidence": [{"quote": s, "source_id": "sec:%s" % (heading[:24])}
                         for s in sents[:3]],
            "speaker_notes": "Talk through the key points of %s." % heading
        })

    # conclusion slide (borrow the last section body or a deterministic summary)
    last_body = sections[-1][1] if sections else ""
    concl_sents = _split_sentences(last_body)[:3] or _split_sentences(text)[-3:]
    slides.append({
        "role": "section", "title": "结论 / Conclusion",
        "claim": concl_sents[0] if concl_sents else "See notes.",
        "bullets": concl_sents,
        "figure_refs": [],
        "evidence": [{"quote": s, "source_id": "sec:conclusion"} for s in concl_sents],
        "speaker_notes": "Summarize findings and note limitations."
    })

    if not sections and not text.strip():
        notes.append("material_text empty; plan reduced to a single cover slide")
        slides = [cover()]

    constraints_out = {}
    for k in ("audience", "time_minutes", "slides", "target_slides"):
        if constraints.get(k):
            constraints_out[k] = constraints[k]

    plan = {
        "meta": {
            "title": title,
            "research_question": research_q,
            "narrative_line": (concl_sents[0] if concl_sents else ""),
            "audience": constraints.get("audience", ""),
            "time_minutes": constraints.get("time_minutes", ""),
            "target_slides": constraints.get("slides") or constraints.get("target_slides", ""),
        },
        "slides": slides,
        "source": "deterministic-skeleton",
    }
    return plan, notes


def validate_plan(plan):
    """Best-effort validation of an Agent-provided plan. Returns (ok, problems)."""
    problems = []
    if not isinstance(plan, dict):
        return False, ["plan is not a dict"]
    slides = plan.get("slides")
    if not isinstance(slides, list) or not slides:
        return False, ["plan.slides missing or empty"]
    for i, s in enumerate(slides):
        if not isinstance(s, dict):
            problems.append("slide %d is not an object" % i)
            continue
        if not (s.get("title") or s.get("claim")):
            problems.append("slide %d has no title/claim" % i)
        role = s.get("role", "content")
        if role not in ("title", "section", "content", "two_content", "conclusion"):
            s["role"] = "content"
    if not plan.get("meta"):
        plan["meta"] = {}
    return (len(problems) == 0), problems


def build_plan(case):
    """Return the final content plan to use. Prefers the Agent-provided plan
    when valid; otherwise the deterministic skeleton. Returns (plan, notes)."""
    provided = case.get("provided_plan")
    if provided is not None:
        ok, problems = validate_plan(provided)
        if ok:
            provided["source"] = "agent-plan"
            return provided, ["used agent-provided plan"]
        return provided, ["agent plan invalid -> %s" % ("; ".join(problems))]
    plan, notes = skeleton_plan(case)
    return plan, notes
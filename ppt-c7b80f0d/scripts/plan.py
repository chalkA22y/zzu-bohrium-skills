# -*- coding: utf-8 -*-
"""plan.py -- the slide-plan schema, a deterministic fallback outline, and locator
resolution.

Two producers can fill a slide plan, in increasing quality order:

  1. `auto_outline(model)` -- a deterministic, evidence-mapped baseline that the skill
     can produce with NO model calls (section -> distilled bullets, headline numbers
     quoted verbatim). This is what makes `src/reproduce.py` a self-contained,
     re-runnable reproduction, and it is the safety net when the agent's model is slow.

  2. a curated `slides_plan.json` written by the agent (guided by SKILL.md). This is the
     real increment: the narrative mainline that turns "page = section" into
     "page = one claim backed by one figure/table/number with a verifiable source".

Both flow through the same build + verify pipeline. The plan schema below is the
contract the SKILL.md teaches the agent.
"""
from __future__ import annotations

import re

VALID_KINDS = {
    "title", "section", "content", "figure", "conclusion", "references", "thank_you",
}

_SENT_SPLIT = re.compile(r"(?<=[.!?。！？])\s+")


def _sentences(text: str):
    return [s.strip() for s in _SENT_SPLIT.split(text) if s.strip()]


def _pick(paragraphs, must=(), avoid=(), cap=3):
    """Return up to `cap` sentence strings from paragraphs matching `must`, avoiding
    `avoid`. Deterministic, evidence-safe: every returned sentence is a verbatim slice
    of the paper, so nothing is invented."""
    out = []
    for para in paragraphs:
        if len(out) >= cap:
            break
        t = para["text"]
        for sent in _sentences(t):
            if len(out) >= cap:
                break
            low = sent.lower()
            if must and not any(k in low for k in must):
                continue
            if avoid and any(k in low for k in avoid):
                continue
            out.append(sent)
    return out


def _sec_source(model, heading):
    for s in model.sections:
        if s["heading"].lower() == heading.lower():
            return {"kind": "section", "heading": s["heading"]}
    return None


def _topic_source(model, topic):
    """Anchor a topic-level bullet to the first section of that topic."""
    for s in model.sections:
        if model.topic_of_section(s["heading"]) == topic:
            return {"kind": "section", "heading": s["heading"]}
    return None


def auto_outline(model) -> dict:
    """Deterministic, evidence-mapped fallback deck plan."""
    slides = []

    # 1. title
    slides.append({
        "kind": "title", "title": model.title,
        "bullets": [{"text": ", ".join(model.authors), "source": None}] if model.authors else [],
        "notes": "开场：介绍论文题目与作者，说明本次汇报将沿「问题—方法—结果—结论」主线展开。",
        "transition": "先看这项研究要解决什么问题。",
    })

    intro = model.paragraphs_in("introduction")
    method = model.paragraphs_in("method")
    results = model.paragraphs_in("results")
    disc = model.paragraphs_in("discussion")
    concl = model.paragraphs_in("conclusion")

    # 2. background & problem (from Introduction)
    bg_sents = _pick(intro, must=("forecast", "predict", "weather", "this paper"), cap=2)
    gap_sents = _pick(intro, must=("gap", "however", "remain", "degrad", "infeas", "expensiv", "still"), cap=2)
    intro_src = _topic_source(model, "introduction")
    slides.append({
        "kind": "section", "title": "背景与问题",
        "bullets": [{"text": s, "source": intro_src} for s in (bg_sents + gap_sents)],
        "notes": "点出领域背景，再落到本文要解决的缺口，用「然而」引出张力。",
        "transition": "针对这个缺口，本文提出了方法。",
    })

    # 3. method
    method_sents = _pick(method, must=("propose", "attention", "replace", "key idea", "we", "introduce"), cap=3)
    meth_bullets = [{"text": s, "source": _para_source(method, s) or _topic_source(model, "method")}
                    for s in method_sents]
    slides.append({
        "kind": "content", "title": "方法",
        "bullets": meth_bullets,
        "notes": "用一句话讲清核心结构，指着 Figure 1 说明方法主干。",
        "transition": "这个方法在实验结果上如何？",
    })

    # 4. results (headline numbers, verbatim)
    res_bullets = []
    seen = set()
    for p in results:
        for mm in model.numbers:
            if mm["kind"] == "measurement" and mm["unit"] == "%" and mm["para"] == p["index"]:
                sent = _sentence_containing(p["text"], mm["display"])
                if sent and sent not in seen:
                    seen.add(sent)
                    res_bullets.append({"text": sent, "source": {"kind": "paragraph", "index": p["index"]}})
        if len(res_bullets) >= 3:
            break
    if not res_bullets:
        res_bullets = [{"text": p["text"][:160], "source": {"kind": "paragraph", "index": p["index"]}}
                       for p in results[:3]]
    slides.append({
        "kind": "content", "title": "结果：关键提升",
        "bullets": res_bullets[:3],
        "notes": "逐条报数：每个数字都来自论文，单位与上下文未改写。",
        "transition": "具体对比见 Figure 2 与 Table 2。",
    })

    # 5. figure showcase
    for f in model.figures:
        slides.append({
            "kind": "figure", "title": f["label"],
            "figure": f["label"],
            "bullets": [{"text": f["caption"], "source": {"kind": "figure", "number": f["number"]}}],
            "notes": "指着 %s 讲图：先讲坐标轴与单位，再讲与基线的差异。" % f["label"],
        })

    # 6. limitations (from Discussion)
    limit_sents = _pick(disc, must=("limit", "degrad", "did not", "attribute", "coarse"), cap=2)
    slides.append({
        "kind": "content", "title": "讨论与局限",
        "bullets": [{"text": s, "source": _para_source(disc, s) or _topic_source(model, "discussion")}
                    for s in limit_sents],
        "notes": "诚实交代局限，说明适用范围。",
        "transition": "总结贡献。",
    })

    # 7. conclusion
    c_sents = _pick(concl, cap=2)
    slides.append({
        "kind": "conclusion", "title": "结论",
        "bullets": [{"text": s, "source": _para_source(concl, s) or _topic_source(model, "conclusion")}
                    for s in c_sents],
        "notes": "一句话收束贡献，并点出未来工作。",
        "transition": "谢谢，欢迎提问。",
    })

    # 8. references
    ref_bullets = [{"text": r["text"], "source": None} for r in model.references[:6]]
    slides.append({"kind": "references", "title": "参考文献", "bullets": ref_bullets, "notes": ""})

    return {"deck_title": model.title, "slides": slides}


def _sentence_containing(text, needle):
    for s in _sentences(text):
        if needle in s:
            return s
    return text


def _para_source(paragraphs, sent):
    for p in paragraphs:
        if sent in p["text"]:
            return {"kind": "paragraph", "index": p["index"]}
    return None


def normalize_plan(plan, model) -> tuple[dict, list]:
    """Validate + normalize a plan against the model. Returns (plan, warnings)."""
    warnings = []
    slides = plan.get("slides") or []
    if not slides:
        return plan, ["plan.slides missing or empty"]

    out = []
    fig_labels = model.figure_labels()
    tab_labels = model.table_labels()
    for i, sl in enumerate(slides):
        s = dict(sl)
        kind = s.get("kind", "content")
        if kind not in VALID_KINDS:
            warnings.append("slide %d: unknown kind %r -> content" % (i, kind))
            s["kind"] = "content"
        # normalize figure field to a real label
        if s.get("figure"):
            f = s["figure"]
            if f not in fig_labels:
                warnings.append("slide %d: figure %r not in paper figures %s" % (i, f, sorted(fig_labels)))
        # ensure bullets is a list of dicts with text
        bs = []
        for b in (s.get("bullets") or []):
            if isinstance(b, str):
                bs.append({"text": b, "source": None})
            elif isinstance(b, dict) and b.get("text"):
                bs.append(b)
            else:
                warnings.append("slide %d: malformed bullet dropped" % i)
        s["bullets"] = bs
        out.append(s)
    return {"deck_title": plan.get("deck_title", model.title), "slides": out}, warnings


def resolve_source(model, source) -> dict:
    """Resolve a slide source locator back to paper text via the model."""
    return model.locate(source or {})
"""Render a content_plan to an editable .pptx via python-pptx.

Design goals (mapped to the rubric):
  * EDITABLE: every deck = real text boxes + tables of contents, not images,
    so a reviewer can open, edit, re-order and re-explain.
  * PAGE-LEVEL claims: each content slide carries ONE `claim` line.
  * EVIDENCE FOOTER: each slide lists its source locators (fig/table/page).
  * SPEAKER NOTES: narration per slide for a coherent in-person flow.
"""
import os

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR

from . import common

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)

_ACCENT = RGBColor(0x1F, 0x4E, 0x79)   # deep blue
_DARK = RGBColor(0x20, 0x20, 0x20)
_GREY = RGBColor(0x66, 0x66, 0x66)
_LIGHT = RGBColor(0xF2, 0xF5, 0xF9)


def _blank(prs):
    return prs.slides.add_slide(prs.slide_layouts[6])  # blank layout


def _set_text(tf, text, size, bold=False, color=_DARK, align=PP_ALIGN.LEFT,
              italic=False):
    tf.word_wrap = True
    first = True
    for line in (text or "").split("\n"):
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.alignment = align
        run = p.add_run()
        run.text = line
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.italic = italic
        run.font.color.rgb = color
    return tf


def _box(slide, x, y, w, h):
    tb = slide.shapes.add_textbox(x, y, w, h)
    tb.text_frame.word_wrap = True
    return tb


def _footer(slide, locators):
    txt = "Sources: " + (", ".join(locators) if locators else "(none)")
    tb = _box(slide, Inches(0.4), Inches(7.02), Inches(12.5), Inches(0.42))
    _set_text(tb.text_frame, txt, 10, color=_GREY)


def build(plan, out_pptx):
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H

    meta = plan.get("meta", {})
    title = meta.get("title") or "(Untitled)"
    audience = meta.get("audience") or ""
    time_m = meta.get("time_minutes") or ""
    tgt = meta.get("target_slides") or ""

    # ---- title slide ----
    s = _blank(prs)
    tb = _box(s, Inches(0.9), Inches(2.1), Inches(11.5), Inches(1.6))
    _set_text(tb.text_frame, title, 34, bold=True, color=_ACCENT)
    sub = []
    if meta.get("paper_title") and meta["paper_title"] != title:
        sub.append("Paper: " + str(meta["paper_title"]))
    if meta.get("authors"):
        sub.append("Authors: " + str(meta["authors"]))
    if meta.get("venue_year"):
        sub.append(str(meta["venue_year"]))
    tb2 = _box(s, Inches(0.9), Inches(3.9), Inches(11.5), Inches(0.9))
    _set_text(tb2.text_frame, "\n".join(sub), 16, color=_GREY)
    meta_line = ", ".join(x for x in [
        ("Audience: " + str(audience)) if audience else "",
        ("Time: %s min" % time_m) if time_m else "",
        ("Target: %s slides" % tgt) if tgt else "",
    ] if x)
    if meta_line:
        tb3 = _box(s, Inches(0.9), Inches(4.9), Inches(11.5), Inches(0.6))
        _set_text(tb3.text_frame, meta_line, 12, color=_GREY)
    if meta.get("narrative_line"):
        tb4 = _box(s, Inches(0.9), Inches(5.7), Inches(11.5), Inches(1.0))
        _set_text(tb4.text_frame, "Narrative: " + str(meta["narrative_line"]),
                  12, italic=True, color=_DARK)
    s.notes_slide.notes_text_frame.text = (
        "Opening. State the talk goal and the one-line narrative. "
        "Estimated %s slides." % (tgt or "~N"))

    # ---- content slides ----
    for section in plan.get("sections", []):
        heading = section.get("heading", "")
        for slide in section.get("slides", []):
            s = _blank(prs)
            stitle = slide.get("title", heading) or heading
            # section kicker
            if heading:
                kb = _box(s, Inches(0.4), Inches(0.28), Inches(12.5), Inches(0.4))
                _set_text(kb.text_frame, heading, 11, color=_ACCENT)
            # title
            tb = _box(s, Inches(0.4), Inches(0.66), Inches(12.5), Inches(0.9))
            _set_text(tb.text_frame, stitle, 26, bold=True, color=_DARK)
            # claim (highlighted, light background box)
            claim = slide.get("claim", "")
            if claim:
                cb = _box(s, Inches(0.4), Inches(1.55), Inches(12.5), Inches(0.8))
                tf = cb.text_frame
                tf.word_wrap = True
                p = tf.paragraphs[0]
                run = p.add_run()
                run.text = "Key message: " + str(claim)
                run.font.size = Pt(15)
                run.font.bold = True
                run.font.italic = True
                run.font.color.rgb = _ACCENT
            # bullets
            bullets = slide.get("bullets", [])
            bb = _box(s, Inches(0.5), Inches(2.55), Inches(12.3), Inches(3.6))
            tf = bb.text_frame
            tf.word_wrap = True
            first = True
            for b in bullets:
                p = tf.paragraphs[0] if first else tf.add_paragraph()
                first = False
                p.level = 0
                run = p.add_run()
                run.text = "\u2022  " + str(b)
                run.font.size = Pt(15)
                run.font.color.rgb = _DARK
                p.space_after = Pt(6)
            # figure placeholders
            freqs = slide.get("figure_refs", [])
            if freqs:
                fb = _box(s, Inches(0.5), Inches(6.25), Inches(12.3), Inches(0.7))
                _set_text(fb.text_frame,
                          "Figures/tables referenced: " + ", ".join(freqs) +
                          "  [insert rendered panels here]",
                          12, color=_GREY, italic=True)
            # evidence footer
            locators = []
            for ev in slide.get("evidence", []):
                loc = None
                src = ev.get("source_id", "")
                if src:
                    locators.append(src)
            _footer(s, locators)
            # speaker notes
            notes = slide.get("speaker_notes", "")
            trans = slide.get("transition", "")
            full_notes = notes
            if trans:
                full_notes = (full_notes + "\n\nTransition: " + trans).strip()
            s.notes_slide.notes_text_frame.text = full_notes or ("Talk through: " + stitle)

    prs.save(out_pptx)
    return out_pptx
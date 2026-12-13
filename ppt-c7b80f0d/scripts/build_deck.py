# -*- coding: utf-8 -*-
"""build_deck.py -- render a slide plan into an editable .pptx.

Deterministic, standard-library + python-pptx only. Produces:

  * a 16:9 editable deck (title / section / content / figure / conclusion /
    references / thank-you layouts) with speaker notes;
  * manual overflow control: every run gets a size, long text is budgeted by display
    width so nothing silently overflows or shrinks to an unreadable point size;
  * safe, cross-platform font names (Latin + East Asian), so the file opens cleanly and
    stays editable on another machine.

It does NOT embed figure images (the deterministic pipeline only holds paper text):
a figure slide renders the figure's label + caption in a place-holder frame, which is
honest about what the evidence covers. If the agent has a raster figure, it can add the
image afterwards; the caption/evidence mapping is unchanged.
"""
from __future__ import annotations

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

from common import display_width

# ---- palette -------------------------------------------------------------
COL_PRIMARY = RGBColor(0x1F, 0x38, 0x64)   # deep blue
COL_ACCENT = RGBColor(0x44, 0x72, 0xC4)    # medium blue
COL_TEXT = RGBColor(0x33, 0x33, 0x33)
COL_MUTED = RGBColor(0x77, 0x77, 0x77)
COL_LIGHT = RGBColor(0xF2, 0xF2, 0xF2)
COL_WHITE = RGBColor(0xFF, 0xFF, 0xFF)
COL_WARN = RGBColor(0xB0, 0x30, 0x30)

LATIN_FONT = "Calibri"
EA_FONT = "Microsoft YaHei"

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)

MAX_BODY_PT = 18
MIN_BODY_PT = 13


def _set_run_font(run, size, bold=False, color=COL_TEXT, italic=False):
    f = run.font
    f.size = Pt(size)
    f.bold = bold
    f.italic = italic
    f.color.rgb = color
    f.name = LATIN_FONT
    # East Asian typeface
    rPr = run._r.get_or_add_rPr()
    ea = rPr.find(qn("a:ea"))
    if ea is None:
        ea = rPr.makeelement(qn("a:ea"), {})
        rPr.append(ea)
    ea.set("typeface", EA_FONT)


def _add_box(slide, x, y, w, h):
    tb = slide.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    return tb, tf


def _estimate_lines(text, width_in, pt):
    """Rough line count: usable chars per line ~= width_in * (72/pt) * 2.0."""
    if not text:
        return 1
    cpl = max(10, int(width_in * (72.0 / pt) * 2.05))
    lines = 0
    for seg in text.split("\n"):
        lines += max(1, -(-display_width(seg) // cpl))
    return lines


def _fit_size(text, width_in, height_in, max_pt, min_pt):
    """Largest pt in [min_pt, max_pt] whose estimated line count fits height."""
    pt = max_pt
    while pt > min_pt:
        line_h = height_in / max(1, _estimate_lines(text, width_in, pt))
        if line_h >= (pt + 4) / 72.0:
            return pt
        pt -= 1
    return min_pt


def _truncate(text, width_in, pt, max_lines):
    cpl = max(10, int(width_in * (72.0 / pt) * 2.05))
    budget = cpl * max_lines
    if display_width(text) <= budget:
        return text
    # cut by display width
    out, w = [], 0
    for ch in text:
        cw = 2 if ord(ch) > 0x2E80 else 1
        if w + cw > budget - 1:
            out.append("…")
            break
        out.append(ch)
        w += cw
    return "".join(out)


def _blank_slide(prs):
    return prs.slides.add_slide(prs.slide_layouts[6])


def _title_bar(slide, text, sub=None):
    bar = slide.shapes.add_shape(1, 0, 0, SLIDE_W, Inches(1.0))
    bar.fill.solid()
    bar.fill.fore_color.rgb = COL_PRIMARY
    bar.line.fill.background()
    tf = bar.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.5)
    tf.margin_right = Inches(0.5)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    r = p.add_run()
    r.text = text
    _set_run_font(r, _fit_size(text, 12.3, 0.6, 26, 16), bold=True, color=COL_WHITE)


def _footer(slide, deck_title, page_no, total):
    y = Inches(6.95)
    tb, tf = _add_box(slide, Inches(0.5), y, Inches(9.0), Inches(0.4))
    p = tf.paragraphs[0]
    r = p.add_run()
    r.text = deck_title[:60]
    _set_run_font(r, 9, color=COL_MUTED)
    tb2, tf2 = _add_box(slide, Inches(11.5), y, Inches(1.3), Inches(0.4))
    p2 = tf2.paragraphs[0]
    p2.alignment = PP_ALIGN.RIGHT
    r2 = p2.add_run()
    r2.text = "%d / %d" % (page_no, total)
    _set_run_font(r2, 9, color=COL_MUTED)


def _bullets_box(slide, x, y, w, h, items):
    tb, tf = _add_box(slide, x, y, w, h)
    first = True
    for it in items:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        r = p.add_run()
        r.text = "•  " + it["text"]
        _set_run_font(r, 16, color=COL_TEXT)
        p.space_after = Pt(8)
    return tb


def _add_slide_title(slide, title, deck_title, page_no, total):
    _title_bar(slide, title)
    _footer(slide, deck_title, page_no, total)


def _fill_notes(slide, notes, transition):
    if notes or transition:
        ns = slide.notes_slide
        tf = ns.notes_text_frame
        tf.text = ""
        if notes:
            tf.text = notes
        if transition:
            p = tf.add_paragraph()
            r = p.add_run()
            r.text = "【过渡】" + transition
            _set_run_font(r, 10, italic=True, color=COL_MUTED)


def build_deck(plan: dict, out_pptx: str) -> dict:
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H

    slides = plan.get("slides") or []
    deck_title = plan.get("deck_title", "") or "Presentation"
    total = len(slides) + 1  # + thank-you

    for i, sl in enumerate(slides):
        page = i + 1
        kind = sl.get("kind", "content")
        title = sl.get("title") or ""
        bullets = sl.get("bullets") or []
        notes = sl.get("notes") or ""
        transition = sl.get("transition") or ""
        figure = sl.get("figure")

        if kind == "title":
            s = _blank_slide(prs)
            rect = s.shapes.add_shape(1, 0, 0, SLIDE_W, SLIDE_H)
            rect.fill.solid()
            rect.fill.fore_color.rgb = COL_PRIMARY
            rect.line.fill.background()
            tb, tf = _add_box(s, Inches(0.8), Inches(2.0), Inches(11.7), Inches(2.2))
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER
            r = p.add_run()
            r.text = title
            _set_run_font(r, 40 if len(title) < 60 else 30, bold=True, color=COL_WHITE)
            if bullets:
                tb2, tf2 = _add_box(s, Inches(0.8), Inches(4.4), Inches(11.7), Inches(0.8))
                p2 = tf2.paragraphs[0]
                p2.alignment = PP_ALIGN.CENTER
                r2 = p2.add_run()
                r2.text = bullets[0]["text"]
                _set_run_font(r2, 20, color=COL_WHITE)

        elif kind == "section":
            s = _blank_slide(prs)
            rect = s.shapes.add_shape(1, 0, Inches(2.6), SLIDE_W, Inches(2.2))
            rect.fill.solid()
            rect.fill.fore_color.rgb = COL_ACCENT
            rect.line.fill.background()
            tb, tf = _add_box(s, Inches(0.8), Inches(3.0), Inches(11.7), Inches(1.4))
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER
            r = p.add_run()
            r.text = title
            _set_run_font(r, 36, bold=True, color=COL_PRIMARY)

        elif kind == "figure":
            s = _blank_slide(prs)
            _add_slide_title(s, title, deck_title, page, total)
            # placeholder frame for the figure (text-only evidence path)
            frame = s.shapes.add_shape(1, Inches(0.9), Inches(1.3), Inches(6.0), Inches(3.8))
            frame.fill.solid()
            frame.fill.fore_color.rgb = COL_LIGHT
            frame.line.color.rgb = COL_ACCENT
            ftf = frame.text_frame
            ftf.word_wrap = True
            ftf.vertical_anchor = MSO_ANCHOR.MIDDLE
            fp = ftf.paragraphs[0]
            fp.alignment = PP_ALIGN.CENTER
            fr = fp.add_run()
            fr.text = "%s\n（图内容见论文原文；本框为图位与图注证据，非伪造图片）" % title
            _set_run_font(fr, 20, bold=True, color=COL_PRIMARY)
            if bullets:
                cap = bullets[0].get("text", "")
                cb, cf = _add_box(s, Inches(0.9), Inches(5.3), Inches(11.5), Inches(1.3))
                cp = cf.paragraphs[0]
                cr = cp.add_run()
                cr.text = "图注：" + _truncate(cap, 11.0, 13, 3)
                _set_run_font(cr, 13, italic=True, color=COL_MUTED)

        else:
            s = _blank_slide(prs)
            _add_slide_title(s, title, deck_title, page, total)
            y = Inches(1.3)
            claim = sl.get("claim")
            if claim:
                cb, cf = _add_box(s, Inches(0.5), y, Inches(12.3), Inches(0.6))
                cp = cf.paragraphs[0]
                cr = cp.add_run()
                cr.text = _truncate(claim, 12.0, 16, 2)
                _set_run_font(cr, 16, bold=True, color=COL_ACCENT)
                y = Inches(2.0)
            body_h = 6.8 - y.inches
            # estimate and cap bullets
            disp = []
            for b in bullets:
                disp.append({"text": _truncate(b.get("text", ""), 11.5, 16, 3)})
            disp = disp[:7]
            _bullets_box(s, Inches(0.5), y, Inches(12.0), Inches(body_h), disp)

        _fill_notes(s, notes, transition)

    # thank-you slide
    s = _blank_slide(prs)
    rect = s.shapes.add_shape(1, 0, 0, SLIDE_W, SLIDE_H)
    rect.fill.solid()
    rect.fill.fore_color.rgb = COL_PRIMARY
    rect.line.fill.background()
    tb, tf = _add_box(s, Inches(0.8), Inches(3.0), Inches(11.7), Inches(1.2))
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = "谢谢 · 欢迎提问"
    _set_run_font(r, 40, bold=True, color=COL_WHITE)

    prs.save(out_pptx)
    return {
        "file": out_pptx,
        "slide_count": len(prs.slides._sldIdLst),
    }
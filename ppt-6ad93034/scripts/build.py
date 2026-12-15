"""Build the editable .pptx from a slide plan, with a lightweight visual
template (color scheme, footer) applied entirely in code — no binary template
file, so layout stays fully editable and reproduces anywhere.
"""
import os

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR

# ---- template tokens ------------------------------------------------------
INK = RGBColor(0x1F, 0x29, 0x37)      # title / primary text
ACCENT = RGBColor(0x2F, 0x6F, 0xB0)   # accent bar / chart
MUTED = RGBColor(0x55, 0x5F, 0x6B)    # secondary
BODY = RGBColor(0x24, 0x2A, 0x33)     # body
FOOT = RGBColor(0x9A, 0xA3, 0xAD)     # footer
PAPER = RGBColor(0xFF, 0xFF, 0xFF)

FONT_BODY = "Calibri"
FONT_HEAD = "Calibri"
FONT_CJK = "Microsoft YaHei"


def _set_run(run, text, size, color, bold=False):
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    run.font.name = FONT_BODY
    # attempt CJK east-asian font via rPr lazy element (best-effort)
    rPr = run._r.get_or_add_rPr()
    from pptx.oxml.ns import qn
    ea = rPr.find(qn('a:ea'))
    if ea is None:
        ea = rPr.makeelement(qn('a:ea'), {})
        rPr.append(ea)
    ea.set('typeface', FONT_CJK)


def _add_textbox(slide, l, t, w, h):
    tb = slide.shapes.add_textbox(l, t, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    return tb, tf


def _accent_bar(slide, left, top, width, height, color=ACCENT):
    from pptx.enum.shapes import MSO_SHAPE
    shp = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
    shp.fill.solid()
    shp.fill.fore_color.rgb = color
    shp.line.fill.background()
    shp.shadow.inherit = False
    return shp


def _footer(slide, deck_title):
    tb, tf = _add_textbox(slide, Inches(0.5), Inches(7.05), Inches(12.3),
                          Inches(0.4))
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.LEFT
    _set_run(p.add_run(), deck_title or "", 9, FOOT)


def _page_number(slide, idx, total):
    tb, tf = _add_textbox(slide, Inches(12.2), Inches(7.05), Inches(0.7),
                          Inches(0.4))
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.RIGHT
    _set_run(p.add_run(), "%d / %d" % (idx, total), 9, FOOT)


def build_pptx(plan, out_path, charts=None, tables=None, workdir=None):
    prs = Presentation()
    prs.slide_width = Emu(12192000)   # 13.333 in (16:9)
    prs.slide_height = Emu(6858000)   # 7.5 in

    blank = prs.slide_layouts[6]      # blank layout -> fully authored
    slides_plan = plan["slides"]
    total = len(slides_plan)
    deck_title = plan["title"]

    for idx, sp in enumerate(slides_plan):
        slide = prs.slides.add_slide(blank)
        role = sp["role"]
        _footer(slide, deck_title)
        _page_number(slide, idx + 1, total)

        if role == "title":
            _accent_bar(slide, Inches(0.6), Inches(1.05), Inches(0.12),
                        Inches(0.9))
            tb, tf = _add_textbox(slide, Inches(0.95), Inches(0.95),
                                  Inches(11.4), Inches(1.9))
            p = tf.paragraphs[0]
            _set_run(p.add_run(), sp["title"], 34, INK, bold=True)
            sub = tf.add_paragraph()
            _set_run(sub.add_run(),
                     "Evidence-mapped academic presentation", 16, MUTED)
        else:
            # header band
            _accent_bar(slide, Inches(0.5), Inches(0.5), Inches(0.09),
                        Inches(0.6))
            tb, tf = _add_textbox(slide, Inches(0.8), Inches(0.42),
                                  Inches(11.6), Inches(0.7))
            p = tf.paragraphs[0]
            _set_run(p.add_run(), sp["title"], 24, INK, bold=True)

            # body bullets
            if sp["bullets"]:
                body, btf = _add_textbox(slide, Inches(0.8), Inches(1.35),
                                         Inches(11.7), Inches(5.4))
                first = True
                for b in sp["bullets"]:
                    p = btf.paragraphs[0] if first else btf.add_paragraph()
                    first = False
                    p.space_after = Pt(10)
                    p.level = 0
                    _set_run(p.add_run(), "\u2022  ", 16, ACCENT, bold=True)
                    _set_run(p.add_run(), b["text"], 16, BODY)
            else:
                body, btf = _add_textbox(slide, Inches(0.8), Inches(1.6),
                                         Inches(11.7), Inches(0.9))
                p = btf.paragraphs[0]
                _set_run(p.add_run(),
                         "(no verbatim claim available — see evidence map)",
                         14, MUTED)

            # chart insertion: attach to result/figure slides when available
            chart = None
            if role in ("result", "figure") and charts:
                chart = charts.pop(0) if charts else None
                if chart:
                    try:
                        from pptx.util import Inches as _In
                        slide.shapes.add_picture(
                            chart["png"], _In(0.8), _In(1.35),
                            height=_In(4.3))
                        from pkgroute import pkg_import
                        chartmod = pkg_import("chart")
                        chartmod.add_native_chart(
                            slide, chart["spec"], _In(7.0), _In(3.0),
                            _In(5.3), _In(3.4),
                            chart_type=chart.get("chart_type", "bar"))
                    except Exception:
                        # picture missing: leave bullets, no chart
                        pass

        # speaker notes
        if sp.get("notes"):
            ns = slide.notes_slide.notes_text_frame
            ns.text = "\n".join(n["text"] for n in sp["notes"])

    prs.save(out_path)
    return out_path
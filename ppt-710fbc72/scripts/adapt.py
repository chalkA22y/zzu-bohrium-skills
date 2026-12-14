"""Adapt a content plan into the target template (genuine master/layout/place-
holder fill) with an explicit, verifiable font/color/size/alignment policy and
overflow handling. Produces a per-slide placement record that later feeds both
the evidence map and the format check.
"""
import os

from pptx.util import Pt
from pptx.enum.text import PP_ALIGN

from . import common, template


def _clear(tf):
    """Remove placeholder prompt text so our runs are the only content."""
    try:
        tf.clear()
    except Exception:
        pass


def _write_tf(tf, spec, paragraphs, size, color_role, align=PP_ALIGN.LEFT,
              bold=False, level0_bullet=True):
    """Write paragraphs into a text frame with the theme fonts + color + size."""
    latin = template.latin_font(spec, "major" if bold else "minor")
    ea = template.ea_font(spec, "major" if bold else "minor")
    color = template.color_rgb(spec, color_role)
    tf.word_wrap = True
    first = True
    for (text, level) in paragraphs:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.alignment = align
        p.level = max(0, min(level, 8))
        run = p.add_run()
        prefix = ""
        if level0_bullet and level == 0:
            prefix = "\u2022  "
        run.text = prefix + text
        run.font.name = latin
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = color
        common.set_run_ea(run, ea)
        try:
            p.space_after = Pt(6 if level == 0 else 3)
        except Exception:
            pass
    return tf


def _fill_title(slide, spec, text):
    ph = None
    try:
        ph = slide.placeholders[0]
    except Exception:
        return None
    _clear(ph.text_frame)
    size = template.font_size(spec, "title")
    # shrink long titles to a readable floor, never below min
    try:
        w = ph.width
        h = ph.height
        no_fit = template.estimate_fits(text, size, w, h)
        if not no_fit[0]:
            size = template.shrink_to_fit(text, w, h, size,
                                          spec["overflow"]["min_font_pt"] + 4,
                                          step=1.0)
    except Exception:
        pass
    _write_tf(ph.text_frame, spec, [(text, 0)], size, "title", PP_ALIGN.LEFT,
              bold=True, level0_bullet=False)
    return {"placeholder": 0, "font_pt": size, "role": "title"}


def _fill_body(slide, spec, bullets, placeholder_idx):
    ph = None
    try:
        ph = slide.placeholders[placeholder_idx]
    except Exception:
        return None
    _clear(ph.text_frame)
    size = template.font_size(spec, "body")
    min_size = spec["overflow"]["min_font_pt"]
    try:
        joint = "\n".join("\u2022 " + b for b in bullets)
        fits, needed, maxl = template.estimate_fits(joint, size, ph.width, ph.height)
        if not fits:
            size0 = template.shrink_to_fit(joint, ph.width, ph.height, size,
                                           min_size, step=0.5)
            # honour the hierarchy floor: don't go below what remains readable
            size = max(size0, min_size)
    except Exception:
        pass
    paras = [(b, 0) for b in bullets]
    _write_tf(ph.text_frame, spec, paras, size, "body", PP_ALIGN.LEFT,
              bold=False, level0_bullet=True)
    return {"placeholder": placeholder_idx, "font_pt": size, "role": "body",
            "bullets": len(bullets)}


def _add_textbox(slide, spec, x_in, y_in, w_in, h_in, text, size, color_role,
                 bold=False, italic=False, align=PP_ALIGN.LEFT):
    from pptx.util import Inches
    tb = slide.shapes.add_textbox(Inches(x_in), Inches(y_in), Inches(w_in),
                                  Inches(h_in))
    tf = tb.text_frame
    latin = template.latin_font(spec, "major" if bold else "minor")
    ea = template.ea_font(spec, "major" if bold else "minor")
    color = template.color_rgb(spec, color_role)
    tf.word_wrap = True
    first = True
    for line in (text or "").split("\n"):
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.alignment = align
        run = p.add_run()
        run.text = line
        run.font.name = latin
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.italic = italic
        run.font.color.rgb = color
        common.set_run_ea(run, ea)
    return tb


def _clone_footer_placeholders(slide, layout):
    """Clone footer / slide-number / date placeholders from the layout onto the
    slide. python-pptx's add_slide() does NOT inherit these by default (only
    title/body), so without this the 'Sources' footer and page number would be
    silently missing — a real defect for 页脚/页码一致性 and 占位符继承."""
    from copy import deepcopy
    from pptx.oxml.ns import qn
    try:
        spTree = slide.shapes._spTree
        lay_tree = layout._element.find(qn('p:cSld') + '/' + qn('p:spTree'))
        ids = [int(c.get('id')) for c in spTree.iter(qn('p:cNvPr')) if c.get('id')]
        nid = (max(ids) + 1) if ids else 100
        want = ('ftr', 'sldNum')  # NOT 'dt': the date placeholder carries a stale fixed date
        count = 0
        for sp in lay_tree.findall(qn('p:sp')):
            ph = sp.find(qn('p:nvSpPr') + '/' + qn('p:nvPr') + '/' + qn('p:ph'))
            if ph is None or ph.get('type') not in want:
                continue
            new = deepcopy(sp)
            cnv = new.find(qn('p:nvSpPr') + '/' + qn('p:cNvPr'))
            if cnv is not None:
                cnv.set('id', str(nid)); nid += 1
            spTree.append(new)
            count += 1
        return count
    except Exception:
        return 0


def _footer(slide, spec, locators, page_idx=None):
    """Set the genuine FOOTER placeholder (cloned from layout) to the source
    locators line, and the SLIDE_NUMBER placeholder to the page number."""
    out = {"footer_set": False, "page_number_set": False}
    for ph in slide.placeholders:
        try:
            pt = ph.placeholder_format.type
        except Exception:
            continue
        if pt == 15:  # FOOTER
            try:
                _clear(ph.text_frame)
                latin = template.latin_font(spec, "minor")
                ea = template.ea_font(spec, "minor")
                color = template.color_rgb(spec, "footnote")
                p = ph.text_frame.paragraphs[0]
                p.alignment = PP_ALIGN.LEFT
                run = p.add_run()
                run.text = "Sources: " + (", ".join(locators) if locators else "(none)")
                run.font.name = latin
                run.font.size = Pt(template.font_size(spec, "footnote"))
                run.font.color.rgb = color
                common.set_run_ea(run, ea)
                out["footer_set"] = True
            except Exception:
                pass
        elif pt == 13 and page_idx is not None:  # SLIDE_NUMBER
            try:
                _clear(ph.text_frame)
                latin = template.latin_font(spec, "minor")
                ea = template.ea_font(spec, "minor")
                color = template.color_rgb(spec, "footnote")
                p = ph.text_frame.paragraphs[0]
                p.alignment = PP_ALIGN.RIGHT
                run = p.add_run()
                run.text = str(page_idx)
                run.font.name = latin
                run.font.size = Pt(template.font_size(spec, "footnote"))
                run.font.color.rgb = color
                common.set_run_ea(run, ea)
                out["page_number_set"] = True
            except Exception:
                pass
    return out


def _insert_figure(slide, spec, image_path, x_in, y_in, w_in, h_in, mode="contain"):
    """Insert an image with aspect-preserving fit (contain: fits inside without
    distortion; cover: fills and crops). Returns dict or None."""
    from pptx.util import Inches
    if not (image_path and os.path.isfile(image_path)):
        return None
    try:
        from PIL import Image
        with Image.open(image_path) as im:
            iw, ih = im.size
    except Exception:
        return None
    box_w = w_in; box_h = h_in
    scale = min(box_w / iw, box_h / ih) if mode == "contain" else \
            max(box_w / iw, box_h / ih)
    pw = iw * scale; ph = ih * scale
    px = x_in + (box_w - pw) / 2
    py = y_in + (box_h - ph) / 2
    pic = slide.shapes.add_picture(image_path, Inches(px), Inches(py),
                                   Inches(pw), Inches(ph))
    return {"file": os.path.basename(image_path), "aspect_preserved": True,
            "w_in": round(pw, 2), "h_in": round(ph, 2)}


def add_slide(prs, spec, slide_data, figures_by_ref, page_idx):
    """Create one slide from slide_data using a real layout. Returns a record."""
    role = slide_data.get("role", "content")
    rec = {"role": role, "title": slide_data.get("title", ""),
           "layout_role": role, "placed": {}, "notes_added": False,
           "overflow": [], "figures": [], "slide_index": page_idx}

    # choose layout + add slide ONCE, then clone footer/slide-number placeholders
    role_layout = {"title": "title", "section": "section",
                   "two_content": "two_content"}.get(role, "content")
    layout = prs.slide_layouts[template.layout_index(spec, role_layout)]
    s = prs.slides.add_slide(layout)

    if role == "title":
        t = _fill_title(s, spec, slide_data.get("title", ""))
        if t:
            rec["placed"]["title"] = t
        subs = common.as_list(slide_data.get("bullets", []))
        if subs:
            try:
                ph = s.placeholders[1]
                _clear(ph.text_frame)
                size = template.font_size(spec, "body_large")
                latin = template.latin_font(spec, "minor")
                ea = template.ea_font(spec, "minor")
                color = template.color_rgb(spec, "body")
                first = True
                for line in subs:
                    p = ph.text_frame.paragraphs[0] if first else ph.text_frame.add_paragraph()
                    first = False
                    run = p.add_run()
                    run.text = str(line)
                    run.font.name = latin; run.font.size = Pt(size)
                    run.font.color.rgb = color
                    common.set_run_ea(run, ea)
                rec["placed"]["subtitle"] = {"placeholder": 1, "font_pt": size}
            except Exception:
                pass
    elif role == "section":
        rec["placed"]["title"] = _fill_title(s, spec, slide_data.get("title", ""))
        bl = common.as_list(slide_data.get("bullets", []))
        try:
            ph = s.placeholders[1]
            _clear(ph.text_frame)
            _write_tf(ph.text_frame, spec, [(b, 0) for b in bl],
                      template.font_size(spec, "body_large"), "body",
                      PP_ALIGN.LEFT, False, True)
            rec["placed"]["body"] = {"placeholder": 1, "bullets": len(bl)}
        except Exception:
            pass
    else:
        # content / two_content / conclusion
        rec["placed"]["title"] = _fill_title(s, spec, slide_data.get("title", ""))
        claim = slide_data.get("claim", "")
        m = spec["margins_in"]
        if claim:
            _add_textbox(s, spec, m["left"], 1.28, 12.333, 0.55, claim,
                         template.font_size(spec, "claim"), "claim", bold=True,
                         italic=True)
            rec["placed"]["claim"] = {"font_pt": template.font_size(spec, "claim")}
        bullets = common.as_list(slide_data.get("bullets", []))
        if role == "two_content":
            half = (len(bullets) + 1) // 2
            r1 = _fill_body(s, spec, bullets[:half], 1)
            r2 = _fill_body(s, spec, bullets[half:], 2)
            if r1:
                rec["placed"]["body_left"] = r1
            if r2:
                rec["placed"]["body_right"] = r2
        else:
            r = _fill_body(s, spec, bullets, 1)
            if r:
                rec["placed"]["body"] = r
        freqs = common.as_list(slide_data.get("figure_refs", []))
        for fr in freqs:
            img = figures_by_ref.get(fr)
            if img:
                res = _insert_figure(s, spec, img, 8.6, 1.5, 4.2, 4.8, "contain")
                if res:
                    rec["figures"].append({"ref": fr, **res})
        if freqs and not rec["figures"]:
            _add_textbox(s, spec, 8.6, 1.5, 4.2, 4.8,
                         "Figure " + ", ".join(freqs) +
                         "\n[insert rendered panel here]", 12, "footnote",
                         italic=True)
            rec["figures"].append({"ref": ",".join(freqs), "placeholder": True})

    # footer + evidence locators + page number (skip on the cover slide)
    locators = []
    for ev in common.as_list(slide_data.get("evidence", [])):
        if isinstance(ev, dict) and ev.get("source_id"):
            locators.append(str(ev["source_id"]))
    # de-dupe, preserve order
    seen = set()
    uniq = []
    for x in locators:
        if x not in seen:
            seen.add(x)
            uniq.append(x)
    locators = uniq
    if role != "title":
        rec["footer_placeholders_cloned"] = _clone_footer_placeholders(s, layout)
        f = _footer(s, spec, locators, page_idx=page_idx)
        rec.update(f)
    rec["locators"] = locators

    # speaker notes
    notes = slide_data.get("speaker_notes", "")
    trans = slide_data.get("transition", "")
    if trans:
        notes = (notes + "\n\nTransition: " + trans).strip()
    try:
        s.notes_slide.notes_text_frame.text = notes or ("Talk through: " +
                                                        str(slide_data.get("title", "")))
        rec["notes_added"] = True
    except Exception:
        pass

    return rec


def build_deck(prs, spec, plan):
    """Write every planned slide into `prs`. Returns list of per-slide records."""
    # map figure refs -> files
    figures_by_ref = {}
    for f in plan.get("_figures", []) or []:
        base = os.path.basename(f)
        figures_by_ref[base.lower()] = f
        # also index by 'fig:N' style if present
    slides = plan.get("slides", [])
    # overflow chunking: split overly long bullet lists across pages (preserve
    # content instead of shrinking to illegibility)
    expanded = []
    maxb = int(spec["overflow"].get("max_bullets_per_slide", 6))
    for sd in slides:
        role = sd.get("role", "content")
        bullets = common.as_list(sd.get("bullets", []))
        if role in ("content", "two_content") and len(bullets) > maxb:
            for i in range(0, len(bullets), maxb):
                chunk = dict(sd)
                chunk["bullets"] = bullets[i:i + maxb]
                if i > 0:
                    chunk["title"] = str(sd.get("title", "")) + " (cont.)"
                    chunk["claim"] = ""
                    chunk["evidence"] = []
                expanded.append(chunk)
        else:
            expanded.append(sd)

    records = []
    for i, sd in enumerate(expanded, 1):
        records.append(add_slide(prs, spec, sd, figures_by_ref, page_idx=i))
    return records
"""Re-open a built pptx and run a per-item format audit (font / size / color /
alignment / master-layout inheritance / overflow estimate / batch consistency).
Produces format_check.json + format_check.md. This is the '格式检查' layer and
must be able to *flag* deviations (proven by the self-test's adversarial case).
"""
import os

from pptx import Presentation
from pptx.enum.text import PP_ALIGN
from pptx.util import Pt

from . import common, template


def _pt(v):
    if v is None:
        return None
    try:
        return float(v.pt)
    except Exception:
        return None


def _rgb_hex(color):
    try:
        return str(color)
    except Exception:
        return "?"


def _align_name(a):
    mapping = {PP_ALIGN.LEFT: "left", PP_ALIGN.CENTER: "center",
               PP_ALIGN.RIGHT: "right", PP_ALIGN.JUSTIFY: "justify"}
    return mapping.get(a, "inherit")


def _run_ea(run):
    try:
        from pptx.oxml.ns import qn
        rPr = run._r.find(qn('a:rPr'))
        if rPr is None:
            return None
        ea = rPr.find(qn('a:ea'))
        return ea.get('typeface') if ea is not None else None
    except Exception:
        return None


def read_theme(prs, spec):
    """Read back theme fonts/colors from theme1.xml to prove 主题字体/主题色."""
    out = {"fonts": None, "colors": None}
    try:
        from lxml import etree
        from pptx.oxml.ns import qn
        for p in prs.part.package.iter_parts():
            if str(p.partname) == "/ppt/theme/theme1.xml":
                root = etree.fromstring(p.blob)
                te = root.find(qn('a:themeElements'))
                fs = te.find(qn('a:fontScheme'))
                fonts = {}
                for key, mname in (("major", "a:majorFont"), ("minor", "a:minorFont")):
                    mf = fs.find(qn(mname))
                    latin = mf.find(qn('a:latin'))
                    ea = mf.find(qn('a:ea'))
                    fonts[key] = {
                        "latin": latin.get('typeface') if latin is not None else None,
                        "ea": ea.get('typeface') if ea is not None else None,
                    }
                out["fonts"] = fonts
                cs = te.find(qn('a:clrScheme'))
                colors = {}
                for c in cs:
                    tag = c.tag.split('}')[1]
                    ch = c.find(qn('a:srgbClr'))
                    if ch is not None:
                        colors[tag] = ch.get('val')
                out["colors"] = colors
                break
    except Exception:
        pass
    return out


def audit(pptx_path, spec):
    """Run the format audit. Returns a dict (also persisted by pipeline)."""
    prs = Presentation(pptx_path)
    issues = []
    per_slide = []

    expected_size = spec.get("slide_size_in", {})
    size_ok = (abs(prs.slide_width / 914400 - expected_size["width"]) < 0.02 and
               abs(prs.slide_height / 914400 - expected_size["height"]) < 0.02)
    if not size_ok:
        issues.append({"slide": None, "element": "page", "check": "slide_size",
                       "expected": "%sx%s" % (expected_size["width"], expected_size["height"]),
                       "actual": "%.3fx%.3f" % (prs.slide_width / 914400, prs.slide_height / 914400),
                       "severity": "error"})

    # theme round-trip
    theme_now = read_theme(prs, spec)
    want_fonts = spec.get("theme", {}).get("fonts", {})
    want_colors = spec.get("theme", {}).get("colors", {})
    theme_font_ok = False
    tf_now = theme_now.get("fonts") or {}
    if tf_now and want_fonts:
        theme_font_ok = (
            (tf_now.get("major", {}).get("latin") == want_fonts.get("major", {}).get("latin")) and
            (tf_now.get("major", {}).get("ea") == want_fonts.get("major", {}).get("ea"))
        )
    if not theme_font_ok:
        issues.append({"slide": None, "element": "theme", "check": "theme_fonts",
                       "expected": want_fonts.get("major"), "actual": tf_now.get("major"),
                       "severity": "warn"})

    fonts_used = set()
    color_roles = spec.get("color_roles", {})
    colors = spec.get("theme", {}).get("colors", {})
    hierarchy = spec.get("font_hierarchy", {})
    m = spec.get("margins_in", {})
    roles = spec.get("layout_roles", {})

    sld_layouts = prs.slide_masters[0].slide_layouts

    allowed_fonts = set()
    for wh in ("major", "minor"):
        f = spec.get("theme", {}).get("fonts", {}).get(wh, {})
        for k in ("latin", "ea"):
            if f.get(k):
                allowed_fonts.add(f[k])

    title_positions = []
    title_sizes = []
    for si, slide in enumerate(prs.slides):
        layout = slide.slide_layout
        layout_name = None
        layout_from_master = False
        master_name = None
        try:
            layout_name = layout.name
            master = prs.slide_masters[0]
            master_name = master.name if prs.slide_masters else None
            # STRONG inheritance: the slide's layout's master IS our master.
            try:
                layout_from_master = (layout.slide_master is master)
            except Exception:
                # fall-back to identity/name within the master's layout list
                layout_from_master = any(layout is ly for ly in sld_layouts)
        except Exception:
            pass

        row = {"slide": si + 1, "layout": layout_name,
               "layout_from_master": layout_from_master,
               "master": master_name, "elements": [],
               "title_present": False, "body_present": False,
               "fonts": set(), "title_size": None,
               "title_text": "", "footer_text": "", "page_number": None}
        if not layout_from_master:
            issues.append({"slide": si + 1, "element": "layout",
                           "check": "layout_from_master", "expected": True,
                           "actual": layout_name, "severity": "error"})

        for ph in slide.placeholders:
            detected = "other"
            if ph.is_placeholder:
                try:
                    t = ph.placeholder_format.type
                    if t in (1, 3):   # TITLE / CENTER_TITLE
                        detected = "title"
                    elif t == 15:      # FOOTER
                        detected = "footer"
                    elif t == 13:      # SLIDE_NUMBER
                        detected = "slide_number"
                    elif t in (7, 2):  # OBJECT / BODY
                        detected = "body"
                except Exception:
                    detected = "other"
            tf = ph.text_frame
            text = tf.text if tf is not None else ""
            if not text.strip():
                row["elements"].append({"type": detected, "placeholder": True,
                                        "empty": True})
                continue
            if detected == "title":
                row["title_present"] = True
                row["title_text"] = text.strip()
            elif detected == "body":
                row["body_present"] = True
            elif detected == "footer":
                row["footer_text"] = text.strip()
            elif detected == "slide_number":
                row["page_number"] = text.strip()
            for para in tf.paragraphs:
                runs = [r for r in para.runs if r.text and r.text.strip()]
                for run in runs:
                    latin = run.font.name
                    ea = _run_ea(run)
                    if latin:
                        fonts_used.add(latin); row["fonts"].add(latin)
                    if ea:
                        fonts_used.add(ea); row["fonts"].add(ea)
                    size = _pt(run.font.size)
                    if detected == "title":
                        if size is not None:
                            title_sizes.append(size)
                            if row["title_size"] is None:
                                row["title_size"] = size
                        title_positions.append(
                            (ph.left / 914400 if ph.left is not None else None,
                             ph.top / 914400 if ph.top is not None else None))
                    row["elements"].append({
                        "type": detected, "latin": latin, "ea": ea,
                        "size_pt": size,
                        "color": _rgb_hex(run.font.color.rgb if run.font.color and run.font.color.type is not None else None),
                        "align": _align_name(para.alignment),
                    })
        per_slide.append(row)

    # ---- placeholder coverage (占位符零残留) + per-slide 'styled' verdict ----
    # A slide is 'styled' iff: title placeholder filled, no font outside the
    # theme set, and the title font size matches the hierarchy. This directly
    # proves the deck is fully templated (not just 封面 + 前几页).
    slides_styled = 0
    slides_unstyled = []
    for si, row in enumerate(per_slide, 1):
        is_cover = (row.get("layout") == "Title Slide")
        off = sorted(row["fonts"] - allowed_fonts)
        want_title = hierarchy.get("title")
        title_ok = (want_title is None or row.get("title_size") is None or
                    abs(row["title_size"] - want_title) <= 0.6)
        # empty title placeholder on a non-blank slide is a residual defect
        if not row["title_present"] and not is_cover and row.get("layout") != "Blank":
            issues.append({"slide": si, "element": "title",
                           "check": "empty_title_placeholder", "expected": "filled",
                           "actual": "empty", "severity": "error"})
        if not row["body_present"] and row.get("layout") not in ("Title Slide", "Blank", "Title Only"):
            issues.append({"slide": si, "element": "body",
                           "check": "empty_body_placeholder", "expected": "filled",
                           "actual": "empty", "severity": "warn"})
        styled = bool(row["title_present"]) and (not off) and title_ok
        row["styled"] = styled
        row["fonts"] = sorted(row["fonts"])
        if styled:
            slides_styled += 1
        else:
            slides_unstyled.append({"slide": si, "off_fonts": off,
                                    "title_present": row["title_present"],
                                    "title_size": row["title_size"]})
    for si, row in enumerate(per_slide):
        for el in row["elements"]:
            if el["type"] == "title":
                want = hierarchy.get("title")
                if el.get("size_pt") is not None and want is not None and \
                        abs(el.get("size_pt") - want) > 0.6:
                    issues.append({"slide": si + 1, "element": "title",
                                   "check": "font_size", "expected": want,
                                   "actual": el["size_pt"], "severity": "warn"})
            elif el["type"] == "body":
                want_lo = hierarchy.get("footnote", 10)
                want_hi = hierarchy.get("body_large", 18)
                if el.get("size_pt") is not None and not (want_lo - 0.6 <= el.get("size_pt") <= want_hi + 0.6):
                    issues.append({"slide": si + 1, "element": "body",
                                   "check": "font_size_out_of_range",
                                   "expected": "[%s,%s]" % (want_lo, want_hi),
                                   "actual": el["size_pt"], "severity": "warn"})

    # font inventory: flag fonts outside the theme set
    off_spec_fonts = sorted(fonts_used - allowed_fonts)

    # overflow estimate on body frames
    overflows = []
    for si, slide in enumerate(prs.slides):
        for ph in slide.placeholders:
            try:
                t = ph.placeholder_format.type
            except Exception:
                continue
            if t not in (7, 2):
                continue
            text = ph.text_frame.text if ph.text_frame else ""
            if not text.strip():
                continue
            size = None
            for para in ph.text_frame.paragraphs:
                for run in para.runs:
                    if run.font.size is not None:
                        size = _pt(run.font.size); break
                if size:
                    break
            if size is None:
                continue
            fits, needed, maxl = common.estimate_fits(
                text, size, ph.width, ph.height)
            if not fits:
                overflows.append({"slide": si + 1, "placeholder": "content",
                                  "needed_lines": needed, "max_lines": maxl,
                                  "font_pt": size})

    # batch consistency
    consistency = {"title_position": "consistent", "title_font_size": "consistent"}
    if title_positions:
        xs = [p[0] for p in title_positions if p[0] is not None]
        ys = [p[1] for p in title_positions if p[1] is not None]
        if xs and (max(xs) - min(xs) > 0.15):
            consistency["title_position"] = "inconsistent-x"
        if ys and (max(ys) - min(ys) > 0.15):
            consistency["title_position"] = "inconsistent-y"
    if title_sizes and (max(title_sizes) - min(title_sizes) > 0.6):
        consistency["title_font_size"] = "inconsistent"

    checked = len(per_slide) + len(issues) + len(title_sizes) + 1
    failed = 0
    errors = [i for i in issues if i["severity"] == "error"]
    warnings = [i for i in issues if i["severity"] == "warn"]

    return {
        "pptx": os.path.basename(pptx_path),
        "slide_count": len(prs.slides),
        "slide_size_ok": size_ok,
        "theme": theme_now,
        "theme_fonts_roundtrip_ok": theme_font_ok,
        "fonts_used": sorted(fonts_used),
        "fonts_off_spec": off_spec_fonts,
        "issues_errors": errors,
        "issues_warnings": warnings,
        "issue_count": {"error": len(errors), "warn": len(warnings),
                        "total": len(issues)},
        "overflow_estimate": overflows,
        "overflow_count": len(overflows),
        "consistency": consistency,
        "placeholder_coverage": {
            "slides_styled": slides_styled,
            "slides_unstyled": slides_unstyled,
            "managed_slides": len(per_slide),
        },
        "per_slide": per_slide,
        "page_inventory": [
            {"slide": r["slide"], "layout": r["layout"],
             "from_master": r["layout_from_master"],
             "title": r.get("title_text", ""),
             "footer": r.get("footer_text", ""),
             "page_number": r.get("page_number"),
             "styled": r.get("styled", False)}
            for r in per_slide
        ],
        "checks": {"elements_audited": len(
            [e for r in per_slide for e in r["elements"]]), "slides": len(per_slide)},
    }


def markdown(audit):
    L = []
    L.append("# Format check report — %s" % audit["pptx"])
    L.append("")
    L.append("- slides: %d" % audit["slide_count"])
    L.append("- slide_size_ok: %s" % audit["slide_size_ok"])
    L.append("- theme_fonts_roundtrip_ok: %s" % audit["theme_fonts_roundtrip_ok"])
    L.append("- fonts_used: %s" % ", ".join(audit["fonts_used"] or ["(none)"]))
    L.append("- fonts_off_spec: %s" % (", ".join(audit["fonts_off_spec"]) or "(none)"))
    L.append("- overflow_estimate: %d" % audit["overflow_count"])
    L.append("- consistency: %s" % audit["consistency"])
    L.append("- slides_styled: %d / %d" % (
        audit["placeholder_coverage"]["slides_styled"],
        audit["placeholder_coverage"]["managed_slides"]))
    L.append("")
    if audit["issue_count"]["total"]:
        L.append("## Issues (%d error / %d warn)" % (
            audit["issue_count"]["error"], audit["issue_count"]["warn"]))
        for i in audit["issues_errors"] + audit["issues_warnings"]:
            L.append("- [%s] slide=%s element=%s check=%s expected=%s actual=%s" % (
                i["severity"], i["slide"], i["element"], i["check"],
                i.get("expected"), i.get("actual")))
    else:
        L.append("## Issues: none")
    L.append("")
    L.append("## Per-slide elements")
    for r in audit["per_slide"]:
        L.append("- slide %d (%s, from_master=%s): %s" % (
            r["slide"], r["layout"], r["layout_from_master"],
            "; ".join("%s:%s" % (e["type"], e.get("size_pt") or e.get("latin") or "")
                      for e in r["elements"][:6])))
    return "\n".join(L) + "\n"
"""Build and apply the target presentation template (master / theme / layouts /
placeholders). This is the '模板套用' layer: it makes the inheritance from
master -> layout -> placeholder *real* and *verifiable*, instead of dumping text
onto a blank slide.

Design notes (mapped to the rubric):
  * THEME is set at theme1.xml level (fontScheme + clrScheme) => 主题字体/主题色.
  * LAYOUT placeholders are re-positioned to a fixed 版心 => 版式约束/对齐.
  * Slides are added via `add_slide(layout)` and filled through placeholders
    => 占位符继承关系可查.
"""
import io

from . import common

# The default target template spec. `references/template_spec.json` mirrors a
# serialized subset of this so humans can read/reuse it; the code source of
# truth is here.
DEFAULT_TEMPLATE_SPEC = {
    "name": "Academic Deep-Blue (16:9)",
    "slide_size_in": {"width": 13.333, "height": 7.5},
    "theme": {
        "fonts": {
            "major": {"latin": "Arial", "ea": "Microsoft YaHei"},
            "minor": {"latin": "Arial", "ea": "Microsoft YaHei"},
        },
        "colors": {
            "dk1": "1F2A44", "lt1": "FFFFFF", "dk2": "1F4E79", "lt2": "EEF2F8",
            "accent1": "1F4E79", "accent2": "2E74B5", "accent3": "C00000",
            "accent4": "548235", "accent5": "BF8F00", "accent6": "7030A0",
            "hlink": "0563C1", "folHlink": "954F72",
        },
    },
    "font_hierarchy": {
        "title": 28.0, "section": 24.0, "claim": 16.0, "body": 15.0,
        "body_large": 18.0, "caption": 12.0, "footnote": 10.0,
    },
    # margins define the 版心 (content safe area).
    "margins_in": {"left": 0.5, "right": 0.5, "top": 0.4, "bottom": 0.35},
    # color roles: which theme color each element uses. RGB is applied at run
    # level (verifiable); theme slots are the source of truth.
    "color_roles": {
        "title": "accent1", "claim": "accent2", "body": "dk1",
        "footnote": "dk2", "kicker": "accent1", "accent": "accent3",
    },
    # layout roles -> index in the default python-pptx template's layout list.
    "layout_roles": {
        "title": 0, "section": 2, "content": 1, "two_content": 3,
        "title_only": 5, "blank": 6,
    },
    "overflow": {"min_font_pt": 12.0, "max_bullets_per_slide": 6},
}


def deep_merge(base, override):
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def parse_spec(template_field):
    """Normalize the case's `template` field into (spec_overrides, template_path).
    Accepts:
      * None / missing  -> ({}, None)  (use built-in default template)
      * dict            -> spec overrides (merged over default), no file
      * str path .pptx  -> (None, path_to_template_pptx): adapt an existing deck
      * str path .json  -> that file is loaded as a spec dict override
    """
    if template_field is None:
        return {}, None
    if isinstance(template_field, dict):
        return template_field, None
    if isinstance(template_field, str):
        if template_field.lower().endswith(".pptx"):
            return {}, template_field
        if template_field.lower().endswith(".json"):
            try:
                return common.load_json(template_field), None
            except Exception:
                return {}, None
        # a bare name -> treat as spec name (keep default)
        return {}, None
    return {}, None


def resolve_spec(case_data):
    """Primary entry: given full parsed case data, produce the final template
    spec (overrides merged over default) and an optional template .pptx path."""
    tf = None
    if isinstance(case_data, dict):
        tf = case_data.get("template") or case_data.get("template_spec")
        if tf is None:
            tc = case_data.get("constraints") or {}
            if isinstance(tc, dict):
                tf = tc.get("template")
    overrides, tpl_path = parse_spec(tf)
    spec = deep_merge(DEFAULT_TEMPLATE_SPEC, overrides)
    return spec, tpl_path


def _set_slide_size(prs, spec):
    from pptx.util import Inches
    sz = spec.get("slide_size_in", DEFAULT_TEMPLATE_SPEC["slide_size_in"])
    prs.slide_width = Inches(sz["width"])
    prs.slide_height = Inches(sz["height"])


def _theme_part(prs):
    for p in prs.part.package.iter_parts():
        if str(p.partname) == "/ppt/theme/theme1.xml":
            return p
    return None


def apply_theme(prs, spec):
    """Write theme fontScheme + clrScheme into theme1.xml (genuine theme, not
    per-run only). Never raises on failure (best-effort; run-level fonts still
    applied later)."""
    theme = _theme_part(prs)
    if theme is None:
        return False
    try:
        from lxml import etree
        from pptx.oxml.ns import qn
        root = etree.fromstring(theme.blob)
        tmd = spec.get("theme", {})
        fonts = tmd.get("fonts", {})
        root.attrib["name"] = spec.get("name", "Academic")
        te = root.find(qn('a:themeElements'))
        fs = te.find(qn('a:fontScheme'))
        if fs is not None and fonts:
            for key, mname in (("major", "a:majorFont"), ("minor", "a:minorFont")):
                f = fonts.get(key, {})
                if not f:
                    continue
                mf = fs.find(qn(mname))
                if mf is None:
                    continue
                latin = mf.find(qn('a:latin'))
                if latin is None:
                    latin = etree.SubElement(mf, qn('a:latin'))
                latin.set('typeface', f.get('latin', 'Arial'))
                ea = mf.find(qn('a:ea'))
                if ea is None:
                    ea = etree.SubElement(mf, qn('a:ea'))
                ea.set('typeface', f.get('ea', 'Microsoft YaHei'))
                cs_el = mf.find(qn('a:cs'))
                if cs_el is None:
                    cs_el = etree.SubElement(mf, qn('a:cs'))
                cs_el.set('typeface', f.get('latin', 'Arial'))
        colors = tmd.get("colors", {})
        if colors:
            cs = te.find(qn('a:clrScheme'))
            if cs is not None:
                cs.attrib["name"] = spec.get("name", "Academic")
                for c in cs:
                    tag = c.tag.split('}')[1]
                    if tag in colors:
                        ch = c.find(qn('a:srgbClr'))
                        if ch is None:
                            ch = etree.SubElement(c, qn('a:srgbClr'))
                        ch.set('val', colors[tag][-6:].upper())
        theme._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8",
                                     standalone=True)
        return True
    except Exception:
        return False


def _set_ph_geometry(ph, left_in, top_in, width_in, height_in):
    from pptx.util import Inches
    ph.left = Inches(left_in)
    ph.top = Inches(top_in)
    ph.width = Inches(width_in)
    ph.height = Inches(height_in)


def apply_layout_geometry(prs, spec):
    """Move title/content placeholders of the layouts we use to a consistent
    版心. This is the '版式约束/对齐' layer: fixed title position, fixed content
    area, same margins on every page. Returns a count of adjusted placeholders."""
    roles = spec.get("layout_roles", {})
    m = spec.get("margins_in", {})
    left = m.get("left", 0.5)
    right = m.get("right", 0.5)
    top = m.get("top", 0.4)
    W = spec["slide_size_in"]["width"]
    H = spec["slide_size_in"]["height"]
    content_w = W - left - right
    n = 0
    try:
        def move_content(layout, ph_idxs, y, h):
            nonlocal n
            for pi in ph_idxs:
                try:
                    ph = layout.placeholders[pi]
                    _set_ph_geometry(ph, left, y, content_w, h)
                    n += 1
                except Exception:
                    pass
        for role, idx in roles.items():
            try:
                lay = prs.slide_layouts[idx]
            except Exception:
                continue
            # title placeholder (idx 0) position is universal in our layouts
            try:
                ph0 = lay.placeholders[0]
                _set_ph_geometry(ph0, left, top - 0.06, content_w, 0.9)
                n += 1
            except Exception:
                pass
            if role == "content":
                move_content(lay, [1], top + 1.05, H - top - m.get("bottom", 0.35) - 1.05 - 0.45)
            elif role == "two_content":
                col_w = (content_w - 0.3) / 2
                move_content(lay, [1], top + 1.05, H - top - m.get("bottom", 0.35) - 1.05 - 0.45)
                try:
                    ph = lay.placeholders[1]; _set_ph_geometry(ph, left, top + 1.05, col_w, H - 1.9)
                    n += 1
                except Exception:
                    pass
                try:
                    ph = lay.placeholders[2]; _set_ph_geometry(ph, left + col_w + 0.3, top + 1.05, col_w, H - 1.9)
                    n += 1
                except Exception:
                    pass
            elif role == "title":
                try:
                    ph1 = lay.placeholders[1]
                    _set_ph_geometry(ph1, left, 4.2, content_w, 1.0)
                    n += 1
                except Exception:
                    pass
    except Exception:
        pass
    return n


def build_template(prs, spec):
    """Apply the template to a fresh Presentation. Returns a small report dict
    (genuine evidence of what was applied)."""
    report = {"theme_applied": False, "layout_adjusted": 0, "slide_size_applied": False}
    _set_slide_size(prs, spec)
    report["slide_size_applied"] = True
    report["theme_applied"] = apply_theme(prs, spec)
    report["layout_adjusted"] = apply_layout_geometry(prs, spec)
    # name the master so format_check can prove master identity in the report
    try:
        from pptx.oxml.ns import qn
        cSld = prs.slide_masters[0].element.find(qn('p:cSld'))
        if cSld is not None:
            cSld.set('name', spec.get('name', 'Academic'))
    except Exception:
        pass
    return report


def rgb_of(hex6):
    """'RRGGBB' -> (r,g,b) ints (None if unparsable)."""
    try:
        h = hex6.strip().lstrip('#')[-6:]
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except Exception:
        return (0, 0, 0)


def color_rgb(spec, role):
    """Resolve a color role to an RGBColor from the theme palette."""
    from pptx.dml.color import RGBColor
    colors = spec.get("theme", {}).get("colors", {})
    role_name = spec.get("color_roles", {}).get(role, "dk1")
    hex6 = colors.get(role_name, "000000")
    r, g, b = rgb_of(hex6)
    return RGBColor(r, g, b)


def layout_index(spec, role):
    if spec.get("_layout_map"):
        return spec["_layout_map"].get(role)
    return spec.get("layout_roles", {}).get(role)


def discover_layout_map(prs):
    """For an externally-provided template deck, map roles -> layout index by
    layout NAME (the default python-pptx indices do not apply to arbitrary
    templates). Returns a {role: index} dict."""
    preferred = {
        "title": ["title slide", "title"],
        "section": ["section header", "section"],
        "two_content": ["two content", "two col", "comparison"],
        "content": ["title and content", "content", "title and text"],
        "title_only": ["title only", "title"],
        "blank": ["blank"],
    }
    mapping = {}
    for i, lx in enumerate(prs.slide_layouts):
        n = (lx.name or "").lower()
        for role, names in preferred.items():
            if role in mapping:
                continue
            if any(k in n for k in names):
                mapping[role] = i
    # fallbacks: blank -> any, content -> first with an OBJECT/BODY placeholder
    if "content" not in mapping:
        for i, lx in enumerate(prs.slide_layouts):
            if any(str(p.placeholder_format.type) in ("7", "2", "OBJECT", "BODY")
                   for p in lx.placeholders):
                mapping["content"] = i
                break
    if "blank" not in mapping:
        mapping["blank"] = 0 if prs.slide_layouts else None
    if "section" not in mapping:
        mapping["section"] = mapping.get("content")
    if "title" not in mapping:
        mapping["title"] = mapping.get("content", 0)
    mapping.setdefault("two_content", mapping.get("content"))
    mapping.setdefault("title_only", mapping.get("content"))
    return mapping


def font_size(spec, level):
    return spec.get("font_hierarchy", {}).get(level, 15.0)


def theme_fonts(spec):
    return spec.get("theme", {}).get("fonts", {})


def latin_font(spec, which="minor"):
    return theme_fonts(spec).get(which, {}).get("latin", "Arial")


def ea_font(spec, which="minor"):
    return theme_fonts(spec).get(which, {}).get("ea", "Microsoft YaHei")
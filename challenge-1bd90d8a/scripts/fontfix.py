"""Font + export parameter setup so figures are *editable and printable*.

Two things decide whether a generated figure can be reused in a paper:

1. SVG text must stay as real ``<text>`` elements, not converted to paths.
   ``svg.fonttype = 'none'`` keeps every label editable in Inkscape/Illustrator.
2. PDF text must be real, extractable text (TrueType subset), not Type 3
   outline glyphs. ``pdf.fonttype = 42`` does that.

The module also tries to register a CJK font so Chinese axis labels / entity
names do not render as empty boxes.  When no CJK font is installed it records
a warning instead of guessing, so the caller can surface it in `uncertainty`.
"""
import os

# Fonts probed on Linux CI images and on Windows, in preference order.
_CJK_FONT_FILES = [
    "NotoSansCJK-Regular.ttc", "NotoSansCJKsc-Regular.otf",
    "SourceHanSansSC-Regular.otf", "SourceHanSansCN-Regular.otf",
    "WenQuanYiZenHei.ttc", "WenQuanYiMicroHei.ttc",
]
_CJK_FONT_NAMES = [
    "Noto Sans CJK SC", "Source Han Sans SC", "WenQuanYi Zen Hei",
    "WenQuanYi Micro Hei", "SimHei", "Microsoft YaHei", "SimSun",
]


def _find_cjk_font_file():
    roots = [
        os.environ.get("FONT_HOME", ""),
        "/usr/share/fonts", "/usr/local/share/fonts", "~/.fonts",
        "C:/Windows/Fonts",
    ]
    seen = set()
    for root in roots:
        if not root:
            continue
        root = os.path.expanduser(root)
        if not os.path.isdir(root):
            continue
        for dp, _dn, fn in os.walk(root):
            for name in fn:
                low = name.lower()
                if any(f.lower() == low for f in _CJK_FONT_FILES) or (
                    low.endswith((".ttf", ".otf", ".ttc"))
                    and ("cjk" in low or "han" in low or "heiti" in low
                         or "yahei" in low or "simhei" in low or "simsun" in low)):
                    p = os.path.join(dp, name)
                    if p not in seen:
                        seen.add(p)
                        yield p


def _cjk_available_in_matplotlib():
    try:
        from matplotlib import font_manager
    except Exception:
        return None
    installed = {f.name for f in font_manager.fontManager.ttflist}
    for name in _CJK_FONT_NAMES:
        if name in installed:
            return name
    return None


def has_cjk(text):
    """True if ``text`` contains a CJK codepoint worth caring about."""
    if not text:
        return False
    for ch in text:
        o = ord(ch)
        if 0x2E80 <= o <= 0x9FFF or 0xF900 <= o <= 0xFAFF or 0xFF00 <= o <= 0xFFEF:
            return True
    return False


def setup_fonts(labels):
    """Register any discoverable CJK font and return (family_or_None, warnings).

    ``labels`` is an iterable of the strings that will appear on the figure;
    only when one of them is CJK do we bother trying to register a font.
    """
    texts = [str(x) for x in labels if x]
    need_cjk = any(has_cjk(t) for t in texts)
    warnings = []
    if not need_cjk:
        return None, warnings

    import matplotlib
    from matplotlib import font_manager

    name = _cjk_available_in_matplotlib()
    if name:
        matplotlib.rcParams["font.family"] = ["DejaVu Sans", name]
        return name, warnings

    registered = None
    for path in _find_cjk_font_file():
        try:
            font_manager.fontManager.addfont(path)
            registered = os.path.basename(path)
            break
        except Exception as exc:
            warnings.append("font register failed %s: %s" % (path, str(exc)))

    if registered:
        # Re-check now that we added a font.
        name = _cjk_available_in_matplotlib()
        if name:
            matplotlib.rcParams["font.family"] = ["DejaVu Sans", name]
            return name, warnings

    warnings.append(
        "figure contains CJK labels but no CJK font is installed; "
        "CJK glyphs may render as empty boxes")
    return None, warnings


def apply_export_rc():
    """Set rcParams for editable SVG and extractable PDF text. Idempotent."""
    import matplotlib
    matplotlib.rcParams["svg.fonttype"] = "none"   # keep <text> editable
    matplotlib.rcParams["pdf.fonttype"] = 42       # TrueType embed, real text
    matplotlib.rcParams["ps.fonttype"] = 42
    matplotlib.rcParams["pdf.use14corefonts"] = False
    matplotlib.rcParams["svg.hashsalt"] = "data-figures-v1"  # deterministic
    matplotlib.rcParams["figure.dpi"] = 100
    matplotlib.rcParams["savefig.bbox"] = "tight"
    matplotlib.rcParams["axes.unicode_minus"] = False  # proper minus sign
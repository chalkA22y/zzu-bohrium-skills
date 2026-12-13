"""CJK/Unicode font resolution for matplotlib, so charts and previews render
in the sandbox (Linux) as well as Windows. Falls back honestly when no CJK
font exists; the deck itself is editable text and does not depend on this.
"""
import os
import glob

_CJK_CANDIDATES = []


def _collect():
    cands = []
    paths = []
    for base in (os.environ.get("EVIDENCE_DECK_FONTS"),):
        if base:
            paths.append(base)
    # Windows
    import platform
    if platform.system() == "Windows":
        windir = os.environ.get("WINDIR", r"C:\Windows")
        paths.append(os.path.join(windir, "Fonts"))
    # Linux common CJK font paths
    paths += [
        "/usr/share/fonts/opentype/noto",
        "/usr/share/fonts/truetype/noto",
        "/usr/share/fonts/opentype",
        "/usr/share/fonts/truetype",
        "/opt/mamba/fonts",
        "/opt/conda/fonts",
    ]
    names = [
        "NotoSansCJK*", "NotoSansSC*", "NotoSerifCJK*", "SourceHanSans*",
        "WQY*", "wqy*", "DroidSansFallback*", "msyh*", "simhei*",
        "simsun*", "AR PL*", "ukai*", "uming*", "*.ttc", "*.ttf", "*.otf",
    ]
    for base in paths:
        if not os.path.isdir(base):
            continue
        for pat in names:
            cands += glob.glob(os.path.join(base, pat))
    # Windows explicit font files (simplified Chinese)
    if platform.system() == "Windows":
        windir = os.environ.get("WINDIR", r"C:\Windows")
        for f in ("msyh.ttc", "msyhbd.ttc", "simhei.ttf", "simsun.ttc"):
            p = os.path.join(windir, "Fonts", f)
            if os.path.isfile(p):
                cands.append(p)
    dedup = []
    seen = set()
    for c in cands:
        k = os.path.abspath(c)
        if k not in seen:
            seen.add(k)
            dedup.append(c)
    # Prefer static (non-variable) CJK fonts; matplotlib mishandles
    # variable-font weights ("now using 100"). Order matters: msyh/simhei
    # first, then Noto static, then anything else.
    def _rank(c):
        base = os.path.basename(c).lower()
        if base in ("msyh.ttc", "msyhbd.ttc", "simhei.ttf", "simsun.ttc",
                    "simhei.ttf"):
            return 0
        if "notosans" in base and "vf" not in base and "variable" not in base:
            return 1
        if "notosans" in base:
            return 2
        if base.endswith((".ttf", ".otf")):
            return 3
        return 4
    dedup.sort(key=_rank)
    return dedup


def register():
    """Register the first matching CJK font with matplotlib. Returns font
    family name or None."""
    if _CJK_CANDIDATES:
        return register_from(_CJK_CANDIDATES)
    cands = _collect()
    if not cands:
        return None
    fam = register_from(cands)
    if fam:
        _CJK_CANDIDATES.extend(cands)
    return fam


def register_from(paths):
    try:
        import matplotlib
        from matplotlib import font_manager as fm
    except Exception:
        return None
    for p in paths:
        try:
            fm.fontManager.addfont(p)
            name = fm.FontProperties(fname=p).get_name()
            if name:
                matplotlib.rcParams["font.family"] = "sans-serif"
                matplotlib.rcParams["font.sans-serif"] = [name, "DejaVu Sans"]
                matplotlib.rcParams["axes.unicode_minus"] = False
                return name
        except Exception:
            continue
    return None


def has_cjk():
    return register() is not None
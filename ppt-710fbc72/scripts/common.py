"""Shared helpers for the academic-ppt-template skill.

Pure-stdlib (no third-party imports) so the ingest/plan path always runs
even when python-pptx / PIL / matplotlib are missing.
"""
import os
import re
import sys
import unicodedata
from pathlib import Path

SKILL_NAME = "academic-ppt-template-adaptation"
SKILL_VERSION = "1.0.0"


def setup_utf8_stdio():
    """Force UTF-8 stdout/stderr so Chinese never mojibakes on a GBK console."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")


def norm(s):
    """NFKC + collapse whitespace, for verbatim-quote matching."""
    if s is None:
        return ""
    s = unicodedata.normalize("NFKC", str(s))
    s = s.replace("\u200b", "").replace("\u00a0", " ").replace("\u3000", " ")
    return re.sub(r"\s+", " ", s).lower().strip()


def strip_ws(s):
    if s is None:
        return ""
    return re.sub(r"\s+", " ", str(s)).strip()


def load_json(path):
    import json
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def dump_json(obj, path):
    import json
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def dump_text(s, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(s)


def as_list(x):
    if x is None:
        return []
    if isinstance(x, (list, tuple)):
        return list(x)
    return [x]


def is_cjk(ch):
    o = ord(ch)
    return (0x4E00 <= o <= 0x9FFF) or (0x3400 <= o <= 0x4DBF) or \
           (0xF900 <= o <= 0xFAFF) or (0x3000 <= o <= 0x303F) or \
           (0xFF00 <= o <= 0xFFEF)


def display_width(s):
    """Display width in half-width units; CJK counts ~2x, latin ~1x."""
    w = 0.0
    for ch in (s or ""):
        w += 1.0 if is_cjk(ch) else 0.55
    return w


# ---------------------------------------------------------------------------
# Layout-independent discovery of scripts/. The package is unpacked in three
# layouts (dev tree / skill bundle / ARM bundle); probe candidates instead of
# hard-coding a relative path.
# ---------------------------------------------------------------------------
_MARKER = "template.py"


def _is_scripts_dir(p):
    if not p or not os.path.isdir(p):
        return False
    return os.path.isfile(os.path.join(p, _MARKER))


def find_scripts_dir(start_file=None):
    env = os.environ.get("SKILL_SCRIPTS")
    if env and _is_scripts_dir(env):
        return env
    here = Path(start_file or __file__).resolve()
    cur = here
    roots = []
    for _ in range(6):
        roots.append(cur)
        nxt = cur.parent
        if nxt == cur:
            break
        cur = nxt
    candidates = []
    for r in roots:
        candidates += [
            os.path.join(r, "scripts"),
            os.path.join(r, "src", "scripts"),
            os.path.join(r, "outputs", "scripts"),
            os.path.join(r, "results", "scripts"),
        ]
        skills = os.path.join(r, "skills")
        if os.path.isdir(skills):
            try:
                for sub in os.listdir(skills):
                    candidates.append(os.path.join(skills, sub, "scripts"))
            except OSError:
                pass
    seen = set()
    for c in candidates:
        c = os.path.normpath(c)
        if c in seen:
            continue
        seen.add(c)
        if _is_scripts_dir(c):
            return c
    return None


def skill_root_from(scripts_dir):
    p = Path(scripts_dir)
    for d in (p.parent, p.parent.parent, p.parent.parent.parent):
        if (d / "SKILL.md").is_file():
            return str(d)
    return str(p.parent)


# ---------------------------------------------------------------------------
# CJK-aware font discovery for matplotlib PNG previews (best-effort).
# ---------------------------------------------------------------------------
_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\simsun.ttc",
    r"C:\Windows\Fonts\arial.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
]


def find_font():
    for c in _FONT_CANDIDATES:
        if os.path.isfile(c):
            return c
    return None


# ---------------------------------------------------------------------------
# Text overflow estimation (heuristic; the honest format check reports
# *estimated* overflow, because python-pptx cannot measure glyph metrics).
# ---------------------------------------------------------------------------
EMU_PER_PT = 12700


def estimate_lines(text, font_pt, box_w_emu):
    """Estimated wrapped line count. char width in points ~= 0.55*font_pt for
    latin / 1.0*font_pt for CJK. Returns int >= 1 (0 for empty text)."""
    text = text or ""
    if not text.strip():
        return 0
    box_w_pts = box_w_emu / EMU_PER_PT
    cell_pts = font_pt * 0.5          # width of one half-width unit
    max_units = max(1.0, box_w_pts / cell_pts)
    total = 0
    for chunk in text.split("\n"):
        if not chunk:
            total += 1
            continue
        w = display_width(chunk)
        lines = int(w // max_units) + (1 if w % max_units > 0.001 else 0)
        total += max(1, lines)
    return total


def estimate_fits(text, font_pt, box_w_emu, box_h_emu, line_h_factor=1.25):
    """Return (fits: bool, needed_lines: int, max_lines: int)."""
    needed = estimate_lines(text, font_pt, box_w_emu)
    line_h_emu = font_pt * line_h_factor * EMU_PER_PT
    max_lines = max(1, int(box_h_emu / line_h_emu))
    return (needed <= max_lines), needed, max_lines


def shrink_to_fit(text, box_w_emu, box_h_emu, start_pt, min_pt, step=1.0,
                  line_h_factor=1.25):
    """Largest font size in [min_pt, start_pt] that fits (by the heuristic), or
    min_pt. Caller must still check the final size fits."""
    if not text:
        return start_pt
    pt = float(start_pt)
    while pt > min_pt:
        fits, _, _ = estimate_fits(text, pt, box_w_emu, box_h_emu, line_h_factor)
        if fits:
            return pt
        pt -= step
    return min_pt


def set_run_ea(run, ea_typeface):
    """Write the east-asian (CJK) typeface onto a run's rPr so PowerPoint
    renders Chinese with the right font. python-pptx only exposes latin name."""
    try:
        from pptx.oxml.ns import qn
        rPr = run._r.get_or_add_rPr()
        ea = rPr.find(qn('a:ea'))
        if ea is None:
            ea = rPr.makeelement(qn('a:ea'), {})
            rPr.insert(0, ea)
        ea.set('typeface', ea_typeface)
    except Exception:
        pass


def font_env_report(spec):
    """Honest '字体缺失回退' check: for each font named in the template spec,
    report whether it is actually installed in THIS render environment. The pptx
    stores the correct font names either way; only a real render would substitute
    a missing one."""
    names = set()
    for wh in ("major", "minor"):
        f = (spec.get("theme", {}) or {}).get("fonts", {}).get(wh, {})
        for k in ("latin", "ea"):
            if f.get(k):
                names.add(f[k])
    avail = {}
    try:
        from matplotlib import font_manager
        installed = {fm.name for fm in font_manager.fontManager.ttflist}
        for n in sorted(names):
            avail[n] = (n in installed)
    except Exception:
        avail = {n: None for n in sorted(names)}  # unknown (no matplotlib)
    missing = [n for n, v in avail.items() if v is False]
    unknown = [n for n, v in avail.items() if v is None]
    cjk_path = find_font()
    cjk = bool(cjk_path) and any(
        k in (cjk_path or "").lower() for k in
        ("msyh", "simhei", "simsun", "cjk", "wqy", "noto"))
    if missing:
        note = ("fonts %s are NOT installed in this environment -> a real render "
                "would substitute them (the .pptx keeps the correct names)") % \
                (", ".join(missing))
    elif unknown:
        note = ("font availability unknown for %s (matplotlib unavailable, "
                "cannot probe installed fonts)") % (", ".join(unknown))
    else:
        note = "all theme fonts present in env"
    return {"fonts": avail, "cjk_font_found": cjk, "note": note}
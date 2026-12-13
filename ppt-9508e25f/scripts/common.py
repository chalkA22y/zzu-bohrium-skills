"""Shared helpers for the academic-presentation-authoring skill.

Pure stdlib. No imports of third-party libs here (kept import-light so the
ingest path always runs even when python-pptx/PIL are missing).
"""
import io
import os
import re
import sys
import unicodedata
from pathlib import Path

# Skill metadata (single source of truth).
SKILL_NAME = "academic-ppt-authoring"
SKILL_VERSION = "1.0.0"


def setup_utf8_stdio():
    """Force UTF-8 stdout/stderr so Chinese output never mojibakes on a
    GBK console (Windows code page 936) and subprocess capture stays UTF-8."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            # Stream may be a replaced StringIO in tests; ignore.
            pass
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")


def norm(s):
    """Normalize a string for verbatim-quote matching (NFKC + collapse space)."""
    if s is None:
        return ""
    s = unicodedata.normalize("NFKC", str(s))
    s = s.replace("\u200b", "").replace("\u00a0", " ").replace("\u3000", " ")
    s = re.sub(r"\s+", " ", s)
    return s.lower().strip()


def strip_ws(s):
    if s is None:
        return ""
    return re.sub(r"\s+", " ", str(s)).strip()


def load_json(path):
    import json
    with open(path, "r", encoding="utf-8") as f:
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


# ---------------------------------------------------------------------------
# Layout-independent discovery of the skill's scripts/ directory.
#
# The same package is unpacked in (at least) three layouts:
#   * development tree : <root>/scripts/ , <root>/src/reproduce.py
#   * skill bundle      : <root>/scripts/ , <root>/SKILL.md
#   * ARM bundle        : outputs/scripts/ or results/scripts/ or skills/*/scripts/
# So we search candidate directories instead of hard-coding one relative path.
# ---------------------------------------------------------------------------
_MARKER = "build_pptx.py"


def _is_scripts_dir(p):
    if not p or not os.path.isdir(p):
        return False
    return os.path.isfile(os.path.join(p, _MARKER))


def find_scripts_dir(start_file=None):
    """Return the scripts/ dir that contains build_pptx.py, or None."""
    env = os.environ.get("SKILL_SCRIPTS")
    if env and _is_scripts_dir(env):
        return env

    here = Path(start_file or __file__).resolve()
    # here is likely .../scripts/common.py; scripts dir is here's parent when
    # common.py lives directly in scripts/. But when bundled as a module the
    # __file__ may differ, so collect several roots and probe each.
    roots = []
    cur = here
    for _ in range(5):
        roots.append(cur.parent)
        cur = cur.parent

    candidates = []
    for r in roots:
        if str(r) == os.path.dirname(str(r)):
            continue
        candidates += [
            os.path.join(r, "scripts"),
            os.path.join(r, "outputs", "scripts"),
            os.path.join(r, "results", "scripts"),
        ]
        # ARM bundle may nest the skill under skills/<name>/scripts
        for child in ("skills",):
            base = os.path.join(r, child)
            if os.path.isdir(base):
                for sub in os.listdir(base):
                    candidates.append(os.path.join(base, sub, "scripts"))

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
    """Best-effort skill root (dir containing SKILL.md), for reading references."""
    p = Path(scripts_dir)
    for d in (p.parent, p.parent.parent, p.parent.parent.parent):
        if (d / "SKILL.md").is_file():
            return str(d)
    return str(p.parent)


# ---------------------------------------------------------------------------
# CJK-aware font discovery for PNG previews (best-effort, never raises).
# ---------------------------------------------------------------------------
_FONT_CANDIDATES = [
    # Windows
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\simsun.ttc",
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
    # Linux
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
]


def find_font():
    for c in _FONT_CANDIDATES:
        if os.path.isfile(c):
            return c
    return None
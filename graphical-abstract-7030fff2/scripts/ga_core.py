#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared primitives for the graphical-abstract skill.

This module is pure standard-library Python (no third-party imports) and holds:
  * the drawing primitive model (a list of `P` objects) shared by the SVG /
    PNG / PDF emitters so all three formats are generated from the *same*
    geometry -- the SVG is the editable source, the PNG/PDF are faithful
    previews of that same model;
  * deterministic text metrics (character-width approximation + wrapping) used
    by the layout engine;
  * a colourblind-safe, grayscale-distinguishable palette (Okabe-Ito).

Determinism: no randomness, no wall-clock, no dict-order dependence (callers
iterate `sorted(...)` when order matters).
"""

from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

# ---------------------------------------------------------------------------
# Canvas / palette
# ---------------------------------------------------------------------------

DEFAULT_WIDTH = 1600
DEFAULT_HEIGHT = 900

# Okabe-Ito qualitative palette (colourblind-safe).
PALETTE: Dict[str, str] = {
    "blue": "#0072B2",
    "orange": "#E69F00",
    "green": "#009E73",
    "red": "#D55E00",
    "purple": "#CC79A7",
    "sky": "#56B4E9",
    "yellow": "#F0E442",
    "vermilion": "#D55E00",
    "gray": "#999999",
    "dark": "#333333",
    "ink": "#1A1A1A",
    "white": "#FFFFFF",
    "bg": "#FFFFFF",
}

# Colourblind-safe cycle used to assign distinct colours to entity types and
# data series in deterministic order.
COLOR_CYCLE = ["#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7",
               "#56B4E9", "#1B9E77", "#D95F02", "#7570B3", "#E7298A"]

PANEL_HEADER_COLORS = {
    "problem": "#0072B2",
    "method": "#E69F00",
    "results": "#009E73",
    "conclusion": "#D55E00",
}
PANEL_BG_COLORS = {
    "problem": "#E8F0F8",
    "method": "#FDF6E3",
    "results": "#E9F5EC",
    "conclusion": "#FBEBE9",
}

PANEL_TITLES = {
    "problem": "Problem / Question",
    "method": "Method / Mechanism",
    "results": "Results",
    "conclusion": "Conclusion",
}

# ---------------------------------------------------------------------------
# Primitive model
# ---------------------------------------------------------------------------


@dataclass
class P:
    """A single drawing primitive (shared by SVG / PNG / PDF emitters)."""
    kind: str                             # rect | line | arrow | circle | text | polygon
    layer: str = "background"             # SVG group id
    pid: str = ""                         # stable element id (also SVG id)
    # geometry (x, y = top-left in an upward-y / top-left origin)
    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0
    x2: float = 0.0
    y2: float = 0.0
    cx: float = 0.0
    cy: float = 0.0
    r: float = 0.0
    rx: float = 0.0                       # rounded-rect corner radius
    # style
    fill: str = ""
    stroke: str = ""
    stroke_w: float = 1.0
    dash: Optional[str] = None            # e.g. "6,4"
    # text
    s: str = ""
    size: float = 14.0
    anchor: str = "start"                 # start | middle | end
    bold: bool = False
    italic: bool = False
    family: str = "DejaVu Sans"
    # provenance (carried into data-source attributes and traceability)
    data: Dict[str, Any] = field(default_factory=dict)

    def text_display(self) -> str:
        return self.s


# ---------------------------------------------------------------------------
# Text metrics (deterministic approximation; identical across platforms)
# ---------------------------------------------------------------------------

def _is_cjk(ch: str) -> bool:
    o = ord(ch)
    return (
        0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF or
        0x3000 <= o <= 0x303F or 0xFF00 <= o <= 0xFFEF or
        0xAC00 <= o <= 0xD7AF
    )


def char_width(ch: str, size: float) -> float:
    """Approximate advance width of a single character at `size` pt."""
    if ch in (" ", "\u00a0"):
        return size * 0.30
    if _is_cjk(ch):
        return size * 1.00
    if ch in "il.,:;'|!()[]{}":
        return size * 0.30
    if ch in "mwMW%@#&":
        return size * 0.72
    if ch.isupper():
        return size * 0.64
    return size * 0.52


def text_width(s: str, size: float) -> float:
    return sum(char_width(c, size) for c in s)


def wrap_text(s: str, size: float, max_width: float) -> List[str]:
    """Greedy word-wrap (plus hard-break on lone long tokens)."""
    if not s:
        return [""]
    lines: List[str] = []
    for raw in s.split("\n"):
        words = raw.split(" ")
        cur = ""
        for w in words:
            cand = w if not cur else cur + " " + w
            if text_width(cand, size) <= max_width or not cur:
                cur = cand
            else:
                lines.append(cur)
                # hard-break a single over-long token character-wise
                while text_width(cur, size) > max_width:
                    lines.append(cur)
                    cur = ""
                cur = w
        if cur:
            lines.append(cur)
    # guard against pathological long single tokens
    out: List[str] = []
    for ln in lines:
        while text_width(ln, size) > max_width and len(ln) > 1:
            cut = len(ln) - 1
            while cut > 0 and text_width(ln[:cut], size) > max_width:
                cut -= 1
            out.append(ln[:cut])
            ln = ln[cut:]
        out.append(ln)
    return out


# ---------------------------------------------------------------------------
# Normalisation (shared by validation, so a value and its source are compared
# in the *same* coordinate system)
# ---------------------------------------------------------------------------

def normalize(s: Any) -> str:
    if s is None:
        return ""
    s = str(s)
    s = unicodedata.normalize("NFKC", s)
    # collapse all whitespace to single spaces
    return " ".join(s.split()).lower()


def extract_numbers(s: str) -> List[str]:
    """Return the numeric tokens (optionally followed by a unit/percent) in a
    string, in a normalisable form. Used to check that a rendered numeric value
    can be traced back to the source text."""
    import re
    out: List[str] = []
    s = unicodedata.normalize("NFKC", s)
    for m in re.finditer(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\s*(?:%|nm|nM|μM|µM|mM|uM|M|g|mg|kg|mL|L|s|ms|min|h|hr|Hz|keV|eV|kDa|Da|x|fold|°C|℃|cm|mm|μm|µm|nL|μL|µL|uL|ng|μg|µg|ug|pg|fM|pM)?", s):
        token = normalize(m.group(0))
        if token:
            out.append(token)
    return out


# ---------------------------------------------------------------------------
# JSON helpers (UTF-8, deterministic, newline="\n" so Windows == Linux output)
# ---------------------------------------------------------------------------

def load_json(path) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def dump_json(obj: Any, path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def as_posix(p) -> str:
    return str(Path(p).as_posix())


def combine_val_unit(value: Any, unit: Any) -> str:
    """Combine a numeric value and its unit without duplicating the suffix.

    Guards against specs that redundantly put the unit in both `value` and
    `unit` (e.g. value="68%", unit="%" -> "68%" not "68%%").
    """
    v = (str(value).strip() if value is not None else "")
    u = (str(unit).strip() if unit is not None else "")
    if not v:
        return u
    if not u:
        return v
    if v.endswith(u):
        return v
    return v + u
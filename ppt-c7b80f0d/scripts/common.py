# -*- coding: utf-8 -*-
"""common.py -- shared utilities for the paper->PPT skill.

Everything here is standard-library only and deterministic. No model calls, no network.
The single responsibility is to provide the "facts + locations" backbone that every
downstream stage (plan, build, verify, contract) reads from.

Key invariance the whole skill relies on:
    * a number is a fact only if it can be read back, with a location, from the paper text;
    * a figure/table reference is a fact only if a matching caption exists in the paper.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata

# ---------------------------------------------------------------------------
# number & measurement extraction
# ---------------------------------------------------------------------------

_NUM_RE = re.compile(
    r"(?<![\w.])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d+)"
)

# unit tokens allowed to follow a number; matched case-insensitively, spaces stripped
_UNIT_TOKEN_RE = re.compile(
    r"[A-Za-z%°µ/×/\u03bc\u00d7]+(?:/[A-Za-z]+)?"
)

# units we consider significant for measurement pair checking. Deliberately an allowlist:
# if we accepted any alpha token, prose like "Figure 1 lists ..." would be misread as the
# measurement "1 lists" and the verifier would drown in false positives. Domain-count
# words stay as standalone numbers (still covered by the number-membership check).
_KNOWN_UNITS = {
    "%", "x", "fold",
    "ms", "s", "sec", "min", "minutes", "h", "hr", "hrs", "day", "days", "year", "years",
    "db", "dbm", "hz", "khz", "mhz", "ghz",
    "gb", "mb", "kb", "tb", "g", "kg", "mg", "ug", "ng", "ml", "l", "ul",
    "m", "km", "cm", "mm", "nm", "um", "m/s", "m/s^2",
    "k", "c", "f", "mol", "mmol", "pm", "v", "w", "a", "bit", "bits", "flops",
}


def _norm_number(s: str) -> str:
    """Normalize a numeric literal: strip thousands commas, collapse whitespace."""
    return s.replace(",", "").replace(" ", "").strip()


def extract_numbers(text: str) -> list[dict]:
    """Return every numeric literal with its char span and (normalized) value.

    Does NOT return unit; use extract_measurements for number+unit pairs.
    """
    out = []
    for m in _NUM_RE.finditer(text):
        raw = m.group(1)
        out.append({
            "raw": raw,
            "norm": _norm_number(raw),
            "start": m.start(),
            "end": m.end(),
        })
    return out


def extract_measurements(text: str) -> list[dict]:
    """Return number+unit pairs in (raw_value, canonical_unit) form.

    A pair is formed when a unit token of up to 12 chars follows a number, optionally
    separated by a single space. Unit canonicalization is case-insensitive + space
    stripped, plus a tiny synonym map (µ->u) so that "µm" and "um" compare equal.
    """
    out = []
    for m in _NUM_RE.finditer(text):
        raw = m.group(1)
        rest = text[m.end():m.end() + 14]
        um = re.match(r"\s{0,1}([A-Za-z%°µ/\u03bc\u00d7][A-Za-z%°µ/\u03bc\u00d7/%]*)", rest)
        if not um:
            continue
        unit = canonical_unit(um.group(1))
        if unit is None:
            continue
        out.append({
            "raw": raw,
            "norm": _norm_number(raw),
            "unit": unit,
            "start": m.start(),
            "end": m.end() + len(um.group(0)),
            "display": raw + um.group(1),
        })
    return out


def canonical_unit(unit: str) -> str | None:
    u = unicodedata.normalize("NFKC", unit.strip())
    # remove spaces and a leading '.' like "m.s"
    u = u.replace(" ", "").replace("\u00a0", "")
    u = u.replace("\u00b5", "u").replace("\u03bc", "u")  # µ -> u
    # multiplication sign -> "x", "✕"/"×" etc.
    u = u.replace("\u00d7", "x").replace("\u2715", "x")
    low = u.lower()
    # collapse common derived units so "m²/s²"/"m2/s2"/"m/s2" compare equal
    low = (low.replace("m²/s²", "m/s^2").replace("m2/s2", "m/s^2")
              .replace("m/s2", "m/s^2").replace("m/s²", "m/s^2"))
    if not low:
        return None
    if not re.match(r"^[a-z%x/^°]+$", low):
        return None
    if len(low) > 14:
        return None
    if low not in _KNOWN_UNITS:
        return None
    return low


def numbers_set(text: str) -> set[str]:
    return {n["norm"] for n in extract_numbers(text)}


def measurements_set(text: str) -> set[tuple[str, str]]:
    return {(mm["norm"], mm["unit"]) for mm in extract_measurements(text)}


def display_width(s: str) -> int:
    """Display width: CJK chars count 2, others 1. Used for slide overflow budgeting."""
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in s)


# ---------------------------------------------------------------------------
# figure / table reference detection
# ---------------------------------------------------------------------------

_CAPTION_RE = re.compile(
    r"^\s*(Figure|Fig\.?|Table|图|表)\s*(\d+)\s*[:.．:：]\s*(.+)$", re.IGNORECASE
)

_INLINE_REF_RE = re.compile(
    r"(?:Figure|Fig\.?|Table|图|表)\s*(\d+)", re.IGNORECASE
)


def parse_caption_line(line: str):
    m = _CAPTION_RE.match(line)
    if not m:
        return None
    word = m.group(1).lower()
    kind = "table" if word.startswith("table") or word == "表" else "figure"
    number = int(m.group(2))
    caption = m.group(3).strip()
    return kind, number, caption


def inline_refs(text: str) -> list[dict]:
    out = []
    for m in _INLINE_REF_RE.finditer(text):
        out.append({"ref": m.group(0), "number": int(m.group(1)), "start": m.start()})
    return out


# ---------------------------------------------------------------------------
# JSON / file helpers
# ---------------------------------------------------------------------------

def read_json(path: str, default=None):
    if not os.path.isfile(path):
        return default
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path: str, obj, indent: int = 2) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=indent)
        fh.write("\n")


def find_upwards(start_dir: str, marker_name: str, max_up: int = 6) -> str | None:
    """Locate a directory that contains `marker_name`, walking up from start_dir."""
    cur = os.path.abspath(start_dir)
    for _ in range(max_up):
        if os.path.isfile(os.path.join(cur, marker_name)):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return None


def resolve_scripts() -> str:
    """Layout-agnostic discovery of the scripts/ directory (see reproduce.py).

    The same package can live in three layouts:
      1. dev tree / skill package:  src/reproduce.py  and  scripts/  side by side
      2. ARM bundle:                outputs/scripts/  (and results/scripts/)
      3. installed skill:           /skills/<name>/scripts/
    """
    here = os.path.dirname(os.path.abspath(__file__))
    cands = []
    env = os.environ.get("SKILL_SCRIPTS")
    if env:
        cands.append(env)
    # here is scripts/ itself in layouts 1-3
    parent = os.path.dirname(here)
    gparent = os.path.dirname(parent)
    cands += [
        here,
        os.path.join(parent, "scripts"),
        os.path.join(gparent, "scripts"),
        os.path.join(gparent, "outputs", "scripts"),
        os.path.join(gparent, "results", "scripts"),
        os.path.join(parent, "outputs", "scripts"),
        os.path.join(parent, "results", "scripts"),
        os.path.join(gparent, "skills", "scripts"),
    ]
    sk = os.path.join(gparent, "skills")
    if os.path.isdir(sk):
        for name in sorted(os.listdir(sk)):
            cands.append(os.path.join(sk, name, "scripts"))
    for c in cands:
        if c and os.path.isfile(os.path.join(c, "common.py")):
            return c
    return here  # last resort: this module's own directory


def make_refdir(scripts_dir: str) -> str:
    """references/ sits beside scripts/ in the skill package."""
    parent = os.path.dirname(scripts_dir)
    for cand in (os.path.join(parent, "references"), os.path.join(parent, "outputs", "references"),
                 os.path.join(parent, "results", "references")):
        if os.path.isdir(cand):
            return cand
    return os.path.join(parent, "references")
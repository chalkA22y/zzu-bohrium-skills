#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic renderer + validator for biological mechanism / pathway diagrams.

This module is the "certainty backbone" of the pathway-drawing skill.  It does
NOT understand free text: the LLM extracts entities/relations into a structured
`spec.json` (see examples/erk-pathway/spec.json), and this module turns that spec
into, deterministically and repeatably:

    mechanism.svg   — layered, hand-written, text-editable SVG (the editable source)
    mechanism.png   — rasterised preview (matplotlib)
    mechanism.pdf   — vector export (matplotlib)
    entities.tsv    — entity list: type, compartment, source quote refs
    relations.tsv   — relation list: type, direction, source quote refs
    legend.tsv      — the exact colour/arrow encoding actually used
    validation.json — honest traceability + consistency checks (errors/warnings)

It then cross-checks every entity label and every number that appears in the
figure against the source material, so "a name/number that is not in the
material" shows up as an explicit warning instead of silently shipping.

Usage:
    python pathway.py --spec spec.json [--material material.txt] --out OUTDIR \
                      [--case-id ID]

Standard library + matplotlib (for PNG/PDF).  If matplotlib is unavailable the
SVG/TSV/validation artifacts are still produced and the PNG/PDF step is reported
as skipped with a clear message (never a silent success).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

# --------------------------------------------------------------------------- #
# Static style tables (single source of truth for BOTH the SVG/PDF rendering  #
# and the generated legend, so the legend can never disagree with the figure). #
# --------------------------------------------------------------------------- #

ENTITY_STYLES = {
    # shape: how the node is drawn; color/stroke: fill and outline.
    "ligand":               {"shape": "ellipse",    "color": "#A5D6A7", "stroke": "#2E7D32"},
    "receptor":             {"shape": "rect",       "color": "#80CBC4", "stroke": "#00695C", "transmembrane": True},
    "protein":              {"shape": "roundrect",  "color": "#BBDEFB", "stroke": "#1565C0"},
    "kinase":               {"shape": "roundrect",  "color": "#90CAF9", "stroke": "#0D47A1"},
    "phosphatase":          {"shape": "roundrect",  "color": "#E1BEE7", "stroke": "#6A1B9A"},
    "gtpase":               {"shape": "ellipse",    "color": "#FFE0B2", "stroke": "#E65100"},
    "transcription_factor": {"shape": "hexagon",    "color": "#D1C4E9", "stroke": "#4527A0"},
    "complex":              {"shape": "roundrect",  "color": "#ECEFF1", "stroke": "#455A64", "double": True},
    "gene":                 {"shape": "rect",       "color": "#FFCDD2", "stroke": "#B71C1C", "italic": True},
    "small_molecule":       {"shape": "circle",     "color": "#FFF9C4", "stroke": "#F57F17"},
    "cell":                 {"shape": "container",  "color": "#FFFFFF", "stroke": "#607D8B"},
    "process":              {"shape": "roundrect",  "color": "#F5F5F5", "stroke": "#607D8B", "dashed": True},
    "unknown":              {"shape": "roundrect",  "color": "#EEEEEE", "stroke": "#9E9E9E", "dashed": True},
}

# arrow: '->' arrowhead at target; '-|' T-bar (inhibition); '--' plain line;
#        '-o' open-circle (binding); '?->' dotted + arrowhead (unknown/unconfirmed).
RELATION_STYLES = {
    "activation":   {"arrow": "->",  "color": "#2E7D32", "dash": None,   "meaning": "activates / stimulates"},
    "inhibition":   {"arrow": "-|",  "color": "#C62828", "dash": None,   "meaning": "inhibits / represses"},
    "binding":      {"arrow": "--",  "color": "#546E7A", "dash": None,   "meaning": "binds / physically interacts"},
    "modification": {"arrow": "->",  "color": "#EF6C00", "dash": "5,3",  "meaning": "post-translational modification (P/Ub/Ac …)"},
    "transport":    {"arrow": "->",  "color": "#6A1B9A", "dash": "2,3",  "meaning": "transport / translocation"},
    "unknown":      {"arrow": "?->", "color": "#9E9E9E", "dash": "1,3",  "meaning": "unconfirmed / unknown relationship"},
}

# Keywords used only to infer a compartment kind when the spec does not say.
_KIND_HINTS = {
    "membrane":      {"membrane", "plasma"},
    "nucleus":       {"nucleus", "nuclear"},
    "extracellular": {"extracellular", "extracell", "outside", "lumen"},
}

ALLOWED_ENTITY_TYPES = set(ENTITY_STYLES.keys())
ALLOWED_RELATION_TYPES = set(RELATION_STYLES.keys())

CANVAS_W = 1100
NODE_H = 40
NODE_MIN_W = 74
NODE_PAD_X = 18
CHAR_W = 7.4

_RE_TOKEN = re.compile(r"[A-Za-z0-9.\-]+")


def _tokens(text: str):
    return {t.strip(".,;:!?()[]{}'\"") for t in _RE_TOKEN.findall(text.lower())
            if t.strip(".,;:!?()[]{}'\"")}


_NUM_WORDS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
    "eleven": "11", "twelve": "12", "twenty": "20", "thirty": "30",
    "forty": "40", "fifty": "50", "sixty": "60", "hundred": "100",
}


def _norm_nums(text: str) -> str:
    """Fold spelled-out number words to digits so 'two-fold' == '2-fold' (the
    number check compares digits, not notation)."""
    out = text.lower()
    for w, d in _NUM_WORDS.items():
        out = re.sub(r"\b" + w + r"\b", d, out)
    return out


def has_cjk(text: str) -> bool:
    if not text:
        return False
    return any("\u4e00" <= c <= "\u9fff" for c in text)


def _hex_rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))

def shape_radius(style: dict, ux: float, uy: float, hw: float, hh: float) -> float:
    """Distance from node centre to its boundary along unit vector (ux, uy)."""
    shape = style.get("shape", "roundrect")
    ax, ay = abs(ux), abs(uy)
    if shape in ("ellipse", "circle"):
        a, b = hw, hh
        denom = math.sqrt((ax / a) ** 2 + (ay / b) ** 2) if (ax or ay) else 1.0
        return 1.0 / denom if denom else hw
    # rectangle / roundrect / hexagon / container: axis-aligned box
    tx = hw / ax if ax > 1e-9 else float("inf")
    ty = hh / ay if ay > 1e-9 else float("inf")
    return min(tx, ty)


def clip_edge(cx1, cy1, cx2, cy2, st1, hw1, hh1, st2, hw2, hh2, gap=6.0):
    """Return (start, end) of an edge clipped just outside node boundaries."""
    dx, dy = cx2 - cx1, cy2 - cy1
    dist = math.hypot(dx, dy)
    if dist < 1e-6:
        # degenerate (coincident nodes / self-loop): nudge so rendering never
        # produces a zero-length patch (which crashes some arrow drawers).
        dx, dy = 1e-3, 0.0
        dist = 1e-3
    ux, uy = dx / dist, dy / dist
    r1 = shape_radius(st1, ux, uy, hw1, hh1) + gap
    r2 = shape_radius(st2, -ux, -uy, hw2, hh2) + gap
    return (cx1 + ux * r1, cy1 + uy * r1, cx2 - ux * r2, cy2 - uy * r2)


# --------------------------------------------------------------------------- #
# Spec loading / normalisation                                                 #
# --------------------------------------------------------------------------- #

def _as_list(v):
    return v if isinstance(v, list) else []


def load_spec(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def normalize(text: str) -> str:
    if text is None:
        return ""
    return re.sub(r"\s+", " ", text).strip().lower()


def normalize_material(text: str) -> str:
    # Collapse whitespace/newlines; keep case (we also build a lowered copy).
    return re.sub(r"\s+", " ", text).strip()


# --------------------------------------------------------------------------- #
# Layout                                                                       #
# --------------------------------------------------------------------------- #

class Compartment:
    def __init__(self, raw: dict, idx: int):
        self.id = raw.get("id", f"c{idx}")
        self.label = raw.get("label", self.id)
        self.kind = raw.get("kind") or _infer_kind(self.id, self.label)
        self.row = raw.get("row")
        self.note = raw.get("note", "")


def _infer_kind(id_: str, label: str) -> str:
    blob = (str(id_) + " " + str(label)).lower()
    for kind, words in _KIND_HINTS.items():
        if any(w in blob for w in words):
            return kind
    return "band"


def _kind_to_row(kind: str) -> int:
    order = {"extracellular": 0, "membrane": 1, "band": 2, "nucleus": 3}
    return order.get(kind, 2)


def _band_height(kind: str) -> float:
    if kind == "membrane":
        return 62.0
    if kind == "extracellular":
        return 88.0
    if kind == "nucleus":
        return 210.0
    return 250.0


class Node:
    def __init__(self, raw: dict, comp_map: dict):
        self.id = raw.get("id")
        self.label = str(raw.get("label", self.id))
        self.type = raw.get("type", "unknown")
        self.full_name = raw.get("full_name", "")
        self.compartment = raw.get("compartment")
        comp = comp_map.get(self.compartment)
        self.kind = comp.kind if comp else "band"
        self.sources = _as_list(raw.get("sources"))
        self.style = ENTITY_STYLES.get(self.type, ENTITY_STYLES["unknown"])
        # sizing
        w = max(NODE_MIN_W, len(self.label) * CHAR_W + NODE_PAD_X + 6)
        if self.full_name:
            w = max(w, len(self.full_name) * (CHAR_W * 0.72) + NODE_PAD_X)
        self.hw = w / 2
        self.hh = NODE_H / 2
        self.cx = 0.0
        self.cy = 0.0
        self.band_top = 0.0
        self.band_bottom = 0.0


class Relation:
    def __init__(self, raw: dict, entity_ids: set):
        self.id = raw.get("id", "")
        self.frm = raw.get("from")
        self.to = raw.get("to")
        self.type = raw.get("type", "unknown")
        self.label = raw.get("label", "")
        self.feedback = bool(raw.get("feedback", False))
        self.sources = _as_list(raw.get("sources"))
        self.note = raw.get("note", "")
        self.style = RELATION_STYLES.get(self.type, RELATION_STYLES["unknown"])


def topological_rank(nodes: list[Node], rels: list[Relation]) -> dict:
    """Longest-path rank from upstream sources, ignoring feedback edges.

    Returns {node_id: rank}.  Non-feedback cycles are broken greedily and the
    cycle is reported separately by validate()."""
    adj = {n.id: [] for n in nodes}
    indeg = {n.id: 0 for n in nodes}
    for r in rels:
        if r.feedback or r.frm not in adj or r.to not in adj:
            continue
        adj[r.frm].append(r.to)
        indeg[r.to] += 1
    rank = {n.id: 0 for n in nodes}
    # process in topological order using a queue (Kahn); leftover nodes (on a
    # cycle) are assigned a best-effort rank so the layout never crashes.
    from collections import deque
    q = deque([nid for nid, d in indeg.items() if d == 0])
    remaining = set(adj.keys())
    while q:
        u = q.popleft()
        if u not in remaining:
            continue
        remaining.discard(u)
        for v in adj[u]:
            rank[v] = max(rank[v], rank[u] + 1)
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    # leftover = nodes stuck in a non-feedback cycle
    if remaining:
        base = max(rank.values(), default=0) + 1
        for nid in remaining:
            rank[nid] = base
    return rank


def build_scene(spec: dict):
    comps_raw = spec.get("compartments") or []
    comps = [Compartment(c, i) for i, c in enumerate(comps_raw)]
    if not comps:
        # no compartments declared: give every node one default band so the
        # layout still works (robustness, not the normal path)
        comps = [Compartment({"id": "__default", "label": "", "kind": "band"}, 0)]
    for i, c in enumerate(comps):
        if c.row is None:
            c.row = _kind_to_row(c.kind) + i * 0.001
    comps.sort(key=lambda c: c.row)

    comp_map = {c.id: c for c in comps}
    default_comp = comps[0]
    nodes = [Node(e, comp_map) for e in (spec.get("entities") or [])]
    # normalise: every node must land in a real band
    for n in nodes:
        if n.compartment not in comp_map:
            n.compartment = default_comp.id
            n.kind = default_comp.kind
    node_map = {n.id: n for n in nodes}
    rels = [Relation(r, set(node_map.keys())) for r in (spec.get("relations") or [])]

    rank = topological_rank(nodes, rels)

    # Assign band geometry (top -> bottom).
    bands = []
    y = 40.0  # top title margin
    for c in comps:
        h = _band_height(c.kind)
        bands.append((y, y + h, c))
        y += h

    # group nodes by compartment id
    nodes_by_comp = {}
    for n in nodes:
        nodes_by_comp.setdefault(n.compartment, []).append(n)

    for (top, bottom, c) in bands:
        members = nodes_by_comp.get(c.id, [])
        members.sort(key=lambda n: (rank.get(n.id, 0), n.id))
        n_m = len(members)
        band_mid = (top + bottom) / 2.0
        for n in members:
            n.band_top, n.band_bottom = top, bottom
        if n_m == 0:
            continue
        total_w = sum(2 * m.hw for m in members)
        gap = 34.0
        span = total_w + gap * (n_m - 1)
        x0 = CANVAS_W / 2 - span / 2
        x = x0
        for m in members:
            m.cx = x + m.hw
            m.cy = band_mid
            x += 2 * m.hw + gap
    return Scene(spec, comps, comp_map, nodes, node_map, rels, rank, bands)


class Scene:
    def __init__(self, spec, comps, comp_map, nodes, node_map, rels, rank, bands):
        self.spec = spec
        self.comps = comps
        self.comp_map = comp_map
        self.nodes = nodes
        self.node_map = node_map
        self.rels = rels
        self.rank = rank
        self.bands = bands
        self.title = spec.get("title", "") or "Biological pathway"
        self.height = bands[-1][1] + 40.0 if bands else 200.0


# --------------------------------------------------------------------------- #
# Validation / traceability                                                    #
# --------------------------------------------------------------------------- #

def validate(spec: dict, material: str) -> dict:
    errors, warnings = [], []
    checks = []

    # 1. schema-critical fields
    if not isinstance(spec.get("entities"), list) or not spec.get("entities"):
        errors.append("spec has no (or empty) 'entities' list")
    if not isinstance(spec.get("relations"), list):
        errors.append("spec 'relations' must be a list")

    ent_ids, ent_labels = set(), {}
    for e in spec.get("entities") or []:
        eid = e.get("id")
        if not eid:
            errors.append("entity missing 'id'")
            continue
        if eid in ent_ids:
            errors.append(f"duplicate entity id: {eid}")
        ent_ids.add(eid)
        ent_labels[eid] = str(e.get("label", eid))
        t = e.get("type", "unknown")
        if t not in ALLOWED_ENTITY_TYPES:
            warnings.append(f"entity {eid!r} has unknown type {t!r}; drawn as 'unknown'")
    checks.append({"check": "entity_ids_defined", "ok": len(ent_ids) > 0})

    # 2. relations reference existing entities; type valid; direction sane
    rel_rows = []
    for r in spec.get("relations") or []:
        rt = r.get("type", "unknown")
        if rt not in ALLOWED_RELATION_TYPES:
            warnings.append(f"relation {r.get('id') or r.get('from','?')+'->'+r.get('to','?')} has unknown type {rt!r}")
        if r.get("from") not in ent_ids:
            errors.append(f"relation {r.get('id')!r} 'from'={r.get('from')!r} is not a defined entity")
        if r.get("to") not in ent_ids:
            errors.append(f"relation {r.get('id')!r} 'to'={r.get('to')!r} is not a defined entity")
        if r.get("from") == r.get("to") and r.get("from") is not None:
            warnings.append(f"self-loop on {r.get('from')!r} (drawn as reported; verify it is intended)")
        rel_rows.append(r)

    # 3. cycle detection on non-feedback edges
    adj = {e: [] for e in ent_ids}
    for r in rel_rows:
        if not r.get("feedback") and r.get("from") in adj and r.get("to") in adj:
            adj[r["from"]].append(r["to"])
    cycle = _detect_cycle(adj)
    if cycle:
        warnings.append("non-feedback directed cycle detected: %s -> ... (drawn; mark intended loops as feedback)" %
                        " -> ".join(cycle[:5]))

    # 4. number traceability: any digit-bearing token visible in the figure must
    #    appear in the material (heuristic to catch fabricated concentrations /
    #    time points / fold changes; gene names like GRB2/ELK-1 survive because the
    #    whole token is matched against the material; spelled-out numbers are
    #    folded to digits so "two-fold" == "2-fold").
    mtok = _tokens(_norm_nums(material))
    graph_text = [str(spec.get("title", ""))]
    for e in spec.get("entities") or []:
        graph_text += [str(e.get("label", "")), str(e.get("full_name", ""))]
    for r in rel_rows:
        graph_text += [str(r.get("label", "")), str(r.get("note", ""))]
    for n in (spec.get("notes") or []):
        graph_text.append(str(n))
    fabricated_nums = []
    for txt in graph_text:
        for tok in _RE_TOKEN.findall(_norm_nums(txt)):
            tok = tok.strip(".,;:!?()[]{}'\"")
            if tok and any(ch.isdigit() for ch in tok) and tok not in mtok:
                fabricated_nums.append((tok, txt))
    checks.append({"check": "no_fabricated_numbers", "ok": not fabricated_nums})
    if fabricated_nums:
        warnings.append("digit-bearing tokens not found in source material (remove or add source): %s" %
                        ", ".join(sorted({f"'{d}'" for d, _ in fabricated_nums})))

    # 5. label traceability vs material
    mlow = normalize_material(material).lower()
    untraced = []
    for e in spec.get("entities") or []:
        lbl = str(e.get("label", ""))
        core = _core_symbol(lbl)
        if not _text_present(mlow, lbl) and not _text_present(mlow, core):
            untraced.append(lbl)
    checks.append({"check": "entity_labels_in_material", "ok": not untraced,
                   "missing": untraced})
    if untraced:
        warnings.append("entity label(s) not found verbatim in material: %s" % ", ".join(untraced))

    # 6. source quotes traceable
    srclist = _as_list(spec.get("sources"))
    unexplained = []
    for s in srclist:
        if s.get("text") and not _text_present(mlow, str(s["text"])):
            unexplained.append(s.get("id", s.get("text", "")[:40]))
    checks.append({"check": "source_quotes_in_material", "ok": not unexplained,
                   "missing": unexplained})
    if unexplained:
        warnings.append("source quote(s) not found in material: %s" % ", ".join(unexplained))

    # 7. legend completeness: every relation type actually used is drawable
    used = {r.get("type", "unknown") for r in rel_rows}
    missing_legend = used - ALLOWED_RELATION_TYPES
    checks.append({"check": "legend_covers_used_relation_types", "ok": not missing_legend})

    report = {
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
        "entity_count": len(ent_ids),
        "relation_count": len(rel_rows),
        "relation_types_used": sorted(used),
        "compartments": [c.get("label", c.get("id", "?")) for c in (spec.get("compartments") or [])],
    }
    return report


def _core_symbol(label: str) -> str:
    # "Grb2:SOS" -> "Grb2"; "(p)ERK" -> "ERK"; keep as one token for matching
    s = re.sub(r"[\(\)\[\]\{\}]", "", label)
    s = s.split(":")[0].split("/")[0].split("-")[0].strip() if s else s
    return s


def _text_present(haystack_low: str, needle: str) -> bool:
    n = normalize(needle)
    if not n:
        return True
    return n in haystack_low


def _detect_cycle(adj: dict):
    color = {k: 0 for k in adj}
    stack = []

    def dfs(u):
        color[u] = 1
        stack.append(u)
        for v in adj.get(u, []):
            if color.get(v) == 1:
                return stack[stack.index(v):] + [v]
            if v in color and color[v] == 0:
                res = dfs(v)
                if res:
                    return res
        stack.pop()
        color[u] = 2
        return None

    for u in adj:
        if color.get(u) == 0:
            res = dfs(u)
            if res:
                return res
    return None


# --------------------------------------------------------------------------- #
# SVG renderer (the editable source)                                           #
# --------------------------------------------------------------------------- #

def _esc(t: str) -> str:
    return (str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def render_svg(scene: Scene, spec: dict) -> str:
    W, H = CANVAS_W, scene.height
    parts = []
    parts.append('<?xml version="1.0" encoding="UTF-8"?>')
    parts.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H:.0f}" '
                 f'viewBox="0 0 {W} {H:.0f}">')
    parts.append('  <!-- Generated by the biological-mechanism pathway skill. '
                 'Every <g> is a named layer; edit text in <g id="node-labels"> or '
                 '<g id="edge-labels"> directly and re-export. -->')

    # --- title ---
    parts.append(f'  <g id="title">')
    parts.append(f'    <text x="{W/2:.0f}" y="26" text-anchor="middle" '
                 f'font-family="Arial, Helvetica, sans-serif" font-size="20" '
                 f'font-weight="bold" fill="#111">{_esc(scene.title)}</text>')
    parts.append(f'  </g>')

    # --- compartments ---
    band_bounds = {}  # node.id -> (top, bottom) for membrane drawing
    parts.append('  <g id="compartments">')
    for (top, bottom, c) in scene.bands:
        if c.kind == "membrane":
            y = (top + bottom) / 2
            parts.append(f'    <line x1="40" y1="{y:.0f}" x2="{W-40}" y2="{y:.0f}" '
                         f'stroke="#37474F" stroke-width="3"/>')
            parts.append(f'    <line x1="40" y1="{y+7:.0f}" x2="{W-40}" y2="{y+7:.0f}" '
                         f'stroke="#90A4AE" stroke-width="1.5" stroke-dasharray="2,3"/>')
        elif c.kind == "nucleus":
            parts.append(f'    <rect x="140" y="{top:.0f}" width="{W-280}" height="{bottom-top:.0f}" '
                         f'rx="90" ry="90" fill="none" stroke="#5C6BC0" stroke-width="2" stroke-dasharray="8,4"/>')
        else:
            fill = "#F7FBFF" if c.kind == "extracellular" else "#FAFAFA"
            parts.append(f'    <rect x="30" y="{top:.0f}" width="{W-60}" height="{bottom-top:.0f}" '
                         f'fill="{fill}" stroke="#CFD8DC" stroke-width="1"/>')
        # compartment label on left
        parts.append(f'    <text x="46" y="{top+18:.0f}" font-family="Arial, Helvetica, sans-serif" '
                     f'font-size="13" fill="#546E7A" font-style="italic">{_esc(c.label)}</text>')
    parts.append('  </g>')

    # --- edges (forward) ---
    parts.append('  <g id="edges">')
    # --- edges (feedback) ---
    fb_parts = []
    for r in scene.rels:
        a = scene.node_map.get(r.frm)
        b = scene.node_map.get(r.to)
        if not a or not b:
            continue
        geoms = _edge_geometry(scene, r, a, b)
        for g in geoms:
            if r.feedback:
                fb_parts.append(_svg_segment(g, r))
            else:
                parts.append(_svg_segment(g, r))
    parts.append('  </g>')
    parts.append('  <g id="feedback-edges">')
    parts.extend(fb_parts)
    parts.append('  </g>')

    # --- nodes ---
    parts.append('  <g id="nodes">')
    for n in scene.nodes:
        parts.append(_svg_node(n))
    parts.append('  </g>')

    # --- node labels ---
    parts.append('  <g id="node-labels">')
    for n in scene.nodes:
        it = ' font-style="italic"' if n.style.get("italic") else ""
        name = n.label if not n.full_name else n.label
        parts.append(f'    <text x="{n.cx:.1f}" y="{n.cy:.1f}" text-anchor="middle" '
                     f'dominant-baseline="central" font-family="Arial, Helvetica, sans-serif" '
                     f'font-size="12.5" font-weight="bold" fill="#111"{it}>{_esc(name)}</text>')
        if n.full_name:
            parts.append(f'    <text x="{n.cx:.1f}" y="{n.cy+n.hh-7:.1f}" text-anchor="middle" '
                         f'font-family="Arial, Helvetica, sans-serif" font-size="8.5" '
                         f'fill="#455A64">{_esc(n.full_name)}</text>')
    parts.append('  </g>')

    # --- edge labels ---
    parts.append('  <g id="edge-labels">')
    for r in scene.rels:
        a = scene.node_map.get(r.frm)
        b = scene.node_map.get(r.to)
        if not a or not b:
            continue
        if r.label:
            lx, ly = _edge_label_pos(scene, r, a, b)
            parts.append(f'    <text x="{lx:.1f}" y="{ly:.1f}" text-anchor="middle" '
                         f'font-family="Arial, Helvetica, sans-serif" font-size="10" '
                         f'fill="#37474F">{_esc(r.label)}</text>')
    parts.append('  </g>')

    # --- legend ---
    parts.append('  <g id="legend">')
    used = sorted({r.type for r in scene.rels})
    lx, ly = W - 250, 44
    parts.append(f'    <rect x="{lx-12}" y="{ly-16}" width="248" height="{len(used)*20+26}" '
                 f'fill="#FFFFFF" stroke="#B0BEC5" stroke-width="1"/>')
    parts.append(f'    <text x="{lx}" y="{ly+2}" font-family="Arial, Helvetica, sans-serif" '
                 f'font-size="12" font-weight="bold" fill="#111">Legend</text>')
    for i, t in enumerate(used):
        yy = ly + 22 + i * 20
        st = RELATION_STYLES.get(t, RELATION_STYLES["unknown"])
        parts.append(_svg_legend_swatch(lx, yy, st))
        parts.append(f'    <text x="{lx+34}" y="{yy+4}" font-family="Arial, Helvetica, sans-serif" '
                     f'font-size="11" fill="#333">{_esc(t)}: {_esc(st["meaning"])}</text>')
    parts.append('  </g>')

    # --- entity type swatches (secondary legend for shape/colour) ---
    parts.append('  <g id="entity-type-legend">')
    etypes = sorted({n.type for n in scene.nodes})
    ex, ey = 30, scene.height - 22
    parts.append(f'    <text x="{ex}" y="{ey}" font-family="Arial, Helvetica, sans-serif" '
                 f'font-size="11" fill="#546E7A">Entity shape:</text>')
    xx = ex + 90.0
    for t in etypes:
        st = ENTITY_STYLES.get(t, ENTITY_STYLES["unknown"])
        fill, stroke = st["color"], st["stroke"]
        if st["shape"] == "ellipse" or st["shape"] == "circle":
            parts.append(f'    <ellipse cx="{xx+6:.0f}" cy="{ey:.0f}" rx="7" ry="5" fill="{fill}" stroke="{stroke}"/>')
        else:
            parts.append(f'    <rect x="{xx:.0f}" y="{ey-5:.0f}" width="12" height="10" rx="2" fill="{fill}" stroke="{stroke}"/>')
        parts.append(f'    <text x="{xx+16:.0f}" y="{ey+3:.0f}" font-family="Arial, Helvetica, sans-serif" '
                     f'font-size="10" fill="#455A64">{_esc(t)}</text>')
        xx += 16 + len(t) * 6.2 + 14
    parts.append('  </g>')

    parts.append('</svg>')
    return "\n".join(parts)


def _edge_geometry(scene: Scene, r: Relation, a: Node, b: Node):
    """Return list of dicts describing drawable segments (straight or feedback arc)."""
    if not r.feedback:
        sx, sy, ex, ey = clip_edge(a.cx, a.cy, b.cx, b.cy, a.style, a.hw, a.hh, b.style, b.hw, b.hh)
        return [{"kind": "line", "sx": sx, "sy": sy, "ex": ex, "ey": ey}]
    # feedback: quadratic arc bulging far to the left of the whole scene
    control_x = 46.0
    return [{"kind": "bez", "sx": a.cx - a.hw - 4, "sy": a.cy,
             "ex": b.cx - b.hw - 4, "ey": b.cy,
             "cx": control_x, "cy": (a.cy + b.cy) / 2.0}]


def _seg_end_tangent(g: dict):
    """Unit vector of the segment at its END (points into the target node)."""
    ex, ey = g["ex"], g["ey"]
    if g["kind"] == "bez":
        px, py = g["cx"], g["cy"]
    else:
        px, py = g["sx"], g["sy"]
    dx, dy = ex - px, ey - py
    dist = math.hypot(dx, dy) or 1.0
    return dx / dist, dy / dist


def _edge_label_pos(scene, r, a, b):
    if r.feedback:
        # place the feedback label next to the left-hand loop, not in the middle
        return 66.0, (a.cy + b.cy) / 2.0 - 16.0
    mx, my = (a.cx + b.cx) / 2, (a.cy + b.cy) / 2
    dx, dy = b.cx - a.cx, b.cy - a.cy
    dist = math.hypot(dx, dy) or 1
    nx, ny = -dy / dist, dx / dist
    return mx + nx * 14, my + ny * 14


def _svg_segment(g: dict, r: Relation) -> str:
    st = RELATION_STYLES.get(r.type, RELATION_STYLES["unknown"])
    color = st["color"]
    dash = f' stroke-dasharray="{st["dash"]}"' if st["dash"] else ""
    arrow = st["arrow"]
    if g["kind"] == "bez":
        d = f'M {g["sx"]:.1f} {g["sy"]:.1f} Q {g["cx"]:.1f} {g["cy"]:.1f} {g["ex"]:.1f} {g["ey"]:.1f}'
        line = f'    <path d="{d}" fill="none" stroke="{color}" stroke-width="2"{dash}/>'
    else:
        sx, sy, ex, ey = g["sx"], g["sy"], g["ex"], g["ey"]
        line = f'    <line x1="{sx:.1f}" y1="{sy:.1f}" x2="{ex:.1f}" y2="{ey:.1f}" '
        line += f'stroke="{color}" stroke-width="2"{dash}/>'
    tail = _svg_arrowhead(g, arrow, color)
    return line + "\n" + tail


def _svg_arrowhead(g: dict, arrow: str, color: str) -> str:
    ex, ey = g["ex"], g["ey"]
    ux, uy = _seg_end_tangent(g)
    if arrow in ("->", "?->"):
        size = 11.0
        a1 = math.atan2(uy, ux) - 0.45
        a2 = math.atan2(uy, ux) + 0.45
        p1 = (ex - size * math.cos(a1), ey - size * math.sin(a1))
        p2 = (ex - size * math.cos(a2), ey - size * math.sin(a2))
        return (f'    <polygon points="{ex:.1f},{ey:.1f} {p1[0]:.1f},{p1[1]:.1f} '
                f'{p2[0]:.1f},{p2[1]:.1f}" fill="{color}"/>')
    if arrow == "-|":
        n = 10.0
        nx, ny = -uy, ux
        p1 = (ex + nx * n, ey + ny * n)
        p2 = (ex - nx * n, ey - ny * n)
        return (f'    <line x1="{p1[0]:.1f}" y1="{p1[1]:.1f}" x2="{p2[0]:.1f}" y2="{p2[1]:.1f}" '
                f'stroke="{color}" stroke-width="3"/>')
    return ""


def _svg_legend_swatch(lx, yy, st) -> str:
    color = st["color"]
    arrow = st["arrow"]
    dash = f' stroke-dasharray="{st["dash"]}"' if st["dash"] else ""
    out = [f'    <line x1="{lx}" y1="{yy+4}" x2="{lx+28}" y2="{yy+4}" stroke="{color}" stroke-width="2"{dash}/>']
    if arrow in ("->", "?->"):
        out.append(f'    <polygon points="{lx+28},{yy+4} {lx+20},{yy+1} {lx+20},{yy+7}" fill="{color}"/>')
    elif arrow == "-|":
        out.append(f'    <line x1="{lx+28}" y1="{yy+1}" x2="{lx+28}" y2="{yy+7}" stroke="{color}" stroke-width="3"/>')
    return "\n".join(out)


def _svg_node(n: Node) -> str:
    st = n.style
    fill, stroke = st["color"], st["stroke"]
    x, y, w, h = n.cx - n.hw, n.cy - n.hh, 2 * n.hw, 2 * n.hh
    dash = ' stroke-dasharray="6,3"' if st.get("dashed") else ""
    shape = st["shape"]
    if shape == "ellipse" or shape == "circle":
        return (f'    <ellipse cx="{n.cx:.1f}" cy="{n.cy:.1f}" rx="{n.hw:.1f}" ry="{n.hh:.1f}" '
                f'fill="{fill}" stroke="{stroke}" stroke-width="1.8"{dash}/>')
    if shape == "hexagon":
        pts = []
        for k in range(6):
            ang = math.pi / 3 * k - math.pi / 6
            pts.append(f"{n.cx + n.hw * math.cos(ang):.1f},{n.cy + n.hh * math.sin(ang):.1f}")
        s = f'    <polygon points="{" ".join(pts)}" fill="{fill}" stroke="{stroke}" stroke-width="1.8"{dash}/>'
        if st.get("double"):
            pass
        return s
    rx = "14" if shape == "roundrect" else "2"
    dbl = st.get("double")
    out = f'    <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="1.8"{dash}/>'
    if dbl:
        out += (f'\n    <rect x="{x+3:.1f}" y="{y+3:.1f}" width="{w-6:.1f}" height="{h-6:.1f}" '
                f'rx="{rx}" fill="none" stroke="{stroke}" stroke-width="1"/>')
    if shape == "container":
        out = f'    <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="18" fill="none" stroke="{stroke}" stroke-width="2" stroke-dasharray="6,4"/>'
    return out


# --------------------------------------------------------------------------- #
# matplotlib renderer (PNG + PDF)                                              #
# --------------------------------------------------------------------------- #

def _matplotlib_available():
    try:
        import matplotlib  # noqa: F401
        return True
    except Exception:
        return False


def render_raster_pdf(scene: Scene, png_path: Path, pdf_path: Path) -> dict:
    if not _matplotlib_available():
        return {"skipped": True,
                "reason": "matplotlib not installed; SVG/TSV/validation still produced"}
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import (Ellipse, Rectangle, FancyBboxPatch, Polygon,
                                    PathPatch)
    import matplotlib.font_manager as fm

    # pick a CJK-capable font if present (so Chinese labels don't render as tofu)
    try:
        candidates = [f.name for f in fm.fontManager.ttflist
                      if any(s in f.name for s in ("Noto Sans CJK", "WenQuanYi", "SimHei",
                                                   "Microsoft YaHei", "PingFang", "Source Han"))]
        if candidates:
            matplotlib.rcParams["font.family"] = candidates[0]
        else:
            matplotlib.rcParams["font.family"] = "DejaVu Sans"
    except Exception:
        matplotlib.rcParams["font.family"] = "DejaVu Sans"

    W, H = CANVAS_W, scene.height
    dpi = 150
    fig, ax = plt.subplots(figsize=(W / dpi, H / dpi), dpi=dpi)
    ax.set_xlim(0, W)
    ax.set_ylim(0, H)
    ax.invert_yaxis()
    ax.axis("off")

    # compartments
    for (top, bottom, c) in scene.bands:
        if c.kind == "membrane":
            y = (top + bottom) / 2
            ax.plot([40, W - 40], [y, y], color="#37474F", lw=3)
            ax.plot([40, W - 40], [y + 7, y + 7], color="#90A4AE", lw=1.2, ls=(0, (2, 3)))
        elif c.kind == "nucleus":
            ax.add_patch(FancyBboxPatch((140, top), W - 280, bottom - top,
                                        boxstyle="round,pad=0,rounding_size=90",
                                        fc="none", ec="#5C6BC0", lw=2, ls=(0, (8, 4))))
        else:
            fc = "#F7FBFF" if c.kind == "extracellular" else "#FAFAFA"
            ax.add_patch(Rectangle((30, top), W - 60, bottom - top, fc=fc, ec="#CFD8DC", lw=1))
        ax.text(46, top + 18, c.label, fontsize=8.5, color="#546E7A", style="italic",
                ha="left", va="center")

    # edges
    for r in scene.rels:
        a = scene.node_map.get(r.frm)
        b = scene.node_map.get(r.to)
        if not a or not b:
            continue
        color = RELATION_STYLES.get(r.type, RELATION_STYLES["unknown"])["color"]
        st = RELATION_STYLES.get(r.type, RELATION_STYLES["unknown"])
        ls = (0, tuple(int(x) for x in st["dash"].split(","))) if st["dash"] else "-"
        for g in _edge_geometry(scene, r, a, b):
            if g["kind"] == "bez":
                from matplotlib.path import Path as MplPath
                verts = [(g["sx"], g["sy"]), (g["cx"], g["cy"]), (g["ex"], g["ey"])]
                codes = [MplPath.MOVETO, MplPath.CURVE3, MplPath.CURVE3]
                ax.add_patch(PathPatch(MplPath(verts, codes), facecolor="none",
                                         edgecolor=color, lw=2, ls=ls))
                _draw_mpl_arrowhead(ax, g, st["arrow"], color)
            else:
                sx, sy, ex, ey = g["sx"], g["sy"], g["ex"], g["ey"]
                _draw_mpl_line_arrow(ax, sx, sy, ex, ey, st, color)
        if r.label:
            lx, ly = _edge_label_pos(scene, r, a, b)
            ax.text(lx, ly, r.label, fontsize=7.5, color="#37474F", ha="center", va="center")

    # nodes
    for n in scene.nodes:
        st = n.style
        fc, ec = st["color"], st["stroke"]
        shape = st["shape"]
        if shape in ("ellipse", "circle"):
            ax.add_patch(Ellipse((n.cx, n.cy), 2 * n.hw, 2 * n.hh, fc=fc, ec=ec, lw=1.8))
        elif shape == "hexagon":
            pts = [(n.cx + n.hw * math.cos(math.pi / 3 * k - math.pi / 6),
                    n.cy + n.hh * math.sin(math.pi / 3 * k - math.pi / 6)) for k in range(6)]
            ax.add_patch(Polygon(pts, closed=True, fc=fc, ec=ec, lw=1.8))
        else:
            ls = (0, (6, 3)) if st.get("dashed") else "-"
            if shape == "container":
                ax.add_patch(FancyBboxPatch((n.cx - n.hw, n.cy - n.hh), 2 * n.hw, 2 * n.hh,
                                            boxstyle="round,pad=0,rounding_size=18",
                                            fc="none", ec=ec, lw=2, ls=(0, (6, 4))))
            else:
                boxstyle = "round,pad=0,rounding_size=14" if shape == "roundrect" else "square,pad=0"
                ax.add_patch(FancyBboxPatch((n.cx - n.hw, n.cy - n.hh), 2 * n.hw, 2 * n.hh,
                                            boxstyle=boxstyle, fc=fc, ec=ec, lw=1.8, ls=ls))
            if st.get("double"):
                ax.add_patch(FancyBboxPatch((n.cx - n.hw + 3, n.cy - n.hh + 3), 2 * n.hw - 6, 2 * n.hh - 6,
                                            boxstyle=boxstyle, fc="none", ec=ec, lw=1))
        style = "italic" if st.get("italic") else "normal"
        ax.text(n.cx, n.cy, n.label, fontsize=8.5, fontweight="bold", style=style,
                ha="center", va="center")
        if n.full_name:
            ax.text(n.cx, n.cy + n.hh - 7, n.full_name, fontsize=6.5, color="#455A64",
                    ha="center", va="center")

    # title + legend
    ax.text(W / 2, 26, scene.title, fontsize=13, fontweight="bold", ha="center", va="center")
    used = sorted({r.type for r in scene.rels})
    lx, ly = W - 250, 44
    ax.add_patch(Rectangle((lx - 12, ly - 16), 248, len(used) * 20 + 26, fc="white", ec="#B0BEC5", lw=1))
    ax.text(lx, ly + 2, "Legend", fontsize=8.5, fontweight="bold")
    for i, t in enumerate(used):
        yy = ly + 22 + i * 20
        st = RELATION_STYLES.get(t, RELATION_STYLES["unknown"])
        ls = (0, tuple(int(x) for x in st["dash"].split(","))) if st["dash"] else "-"
        ax.plot([lx, lx + 28], [yy + 4, yy + 4], color=st["color"], lw=2, ls=ls)
        ax.text(lx + 34, yy + 4, f"{t}: {st['meaning']}", fontsize=7.5, va="center")

    fig.tight_layout(pad=0.3)
    fig.savefig(png_path, dpi=dpi, bbox_inches="tight", pad_inches=0.12)
    try:
        fig.savefig(pdf_path, bbox_inches="tight", pad_inches=0.12)
    except Exception as e:
        pdf_path = None
        plt.close(fig)
        return {"skipped": False, "png": True, "pdf": False, "pdf_error": str(e)}
    plt.close(fig)
    return {"skipped": False, "png": True, "pdf": True}


def _draw_mpl_line_arrow(ax, sx, sy, ex, ey, st, color):
    """Draw a straight edge with its correct end-style (arrow / T-bar / line)."""
    from matplotlib.patches import FancyArrowPatch
    arrow = st["arrow"]
    ls = (0, tuple(int(x) for x in st["dash"].split(","))) if st["dash"] else "-"
    if arrow in ("->", "?->"):
        ax.add_patch(FancyArrowPatch((sx, sy), (ex, ey), arrowstyle="->",
                                     mutation_scale=16, color=color, lw=2, ls=ls))
    elif arrow == "-|":
        ax.add_patch(FancyArrowPatch((sx, sy), (ex, ey), arrowstyle="-",
                                     mutation_scale=12, color=color, lw=2, ls=ls))
        _bar_at_end(ax, ex, ey, math.atan2(ey - sy, ex - sx), color)
    else:  # binding: plain line
        ax.add_patch(FancyArrowPatch((sx, sy), (ex, ey), arrowstyle="-",
                                     mutation_scale=12, color=color, lw=2, ls=ls))


def _draw_mpl_arrowhead(ax, g, arrow, color):
    """Arrowhead / T-bar at the END of a curved (feedback) segment."""
    from matplotlib.patches import Polygon
    ux, uy = _seg_end_tangent(g)
    ex, ey = g["ex"], g["ey"]
    ang = math.atan2(uy, ux)
    if arrow in ("->", "?->"):
        size = 9.0
        p1 = (ex - size * math.cos(ang - 0.5), ey - size * math.sin(ang - 0.5))
        p2 = (ex - size * math.cos(ang + 0.5), ey - size * math.sin(ang + 0.5))
        ax.add_patch(Polygon([(ex, ey), p1, p2], closed=True, facecolor=color, edgecolor=color))
    elif arrow == "-|":
        _bar_at_end(ax, ex, ey, ang, color)


def _bar_at_end(ax, ex, ey, ang, color):
    n = 10.0
    p1 = (ex - math.sin(ang) * n, ey + math.cos(ang) * n)
    p2 = (ex + math.sin(ang) * n, ey - math.cos(ang) * n)
    ax.plot([p1[0], p2[0]], [p1[1], p2[1]], color=color, lw=3)


# --------------------------------------------------------------------------- #
# Artifact writers (entity/relation/legend lists with source traceability)     #
# --------------------------------------------------------------------------- #

def write_artifacts(scene: Scene, spec: dict, outdir: Path):
    outdir.mkdir(parents=True, exist_ok=True)
    src_by_id = {s.get("id"): s for s in _as_list(spec.get("sources"))}

    def quote(ids):
        return " | ".join((src_by_id.get(i, {}).get("text", "") or "") for i in (ids or []) if i)

    # entities.tsv
    rows = [["entity_id", "label", "type", "compartment", "full_name", "source_ids", "source_quotes"]]
    for n in scene.nodes:
        comp = n.compartment or ""
        rows.append([n.id, n.label, n.type, comp, n.full_name or "",
                     ",".join(n.sources), quote(n.sources)])
    _write_tsv(outdir / "entities.tsv", rows)

    # relations.tsv
    rows = [["relation_id", "from", "to", "type", "direction", "label", "feedback",
             "source_ids", "source_quotes"]]
    for r in scene.rels:
        rows.append([r.id or f"{r.frm}-{r.to}-{r.type}", r.frm, r.to, r.type,
                     f"{r.frm} -> {r.to}", r.label or "", "true" if r.feedback else "false",
                     ",".join(r.sources), quote(r.sources)])
    _write_tsv(outdir / "relations.tsv", rows)

    # legend.tsv (relation arrows) + entity shape/colour table
    used = sorted({r.type for r in scene.rels})
    rows = [["relation_type", "arrow_style", "color", "meaning"]]
    for t in used:
        st = RELATION_STYLES.get(t, RELATION_STYLES["unknown"])
        rows.append([t, st["arrow"], st["color"], st["meaning"]])
    _write_tsv(outdir / "legend.tsv", rows)

    rows = [["entity_type", "shape", "fill_color", "stroke_color"]]
    for t in sorted({n.type for n in scene.nodes}):
        st = ENTITY_STYLES.get(t, ENTITY_STYLES["unknown"])
        rows.append([t, st["shape"], st["color"], st["stroke"]])
    _write_tsv(outdir / "entity_styles.tsv", rows)


def _write_tsv(path: Path, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        for r in rows:
            f.write("\t".join(_cell(c) for c in r) + "\n")


def _cell(v):
    s = "" if v is None else str(v)
    return s.replace("\t", " ").replace("\n", " ").replace("\r", " ")


# --------------------------------------------------------------------------- #
# reportlab PDF (handles CJK via STSong-Light when matplotlib has no CJK font) #
# --------------------------------------------------------------------------- #

def _scene_text(scene: Scene) -> str:
    parts = [scene.title]
    for c in scene.comps:
        parts.append(c.label)
    for n in scene.nodes:
        parts.append(n.label)
        parts.append(n.full_name)
    for r in scene.rels:
        parts.append(r.label)
    return " ".join(parts)


def render_pdf_reportlab(scene: Scene, pdf_path: Path) -> bool:
    """Render the PDF via reportlab.  STSong-Light is an Adobe CJK CID font that
    needs no font file and no network, so Chinese labels render correctly on a
    CJK-less Linux image (unlike matplotlib, which needs a real CJK TTF)."""
    try:
        from reportlab.pdfgen import canvas as _canvas
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    except Exception:
        return False
    try:
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    except Exception:
        pass

    W, H = CANVAS_W, scene.height
    c = _canvas.Canvas(str(pdf_path), pagesize=(W, H))
    FONT = "STSong-Light"

    def set_color(h, stroke=False):
        rgb = _hex_rgb(h)
        (c.setStrokeColorRGB if stroke else c.setFillColorRGB)(*rgb)

    def txt(x, y, s, size, color="#111111", anchor="middle"):
        if not s:
            return
        set_color(color)
        c.setFont(FONT, size)
        yy = H - y
        if anchor == "middle":
            c.drawCentredString(x, yy - size / 3.0, s)
        else:
            c.drawString(x, yy - size / 3.0, s)

    # title
    txt(W / 2, 26, scene.title, 16)

    # compartments
    for (top, bottom, comp) in scene.bands:
        if comp.kind == "membrane":
            y = (top + bottom) / 2
            set_color("#37474F", stroke=True)
            c.setLineWidth(2.2)
            c.line(40, H - y, W - 40, H - y)
            set_color("#90A4AE", stroke=True)
            c.setLineWidth(1)
            c.line(40, H - y - 7, W - 40, H - y - 7)
        elif comp.kind == "nucleus":
            set_color("#5C6BC0", stroke=True)
            c.setLineWidth(1.2)
            c.roundRect(140, H - bottom, W - 280, bottom - top, 90)
        else:
            set_color("#CFD8DC", stroke=True)
            c.setLineWidth(0.8)
            fill = "#F7FBFF" if comp.kind == "extracellular" else "#FAFAFA"
            set_color(fill)
            c.rect(30, H - bottom, W - 60, bottom - top, stroke=0, fill=1)
            set_color("#CFD8DC", stroke=True)
            c.rect(30, H - bottom, W - 60, bottom - top, stroke=1, fill=0)
        txt(46, top + 18, comp.label, 8)

    # edges
    for r in scene.rels:
        a = scene.node_map.get(r.frm)
        b = scene.node_map.get(r.to)
        if not a or not b:
            continue
        st = RELATION_STYLES.get(r.type, RELATION_STYLES["unknown"])
        color = st["color"]
        set_color(color, stroke=True)
        c.setLineWidth(1.6)
        for g in _edge_geometry(scene, r, a, b):
            if g["kind"] == "bez":
                # sample the quadratic bezier
                n = 24
                pts = []
                for i in range(n + 1):
                    t = i / n
                    x = (1 - t) ** 2 * g["sx"] + 2 * (1 - t) * t * g["cx"] + t ** 2 * g["ex"]
                    y = (1 - t) ** 2 * g["sy"] + 2 * (1 - t) * t * g["cy"] + t ** 2 * g["ey"]
                    pts.extend([x, H - y])
                c.lines(pts)
                _rl_arrowhead(c, g, st["arrow"], color, H)
            else:
                c.line(g["sx"], H - g["sy"], g["ex"], H - g["ey"])
                _rl_arrowhead(c, g, st["arrow"], color, H)
        if r.label:
            lx, ly = _edge_label_pos(scene, r, a, b)
            txt(lx, ly, r.label, 7, color="#37474F")

    # nodes
    for n in scene.nodes:
        st = n.style
        fill, stroke = st["color"], st["stroke"]
        set_color(stroke, stroke=True)
        c.setLineWidth(1.4)
        shape = st["shape"]
        if shape in ("ellipse", "circle"):
            set_color(fill)
            c.ellipse(n.cx - n.hw, H - (n.cy + n.hh), n.cx + n.hw, H - (n.cy - n.hh), stroke=0, fill=1)
            set_color(stroke, stroke=True)
            c.ellipse(n.cx - n.hw, H - (n.cy + n.hh), n.cx + n.hw, H - (n.cy - n.hh), stroke=1, fill=0)
        elif shape == "hexagon":
            pts = []
            for k in range(6):
                ang = math.pi / 3 * k - math.pi / 6
                x = n.cx + n.hw * math.cos(ang)
                y = n.cy + n.hh * math.sin(ang)
                pts.extend([x, H - y])
            set_color(fill)
            c.drawPath(_rl_polygon(pts), stroke=0, fill=1)
            set_color(stroke, stroke=True)
            c.drawPath(_rl_polygon(pts), stroke=1, fill=0)
        else:
            set_color(fill)
            if shape == "roundrect":
                c.roundRect(n.cx - n.hw, H - (n.cy + n.hh), 2 * n.hw, 2 * n.hh, 10, stroke=0, fill=1)
            else:
                c.rect(n.cx - n.hw, H - (n.cy + n.hh), 2 * n.hw, 2 * n.hh, stroke=0, fill=1)
            set_color(stroke, stroke=True)
            if shape == "roundrect":
                c.roundRect(n.cx - n.hw, H - (n.cy + n.hh), 2 * n.hw, 2 * n.hh, 10, stroke=1, fill=0)
            else:
                c.rect(n.cx - n.hw, H - (n.cy + n.hh), 2 * n.hw, 2 * n.hh, stroke=1, fill=0)
        txt(n.cx, n.cy, n.label, 8.5)
        if n.full_name:
            txt(n.cx, n.cy + n.hh - 7, n.full_name, 6, color="#455A64")

    # legend
    used = sorted({r.type for r in scene.rels})
    lx, ly = W - 250, 44
    set_color("#B0BEC5", stroke=True)
    c.setLineWidth(0.8)
    c.rect(lx - 12, H - (ly + 10 + len(used) * 20), 248, len(used) * 20 + 26, stroke=1, fill=0)
    txt(lx, ly + 2, "Legend", 8.5)
    for i, t in enumerate(used):
        yy = ly + 22 + i * 20
        st = RELATION_STYLES[t]
        set_color(st["color"], stroke=True)
        c.setLineWidth(1.6)
        c.line(lx, H - (yy + 4), lx + 28, H - (yy + 4))
        _rl_legend_arrow(c, lx + 28, yy + 4, st, H)
        txt(lx + 34, yy + 4, st["meaning"], 7.5, color="#333333", anchor="left")

    c.showPage()
    c.save()
    return True


def _rl_polygon(pts):
    from reportlab.pdfgen.pathobject import PDFPathObject
    p = PDFPathObject()
    p.moveTo(pts[0], pts[1])
    for i in range(2, len(pts), 2):
        p.lineTo(pts[i], pts[i + 1])
    p.close()
    return p


def _rl_arrowhead(c, g, arrow, color, H):
    ex, ey = g["ex"], g["ey"]
    ux, uy = _seg_end_tangent(g)
    if arrow in ("->", "?->"):
        size = 9.0
        ang = math.atan2(uy, ux)
        p1 = (ex - size * math.cos(ang - 0.5), ey - size * math.sin(ang - 0.5))
        p2 = (ex - size * math.cos(ang + 0.5), ey - size * math.sin(ang + 0.5))
        c.setFillColorRGB(*_hex_rgb(color))
        c.drawPath(_rl_polygon([ex, H - ey, p1[0], H - p1[1], p2[0], H - p2[1]]), stroke=0, fill=1)
    elif arrow == "-|":
        ang = math.atan2(uy, ux)
        n = 9.0
        p1 = (ex - math.sin(ang) * n, ey + math.cos(ang) * n)
        p2 = (ex + math.sin(ang) * n, ey - math.cos(ang) * n)
        c.setLineWidth(2.2)
        c.line(p1[0], H - p1[1], p2[0], H - p2[1])


def _rl_legend_arrow(c, x, y, st, H):
    arrow = st["arrow"]
    color = st["color"]
    c.setFillColorRGB(*_hex_rgb(color))
    if arrow in ("->", "?->"):
        c.drawPath(_rl_polygon([x, H - y, x - 8, H - (y - 3), x - 8, H - (y + 3)]), stroke=0, fill=1)
    elif arrow == "-|":
        c.setLineWidth(2.2)
        c.line(x, H - (y - 3), x, H - (y + 3))


# --------------------------------------------------------------------------- #
# main / reusable runner                                                        #
# --------------------------------------------------------------------------- #

def run(spec: dict, material: str, outdir: Path, case_id=None):
    """Render + validate a spec, write all artifacts, return (summary, report, scene).
    Never raises for missing/empty spec: an empty spec yields a minimal but valid
    diagram and an honest validation report (see S0 fallback in pipeline.py)."""
    scene = build_scene(spec)
    report = validate(spec, material)

    outdir.mkdir(parents=True, exist_ok=True)
    svg = render_svg(scene, spec)
    (outdir / "mechanism.svg").write_text(svg, encoding="utf-8", newline="\n")

    render_info = render_raster_pdf(scene, outdir / "mechanism.png", outdir / "mechanism.pdf")

    # CJK degradation: if any visible string is Chinese, regenerate the PDF with
    # reportlab/STSong-Light so it is not tofu; else note the limitation honestly.
    cjk = has_cjk(_scene_text(scene))
    if cjk:
        if render_pdf_reportlab(scene, outdir / "mechanism.pdf"):
            render_info["pdf_backend"] = "reportlab-cjk"
        else:
            report["warnings"].append(
                "CJK text present but reportlab unavailable: CJK glyphs may be placeholder "
                "boxes in PNG/PDF (the SVG keeps the correct editable text)")

    write_artifacts(scene, spec, outdir)
    (outdir / "validation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")

    summary = {
        "case_id": case_id,
        "title": scene.title,
        "entity_count": len(scene.nodes),
        "relation_count": len(scene.rels),
        "compartments": [c.label for c in scene.comps],
        "errors": report["errors"],
        "warnings": report["warnings"],
        "checks": report["checks"],
        "has_cjk": cjk,
        "svg": str(outdir / "mechanism.svg"),
        "png": str(outdir / "mechanism.png") if render_info.get("png") else None,
        "pdf": str(outdir / "mechanism.pdf") if render_info.get("pdf") else None,
        "render_skipped": render_info.get("skipped", False),
        "render_note": render_info.get("reason") or render_info.get("pdf_error") or "",
        "pdf_backend": render_info.get("pdf_backend", "matplotlib"),
        "entities_tsv": str(outdir / "entities.tsv"),
        "relations_tsv": str(outdir / "relations.tsv"),
        "legend_tsv": str(outdir / "legend.tsv"),
    }
    (outdir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")

    print("pathway.py: entities=%d relations=%d compartments=%d cjk=%s" % (
        len(scene.nodes), len(scene.rels), len(scene.comps), cjk))
    print("  svg  : %s" % (outdir / "mechanism.svg"))
    print("  png  : %s %s" % (
        outdir / "mechanism.png", "(skipped: %s)" % render_info.get("reason") if render_info.get("skipped") else ""))
    print("  pdf  : %s (%s)" % (outdir / "mechanism.pdf", render_info.get("pdf_backend", "matplotlib")))
    print("  errors=%d warnings=%d" % (len(report["errors"]), len(report["warnings"])))
    for e in report["errors"]:
        print("    [ERROR] " + e)
    for w in report["warnings"]:
        print("    [WARN ] " + w)
    return summary, report, scene


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Render + validate a biological pathway spec.")
    ap.add_argument("--spec", required=True, help="path to spec.json")
    ap.add_argument("--material", default=None, help="path to raw material text (for traceability)")
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--case-id", default=None, help="case id recorded in summary")
    args = ap.parse_args(argv)

    spec = load_spec(Path(args.spec))
    material = ""
    if args.material and Path(args.material).is_file():
        material = Path(args.material).read_text(encoding="utf-8", errors="replace")

    summary, report, scene = run(spec, material, Path(args.out), args.case_id)
    return 0 if not report["errors"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
"""Cross-reference resolution and style consistency.

Two families are supported:

* LaTeX-style macros: ``\\label{key}`` definitions and ``\\ref``/``\\eqref``/
  ``\\autoref``/``\\cref`` uses. Figure/table/equation/section/appendix numbers
  are assigned by order of definition (like a LaTeX counter). Resolution is
  iterated to a fixed point, mimicking the multi-pass compile that LaTeX needs
  when a reference appears before its label.
* Plain-text references used in Markdown/Word manuscripts: ``图1``/``表2``/
  ``公式(3)``/``附录A`` and ``Figure 1``/``Table 2``/``Eq. (3)``. Here the numbers
  already exist, so the job is to check that every referenced number has a
  matching caption/definition and to flag dangling ones.

It also checks that in-text citation markers use one consistent style
(superscript vs inline, half-width vs full-width brackets).

No external tools are used and no numbering is invented: LaTeX numbers come from
definition order; plain numbers come from the manuscript itself.
"""
import re

from textutil import has_cjk

PREFIX_KIND = {
    "fig": "figure", "figure": "figure",
    "tab": "table", "table": "table",
    "eq": "equation", "equation": "equation", "eqn": "equation",
    "sec": "section", "section": "section",
    "app": "appendix", "appendix": "appendix",
}
ENV_KIND = {
    "figure": "figure", "table": "table", "equation": "equation",
    "align": "equation", "align*": "equation", "gather": "equation",
    "section": "section", "subsection": "section", "appendix": "appendix",
}
KIND_ZH = {"figure": "图", "table": "表", "equation": "式",
           "section": "节", "appendix": "附录"}
KIND_EN = {"figure": "Figure ", "table": "Table ", "equation": "Eq. ",
           "section": "Section ", "appendix": "Appendix "}

LABEL_RE = re.compile(r"\\label\s*\{([^}]+)\}")
LATEX_REF_RE = re.compile(r"\\(ref|eqref|autoref|cref|Cref)\s*\{([^}]+)\}")
CAPTION_RE = re.compile(r"\\caption\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}")
BEGIN_RE = re.compile(r"\\begin\s*\{([^}]+)\}")

# plain text: caption-like definitions require whitespace after the number so a
# running sentence such as "表1汇总了..." is not mistaken for a caption line.
_KINDS = r"(图|圖|表|公式|式|Figure|Fig\.|Fig|Table|Equation|Eq\.|Eq|附录|Appendix)"
_DEF_RE = re.compile(
    r"^\s*(?:#{1,6}\s*)?" + _KINDS +
    r"(?![A-Za-z])\s*[（(]?\s*([0-9]+|[A-Z])(?![A-Za-z0-9])\s*[）)]?\s+", re.I)
_REF_RE = re.compile(
    _KINDS + r"(?![A-Za-z])\s*[（(]?\s*([0-9]+|[A-Z])(?![A-Za-z0-9])", re.I)

_DEF_TO_KIND = {
    "图": "figure", "圖": "figure", "表": "table", "公式": "equation",
    "式": "equation", "figure": "figure", "fig": "figure", "fig.": "figure",
    "table": "table", "equation": "equation", "eq": "equation", "eq.": "equation",
    "附录": "appendix", "appendix": "appendix",
}

SUPERSCRIPT_RE = re.compile(
    r"\^\s*\[\s*[0-9][0-9,\-–\s]*\]"           # ^[1,2]
    r"|<sup>\s*\[\s*[0-9][0-9,\-–\s]*\]\s*</sup>"  # <sup>[1]</sup>
    r"|\[\s*[0-9][0-9,\-–\s]*\]\s*\^",            # [1]^
    re.I)
NUM_INLINE_RE = re.compile(r"\[\s*\d{1,3}(?:\s*[-,，–]\s*\d{1,3})*\s*\]")
NUM_FULLWIDTH_RE = re.compile(r"［\s*\d{1,3}(?:\s*[-,，–]\s*\d{1,3})*\s*］")
FOOTNOTE_RE = re.compile(r"\[\^\s*\d+\s*\]")


def _kind_from_key(key):
    if ":" in key:
        pre = key.split(":", 1)[0].strip().lower()
        if pre in PREFIX_KIND:
            return PREFIX_KIND[pre]
    return None


def _kind_from_env(text, pos):
    window = text[max(0, pos - 800):pos]
    envs = [m.group(1).strip().lower() for m in BEGIN_RE.finditer(window)]
    for env in reversed(envs):
        if env in ENV_KIND:
            return ENV_KIND[env]
    return None


def _nearest_caption(text, pos):
    window = text[max(0, pos - 400):pos]
    caps = list(CAPTION_RE.finditer(window))
    if caps:
        cap = caps[-1].group(1).strip()
        return cap
    return ""


def _plain_defs(text):
    defs = []
    for linenum, line in enumerate(text.split("\n")):
        m = _DEF_RE.match(line)
        if not m:
            continue
        kind = _DEF_TO_KIND.get(m.group(1).lower())
        if not kind:
            continue
        number = m.group(2)
        caption = line[m.end():].strip()[:120]
        defs.append({"label": None, "kind": kind, "number": number,
                     "caption": caption, "location": f"line {linenum + 1}",
                     "source": "plain_caption"})
    return defs


def scan_definitions(text):
    """Return LaTeX + plain definitions, with LaTeX numbers assigned by order."""
    latex = []
    counters = {}
    for m in LABEL_RE.finditer(text):
        key = m.group(1).strip()
        kind = _kind_from_key(key) or _kind_from_env(text, m.start()) or "ref"
        counters[kind] = counters.get(kind, 0) + 1
        caption = _nearest_caption(text, m.start()) if kind in ("figure", "table") else ""
        latex.append({"label": key, "kind": kind, "number": str(counters[kind]),
                      "caption": caption,
                      "location": f"offset {m.start()}", "source": "latex_label"})
    return latex + _plain_defs(text)


def _plain_number_key(kind, number):
    return (kind, str(number).upper() if str(number).isalpha() else str(int(number))
            if str(number).isdigit() else str(number))


def scan_references(text):
    """Return LaTeX macro references and plain-text references."""
    refs = []
    for m in LATEX_REF_RE.finditer(text):
        macro = m.group(1)
        for key in re.split(r"[;,]", m.group(2)):
            key = key.strip()
            if not key:
                continue
            refs.append({"raw": m.group(0), "macro": macro, "label": key,
                         "kind": None, "number": None, "resolved": False,
                         "location": f"offset {m.start()}", "style": "latex"})
    # plain refs, but skip text consumed by LaTeX macros to avoid duplicates
    stripped = LATEX_REF_RE.sub(lambda mm: " " * len(mm.group(0)), text)
    for m in _REF_RE.finditer(stripped):
        kind = _DEF_TO_KIND.get(m.group(1).lower())
        if not kind:
            continue
        number = m.group(2)
        refs.append({"raw": m.group(0), "macro": None, "label": None,
                     "kind": kind, "number": number, "resolved": False,
                     "location": f"offset {m.start()}", "style": "plain"})
    return refs


def _render_autoref(kind, number, zh):
    if zh:
        return KIND_ZH.get(kind, "") + str(number)
    return KIND_EN.get(kind, "") + str(number)


def resolve_cross_references(text, max_passes=6):
    """Resolve LaTeX macros to a fixed point and validate plain references.

    Returns a report plus the edited text. LaTeX resolution mimics a real
    multi-pass compile: labels are collected into an ``aux`` table each pass and
    references are rendered from the previous pass's table, so a forward
    reference only resolves on a later pass. ``passes`` and ``converged`` are
    reported honestly.
    """
    original = text
    zh = has_cjk(text)
    aux = {}
    passes = 0
    converged = False
    while passes < max_passes:
        passes += 1
        defs = scan_definitions(original)
        new_aux = {}
        for d in defs:
            if d.get("label"):
                new_aux[d["label"]] = d
        latex_refs = [r for r in scan_references(original) if r["macro"]]
        if not latex_refs:
            aux = new_aux
            converged = True
            break
        # resolve against the PREVIOUS pass's label table, like reading a .aux
        # file written by the prior compile. This is what makes a forward
        # reference need an extra pass.
        unresolved_now = [r for r in latex_refs if r["label"] not in aux]
        if not unresolved_now:
            aux = new_aux
            converged = True
            break
        if set(new_aux.keys()) == set(aux.keys()):
            # no new labels appeared; the remaining refs are genuinely undefined
            aux = new_aux
            converged = False
            break
        aux = new_aux

    def repl(m):
        macro = m.group(1)
        keys = [k.strip() for k in re.split(r"[;,]", m.group(2)) if k.strip()]
        out = []
        for key in keys:
            d = aux.get(key)
            if not d:
                return m.group(0)  # leave undefined macro visible
            n = d["number"]
            if macro == "eqref":
                out.append(f"({n})")
            elif macro == "autoref":
                out.append(_render_autoref(d["kind"], n, zh))
            else:  # ref / cref / Cref
                out.append(str(n))
        joiner = "、" if zh else ", "
        return joiner.join(out)

    resolved_text = LATEX_REF_RE.sub(repl, original)

    # rebuild the report on the resolved text
    defs = scan_definitions(original)
    defined_plain = {_plain_number_key(d["kind"], d["number"])
                     for d in defs if d.get("number")}
    latex_defined = {d["label"] for d in defs if d.get("label")}
    references = []
    undefined_labels = []
    for m in LATEX_REF_RE.finditer(original):
        macro = m.group(1)
        for key in [k.strip() for k in re.split(r"[;,]", m.group(2)) if k.strip()]:
            d = aux.get(key)
            ref = {"raw": m.group(0), "macro": macro, "label": key,
                   "kind": d["kind"] if d else None,
                   "number": d["number"] if d else None,
                   "resolved": bool(d),
                   "location": f"offset {m.start()}", "style": "latex"}
            references.append(ref)
            if not d and key not in undefined_labels:
                undefined_labels.append(key)
    stripped = LATEX_REF_RE.sub(lambda mm: " " * len(mm.group(0)), original)
    for m in _REF_RE.finditer(stripped):
        kind = _DEF_TO_KIND.get(m.group(1).lower())
        if not kind:
            continue
        number = m.group(2)
        ok = _plain_number_key(kind, number) in defined_plain
        references.append({"raw": m.group(0), "macro": None, "label": None,
                           "kind": kind, "number": number, "resolved": ok,
                           "location": f"offset {m.start()}", "style": "plain"})
        if not ok:
            tag = f"{kind}:{number}"
            if tag not in undefined_labels:
                undefined_labels.append(tag)

    # a raw macro left in the resolved text is by definition unrendered
    remaining_macros = list(LATEX_REF_RE.finditer(resolved_text))
    unresolved = len(remaining_macros) + sum(
        1 for r in references if r["style"] == "plain" and not r["resolved"])
    return {
        "definitions": [{"label": d.get("label"), "kind": d["kind"],
                         "number": d["number"], "caption": d.get("caption", ""),
                         "location": d.get("location"), "source": d.get("source")}
                        for d in defs],
        "references": references,
        "undefined_labels": undefined_labels,
        "definition_count": len(defs),
        "reference_count": len(references),
        "resolved_count": sum(1 for r in references if r["resolved"]),
        "unresolved_count": unresolved,
        "passes": passes,
        "converged": converged,
        "text": resolved_text,
    }


def check_marker_style(text):
    """Check that in-text numeric citation markers use one consistent style."""
    sup = list(SUPERSCRIPT_RE.finditer(text))
    sup_spans = [(m.start(), m.end()) for m in sup]
    without_sup = text
    for a, b in sorted(sup_spans, reverse=True):
        without_sup = without_sup[:a] + " " * (b - a) + without_sup[b:]
    inline = list(NUM_INLINE_RE.finditer(without_sup))
    fullwidth = list(NUM_FULLWIDTH_RE.finditer(text))
    foot = list(FOOTNOTE_RE.finditer(text))
    styles = []
    if inline:
        styles.append("inline")
    if sup:
        styles.append("superscript")
    if fullwidth:
        styles.append("fullwidth")
    if foot:
        styles.append("footnote")
    consistent = (not (inline and sup) and not (inline and fullwidth)
                  and not (foot and (inline or sup or fullwidth)))
    return {
        "styles": styles,
        "inline_count": len(inline),
        "superscript_count": len(sup),
        "fullwidth_count": len(fullwidth),
        "footnote_count": len(foot),
        "consistent": consistent,
        "has_markers": bool(inline or sup or fullwidth or foot),
    }


def audit_xrefs(text):
    """Defect counts for the auditor.

    A finished manuscript must not contain raw LaTeX reference macros, so every
    ``\\ref``/``\\eqref``/... left in the text counts as unresolved here, whether
    or not a matching label exists. Plain references count as unresolved only
    when the referenced number has no matching caption/definition.
    """
    report = resolve_cross_references(text)
    style = check_marker_style(text)
    macro_keys = 0
    for m in LATEX_REF_RE.finditer(text):
        macro_keys += sum(1 for k in re.split(r"[;,]", m.group(2)) if k.strip())
    plain_dangling = sum(1 for r in report["references"]
                         if r["style"] == "plain" and not r["resolved"])
    return {
        "cross_reference_definitions": report["definition_count"],
        "cross_reference_occurrences": report["reference_count"],
        "unresolved_cross_references": macro_keys + plain_dangling,
        "undefined_labels": report["undefined_labels"],
        "citation_marker_styles": style["styles"],
        "citation_marker_style_consistent": style["consistent"],
        "superscript_citation_count": style["superscript_count"],
    }


def is_label_only(line):
    """True for a line that is just a ``\\label{...}`` directive."""
    stripped = (line or "").strip()
    return bool(re.fullmatch(r"\\label\s*\{[^}]+\}", stripped))


def is_definition_line(line):
    """True for a caption or label line (see is_label_only for labels)."""
    if _DEF_RE.match(line or ""):
        return True
    return is_label_only(line)

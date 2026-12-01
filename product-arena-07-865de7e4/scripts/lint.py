"""Static LaTeX audit: references, citations, tables, math, structure, template fields."""
from __future__ import annotations

import re
from pathlib import Path

from . import util

REF_RX = re.compile(r"\\(ref|eqref|autoref|cref|Cref|pageref|nameref)\{([^}]*)\}")
CITE_RX = re.compile(r"\\(cite|citep|citet|parencite|textcite|footcite|autocite|nocite)\*?(?:\[[^\]]*\])*\{([^}]*)\}")
LABEL_RX = re.compile(r"\\label\{([^}]*)\}")
BIB_RX = re.compile(r"@(\w+)\s*\{\s*([^,\s]+)\s*,")


def _line(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def audit(project: Path, main: Path | None, compile_result: dict | None = None) -> dict:
    files = []
    for p in project.rglob("*"):
        if p.is_file() and not p.is_symlink() and p.suffix.lower() in (".tex", ".ltx"):
            files.append(p)
    labels = []
    refs = []
    cites = []
    bib_entries = []
    tables = []
    math_issues = []
    structure_issues = []
    special_issues = []
    deprecated = []
    env_issues = []
    image_issues = []

    all_tex = {}
    all_tex_code = {}
    for p in sorted(files):
        try:
            t = util.read_text(p)
        except Exception:
            continue
        all_tex[p] = t
        # Comment-stripped view used for structural extraction so that refs/cites/
        # labels/envs inside `% ...` are never counted as live markup.
        t_code = "\n".join(util.strip_comments(x) for x in t.split("\n"))
        all_tex_code[p] = t_code
        for m in LABEL_RX.finditer(t_code):
            labels.append({"key": m.group(1).strip(), "file": util.safe_rel(p, project),
                           "line": _line(t_code, m.start())})
        for m in REF_RX.finditer(t_code):
            refs.append({"key": m.group(2).strip(), "command": m.group(1),
                         "file": util.safe_rel(p, project), "line": _line(t_code, m.start())})
        for m in CITE_RX.finditer(t_code):
            for k in m.group(2).split(","):
                if k.strip():
                    cites.append({"key": k.strip(), "command": m.group(1),
                                  "file": util.safe_rel(p, project), "line": _line(t_code, m.start())})
        tables.extend(_audit_tables(t_code, p, project))
        math_issues.extend(_audit_math(t, p, project))
        structure_issues.extend(_audit_structure(t_code, p, project, p == main))
        special_issues.extend(_audit_specials(t, p, project))
        m = re.search(r"\\(bf|it|tt|sl|sc|rm)\b(?!\w)", t_code)
        if m:
            deprecated.append({"file": util.safe_rel(p, project), "line": _line(t_code, m.start()),
                               "command": "\\" + m.group(1),
                               "suggestion": "use \\textbf/\\textit/\\texttt/\\textsl/\\textsc/\\textrm"})
        env_issues.extend(_audit_environments(t_code, p, project))
        # Inline \begin{thebibliography}...\bibitem{key}... also resolves citations.
        for m in re.finditer(r"\\bibitem(?:\[[^\]]*\])?\{([^}]*)\}", t_code):
            bib_entries.append({"key": m.group(1).strip(), "type": "bibitem-inline",
                                "file": util.safe_rel(p, project),
                                "line": _line(t_code, m.start())})

    # image resolution honours \graphicspath and omitted extensions (common in
    # journal templates), so a present figure is never reported as missing.
    graphicspaths = _graphicspaths(all_tex_code)
    for p, t in all_tex_code.items():
        for m in re.finditer(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]*)\}", t):
            name = m.group(1).strip()
            if not name:
                continue
            if _resolve_graphic(name, project, graphicspaths) is None:
                image_issues.append({"file": util.safe_rel(p, project),
                                     "line": _line(t, m.start()), "graphic": name,
                                     "issue": "graphic not found in project"})

    bibfiles = [p for p in project.rglob("*.bib") if p.is_file()]
    for p in bibfiles:
        try:
            t = util.read_text(p)
        except Exception:
            continue
        for m in BIB_RX.finditer(t):
            bib_entries.append({"key": m.group(2).strip(), "type": m.group(1),
                                "file": util.safe_rel(p, project), "line": _line(t, m.start())})

    # A shipped .bbl is a resolved bibliography: its \bibitem keys count as valid
    # citation targets even when no .bib is present.
    for p in project.rglob("*.bbl"):
        if not p.is_file():
            continue
        try:
            t = util.read_text(p)
        except Exception:
            continue
        for m in re.finditer(r"\\bibitem(?:\[[^\]]*\])?\{([^}]*)\}", t):
            bib_entries.append({"key": m.group(1).strip(), "type": "bibitem",
                                "file": util.safe_rel(p, project), "line": _line(t, m.start())})

    label_keys = {}
    for l in labels:
        label_keys.setdefault(l["key"], []).append(l)
    bib_keys = {}
    for b in bib_entries:
        bib_keys.setdefault(b["key"], []).append(b)

    duplicate_labels = [{"key": k, "occurrences": v} for k, v in label_keys.items() if len(v) > 1]
    duplicate_bib = [{"key": k, "occurrences": v} for k, v in bib_keys.items() if len(v) > 1]
    resolved_refs = [r for r in refs if r["key"] in label_keys]
    unresolved_refs = [r for r in refs if r["key"] and r["key"] not in label_keys]
    empty_refs = [r for r in refs if not r["key"]]
    unresolved_cites = [c for c in cites if c["key"] not in bib_keys and c["command"] != "nocite"]
    missing_cite_keys = [c for c in unresolved_cites if not bib_keys]
    unused_labels = [l for l in labels if l["key"] not in {r["key"] for r in refs}]
    uncited_bib = [b for b in bib_entries if b["key"] not in {c["key"] for c in cites}]

    # template / structure fields on main file
    template = _audit_template(all_tex.get(main, "") if main else "", project)

    # --- cross-file math context: amsmath availability, theorem declarations --
    all_text = "\n".join(all_tex.values())
    amsmath_loaded = bool(re.search(r"\\usepackage(?:\[[^\]]*\])?\{[^}]*\bamsmath\b[^}]*\}",
                                    all_text))
    align_or_eqref = bool(
        re.search(r"\\begin\{(?:align|gather|multline|flalign|alignat)\*?\}", all_text)
        or re.search(r"\\(?:eqref|operatorname|dfrac|tfrac|boldsymbol|DeclareMathOperator)\b",
                     all_text))
    if align_or_eqref and not amsmath_loaded:
        math_issues.append({
            "kind": "amsmath_missing", "file": util.safe_rel(main, project) if main else "",
            "line": 0, "severity": "error",
            "message": "align/eqref/etc. used but amsmath is not loaded",
            "suggestion": "add \\usepackage{amsmath} to the preamble"})
    defined_theorems = set(re.findall(r"\\newtheorem\*?\{([^}]+)\}", all_text))
    theorem_like = {"theorem", "lemma", "corollary", "proposition", "definition",
                    "remark", "example"}
    for p, t in all_tex.items():
        for m in re.finditer(r"\\begin\{([A-Za-z]+)\}", t):
            env = m.group(1)
            if env in theorem_like and env not in defined_theorems:
                math_issues.append({
                    "kind": "theorem_env_undefined", "file": util.safe_rel(p, project),
                    "line": _line(t, m.start()), "severity": "error",
                    "message": f"{env} environment used but not declared with \\newtheorem",
                    "suggestion": f"\\newtheorem{{{env}}}{{{env.title()}}}"})

    overfull = (compile_result or {}).get("overfull", [])
    table_advice = []
    for t in tables:
        if t.get("column_mismatch"):
            table_advice.append({"file": t["file"], "line": t["line"],
                                 "advice": "列数不匹配：请统一 tabular 列格式、& 数量与 \\multicolumn 跨度，"
                                           "不要用 \\resizebox 缩放掩盖。"})
    for o in overfull:
        table_advice.append({"file": "log", "line": o.get("line_start"),
                             "advice": f"Overfull \\hbox {o.get('amount_pt')}pt：宽表请改用 tabularx/"
                                       f"p{{width}} 或换行，不要整体缩放。"})

    score = {
        "labels": len(labels), "refs": len(refs), "unresolved_refs": len(unresolved_refs),
        "citations": len(cites), "bib_entries": len(bib_entries),
        "unresolved_citations": len(unresolved_cites),
        "duplicate_labels": len(duplicate_labels), "tables": len(tables),
        "table_column_mismatches": sum(1 for t in tables if t.get("column_mismatch")),
        "math_issues": len(math_issues),
        "math_errors": sum(1 for x in math_issues if x.get("severity") == "error"),
        "math_warnings": sum(1 for x in math_issues if x.get("severity") != "error"),
        "math_issue_kinds": sorted({x.get("kind") for x in math_issues if x.get("kind")}),
        "structure_issues": len(structure_issues),
        "unescaped_specials": len(special_issues), "image_issues": len(image_issues),
    }
    return {
        "files_scanned": [util.safe_rel(p, project) for p in sorted(files)],
        "labels": labels,
        "refs": refs,
        "unresolved_refs": unresolved_refs,
        "empty_refs": empty_refs,
        "resolved_refs": len(resolved_refs),
        "citations": cites,
        "bib_entries": bib_entries,
        "unresolved_citations": unresolved_cites,
        "duplicate_labels": duplicate_labels,
        "duplicate_bib_entries": duplicate_bib,
        "unused_labels": unused_labels,
        "uncited_bib": uncited_bib,
        "tables": tables,
        "table_advice": table_advice,
        "math_issues": math_issues,
        "structure_issues": structure_issues,
        "environment_issues": env_issues,
        "unescaped_specials": special_issues,
        "deprecated_commands": deprecated,
        "image_issues": image_issues,
        "template": template,
        "summary": score,
    }


GRAPHIC_EXTS = (".pdf", ".png", ".jpg", ".jpeg", ".eps", ".svg", ".gif", ".bmp")


def _graphicspaths(all_tex: dict) -> list[str]:
    """Collect directories declared with \\graphicspath{{a/}{b/}} (braces balanced)."""
    dirs = []
    for t in all_tex.values():
        for m in re.finditer(r"\\graphicspath\s*\{", t):
            inner, _ = _read_braced(t, m.end() - 1)
            found = re.findall(r"\{([^{}]*)\}", inner)
            if not found:
                found = [inner.strip()]
            dirs.extend(d.strip() for d in found if d.strip())
    return dirs


def _resolve_graphic(name: str, project: Path, paths: list[str]):
    """Resolve an \\includegraphics name using \\graphicspath and standard extensions."""
    cand_names = [name] if Path(name).suffix else [name + e for e in GRAPHIC_EXTS] + [name]
    roots = [project]
    for d in paths:
        p = Path(d)
        roots.append(p if p.is_absolute() else project / d)
    for root in roots:
        for nm in cand_names:
            try:
                cand = (root / nm)
                if cand.is_file():
                    return cand
            except Exception:
                continue
    bases = {Path(nm).name for nm in cand_names}
    for q in project.rglob("*"):
        if q.is_file() and q.name in bases:
            return q
    return None


def _strip_spec_wrappers(spec: str) -> str:
    """Remove @{...}, >{...}, <{...} wrappers, tolerating nested braces
    (e.g. @{\\extracolsep{\\fill}}), which a flat regex would mis-count."""
    out = []
    i = 0
    while i < len(spec):
        if spec[i] in "@<>" and i + 1 < len(spec) and spec[i + 1] == "{":
            depth = 0
            j = i + 1
            while j < len(spec):
                if spec[j] == "{":
                    depth += 1
                elif spec[j] == "}":
                    depth -= 1
                    if depth == 0:
                        j += 1
                        break
                j += 1
            i = j
            continue
        out.append(spec[i])
        i += 1
    return "".join(out)


def _spec_columns(spec: str) -> int:
    spec = _strip_spec_wrappers(spec.strip())
    n = 0
    i = 0
    while i < len(spec):
        c = spec[i]
        if c in "lcrXSPm":
            n += 1
            if c in "pm" and i + 1 < len(spec) and spec[i + 1] == "{":
                depth = 1
                i += 2
                while i < len(spec) and depth:
                    if spec[i] == "{":
                        depth += 1
                    elif spec[i] == "}":
                        depth -= 1
                    i += 1
                continue
        i += 1
    return max(n, 0)


def _read_braced(text: str, i: int):
    """Read a balanced {...} group starting at text[i] == '{'.

    Returns (inner_text, index_after_closing_brace). Escaped braces are ignored, so
    specs like `>{\\raggedright\\arraybackslash}p{2cm}` and
    `@{\\extracolsep{\\fill}}` are read as one group.
    """
    depth = 0
    j = i
    while j < len(text):
        c = text[j]
        if c == "\\":
            j += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[i + 1:j], j + 1
        j += 1
    return text[i + 1:], len(text)


def _audit_tables(text: str, p: Path, project: Path):
    out = []
    for m in re.finditer(r"\\begin\{(tabularx|tabular\*|tabular|longtable)\}", text):
        env = m.group(1)
        i = m.end()
        # optional [pos] argument, then up to two balanced {...} arguments
        k = i
        while k < len(text) and text[k] in " \t\n":
            k += 1
        if k < len(text) and text[k] == "[":
            close = text.find("]", k)
            i = close + 1 if close >= 0 else k
        args = []
        while len(args) < 2:
            k = i
            while k < len(text) and text[k] in " \t\n":
                k += 1
            if k < len(text) and text[k] == "{":
                inner, i = _read_braced(text, k)
                args.append(inner)
            else:
                break
        # tabularx and tabular* take {width}{spec}; tabular/longtable take {spec}.
        if env in ("tabularx", "tabular*"):
            width = args[0] if args else ""
            spec = args[1] if len(args) > 1 else (args[0] if args else "")
        else:
            spec = args[0] if args else ""
            width = ""
        start = i
        end = text.find("\\end{" + env + "}", start)
        if end < 0:
            end = len(text)
        body = text[start:end]
        ncols = _spec_columns(spec)
        rows = _split_rows(body)
        bad_rows = []
        for row in rows:
            cells = _count_cells(row)
            if cells is not None and ncols and cells != ncols:
                bad_rows.append({"cells": cells, "expected": ncols,
                                 "excerpt": util.trim(row.strip(), 120)})
        out.append({"file": util.safe_rel(p, project), "line": _line(text, m.start()),
                    "environment": env, "spec": spec.strip(), "width": width.strip(),
                    "columns": ncols, "rows": len(rows),
                    "column_mismatch": bool(bad_rows), "bad_rows": bad_rows[:5]})
    return out


def _split_rows(body: str):
    rows = []
    cur = []
    depth = 0
    i = 0
    while i < len(body):
        c = body[i]
        if c == "\\":
            if i + 1 < len(body) and body[i + 1] == "\\" and depth == 0:
                rows.append("".join(cur))
                cur = []
                i += 2
                continue
            cur.append(body[i:i + 2])
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth = max(0, depth - 1)
        if c == "%" and depth == 0:
            nl = body.find("\n", i)
            i = len(body) if nl < 0 else nl
            continue
        cur.append(c)
        i += 1
    if "".join(cur).strip():
        rows.append("".join(cur))
    return [r for r in rows if r.strip() and not r.strip().startswith("\\")]


def _count_cells(row: str):
    # ignore \multicolumn spans
    mult = 0
    for m in re.finditer(r"\\multicolumn\{(\d+)\}", row):
        mult += int(m.group(1)) - 1
    depth = 0
    amps = 0
    i = 0
    while i < len(row):
        c = row[i]
        if c == "\\":
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        elif c == "&" and depth == 0:
            amps += 1
        i += 1
    return amps + 1 + mult


# Multi-letter unit tokens that are unambiguous enough to audit (and, for the
# safe subset in repair.py, auto-upright). Single-letter units (g, m, s, A, K,
# N, J, W, V) are deliberately excluded: they collide with common variables.
UNIT_TOKENS = ("kg", "mg", "cm", "mm", "km", "ms", "Hz", "kHz", "MHz",
               "mol", "Pa", "kPa", "MPa", "mA", "mV", "kV")
MATH_ENV_NAMES = ("equation", "align", "gather", "multline", "flalign", "alignat")
# Nested alignment environments legally contain `&` inside equation/gather/
# multline, so they must not trigger a "misplaced alignment tab" finding.
NESTED_ALIGN_RX = re.compile(
    r"\\begin\{(aligned|alignedat|array|matrix|pmatrix|bmatrix|Bmatrix|vmatrix|"
    r"Vmatrix|cases|split|gathered|smallmatrix)\}")


def _math_segments(code: str):
    """Return (absolute_start, inner_text) for display, env and inline math.

    Display forms are consumed first so that `$$` does not desynchronise the
    single-`$` pairing for the rest of the file.
    """
    segs = []
    covered = [False] * (len(code) + 1)

    def mark(lo, hi):
        for i in range(max(0, lo), min(len(covered), hi)):
            covered[i] = True

    for m in re.finditer(r"\$\$(.+?)\$\$", code, re.S):
        segs.append((m.start(1), m.group(1)))
        mark(m.start(), m.end())
    for m in re.finditer(r"\\\[(.*?)\\\]", code, re.S):
        segs.append((m.start(1), m.group(1)))
        mark(m.start(), m.end())
    env_alt = "|".join(re.escape(e) for e in MATH_ENV_NAMES)
    for m in re.finditer(r"\\begin\{(" + env_alt + r")(\*?)\}(.*?)\\end\{\1\2\}", code, re.S):
        segs.append((m.start(3), m.group(3)))
        mark(m.start(), m.end())
    work = "".join(" " if covered[i] else code[i] for i in range(len(code)))
    for m in re.finditer(r"(?<!\\)\$(.+?)(?<!\\)\$", work, re.S):
        segs.append((m.start(1), code[m.start(1):m.end(1)]))
    return segs


def _audit_math(text: str, p: Path, project: Path):
    """Structural math audit: delimiters, alignment, numbering/references,
    sub/superscripts, units and deprecated constructs.

    Each issue carries kind/severity/message/suggestion/line so both the result
    JSON and the change planner can act on it. Symbol *meaning* is never changed
    silently; unsafe cases are reported only.
    """
    out = []
    rel = util.safe_rel(p, project)
    code = "\n".join(
        util.strip_comments(util.blank_urls(util.blank_inline_verbatim(l)))
        for l in text.split("\n"))

    def add(kind, pos, message, suggestion, severity="warning", **extra):
        item = {"kind": kind, "file": rel, "line": _line(code, max(pos, 0)),
                "severity": severity, "message": message, "suggestion": suggestion}
        item.update(extra)
        out.append(item)

    # --- delimiter / environment balance -------------------------------------
    clean = re.sub(r"\\\$", "", code)
    dollars = clean.count("$")
    if dollars % 2 != 0:
        add("math_delimiter_odd", clean.find("$"),
            f"odd number of $ delimiters ({dollars})",
            "pair $ or use \\( \\) / \\[ \\]", "error", count=dollars)
    for open_s, close_s, name in (
            (r"\\\[", r"\\\]", "display \\[ \\]"),
            (r"\\begin\{equation\*?\}", r"\\end\{equation\*?\}", "equation"),
            (r"\\begin\{align\*?\}", r"\\end\{align\*?\}", "align"),
            (r"\\begin\{gather\*?\}", r"\\end\{gather\*?\}", "gather"),
            (r"\\begin\{multline\*?\}", r"\\end\{multline\*?\}", "multline")):
        a = len(re.findall(open_s, code))
        b = len(re.findall(close_s, code))
        if a != b:
            add("math_env_unbalanced", 0, f"unbalanced {name}: begin={a} end={b}",
                f"补齐 {name} 的 begin/end", "error", open=a, close=b)
    if len(re.findall(r"\\left\b", code)) != len(re.findall(r"\\right\b", code)):
        add("left_right_unbalanced", code.find("\\left"),
            "unbalanced \\left/\\right", "配对 \\left 与 \\right", "error")

    # --- deprecated constructs ----------------------------------------------
    for m in re.finditer(r"\$\$(.+?)\$\$", code, re.S):
        add("deprecated_dollar_display", m.start(), "$$...$$ display math is deprecated",
            "use \\[...\\] or the equation environment")
    for m in re.finditer(r"\\begin\{eqnarray(\*?)\}", code):
        add("deprecated_eqnarray", m.start(), "eqnarray is deprecated",
            "use align/align*")
    for m in re.finditer(r"\\over\b", code):
        add("deprecated_over", m.start(), "\\over is deprecated",
            "use \\frac{numerator}{denominator}")

    # --- numbering, labels and alignment ------------------------------------
    env_rx = re.compile(r"\\begin\{(" + "|".join(MATH_ENV_NAMES) + r")(\*?)\}(.*?)"
                        r"\\end\{\1\2\}", re.S)
    for m in env_rx.finditer(code):
        env, star, body = m.group(1), m.group(2), m.group(3)
        bstart = m.start(3)
        if not star and "\\label{" not in body:
            add("numbered_equation_without_label", bstart,
                f"{env} is numbered but has no \\label, so it cannot be referenced",
                "add \\label{eq:...} and cite it with \\eqref", "info")
        if star and "\\label{" in body:
            add("label_in_starred_math", bstart,
                f"{env}* is unnumbered; \\label has no stable number",
                "use a numbered environment or drop the label")
        for lm in re.finditer(r"\\label\{[^}]*\}", body):
            row = body[body.rfind("\n", 0, lm.start()) + 1: body.find("\n", lm.end())
                        if body.find("\n", lm.end()) >= 0 else len(body)]
            if re.search(r"\\(nonumber|notag)\b", row):
                add("label_on_unnumbered_row", bstart + lm.start(),
                    "\\label shares a row with \\nonumber/\\notag",
                    "move the label to a numbered row")
        if env in ("align", "flalign", "alignat") and body.count("\\\\") >= 1 and "&" not in body:
            add("align_without_alignment", bstart,
                f"{env} has multiple rows but no & alignment point",
                "put & at the relation (e.g. =) to align rows", "info")
        if (env in ("gather", "equation", "multline")
                and re.search(r"(?<![\\])&", body)
                and not NESTED_ALIGN_RX.search(body)):
            add("misplaced_alignment_tab", bstart,
                f"{env} does not allow & alignment tabs outside a nested alignment env",
                "use align/aligned when row alignment is needed", "error")

    # --- sub/superscripts ---------------------------------------------------
    for m in re.finditer(r"(?<![\\\w])([A-Za-z0-9}])\s*([_^])\s*(?:\{[^{}]*\}|[A-Za-z0-9])\s*([_^])", code):
        if m.group(2) == m.group(3):
            add("double_script", m.start(),
                f"repeated {m.group(2)} script (Double sub/superscript)",
                "combine into a single group, e.g. x_{a,b} or x^{a+b}", "error")
    for m in re.finditer(r"(?<![\\\w])([A-Za-z0-9})])\s*([_^])(\d{2,})(?![\d}])", code):
        add("script_multidigit_unbraced", m.start(2),
            f"{m.group(2)}{m.group(3)} without braces binds only the first digit",
            f"write {m.group(2)}{{{m.group(3)}}}")

    # --- units: numbers followed by a unit must be upright ------------------
    for seg_start, seg in _math_segments(code):
        for m in re.finditer(r"(?<![\w.\\{])(\d+(?:\.\d+)?)\s*(" +
                             "|".join(UNIT_TOKENS) + r")\b", seg):
            prefix = seg[max(0, m.start() - 12):m.start()]
            if re.search(r"\\(?:mathrm|text|operatorname|si|unit|qty)\s*\{[^}]*$", prefix):
                continue
            add("unit_not_upright", seg_start + m.start(),
                f"unit '{m.group(2)}' after a number is not upright",
                f"use {m.group(1)}\\,\\mathrm{{{m.group(2)}}} or \\si{{{m.group(2)}}}",
                unit=m.group(2), number=m.group(1))

    return out


def _brace_counts(text: str):
    """Count unescaped braces; `\\{` / `\\}` are literals (e.g. `\\left\\{...\\right.`)."""
    o = c = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            o += 1
        elif ch == "}":
            c += 1
        i += 1
    return o, c


def _audit_structure(text: str, p: Path, project: Path, is_main: bool = False):
    out = []
    o, c = _brace_counts(text)
    if o != c:
        out.append({"file": util.safe_rel(p, project), "issue": "brace count differs",
                    "open": o, "close": c})
    if "\\begin{document}" in text and "\\end{document}" not in text:
        out.append({"file": util.safe_rel(p, project), "issue": "missing \\end{document}"})
    # Only the main file needs \documentclass; included chapter/section files must not
    # be flagged for lacking it.
    if is_main and "\\documentclass" not in text and main_has_doc(text):
        out.append({"file": util.safe_rel(p, project), "issue": "missing \\documentclass"})
    return out


def main_has_doc(text: str) -> bool:
    return "\\begin{document}" in text or "\\section" in text


def _audit_specials(text: str, p: Path, project: Path):
    out = []
    in_verb = False
    env_stack = []
    table_envs = {"tabular", "tabular*", "tabularx", "longtable", "array", "matrix",
                  "pmatrix", "bmatrix", "Bmatrix", "vmatrix", "Vmatrix", "cases"}
    math_envs = {"equation", "equation*", "displaymath", "math", "align", "align*",
                 "alignat", "alignat*", "gather", "gather*", "multline", "multline*",
                 "eqnarray", "eqnarray*", "split", "aligned", "alignedat", "gathered",
                 "cases", "array", "matrix", "pmatrix", "bmatrix", "Bmatrix",
                 "vmatrix", "Vmatrix", "smallmatrix"}
    seen = set()
    for i, line in enumerate(text.split("\n"), 1):
        if re.search(r"\\begin\{(verbatim|lstlisting|minted)\}", line):
            in_verb = True
            continue
        if re.search(r"\\end\{(verbatim|lstlisting|minted)\}", line):
            in_verb = False
            continue
        if in_verb:
            continue
        # update environment context (begin on this line counts as inside)
        begun_here = []
        for m in re.finditer(r"\\(begin|end)\{([^}]+)\}", line):
            if m.group(1) == "begin":
                env_stack.append(m.group(2))
                begun_here.append(m.group(2))
            else:
                for k in range(len(env_stack) - 1, -1, -1):
                    if env_stack[k] == m.group(2):
                        del env_stack[k:]
                        break
        # A one-line \begin{equation}...\end{equation} is popped again above, so
        # also treat environments opened on this line as active for the line.
        inside_table = (any(e in table_envs for e in env_stack)
                        or any(e in table_envs for e in begun_here))
        inside_math_env = (any(e in math_envs for e in env_stack)
                           or any(e in math_envs for e in begun_here))
        # URLs and inline verbatim are verbatim-like: `_`, `%`, `#` inside them are
        # not errors. Blank them *before* comment stripping, because a `%` inside
        # them would otherwise be mistaken for a comment start.
        pre = util.blank_urls(util.blank_inline_verbatim(line))
        code = util.strip_comments(pre)
        if re.match(r"\s*\\(usepackage|documentclass|newcommand|renewcommand|label|ref|cite|input|include)\b", code):
            continue
        scan = code
        # likely unescaped percent: a digit/space immediately followed by %
        if not line.lstrip().startswith("%"):
            pm = re.search(r"(?<=\d)\s*%", scan)
            if pm:
                key = (i, "%")
                if key not in seen:
                    seen.add(key)
                    out.append({"file": util.safe_rel(p, project), "line": i, "char": "%",
                                "context": util.trim(line.strip(), 80),
                                "note": "likely unescaped percent; LaTeX treats % as a comment"})
        segs = re.split(r"(\$[^$]*\$|\\\([^)]*\\\)|\\\[.*?\\\])", scan)
        for j, seg in enumerate(segs):
            if seg.startswith("$") or seg.startswith("\\(") or seg.startswith("\\["):
                continue
            chars = ["#"]
            if not inside_math_env:
                # `_` (subscript) is legal inside math environments; only flag it
                # in running text / table cells outside `$...$`.
                chars.append("_")
            if not inside_table and not inside_math_env:
                chars.append("&")
            for ch in chars:
                # `#1`..`#9` and `##` are macro parameters, not stray characters
                if ch == "#":
                    rx = r"(?<!\\)#(?![0-9#])"
                else:
                    rx = r"(?<!\\)" + re.escape(ch)
                matches = list(re.finditer(rx, seg))
                if not matches:
                    continue
                key = (i, ch)
                if key in seen:
                    continue
                seen.add(key)
                m = matches[0]
                ctx = seg[max(0, m.start() - 20):m.start() + 20]
                out.append({"file": util.safe_rel(p, project), "line": i, "char": ch,
                            "count": len(matches),
                            "context": util.trim(ctx, 80),
                            "note": "possible unescaped special char outside math/table"})
    return out[:100]


def _audit_environments(text: str, p: Path, project: Path):
    issues = []
    stack = []
    for m in re.finditer(r"\\(begin|end)\{([^}]+)\}", text):
        kind, env = m.group(1), m.group(2)
        ln = _line(text, m.start())
        if env in ("verbatim", "lstlisting", "minted"):
            continue
        if kind == "begin":
            stack.append((env, ln))
        else:
            if not stack:
                issues.append({"file": util.safe_rel(p, project), "line": ln,
                               "issue": f"\\end{{{env}}} without matching begin"})
            elif stack[-1][0] != env:
                issues.append({"file": util.safe_rel(p, project), "line": ln,
                               "issue": f"\\end{{{env}}} does not match \\begin{{{stack[-1][0]}}} (line {stack[-1][1]})"})
                # pop until match if exists
                for k in range(len(stack) - 1, -1, -1):
                    if stack[k][0] == env:
                        del stack[k:]
                        break
            else:
                stack.pop()
    for env, ln in stack:
        issues.append({"file": util.safe_rel(p, project), "line": ln,
                       "issue": f"\\begin{{{env}}} not closed"})
    return issues


def _audit_template(text: str, project: Path) -> dict:
    out = {"documentclass": None, "fields": {}, "missing": [], "notes": [],
           "class_file": None, "class_version": None, "provides_class": None,
           "resolved_class_file": None}
    if not text:
        return out
    m = re.search(r"\\documentclass(?:\[([^\]]*)\])?\{([^}]+)\}", text)
    if m:
        out["documentclass"] = {"options": m.group(1) or "", "class": m.group(2)}
    cls_name = out.get("documentclass", {}).get("class") if out.get("documentclass") else None
    checks = {
        "title": r"\\title\s*\{",
        "author": r"\\author\s*\{",
        "maketitle": r"\\maketitle\b",
        "abstract": r"\\begin\{abstract\}",
        "keywords": r"\\(keywords|keyword)\b|(?i)keywords\s*:",
        "date": r"\\date\s*\{",
    }
    for name, rx in checks.items():
        out["fields"][name] = bool(re.search(rx, text))
    standard = {"article", "report", "book", "letter", "memoir",
                "scrartcl", "scrreprt", "scrbook"}
    has_maketitle = out["fields"]["maketitle"]
    class_file = None
    class_hints = []
    if cls_name:
        for p in project.rglob(cls_name + ".cls"):
            try:
                ct = util.read_text(p)
            except Exception:
                continue
            class_file = util.safe_rel(p, project)
            mp = re.search(r"\\ProvidesClass\s*\{[^}]*\}(?:\[([^\]]*)\])?", ct)
            if mp:
                out["provides_class"] = mp.group(0)
                out["class_version"] = mp.group(1)
            if re.search(r"\\newcommand\{\\keywords\}|\\def\\keywords", ct):
                class_hints.append("keywords")
            break
    out["class_file"] = class_file
    # Standard classes (article/report/...) are not in the project tree. Resolve the
    # class file via kpsewhich when available so its real version is recorded. This
    # never sets `class_file`, so the required-field policy above is unchanged.
    if cls_name and not class_file and util.which("kpsewhich"):
        try:
            r = util.run(["kpsewhich", cls_name + ".cls"], timeout=15)
            hit = (r.get("stdout") or "").strip().splitlines()
            if hit and Path(hit[0]).exists():
                out["resolved_class_file"] = hit[0]
                ct = util.read_text(Path(hit[0]), limit=4000)
                mp = re.search(r"\\ProvidesClass\s*\{[^}]*\}(?:\[([^\]]*)\])?", ct)
                if mp:
                    out["class_version"] = mp.group(1)
                    out["provides_class"] = mp.group(0)
        except Exception:
            pass
    out["class_required_hints"] = class_hints
    # Required fields: a plain article/report is not a template; its title block is
    # only required when \maketitle is used. A custom/local class is treated as a
    # template and checked more strictly.
    if class_file or (cls_name and cls_name not in standard):
        required = ["title", "author", "maketitle", "abstract", "keywords", "date"]
    elif cls_name in standard:
        required = ["title", "author"] if has_maketitle else []
    else:
        required = ["title", "author"] if has_maketitle else []
    for r in class_hints:
        if r not in required:
            required.append(r)
    out["required"] = required
    out["missing"] = [f for f in required if not out["fields"].get(f, False)]
    return out

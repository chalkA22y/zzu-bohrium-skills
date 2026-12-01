"""Deterministic, explainable LaTeX repair rules with a full change ledger."""
from __future__ import annotations

import difflib
import re
import shutil
from pathlib import Path

from . import util

COMMAND_PACKAGE = {
    "toprule": "booktabs", "midrule": "booktabs", "bottomrule": "booktabs",
    "cmidrule": "booktabs", "addlinespace": "booktabs",
    "multirow": "multirow", "makecell": "makecell", "thead": "makecell",
    "checkmark": "amssymb", "mathbb": "amssymb", "mathfrak": "amssymb",
    "boldsymbol": "amsmath", "bm": "bm", "text": "amsmath", "dfrac": "amsmath",
    "tfrac": "amsmath", "DeclareMathOperator": "amsmath", "operatorname": "amsmath",
    "SI": "siunitx", "si": "siunitx", "num": "siunitx", "qty": "siunitx",
    "ang": "siunitx", "unit": "siunitx", "sisetup": "siunitx",
    "cref": "cleveref", "Cref": "cleveref",
    "autoref": "hyperref", "href": "hyperref", "url": "hyperref",
    "textcolor": "xcolor", "color": "xcolor", "definecolor": "xcolor",
    "includegraphics": "graphicx", "rotatebox": "graphicx", "resizebox": "graphicx",
    "scalebox": "graphicx",
    "captionsetup": "caption", "captionof": "caption",
    "FloatBarrier": "placeins", "subfloat": "subfig",
    "tikz": "tikz", "draw": "tikz", "node": "tikz",
    "todo": "todonotes", "missingfigure": "todonotes",
    "lstinline": "listings", "lstinputlisting": "listings",
    "setlength": None, "textbf": None, "textit": None, "emph": None,
    "cite": None, "citep": "natbib", "citet": "natbib",
    "parencite": "biblatex", "textcite": "biblatex",
    "newcolumntype": "array", "tabularx": "tabularx", "X": None,
    "frac": None, "sqrt": None, "left": None, "right": None,
}

UNICODE_MAP = {
    "\u2018": "`", "\u2019": "'", "\u201c": "``", "\u201d": "''",
    "\u2013": "--", "\u2014": "---", "\u2026": "\\ldots{}",
    "\u00a0": "~", "\u00ad": "", "\u2212": "$-$",
    "\u00d7": "$\\times$", "\u00f7": "$\\div$", "\u00b1": "$\\pm$",
    "\u2264": "$\\leq$", "\u2265": "$\\geq$", "\u2260": "$\\neq$",
    "\u2248": "$\\approx$", "\u2192": "$\\rightarrow$", "\u2190": "$\\leftarrow$",
    "\u221e": "$\\infty$", "\u00b5": "$\\mu$", "\u00b0": "$^{\\circ}$",
    "\u03b1": "$\\alpha$", "\u03b2": "$\\beta$", "\u03b3": "$\\gamma$",
    "\u03b4": "$\\delta$", "\u03b5": "$\\epsilon$", "\u03b8": "$\\theta$",
    "\u03bb": "$\\lambda$", "\u03bc": "\\ensuremath{\\mu}", "\u03c0": "$\\pi$",
    "\u03c3": "$\\sigma$", "\u03c6": "$\\phi$", "\u03c9": "$\\omega$",
    "\u0394": "$\\Delta$", "\u03a3": "$\\Sigma$", "\u03a9": "$\\Omega$",
}


class Ledger:
    def __init__(self):
        self.changes = []
        self.rejected = []
        self.manual = []

    def add(self, **kw):
        kw.setdefault("confidence", "high")
        kw.setdefault("safe", True)
        kw["id"] = f"C{len(self.changes) + 1:04d}"
        self.changes.append(kw)

    def note_manual(self, **kw):
        kw["kind"] = "manual_review"
        key = (kw.get("category"), kw.get("file"), kw.get("line"),
               kw.get("message"), kw.get("reason"))
        for m in self.manual:
            if (m.get("category"), m.get("file"), m.get("line"),
                    m.get("message"), m.get("reason")) == key:
                return
        self.manual.append(kw)


def read_sources(project: Path):
    out = {}
    for p in project.rglob("*"):
        if p.is_file() and not p.is_symlink() and p.suffix.lower() in (".tex", ".ltx", ".bib"):
            try:
                out[p] = util.read_text(p)
            except Exception:
                pass
    return out


def write_sources(sources):
    for p, t in sources.items():
        util.write_text(p, t)


def normalize_all(sources, ledger: Ledger, round_no: int):
    for p, text in list(sources.items()):
        new = text
        if new.startswith("\ufeff"):
            new = new.lstrip("\ufeff")
            ledger.add(rule="strip_bom", category="encoding", file=str(p), line=1,
                       before="<BOM>", after="", evidence="UTF-8 BOM at file start",
                       round=round_no)
        if "\r\n" in new or "\r" in new:
            new = new.replace("\r\n", "\n").replace("\r", "\n")
            ledger.add(rule="normalize_newlines", category="encoding", file=str(p), line=1,
                       before="CRLF/CR", after="LF", evidence="mixed line endings",
                       round=round_no)
        sources[p] = new
    return sources


def unicode_fix(sources, ledger: Ledger, round_no: int):
    for p, text in list(sources.items()):
        if p.suffix.lower() not in (".tex", ".ltx"):
            continue
        changed = []
        new = text
        for ch, rep in UNICODE_MAP.items():
            if ch in new:
                cnt = new.count(ch)
                new = new.replace(ch, rep)
                changed.append((ch, rep, cnt))
        if changed:
            first = changed[0]
            for ch, rep, cnt in changed:
                ledger.add(rule="unicode_to_latex", category="encoding", file=str(p),
                           line=_find_line(text, ch), before=ch, after=rep,
                           evidence=f"Unicode U+{ord(ch):04X} x{cnt}; engine-safe replacement",
                           round=round_no)
            sources[p] = new
    return sources


def _find_line(text: str, needle: str) -> int:
    idx = text.find(needle)
    if idx < 0:
        return 1
    return text.count("\n", 0, idx) + 1


def ensure_packages(sources, main: Path, packages, ledger: Ledger, round_no: int):
    text = sources.get(main)
    if text is None:
        return sources
    lines = text.split("\n")
    inserted = 0
    existing = set(re.findall(r"\\(?:usepackage|RequirePackage)(?:\[[^\]]*\])?\{([^}]*)\}", text))
    existing = {x.strip() for group in existing for x in group.split(",")}
    last_use = -1
    for i, line in enumerate(lines):
        if re.match(r"\s*\\(?:usepackage|RequirePackage|documentclass)\b", line):
            last_use = i
    for pkg in packages:
        if not pkg or pkg in existing:
            continue
        insert_at = last_use + 1 if last_use >= 0 else 0
        lines.insert(insert_at, f"\\usepackage{{{pkg}}}")
        last_use = insert_at
        existing.add(pkg)
        inserted += 1
        ledger.add(rule="add_package", category="undefined_control_sequence",
                   file=str(main), line=insert_at + 1, before="", after=f"\\usepackage{{{pkg}}}",
                   evidence=f"command requiring package '{pkg}' was undefined; package mapping",
                   round=round_no, confidence="high")
    if inserted:
        sources[main] = "\n".join(lines)
    return sources


def fix_from_errors(sources, project: Path, main: Path, compile_result, input_root: Path,
                    ledger: Ledger, round_no: int):
    errs = compile_result.get("errors", [])
    pkg_needed = []
    for e in errs:
        cat = e.get("category")
        msg = (e.get("message") or "") + " " + (e.get("detail") or "") + " " + (e.get("raw") or "")
        # undefined control sequence -> package
        if cat == "undefined_control_sequence":
            cmds = re.findall(r"\\([A-Za-z@]+)", msg)
            for c in cmds:
                pkg = COMMAND_PACKAGE.get(c)
                if pkg:
                    pkg_needed.append(pkg)
            if not any(COMMAND_PACKAGE.get(c) for c in cmds):
                ledger.note_manual(category=cat, file=e.get("file"), line=e.get("line"),
                                   message=e.get("message"), reason="unknown command; no safe mapping",
                                   suggestion=e.get("suggestion"))
        # unclosed environment
        if cat == "unclosed_environment":
            m = re.search(r"\\begin\{([^}]+)\} on input line (\d+) ended by \\end\{([^}]+)\}", msg)
            if m:
                env, ln, got = m.group(1), int(m.group(2)), m.group(3)
                target = _resolve_file(project, main, e.get("file"))
                _insert_end_env(sources, target, env, ledger, round_no, e, ln, got)
            elif "ended by \\end{document}" in msg:
                m2 = re.search(r"\\begin\{([^}]+)\}", msg)
                if m2:
                    _insert_end_env(sources, main, m2.group(1), ledger, round_no, e, None, "document")
        if cat == "missing_package":
            for name in re.findall(r"([^`'\"\s]+\.(?:sty|cls))", msg):
                ledger.note_manual(category="missing_package", file=name,
                                   message=f"package/class {name} not found",
                                   reason="not bundled; the pipeline does not fabricate packages",
                                   suggestion="install the official TeX package or vendor the .sty/.cls")
        if cat == "missing_file":
            _fix_missing_file(sources, project, main, e, input_root, ledger, round_no)
        # categories with no safe automatic repair -> explicit human-review entry
        if cat in ("brace", "capacity", "package_error", "template_error", "other"):
            ledger.note_manual(category=cat, file=e.get("file"), line=e.get("line"),
                               message=e.get("message"),
                               reason="no safe automatic repair for this error class",
                               suggestion=e.get("suggestion"))
        if cat == "math":
            low = msg.lower()
            if ("double sub" in low or "double sup" in low
                    or "bad math environment" in low):
                ledger.note_manual(category="math", file=e.get("file"), line=e.get("line"),
                                   message=e.get("message"),
                                   reason="symbol-level math repair would change meaning",
                                   suggestion=e.get("suggestion"))
        # targeted escaping on reported line
        if e.get("line"):
            target = _resolve_file(project, main, e.get("file") or main.name)
            _targeted_escape(sources, target, int(e["line"]), cat, msg, ledger, round_no, e)
    if pkg_needed:
        ensure_packages(sources, main, sorted(set(pkg_needed)), ledger, round_no)
    # ensure end{document}
    text = sources.get(main, "")
    if "\\begin{document}" in text and "\\end{document}" not in text:
        sources[main] = text.rstrip() + "\n\\end{document}\n"
        ledger.add(rule="append_end_document", category="unclosed_environment",
                   file=str(main), line=text.count("\n") + 1, before="",
                   after="\\end{document}", evidence="main file missing \\end{document}",
                   round=round_no, confidence="high")
    return sources


def _source_key(sources, target):
    """Map a resolved/inferred path (possibly without .tex extension) to a loaded source key."""
    if target in sources:
        return target
    for ext in (".tex", ".ltx"):
        cand = target if target.suffix.lower() in (".tex", ".ltx") else target.with_suffix(ext)
        if cand in sources:
            return cand
    for k in sources:
        if k.name == target.name or k.stem == target.name or str(k).endswith(str(target)):
            return k
    return None


def _resolve_file(project: Path, main: Path, f):
    if not f:
        return main
    f = f.strip().lstrip("./")
    p = project / f
    candidates = [p]
    if p.suffix.lower() not in (".tex", ".ltx", ".bib", ".sty", ".cls"):
        candidates += [p.with_suffix(".tex"), p.with_suffix(".ltx")]
    for cand in candidates:
        if cand.exists() and cand.is_file():
            return cand
    # TeX may report relative to cwd, with or without extension
    base = Path(f).name
    bases = [base] + ([base + ".tex", base + ".ltx"] if "." not in base else [])
    for b in bases:
        cand = main.parent / b
        if cand.exists():
            return cand
        for q in project.rglob(b):
            if q.is_file():
                return q
    return main


def _insert_end_env(sources, target: Path, env: str, ledger, round_no, e, begin_line, got):
    key = _source_key(sources, target)
    if key is None:
        return
    target = key
    text = sources.get(target)
    if text is None:
        return
    lines = text.split("\n")
    if got and got != "document":
        # replace mismatched \end{got} that closed env
        for i in range(len(lines) - 1, -1, -1):
            if re.search(r"\\end\{" + re.escape(got) + r"\}", lines[i]):
                before = lines[i]
                lines[i] = re.sub(r"\\end\{" + re.escape(got) + r"\}", r"\\end{" + env + "}", lines[i])
                sources[target] = "\n".join(lines)
                ledger.add(rule="fix_end_environment", category="unclosed_environment",
                           file=str(target), line=i + 1, before=before, after=lines[i],
                           evidence=f"\\begin{{{env}}} ended by \\end{{{got}}}",
                           round=round_no, confidence="high")
                return
    for i in range(len(lines) - 1, -1, -1):
        if re.search(r"\\end\{document\}", lines[i]):
            lines.insert(i, f"\\end{{{env}}}")
            sources[target] = "\n".join(lines)
            ledger.add(rule="insert_end_environment", category="unclosed_environment",
                       file=str(target), line=i + 1, before="", after=f"\\end{{{env}}}",
                       evidence=f"environment '{env}' unclosed (begin line {begin_line})",
                       round=round_no, confidence="medium")
            return
    lines.append(f"\\end{{{env}}}")
    sources[target] = "\n".join(lines)
    ledger.add(rule="insert_end_environment", category="unclosed_environment",
               file=str(target), line=len(lines), before="", after=f"\\end{{{env}}}",
               evidence="environment unclosed at EOF", round=round_no, confidence="medium")


def _fix_missing_file(sources, project: Path, main: Path, e, input_root: Path, ledger, round_no):
    msg = (e.get("message") or "") + " " + (e.get("raw") or "")
    names = re.findall(r"File [`'\"]([^`'\"]+)[`'\"] not found", msg)
    names += re.findall(r"`([^`']+\.(?:png|jpg|jpeg|pdf|eps|bib|bbl))' not found", msg)
    names += re.findall(r"(?:file|File)\s+[`'\"]([^`'\"]+\.(?:png|jpg|jpeg|pdf|eps|bib|bbl))[`'\"]", msg)
    for name in names:
        if name.endswith((".sty", ".cls")):
            ledger.note_manual(category="missing_package", file=name,
                               message=f"package/class {name} not found",
                               reason="not bundled; cannot fabricate a package",
                               suggestion="install the TeX package or vendor the official .sty/.cls")
            continue
        base = Path(name).name
        found = None
        for root in (project, input_root):
            for p in root.rglob(base):
                if p.is_file() and not p.is_symlink():
                    found = p
                    break
            if found:
                break
        if found:
            # place next to expected location if a tex dir is known
            target = project / Path(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                shutil.copy2(found, target)
                ledger.add(rule="copy_missing_file", category="missing_file",
                           file=str(target), line=e.get("line") or 1, before="<missing>",
                           after=str(target.relative_to(project)),
                           evidence=f"referenced file '{name}' found as {found.name} in input tree",
                           round=round_no, confidence="high")
        else:
            ledger.note_manual(category="missing_file", file=name,
                               message=f"referenced file '{name}' not found anywhere",
                               reason="cannot fabricate binary/asset", suggestion="provide the asset or fix the path")


def _targeted_escape(sources, target: Path, line_no: int, cat, msg, ledger, round_no, e):
    key = _source_key(sources, target)
    if key is None:
        return
    target = key
    text = sources.get(target)
    if text is None:
        return
    lines = text.split("\n")
    if line_no < 1 or line_no > len(lines):
        return
    line = lines[line_no - 1]
    code = util.strip_comments(line)
    # Never touch lines that are pure commands/environments or verbatim-ish
    if re.search(r"\\(label|ref|eqref|autoref|cref|cite|citep|citet|url|href|usepackage|documentclass|input|include|includegraphics)\b", code):
        return
    # Determine whether this line sits inside a tabular-like environment.
    prefix = "\n".join(lines[:line_no])
    last_begin = max([prefix.rfind("\\begin{" + e + "}") for e in
                      ("tabular", "tabularx", "longtable", "array")] + [-1])
    last_end = max([prefix.rfind("\\end{" + e + "}") for e in
                    ("tabular", "tabularx", "longtable", "array")] + [-1])
    inside_table = last_begin > last_end
    new = line
    changed = False
    if cat in ("missing_dollar", "math") and "_" in code:
        # escape a bare underscore outside math segments
        segs = re.split(r"(\$[^$]*\$|\\\([^)]*\\\)|\\\[.*?\\\])", new)
        for i, seg in enumerate(segs):
            if seg.startswith("$") or seg.startswith("\\(") or seg.startswith("\\["):
                continue
            if "_" in seg:
                segs[i] = re.sub(r"(?<!\\)_", r"\\_", seg)
                changed = True
        new = "".join(segs)
    if cat == "math" and "Extra alignment tab" in msg and "&" in code and not inside_table:
        segs = re.split(r"(\$[^$]*\$)", new)
        for i, seg in enumerate(segs):
            if seg.startswith("$"):
                continue
            if "&" in seg and not re.search(r"\\(multicolumn|begin\{(?:tabular|align)", seg):
                segs[i] = re.sub(r"(?<!\\)&", r"\\&", seg)
                changed = True
        new = "".join(segs)
    if changed and new != line:
        lines[line_no - 1] = new
        sources[target] = "\n".join(lines)
        ledger.add(rule="escape_special_char", category=cat, file=str(target),
                   line=line_no, before=line, after=new,
                   evidence=f"compile error at this line: {util.trim(e.get('message',''),120)}",
                   round=round_no, confidence="medium")


def fix_references(sources, project: Path, ledger: Ledger, round_no: int):
    labels = []
    for p, text in sources.items():
        if p.suffix.lower() not in (".tex", ".ltx"):
            continue
        for m in re.finditer(r"\\label\{([^}]*)\}", text):
            labels.append((m.group(1).strip(), p))
    label_names = sorted({x[0] for x in labels if x[0]})
    bibkeys = []
    for p, text in sources.items():
        if p.suffix.lower() == ".bib":
            for m in re.finditer(r"@\w+\s*\{\s*([^,\s]+)\s*,", text):
                bibkeys.append(m.group(1).strip())
        elif p.suffix.lower() in (".tex", ".ltx"):
            # inline \begin{thebibliography}...\bibitem{key}
            for m in re.finditer(r"\\bibitem(?:\[[^\]]*\])?\{([^}]*)\}", text):
                bibkeys.append(m.group(1).strip())
    # A shipped .bbl resolves \cite even when the .bib is absent (common when a
    # publisher hands over only the bibliography). Do not fuzzy-rewrite those keys.
    if project is not None:
        for bp in project.rglob("*.bbl"):
            try:
                bt = util.read_text(bp)
            except Exception:
                continue
            for m in re.finditer(r"\\bibitem(?:\[[^\]]*\])?\{([^}]*)\}", bt):
                bibkeys.append(m.group(1).strip())
    # fix refs
    for p, text in list(sources.items()):
        if p.suffix.lower() not in (".tex", ".ltx"):
            continue
        new = text
        for m in list(re.finditer(r"\\(ref|eqref|autoref|cref|Cref|pageref|nameref)\{([^}]*)\}", text)):
            key = m.group(2).strip()
            if not key or key in label_names:
                continue
            match = difflib.get_close_matches(key, label_names, n=1, cutoff=0.82)
            if match:
                new = new.replace(m.group(0), m.group(0).replace(key, match[0]))
                ledger.add(rule="fuzzy_fix_reference", category="undefined_reference",
                           file=str(p), line=_find_line(text, m.group(0)), before=m.group(0),
                           after=m.group(0).replace(key, match[0]),
                           evidence=f"ref key '{key}' not defined; closest label '{match[0]}'",
                           round=round_no, confidence="medium")
            else:
                ledger.note_manual(category="undefined_reference", file=str(p),
                                   line=_find_line(text, m.group(0)), message=f"\\{m.group(1)}{{{key}}} undefined",
                                   reason="no close label match", suggestion="confirm intended label")
        # cites
        for m in list(re.finditer(r"\\(cite|citep|citet|parencite|textcite|footcite|autocite)\*?(?:\[[^\]]*\])*\{([^}]*)\}", text)):
            keys = [k.strip() for k in m.group(2).split(",") if k.strip()]
            for key in keys:
                if not key or key in bibkeys:
                    continue
                match = difflib.get_close_matches(key, bibkeys, n=1, cutoff=0.82)
                if match:
                    new = new.replace(key, match[0])
                    ledger.add(rule="fuzzy_fix_citation", category="undefined_citation",
                               file=str(p), line=_find_line(text, m.group(0)), before=key,
                               after=match[0],
                               evidence=f"cite key '{key}' absent from .bib; closest '{match[0]}'",
                               round=round_no, confidence="medium")
                else:
                    ledger.note_manual(category="undefined_citation", file=str(p),
                                       line=_find_line(text, m.group(0)), message=f"citation '{key}' undefined",
                                       reason="no close .bib key", suggestion="add real bib entry or confirm")
        if new != text:
            sources[p] = new
    return sources


UNIT_FIX = ("kg", "mg", "cm", "mm", "km", "ms", "Hz", "kHz", "MHz",
            "mol", "Pa", "kPa", "MPa", "mA", "mV", "kV")
_MATH_ENV_ALT = "equation|align|gather|multline|flalign|alignat"
_NESTED_ALIGN = (r"\\begin\{(aligned|array|matrix|pmatrix|bmatrix|vmatrix|cases|split|"
                 r"gathered|smallmatrix)\}")


def _math_mask(text: str):
    """Boolean mask of positions that lie inside inline/display/env math.

    Display forms (`$$`, `\\[..\\]`, environments) are marked first so a `$$`
    pair does not desynchronise single-`$` pairing for the rest of the file.
    """
    mask = [False] * (len(text) + 1)

    def mark(lo, hi):
        for i in range(max(0, lo), min(len(mask), hi)):
            mask[i] = True

    for m in re.finditer(r"\$\$(.+?)\$\$", text, re.S):
        mark(m.start(), m.end())
    for m in re.finditer(r"\\\[(.*?)\\\]", text, re.S):
        mark(m.start(), m.end())
    for m in re.finditer(r"\\begin\{(" + _MATH_ENV_ALT + r")(\*?)\}(.*?)\\end\{\1\2\}",
                         text, re.S):
        mark(m.start(), m.end())
    covered = list(mask)
    work = "".join(" " if covered[i] else text[i] for i in range(len(text)))
    for m in re.finditer(r"(?<!\\)\$(.+?)(?<!\\)\$", work, re.S):
        mark(m.start(1), m.end(1))
    return mask


def _first_bad_amp_line(text: str):
    """Line of the first illegal & inside equation/gather/multline (0 if none)."""
    for m in re.finditer(r"\\begin\{(?:equation\*?|gather\*?|multline\*?)\}(.*?)"
                         r"\\end\{(?:equation\*?|gather\*?|multline\*?)\}", text, re.S):
        body = m.group(1)
        if re.search(_NESTED_ALIGN, body):
            continue
        am = re.search(r"(?<!\\)&", body)
        if am:
            return text.count("\n", 0, m.start(1) + am.start()) + 1
    return 0


LENGTH_PX_RX = re.compile(r"(?<![\w.])(-?\d+(?:\.\d+)?)\s*px\b")


def fix_length_units(sources, ledger: Ledger, round_no: int = 0):
    """Replace the non-TeX unit `px` with `bp` (1px≈1bp in graphics contexts).

    `px` is never a valid TeX unit and produces "Illegal unit of measure
    (pt inserted)" (seen in real arXiv sources, e.g. `width=360px`). `bp` is the
    standard PostScript point and preserves the intended size closely.
    """
    for p, text in list(sources.items()):
        if p.suffix.lower() not in (".tex", ".ltx") or "px" not in text:
            continue
        m = LENGTH_PX_RX.search(text)
        if not m:
            continue
        new = LENGTH_PX_RX.sub(lambda mm: mm.group(1) + "bp", text)
        ledger.add(rule="replace_px_unit", category="other", file=str(p),
                   line=_find_line(text, m.group(0)), before=m.group(0),
                   after=m.group(1) + "bp",
                   evidence="px is not a TeX unit; bp is the standard equivalent",
                   round=round_no, confidence="high")
        sources[p] = new
    return sources


def fix_shipped_bbl(sources, project: Path, ledger: Ledger, round_no: int = 0):
    """When \\bibliography{X} names a missing X.bib but a shipped X.bbl exists,
    read that real bibliography directly (\\input{X.bbl}) instead of letting a
    bibtex pass fail and produce an empty bibliography. Data is not invented."""
    if project is None:
        return sources
    for p, text in list(sources.items()):
        if p.suffix.lower() not in (".tex", ".ltx"):
            continue
        for m in re.finditer(r"\\bibliography\{([^}]*)\}", text):
            names = [n.strip() for n in m.group(1).split(",") if n.strip()]
            bbls = []
            ok = True
            for n in names:
                bib = project / (n if n.endswith(".bib") else n + ".bib")
                bbl = project / (n if n.endswith(".bbl") else n + ".bbl")
                if bib.exists() or not bbl.exists():
                    ok = False
                    break
                bbls.append(bbl.name)
            if not ok or not bbls:
                continue
            repl = "".join("\\input{" + b + "}" for b in bbls)
            new = text.replace(m.group(0), repl)
            ledger.add(rule="use_shipped_bbl", category="missing_file", file=str(p),
                       line=_find_line(text, m.group(0)), before=m.group(0), after=repl,
                       evidence="\\bibliography names a missing .bib but a shipped .bbl exists; "
                                "read the real bibliography directly",
                       round=round_no, confidence="high")
            sources[p] = new
            text = new
    return sources


def fix_math(sources, main: Path, ledger: Ledger, round_no: int = 0, project: Path | None = None):
    """Safe, explainable math fixes.

    Covers only transformations that cannot change the *meaning* of a formula:
    $$..$$ -> \\[..\\], eqnarray -> align, x^12 -> x^{12}, a bare unit after a
    number -> upright \\mathrm{}, removal of an illegal & inside equation/gather/
    multline (guarded against nested alignment environments), and loading amsmath
    when align/eqref/etc. are used. Symbol/number semantics are never rewritten.
    """
    for p, text in list(sources.items()):
        if p.suffix.lower() not in (".tex", ".ltx"):
            continue
        new = text
        if "$$" in new and re.search(r"\$\$.+?\$\$", new, re.S):
            first = re.search(r"\$\$(.+?)\$\$", new, re.S)
            new = re.sub(r"\$\$(.+?)\$\$", lambda m: "\\[" + m.group(1) + "\\]",
                         new, flags=re.S)
            ledger.add(rule="fix_math_display_delimiters", category="math", file=str(p),
                       line=_find_line(text, "$$"), before=util.trim(first.group(0), 120),
                       after="\\[...\\]",
                       evidence="$$..$$ is deprecated display math; converted to \\[..\\]",
                       round=round_no, confidence="high")
        if re.search(r"\\begin\{eqnarray\*?\}", new):
            for star in ("*", ""):
                new = new.replace("\\begin{eqnarray" + star + "}", "\\begin{align" + star + "}")
                new = new.replace("\\end{eqnarray" + star + "}", "\\end{align" + star + "}")
            ledger.add(rule="fix_eqnarray_env", category="math", file=str(p),
                       line=_find_line(text, "eqnarray"), before="\\begin{eqnarray}",
                       after="\\begin{align}",
                       evidence="eqnarray is deprecated and mis-spaces relations; use align",
                       round=round_no, confidence="high")
        if re.search(r"(?<![\\\w])[A-Za-z0-9})]\s*[_^]\d{2,}(?![\d}])", new):
            before_m = re.search(r"(?<![\\\w])([A-Za-z0-9})])\s*([_^])(\d{2,})(?![\d}])", new)
            new = re.sub(r"(?<![\\\w])([A-Za-z0-9})])\s*([_^])(\d{2,})(?![\d}])",
                         lambda m: m.group(1) + m.group(2) + "{" + m.group(3) + "}", new)
            frag = before_m.group(2) + before_m.group(3)
            ledger.add(rule="brace_multidigit_script", category="math", file=str(p),
                       line=_find_line(text, before_m.group(0)), before=frag,
                       after=before_m.group(2) + "{" + before_m.group(3) + "}",
                       evidence="unbraced multi-digit script binds only the first digit",
                       round=round_no, confidence="high")
        if re.search(r"\\begin\{(?:equation\*?|gather\*?|multline\*?)\}", new):
            bad_line = _first_bad_amp_line(new)

            def strip_amp(m):
                body = m.group(2)
                if re.search(_NESTED_ALIGN, body):
                    return m.group(0)
                return m.group(1) + re.sub(r"(?<!\\)&", "", body) + m.group(3)
            stripped = re.sub(
                r"(\\begin\{(?:equation\*?|gather\*?|multline\*?)\})(.*?)"
                r"(\\end\{(?:equation\*?|gather\*?|multline\*?)\})",
                strip_amp, new, flags=re.S)
            if stripped != new:
                ledger.add(rule="remove_misplaced_alignment_tab", category="math",
                           file=str(p), line=bad_line, before="&", after="(removed)",
                           evidence="alignment tab & is illegal in equation/gather/multline",
                           round=round_no, confidence="high")
                new = stripped
        mask = _math_mask(new)
        unit_rx = re.compile(r"(?<![\w.\\{])(\d+(?:\.\d+)?)\s*(" + "|".join(UNIT_FIX) + r")\b")

        def unit_repl(m):
            if not mask[m.start()]:
                return m.group(0)
            prefix = new[max(0, m.start() - 12):m.start()]
            if re.search(r"\\(?:mathrm|text|operatorname|si|unit|qty)\s*\{[^}]*$", prefix):
                return m.group(0)
            return f"{m.group(1)}\\,\\mathrm{{{m.group(2)}}}"

        fixed_units = unit_rx.sub(unit_repl, new)
        if fixed_units != new:
            first_u = unit_rx.search(new)
            ledger.add(rule="upright_unit", category="math", file=str(p),
                       line=_find_line(text, first_u.group(0)), before=first_u.group(0),
                       after=first_u.group(1) + "\\,\\mathrm{" + first_u.group(2) + "}",
                       evidence="SI units must be upright; variable/unit italic distinction",
                       round=round_no, confidence="medium")
            new = fixed_units
        if new != text:
            sources[p] = new
    # load amsmath when an amsmath-only construct is present but not loaded
    if main is not None and main in sources:
        head = sources[main]
        loaded = bool(re.search(r"\\usepackage(?:\[[^\]]*\])?\{[^}]*\bamsmath\b[^}]*\}", head))
        needs = bool(re.search(r"\\begin\{(?:align|gather|multline|flalign|alignat)\*?\}", head)
                     or re.search(r"\\(?:eqref|operatorname|dfrac|tfrac|boldsymbol|"
                                  r"DeclareMathOperator)\b", head))
        if needs and not loaded:
            sources = ensure_packages(sources, main, ["amsmath"], ledger, round_no)
    return sources


def apply_template_fields(sources, main, values, ledger, round_no=0, project=None):
    """Inject author-supplied template field values, with an explicit source annotation.

    values: {field: {"value": str, "source": "file#L12"}} for title/author/date/
    keywords/abstract. Never invents values; only uses supplied ones.
    """
    text = sources.get(main)
    if text is None or not isinstance(values, dict):
        return sources
    lines = text.split("\n")
    begin = next((i for i, l in enumerate(lines) if "\\begin{document}" in l), None)
    if begin is None:
        return sources

    def insert(idx, line, field, meta):
        lines.insert(idx, line)
        ledger.add(rule="fill_template_field", category="template_error",
                   file=str(main), line=idx + 1, before="", after=line,
                   evidence=f"field '{field}' supplied by {meta.get('source', 'author input')}",
                   round=round_no, confidence="high")

    def has(rx):
        return re.search(rx, text) is not None

    pre_inserts = []
    for field, cmd in (("title", "title"), ("author", "author"), ("date", "date")):
        if field in values and not has(r"\\" + cmd + r"\s*\{"):
            meta = values[field] if isinstance(values[field], dict) else {"value": values[field]}
            pre_inserts.append((f"\\{cmd}{{{meta.get('value', '')}}}", field, meta))
    for line, field, meta in pre_inserts:
        if meta.get("source"):
            line += f" % SRC: {meta['source']}"
        insert(begin, line, field, meta)
        begin += 1
    # maketitle after begin{document}
    if "maketitle" in values and not has(r"\\maketitle\b"):
        meta = values["maketitle"] if isinstance(values["maketitle"], dict) else {"value": ""}
        insert(begin + 1, "\\maketitle", "maketitle", meta)
        begin += 1
    if "abstract" in values and not has(r"\\begin\{abstract\}"):
        meta = values["abstract"] if isinstance(values["abstract"], dict) else {"value": values["abstract"]}
        block = ["\\begin{abstract}", str(meta.get("value", "")), "\\end{abstract}"]
        if meta.get("source"):
            block[0] += f" % SRC: {meta['source']}"
        for k, b in enumerate(block):
            lines.insert(begin + 1 + k, b)
        ledger.add(rule="fill_template_field", category="template_error",
                   file=str(main), line=begin + 2, before="",
                   after="\\begin{abstract}...\\end{abstract}",
                   evidence=f"abstract supplied by {meta.get('source', 'author input')}",
                   round=round_no, confidence="high")
        begin += 3
    if "keywords" in values and not has(r"\\(keywords|keyword)\b") and not has(r"(?i)keywords\s*:"):
        meta = values["keywords"] if isinstance(values["keywords"], dict) else {"value": values["keywords"]}
        class_defines_kw = False
        if project is not None:
            for cp in project.rglob("*.cls"):
                try:
                    if re.search(r"\\(newcommand|def|providecommand)\{?\\keywords", util.read_text(cp)):
                        class_defines_kw = True
                        break
                except Exception:
                    pass
        if class_defines_kw:
            line = "\\keywords{" + str(meta.get("value", "")) + "}"
        else:
            line = "\\noindent\\textbf{Keywords:} " + str(meta.get("value", ""))
        if meta.get("source"):
            line += f" % SRC: {meta['source']}"
        insert(begin + 1, line, "keywords", meta)
    sources[main] = "\n".join(lines)
    return sources

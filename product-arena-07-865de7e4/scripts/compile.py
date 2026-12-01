"""Engine detection, multi-pass compilation and TeX log parsing."""
from __future__ import annotations

import os
import re
import shutil
import time
from pathlib import Path

from . import util

ENGINE_ORDER = ("latexmk", "tectonic", "xelatex", "lualatex", "pdflatex")
ENV_ENGINE = "LATEX_ENGINE"


def detect_engine(project: Path, main: Path | None) -> dict:
    override = os.environ.get(ENV_ENGINE, "").strip()
    candidates = [override] if override else list(ENGINE_ORDER)
    avail = [c for c in candidates if c and util.which(c)]
    doc_hint = ""
    if main and main.exists():
        try:
            head = util.read_text(main, limit=6000)
            m = re.search(r"%!TEX\s+(?:TS-)?program\s*=\s*(\w+)", head, re.I)
            if m:
                doc_hint = m.group(1).lower()
            if re.search(r"\\usepackage(\[[^\]]*\])?\{fontspec\}", head) or \
               re.search(r"\\documentclass(\[[^\]]*\])?\{ctex", head):
                doc_hint = doc_hint or "xelatex"
        except Exception:
            pass
    chosen = None
    if doc_hint in ("xelatex", "lualatex", "pdflatex") and util.which(doc_hint):
        chosen = doc_hint
    if not chosen and doc_hint == "tectonic" and util.which("tectonic"):
        chosen = "tectonic"
    if not chosen and avail:
        # latexmk is a wrapper; prefer it unless doc explicitly asks another engine
        chosen = avail[0]
    versions = {}
    for e in ("latexmk", "tectonic", "xelatex", "lualatex", "pdflatex", "bibtex", "biber"):
        if util.which(e):
            flag = "--version" if e == "tectonic" else "-version"
            r = util.run([e, flag], timeout=20)
            versions[e] = util.trim((r.get("stdout") or "").strip().splitlines()[0]
                                    if (r.get("stdout") or "").strip() else "unknown", 160)
    return {"chosen": chosen, "available": avail, "hint": doc_hint,
            "versions": versions}


def collect_package_versions(project: Path, main: Path | None) -> dict:
    """Resolve the version of every loaded package via kpsewhich when available.

    Honest by construction: when kpsewhich is absent, each package is reported as
    unresolved with a note, never with a guessed version.
    """
    pkgs = set()
    for p in project.rglob("*"):
        if p.is_file() and p.suffix.lower() in (".tex", ".ltx"):
            try:
                t = util.read_text(p, limit=200000)
            except Exception:
                continue
            for m in re.finditer(r"\\(?:usepackage|RequirePackage)(?:\[[^\]]*\])?\{([^}]*)\}", t):
                for x in m.group(1).split(","):
                    if x.strip():
                        pkgs.add(x.strip())
    kpse = util.which("kpsewhich")
    out = {}
    for pkg in sorted(pkgs):
        info = {"resolved": False, "path": None, "version": None, "note": None}
        if kpse:
            r = util.run(["kpsewhich", pkg + ".sty"], timeout=20)
            lines = (r.get("stdout") or "").strip().splitlines()
            path = lines[0].strip() if lines else ""
            if path and Path(path).exists():
                info["resolved"] = True
                info["path"] = path
                try:
                    head = util.read_text(Path(path), limit=4000)
                    mv = re.search(r"\\ProvidesPackage\{[^}]*\}\[([^\]]*)\]", head)
                    if mv:
                        info["version"] = mv.group(1)
                except Exception:
                    pass
        else:
            info["note"] = "kpsewhich not available in this image; version unresolved"
        out[pkg] = info
    return {"resolver": "kpsewhich" if kpse else None, "packages": out}


def collect_font_info(project: Path, main: Path | None) -> dict:
    """Record requested fonts and, when a resolver exists, its match. No guessing."""
    requested = []
    fontspec = False
    for p in project.rglob("*"):
        if p.is_file() and p.suffix.lower() in (".tex", ".ltx"):
            try:
                t = util.read_text(p, limit=200000)
            except Exception:
                continue
            if re.search(r"\\usepackage(?:\[[^\]]*\])?\{fontspec\}", t):
                fontspec = True
            for m in re.finditer(r"\\(?:setmainfont|setsansfont|setmonofont|newfontfamily)"
                                 r"(?:\[[^\]]*\])?\{([^}]*)\}", t):
                requested.append(m.group(1).strip())
    resolver = util.which("fc-match")
    matches = {}
    for name in sorted(set(requested)):
        if resolver:
            r = util.run([resolver, name], timeout=20)
            matches[name] = (r.get("stdout") or "").strip() or None
        else:
            matches[name] = None
    return {"fontspec": fontspec, "requested": sorted(set(requested)),
            "resolver": "fc-match" if resolver else None, "matches": matches,
            "note": None if resolver else
                    "fc-match not available; font family versions are not resolved here"}


def _log_files(project: Path, build: Path, stem: str):
    out = []
    for cand in (build / f"{stem}.log", project / f"{stem}.log",
                 build / "main.log", project / "main.log"):
        if cand.exists() and cand not in out:
            out.append(cand)
    return out


def compile_project(project: Path, main: Path, engine: str, build: Path,
                    timeout=150, max_rounds=3) -> dict:
    # Always start from a clean build directory: a stale PDF/log from an earlier
    # run in the same work dir must never be mistaken for success.
    if build.exists():
        try:
            shutil.rmtree(build)
        except Exception:
            pass
    build.mkdir(parents=True, exist_ok=True)
    stem = main.stem
    mainrel = main.relative_to(project)
    rounds = []
    started = time.time()
    cmd_log = []
    if engine == "latexmk":
        cmd = ["latexmk", "-pdf", "-interaction=nonstopmode", "-file-line-error",
               "-synctex=1", "-outdir=" + str(build), str(mainrel)]
        r = util.run(cmd, cwd=project, timeout=timeout)
        rounds.append(r)
        cmd_log.append(r["cmd"])
        build.mkdir(parents=True, exist_ok=True)
        # latexmk may put pdf in build
        pdf = build / f"{stem}.pdf"
        if not pdf.exists():
            pdf = project / f"{stem}.pdf"
    elif engine == "tectonic":
        cmd = ["tectonic", "-X", "compile", str(mainrel),
               "--outdir", str(build), "--keep-logs", "--keep-intermediates"]
        r = util.run(cmd, cwd=project, timeout=timeout)
        rounds.append(r)
        cmd_log.append(r["cmd"])
        pdf = build / f"{stem}.pdf"
    else:
        for i in range(max_rounds):
            cmd = [engine, "-interaction=nonstopmode", "-file-line-error",
                   "-synctex=1", "-output-directory=" + str(build), str(mainrel)]
            r = util.run(cmd, cwd=project, timeout=timeout)
            rounds.append(r)
            cmd_log.append(r["cmd"])
            aux = build / f"{stem}.aux"
            bib = project / f"{stem}.bib"
            if bib.exists() and i == 0:
                if util.which("biber") and _uses_biber(project, main):
                    rb = util.run(["biber", "--input-directory", str(build),
                                   "-O", str(build), stem], cwd=project, timeout=timeout)
                    rounds.append(rb)
                elif util.which("bibtex"):
                    rb = util.run(["bibtex", stem], cwd=build, timeout=timeout)
                    rounds.append(rb)
            if r["timeout"]:
                break
            # stop early if aux stable and log shows no rerun request
            prev = getattr(compile_project, "_prev_aux", None)
            cur = aux.read_bytes() if aux.exists() else b""
            compile_project._prev_aux = cur
            if i >= 1 and prev == cur:
                break
        pdf = build / f"{stem}.pdf"
        if not pdf.exists():
            pdf = project / f"{stem}.pdf"

    log_text = ""
    logs = []
    for lp in _log_files(project, build, stem):
        try:
            t = util.read_text(lp)
        except Exception:
            continue
        logs.append(str(lp))
        log_text += "\n===== " + str(lp) + " =====\n" + t
    # Also include stdout (tectonic prints diagnostics there)
    stdout_all = "\n".join(r.get("stdout", "") for r in rounds)
    combined = log_text + "\n===== STDOUT =====\n" + stdout_all
    parsed = parse_log(combined)
    # Map extensionless tectonic stems (error: bert:44:) to project source files,
    # then drop a distribution-internal duplicate (e.g. a *.code.tex line) when the
    # same message/line is also attributable to a real project file.
    for e in parsed["errors"]:
        f = e.get("file")
        if f and not Path(f).suffix:
            for ext in (".tex", ".ltx"):
                if (project / (f + ext)).exists():
                    e["file"] = f + ext
                    break
    def _norm_msg(m):
        return (m or "").strip().rstrip(".").lower()

    src_keys = {(_norm_msg(e.get("message")), e.get("line")) for e in parsed["errors"]
                if e.get("file") and (project / e["file"]).exists()}
    parsed["errors"] = [
        e for e in parsed["errors"]
        if not (e.get("file") and
                (".code.tex" in e["file"] or e["file"].startswith("/")) and
                (_norm_msg(e.get("message")), e.get("line")) in src_keys)]
    pdf_exists = bool(pdf and pdf.exists())
    fatal = any(e.get("severity", "error") == "error" for e in parsed["errors"])
    success = pdf_exists and not fatal
    return {
        "engine": engine,
        "commands": cmd_log,
        "rounds": [{"cmd": r["cmd"], "returncode": r["returncode"],
                    "seconds": r["seconds"], "timeout": r["timeout"],
                    "output_tail": util.trim(r.get("stdout", "")[-4000:], 4000)}
                   for r in rounds],
        "round_count": len(rounds),
        "logs": logs,
        "log_text": combined,
        "pdf": str(pdf) if pdf_exists else None,
        "pdf_exists": pdf_exists,
        "success": success,
        "returncodes": [r["returncode"] for r in rounds],
        "seconds": round(time.time() - started, 3),
        "errors": parsed["errors"],
        "warnings": parsed["warnings"],
        "overfull": parsed["overfull"],
        "undefined_refs": parsed["undefined_refs"],
        "undefined_cites": parsed["undefined_cites"],
        "duplicate_labels": parsed["duplicate_labels"],
        "missing_files": parsed["missing_files"],
    }


def _uses_biber(project: Path, main: Path) -> bool:
    try:
        t = util.read_text(main, limit=200000)
    except Exception:
        return False
    if re.search(r"\\usepackage(\[[^\]]*\])?\{biblatex\}", t):
        return True
    for p in project.rglob("*.tex"):
        try:
            if re.search(r"\\usepackage(\[[^\]]*\])?\{biblatex\}", util.read_text(p, limit=100000)):
                return True
        except Exception:
            pass
    return False


ERROR_CATEGORIES = [
    ("missing_package", re.compile(r"File [`'\"]([^`'\"]+\.sty)[`'\"] not found|"
                                   r"File [`'\"]([^`'\"]+\.cls)[`'\"] not found|"
                                   r"Package .*not found", re.I)),
    ("missing_file", re.compile(r"File [`'\"]([^`'\"]+\.(?:png|jpg|jpeg|pdf|eps|bib|bbl|bbx|cbx))[`'\"] not found|"
                                r"Unable to load picture or PDF file|"
                                r"cannot find file|No file .*\.(?:png|jpg|jpeg|pdf|eps)", re.I)),
    ("unclosed_environment", re.compile(r"ended by \\end\{document\}|"
                                        r"\\begin\{([^}]+)\} on input line (\d+) ended by \\end\{([^}]+)\}", re.I)),
    ("missing_dollar", re.compile(r"Missing \$ inserted|Extra \}|Missing \\cr|"
                                  r"Missing number, treated as zero|Display math should end", re.I)),
    ("brace", re.compile(r"Missing \} inserted|Too many \}|Runaway argument|"
                         r"File ended while scanning use of|Unbalanced braces", re.I)),
    ("undefined_control_sequence", re.compile(r"Undefined control sequence|"
                                              r"Undefined control sequence \\", re.I)),
    ("math", re.compile(r"! (?:Double subscript|Double superscript|Bad math environment delimiter|"
                        r"Misplaced alignment tab|Extra alignment tab)", re.I)),
    ("package_error", re.compile(r"Package (\w+) Error|Class (\w+) Error", re.I)),
    ("template_error", re.compile(r"Missing \\begin\{document\}|No \\begin\{document\}|"
                                  r"can be used only in preamble|Missing \\title|"
                                  r"Class .* Error:.*(?:required|missing)", re.I)),
    ("capacity", re.compile(r"TeX capacity exceeded|No room for a new", re.I)),
    ("encoding", re.compile(r"Unicode character|Invalid UTF-?8|inputenc Error|"
                            r"Package inputenc Error", re.I)),
    ("emergency_stop", re.compile(r"Emergency stop|Fatal error occurred", re.I)),
]


def classify(msg: str) -> str:
    for name, rx in ERROR_CATEGORIES:
        if rx.search(msg):
            return name
    if re.search(r"undefined", msg, re.I):
        return "undefined_other"
    return "other"


def _infer_tex_file(lines, idx):
    """Best-effort current .tex/.ltx file for a bare `!` error.

    TeX logs open files with `(main.tex`, `(sections/body` (extension often omitted)
    and close them with `)`. Walking backwards, pair each standalone closing-paren
    line with the preceding open, so an already-closed included file is not mistaken
    for the error's current file. Only .tex/.ltx or path-like opens are returned.
    """
    closes = 0
    open_rx = re.compile(r"\(([^()\s]*[/\\][^()\s]*|[^()\s]+\.[A-Za-z0-9]+)")
    for j in range(idx - 1, max(-1, idx - 800), -1):
        line = lines[j]
        stripped = line.strip()
        if stripped and re.fullmatch(r"\)+", stripped):
            closes += len(stripped)
            continue
        hits = list(open_rx.finditer(line))
        if not hits:
            continue
        token = hits[-1].group(1)
        if closes > 0:
            closes -= 1
            continue
        low = token.lower()
        if low.endswith((".tex", ".ltx")) or ("/" in token or "\\" in token):
            return token
    return None

def _extract_error_blocks(text: str):
    """Return error blocks with message/context; handles file-line-error and ! style."""
    lines = text.splitlines()
    blocks = []
    for i, line in enumerate(lines):
        m = re.match(r"^(?P<file>[^:\n]+?\.(?:tex|ltx|sty|cls|def|cfg|bbx|cbx)):(?P<line>\d+):\s*(?P<msg>.+)$", line)
        if m and not line.startswith("!"):
            ctx = lines[i:i + 8]
            blocks.append({"file": m.group("file"), "line": int(m.group("line")),
                           "message": m.group("msg").strip(), "context": ctx,
                           "raw": "\n".join(ctx), "style": "file-line"})
            continue
        # tectonic stdout form: "error: <stem>:<line>: <message>" (stem has no extension)
        mt = re.match(r"^error:\s*([^:\s]+?):(\d+):\s*(.+)$", line)
        if mt:
            ctx = lines[i:i + 8]
            blocks.append({"file": mt.group(1), "line": int(mt.group(2)),
                           "message": mt.group(3).strip(), "context": ctx,
                           "raw": "\n".join(ctx), "style": "tectonic"})
            continue
        if line.startswith("! "):
            ctx = lines[i:i + 10]
            # find l.NNN context for line number
            lnum = None
            for c in ctx:
                ml = re.match(r"l\.(\d+)\s*(.*)", c)
                if ml:
                    lnum = int(ml.group(1))
                    break
            blocks.append({"file": _infer_tex_file(lines, i), "line": lnum,
                           "message": line[2:].strip(),
                           "context": ctx, "raw": "\n".join(ctx), "style": "bang"})
    # de-duplicate exact duplicates
    seen = set()
    out = []
    for b in blocks:
        key = (b["file"], b["line"], b["message"])
        if key in seen:
            continue
        seen.add(key)
        out.append(b)
    return out


def parse_log(text: str) -> dict:
    errors = []
    warnings = []
    overfull = []
    undefined_refs = []
    undefined_cites = []
    duplicate_labels = []
    missing_files = []

    for b in _extract_error_blocks(text):
        msg = b["message"]
        cat = classify(msg + "\n" + b.get("raw", ""))
        ctx = b.get("context", [])
        # try to locate file/line from context
        f = b.get("file")
        ln = b.get("line")
        if not f:
            for c in ctx:
                mc = re.match(r"^(?:\./)?([^:\s]+\.(?:tex|ltx|sty|cls|def)):(\d+):", c)
                if mc:
                    f, ln = mc.group(1), int(mc.group(2))
                    break
        if not f:
            for c in ctx:
                mc = re.match(r"^\(([^()\s]+\.(?:tex|ltx|sty|cls|def))", c)
                if mc:
                    f = mc.group(1)
                    break
        # extract detail lines
        detail = ""
        for c in ctx[1:]:
            if c.strip() and not c.startswith("l.") and not c.startswith("!"):
                detail = c.strip()
                if len(detail) > 4:
                    break
        suggestion = _suggest(cat, msg + " " + detail)
        errors.append({
            "category": cat,
            "severity": "error",
            "message": msg,
            "detail": util.trim(detail, 300),
            "file": f,
            "line": ln,
            "suggestion": suggestion,
            "raw": util.trim(b.get("raw", ""), 800),
            "context": [util.trim(x, 240) for x in ctx[:6]],
        })
        mm = re.search(r"File [`'\"]([^`'\"]+\.(?:sty|cls))[`'\"] not found", msg + " " + b.get("raw", ""))
        if mm:
            missing_files.append({"file": mm.group(1), "kind": "package",
                                  "error_line": ln})

    for m in re.finditer(r"LaTeX Warning: Reference [`'\"]([^`'\"]+)[`'\"] on page \d+ undefined", text):
        undefined_refs.append(m.group(1))
    for m in re.finditer(r"LaTeX Warning: Citation [`'\"]([^`'\"]+)[`'\"] .*?undefined", text):
        undefined_cites.append(m.group(1))
    for m in re.finditer(r"Package .* Warning: Citation [`'\"]([^`'\"]+)[`'\"] .*?undefined", text):
        undefined_cites.append(m.group(1))
    for m in re.finditer(r"LaTeX Warning: Label [`'\"]([^`'\"]+)[`'\"] multiply defined", text):
        duplicate_labels.append(m.group(1))
    for m in re.finditer(r"LaTeX Warning: There were undefined references", text):
        pass
    for m in re.finditer(r"Overfull \\hbox \(([\d.]+)pt too wide\)[^\n]*(?:paragraph at lines|detected at line)\s*(\d+)(?:--(\d+))?", text):
        overfull.append({"amount_pt": float(m.group(1)), "line_start": int(m.group(2)),
                         "line_end": int(m.group(3)) if m.group(3) else int(m.group(2))})
    for m in re.finditer(r"Overfull \\hbox \(([\d.]+)pt too wide\) in paragraph at lines (\d+)--(\d+)", text):
        overfull.append({"amount_pt": float(m.group(1)), "line_start": int(m.group(2)),
                         "line_end": int(m.group(3))})
    # warnings section (non-error)
    for m in re.finditer(r"(?:LaTeX|Package \w+|Class \w+) Warning: ([^\n]{3,300})", text):
        w = m.group(1).strip()
        if "undefined" in w.lower() and ("reference" in w.lower() or "citation" in w.lower()):
            continue
        warnings.append({"message": util.trim(w, 300), "kind": _warn_kind(w)})
    # de-dup
    def dedup(seq):
        seen, out = set(), []
        for x in seq:
            k = json_key(x)
            if k in seen:
                continue
            seen.add(k)
            out.append(x)
        return out
    return {
        "errors": dedup(errors),
        "warnings": dedup(warnings)[:200],
        "overfull": dedup(overfull),
        "undefined_refs": sorted(set(undefined_refs)),
        "undefined_cites": sorted(set(undefined_cites)),
        "duplicate_labels": sorted(set(duplicate_labels)),
        "missing_files": dedup(missing_files),
    }


def json_key(x):
    if isinstance(x, dict):
        return tuple(sorted((k, str(v)) for k, v in x.items() if k in
                            ("file", "line", "message", "kind", "amount_pt", "line_start")))
    return str(x)


def _warn_kind(w: str) -> str:
    low = w.lower()
    if "overfull" in low:
        return "overfull"
    if "underfull" in low:
        return "underfull"
    if "font" in low:
        return "font"
    if "hyperref" in low:
        return "hyperref"
    return "warning"


def _suggest(cat: str, text: str) -> str:
    table = {
        "missing_package": "宏包未安装或未随工程提供；检查 TeX 发行版/模板依赖，或在导言区替换为已提供的等价宏包。",
        "missing_file": "缺失被 \\input/\\include/\\includegraphics 引用的文件；按同名文件在输入树中查找并修正相对路径。",
        "unclosed_environment": "环境未闭合或 \\end 名称不匹配；在 \\end{document} 前补齐对应 \\end{...}。",
        "missing_dollar": "数学模式定界符不配对或多出 $/\u005c\u005c；定位到行内检查 _ ^ 或公式边界。",
        "brace": "花括号/参数不配对或宏参数未闭合；从报错行向前回溯最近的 {。",
        "undefined_control_sequence": "命令未定义：多为缺宏包、拼写错误或需数学模式；按命令到宏包映射补 \\usepackage。",
        "math": "数学环境内部结构错误（上下标重复、对齐符误用）。",
        "package_error": "宏包/文档类报错：检查宏包选项、加载顺序与版本。",
        "template_error": "模板必填项或文档结构缺失；补齐 \\documentclass/\\begin{document}/必填字段。",
        "capacity": "TeX 内存/容量超限；拆分过大的宏、表格或递归。",
        "encoding": "源文件编码或 Unicode 字符不被当前引擎支持；改用 UTF-8 或 XeLaTeX/LuaLaTeX。",
        "emergency_stop": "致命错误导致编译中止；先修复前面的根因错误。",
    }
    return table.get(cat, "需人工确认；技能不做无依据的自动改写。")

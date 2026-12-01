#!/usr/bin/env python3
"""Real entry point for the LaTeX Doctor skill.

Usage:
  python3 src/reproduce.py                       # platform defaults: /input -> /app/output
  python3 src/reproduce.py --input DIR --output DIR --work DIR
  python3 src/reproduce.py --case DIR --outdir DIR

Exit code 0 whenever a result.json was produced (including honest partial results).
Exit code 2 only if even a failure report could not be written.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import traceback
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FLAG = os.path.join("scripts", "pipeline.py")  # first module this entry imports


def _script_parents():
    """Candidate parent dirs that may contain the `scripts` package.

    Covers the dev tree, the ARM bundle (`outputs/scripts`) and the platform
    mirror (`results/scripts`), plus a bounded walk up from the entry file.
    """
    cands = []
    env_dir = os.environ.get("SKILL_SCRIPTS")
    if env_dir:  # explicit override, highest priority
        env_abs = os.path.abspath(env_dir)
        if os.path.basename(env_abs) == "scripts":
            cands.append(os.path.dirname(env_abs))
        cands.append(env_abs)
    cands += [
        ROOT,                                     # dev / skill package
        os.path.join(ROOT, "outputs"),            # ARM bundle layout
        os.path.join(ROOT, "results"),            # platform mirror
        HERE,
        os.path.join(HERE, "outputs"),
        os.path.join(HERE, "results"),
        os.getcwd(),
        os.path.join(os.getcwd(), "outputs"),
        os.path.join(os.getcwd(), "results"),
    ]
    anc = HERE
    for _ in range(4):                            # bounded fallback: up to 4 levels
        parent = os.path.dirname(anc)
        if not parent or parent == anc:
            break
        anc = parent
        cands.append(anc)
        cands.append(os.path.join(anc, "outputs"))
        cands.append(os.path.join(anc, "results"))
    seen = set()
    out = []
    for c in cands:
        c = os.path.abspath(c)
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


_SKILL_SEARCHED = []
SCRIPTS_PARENT = None
for _cand in _script_parents():
    _SKILL_SEARCHED.append(os.path.join(_cand, "scripts"))
    if os.path.isfile(os.path.join(_cand, FLAG)):
        SCRIPTS_PARENT = _cand
        break

if SCRIPTS_PARENT is None:
    sys.stderr.write("ERROR: could not locate the 'scripts' package (looked for "
                     + FLAG + "). Searched:\n")
    for _p in _SKILL_SEARCHED:
        sys.stderr.write("  " + _p + "\n")
    sys.exit(2)

if SCRIPTS_PARENT not in sys.path:
    sys.path.insert(0, SCRIPTS_PARENT)

SKILL_ROOT = Path(SCRIPTS_PARENT)

from scripts import pipeline, util, lint, repair, provenance, discover  # noqa: E402
from scripts import compile as compile_mod  # noqa: E402

VERSION = "latex-doctor 1.1.0"


def _self_test() -> int:
    """Offline smoke tests (no engine, no network, no /input). Prints exact counts."""
    import tempfile
    import shutil

    checks = []

    def chk(name, fn):
        try:
            ok = bool(fn())
        except Exception:
            ok = False
        checks.append((name, ok))

    chk("scripts-located", lambda: SCRIPTS_PARENT is not None)
    chk("brace-balanced", lambda: util.balanced_braces("a{b}c") is True)
    chk("brace-unbalanced", lambda: util.balanced_braces("a{b") is False)
    chk("strip-comment", lambda: util.strip_comments("a%c") == "a")
    chk("blank-url", lambda: "a_b" not in util.blank_urls(r"\url{http://x/a_b%20}"))
    chk("blank-verb", lambda: "$" not in util.blank_inline_verbatim(r"\verb|$x$|"))
    chk("spec-cols-simple", lambda: lint._spec_columns("lcr") == 3)
    chk("spec-cols-X", lambda: lint._spec_columns("lXX") == 3)
    chk("spec-cols-nested", lambda: lint._spec_columns(r"@{\extracolsep{\fill}}lcr") == 3)
    chk("brace-count-escaped", lambda: lint._brace_counts(r"\{x\}") == (0, 0))
    chk("graphicspath", lambda: lint._graphicspaths({Path("a"): r"\graphicspath{{figs/}}"}) == ["figs/"])
    chk("px-unit", lambda: "360bp" in repair.LENGTH_PX_RX.sub(lambda m: m.group(1) + "bp", "w=360px"))
    chk("tex-escape-underscore", lambda: pipeline._tex_escape("a_b") == r"a\_b")
    chk("tex-escape-percent", lambda: pipeline._tex_escape("%") == r"\%")
    chk("parse-tec-error", lambda: (lambda p: p["errors"][0]["file"] == "bert.tex" and
                                    p["errors"][0]["line"] == 44)(
        compile_mod.parse_log("bert.tex:44: Illegal unit of measure (pt inserted).\n")))
    chk("math-label-info", lambda: any(
        i["kind"] == "numbered_equation_without_label" and i["severity"] == "info"
        for i in lint._audit_math(r"\begin{equation}a=b\end{equation}", Path("x.tex"), Path("."))))
    chk("math-underscore-clean", lambda: not any(
        i.get("char") == "_" for i in lint._audit_specials(
            r"\begin{equation}E_{\mathrm{rest}}\end{equation}", Path("x.tex"), Path("."))))

    tmp = Path(tempfile.mkdtemp(prefix="latex-doctor-selftest-"))
    try:
        proj = tmp / "proj"
        proj.mkdir()
        chk("scaffold-src", lambda: (
            lambda info: bool(info) and "% SRC:" in (proj / "main.tex").read_text())(
            pipeline._scaffold_from_materials(
                [{"path": "n.md", "text": "# T\n- Title: X\n- A value of 42.\n"}],
                {"case": {}}, proj)))
        (proj / "lumiere.bbl").write_text("\\begin{thebibliography}{1}\n"
                                          "\\bibitem{a} A. Author. 2020.\n"
                                          "\\end{thebibliography}\n")
        src = {proj / "main.tex": "\\bibliography{lumiere}\n"}
        led = repair.Ledger()
        out = repair.fix_shipped_bbl(src, proj, led, 0)
        chk("shipped-bbl", lambda: "\\input{lumiere.bbl}" in out[proj / "main.tex"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    total = len(checks)
    passed = sum(1 for _, ok in checks if ok)
    if passed == total:
        print(f"SELF-TEST OK {passed}/{total}")
        return 0
    print(f"SELF-TEST FAILED {passed}/{total}")
    for name, ok in checks:
        if not ok:
            print("  FAIL", name)
    return 1


def default_input() -> Path:
    p = Path("/input")
    if p.is_dir():
        return p
    return SKILL_ROOT / "examples" / "example_compile" / "input"


def default_output() -> Path:
    p = Path("/app/output")
    parent = p.parent
    if parent.exists() and os.access(str(parent), os.W_OK):
        return p
    return SKILL_ROOT / "evidence" / "local_output"


def default_work() -> Path:
    p = Path("/app/work")
    parent = p.parent
    if parent.exists() and os.access(str(parent), os.W_OK):
        return p
    return SKILL_ROOT / "evidence" / "local_work"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="LaTeX Doctor: compile, diagnose, repair, audit, report")
    ap.add_argument("--input", "-i", "--in", dest="input", default=None,
                    help="case input dir (default /input)")
    ap.add_argument("--output", "-o", "--out", "--outdir", dest="output", default=None,
                    help="output dir (default /app/output)")
    ap.add_argument("--work", "-w", default=None, help="work dir (default /app/work)")
    ap.add_argument("--case", default=None, help="alias for --input")
    ap.add_argument("--json", dest="json_copy", default=None,
                    help="also write a machine-readable copy of result.json here")
    ap.add_argument("--strict", action="store_true",
                    help="exit 1 unless the run ends with status=success")
    ap.add_argument("--self-test", dest="self_test", action="store_true",
                    help="run offline smoke tests and print SELF-TEST OK n/n")
    ap.add_argument("--version", action="store_true", help="print version")
    ap.add_argument("--max-rounds", type=int, default=5)
    ap.add_argument("--timeout", type=int, default=90)
    ap.add_argument("--quiet", action="store_true")
    args, _ignored = ap.parse_known_args(argv)

    if args.version:
        print(VERSION)
        return 0
    if args.self_test:
        return _self_test()

    input_dir = Path(args.case or args.input).resolve() if (args.case or args.input) else default_input()
    output_dir = Path(args.output).resolve() if args.output else default_output()
    work_dir = Path(args.work).resolve() if args.work else default_work()

    # Timeout protection: leave an honest partial result on disk before the heavy
    # work, so a hard 900 s cut-off cannot end with no result.json at all.
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        _early = discover.load_case(input_dir)
        util.write_json(output_dir / "result.json", {
            "schema_version": "latex-doctor/1.0",
            "case_id": _early["case_id"], "input_id": _early["case_id"],
            "status": "partial",
            "summary": "pipeline in progress; this is an early partial placeholder",
            "target_artifact": {}, "main_result": {}, "artifacts": [],
            "changes": [], "uncertainty": [], "validation": {},
        })
    except Exception:
        pass

    try:
        result = pipeline.run(input_dir, output_dir, work_dir,
                              max_rounds=args.max_rounds, compile_timeout=args.timeout,
                              verbose=not args.quiet)
        util.write_text(output_dir / "pipeline.log", "\n".join(result.get("_meta", {}).get("log", [])) + "\n")
        if args.json_copy:
            dst = Path(args.json_copy)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(output_dir / "result.json", dst)
            print(f"[reproduce] machine-readable copy -> {dst}")
        print(f"[reproduce] OK -> {output_dir / 'result.json'} (status={result['status']})")
        if args.strict and result.get("status") != "success":
            print(f"[reproduce] strict: status={result.get('status')} -> exit 1", file=sys.stderr)
            return 1
        return 0
    except Exception as e:
        tb = traceback.format_exc()
        output_dir.mkdir(parents=True, exist_ok=True)
        case_id = input_dir.name
        try:
            meta = json.loads(util.read_text(input_dir / "case.json"))
            case_id = str(meta.get("case_id") or meta.get("id") or case_id)
        except Exception:
            pass
        fallback = {
            "schema_version": "latex-doctor/1.0",
            "case_id": case_id,
            "input_id": case_id,
            "status": "failed",
            "summary": f"管线异常终止：{type(e).__name__}: {e}",
            "error": str(e),
            "traceback": tb,
            "target_artifact": {"main_file": None, "editable": False, "compiled_pdf": None},
            "artifacts": [],
            "changes": [],
            "fact_source_map": [],
            "uncertainty": [{"kind": "pipeline_exception", "error": str(e)}],
            "manual_review": [],
            "validation": {"tex_source_delivered": False, "compiles": False, "pdf_rendered": False},
            "limitations": ["管线异常；未声称任何编译或修复成功。"],
        }
        util.write_json(output_dir / "result.json", fallback)
        util.write_text(output_dir / "error.log", tb)
        print(f"[reproduce] FAILED but wrote honest result -> {output_dir / 'result.json'}", file=sys.stderr)
        return 0 if (output_dir / "result.json").exists() else 2


if __name__ == "__main__":
    raise SystemExit(main())

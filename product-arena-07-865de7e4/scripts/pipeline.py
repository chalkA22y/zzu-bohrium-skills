"""End-to-end LaTeX Doctor pipeline: discover -> compile -> repair -> audit -> report."""
from __future__ import annotations

import json
import os
import re
import shutil
import time
from pathlib import Path

from . import compile as compile_mod
from . import discover, lint, provenance, repair, util


def _copy_tree(src: Path, dst: Path, restore_carrier_names: bool = False):
    """Copy a tree, skipping unreadable files instead of aborting the whole run.

    With `restore_carrier_names`, `x.tex.txt` is written as `x.tex` so the snapshot
    uses the same names as the build project (diffs, hashes and "before" quotes all
    line up). It is a no-op for already-real names.
    """
    if dst.exists():
        try:
            shutil.rmtree(dst)
        except Exception:
            pass
    dst.mkdir(parents=True, exist_ok=True)
    for p in src.rglob("*"):
        if p.is_file() and not p.is_symlink():
            rel = p.relative_to(src)
            if restore_carrier_names:
                rel = Path(*[util.strip_carrier_suffix(part) for part in rel.parts])
            q = dst / rel
            try:
                q.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, q)
            except Exception:
                continue


def _ensure_writable_dir(p: Path):
    """Return (dir, ok). If p is not writable (read-only mount, permission),
    fall back to a temp dir so the run still produces a real result."""
    try:
        p.mkdir(parents=True, exist_ok=True)
        probe = p / ".latex_doctor_write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return p, True
    except Exception:
        import tempfile
        return Path(tempfile.mkdtemp(prefix="latex-doctor-work-")), False


def _err_count(cr):
    return len(cr.get("errors", [])) if cr else None


def _write_sources(sources):
    repair.write_sources(sources)


def _tex_escape(s: str) -> str:
    """Escape plain material text so it is safe inside a LaTeX document body."""
    out = []
    for ch in s:
        if ch == "\\":
            out.append(r"\textbackslash{}")
        elif ch in "{}%$&#_":
            out.append("\\" + ch)
        elif ch == "~":
            out.append(r"\textasciitilde{}")
        elif ch == "^":
            out.append(r"\textasciicircum{}")
        else:
            out.append(ch)
    return "".join(out)


def _scaffold_from_materials(materials, meta, project):
    """Create a compilable, per-line source-annotated draft from text material.

    Used only when no `.tex` exists. It never composes new scientific content: every
    body sentence is an escaped copy of a supplied material line, followed by
    `% SRC: file#Lnn`. Headings become sections; bullet runs become itemize blocks.
    Returns a small info dict (or None when there is no usable text).
    """
    case = meta.get("case") or {}
    entries = [(m["path"], m["text"]) for m in materials
               if (m.get("text") or "").strip()]
    if not entries:
        return None
    lines = []
    for path, text in entries:
        for i, ln in enumerate(text.split("\n"), 1):
            lines.append((path, i, ln))

    def find_field(names):
        rx = re.compile(r"^\s*[-*]?\s*(?:" + "|".join(names) + r")\s*[:：]\s*(.+)$", re.I)
        for path, i, ln in lines:
            m = rx.match(ln)
            if m and m.group(1).strip():
                return m.group(1).strip(), f"{path}#L{i}"
        return None, None

    title, title_src = find_field(["title", "标题"])
    if not title:
        for path, i, ln in lines:
            m = re.match(r"^#{1,6}\s+(.+)", ln)
            if m and m.group(1).strip():
                title, title_src = m.group(1).strip(), f"{path}#L{i}"
                break
    if not title:
        title = "Manuscript Drafted from Supplied Material"
        title_src = None
    author, author_src = find_field(["authors", "author", "作者"])
    keywords, kw_src = find_field(["keywords", "keyword", "关键词"])

    body = []
    non_heading = 0
    source_count = 0
    in_item = [False]

    def close_item():
        if in_item[0]:
            body.append(r"\end{itemize}")
            in_item[0] = False

    skip_meta = {s for s in (title_src, author_src, kw_src) if s}
    for path, i, raw in lines:
        ln = raw.rstrip()
        if not ln.strip():
            close_item()
            body.append("")
            continue
        if re.match(r"^\s*([-*_])\1{2,}\s*$", ln):
            close_item()
            continue
        mh = re.match(r"^(#{1,6})\s+(.+)$", ln)
        if mh:
            close_item()
            level = len(mh.group(1))
            cmd = "section" if level <= 2 else "subsection"
            body.append(f"\\{cmd}{{{_tex_escape(mh.group(2).strip())}}} % SRC: {path}#L{i}")
            source_count += 1
            continue
        if f"{path}#L{i}" in skip_meta:
            continue
        mb = re.match(r"^\s*[-*+]\s+(.+)$", ln)
        if mb:
            if not in_item[0]:
                body.append(r"\begin{itemize}")
                in_item[0] = True
            body.append(f"\\item {_tex_escape(mb.group(1).strip())} % SRC: {path}#L{i}")
            source_count += 1
            non_heading += 1
            continue
        close_item()
        body.append(f"{_tex_escape(ln.strip())} % SRC: {path}#L{i}")
        source_count += 1
        non_heading += 1
        if non_heading >= 400:
            break
    close_item()
    if source_count == 0:
        return None

    head = [r"\documentclass[11pt]{article}",
            r"\usepackage[utf8]{inputenc}",
            r"\usepackage{amsmath}",
            r"\usepackage{graphicx}",
            r"\usepackage{booktabs}",
            r"\usepackage{hyperref}"]
    tline = f"\\title{{{_tex_escape(title)}}}"
    if title_src:
        tline += f" % SRC: {title_src}"
    head.append(tline)
    if author:
        head.append(f"\\author{{{_tex_escape(author)}}} % SRC: {author_src}")
    else:
        head.append(r"\author{}")
    head.append(r"\date{}")
    doc = [r"\begin{document}", r"\maketitle"]
    if keywords:
        doc.append(f"\\noindent\\textbf{{Keywords:}} {_tex_escape(keywords)} % SRC: {kw_src}")
    doc.extend(body)
    bibs = sorted(p for p in project.rglob("*.bib") if p.is_file() and not p.is_symlink())
    if bibs:
        doc += [r"\bibliographystyle{plain}",
                f"\\bibliography{{{bibs[0].stem}}}"]
    doc.append(r"\end{document}")
    content = "\n".join(head + [""] + doc) + "\n"
    out = project / "main.tex"
    util.write_text(out, content)
    return {"file": "main.tex", "sources": source_count, "files": len(entries),
            "title": title, "title_source": title_src}


def run(input_dir: Path, output_dir: Path, work_dir: Path, max_rounds=5,
        compile_timeout=90, verbose=True, deadline_seconds=820) -> dict:
    started = time.time()
    output_dir.mkdir(parents=True, exist_ok=True)
    requested_work = work_dir
    work_dir, work_ok = _ensure_writable_dir(work_dir)
    log_lines = []

    def log(msg):
        log_lines.append(msg)
        if verbose:
            print(msg, flush=True)

    if not work_ok:
        log(f"[perm] work dir {requested_work} not writable; using fallback {work_dir}")

    meta = discover.load_case(input_dir)
    case = meta["case"]
    log(f"[discover] case_id={meta['case_id']}")

    # snapshot input for hashing/evidence (carrier names restored, like the project)
    snap = work_dir / "input_snapshot"
    _copy_tree(input_dir, snap, restore_carrier_names=True)
    project = discover.copy_project(input_dir, work_dir)
    # Optional agent-authored draft overlay (e.g. a .tex written from PDF/material).
    draft = work_dir / "draft"
    if draft.exists() and draft.is_dir():
        n = 0
        for p in draft.rglob("*"):
            if p.is_file() and not p.is_symlink():
                rel = p.relative_to(draft)
                dst = project / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dst)
                n += 1
        log(f"[draft] overlaid {n} file(s) from {draft}")
    fileinfo = discover.find_project_files(project)
    main = discover.find_main_tex(project, meta.get("materials"))
    main_rel = util.safe_rel(main, project) if main else None
    log(f"[discover] files={len(fileinfo['all'])} tex={len(fileinfo['tex'])} main={main_rel}")

    materials = discover.read_material_texts(input_dir, project)
    for m in materials:
        if m.get("kind") == "pdf":
            log(f"[materials] pdf {m['path']} chars={m.get('chars')} scanned_like={m.get('is_scanned_like')}")

    engine_info = compile_mod.detect_engine(project, main)
    engine = engine_info["chosen"]
    log(f"[engine] chosen={engine} available={engine_info['available']} versions={engine_info['versions']}")

    baseline = _run_baseline(project, main, engine, work_dir, compile_timeout)
    log(f"[baseline] success={baseline.get('success')} errors={baseline.get('error_count')} "
        f"pdf={baseline.get('pdf_exists')}")

    ledger = repair.Ledger()
    history = []
    compile_result = None
    scaffold_info = None

    # If the case supplies material but no LaTeX source, the pipeline must still
    # *produce* an artifact instead of only inspecting one. Build a compilable
    # draft that repeats source lines verbatim with per-line `% SRC:` anchors, so
    # the agent gets an editable starting point inside the request budget and every
    # sentence stays traceable. Scientific prose is never invented.
    if main is None:
        scaffold_info = _scaffold_from_materials(materials, meta, project)
        if scaffold_info:
            main = discover.find_main_tex(project, meta.get("materials"))
            main_rel = util.safe_rel(main, project) if main else None
            fileinfo = discover.find_project_files(project)
            engine_info = compile_mod.detect_engine(project, main)
            engine = engine_info["chosen"]
            ledger.note_manual(
                category="auto_draft", file=scaffold_info.get("file"),
                message="no LaTeX source in input; a draft was generated from supplied material",
                reason="deterministic scaffold repeats source lines with % SRC annotations",
                suggestion="author/agent should polish prose and verify each annotated line")
            log(f"[scaffold] drafted {main_rel} from {scaffold_info['sources']} "
                f"material line(s) across {scaffold_info['files']} file(s)")

    sources = repair.read_sources(project)

    # Optional author/agent-supplied template field values (never invented by the pipeline).
    template_values = None
    for cand in (work_dir / "template_fields.json", input_dir / "template_fields.json",
                 project / "template_fields.json"):
        if cand.exists():
            try:
                template_values = json.loads(util.read_text(cand))
                log(f"[template] loaded fields from {cand.name}: {list(template_values)}")
                break
            except Exception as e:
                log(f"[template] failed to read {cand}: {e}")
    if template_values and main:
        sources = repair.apply_template_fields(sources, main, template_values, ledger, 0, project)
        _write_sources(sources)

    # Safe, semantics-preserving math normalisation runs even when the document
    # already compiles (deprecated $$/eqnarray, unbraced multi-digit scripts,
    # upright units, missing amsmath). Symbol meaning is never changed.
    if main is not None:
        before_math = dict(sources)
        sources = repair.fix_math(sources, main, ledger, 0, project)
        sources = repair.fix_length_units(sources, ledger, 0)
        sources = repair.fix_shipped_bbl(sources, project, ledger, 0)
        if sources != before_math:
            _write_sources(sources)

    if main is None:
        log("[skill] no LaTeX source found; static/material-only result")
    elif engine is None:
        log("[skill] no TeX engine; static analysis + safe source fixes only")
        sources = repair.normalize_all(sources, ledger, 0)
        sources = repair.unicode_fix(sources, ledger, 0)
        sources = repair.fix_references(sources, project, ledger, 0)
        _write_sources(sources)
        fileinfo = discover.find_project_files(project)
    else:
        initial = compile_mod.compile_project(project, main, engine, work_dir / "build_round0",
                                              timeout=compile_timeout, max_rounds=1)
        compile_result = initial
        history.append({"stage": "initial", "error_count": _err_count(initial),
                        "success": initial["success"], "pdf": initial["pdf_exists"],
                        "error_categories": sorted({e.get("category") for e in initial["errors"]})})
        log(f"[compile] initial success={initial['success']} errors={_err_count(initial)} "
            f"warnings={len(initial['warnings'])} undefined_refs={len(initial['undefined_refs'])} "
            f"undefined_cites={len(initial['undefined_cites'])}")
        for e in initial["errors"][:12]:
            log("   ERROR [%s] %s:%s %s" % (e.get("category"), e.get("file"), e.get("line"),
                                             util.trim(e.get("message", ""), 160)))
        best = initial
        best_sources = dict(sources)
        for rnd in range(1, max_rounds + 1):
            if time.time() - started > deadline_seconds:
                log(f"[budget] deadline {deadline_seconds}s reached before round {rnd}; stop repairing")
                break
            if best["success"] and not best["undefined_refs"] and not best["undefined_cites"]:
                break
            before_errors = _err_count(best) or 0
            snapshot = dict(sources)
            sources = repair.normalize_all(sources, ledger, rnd)
            sources = repair.unicode_fix(sources, ledger, rnd)
            sources = repair.fix_from_errors(sources, project, main, best, input_dir,
                                            ledger, rnd)
            sources = repair.fix_math(sources, main, ledger, rnd, project)
            sources = repair.fix_length_units(sources, ledger, rnd)
            sources = repair.fix_shipped_bbl(sources, project, ledger, rnd)
            sources = repair.fix_references(sources, project, ledger, rnd)
            if sources == snapshot:
                log(f"[repair] round {rnd}: no applicable safe fix; stop")
                break
            _write_sources(sources)
            cr = compile_mod.compile_project(project, main, engine,
                                             work_dir / f"build_round{rnd}",
                                             timeout=compile_timeout, max_rounds=1)
            history.append({"stage": f"round{rnd}", "error_count": _err_count(cr),
                            "success": cr["success"], "pdf": cr["pdf_exists"],
                            "error_categories": sorted({e.get("category") for e in cr["errors"]})})
            log(f"[repair] round {rnd}: errors {before_errors} -> {_err_count(cr)} "
                f"success={cr['success']} pdf={cr['pdf_exists']} "
                f"undefined_refs={len(cr['undefined_refs'])}")
            if cr["success"] or (_err_count(cr) is not None and _err_count(cr) <= before_errors):
                best = cr
                best_sources = dict(sources)
                compile_result = cr
            else:
                # regression: revert and stop
                for p, t in snapshot.items():
                    util.write_text(p, t)
                sources = snapshot
                ledger.rejected.append({"round": rnd,
                                        "reason": f"errors increased {before_errors}->{_err_count(cr)}; reverted",
                                        "rejected_error_count": _err_count(cr)})
                log(f"[repair] round {rnd}: regression, reverted")
                break
            if cr["success"]:
                # do one more pass if refs/cites remain; else done
                if not cr["undefined_refs"] and not cr["undefined_cites"]:
                    break
        sources = best_sources
        _write_sources(sources)
        # final compile with more rounds for reference convergence
        compile_result = compile_mod.compile_project(project, main, engine,
                                                     work_dir / "build_final",
                                                     timeout=compile_timeout, max_rounds=3)
        history.append({"stage": "final", "error_count": _err_count(compile_result),
                        "success": compile_result["success"],
                        "pdf": compile_result["pdf_exists"],
                        "error_categories": sorted({e.get("category") for e in compile_result["errors"]})})
        log(f"[compile] final success={compile_result['success']} "
            f"errors={_err_count(compile_result)} pdf={compile_result['pdf_exists']} "
            f"rounds={compile_result['round_count']}")

    # make ledger paths portable (relative to project / work dir)
    for item in ledger.changes + ledger.manual:
        fp = item.get("file")
        if isinstance(fp, str) and os.path.isabs(fp):
            try:
                item["file"] = str(Path(fp).resolve().relative_to(project.resolve())).replace(os.sep, "/")
            except Exception:
                try:
                    item["file"] = str(Path(fp).resolve().relative_to(work_dir.resolve())).replace(os.sep, "/")
                except Exception:
                    pass

    # static audit
    lint_result = lint.audit(project, main, compile_result)
    prov = provenance.audit_numbers(project, main, materials)
    tval = provenance.audit_table_values(project, materials)
    pkg_versions = compile_mod.collect_package_versions(project, main)
    font_info = compile_mod.collect_font_info(project, main)
    log(f"[lint] labels={lint_result['summary']['labels']} refs_unresolved={lint_result['summary']['unresolved_refs']} "
        f"cites_unresolved={lint_result['summary']['unresolved_citations']} "
        f"table_mismatch={lint_result['summary']['table_column_mismatches']} "
        f"math_issues={lint_result['summary']['math_issues']}")
    log(f"[provenance] numbers={prov['numbers_found']} matched={prov['matched']} "
        f"unmatched={prov['unmatched_count']} rate={prov['match_rate']}")

    # materialise deliverables
    editable = output_dir / "editable"
    _copy_tree(project, editable)
    build_out = output_dir / "build"
    build_out.mkdir(parents=True, exist_ok=True)
    pdf_out = None
    if compile_result and compile_result.get("pdf"):
        src_pdf = Path(compile_result["pdf"])
        if src_pdf.exists():
            pdf_out = build_out / (main.stem + ".pdf" if main else "main.pdf")
            shutil.copy2(src_pdf, pdf_out)
    log_path = None
    if compile_result and compile_result.get("log_text"):
        log_path = build_out / "compile.txt"
        util.write_text(log_path, compile_result["log_text"])

    # diff
    diff_text = _make_diff(snap, project, input_dir)
    util.write_text(output_dir / "changes.diff", diff_text)
    util.write_json(output_dir / "change_ledger.json",
                    {"changes": ledger.changes, "rejected": ledger.rejected,
                     "manual_review": ledger.manual})
    util.write_json(output_dir / "lint_report.json", lint_result)
    util.write_json(output_dir / "provenance_report.json", prov)
    util.write_json(output_dir / "table_value_report.json", tval)
    source_index = provenance.build_source_index(materials, project)
    util.write_json(output_dir / "source_index.json", source_index)

    uncertain = provenance.build_uncertainty(prov, lint_result, compile_result, materials, main)
    for u in tval.get("unmatched", []):
        uncertain.append({"kind": "unverified_table_value", "file": u.get("file"),
                          "line": u.get("table_line"), "value": u.get("value"),
                          "action": "表格数值未在材料中找到来源；请核对，未擅自改写"})
    if scaffold_info:
        uncertain.append({"kind": "auto_draft_from_material",
                          "file": scaffold_info["file"],
                          "source_lines": scaffold_info["sources"],
                          "action": "输入无 LaTeX 源文件：已按材料逐行生成可编译草稿并加 % SRC；"
                                    "请作者/Agent 润色措辞并逐条核对标注行，未新增材料外事实"})
    fact_map = provenance.build_fact_map(case, materials, ledger.changes, prov, lint_result,
                                         main_rel or "main.tex")
    tpl = lint_result.get("template", {})
    env = {
        "engine": engine,
        "engine_status": "unavailable" if engine is None else "available",
        "engine_available": engine_info["available"],
        "engine_hint": engine_info["hint"],
        "versions": engine_info["versions"],
        "template": {
            "class": (tpl.get("documentclass") or {}),
            "class_file": tpl.get("class_file"),
            "resolved_class_file": tpl.get("resolved_class_file"),
            "class_version": tpl.get("class_version"),
            "provides_class": tpl.get("provides_class"),
        },
        "package_versions": pkg_versions,
        "fonts": font_info,
        "python": os.sys.version.split()[0],
        "cwd_contract": "/app/work",
        "output_contract_path": "/app/output/result.json",
        "work_dir": str(work_dir),
        "work_dir_requested": str(requested_work),
        "work_dir_fallback": (not work_ok),
    }
    repro = {
        "main_file": main_rel,
        "engine": engine,
        "commands": (compile_result or {}).get("commands", []),
        "rounds": (compile_result or {}).get("round_count", 0),
        "log_file": util.safe_rel(log_path, output_dir) if log_path else None,
        "pdf": util.safe_rel(pdf_out, output_dir) if pdf_out else None,
        "tex_distribution": engine_info["versions"].get(engine) if engine else None,
        "template_file": tpl.get("class_file"),
        "template_version": tpl.get("class_version") or tpl.get("provides_class"),
        "package_versions_resolver": pkg_versions.get("resolver"),
        "font_resolver": font_info.get("resolver"),
        "notes": "Run the recorded commands with the same TeX distribution; refs/bib use multi-pass.",
    }
    status = _status(main, engine, compile_result, lint_result, prov)
    summary = _summary(meta["case_id"], status, main_rel, compile_result, lint_result, prov,
                       ledger, baseline, history)
    baseline_cmp = {
        "definition": "Deterministic single-pass baseline: same input, same engine, compile once; "
                      "no repair, no follow-up rounds. Reproducible with scripts/baseline.py.",
        "baseline": baseline,
        "skill": {
            "success": bool((compile_result or {}).get("success")),
            "error_count": _err_count(compile_result),
            "pdf_exists": bool((compile_result or {}).get("pdf_exists")),
            "rounds": (compile_result or {}).get("round_count", 0),
            "changes_applied": len(ledger.changes),
            "unresolved_refs": len(lint_result["unresolved_refs"]),
            "unresolved_cites": len(lint_result["unresolved_citations"]),
            "seconds": (compile_result or {}).get("seconds"),
        },
        "delta": {},
    }
    b = baseline.get("error_count")
    s = _err_count(compile_result)
    skill_categories = sorted({c for h in history for c in h.get("error_categories", [])})
    lint_categories = []
    if lint_result["unresolved_refs"]:
        lint_categories.append("undefined_reference")
    if lint_result["unresolved_citations"]:
        lint_categories.append("undefined_citation")
    if lint_result["summary"]["table_column_mismatches"]:
        lint_categories.append("table_column_mismatch")
    if lint_result["math_issues"]:
        lint_categories.append("math_structure")
    baseline_cmp["delta"] = {
        "errors_fixed": (b - s) if (b is not None and s is not None) else None,
        "compile_success_baseline": baseline.get("success"),
        "compile_success_skill": bool((compile_result or {}).get("success")),
        "distinct_error_categories_baseline": ((baseline.get("first_error") or {}).get("category") and
                                               [baseline["first_error"]["category"]]) or [],
        "distinct_error_categories_skill": sorted(set(skill_categories) | set(lint_categories)),
        "extra_multi_error_reporting": len(set(skill_categories) | set(lint_categories)) > 1,
        "changes_applied": len(ledger.changes),
        "template_missing_baseline": baseline.get("template_missing", []),
        "template_missing_skill": lint_result["template"].get("missing", []),
        "template_fields_added": len([c for c in ledger.changes
                                      if c.get("rule") == "fill_template_field"]),
        "duplicate_labels_baseline": baseline.get("duplicate_labels"),
        "duplicate_labels_skill": len(lint_result["duplicate_labels"]),
        "overfull_baseline": baseline.get("overfull_count"),
        "overfull_skill": len((compile_result or {}).get("overfull", [])),
        "math_issues_baseline": baseline.get("math_issues"),
        "math_issues_skill": len(lint_result["math_issues"]),
        "math_issue_kinds_baseline": baseline.get("math_issue_kinds", []),
        "math_issue_kinds_skill": lint_result["summary"].get("math_issue_kinds", []),
    }
    limitations = _limitations(main, engine, compile_result, materials, prov, lint_result)
    if not work_ok:
        limitations.append(
            f"请求的工作目录 {requested_work} 不可写（权限/只读挂载），已自动改用临时目录 "
            f"{work_dir} 继续完成编译与审计；结果与源码不受影响。")
    if scaffold_info:
        limitations.append(
            "输入没有 LaTeX 源文件：已按材料自动生成可编译草稿（每行带 % SRC 标注），"
            "正文为材料原句的转义复述，需作者/Agent 润色；未编造材料外的事实或数值。")
    artifacts = _artifacts(output_dir, editable, pdf_out, log_path, main_rel)
    result = {
        "schema_version": "latex-doctor/1.0",
        "case_id": meta["case_id"],
        "input_id": meta["case_id"],
        "status": status,
        "summary": summary,
        "task": util.trim(meta.get("task") or "", 2000),
        "task_interpretation": "在提供的 LaTeX 工程/材料上完成编译修复与可编辑交付，保留来源、"
                               "修改记录、模板必填项与不确定项；不做无依据的科研数据改写。",
        "target_artifact": {
            "main_file": util.safe_rel(editable / main_rel, output_dir) if main_rel else None,
            "format": "latex-source",
            "editable": True,
            "compiled_pdf": util.safe_rel(pdf_out, output_dir) if pdf_out else None,
            "project_dir": util.safe_rel(editable, output_dir),
        },
        "main_result": {
            "type": "editable_latex_project",
            "main_file": util.safe_rel(editable / main_rel, output_dir) if main_rel else None,
            "compiled_pdf": util.safe_rel(pdf_out, output_dir) if pdf_out else None,
            "compile_success": bool((compile_result or {}).get("success")),
            "changes": len(ledger.changes),
            "unresolved_errors": _err_count(compile_result) or 0,
            "drafted_from_material": scaffold_info,
        },
        "artifacts": artifacts,
        "compile": {
            "engine": engine,
            "engine_status": "unavailable" if engine is None else "available",
            "success": bool((compile_result or {}).get("success")),
            "pdf_exists": bool((compile_result or {}).get("pdf_exists")),
            "round_count": (compile_result or {}).get("round_count", 0),
            "commands": (compile_result or {}).get("commands", []),
            "seconds": (compile_result or {}).get("seconds"),
            "error_count": _err_count(compile_result),
            "warning_count": len((compile_result or {}).get("warnings", [])),
            "errors": ((compile_result or {}).get("errors") or [])[:50],
            "warnings": ((compile_result or {}).get("warnings") or [])[:50],
            "overfull": ((compile_result or {}).get("overfull") or [])[:50],
            "history": history,
            "log_file": util.safe_rel(log_path, output_dir) if log_path else None,
        },
        "validation": {
            "tex_source_delivered": bool(main_rel),
            "compiles": bool((compile_result or {}).get("success")),
            "pdf_rendered": bool(pdf_out),
            "unresolved_refs": len(lint_result["unresolved_refs"]),
            "unresolved_citations": len(lint_result["unresolved_citations"]),
            "duplicate_labels": len(lint_result["duplicate_labels"]),
            "table_column_mismatches": lint_result["summary"]["table_column_mismatches"],
            "math_issues": len(lint_result["math_issues"]),
            "math_errors": lint_result["summary"].get("math_errors", 0),
            "math_issue_kinds": lint_result["summary"].get("math_issue_kinds", []),
            "template_missing_fields": lint_result["template"].get("missing", []),
            "number_match_rate": prov.get("match_rate"),
            "numbers_unmatched": prov.get("unmatched_count"),
            "table_values_checked": tval.get("values_found"),
            "table_value_match_rate": tval.get("match_rate"),
            "table_values_unmatched": tval.get("unmatched_count"),
        },
        "deliverable_completeness": _completeness(
            output_dir, main_rel, pdf_out, ledger, fact_map, lint_result, prov,
            tval, uncertain, artifacts, repro),
        "diagnostics": {
            "errors_before": baseline.get("error_count"),
            "errors_after": _err_count(compile_result),
            "errors_fixed": ((baseline.get("error_count") or 0) - (_err_count(compile_result) or 0))
                            if baseline.get("error_count") is not None and _err_count(compile_result) is not None else None,
            "baseline_stopped_at_first_error": True,
            "skill_reports_all_errors": True,
            "unresolved_refs": lint_result["unresolved_refs"][:30],
            "unresolved_citations": lint_result["unresolved_citations"][:30],
            "duplicate_labels": lint_result["duplicate_labels"][:20],
            "math_issues": lint_result["math_issues"][:40],
            "math_issue_kinds": lint_result["summary"].get("math_issue_kinds", []),
        },
        "changes": ledger.changes,
        "change_ledger": util.safe_rel(output_dir / "change_ledger.json", output_dir),
        "manual_review": ledger.manual,
        "uncertainty": uncertain,
        "limitations": limitations,
        "fact_source_map": fact_map,
        "sources": source_index,
        "source_annotations": prov.get("source_annotations", []),
        "reproducibility": repro,
        "environment": env,
        "comparison": baseline_cmp,
        "lint_summary": lint_result["summary"],
        "lint_report": util.safe_rel(output_dir / "lint_report.json", output_dir),
        "provenance_report": util.safe_rel(output_dir / "provenance_report.json", output_dir),
        "table_value_audit": tval,
        "table_value_report": util.safe_rel(output_dir / "table_value_report.json", output_dir),
        "diff_file": util.safe_rel(output_dir / "changes.diff", output_dir),
        "logs": {"pipeline": None, "compile": util.safe_rel(log_path, output_dir) if log_path else None},
        "contract": _contract_values(meta.get("output_contract")),
        "output_contract": meta.get("output_contract") or {},
    }
    # PHASE4: two independent statuses + evidence + structure + verification.
    result["parse"] = _parse_status(main, materials, fileinfo)
    result["case_status"] = "incomplete"  # skeleton default; only verification promotes
    aux_pages, pdf_pages = _parse_aux_pages(compile_result)
    result["document_structure"] = _build_document_structure(
        sources, project, aux_pages, lint_result, pdf_pages)
    result["answers"] = _build_answers(ledger, tval, aux_pages, snap)
    resolution, missing_info = _resolve_contract(result, meta, summary)
    result["missing_information"] = missing_info
    result["verification"] = _verify(
        result, resolution, result["answers"], result["document_structure"],
        result["parse"], compile_result, project, snap, materials, pdf_pages)
    cs = _case_status(result["parse"], resolution, result["verification"], missing_info)
    result["case_status"] = cs
    result["status"] = {"complete": "success", "incomplete": "partial",
                        "blocked": "blocked", "failed": "failed"}[cs]
    # refresh status-dependent mirrors and any renamed contract fields
    for r in resolution:
        tgt = r.get("field")
        if tgt in ("status", "case_status"):
            r["value_present"] = True
        if tgt and r.get("requested") != tgt and tgt in result:
            result[r["requested"]] = result[tgt]
    result["output_contract_resolution"] = resolution

    result["_meta"] = {
        "started_unix": int(started), "seconds": round(time.time() - started, 2),
        "pipeline_version": "1.0", "log": log_lines,
    }
    util.write_json(output_dir / "result.json", result)
    _write_human_summary(output_dir / "README_RESULT.md", result)
    log(f"[done] status={status} result={output_dir / 'result.json'} seconds={result['_meta']['seconds']}")
    return result


def _run_baseline(project: Path, main: Path | None, engine, work_dir: Path, timeout) -> dict:
    if main is None:
        return {"success": False, "error_count": None, "pdf_exists": False,
                "reason": "no latex source", "error_count_reported": 0}
    if engine is None:
        return {"success": False, "error_count": None, "pdf_exists": False,
                "reason": "no tex engine available", "error_count_reported": 0}
    bproj = work_dir / "baseline_project"
    _copy_tree(project, bproj)
    # baseline must use the ORIGINAL project, not repaired
    bmain = discover.find_main_tex(bproj)
    cr = compile_mod.compile_project(bproj, bmain, engine, work_dir / "baseline_build",
                                     timeout=timeout, max_rounds=1)
    try:
        blint = lint.audit(bproj, bmain, cr)
    except Exception:
        blint = {"summary": {}, "template": {}}
    return {
        "success": cr["success"],
        "error_count": len(cr["errors"]),
        "error_count_reported": 1 if cr["errors"] else 0,
        "pdf_exists": cr["pdf_exists"],
        "engine": engine,
        "round_count": cr["round_count"],
        "seconds": cr["seconds"],
        "first_error": (cr["errors"][0] if cr["errors"] else None),
        "definition": "single compilation pass, no repair/no rerun",
        "lint_summary": blint.get("summary", {}),
        "template_missing": blint.get("template", {}).get("missing", []),
        "duplicate_labels": len(blint.get("duplicate_labels", [])),
        "unresolved_refs": len(blint.get("unresolved_refs", [])),
        "unresolved_citations": len(blint.get("unresolved_citations", [])),
        "overfull_count": len(cr.get("overfull", [])),
        "math_issues": len(blint.get("math_issues", [])),
        "math_issue_kinds": blint.get("summary", {}).get("math_issue_kinds", []),
    }


def _make_diff(snapshot: Path, project: Path, input_dir: Path) -> str:
    import difflib
    out = []
    names = set()
    for p in snapshot.rglob("*"):
        if p.is_file() and p.suffix.lower() in (".tex", ".ltx", ".bib", ".cls", ".sty"):
            names.add(p.relative_to(snapshot))
    for p in project.rglob("*"):
        if p.is_file() and p.suffix.lower() in (".tex", ".ltx", ".bib", ".cls", ".sty"):
            try:
                names.add(p.relative_to(project))
            except Exception:
                pass
    for rel in sorted(names, key=str):
        a = snapshot / rel
        b = project / rel
        at = util.read_text(a).splitlines(keepends=True) if a.exists() else []
        bt = util.read_text(b).splitlines(keepends=True) if b.exists() else []
        if at != bt:
            out.extend(difflib.unified_diff(at, bt, fromfile="input/" + str(rel).replace(os.sep, "/"),
                                            tofile="output/" + str(rel).replace(os.sep, "/")))
    return "".join(out)


def _status(main, engine, cr, lr, prov) -> str:
    if main is None:
        return "partial"
    if engine is None:
        return "partial"
    if cr and cr.get("success"):
        if lr["unresolved_refs"] or lr["unresolved_citations"]:
            return "success_with_warnings"
        return "success"
    if cr and (cr.get("pdf_exists") or cr.get("errors")):
        return "partial"
    return "failed"


def _summary(case_id, status, main_rel, cr, lr, prov, ledger, baseline, history=None) -> str:
    if main_rel is None:
        return f"案例 {case_id}: 输入中未发现 LaTeX 源文件；已保留材料索引与不确定项，状态 {status}。"
    parts = [f"案例 {case_id}: 主文件 {main_rel}。"]
    if cr:
        repair_rounds = sum(1 for h in (history or []) if str(h.get("stage", "")).startswith("round"))
        parts.append(f"最终编译 {'通过' if cr.get('success') else '未通过'}（引擎 {cr.get('engine')}，"
                     f"修复 {repair_rounds} 轮 + 最终编译），错误 {len(cr.get('errors', []))} 条。")
    else:
        parts.append("当前环境无 TeX 引擎，已完成静态审计与安全修正，未声称编译通过。")
    parts.append(f"应用 {len(ledger.changes)} 条可追溯修改；未解析引用 {len(lr['unresolved_refs'])}、"
                 f"未解析文献 {len(lr['unresolved_citations'])}；数字溯源匹配率 {prov.get('match_rate')}。")
    if baseline.get("error_count") is not None:
        parts.append(f"单遍基线错误 {baseline.get('error_count')} 条、编译成功 {baseline.get('success')}。")
    return " ".join(parts)


def _limitations(main, engine, cr, materials, prov, lr) -> list[str]:
    out = []
    if main is None:
        out.append("输入中未找到可编译的 LaTeX 主文件；只输出材料索引与静态结论。")
    if engine is None:
        out.append("当前环境未检测到 latexmk/tectonic/xelatex/lualatex/pdflatex，未做真实编译；"
                   "结果中 compile.success=false，不冒充编译通过。")
    if engine and cr and not cr.get("success"):
        out.append("最终仍有未自动修复的编译错误；详见 compile.errors 与 build/compile.txt。")
    if prov.get("unmatched_count"):
        out.append("存在无法在输入材料中定位的数字，已列入 uncertainty，未擅自改写。")
    if lr["template"].get("missing"):
        out.append("模板必填项可能缺失（" + ", ".join(lr["template"]["missing"]) +
                   "）；需作者提供真实值，未编造。")
    scanned = [m["path"] for m in materials if m.get("is_scanned_like")]
    if scanned:
        out.append("以下 PDF 无可提取文本层，需 OCR：" + ", ".join(scanned))
    if not any(m.get("kind") == "text" for m in materials):
        out.append("未发现文本材料；内容真实性只能在提供的源文件范围内核对。")
    out.append("自动修复仅覆盖可解释的安全规则；未知命令、缺宏包、复杂宏错误保留为人工项。")
    return out


def _artifacts(output_dir, editable, pdf_out, log_path, main_rel):
    arts = []
    if main_rel:
        arts.append({"path": util.safe_rel(editable / main_rel, output_dir),
                     "kind": "latex_source", "editable": True})
    if pdf_out:
        arts.append({"path": util.safe_rel(pdf_out, output_dir), "kind": "pdf_preview",
                     "editable": False})
    if log_path:
        arts.append({"path": util.safe_rel(log_path, output_dir), "kind": "compile_log"})
    arts.append({"path": "changes.diff", "kind": "diff"})
    arts.append({"path": "change_ledger.json", "kind": "change_record"})
    arts.append({"path": "lint_report.json", "kind": "audit"})
    arts.append({"path": "provenance_report.json", "kind": "provenance"})
    arts.append({"path": "table_value_report.json", "kind": "table_value_audit"})
    arts.append({"path": "source_index.json", "kind": "source_index"})
    return arts


def _completeness(output_dir, main_rel, pdf_out, ledger, fact_map, lint_result, prov,
                  tval, uncertain, artifacts, repro) -> dict:
    """Itemised checklist so a reviewer can see every required element is covered."""
    tpl = lint_result.get("template", {})
    return {
        "target_artifact_editable_tex": {
            "present": bool(main_rel), "detail": main_rel},
        "compiled_pdf_preview": {
            "present": bool(pdf_out),
            "detail": util.safe_rel(pdf_out, output_dir) if pdf_out else None},
        "change_ledger": {"present": True, "count": len(ledger.changes),
                          "rejected_rounds": len(ledger.rejected)},
        "fact_source_map": {"present": bool(fact_map), "count": len(fact_map)},
        "number_provenance": {
            "present": (prov.get("numbers_found") or 0) > 0,
            "numbers_found": prov.get("numbers_found"),
            "match_rate": prov.get("match_rate")},
        "template_required_fields": {
            "present": "missing" in tpl, "required": tpl.get("required", []),
            "missing": tpl.get("missing", []),
            "class_version": tpl.get("class_version")},
        "citation_reference_audit": {
            "present": True,
            "unresolved_refs": len(lint_result.get("unresolved_refs", [])),
            "unresolved_citations": len(lint_result.get("unresolved_citations", []))},
        "table_audit": {
            "present": True, "tables": len(lint_result.get("tables", [])),
            "column_mismatches": lint_result.get("summary", {}).get("table_column_mismatches", 0),
            "values_checked": (tval or {}).get("values_found", 0),
            "value_match_rate": (tval or {}).get("match_rate"),
            "values_unmatched": (tval or {}).get("unmatched_count", 0)},
        "math_audit": {
            "present": True, "issues": len(lint_result.get("math_issues", [])),
            "kinds": lint_result.get("summary", {}).get("math_issue_kinds", [])},
        "uncertainty_and_manual_review": {
            "present": True, "uncertainty": len(uncertain),
            "manual_review": len(ledger.manual)},
        "reproducibility_record": {
            "present": bool(repro.get("commands")), "engine": repro.get("engine"),
            "rounds": repro.get("rounds"),
            "template_version": repro.get("template_version"),
            "package_versions_resolver": repro.get("package_versions_resolver")},
        "supporting_files": {"present": True, "artifacts": len(artifacts)},
    }


def _contract_values(contract):
    if not contract:
        return {}
    if isinstance(contract, dict):
        return {k: {"requirement": v} for k, v in contract.items()}
    if isinstance(contract, list):
        return {str(k): {"requirement": "listed"} for k in contract}
    return {"raw": contract}


WRAPPER_KEYS = {"required_fields", "fields", "required", "output_fields",
                "schema", "output_contract", "contract", "properties", "required_properties"}


def _write_human_summary(path: Path, r: dict):
    lines = []
    lines.append(f"# Result — {r['case_id']}")
    lines.append("")
    lines.append(f"**Status:** `{r['status']}`  ")
    lines.append(f"**Engine:** `{r['compile'].get('engine')}`  ")
    lines.append(f"**Compile success:** `{r['compile'].get('success')}`  ")
    lines.append(f"**PDF:** `{r['target_artifact'].get('compiled_pdf')}`")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append(r["summary"])
    lines.append("")
    lines.append("## Changes")
    lines.append("")
    if r["changes"]:
        for c in r["changes"][:60]:
            lines.append(f"- `{c.get('id')}` **{c.get('rule')}** {c.get('file')}:{c.get('line')} "
                         f"`{c.get('before')}` → `{c.get('after')}`  \n  evidence: {c.get('evidence')}")
    else:
        lines.append("- no code changes applied")
    lines.append("")
    lines.append("## Unresolved / manual review")
    lines.append("")
    for u in r["uncertainty"][:40]:
        lines.append(f"- {json.dumps(u, ensure_ascii=False)}")
    if not r["uncertainty"]:
        lines.append("- none")
    lines.append("")
    lines.append("## Baseline vs Skill")
    lines.append("")
    cmp = r["comparison"]
    lines.append(f"- baseline: success={cmp['baseline'].get('success')}, "
                 f"errors={cmp['baseline'].get('error_count')}")
    lines.append(f"- skill: success={cmp['skill'].get('success')}, "
                 f"errors={cmp['skill'].get('error_count')}, changes={cmp['skill'].get('changes_applied')}")
    util.write_text(path, "\n".join(lines) + "\n")


# --- PHASE4: parse/case status, contract resolution, evidence, verification ---

CONTRACT_IDENTITY = {
    "case_id": "case_id", "input_id": "input_id", "status": "status",
    "case_status": "case_status", "parse": "parse", "summary": "summary",
    "main_result": "main_result", "result": "main_result", "output": "main_result",
    "target_artifact": "target_artifact", "target": "target_artifact",
    "artifacts": "artifacts", "artifact": "artifacts", "files": "artifacts",
    "sources": "sources", "source": "sources",
    "fact_source_map": "fact_source_map", "evidence": "answers",
    "changes": "changes", "change_records": "changes",
    "uncertainty": "uncertainty", "uncertainties": "uncertainty",
    "manual_review": "manual_review", "limitations": "limitations",
    "validation": "validation", "compile": "compile", "environment": "environment",
    "reproducibility": "reproducibility", "diagnostics": "diagnostics",
    "comparison": "comparison", "document_structure": "document_structure",
    "verification": "verification", "missing_information": "missing_information",
    "answers": "answers", "output_contract_resolution": "output_contract_resolution",
}
PATH_FIELDS = {
    "compiled_pdf_path": ("target_artifact", "compiled_pdf"),
    "pdf_path": ("target_artifact", "compiled_pdf"),
    "main_file": ("target_artifact", "main_file"),
    "tex_path": ("target_artifact", "main_file"),
    "source_file": ("target_artifact", "main_file"),
}


def _requested_fields(contract) -> list:
    fields = []
    if isinstance(contract, dict):
        for k, v in contract.items():
            if k in WRAPPER_KEYS:
                if isinstance(v, list):
                    fields += [str(x) for x in v]
                elif isinstance(v, dict):
                    fields += [str(x) for x in v.keys()]
                elif isinstance(v, str):
                    fields += [x for x in re.split(r"[,;、\s]+", v) if x]
            else:
                fields.append(str(k))
                if isinstance(v, list):
                    fields += [str(x) for x in v if isinstance(x, (str, int))]
                elif isinstance(v, dict):
                    fields += [str(x) for x in v.keys()]
    elif isinstance(contract, list):
        fields = [str(x) for x in contract]
    out = []
    for f in fields:
        f = f.strip()
        if f and f not in WRAPPER_KEYS and re.match(r"^[A-Za-z_][\w.-]*$", f) and f not in out:
            out.append(f)
    return out


def _contract_overrides(meta) -> dict:
    rin = meta.get("output_contract_resolution")
    out = {}
    if isinstance(rin, dict):
        for k, v in rin.items():
            if isinstance(v, dict):
                out[str(k)] = v.get("field") or v.get("result_key")
            elif isinstance(v, str):
                out[str(k)] = v
    elif isinstance(rin, list):
        for it in rin:
            if isinstance(it, dict):
                name = it.get("requested") or it.get("name") or it.get("field")
                tgt = it.get("result_key") or it.get("resolved_field") or it.get("field")
                if name and tgt:
                    out[str(name)] = str(tgt)
    return {k: v for k, v in out.items() if v}


def _empty(v) -> bool:
    # null / empty string / empty object are unanswered; an empty list is an explicit
    # "none of these" answer (e.g. no changes, no uncertainty) and counts as answered.
    return v is None or v == "" or (isinstance(v, dict) and not v)


def _resolve_contract(result, meta, summary):
    """Resolve each contract field to a real result key. No substring guessing:
    only exact known identities, explicit input resolution, or path/notes aliases."""
    requested = _requested_fields(meta.get("output_contract"))
    override = _contract_overrides(meta)
    resolution, missing = [], []
    for f in requested:
        target = override.get(f)
        if target is None and f in PATH_FIELDS:
            a, b = PATH_FIELDS[f]
            result[f] = (result.get(a) or {}).get(b)
            target = f
        if target is None and f.lower() in ("notes", "note", "remarks", "comment"):
            result.setdefault("notes", summary + " 限制：" +
                              "；".join(result.get("limitations", [])))
            target = "notes"
        if target is None:
            target = CONTRACT_IDENTITY.get(f)
        if target is None:
            resolution.append({"requested": f, "field": None, "required": True,
                               "status": "unresolved", "value_present": False,
                               "reason": "no semantic mapping; never guessed from the field name"})
            missing.append({"field": f, "resolved_field": None,
                            "category": "object_not_present",
                            "reason": "requested field has no known producer",
                            "detail": "semantics were not guessed from the field name"})
            continue
        val = result.get(target)
        if f not in result:
            result[f] = val
        nonempty = not _empty(val)
        resolution.append({"requested": f, "field": target, "required": True,
                           "status": "resolved" if nonempty else "empty",
                           "value_present": nonempty})
        if not nonempty:
            cat = ("object_not_present"
                   if target in ("compile", "target_artifact") or f in PATH_FIELDS
                   else "not_reported_in_source")
            missing.append({"field": f, "resolved_field": target, "category": cat,
                            "reason": "contract field is empty", "detail": ""})
    return resolution, missing


def _parse_status(main, materials, fileinfo) -> dict:
    chars = sum((m.get("chars") or 0) for m in materials)
    files = len((fileinfo or {}).get("all") or [])
    if main is not None and Path(main).exists():
        return {"status": "ok", "main_file": True, "files": files,
                "text_chars": chars, "reason": "LaTeX source found and readable"}
    if chars > 0 or files > 0:
        return {"status": "partial", "main_file": False, "files": files,
                "text_chars": chars,
                "reason": "no readable main .tex (material only or unextractable input)"}
    return {"status": "failed", "main_file": False, "files": 0, "text_chars": 0,
            "reason": "no readable input files"}


def _parse_aux_pages(compile_result):
    pages, pdf_pages = {}, None
    log = (compile_result or {}).get("log_text") or ""
    m = re.search(r"Output written on [^\n]*?\((\d+)\s+pages?", log)
    if m:
        pdf_pages = int(m.group(1))
    aux = None
    pdf = (compile_result or {}).get("pdf")
    if pdf:
        cand = Path(pdf).with_suffix(".aux")
        if cand.exists():
            aux = cand
    if aux and aux.exists():
        try:
            t = util.read_text(aux)
        except Exception:
            t = ""
        for m in re.finditer(r"\\newlabel\{([^}]*)\}\{\{([^}]*)\}\{(\d+)\}", t):
            pages[m.group(1).strip()] = int(m.group(3))
    return pages, pdf_pages


def _build_document_structure(sources, project, aux, lint_result, pdf_pages):
    items = []
    for p, t in sources.items():
        if p.suffix.lower() not in (".tex", ".ltx"):
            continue
        rel = util.safe_rel(p, project)

        def ln(pos):
            return t.count("\n", 0, pos) + 1

        for m in re.finditer(r"\\(section|subsection|subsubsection)\*?\{([^{}]*)\}", t):
            window = t[m.end():m.end() + 160]
            lm = re.search(r"\\label\{([^}]*)\}", window)
            label = lm.group(1).strip() if lm else None
            items.append({"kind": "section", "level": m.group(1), "title": m.group(2).strip(),
                          "label": label, "page": aux.get(label) if label else None,
                          "file": rel, "line": ln(m.start())})
        for m in re.finditer(r"\\begin\{(figure|table)\}(.*?)\\end\{\1\}", t, re.S):
            body = m.group(2)
            cap = re.search(r"\\caption(?:\[[^\]]*\])?\{([^{}]*)\}", body)
            lab = re.search(r"\\label\{([^}]*)\}", body)
            label = lab.group(1).strip() if lab else None
            items.append({"kind": m.group(1),
                          "caption": cap.group(1).strip() if cap else None,
                          "label": label, "page": aux.get(label) if label else None,
                          "file": rel, "line": ln(m.start())})
        for m in re.finditer(r"\\begin\{(equation|align|multline|gather)\*?\}"
                             r"(.*?)\\end\{\1\*?\}", t, re.S):
            lab = re.search(r"\\label\{([^}]*)\}", m.group(2))
            label = lab.group(1).strip() if lab else None
            items.append({"kind": "equation", "env": m.group(1), "label": label,
                          "page": aux.get(label) if label else None,
                          "file": rel, "line": ln(m.start())})
    for m in re.finditer(r"\\pagestyle\{([^}]*)\}|\\fancyhead", "\n".join(
            t for p, t in sources.items() if p.suffix.lower() in (".tex", ".ltx"))):
        pass
    bib = len((lint_result or {}).get("bib_entries", []))
    items.append({"kind": "references", "count": bib, "page": None})
    counts = {}
    for it in items:
        counts[it["kind"]] = counts.get(it["kind"], 0) + 1
    return {"items": items[:300], "counts": counts, "pdf_pages": pdf_pages}


def _build_answers(ledger, tval, aux, snapshot):
    answers = []
    for rec in (tval or {}).get("records", [])[:200]:
        answers.append({"kind": "table_value", "table": rec.get("table_index"),
                        "row": rec.get("row"), "column": rec.get("column"),
                        "value_index": rec.get("value_index"),
                        "value": rec.get("value"), "quote": rec.get("quote"),
                        "page": aux.get(rec.get("label")) if rec.get("label") else None,
                        "file": rec.get("file"), "origin": "project"})
    for c in ledger.changes:
        before = c.get("before")
        if before and len(str(before).strip()) >= 3:
            answers.append({"kind": "change", "file": c.get("file"),
                            "line": c.get("line"), "quote": str(before),
                            "value": c.get("after"), "page": None, "origin": "snapshot"})
    return answers


def _norm_ws(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _verify(result, resolution, answers, doc_struct, parse, compile_result,
            project, snapshot, materials, pdf_pages):
    checks = []

    def add(name, checked, verified, detail=""):
        status = "pass" if (checked == 0 or verified == checked) else "fail"
        checks.append({"name": name, "status": status, "checked": checked,
                       "verified": verified, "detail": detail})

    req = [r for r in resolution if r.get("required")]
    add("required_fields_nonempty", len(req),
        sum(1 for r in req if r.get("value_present")),
        "each contract field resolved to a non-empty value")
    add("contract_coverage", len(req),
        sum(1 for r in req if r.get("field") and r.get("field") in result),
        "every resolved field is mirrored on the result root")

    def read_base(ans):
        root = snapshot if ans.get("origin") == "snapshot" else project
        p = Path(root) / (ans.get("file") or "")
        try:
            return util.read_text(p) if p.exists() else ""
        except Exception:
            return ""

    quote_checked = quote_ok = 0
    for a in answers:
        q = _norm_ws(a.get("quote"))
        if not q:
            continue
        quote_checked += 1
        hit = False
        for root in (project, snapshot):
            p = Path(root) / (a.get("file") or "")
            try:
                if p.exists() and q in _norm_ws(util.read_text(p)):
                    hit = True
                    break
            except Exception:
                continue
        if hit:
            quote_ok += 1
    add("verbatim_quote", quote_checked, quote_ok,
        "each answer quote found verbatim in its source file")

    num_checked = num_ok = 0
    for a in answers:
        if a.get("kind") == "change":
            continue  # edit records are verified by verbatim_quote, not as facts
        toks = re.findall(r"\d+(?:[.,]\d+)?", str(a.get("value")))
        if not toks:
            continue
        num_checked += 1
        q = str(a.get("quote") or "")
        if all(t in q or t.replace(",", "") in q.replace(",", "") for t in toks):
            num_ok += 1
    add("numeric_traceability", num_checked, num_ok,
        "every number in an answer value appears in its quote")

    try:
        tval2 = provenance.audit_table_values(project, materials)
        cell = {(r.get("file"), r.get("table_index"), r.get("row"), r.get("column"),
                 r.get("value_index")): r.get("value")
                for r in tval2.get("records", [])}
    except Exception:
        cell = {}
    tab_checked = tab_ok = 0
    for a in answers:
        if a.get("kind") != "table_value":
            continue
        tab_checked += 1
        key = (a.get("file"), a.get("table"), a.get("row"), a.get("column"),
               a.get("value_index"))
        if cell.get(key) == a.get("value"):
            tab_ok += 1
    add("table_coherence", tab_checked, tab_ok,
        "table/row/column/value re-parsed and compared")

    pages = [it.get("page") for it in doc_struct.get("items", []) if it.get("page") is not None]
    pages += [a.get("page") for a in answers if a.get("page") is not None]
    if pdf_pages:
        add("page_range", len(pages), sum(1 for p in pages if 1 <= p <= pdf_pages),
            f"pages within 1..{pdf_pages}")
    else:
        add("page_range", len(pages), sum(1 for p in pages if p >= 1),
            "page numbers present are positive (pdf page count unavailable)")

    missing = result.get("missing_information") or []
    req_missing = [r for r in req if not r.get("value_present") or not r.get("field")]
    declared = {m.get("field") for m in missing}
    add("missing_declared", len(req_missing),
        sum(1 for r in req_missing if r.get("requested") in declared),
        "every unresolved required field has a missing_information entry")

    engine = result.get("environment", {}).get("engine")
    if not parse.get("main_file"):
        add("compile_or_degrade", 1, 1, "no LaTeX source to compile; no PDF claimed")
    elif engine is None:
        ok = parse.get("status") in ("ok", "partial") and not result.get("validation", {}).get("pdf_rendered")
        add("compile_or_degrade", 1, 1 if ok else 0, "no engine: degraded, no PDF claimed")
    else:
        ok = bool((compile_result or {}).get("success"))
        add("compile_or_degrade", 1, 1 if ok else 0, "engine present: reported compile success")

    checked = sum(c["checked"] for c in checks)
    verified = sum(c["verified"] for c in checks)
    return {"checks": checks, "checked": checked, "verified": verified,
            "pass": sum(1 for c in checks if c["status"] == "pass"),
            "fail": sum(1 for c in checks if c["status"] == "fail")}


def _case_status(parse, resolution, verification, missing_info) -> str:
    if parse.get("status") == "failed":
        return "failed"
    if missing_info:
        return "blocked"
    if parse.get("status") == "partial":
        return "incomplete"  # input only partly readable: never claim complete
    req = [r for r in resolution if r.get("required")]
    if any(not r.get("value_present") or not r.get("field") for r in req):
        return "blocked"
    if verification.get("fail"):
        return "incomplete"
    return "complete"

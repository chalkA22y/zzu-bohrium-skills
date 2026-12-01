#!/usr/bin/env python3
"""Real entry point for the structured-paper-notes skill.

Usage:
  python3 src/reproduce.py                        # /input -> /app/output
  python3 src/reproduce.py --in DIR --out DIR
  python3 src/reproduce.py --self-test
  python3 src/reproduce.py --version | --help

Writes result.json (contract output) and, unless --no-extraction,
extraction.json (audit trail). Exit codes: 0 result written; 1 --strict
warning / timeout with a result on disk; 2 usage or input error; 3 internal
error. Unexpected failures print a single ``error: <code>: <message>`` line.
"""
import os
import re
import sys
import json
import time
import argparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _find_scripts():
    cands = []
    env_dir = os.environ.get("SKILL_SCRIPTS")
    if env_dir:                                    # explicit override, highest priority
        cands.append(env_dir)
    cands += [
        os.path.join(ROOT, "scripts"),             # dev tree / skill package
        os.path.join(ROOT, "outputs", "scripts"),  # ARM bundle layout
        os.path.join(ROOT, "results", "scripts"),  # platform mirror copy
        os.path.join(HERE, "scripts"),
        os.path.join(os.getcwd(), "scripts"),
        os.path.join(os.getcwd(), "outputs", "scripts"),
    ]
    anc = HERE
    for _ in range(4):                             # fallback: up to 4 levels up
        parent = os.path.dirname(anc)
        if not parent or parent == anc:
            break
        anc = parent
        cands.append(os.path.join(anc, "scripts"))
        cands.append(os.path.join(anc, "outputs", "scripts"))
        cands.append(os.path.join(anc, "results", "scripts"))
    for c in cands:
        if os.path.isfile(os.path.join(c, "papertool.py")):
            return c
    sys.stderr.write("error: 3: could not locate scripts/ (papertool.py); searched:\n")
    for c in cands:
        sys.stderr.write("  %s\n" % c)
    return None


SCRIPTS = _find_scripts()
if SCRIPTS is None:
    sys.exit(3)
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

PKG_ROOT = os.path.dirname(SCRIPTS)

import papertool  # noqa: E402


SIX_FIELDS = ("research_question", "data", "methods", "findings",
              "conclusions", "limitations")
MAY_BE_EMPTY = {"missing_information", "uncertainty", "uncertainties",
                "missing_fields", "change_records"}

# Exact contract-key -> internal-path mapping. No substring/name guessing:
# an unknown key is reported as missing instead of being filled by a guess.
CONTRACT_SOURCES = {
    "case_id": "case_id", "status": "status", "parse": "parse",
    "parse_status": "parse.status", "case_status": "case_status",
    "summary": "reading_result.summary",
    "paper_card": "reading_result.paper_card",
    "sections": "reading_result.outline", "outline": "reading_result.outline",
    "knowledge_points": "reading_result.knowledge_points",
    "evidence": "evidence", "anchors": "evidence",
    "answers": "reading_result.answers",
    "document_structure": "document_structure",
    "verification": "verification",
    "missing_information": "missing_information",
    "missing_fields": "missing_fields",
    "uncertainty": "uncertainty", "uncertainties": "uncertainty",
    "input": "input", "metrics": "metrics", "sources": "sources",
    "change_records": "change_records",
}


def _path_get(result, path):
    cur = result
    for part in (path or "").split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def _norm(t):
    return " ".join((t or "").split())


def _squash(t):
    return re.sub(r"[\s\u00a0\-]+", "", t or "").lower()


def _contract(case):
    contract = None
    if isinstance(case, dict):
        contract = (case.get("output_contract") or case.get("outputContract")
                    or case.get("output"))
    required = []
    if isinstance(contract, list):
        required = [(str(x), None) for x in contract]
    elif isinstance(contract, dict):
        rf = (contract.get("required_fields") or contract.get("required")
              or contract.get("fields"))
        if isinstance(rf, list):
            names = [str(x) for x in rf]
        else:
            names = [k for k in contract.keys() if not str(k).startswith("_")]
        for name in names:
            spec = contract.get(name)
            src = None
            if isinstance(spec, dict):
                src = spec.get("source") or spec.get("from") or spec.get("internal")
            required.append((name, src))
    elif isinstance(case, dict) and isinstance(case.get("required_fields"), list):
        required = [(str(x), None) for x in case["required_fields"]]
    if not required:
        # No declared contract: validate the core deliverables only.
        required = [("case_id", None), ("summary", None), ("paper_card", None)]
    return contract, required


def _satisfied(name, value):
    if name == "paper_card":
        return isinstance(value, dict) and all(value.get(f) for f in SIX_FIELDS)
    if name in ("sections", "outline"):
        return bool(value)
    if name == "document_structure":
        return bool(value) and (value.get("page_count") or 0) > 0
    if name in MAY_BE_EMPTY:
        return value is not None
    if name in ("status", "case_status", "parse", "parse_status"):
        return bool(value)
    return value not in (None, "", [], {}, ())


def _finalize(result, case, ext):
    """Split parse status from case status, resolve the contract, verify."""
    inp = result.get("input", {}) or {}
    page_count = inp.get("pages", 0) or 0
    extractor = inp.get("extractor", "none")
    old = result.get("status")
    if page_count <= 0 or extractor == "none":
        pstatus = "failed"
    elif old == "partial":
        pstatus = "partial"
    elif old == "unable":
        pstatus = "partial"
    else:
        pstatus = "ok"
    result["parse"] = {"status": pstatus, "pages": page_count,
                       "extractor": extractor,
                       "characters": inp.get("characters", 0)}

    contract, required = _contract(case)
    if contract is not None:
        result["output_contract"] = contract

    entries, missing = [], []
    for name, src_override in required:
        src = src_override or CONTRACT_SOURCES.get(name)
        value = _path_get(result, src) if src else None
        entry = {"field": name, "source": src, "required": True}
        if src is None:
            entry.update(status="missing",
                         reason="no declared source for this key (not guessed from its name)")
            result[name] = None
            missing.append({"field": name, "kind": "object_not_present",
                            "detail": "contract key has no declared source mapping"})
        else:
            ok = _satisfied(name, value)
            empties = []
            if name == "paper_card" and isinstance(value, dict):
                empties = [f for f in SIX_FIELDS if not value.get(f)]
                if empties:
                    ok = False
                    for f in empties:
                        missing.append({
                            "field": "paper_card." + f,
                            "kind": "parse_failed" if pstatus == "failed" else "not_reported_in_source",
                            "detail": "required field has no evidence-backed value",
                        })
            result[name] = value
            entry.update(status="resolved" if ok else "unresolved",
                         reason="ok" if ok else "empty or incomplete")
            if not ok and not empties:
                missing.append({
                    "field": name,
                    "kind": "parse_failed" if pstatus == "failed" else "not_reported_in_source",
                    "detail": "required field has no evidence-backed value",
                })
        entries.append(entry)

    result["output_contract_resolution"] = {
        "fields": entries,
        "by_field": {e["field"]: e for e in entries},
        "note": "mapping is exact-key only; unknown keys are missing, never guessed from substrings",
    }

    # Evidence / answer checks.
    ev = result.get("evidence", []) or []
    blocks = {b["id"]: b for b in (ext or {}).get("blocks", [])}
    pages_map = {p["page"]: p["text"] for p in (ext or {}).get("pages", [])}
    quote_ok = page_ok = 0
    for e in ev:
        b = blocks.get(e.get("block_id"))
        if b is not None and _norm(e.get("quote", "")) in b.get("text", ""):
            quote_ok += 1
        if (isinstance(e.get("page"), int) and 1 <= e["page"] <= page_count
                and b is not None and e["page"] == b.get("page")):
            page_ok += 1

    answers = _path_get(result, "reading_result.answers") or []
    ans_bad, num_checked, num_ok = [], 0, 0
    table_checked = table_ok = 0
    for a in answers:
        q = a.get("quote") or a.get("answer", "")
        pg = a.get("page", (a.get("anchor") or {}).get("page"))
        if not isinstance(pg, int) or not (1 <= pg <= page_count):
            ans_bad.append({"where": "answer", "issue": "page out of range"})
        elif ext is not None and _squash(q) not in _squash(pages_map.get(pg, "")):
            ans_bad.append({"where": "answer", "issue": "quote not found verbatim on cited page"})
        for n in a.get("numbers", []):
            num_checked += 1
            if n in q:
                num_ok += 1
            else:
                ans_bad.append({"where": "answer", "issue": "number not in quote: %s" % n})
        if a.get("table") is not None or a.get("kind") == "table_cell":
            table_checked += 1
            row, col, val = a.get("row"), a.get("column"), a.get("value")
            if all(x is not None for x in (row, col, val)) and str(val) in q:
                table_ok += 1
            else:
                ans_bad.append({"where": "table answer",
                                "issue": "row/column/value not consistent with quote"})

    checks = []

    def add(name, status, passed=0, failed=0, detail=""):
        checks.append({"check": name, "status": status, "passed": passed,
                       "failed": failed, "detail": detail})

    req_ok = sum(1 for e in entries if e["status"] == "resolved")
    add("required_fields_nonempty", "pass" if req_ok == len(entries) else "fail",
        req_ok, len(entries) - req_ok, "contract required fields with non-empty values")
    src_ok = sum(1 for e in entries if e.get("source"))
    add("contract_coverage", "pass" if src_ok == len(entries) else "fail",
        src_ok, len(entries) - src_ok, "required keys resolved to a declared source")
    if ev:
        add("page_range_valid", "pass" if page_ok == len(ev) else "fail",
            page_ok, len(ev) - page_ok, "evidence pages inside 1..page_count and matching block page")
        add("quote_verbatim", "pass" if quote_ok == len(ev) else "fail",
            quote_ok, len(ev) - quote_ok, "evidence quotes verbatim in their block")
    else:
        add("page_range_valid", "fail" if pstatus == "failed" else "pass",
            0, 1 if pstatus == "failed" else 0, "no evidence produced")
        add("quote_verbatim", "fail" if pstatus == "failed" else "pass",
            0, 1 if pstatus == "failed" else 0, "no evidence produced")
    add("numbers_traced", "pass" if num_ok == num_checked else "fail",
        num_ok, num_checked - num_ok, "answer numbers found in their quote")
    add("table_consistency", "pass" if table_ok == table_checked else "fail",
        table_ok, table_checked - table_ok,
        "table answers with row/column/value in quote (n/a if no table answers)")
    good_missing = sum(1 for m in missing if m.get("kind") in
                       ("object_not_present", "not_reported_in_source", "parse_failed"))
    add("missing_declared", "pass" if good_missing == len(missing) else "fail",
        good_missing, len(missing) - good_missing,
        "every missing required item has a declared kind")

    result["missing_information"] = missing
    result["missing_fields"] = list(dict.fromkeys(
        [m["field"] for m in missing] + list(result.get("missing_fields") or [])))
    result["verification"]["checks"] = checks
    result["verification"]["summary"] = {
        "total": len(checks),
        "passed": sum(1 for c in checks if c["status"] == "pass"),
        "failed": sum(1 for c in checks if c["status"] == "fail"),
    }

    critical = {c["status"] for c in checks
                if c["check"] in ("required_fields_nonempty", "contract_coverage",
                                  "page_range_valid", "quote_verbatim",
                                  "numbers_traced", "table_consistency")}
    if pstatus == "failed":
        cstatus = "failed"
    elif missing or "fail" in critical:
        cstatus = "blocked"
    elif req_ok == len(entries):
        cstatus = "complete"
    else:
        cstatus = "incomplete"

    result["case_status"] = cstatus
    result["status_class"] = cstatus
    if pstatus == "failed":
        result["status"] = "unable"
    elif cstatus == "complete":
        result["status"] = "success"
    else:
        result["status"] = "partial"
    return result


def _default_input():
    if os.path.isdir("/input"):
        return "/input"
    if os.path.isdir("/app/input"):
        return "/app/input"
    return os.path.join(ROOT, "examples")


def _default_output():
    if os.path.isdir("/app"):
        return "/app/output"
    return os.path.join(ROOT, "evidence", "output")


# --------------------------------------------------------------------------
# Self-test
# --------------------------------------------------------------------------
def _golden_path():
    return os.path.join(PKG_ROOT, "examples", "expected_result.example.json")


def _self_test():
    checks = []

    def ck(name, cond):
        checks.append((name, bool(cond)))

    examples = os.path.join(PKG_ROOT, "examples")
    ck("scripts_located", SCRIPTS is not None and os.path.isdir(SCRIPTS))
    ck("version_nonempty", bool(papertool.VERSION))
    ck("examples_present", os.path.isdir(examples))

    _case, _task = papertool.load_case(examples)
    result = papertool.build_result(examples, case=_case, task_text=_task)
    _files = papertool.discover_inputs(examples)
    _primary = _files[0] if _files else None
    _pages, _backend, _ = papertool.extract_document(_primary)
    _sections, _blocks, _sw, _gtext = papertool.build_structure(_pages)
    _ext = papertool.dump_extraction(_pages, _sections, _blocks)
    result = _finalize(result, _case, _ext)
    rr = result.get("reading_result", {}) or {}
    card = rr.get("paper_card", {}) or {}

    ck("example_status_success", result.get("status") == "success")
    ck("status_class_complete", result.get("status_class") == "complete")
    ck("six_core_fields", all(f in card for f in (
        "research_question", "data", "methods", "findings", "conclusions", "limitations")))
    ck("preconditions_present", "preconditions" in card)
    ck("summary_present", bool(rr.get("summary")))
    ck("summary_points_anchored",
       all(p.get("evidence_id") and p.get("anchor") for p in rr.get("summary_points", [])))
    ck("verification_present", "machine_verifiable" in (result.get("verification") or {}))
    ck("missing_fields_is_list", isinstance(result.get("missing_fields"), list))
    ck("answers_field_present", "answers" in rr)
    ck("figures_tables_present", "figures_tables" in rr)
    ck("knowledge_points_present", "knowledge_points" in rr)
    ck("parse_status_ok", (result.get("parse") or {}).get("status") == "ok")
    ck("case_status_complete", result.get("case_status") == "complete")
    ck("contract_resolution_present", "fields" in (result.get("output_contract_resolution") or {}))
    ck("document_structure_paged",
       (result.get("document_structure") or {}).get("page_count", 0) > 0)
    ck("verification_checks_ge_7",
       len((result.get("verification") or {}).get("checks", [])) >= 7)

    ev = result.get("evidence", []) or []
    ck("evidence_min_5", len(ev) >= 5)

    files = papertool.discover_inputs(examples)
    primary = files[0] if files else None
    pages, backend, _ = papertool.extract_document(primary)
    sections, blocks, sw, gtext = papertool.build_structure(pages)
    ext = papertool.dump_extraction(pages, sections, blocks)
    by_id = {b["id"]: b for b in blocks}
    all_verbatim = all(
        papertool.norm_ws(e.get("quote", "")) in by_id.get(e.get("block_id"), {}).get("text", "")
        for e in ev)
    ck("anchors_verbatim", all_verbatim)
    pos_ok = all(
        e.get("page") == by_id.get(e.get("block_id"), {}).get("page")
        and e.get("section") == by_id.get(e.get("block_id"), {}).get("section")
        and e.get("paragraph") == by_id.get(e.get("block_id"), {}).get("paragraph")
        for e in ev)
    ck("anchors_position", pos_ok)
    gt = ext.get("global_text", "")
    char_ok = all(
        isinstance(e.get("char_start"), int)
        and gt[e["char_start"]:e.get("char_end")] == papertool.norm_ws(e.get("quote", ""))
        for e in ev)
    ck("anchors_char_offsets", char_ok)

    outline = rr.get("outline", []) or []
    ck("outline_min_3", len(outline) >= 3)
    src_titles = {papertool.norm_key(s["title"]) for s in sections}
    ck("outline_titles_match", all(papertool.norm_key(o.get("title", "")) in src_titles
                                   for o in outline))
    ck("outline_has_hierarchy", all("level" in o and "parent_id" in o for o in outline))
    ck("markdown_renders", papertool.render_markdown(result).startswith("# "))

    gp = _golden_path()
    golden_ok = False
    if os.path.isfile(gp):
        with open(gp, "r", encoding="utf-8") as f:
            golden = json.load(f)
        golden_ok = (result == golden)
    ck("golden_matches", golden_ok)

    passed = sum(1 for _, ok in checks if ok)
    total = len(checks)
    if passed == total:
        print("SELF-TEST OK %d/%d" % (passed, total))
        return 0
    print("SELF-TEST FAILED %d/%d" % (passed, total))
    for name, ok in checks:
        if not ok:
            print("  FAIL %s" % name)
    return 1


def _write_json(path, data):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _strict_violations(result):
    v = []
    if result.get("status") != "success":
        v.append("status=%s" % result.get("status"))
    if result.get("uncertainty"):
        v.append("uncertainty=%d" % len(result["uncertainty"]))
    if result.get("missing_fields"):
        v.append("missing_fields=%s" % ",".join(result["missing_fields"][:6]))
    if (result.get("metrics") or {}).get("evidence_items", 0) == 0:
        v.append("no evidence")
    return v


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="reproduce.py",
        description="Build section-aligned, source-anchored structured notes.")
    ap.add_argument("--input", "--in", dest="input", default=_default_input(),
                    help="input directory (default /input)")
    ap.add_argument("--output", "--out", dest="output", default=_default_output(),
                    help="output directory (default /app/output)")
    ap.add_argument("--case", default=None, help="optional explicit case.json path")
    ap.add_argument("--self-test", action="store_true",
                    help="run built-in checks and print SELF-TEST OK n/n")
    ap.add_argument("--json", dest="json_copy", default=None,
                    help="also write a machine-readable copy of the result to this path")
    ap.add_argument("--strict", action="store_true",
                    help="exit 1 if the result has warnings/missing fields")
    ap.add_argument("--timeout", type=float, default=None,
                    help="soft wall-clock budget in seconds; writes partial then exits 1")
    ap.add_argument("--no-extraction", action="store_true", help="do not write extraction.json")
    ap.add_argument("--markdown", action="store_true",
                    help="also write a human-readable notes.md next to result.json")
    ap.add_argument("--version", action="version",
                    version="structured-paper-notes %s" % papertool.VERSION)
    args = ap.parse_args(argv)

    if args.self_test:
        return _self_test()

    started = time.time()
    os.makedirs(args.output, exist_ok=True)
    input_dir = os.path.abspath(args.input)
    out_path = os.path.join(args.output, "result.json")

    try:
        case, task_text = papertool.load_case(input_dir)
        if args.case:
            try:
                with open(args.case, "r", encoding="utf-8", errors="replace") as f:
                    case = json.load(f)
            except Exception as e:
                case = {"_case_load_error": str(e)}

        # Partial-first: guarantee something honest on disk before heavy work,
        # so a budget/timeout kill never leaves an empty output.
        _write_json(out_path, papertool._empty_result(
            input_dir, case, task_text, "partial",
            "pipeline started; partial placeholder to be replaced by the final result.", []))

        result = papertool.build_result(input_dir, case=case, task_text=task_text)

        if args.timeout is not None and (time.time() - started) > args.timeout:
            result["status"] = "partial"
            result["status_class"] = papertool.STATUS_CLASS.get("partial", "partial")
            result.setdefault("uncertainty", []).append({
                "kind": "timeout",
                "detail": "超过 %.1fs 预算，交付当前可确认的部分。" % args.timeout,
            })

        ext = None
        if True:
            try:
                files = papertool.discover_inputs(input_dir)
                primary = None
                for p in files:
                    if p.lower().endswith(".pdf"):
                        primary = p
                        break
                primary = primary or (files[0] if files else None)
                if primary:
                    pages, backend, warnings = papertool.extract_document(primary)
                    sections, blocks, sw, gtext = papertool.build_structure(pages)
                    ext = papertool.dump_extraction(pages, sections, blocks)
                    if not args.no_extraction:
                        _write_json(os.path.join(args.output, "extraction.json"), ext)
                        print("wrote extraction.json (pages=%d, blocks=%d)" % (len(pages), len(blocks)))
            except Exception as e:
                print("warning: extraction.json not written: %s" % e, file=sys.stderr)

        sem_path = os.path.join(args.output, "semantic.json")
        if not os.path.isfile(sem_path):
            alt = os.path.join(input_dir, "semantic.json")
            if os.path.isfile(alt):
                sem_path = alt
        if os.path.isfile(sem_path):
            try:
                import merge_semantic
                merged = merge_semantic.merge_files(result, sem_path, ext)
                merged["change_records"].append({
                    "step": "semantic_merge",
                    "source": os.path.basename(sem_path),
                    "note": "仅接受能在原文 block 中逐字匹配的引用；未匹配项被拒绝并记入 uncertainty。",
                })
                result = merged
            except Exception as e:
                result.setdefault("uncertainty", []).append({
                    "kind": "semantic_merge_failed",
                    "detail": "semantic.json 合并失败，保留确定性结果：%s" % e,
                })

        result = _finalize(result, case, ext)

        _write_json(out_path, result)
        print("wrote %s (status=%s, evidence=%d)" % (
            out_path, result.get("status"), len(result.get("evidence", []))))

        if args.json_copy:
            _write_json(args.json_copy, result)
            print("wrote %s" % args.json_copy)

        if args.markdown:
            md_path = os.path.join(args.output, "notes.md")
            with open(md_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(papertool.render_markdown(result))
            print("wrote %s" % md_path)

        if args.timeout is not None and any(
                u.get("kind") == "timeout" for u in result.get("uncertainty", [])):
            return 1
        if args.strict:
            violations = _strict_violations(result)
            if violations:
                print("strict: failed (%s)" % "; ".join(violations))
                return 1
        return 0
    except Exception as e:
        try:
            err = papertool._empty_result(
                input_dir, {}, "", "unable",
                "internal error: %s" % e, [])
            _write_json(out_path, err)
        except Exception:
            pass
        sys.stderr.write("error: 3: %s\n" % e)
        return 3


if __name__ == "__main__":
    sys.exit(main())

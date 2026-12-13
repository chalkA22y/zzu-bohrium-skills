#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test for the graphical-abstract skill.

Runs the deterministic pipeline over every bundled `examples/*` case and asserts
the contract outputs are produced and internally consistent. Also runs negative
tests that prove the anti-fabrication validator is NOT vacuous (a fabricated
number and a missing source must both FAIL).

Exit code 0 = every assertion passed. Each assertion is recorded in
`--outdir/SELFTEST.json`.

Standard-library-only orchestration; the pipeline itself uses Pillow/reportlab
only where they are available and records degradation honestly otherwise.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve()
SCRIPTS = HERE.parent
sys.path.insert(0, str(SCRIPTS))

from ga_core import dump_json, load_json  # noqa: E402
from ga_pipeline import run  # noqa: E402
from ga_validate import validate  # noqa: E402


def _epath() -> Path:
    # examples dir next to scripts/, or under a packaged layout
    cands = [
        SCRIPTS.parent / "examples",
        SCRIPTS.parent / "outputs" / "examples",
        SCRIPTS.parent / "results" / "examples",
    ]
    for c in cands:
        if c.is_dir():
            return c
    return SCRIPTS.parent / "examples"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default=None, help="where to write per-case + SELFTEST")
    args = ap.parse_args(argv)

    examples = _epath()
    # Default to a temp dir OUTSIDE the package: the run writes .svg/.png/.pdf
    # which are runtime artifacts and must not land inside the submitted bundle.
    out = Path(args.outdir) if args.outdir else Path(tempfile.mkdtemp(prefix="ga-selftest-"))
    out.mkdir(parents=True, exist_ok=True)
    print(f"outdir: {out}")

    results = []
    failures = 0
    total_assert = 0

    def check(case, name, cond, detail, actual=None, expect=None):
        nonlocal failures, total_assert
        total_assert += 1
        ok = bool(cond)
        if not ok:
            failures += 1
        results.append({"case": case, "name": name, "ok": ok,
                        "detail": detail, "actual": actual, "expect": expect})
        mark = "PASS" if ok else "FAIL"
        print(f"  [{mark}] {case} :: {name}  {detail}")

    if not examples.is_dir():
        print(f"no examples dir at {examples}", file=sys.stderr)
        return 2

    case_dirs = sorted([d for d in examples.iterdir() if d.is_dir()
                        and not d.name.startswith(("_", ".")) and (d / "case.json").is_file()])
    if not case_dirs:
        print("no example cases found", file=sys.stderr)
        return 2

    for cd in case_dirs:
        print(f"== case {cd.name} ==")
        case = load_json(cd / "case.json")
        spec = load_json(cd / "spec.json")
        src_file = cd / "source.txt"
        source_text = src_file.read_text(encoding="utf-8") if src_file.is_file() else ""

        case_out = out / cd.name
        result = run(str(cd / "case.json"), str(cd / "spec.json"),
                     str(src_file) if src_file.is_file() else None,
                     str(case_out))

        # ---- contract: every field resolved + non-empty -----------------
        resolution = result.get("output_contract_resolution", [])
        contract = case.get("output_contract", {})
        check(cd.name, "contract_all_resolved",
              len(resolution) == len(contract),
              f"{len(resolution)}/{len(contract)} fields resolved")
        for r in resolution:
            fld = r["field"]
            val = result.get(fld)
            nonempty = val not in (None, "", [], {})
            check(cd.name, f"field_{fld}_nonempty", nonempty,
                  f"field {fld} -> {r['matched_producer']} value={'set' if nonempty else 'EMPTY'}")

        check(cd.name, "case_id_present",
              result.get("case_id") == case.get("case_id"),
              f"case_id={result.get('case_id')}")

        # ---- artifacts ---------------------------------------------------
        svg_path = Path(case_out) / "graphic.svg"
        png_path = Path(case_out) / "graphic.png"
        pdf_path = Path(case_out) / "graphic.pdf"
        check(cd.name, "svg_produced", svg_path.is_file(),
              f"svg exists {svg_path.name}")
        if svg_path.is_file():
            txt = svg_path.read_text(encoding="utf-8")
            check(cd.name, "svg_is_svg", "<svg" in txt and "</svg>" in txt,
                  "svg has <svg>...</svg>")
            check(cd.name, "svg_layered", 'id="entities"' in txt and 'id="relations"' in txt,
                  "svg has entities + relations layer groups")
            check(cd.name, "svg_text_editable", "<text" in txt,
                  "svg text is real <text> elements")
            check(cd.name, "svg_provenance_attrs", 'data-kind=' in txt and 'data-source=' in txt,
                  "svg elements carry data-kind/data-source attributes")

        try:
            import PIL  # noqa: F401
            has_pil = True
        except Exception:
            has_pil = False
        if has_pil:
            check(cd.name, "png_produced", png_path.is_file() and png_path.stat().st_size > 100,
                  "png exists and non-trivial")

        try:
            import reportlab  # noqa: F401
            has_rl = True
        except Exception:
            has_rl = False
        if has_rl:
            check(cd.name, "pdf_produced", pdf_path.is_file() and pdf_path.stat().st_size > 100,
                  "pdf exists and non-trivial")

        # ---- traceability ------------------------------------------------
        trace = result.get("traceability", [])
        n_expect = (len(spec.get("entities") or []) + len(spec.get("relations") or [])
                    + len(spec.get("methods") or []) + len(spec.get("findings") or [])
                    + len(spec.get("data_series") or []) + 2)  # rq + conclusion
        check(cd.name, "trace_count", len(trace) == n_expect,
              f"trace has {len(trace)} entries (expect {n_expect})")
        check(cd.name, "trace_all_sourced",
              all(t.get("source_present") for t in trace),
              "every trace entry has a source")

        # ---- validation (positive: clean spec passes all scientific checks)
        v = validate(spec, source_text)
        check(cd.name, "validation_no_fail", v["totals"]["failed"] == 0,
              f"{v['totals']['failed']} failed checks (expect 0)")

        # ---- negative: fabricated number must be caught ------------------
        import copy
        bad = copy.deepcopy(spec)
        bad["findings"][0]["value"] = "9999%"
        bv = validate(bad, source_text)
        check(cd.name, "negative_fabricated_number_caught",
              bv["totals"]["number_failed"] >= 1,
              f"fabricated number flagged ({bv['totals']['number_failed']} number fails)")

        # ---- negative: missing source must be caught ---------------------
        bad2 = copy.deepcopy(spec)
        bad2["entities"][0]["source"] = ""
        bv2 = validate(bad2, source_text)
        check(cd.name, "negative_missing_source_caught",
              bv2["totals"]["failed"] >= 1,
              f"missing source flagged ({bv2['totals']['failed']} fails)")

    # ---- summary ---------------------------------------------------------
    dump_json({"assertions": results, "total": total_assert, "failed": failures},
              out / "SELFTEST.json")
    print(f"\nSELF-TEST summary: {total_assert} assertions, {failures} failed")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
#!/usr/bin/env python3
"""Deterministic single-pass baseline for fair comparison.

Runs the same input and same detected engine once, without repair or reruns.
This is NOT the official base Agent; it is a transparent, reproducible lower bound
used to measure the skill's incremental repair/completeness gains.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import compile as compile_mod, discover, lint, util  # noqa: E402
from scripts import pipeline  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", "-i", required=True)
    ap.add_argument("--work", "-w", default=str(Path(tempfile.gettempdir()) / "latex-doctor-baseline"))
    ap.add_argument("--out", "-o", default=None)
    ap.add_argument("--timeout", type=int, default=150)
    a = ap.parse_args(argv)
    inp = Path(a.case).resolve()
    work = Path(a.work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    project = discover.copy_project(inp, work)
    main = discover.find_main_tex(project)
    eng = compile_mod.detect_engine(project, main)
    res = pipeline._run_baseline(project, main, eng["chosen"], work, a.timeout)
    res["case_id"] = discover.load_case(inp)["case_id"]
    res["engine_versions"] = eng["versions"]
    out = Path(a.out) if a.out else work / "baseline.json"
    util.write_json(out, res)
    print(json.dumps({k: res[k] for k in ("case_id", "success", "error_count", "pdf_exists",
                                          "engine", "template_missing") if k in res}, ensure_ascii=False))
    print("written:", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

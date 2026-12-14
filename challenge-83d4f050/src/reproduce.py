#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ARM entrypoint for the biological-mechanism/pathway drawing skill.

Two modes, both layout-agnostic (works from the developer tree, the skill
package `/skills/weekly-skill`, and the ARM bundle `outputs/scripts/…`):

  * default (no --case)  → run the bundled self-test (reproduces every number a
    reviewer sees in examples; this is the "script the author ran" evidence).
  * `--case CASE`        → run the END-TO-END pipeline on a real case (S0
    fail-safe: writes /app/output/result.json even when no spec/material is
    present, and always exits 0 — a partial/blocked result is a valid delivery,
    not a crash).

Usage:
    python src/reproduce.py                             # self-test
    python src/reproduce.py --case /input/case.json --out /app/output \
        [--task /input/task.md] [--spec /app/work/spec.json]

Standard library only, deterministic, no network, no model calls.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve()
ROOT = HERE.parents[1]


def find_script(root: Path, name: str) -> Path | None:
    direct = [
        root / "scripts" / name,
        root / "outputs" / "scripts" / name,
        root / "results" / "scripts" / name,
        root.parent / "scripts" / name,
    ]
    for p in direct:
        if p.is_file():
            return p
    for p in sorted(root.glob("skills/*/scripts/" + name)):
        if p.is_file():
            return p
    for p in sorted(root.glob("*/scripts/" + name)):
        if p.is_file():
            return p
    return None


def _run(script: Path, args, cwd: Path) -> int:
    import os
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    cmd = [sys.executable, str(script)] + args
    print("+ " + " ".join(cmd), flush=True)
    return subprocess.call(cmd, cwd=str(cwd), env=env)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Biological-mechanism/pathway entrypoint.")
    ap.add_argument("--case", default=None, help="process this case.json end-to-end")
    ap.add_argument("--task", default=None, help="task.md (only with --case)")
    ap.add_argument("--out", default=None, help="output dir (only with --case)")
    ap.add_argument("--spec", default=None, help="optional refined spec.json (only with --case)")
    ap.add_argument("--material", default=None, help="optional material text file (only with --case)")
    ap.add_argument("--outdir", default=None, help="self-test output dir (default mode)")
    args = ap.parse_args(argv)

    if args.case:
        pipeline = find_script(ROOT, "pipeline.py")
        if pipeline is None:
            print("cannot find scripts/pipeline.py under %s" % ROOT, file=sys.stderr)
            return 2
        out = args.out or "/app/output"
        pas = ["--case", args.case, "--out", out]
        if args.task:
            pas += ["--task", args.task]
        if args.spec:
            pas += ["--spec", args.spec]
        if args.material:
            pas += ["--material", args.material]
        return _run(pipeline, pas, pipeline.parent.parent)

    runner = find_script(ROOT, "run_examples.py")
    if runner is None:
        print("cannot find scripts/run_examples.py under %s" % ROOT, file=sys.stderr)
        return 2
    outdir = args.outdir
    pas = ["--outdir", outdir] if outdir else []
    return _run(runner, pas, runner.parent.parent)


if __name__ == "__main__":
    raise SystemExit(main())
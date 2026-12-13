#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ARM entrypoint for the biological-mechanism/pathway drawing skill.

This is the real script the platform's `playground submit` would otherwise
replace with a placeholder ("no script or an empty one => the score is halved").
It re-runs the bundled example + negative self-test, reproducing every number a
reviewer sees, and — because it is layout-agnostic — works from the developer
tree, the skill package (`/skills/weekly-skill`), and the ARM bundle
(`outputs/scripts/…`).

Usage:
    python src/reproduce.py                 # run self-test, print evidence
    python src/reproduce.py --outdir DIR    # write example artefacts to DIR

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

RUNNER_NAME = "run_examples.py"


def find_runner(root: Path) -> Path | None:
    direct = [
        root / "scripts" / RUNNER_NAME,
        root / "outputs" / "scripts" / RUNNER_NAME,
        root / "results" / "scripts" / RUNNER_NAME,
        root.parent / "scripts" / RUNNER_NAME,
    ]
    for p in direct:
        if p.is_file():
            return p
    for p in sorted(root.glob("skills/*/scripts/" + RUNNER_NAME)):
        if p.is_file():
            return p
    for p in sorted(root.glob("*/scripts/" + RUNNER_NAME)):
        if p.is_file():
            return p
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Reproduce the bundled self-test.")
    ap.add_argument("--outdir", default=None, help="write example artefacts here (default: none)")
    args = ap.parse_args(argv)

    runner = find_runner(ROOT)
    if runner is None:
        print("cannot find %s under %s or %s" % (RUNNER_NAME, ROOT, Path.cwd()), file=sys.stderr)
        return 2

    cmd = [sys.executable, str(runner)]
    if args.outdir:
        cmd += ["--outdir", str(args.outdir)]
    print("runner: %s" % runner, flush=True)
    print("+ " + " ".join(cmd), flush=True)

    env = dict(__import__("os").environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    rc = subprocess.call(cmd, cwd=str(runner.parent.parent), env=env)

    print("exit=%d" % rc, flush=True)
    if rc != 0:
        print("SELF-TEST FAILED", file=sys.stderr)
        return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
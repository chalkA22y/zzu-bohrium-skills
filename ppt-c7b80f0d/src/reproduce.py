#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""paper2ppt -- the real ARM entry point (replaces the playground placeholder).

Runs the end-to-end paper->PPT pipeline either on the platform contract
(/input/case.json -> /app/output) or on the bundled example, and exits 0 only when the
run succeeds. Layout-agnostic: it locates scripts/ in dev-tree, ARM-bundle and installed
layouts (see `find_scripts`).

Usage
-----
    python src/reproduce.py                        # run /input/case.json -> /app/output
    python src/reproduce.py --case X --out Y      # explicit input/output
    python src/reproduce.py --self-test           # regenerate the bundled example, exit non-zero on any failed check

Standard library + python-pptx only; no network, no model calls, deterministic.
"""
from __future__ import annotations

import argparse
import os
import sys

# Never write .pyc/__pycache__ when the pipeline runs: keeps the skill package clean.
sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

SEARCHED: list[str] = []


def find_scripts() -> str | None:
    cands = []
    env = os.environ.get("SKILL_SCRIPTS")
    if env:
        cands.append(env)
    cands += [
        os.path.join(ROOT, "scripts"),
        os.path.join(ROOT, "skills", "scripts"),
        os.path.join(ROOT, "outputs", "scripts"),
        os.path.join(ROOT, "results", "scripts"),
        os.path.join(HERE, "scripts"),
        os.path.join(os.getcwd(), "scripts"),
        os.path.join(os.getcwd(), "outputs", "scripts"),
    ]
    sk = os.path.join(ROOT, "skills")
    if os.path.isdir(sk):
        for name in sorted(os.listdir(sk)):
            cands.append(os.path.join(sk, name, "scripts"))
    anc = HERE
    for _ in range(4):
        parent = os.path.dirname(anc)
        if not parent or parent == anc:
            break
        anc = parent
        cands += [os.path.join(anc, "scripts"),
                  os.path.join(anc, "outputs", "scripts"),
                  os.path.join(anc, "results", "scripts")]
    del SEARCHED[:]
    SEARCHED.extend(cands)
    for c in cands:
        if c and os.path.isfile(os.path.join(c, "run_deck.py")):
            return c
    return None


SCRIPTS = find_scripts() or os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)


def _run_self_test() -> int:
    try:
        from selfcheck import main as sc_main
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write("error: cannot import selfcheck: %s: %s\n" % (type(exc).__name__, exc))
        sys.stderr.write("searched %d locations:\n" % len(SEARCHED))
        for c in SEARCHED:
            sys.stderr.write("  - %s\n" % c)
        return 3
    return sc_main([])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="paper2ppt reproducible entry point")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--plan", default=None)
    ap.add_argument("--paper", default=None, help="pre-extracted paper text file (overrides case material)")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)

    if args.self_test:
        return _run_self_test()

    try:
        from run_deck import main as rd_main
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write("error: cannot import run_deck: %s: %s\n" % (type(exc).__name__, exc))
        sys.stderr.write("searched %d locations:\n" % len(SEARCHED))
        for c in SEARCHED:
            sys.stderr.write("  - %s\n" % c)
        sys.stderr.write("hint: set SKILL_SCRIPTS to the directory containing run_deck.py\n")
        return 3

    passthrough = ["--case", args.case, "--out", args.out, "--work", args.work]
    if args.plan:
        passthrough += ["--plan", args.plan]
    if args.paper:
        passthrough += ["--paper", args.paper]
    print("paper2ppt reproduce: case=%s out=%s scripts=%s" % (args.case, args.out, SCRIPTS))
    return rd_main(passthrough)


if __name__ == "__main__":
    raise SystemExit(main())
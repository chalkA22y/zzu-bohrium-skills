#!/usr/bin/env python3
"""evidence-deck entry point.

Reads a case (/input/case.json + task.md), plans an evidence-mapped academic
deck, builds an editable .pptx, renders inspection previews (PDF + PNG), and
writes result.json with per-page evidence mapping and honest status.

Layout-independent: locates its scripts/ by probing, works in the development
tree, the /skills/weekly-skill package, and the ARM bundle layout.

Usage:
  python reproduce.py --input /input --work /app/work --output /app/output
  python reproduce.py --self-test
"""
import argparse
import os
import sys


def _locate_and_import():
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(here, "scripts"),
        os.path.join(here, "outputs", "scripts"),
        os.path.join(here, "results", "scripts"),
    ]
    # also walk upward
    cur = here
    for _ in range(4):
        candidates.append(os.path.join(cur, "scripts"))
        candidates.append(os.path.join(cur, "outputs", "scripts"))
        candidates.append(os.path.join(cur, "results", "scripts"))
        nxt = os.path.dirname(cur)
        if nxt == cur:
            break
        cur = nxt
    for c in candidates:
        if os.path.isfile(os.path.join(c, "locator.py")):
            os.environ["EVIDENCE_DECK_SCRIPTS"] = c
            sys.path.insert(0, c)
            return c
    raise SystemExit(
        "evidence-deck: scripts/ not found; run from the skill package root "
        "or set EVIDENCE_DECK_SCRIPTS.")


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    ap = argparse.ArgumentParser(prog="reproduce.py")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--case", default=None, help="explicit case.json path")
    args = ap.parse_args(argv)

    scripts = _locate_and_import()
    sys.path.insert(0, scripts)

    if args.self_test:
        from selftest import run_self_test
        ok = run_self_test(scripts)
        sys.exit(0 if ok else 1)

    import pipeline
    input_dir = args.input
    if args.case:
        input_dir = os.path.dirname(os.path.abspath(args.case))
    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.output, exist_ok=True)
    result = pipeline.run_case(input_dir, args.work, args.output)
    out = os.path.join(args.output, "result.json")
    print("evidence-deck: status=%s slides=%d -> %s" % (
        result.get("status"), result.get("stats", {}).get("slide_count", 0),
        out))
    if result.get("status") == "blocked":
        sys.exit(2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
#!/usr/bin/env python3
"""data-figures entry point.

Reads /input/case.json + task.md, loads the source table, draws the requested
scientific chart (bar/line/scatter/errorbar), exports an *editable* SVG plus
300-dpi PNG and vector PDF, records a data->figure mapping (each bar/point/curve
y -> source row/column), verifies the drawn geometry against the source, and
writes /app/output/result.json with the resolved output_contract fields and an
honest status.

Layout-independent: locates its scripts/ by probing for scripts/locator.py, so
it runs in the development tree, in /skills/weekly-skill, and in the ARM
bundle layout (outputs/scripts).

Usage:
  python reproduce.py --input /input --work /app/work --output /app/output
  python reproduce.py --self-test
"""
import argparse
import os
import sys

os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")


def _locate_scripts():
    """Find the scripts/ directory by probing for its marker file."""
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = []
    cur = here
    for _ in range(5):
        candidates += [
            os.path.join(cur, "scripts"),
            os.path.join(cur, "outputs", "scripts"),
            os.path.join(cur, "results", "scripts"),
            os.path.join(cur, "skills", "weekly-skill", "scripts"),
        ]
        nxt = os.path.dirname(cur)
        if nxt == cur:
            break
        cur = nxt
    # explicit env override first
    env = os.environ.get("DATA_FIGURES_SCRIPTS")
    if env:
        candidates.insert(0, env)
    for c in candidates:
        if os.path.isfile(os.path.join(c, "locator.py")):
            return c
    raise SystemExit(
        "data-figures: scripts/ not found; run from the skill package root or "
        "set DATA_FIGURES_SCRIPTS.")


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    ap = argparse.ArgumentParser(prog="reproduce.py")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--case", default=None, help="explicit case.json path")
    ap.add_argument("--spec", default=None, help="explicit spec JSON path")
    args = ap.parse_args(argv)

    scripts = _locate_scripts()
    if scripts not in sys.path:
        sys.path.insert(0, scripts)

    if args.self_test:
        import selftest
        ok = selftest.run_self_test(scripts)
        sys.exit(0 if ok else 1)

    import pipeline
    input_dir = args.input
    if args.case:
        input_dir = os.path.dirname(os.path.abspath(args.case))
    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.output, exist_ok=True)

    explicit_spec = None
    if args.spec and os.path.isfile(args.spec):
        import json
        with open(args.spec, "r", encoding="utf-8") as fh:
            explicit_spec = json.load(fh)

    result = pipeline.run_case(input_dir, args.work, args.output,
                               explicit_spec=explicit_spec)
    out = os.path.join(args.output, "result.json")
    stats = result.get("figure", {}).get("stats", {})
    print("data-figures: status=%s type=%s elements=%d -> %s" % (
        result.get("status"), stats.get("chart_type"),
        stats.get("element_count", 0), out))
    return 0 if result.get("status") not in ("failed",) else 3


if __name__ == "__main__":
    raise SystemExit(main())
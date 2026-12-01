#!/usr/bin/env python3
"""Real entry point for the literature-translation skill.

Usage (platform defaults are shown)::

    python3 src/reproduce.py \
        --case /input/case.json \
        --out /app/output/result.json \
        [--translations TRANSLATIONS.json] \
        [--glossary GLOSSARY.tsv]

Scaffold mode (no --translations) emits the source extraction + worksheet and a
result.json with ``status = needs_translation``.  Assemble mode verifies the
supplied paragraph translations and writes the final bilingual result.json.

Exit code is 0 whenever a result.json was written (even for graceful
degradation); 2 only if the case file could not be read at all.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _script_candidates():
    cands = []
    env_dir = os.environ.get("SKILL_SCRIPTS")
    if env_dir:                                    # explicit override first
        cands.append(env_dir)
    cands += [
        os.path.join(ROOT, "scripts"),             # development / skill package
        os.path.join(ROOT, "outputs", "scripts"),  # ARM bundle layout
        os.path.join(ROOT, "results", "scripts"),  # platform mirror copy
        os.path.join(HERE, "scripts"),
        os.path.join(os.getcwd(), "scripts"),
        os.path.join(os.getcwd(), "outputs", "scripts"),
    ]
    anc = HERE
    for _ in range(4):                             # fallback: up to 4 parents
        parent = os.path.dirname(anc)
        if not parent or parent == anc:
            break
        anc = parent
        cands.append(os.path.join(anc, "scripts"))
        cands.append(os.path.join(anc, "outputs", "scripts"))
        cands.append(os.path.join(anc, "results", "scripts"))
    seen, out = set(), []
    for c in cands:
        c = os.path.abspath(c)
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


_CANDIDATES = _script_candidates()


def _find_scripts():
    for c in _CANDIDATES:
        if os.path.isfile(os.path.join(c, "pipeline.py")):
            return c
    return None


SCRIPTS = _find_scripts()
if SCRIPTS is None:
    sys.stderr.write("error: could not locate scripts/pipeline.py; searched:\n")
    for c in _CANDIDATES:
        sys.stderr.write("  %s\n" % c)
    sys.exit(2)
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

# kept for the offline case fallback below
_THIS = HERE
_ROOT = ROOT

import pipeline  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description="literature translation skill entry point")
    ap.add_argument("--version", action="store_true", help="print version and exit")
    ap.add_argument("--self-test", action="store_true",
                    help="run the deterministic self-test and print the exact count")
    ap.add_argument("--case", "--in", dest="case", default="/input/case.json",
                    help="path to case.json (default /input/case.json)")
    ap.add_argument("--json", default=None,
                    help="also write a machine-readable copy of the result here")
    ap.add_argument("--strict", action="store_true",
                    help="exit 1 when the result is not clean (warning/review item)")
    ap.add_argument("--out", default="/app/output/result.json",
                    help="path to result.json (default /app/output/result.json)")
    ap.add_argument("--translations", default=None,
                    help="JSON {pid: translation} for assemble mode")
    ap.add_argument("--translations-dir", default=None,
                    help="directory of batch answers (*.translations.json)")
    ap.add_argument("--batches", default=None,
                    help="emit per-batch translation prompts + answer templates")
    ap.add_argument("--batch-chars", type=int, default=3000)
    ap.add_argument("--max-batches", type=int, default=48)
    ap.add_argument("--glossary", default=None,
                    help="glossary file (tsv/json) to force term consistency")
    ap.add_argument("--answers", default=None,
                    help="JSON {Qid: answer} for the optional Q&A part")
    ap.add_argument("--workdir", default=None)
    args = ap.parse_args(argv)

    if args.version:
        print("literature-translation 1.3.0")
        return 0
    if args.self_test:
        import re
        import subprocess
        test_py = os.path.join(SCRIPTS, "selftest.py")
        proc = subprocess.run([sys.executable, test_py],
                              capture_output=True, text=True)
        out = (proc.stdout or "").strip()
        m = re.search(r"(\d+)/(\d+) checks passed", out)
        if proc.returncode == 0 and m:
            print("SELF-TEST OK %s/%s" % (m.group(1), m.group(2)))
            return 0
        print(out or proc.stderr)
        print("SELF-TEST FAILED")
        return 1

    case_path = args.case
    if not os.path.exists(case_path):
        # fall back to the test bench so the script is still runnable offline
        for cand in ("/app/work/case.json", "case.json",
                     os.path.join(_ROOT, "examples", "case.json")):
            if os.path.exists(cand):
                case_path = cand
                break
    if not os.path.exists(case_path):
        sys.stderr.write("error: case file not found: %s\n" % args.case)
        return 2

    try:
        result, out_path = pipeline.run(case_path, args.out, args.translations,
                                        args.glossary, args.workdir,
                                        batches_dir=args.batches,
                                        translations_dir=args.translations_dir,
                                        batch_chars=args.batch_chars,
                                        max_batches=args.max_batches,
                                        answers_path=args.answers)
    except Exception as exc:
        # last-resort graceful degradation: never exit with a traceback
        out_path = args.out
        os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
        emergency = {
            "case_id": os.path.splitext(os.path.basename(case_path))[0],
            "status": "unable",
            "language_pair": "unknown",
            "paragraphs": [],
            "verification": None,
            "uncertainty": ["pipeline error: %r" % (exc,)],
            "sources": [],
            "run": {"pipeline": "literature-translation-skill",
                    "mode": "error"},
        }
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(emergency, fh, ensure_ascii=False, indent=2)
        sys.stderr.write("warning: pipeline error handled -> %s: %r\n"
                         % (out_path, exc))
        print("wrote %s | status=unable (pipeline error handled)" % out_path)
        return 0
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
    print("wrote %s | case_id=%s status=%s segments=%s" % (
        out_path, result["case_id"], result["status"],
        result["source"]["segment_count"]))
    if args.strict:
        ver = result.get("verification") or {}
        clean = (result.get("status") == "success"
                 and not ver.get("manual_review_count")
                 and not result.get("missing_fields")
                 and not result.get("warnings"))
        if not clean:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

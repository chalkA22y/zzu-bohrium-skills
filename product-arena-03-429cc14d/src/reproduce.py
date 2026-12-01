#!/usr/bin/env python3
"""Real entry point for the citation-management skill.

Usage:
    python3 src/reproduce.py [--input /input] [--output /app/output] [--online]

Defaults match the platform contract: read /input, write /app/output/result.json.
The script locates its own package via __file__, so it can be copied to a fresh
directory and run from any working directory.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _candidate_script_dirs():
    """All places the code may live, in priority order."""
    cands = []
    env_dir = os.environ.get("SKILL_SCRIPTS")
    if env_dir:                                    # explicit override, highest
        cands.append(env_dir)
    cands += [
        os.path.join(ROOT, "scripts"),             # dev dir / skill package
        os.path.join(ROOT, "outputs", "scripts"),  # ARM bundle layout
        os.path.join(ROOT, "results", "scripts"),  # platform mirror copy
        os.path.join(HERE, "scripts"),
        os.path.join(os.getcwd(), "scripts"),
        os.path.join(os.getcwd(), "outputs", "scripts"),
        os.path.join(os.getcwd(), "results", "scripts"),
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
    seen, out = set(), []
    for c in cands:
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


def _find_scripts():
    # FLAG module: pipeline.py is the first module this entry imports.
    for c in _candidate_script_dirs():
        if os.path.isfile(os.path.join(c, "pipeline.py")):
            return c
    return None


SCRIPTS = _find_scripts()
if SCRIPTS is None:
    sys.stderr.write("ERROR: could not locate scripts/ (looked for pipeline.py in):\n")
    for c in _candidate_script_dirs():
        sys.stderr.write("  " + c + "\n")
    sys.exit(2)
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

from pipeline import main as pipeline_main  # noqa: E402


def main():
    argv = sys.argv[1:]
    # environment overrides are optional conveniences, CLI wins
    if not any(a in ("--input", "-i", "--in") for a in argv) and os.environ.get("CITE_INPUT"):
        argv = ["--input", os.environ["CITE_INPUT"]] + argv
    if not any(a in ("--output", "-o", "--out") for a in argv) and os.environ.get("CITE_OUTPUT"):
        argv = ["--output", os.environ["CITE_OUTPUT"]] + argv
    try:
        return pipeline_main(argv)
    except SystemExit:
        raise
    except Exception as exc:  # single-line error, never a traceback
        sys.stderr.write(f"error: E_INTERNAL: {type(exc).__name__}: {exc}\n")
        return 3


if __name__ == "__main__":
    sys.exit(main())

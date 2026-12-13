"""Layout-independent location of this skill's resources.

The skill is exercised under three different layouts:
  * development tree   : <root>/scripts, <root>/examples, <root>/SKILL.md
  * skill package      : same, but installed under /skills/weekly-skill
  * ARM bundle         : members re-arranged under outputs/ and results/

Nothing in the package computes a path by climbing a fixed number of
levels above __file__; instead this module probes candidate roots and
selects the first that carries the marker file (scripts/ingest.py).

Explicit overrides, in priority order:
  EVIDENCE_DECK_ROOT  -> package root (dir that contains scripts/)
  EVIDENCE_DECK_SCRIPTS -> direct path to the scripts/ dir
"""
import os
import sys

MARKER = "ingest.py"


def _candidate_scripts_dirs():
    env = os.environ.get("EVIDENCE_DECK_SCRIPTS")
    if env:
        yield env
    root_env = os.environ.get("EVIDENCE_DECK_ROOT")
    if root_env:
        yield os.path.join(root_env, "scripts")

    here = os.path.dirname(os.path.abspath(__file__))
    # here is <root>/scripts (or <root>/outputs/scripts in a bundle).
    yield here
    parent = os.path.dirname(here)
    yield os.path.join(parent, "scripts")
    yield os.path.join(parent, "outputs", "scripts")
    yield os.path.join(parent, "results", "scripts")
    # walk upward at most 4 levels looking for scripts/<marker>
    cur = parent
    for _ in range(4):
        yield os.path.join(cur, "scripts")
        yield os.path.join(cur, "outputs", "scripts")
        yield os.path.join(cur, "results", "scripts")
        nxt = os.path.dirname(cur)
        if nxt == cur:
            break
        cur = nxt


def scripts_dir():
    seen = set()
    for p in _candidate_scripts_dirs():
        p = os.path.abspath(p)
        if p in seen:
            continue
        seen.add(p)
        if os.path.isfile(os.path.join(p, MARKER)):
            return p
    raise SystemExit(
        "evidence-deck: cannot locate scripts/ (marker %s missing). "
        "Set EVIDENCE_DECK_ROOT=<package root> or EVIDENCE_DECK_SCRIPTS=<scripts dir>."
        % MARKER
    )


def root_dir():
    return os.path.dirname(scripts_dir())


def ensure_on_path():
    s = scripts_dir()
    if s not in sys.path:
        sys.path.insert(0, s)
    return s


def locate_file(name, dirs=("examples", "templates", "resources")):
    """Return first existing <root>/<d>/<name>, else None."""
    root = root_dir()
    for d in dirs:
        p = os.path.join(root, d, name)
        if os.path.isfile(p):
            return p
    return None
"""Entry point: reproduce the academic-presentation deliverables from a case.

Layout-independent: this file may live at <root>/src/reproduce.py, at
<root>/reproduce.py, or inside an ARM bundle at outputs/src/reproduce.py.
It locates the scripts/ directory (which must contain `build_pptx.py`) and
runs the pipeline.

Usage:
    python reproduce.py --case /input/case.json [--plan /app/work/content_plan.json]
        [--work /app/work] [--out /app/output]
    python reproduce.py --check
"""
import os
import sys


_MARKER = "build_pptx.py"


def _is_scripts_dir(p):
    return bool(p) and os.path.isdir(p) and os.path.isfile(os.path.join(p, _MARKER))


def _find_and_add_scripts():
    """Locate scripts/ by filesystem search (no import needed yet), then make
    both scripts/ and its parent importable."""
    here = os.path.dirname(os.path.abspath(__file__))

    candidates = []
    env = os.environ.get("SKILL_SCRIPTS")
    if env:
        candidates.append(env)

    # walk up from this file; a dev tree has <root>/src + <root>/scripts,
    # a bundle may have outputs/scripts or results/scripts or skills/*/scripts.
    anchors = []
    cur = here
    for _ in range(6):
        anchors.append(os.path.normpath(cur))
        nxt = os.path.dirname(cur)
        if nxt == cur:
            break
        cur = nxt

    for a in anchors:
        candidates += [
            os.path.join(a, "scripts"),
            os.path.join(a, "src", "scripts"),
            os.path.join(a, "outputs", "scripts"),
            os.path.join(a, "results", "scripts"),
        ]
        skills = os.path.join(a, "skills")
        if os.path.isdir(skills):
            try:
                for sub in os.listdir(skills):
                    candidates.append(os.path.join(skills, sub, "scripts"))
            except OSError:
                pass

    sd = None
    seen = set()
    for c in candidates:
        c = os.path.normpath(c)
        if c in seen:
            continue
        seen.add(c)
        if _is_scripts_dir(c):
            sd = c
            break

    # seeds for the importable `scripts` package
    add = []
    if sd:
        add.append(os.path.dirname(sd))   # parent makes `scripts` a package
        add.append(sd)
    add.append(here)
    add.append(os.path.dirname(here))
    for p in add:
        if p and p not in sys.path:
            sys.path.insert(0, p)
    return sd


def main(argv):
    case = None
    plan = None
    work = "/app/work"
    out = "/app/output"
    check = False
    args = list(argv)
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--case" and i + 1 < len(args):
            case = args[i + 1]; i += 2
        elif a == "--plan" and i + 1 < len(args):
            plan = args[i + 1]; i += 2
        elif a == "--work" and i + 1 < len(args):
            work = args[i + 1]; i += 2
        elif a == "--out" and i + 1 < len(args):
            out = args[i + 1]; i += 2
        elif a == "--check":
            check = True; i += 1
        else:
            i += 1

    _find_and_add_scripts()

    if check:
        from scripts import common
        common.setup_utf8_stdio()
        print("SKILL=%s VERSION=%s" % (common.SKILL_NAME, common.SKILL_VERSION))
        try:
            import pptx
            print("python-pptx=%s" % pptx.__version__)
        except Exception as e:
            print("python-pptx=MISSING (%s)" % e)
        try:
            from PIL import Image, ImageDraw
            print("Pillow=OK")
        except Exception as e:
            print("Pillow=MISSING (%s)" % e)
        try:
            sd = common.find_scripts_dir(__file__)
            print("scripts_dir=%s" % (sd or "NOT FOUND"))
        except Exception as e:
            print("scripts_dir=ERROR (%s)" % e)
        return 0

    if not case:
        print("ERROR: --case is required", file=sys.stderr)
        return 2

    from scripts import common
    common.setup_utf8_stdio()

    # default case path if none given
    if not os.path.isfile(case):
        alt = "/input/case.json"
        if os.path.isfile(alt):
            case = alt
        else:
            print("ERROR: case file not found: %s" % case, file=sys.stderr)
            return 2

    from scripts import pipeline
    pipeline.run(case_path=case, plan_path=plan, work_dir=work, out_dir=out)
    print("DONE: result.json + presentation.pptx under %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
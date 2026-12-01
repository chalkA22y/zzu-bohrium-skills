"""Package self-check: limits, required files, and a clean-copy example run.

Usage: python3 scripts/check_package.py [--run]
Exits 0 when all checks pass.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REQUIRED = ["SKILL.md", "README.md", "RESULTS.md", "arm_manifest.json",
            "GITHUB_URL.txt", "src/reproduce.py", "examples/case_demo/case.json"]
MAX_TOTAL = 2 * 1024 * 1024
MAX_FILE = 500 * 1024
MAX_FILES = 50


def _walk(root):
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        if ".git" in dirnames:
            dirnames.remove(".git")
        for f in filenames:
            out.append(os.path.join(dirpath, f))
    return out


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for c in iter(lambda: fh.read(65536), b""):
            h.update(c)
    return h.hexdigest()


def check(run=False):
    problems, notes = [], []
    files = _walk(ROOT)
    for path in files:
        rel = os.path.relpath(path, ROOT)
        if os.path.islink(path):
            problems.append(f"symlink not allowed: {rel}")
        if "__pycache__" in rel or rel.endswith(".pyc"):
            problems.append(f"compiled file present: {rel}")
        size = os.path.getsize(path)
        if size > MAX_FILE:
            problems.append(f"file >500KB: {rel} ({size} bytes)")
    total = sum(os.path.getsize(p) for p in files)
    if total > MAX_TOTAL:
        problems.append(f"package >2MB: {total} bytes")
    if len(files) > MAX_FILES:
        problems.append(f"file count {len(files)} > {MAX_FILES}")
    notes.append(f"files={len(files)} total_bytes={total} largest={max((os.path.getsize(p) for p in files), default=0)}")
    for req in REQUIRED:
        if not os.path.isfile(os.path.join(ROOT, req)):
            problems.append(f"missing required file: {req}")
    skill = os.path.join(ROOT, "SKILL.md")
    if os.path.isfile(skill):
        text = open(skill, encoding="utf-8").read()
        m = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, re.S)
        if not m:
            problems.append("SKILL.md missing YAML frontmatter")
        else:
            fm = m.group(1)
            if not re.search(r"^name\s*:\s*\S+", fm, re.M):
                problems.append("SKILL.md frontmatter missing name")
            if not re.search(r"^description\s*:\s*\S+", fm, re.M):
                problems.append("SKILL.md frontmatter missing description")
    if run:
        example = os.path.join(ROOT, "examples", "case_demo")
        tmp1 = tempfile.mkdtemp(prefix="cite_pkg_")
        tmp2 = tempfile.mkdtemp(prefix="cite_pkg_")
        try:
            env = dict(os.environ)
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            r1 = subprocess.run([sys.executable, os.path.join(ROOT, "src", "reproduce.py"),
                                 "--input", example, "--output", tmp1],
                                capture_output=True, text=True, env=env)
            r2 = subprocess.run([sys.executable, os.path.join(ROOT, "src", "reproduce.py"),
                                 "--input", example, "--output", tmp2],
                                capture_output=True, text=True, env=env)
            if r1.returncode != 0:
                problems.append(f"example run exit {r1.returncode}: {r1.stderr[-300:]}")
            if r2.returncode != 0:
                problems.append(f"second example run exit {r2.returncode}")
            p1 = os.path.join(tmp1, "result.json")
            if not os.path.isfile(p1):
                problems.append("example run did not write result.json")
            else:
                data = json.load(open(p1, encoding="utf-8"))
                for f in ("case_id", "status", "metrics", "citations", "uncertainty"):
                    if f not in data:
                        problems.append(f"result.json missing field {f}")
                if _sha(p1) != _sha(os.path.join(tmp2, "result.json")):
                    problems.append("result.json is not deterministic across two runs")
                else:
                    notes.append("example result.json deterministic across two runs")
                notes.append(f"example status={data.get('status')} "
                             f"citations={data.get('metrics', {}).get('citation_count')}")
        finally:
            shutil.rmtree(tmp1, ignore_errors=True)
            shutil.rmtree(tmp2, ignore_errors=True)
    print(json.dumps({"ok": not problems, "problems": problems, "notes": notes},
                     ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(check("--run" in sys.argv[1:]))

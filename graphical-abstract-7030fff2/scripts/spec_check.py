#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Package spec check: verifies the skill directory meets the platform's
submission constraints and prints machine-checkable evidence.

Checks (all non-negotiable per the platform pre-flight):
  * <= 50 files, single file <= 500 KB, total <= 2 MB
  * no symlinks
  * only allowed extensions (.md .py .txt .json .sh .tsv .csv .yaml .bib)
  * no __pycache__ / *.pyc
  * top-level SKILL.md with valid YAML frontmatter (name + description)
  * every file decodes as UTF-8 text

Exit 0 = pass; exit 1 = a constraint is violated (the check also prints which).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

MAX_FILES = 50
MAX_FILE_BYTES = 500 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
ALLOWED = {".md", ".py", ".txt", ".json", ".sh", ".tsv", ".csv", ".yaml", ".bib", ""}


def _parse_frontmatter(text: str):
    if not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    if end < 0:
        return None
    return text[3:end].strip()


def scan(root: Path, excludes=()) -> dict:
    root = Path(root).resolve()
    excl = {Path(e).resolve() for e in excludes}
    files = []
    problems = []

    for p in sorted(root.rglob("*")):
        if p.is_symlink():
            problems.append(f"symlink: {p.relative_to(root)}")
            continue
        if not p.is_file():
            if p.is_dir() and p.name == "__pycache__":
                problems.append(f"__pycache__: {p.relative_to(root)}")
            continue
        if p in excl:
            continue
        rel = p.relative_to(root)
        if rel.parts and rel.parts[0].startswith("."):
            continue
        files.append(p)

    # extension / encoding checks
    for p in files[:]:
        rel = p.relative_to(root)
        ext = p.suffix.lower()
        if ext not in ALLOWED:
            problems.append(f"forbidden extension: {rel} ({ext or '(none)'})")
            continue
        if ".pyc" in p.name:
            problems.append(f"pyc file: {rel}")
        try:
            p.read_text(encoding="utf-8")
        except Exception as e:
            problems.append(f"not utf-8 text: {rel} ({e})")

    total = sum(p.stat().st_size for p in files)
    oversized = [p for p in files if p.stat().st_size > MAX_FILE_BYTES]

    skmd = root / "SKILL.md"
    frontmatter_ok = False
    name = description = None
    if skmd.is_file():
        fm = _parse_frontmatter(skmd.read_text(encoding="utf-8"))
        if fm:
            # very small yaml parse (name / description keys only)
            for line in fm.splitlines():
                line = line.strip()
                if line.startswith("name:"):
                    name = line.split(":", 1)[1].strip()
                elif line.startswith("description:"):
                    description = line.split(":", 1)[1].strip()
            frontmatter_ok = bool(name) and bool(description)
    else:
        problems.append("missing top-level SKILL.md")

    if len(files) > MAX_FILES:
        problems.append(f"file count {len(files)} > {MAX_FILES}")
    if total > MAX_TOTAL_BYTES:
        problems.append(f"total {total} > {MAX_TOTAL_BYTES}")
    for p in oversized:
        problems.append(f"file over 500KB: {p.relative_to(root)} "
                        f"({p.stat().st_size} B)")
    if not frontmatter_ok:
        problems.append("SKILL.md missing valid name+description frontmatter")

    return {
        "root": str(root),
        "files": len(files),
        "total_bytes": total,
        "max_file_bytes": max((p.stat().st_size for p in files), default=0),
        "oversized": [str(p.relative_to(root)) for p in oversized],
        "frontmatter": {"ok": frontmatter_ok, "name": name,
                        "description": ("..." if description else None)},
        "problems": problems,
        "ok": not problems,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root", nargs="?", default=".",
                    help="skill package root (default: .)")
    ap.add_argument("--exclude", nargs="*", default=[],
                    help="directories to exclude from the scan")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve()
    r = scan(root, excludes=args.exclude)
    print(f"root: {r['root']}")
    print(f"files: {r['files']} (<= {MAX_FILES})")
    print(f"total: {r['total_bytes']} B (<= {MAX_TOTAL_BYTES})")
    print(f"max_file: {r['max_file_bytes']} B (<= {MAX_FILE_BYTES})")
    print(f"frontmatter: {r['frontmatter']}")
    if r["problems"]:
        print("PROBLEMS:")
        for prob in r["problems"]:
            print(f"  - {prob}")
        print("SPEC CHECK FAILED")
        return 1
    print("SPEC CHECK PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
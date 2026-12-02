"""Shared helpers: paths, hashing, text IO, JSON, safe subprocess."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


TEXT_EXTS = {".tex", ".ltx", ".bib", ".cls", ".sty", ".bst", ".bbx", ".cbx",
             ".md", ".txt", ".csv", ".json", ".yaml", ".yml", ".def", ".cfg"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".pdf", ".eps", ".svg", ".gif", ".bmp"}

# Carrier names. Some submission pre-checks only accept a fixed set of extensions,
# so an example input may be stored as `main.tex.txt` / `example.cls.txt`. The real
# name is restored when the file is copied into the temporary build project, so the
# TeX engine (and every suffix-based selector in this package) still sees the true
# `main.tex` / `example.cls`. Real `.tex` inputs are never touched by this.
CARRIER_EXTS = (".tex", ".ltx", ".cls", ".sty", ".bib", ".bst", ".bbx", ".cbx")


def strip_carrier_suffix(name: str) -> str:
    """`main.tex.txt` -> `main.tex`; every other name is returned unchanged."""
    s = str(name)
    if s.lower().endswith(".txt"):
        base = s[:-4]
        if base.lower().endswith(CARRIER_EXTS):
            return base
    return s


def carrier_rel_str(rel) -> str:
    """Apply :func:`strip_carrier_suffix` per path part, keeping `/` separators."""
    parts = str(rel).replace("\\", "/").split("/")
    return "/".join(strip_carrier_suffix(p) for p in parts)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def read_text(path: Path, limit: int | None = None) -> str:
    data = path.read_bytes()
    if limit:
        data = data[:limit]
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def load_json(path: Path):
    try:
        return json.loads(read_text(path))
    except Exception:
        return None


def safe_rel(path: Path, base: Path) -> str:
    try:
        return str(path.resolve().relative_to(base.resolve())).replace(os.sep, "/")
    except Exception:
        return str(path).replace(os.sep, "/")


def is_text_file(path: Path) -> bool:
    return path.suffix.lower() in TEXT_EXTS


def find_tex_root(files):
    return None


def run(cmd, cwd=None, timeout=180, env=None):
    """Run a command, never raise on non-zero; return dict."""
    started = None
    try:
        import time
        started = time.time()
        p = subprocess.run(
            cmd, cwd=str(cwd) if cwd else None, timeout=timeout,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            env=env, text=True, errors="replace",
        )
        return {
            "cmd": " ".join(str(c) for c in cmd),
            "returncode": p.returncode,
            "stdout": p.stdout or "",
            "seconds": round(time.time() - started, 3),
            "timeout": False,
        }
    except subprocess.TimeoutExpired as e:
        out = e.stdout or ""
        if isinstance(out, bytes):
            out = out.decode("utf-8", "replace")
        return {"cmd": " ".join(str(c) for c in cmd), "returncode": 124,
                "stdout": out, "seconds": timeout, "timeout": True}
    except FileNotFoundError:
        return {"cmd": " ".join(str(c) for c in cmd), "returncode": 127,
                "stdout": "command not found", "seconds": 0, "timeout": False}
    except Exception as e:  # permission etc.
        return {"cmd": " ".join(str(c) for c in cmd), "returncode": 126,
                "stdout": f"failed to run: {e}", "seconds": 0, "timeout": False}


def which(name: str):
    return shutil.which(name)


def strip_comments(line: str, keep_inline: bool = True) -> str:
    """Remove LaTeX % comments not escaped by backslash; keep optional inline part."""
    out = []
    i = 0
    while i < len(line):
        c = line[i]
        if c == "\\" and i + 1 < len(line):
            out.append(line[i:i + 2])
            i += 2
            continue
        if c == "%":
            break
        out.append(c)
        i += 1
    s = "".join(out)
    return s.rstrip() if not keep_inline else s


def blank_urls(s: str) -> str:
    """Blank URL/link destinations so their `%`, `_`, `#` and digits are ignored."""
    s = re.sub(r"\\(?:url|path|nolinkurl)\{[^}]*\}", " ", s)
    s = re.sub(r"\\href\{[^}]*\}", " ", s)
    return s


def blank_inline_verbatim(s: str) -> str:
    """Blank inline verbatim constructs (\\verb, \\lstinline, \\mintinline)."""
    s = re.sub(r"\\(?:verb\*?|lstinline(?:\[[^\]]*\])?)([^A-Za-z0-9\s]).*?\1", " ", s)
    s = re.sub(r"\\lstinline(?:\[[^\]]*\])?\{[^{}]*\}", " ", s)
    s = re.sub(r"\\mintinline(?:\[[^\]]*\])?\{[^}]*\}"
               r"(?:\{[^}]*\}|([^A-Za-z0-9\s]).*?\1)", " ", s)
    return s


def count_unescaped(s: str, ch: str) -> int:
    n = 0
    i = 0
    while i < len(s):
        if s[i] == "\\":
            i += 2
            continue
        if s[i] == ch:
            n += 1
        i += 1
    return n


def balanced_braces(s: str) -> bool:
    depth = 0
    i = 0
    while i < len(s):
        c = s[i]
        if c == "\\":
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth < 0:
                return False
        i += 1
    return depth == 0


def iter_text_files(root: Path):
    for p in sorted(root.rglob("*")):
        if p.is_file() and is_text_file(p):
            yield p


def ensure_no_symlinks(root: Path):
    bad = [str(p) for p in root.rglob("*") if p.is_symlink()]
    return bad


def trim(s: str, n: int) -> str:
    s = s.replace("\n", "\\n")
    return s if len(s) <= n else s[: n - 3] + "..."

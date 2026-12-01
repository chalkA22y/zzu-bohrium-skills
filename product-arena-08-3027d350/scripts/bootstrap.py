#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""运行时兜底：镜像里没有 PDF 后端时，尝试自己装一个。

为什么需要：本 Skill 的价值全在"能读到 PDF 的坐标"。如果评测镜像恰好没装
pdfplumber / pymupdf，整个流程会在第一步就死掉。这里做三件事：

  1. 按可用性挑一个最轻的后端；
  2. 用纯 Python 的方式尝试安装到用户目录（不污染系统环境）；
  3. 装不上就**如实失败**，绝不假装解析成功。

只在 `extract_pdf.probe()` 报"没有可用后端"时被调用。

用法：
  python3 bootstrap.py --ensure            # 确保至少一个后端可用
  python3 bootstrap.py --check             # 只报告，不安装
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

# 安装优先级：pdfplumber 最稳（词级 bbox + 字号）；pymupdf 单个二进制包更快装。
CANDIDATES = ["pdfplumber", "pymupdf"]

# 默认超时：评测总预算 900 秒，安装最多占 180 秒，剩下的留给真正的解析。
INSTALL_TIMEOUT = 180

MIRRORS = [
    None,  # 先用镜像默认源
    "https://pypi.tuna.tsinghua.edu.cn/simple",
    "https://mirrors.aliyun.com/pypi/simple",
]


def _importable(module: str) -> bool:
    try:
        __import__(module)
        return True
    except Exception:  # noqa: BLE001
        return False


def available() -> list:
    """当前已能 import 的后端（模块名）。"""
    found = []
    if _importable("pdfplumber"):
        found.append("pdfplumber")
    if _importable("fitz"):
        found.append("pymupdf")
    if _importable("pdfminer"):
        found.append("pdfminer")
    if _importable("pypdf") or _importable("PyPDF2"):
        found.append("pypdf")
    return found


def _pip_install(pkg: str, mirror, target: str = None, timeout: int = INSTALL_TIMEOUT) -> tuple:
    """装一个包，返回 (ok, detail)。只装纯 wheel，不编译。"""
    cmd = [sys.executable, "-m", "pip", "install", "--quiet", "--no-input",
           "--disable-pip-version-check", "--no-warn-script-location"]
    if mirror:
        cmd += ["-i", mirror]
    if target:
        cmd += ["--target", target]
    else:
        cmd += ["--user"]
    cmd.append(pkg)
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        return False, "spawn failed: %s: %s" % (type(exc).__name__, exc)
    if proc.returncode == 0:
        return True, "ok"
    err = (proc.stderr or b"").decode("utf-8", "replace").strip().splitlines()
    return False, (err[-1] if err else "exit %d" % proc.returncode)


def ensure(verbose: bool = True) -> dict:
    """确保至少一个带坐标的后端可用。返回诊断信息。"""
    before = available()
    result = {"before": before, "installed": None, "ok": False,
              "attempts": [], "after": before, "note": ""}

    if "pdfplumber" in before or "pymupdf" in before:
        result.update(ok=True, note="already available")
        return result

    # 装到工作目录内的 .pylibs，避免写系统 site-packages 被沙箱或权限拒绝
    target = os.environ.get("PDF_SKILL_LIBS") or os.path.join(
        os.environ.get("PDF_SKILL_WORK", "/app/work"), ".pylibs")
    try:
        os.makedirs(target, exist_ok=True)
    except Exception:  # noqa: BLE001
        target = None

    for pkg in CANDIDATES:
        for mirror in MIRRORS:
            ok, detail = _pip_install(pkg, mirror, target=target)
            result["attempts"].append({"pkg": pkg, "mirror": mirror or "default",
                                       "target": target, "ok": ok, "detail": detail})
            if verbose:
                sys.stderr.write("[bootstrap] %s via %s -> %s\n"
                                 % (pkg, mirror or "default", detail))
            if not ok:
                continue
            if target and target not in sys.path:
                sys.path.insert(0, target)
            # --target 装完要能在本进程 import，需要重新探测
            import importlib
            importlib.invalidate_caches()
            if pkg == "pymupdf":
                if _importable("fitz"):
                    result.update(ok=True, installed=pkg)
                    break
            elif _importable(pkg):
                result.update(ok=True, installed=pkg)
                break
        if result["ok"]:
            break

    result["after"] = available()
    if not result["ok"]:
        result["note"] = ("no backend could be installed; the environment is offline "
                          "or pip is blocked. The skill will report an honest failure "
                          "instead of guessing text.")
    return result


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--check" in argv:
        print(json.dumps({"available": available()}, ensure_ascii=False, indent=2))
        return 0
    info = ensure()
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0 if info["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

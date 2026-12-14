#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""复现入口：在标准位置跑通「材料 → 可编辑 SVG/PNG/PDF → result.json」。

默认约定（与题目运行时一致）：
    输入 /input/case.json、/input/task.md，以及语言模型写好的 diagram spec
    工作 /app/work；输出 /app/output/result.json + diagram.svg/png/pdf + manifest。

本地复现可覆盖：
    python3 src/reproduce.py --case examples/case.json \
        --spec /path/to/diagram_spec.json --out /tmp/out --work /tmp/work

入口必须布局无关：同一份包会出现在三种布局里（开发树 / ARM bundle 的 outputs/ /
安装到 /skills/<name>/），本文件按候选列表找 scripts/assemble.py，找不到就报错并
给出排查提示，绝不静默失败。
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

SEARCHED: list = []


def _find_scripts() -> str:
    markers = ("assemble.py", "svg_emit.py")
    cands: list = []
    env_dir = os.environ.get("SKILL_SCRIPTS")
    if env_dir:
        cands.append(env_dir)
    cands += [
        os.path.join(ROOT, "scripts"),
        os.path.join(HERE, "scripts"),
        os.path.join(ROOT, "skills", "scripts"),
        os.path.join(ROOT, "outputs", "scripts"),
        os.path.join(ROOT, "results", "scripts"),
        os.path.join(os.getcwd(), "scripts"),
        os.path.join(os.getcwd(), "outputs", "scripts"),
    ]
    sk = os.path.join(ROOT, "skills")
    if os.path.isdir(sk):
        for name in sorted(os.listdir(sk)):
            cands.append(os.path.join(sk, name, "scripts"))
    anc = HERE
    for _ in range(4):
        parent = os.path.dirname(anc)
        if not parent or parent == anc:
            break
        anc = parent
        cands += [os.path.join(anc, "scripts"),
                  os.path.join(anc, "outputs", "scripts"),
                  os.path.join(anc, "results", "scripts")]

    del SEARCHED[:]
    SEARCHED.extend(cands)
    for c in cands:
        if all(os.path.isfile(os.path.join(c, m)) for m in markers):
            return c
    return ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="科研关系示意图复现入口")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--spec", default=None)
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--font-family", default="")
    ap.add_argument("--list-contract", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--scaffold", action="store_true")
    args = ap.parse_args(argv)

    scripts = _find_scripts()
    if not scripts:
        sys.stderr.write("error: cannot find scripts/ (assemble.py)\n")
        sys.stderr.write("searched %d locations:\n" % len(SEARCHED))
        for c in SEARCHED:
            sys.stderr.write("  - %s\n" % c)
        sys.stderr.write("hint: set SKILL_SCRIPTS to the scripts directory\n")
        return 3
    if scripts not in sys.path:
        sys.path.insert(0, scripts)

    if args.self_test:
        try:
            import selfcheck
        except Exception as exc:  # noqa: BLE001
            sys.stderr.write("cannot import selfcheck: %s\n" % exc)
            return 3
        return selfcheck.main(["--examples",
                               os.path.join(ROOT, "examples"),
                               "--out", os.path.join(args.work, "selfcheck")])

    try:
        import assemble
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write("error: cannot import assemble.py: %s: %s\n"
                         % (type(exc).__name__, exc))
        return 3

    print("reproduce: case=%s out=%s scripts=%s" % (args.case, args.out, scripts))
    passthrough = ["--case", args.case, "--out", args.out, "--work", args.work,
                   "--dpi", str(args.dpi), "--font-family", args.font_family]
    if args.spec:
        passthrough += ["--spec", args.spec]
    if args.list_contract:
        passthrough += ["--list-contract"]
    if args.scaffold:
        passthrough += ["--scaffold"]
    return assemble.main(passthrough)


if __name__ == "__main__":
    sys.exit(main())
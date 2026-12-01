#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ARM 复现入口：在标准位置跑通一次完整解析。

这个文件存在的意义：提交包的 manifest 会声明 `entrypoint: src/reproduce.py`，
如果这个路径不存在，任何人都无法按声明复现这次提交。所以它必须真的能跑。

默认约定（与题目运行时一致）：
    输入  /input/case.json, /input/task.md, 以及实际 PDF
    工作  /app/work
    输出  /app/output/result.json

本地复现时可以覆盖：
    python3 src/reproduce.py --case /input/case.json --pdf paper.pdf --out out/result.json
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


SEARCHED: list[str] = []


def _find_scripts() -> str | None:
    """按可靠性从高到低找 scripts/ 目录。

    为什么要多路兜底：同一个包会出现在**三种不同布局**里，入口在每一种里都必须能跑——

      1. 开发树 / 技能包：`src/reproduce.py` 与 `scripts/` 同级
      2. ARM bundle：成员被重排到 `outputs/` 下，脚本变成 `outputs/scripts/`
         （平台还会再拷一份到 `results/scripts/`）
      3. 安装布局：skill 被装到 `/skills/<name>/`，脚本在 `<name>/scripts/`

    只认一个相对路径，"声明了入口却在 bundle 里跑不起来"就会变成真事
    （本包在 bundle 布局里确实踩过一次：候选表漏了 `outputs/scripts`）。
    """
    cands: list[str] = []
    env_dir = os.environ.get("SKILL_SCRIPTS")
    if env_dir:                                   # 显式覆盖，优先级最高
        cands.append(env_dir)
    cands += [
        os.path.join(ROOT, "scripts"),            # 布局 1
        os.path.join(ROOT, "skills", "scripts"),  # 布局 3
        os.path.join(ROOT, "outputs", "scripts"),  # 布局 2（bundle）
        os.path.join(ROOT, "results", "scripts"),  # 布局 2（平台镜像）
        os.path.join(HERE, "scripts"),
        os.path.join(os.getcwd(), "scripts"),
        os.path.join(os.getcwd(), "outputs", "scripts"),
    ]
    # skills/<任意名>/scripts —— 允许一眼看不出名字的安装布局
    sk = os.path.join(ROOT, "skills")
    if os.path.isdir(sk):
        for name in sorted(os.listdir(sk)):
            cands.append(os.path.join(sk, name, "scripts"))
    # 兜底：从入口所在目录向上最多 4 层找 scripts/assemble.py
    anc = HERE
    for _ in range(4):
        parent = os.path.dirname(anc)
        if not parent or parent == anc:
            break
        anc = parent
        cands.append(os.path.join(anc, "scripts"))
        cands.append(os.path.join(anc, "outputs", "scripts"))
        cands.append(os.path.join(anc, "results", "scripts"))

    del SEARCHED[:]
    SEARCHED.extend(cands)
    for c in cands:
        if os.path.isfile(os.path.join(c, "assemble.py")):
            return c
    return None


SCRIPTS = _find_scripts() or os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Reproduce one PDF parsing run end to end.")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--pdf", default=None, help="override PDF path")
    ap.add_argument("--out", default="/app/output/result.json")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args(argv)

    try:
        import assemble  # noqa: E402
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write("error: cannot import assemble.py: %s: %s\n"
                         % (type(exc).__name__, exc))
        sys.stderr.write("searched %d locations:\n" % len(SEARCHED))
        for c in SEARCHED:
            sys.stderr.write("  - %s\n" % c)
        sys.stderr.write("hint: set SKILL_SCRIPTS to the directory containing assemble.py\n")
        return 3

    passthrough = ["--case", args.case, "--out", args.out, "--work", args.work]
    if args.pdf:
        passthrough += ["--pdf", args.pdf]
    passthrough += ["--dump-analysis", os.path.join(args.work, "analysis.json")]

    print("reproduce: case=%s out=%s scripts=%s" % (args.case, args.out, SCRIPTS))
    return assemble.main(passthrough)


if __name__ == "__main__":
    sys.exit(main())

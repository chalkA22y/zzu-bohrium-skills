#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""复现入口（src/reproduce.py）。

把 scene.json（structural intermediate representation，由遵循 SKILL.md 的 Agent
从材料抽出）+ 材料文本，复现成可编辑 SVG、渲染 PNG/PDF 与 result.json。

默认约定（与题目运行时一致）：
    输入  /input/case.json, /input/task.md, 材料（/input 下）
    工作  /app/work （中间产物 scene.json / source.txt）
    输出  /app/output/result.json + diagram.svg/.png/.pdf

本地复现可覆盖：
    python3 src/reproduce.py --case examples/case.json --scene examples/scene.json \
        --sources examples/source-material.txt --out /tmp/out/result.json

脚本目录**布局无关**定位：同一份包会出现在开发树 / 技能包 / ARM bundle 三种布局，
入口在每一种里都必须能跑，所以按多候选探测 scripts/（见 _find_scripts）。
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

SEARCHED: list = []


def _find_scripts() -> str:
    cands = []
    env = os.environ.get("SKILL_SCRIPTS")
    if env:
        cands.append(env)
    cands += [
        os.path.join(ROOT, "scripts"),
        os.path.join(ROOT, "skills", "scripts"),
        os.path.join(ROOT, "outputs", "scripts"),
        os.path.join(ROOT, "results", "scripts"),
        os.path.join(HERE, "scripts"),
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
    SEARCHED.extend(cands)
    seen = set()
    for c in cands:
        if c in seen:
            continue
        seen.add(c)
        if os.path.isfile(os.path.join(c, "run_case.py")):
            return c
    return ""


SCRIPTS = _find_scripts()
if not SCRIPTS:
    sys.stderr.write("error: 找不到 scripts/（内含 run_case.py）\n")
    sys.stderr.write("searched:\n")
    for c in SEARCHED:
        sys.stderr.write("  - %s\n" % c)
    sys.stderr.write("hint: 设置 SKILL_SCRIPTS 指向 run_case.py 所在目录\n")
    sys.exit(3)
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)


def _resolve_scene(default_scene: str, work: str) -> str:
    cands = []
    if default_scene and os.path.isfile(default_scene):
        cands.append(default_scene)
    cands += [
        os.path.join(work, "scene.json"),
        os.path.join(ROOT, "examples", "scene.json"),
        os.path.join(ROOT, "outputs", "examples", "scene.json"),
        os.path.join(ROOT, "results", "examples", "scene.json"),
    ]
    for c in cands:
        if os.path.isfile(c):
            return c
    return ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="复现装置/路线图绘制")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--scene", default=None)
    ap.add_argument("--sources", nargs="*", default=None)
    ap.add_argument("--out", default="/app/output/result.json")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--scaffold", action="store_true")
    ap.add_argument("--init-scene", action="store_true")
    ap.add_argument("--list-contract", action="store_true")
    args = ap.parse_args(argv)

    import run_case as rc

    if args.scaffold:
        return rc.main(["--case", args.case, "--out", args.out, "--scaffold"])
    if args.list_contract:
        return rc.main(["--case", args.case, "--list-contract"])
    if args.init_scene:
        return rc.main(["--work", args.work, "--init-scene"])

    scene = _resolve_scene(args.scene, args.work)
    if not scene:
        sys.stderr.write("error: 找不到 scene.json（--scene 显式或 <work>/scene.json 或 "
                         "examples/scene.json）。先由 Agent 按 SKILL.md 抽取语义并写入。\n")
        return 3

    argv_list = ["--case", args.case, "--scene", scene, "--out", args.out,
                 "--work", args.work, "--assemble"]
    if args.sources is not None:
        argv_list += ["--sources"] + list(args.sources)
    print("reproduce: scene=%s out=%s scripts=%s" % (scene, args.out, SCRIPTS))
    return rc.main(argv_list)


if __name__ == "__main__":
    sys.exit(main())
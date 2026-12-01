#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把「桥接行」分成真缺陷与疑似误报。

判据（可解释、可复核）：
  真交错 —— 行里出现「粘连词」：单个 token 长度 > 15 个字符。
            两栏文字被逐词交替拼进一行时必然产生这种东西，
            例如 "queriesquery withandallkeysof dimensiondivide"。
  疑似误报 —— 行内 token 都正常短（标题、表格单元、图内标注、上下标公式），
            这类行的 y 跨度大是因为字号差异或跨行排版，不是阅读顺序错。

输出：每个文件的分类计数 + 真缺陷样例，供写入 RESULTS。
"""
from __future__ import annotations

import json
import re
import sys

GLUE_MIN_LEN = 15          # 超过这个长度的 token 视为粘连
CJK = re.compile(r"[\u4e00-\u9fff]")


def classify(text: str) -> str:
    """返回 'real'（真交错）或 'suspect'（疑似误报）。"""
    tokens = [t for t in re.split(r"\s+", text.strip()) if t]
    if not tokens:
        return "suspect"
    # 中文行不靠空格分词，粘连判据不适用 —— 用「中文字符占比」判断是否结构异常
    if sum(len(CJK.findall(t)) for t in tokens) >= 2:
        return "suspect"
    longest = max(len(t) for t in tokens)
    return "real" if longest > GLUE_MIN_LEN else "suspect"


def main(path: str) -> int:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    summary = []
    for rep in data.get("reports", []):
        ro = rep.get("reading_order", {})
        examples = ro.get("bridged_examples") or []
        real = [e for e in examples if classify(e.get("text", "")) == "real"]
        suspect = [e for e in examples if classify(e.get("text", "")) != "real"]
        total_lines = rep.get("scale", {}).get("lines") or 1
        summary.append({
            "file": rep.get("file"),
            "pages": rep.get("scale", {}).get("pages"),
            "lines": total_lines,
            "bridged_total": ro.get("bridged_lines", len(examples)),
            "examples_captured": len(examples),
            "real_interleave": len(real),
            "suspect": len(suspect),
        })

    print("文件".ljust(16) + "页".rjust(5) + "行".rjust(7) + "桥接".rjust(6) +
          "样例".rjust(6) + "真交错".rjust(8) + "疑似误报".rjust(10))
    print("-" * 64)
    for s in summary:
        print("%-16s%5s%7s%6s%6s%8s%10s" % (
            s["file"], s["pages"], s["lines"], s["bridged_total"],
            s["examples_captured"], s["real_interleave"], s["suspect"]))

    print("\n真交错样例（这些是必须修的）：")
    for rep in data.get("reports", []):
        for e in (rep.get("reading_order", {}).get("bridged_examples") or []):
            if classify(e.get("text", "")) == "real":
                t = e["text"]
                print("  [%s p%s] %s" % (rep["file"], e.get("page"), t[:150]))
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: classify-bridged.py <real-papers.json>")
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1]))

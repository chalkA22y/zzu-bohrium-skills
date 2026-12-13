#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""材料文本提取（extract.py）：把材料落成可用于逐字追溯的纯文本 source.txt。

材料可能是 txt/md/csv/tsv、内嵌在 case.json 的文本字段、或 PDF。
本脚本确定性地产出一份 source.txt，validate.py 拿它与 scene 里的每条
source.quote 做逐字比对（核得回）。

PDF 后端按可用性依次尝试 pymupdf(fitz) → pdfplumber → pdfminer → pypdf；
一个都没有就如实返回 degraded，绝不臆造文字。
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any, List

_TEXT_KEYS = ("text", "material", "content", "abstract", "method", "methods",
              "description", "body", "fulltext", "full_text", "passage", "paragraphs")


def probe_backends() -> List[str]:
    out = []
    for name in ("fitz", "pdfplumber", "pdfminer.high_level", "pypdf"):
        try:
            __import__(name)
            out.append(name)
        except Exception:
            pass
    return out


def read_file_text(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext in (".txt", ".md", ".csv", ".tsv", ".bib", ".yaml", ".yml"):
        return _read_utf8(path)
    if ext == ".json":
        return _json_text(path)
    if ext == ".pdf":
        return _pdf_text(path)
    # 其它当纯文本尝试
    return _read_utf8(path)


def _read_utf8(path: str) -> str:
    for enc in ("utf-8", "utf-8-sig", "gb18030", "gbk", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as f:
                return f.read()
        except (UnicodeDecodeError, UnicodeError):
            continue
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def _json_text(path: str) -> str:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    parts: List[str] = []

    def walk(obj, key=""):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, str):
                    if len(v.strip()) >= 20 or k.lower() in _TEXT_KEYS:
                        parts.append(f"[{k}]\n{v.strip()}")
                elif isinstance(v, (dict, list)):
                    walk(v, k)
        elif isinstance(obj, list):
            for it in obj:
                walk(it, key)
        elif isinstance(obj, str):
            if len(obj.strip()) >= 20:
                parts.append(obj.strip())

    walk(data)
    return "\n\n".join(parts)


def _pdf_text(path: str) -> str:
    errs = []
    try:
        import fitz  # pymupdf
        doc = fitz.open(path)
        body = []
        for page in doc:
            body.append(page.get_text("text"))
        doc.close()
        return "\n".join(body)
    except Exception as e:  # noqa: BLE001
        errs.append("fitz: %s" % e)
    try:
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            return "\n".join((p.extract_text() or "") for p in pdf.pages)
    except Exception as e:  # noqa: BLE001
        errs.append("pdfplumber: %s" % e)
    try:
        from pdfminer.high_level import extract_text
        return extract_text(path)
    except Exception as e:  # noqa: BLE001
        errs.append("pdfminer: %s" % e)
    try:
        from pypdf import PdfReader
        reader = PdfReader(path)
        return "\n".join((pg.extract_text() or "") for pg in reader.pages)
    except Exception as e:  # noqa: BLE001
        errs.append("pypdf: %s" % e)
    return "[[PDF_TEXT_EXTRACTION_FAILED]] " + "; ".join(errs)


def collect_text(paths: List[str]) -> str:
    """路径列表 → 合并文本。路径是目录则递归收集可读文本。"""
    chunks: List[str] = []
    for p in paths:
        if not os.path.exists(p):
            chunks.append(f"[[MISSING_PATH: {p}]]")
            continue
        if os.path.isdir(p):
            for root, _d, files in os.walk(p):
                for fn in sorted(files):
                    if fn.lower().endswith((".txt", ".md", ".json", ".csv", ".tsv", ".bib", ".pdf")):
                        try:
                            chunks.append(read_file_text(os.path.join(root, fn)))
                        except Exception as e:  # noqa: BLE001
                            chunks.append(f"[[READ_FAILED {fn}: {e}]]")
        else:
            chunks.append(read_file_text(p))
    return "\n\n".join(c for c in chunks if c.strip())


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="把材料落成纯文本 source.txt")
    ap.add_argument("paths", nargs="*", help="材料文件或目录")
    ap.add_argument("--probe", action="store_true", help="打印可用的 PDF 后端")
    ap.add_argument("--out", default=None, help="输出文本文件路径")
    args = ap.parse_args(argv)

    if args.probe:
        backends = probe_backends()
        print("pdf_backends=" + ",".join(backends) if backends else "pdf_backends=none")
        return 0

    if not args.paths:
        # 默认扫描 /input
        args.paths = ["/input"]
    text = collect_text(args.paths)
    if args.out:
        os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print("wrote %d chars to %s" % (len(text), args.out))
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
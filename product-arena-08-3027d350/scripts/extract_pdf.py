#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PDF 提取层：按能力从强到弱依次尝试多个后端，产出归一化 document JSON。

归一化格式（交给 layout.py 消费）：
    {"source": "...", "backend": "pdfplumber", "degraded": false,
     "pages": [{"page":1,"width":612,"height":792,"words":[{"text":..,"x0":..,..}]}]}

degraded=true 表示后端只给得出纯文本、没有坐标；此时版面逻辑会降级，
结果里会如实标注，而不是假装做过分栏纠正。

用法：
  python3 extract_pdf.py --probe                    # 报告有哪些后端可用
  python3 extract_pdf.py --in a.pdf --out doc.json
  python3 extract_pdf.py --in a.pdf                 # 直接打印到 stdout Σ

退出码：0 成功（可能 degraded）；2 输入问题；3 无可用后端；4 文件加密
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys

BACKENDS = ("pdfplumber", "pymupdf", "pdfminer", "pypdf", "pdftotext")

# 官方镜像声明预装的运行时工具（资源标签：pdf-text-tool / pdf-render-tool / ocr-tool）。
# 平台没有公布它们的调用方式，所以这里只做"发现"，并把 --help 抓到的东西原样报出来，
# 绝不臆测参数。找不到就如实说没找到，并列出搜过的位置。
OFFICIAL_TOOLS = ("pdf-text-tool", "pdf-render-tool", "ocr-tool")

_TOOL_DIRS = (
    "/opt/tools", "/opt/bin", "/usr/local/bin", "/usr/bin", "/app/tools", "/tools",
    "/skills/.tools", "/opt/playground/tools", "/opt/bohr/tools",
)

_TOOL_ENV_DIRS = ("BOHR_TOOLS_DIR", "TOOLS_DIR", "PLAYGROUND_TOOLS_DIR", "SKILL_TOOLS_DIR")


def _tool_dirs():
    dirs = list(_TOOL_DIRS)
    for env in _TOOL_ENV_DIRS:
        v = os.environ.get(env)
        if v:
            dirs.insert(0, v)
    # 相对当前工作目录的几个常见落点
    dirs += [os.path.join(os.getcwd(), "tools"), os.path.join(os.getcwd(), ".tools")]
    seen, out = set(), []
    for d in dirs:
        if d and d not in seen and os.path.isdir(d):
            seen.add(d)
            out.append(d)
    return out


def _discover_tool(name):
    """按多种命名形态找官方工具；找到就抓一次 --help。只做发现，不做猜测。

    命名形态：pdf-text-tool / pdf_text_tool / pdftexttool 都要试，
    因为不同镜像的落地方式不一样。
    """
    variants = [name, name.replace("-", "_"), name.replace("-", ""), name.replace("-", "_").upper()]
    searched = []
    for exe in variants:
        p = shutil.which(exe)
        searched.append("PATH:" + exe)
        if p:
            return {"found": True, "path": p, "via": "PATH", "help": _safe_help(p)}, searched
    for d in _tool_dirs():
        for exe in variants:
            p = os.path.join(d, exe)
            searched.append(p)
            if os.path.isfile(p) and os.access(p, os.X_OK):
                return {"found": True, "path": p, "via": "dir", "help": _safe_help(p)}, searched
    # 也试一下作为 Python 模块存在
    mod = name.replace("-", "_")
    try:
        __import__(mod)
        return {"found": True, "path": "<module %s>" % mod, "via": "module", "help": ""}, searched
    except Exception:  # noqa: BLE001
        pass
    return {"found": False}, searched


def _safe_help(path, limit=600):
    """跑一次 `<tool> --help` 把接口报出来；失败就返回空串，绝不阻塞。"""
    for flag in ("--help", "-h", "--version"):
        try:
            r = subprocess.run([path, flag], capture_output=True, timeout=5)
            txt = (r.stdout or b"") + (r.stderr or b"")
            txt = txt.decode("utf-8", "replace").strip()
            if txt:
                return "%s\n%s" % (flag, txt[:limit])
        except Exception:  # noqa: BLE001
            continue
    return ""


def probe_official_tools():
    """探测镜像声明预装的官方工具，并给出它们各自意味着什么能力。"""
    found, searched = {}, {}
    for name in OFFICIAL_TOOLS:
        info, srch = _discover_tool(name)
        found[name] = info
        searched[name] = srch
    return {
        "tools": found,
        "searched_sample": {k: v[:8] for k, v in searched.items()},
        "capabilities": {
            # 官方文本工具若存在，即使没有任何 Python PDF 库也能拿到文字层
            "official_text_layer": found.get("pdf-text-tool", {}).get("found", False),
            # 官方渲染工具存在才谈得上"渲染页面再走 OCR"
            "page_render": found.get("pdf-render-tool", {}).get("found", False),
            "ocr": found.get("ocr-tool", {}).get("found", False),
        },
        "note": ("发现即报出路径与 --help 原文；未发现不猜测参数。"
                 "这三者缺失不影响纯坐标后端（pdfplumber/pymupdf/pdfminer）的路径。"),
    }


def probe() -> dict:
    """探测当前环境可用的提取后端。"""
    avail = {}
    for name in ("pdfplumber", "fitz", "pdfminer", "pypdf", "PyPDF2"):
        try:
            mod = __import__(name)
            avail[name] = getattr(mod, "__version__", "unknown")
        except Exception:  # noqa: BLE001
            continue
    cli = {}
    for exe in ("pdftotext", "pdfinfo", "mutool", "pdftoppm", "tesseract"):
        path = shutil.which(exe)
        if path:
            cli[exe] = path
    order = []
    if "pdfplumber" in avail:
        order.append("pdfplumber")
    if "fitz" in avail:
        order.append("pymupdf")
    if "pdfminer" in avail:
        order.append("pdfminer")
    if "pypdf" in avail or "PyPDF2" in avail:
        order.append("pypdf")
    if "pdftotext" in cli:
        order.append("pdftotext")
    return {"modules": avail, "cli": cli, "usable_order": order,
            "has_layout_backend": any(b in order for b in ("pdfplumber", "pymupdf")),
            "official_tools": probe_official_tools()}


# ------------------------------------------------------------------ 后端实现

def _try_pdfplumber(path: str) -> dict:
    import pdfplumber  # noqa: F401
    pages = []
    with pdfplumber.open(path) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            words = []
            for w in (page.extract_words(keep_blank_chars=False, use_text_flow=False,
                                         extra_attrs=["size"]) or []):
                words.append({
                    "text": w.get("text", ""),
                    "x0": float(w.get("x0", 0)), "x1": float(w.get("x1", 0)),
                    "y0": float(w.get("bottom", w.get("y0", 0))),
                    "y1": float(w.get("top", w.get("y1", 0))),
                    "size": float(w.get("size") or 0),
                })
            # pdfplumber 的 top/bottom 与 PDF 原生 y 相反，这里统一换算回
            # "原生左下原点"，让下游 layout 只用一套坐标系
            h = float(page.height or 792)
            for w in words:
                t, b = w["y1"], w["y0"]
                w["y0"] = h - b
                w["y1"] = h - t
            pages.append({"page": i, "width": float(page.width or 612),
                          "height": h, "words": words})
    return {"pages": pages, "degraded": False}


def _try_pymupdf(path: str) -> dict:
    """PyMuPDF 后端：统一坐标原点、剔除旋转文字、带上真实字号。

    三个坑都是真实论文才暴露的：

    ① 坐标原点。PyMuPDF 的 get_text 用的是**左上原点**（y 向下增大），
       而本模块对外承诺的是 PDF 原生**左下原点**（y 向上增大）。不换算的话
       下游 layout 的 top = height - y1 会把整篇文档上下颠倒——合成夹具是按
       左下原点造的所以测不出来，真实论文立刻乱序。这里换算：
           y0' = height - y1,  y1' = height - y0
    ② 旋转文字。arXiv 论文左页边竖排的 "arXiv:1810.04805v2 [cs.CL] 24 May
       2019" 词框又高又窄（实测宽 26.7、高 166.1），纵向会压过好几行正文；
       按"纵向重叠聚行"时它把多条正文行粘成一行，读序碎成逐词交替。旋转
       文字不属于正文阅读流，在源头按 dir 剔除并计数，数量进证据。
    ③ 字号。get_text("words") 不带字号，全部记 0 会让标题识别退化成只能靠
       "以数字开头"这条规则；改从 dict 的 span 取真实字号。
    """
    import fitz  # PyMuPDF
    pages = []
    doc = fitz.open(path)
    for i, page in enumerate(doc, start=1):
        h = float(page.rect.height)
        w = float(page.rect.width)

        rot_boxes, span_sizes = [], []
        for block in page.get_text("dict").get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                d = line.get("dir") or (1.0, 0.0)
                bb = line.get("bbox")
                if abs(float(d[1])) > 0.02:          # dir 的 y 分量非 0 = 非水平
                    if bb:
                        rot_boxes.append(bb)
                    continue
                for span in line.get("spans", []):
                    if span.get("bbox"):
                        span_sizes.append((span["bbox"], float(span.get("size") or 0.0)))

        def in_rotated(x, y):
            for (a, b, c, d2) in rot_boxes:
                if a - 1 <= x <= c + 1 and b - 1 <= y <= d2 + 1:
                    return True
            return False

        def size_at(x, y):
            for (a, b, c, d2), s in span_sizes:
                if a - 1 <= x <= c + 1 and b - 1 <= y <= d2 + 1:
                    return s
            return 0.0

        words, dropped = [], 0
        for x0, y0, x1, y1, text, *_ in page.get_text("words"):
            cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            if in_rotated(cx, cy):
                dropped += 1
                continue
            words.append({
                "text": text,
                "x0": float(x0), "x1": float(x1),
                "y0": h - float(y1),                 # 换回左下原点
                "y1": h - float(y0),
                "size": size_at(cx, cy),
            })
        pages.append({"page": i, "width": w, "height": h, "words": words,
                      "rotated_dropped": dropped})
    doc.close()
    return {"pages": pages, "degraded": False}


def _try_pdfminer(path: str) -> dict:
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LTTextContainer, LTChar  # noqa: F401
    pages = []
    for i, page_layout in enumerate(extract_pages(path), start=1):
        words = []
        for element in page_layout:
            if not isinstance(element, LTTextContainer):
                continue
            for line in element:
                text = getattr(line, "get_text", lambda: "")()
                if not text or not text.strip():
                    continue
                for ch in getattr(line, "_objs", []) or []:
                    if type(ch).__name__ != "LTChar":
                        continue
                    c = getattr(ch, "get_text", lambda: "")()
                    if not c or not c.strip():
                        continue
                    words.append({"text": c, "x0": float(ch.x0), "y0": float(ch.y0),
                                  "x1": float(ch.x1), "y1": float(ch.y1),
                                  "size": float(getattr(ch, "size", 0) or 0)})
        pages.append({"page": i,
                      "width": float(getattr(page_layout, "width", 612)),
                      "height": float(getattr(page_layout, "height", 792)),
                      "words": words})
    return {"pages": pages, "degraded": False}


def _try_pypdf(path: str) -> dict:
    try:
        from pypdf import PdfReader
    except ImportError:
        from PyPDF2 import PdfReader
    reader = PdfReader(path)
    pages = []
    for i, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:  # noqa: BLE001
            text = ""
        box = page.mediabox
        pages.append({"page": i, "text": text,
                      "width": float(box.width or 612),
                      "height": float(box.height or 792), "words": []})
    return {"pages": pages, "degraded": True}


def _try_pdftotext(path: str) -> dict:
    exe = shutil.which("pdftotext")
    if not exe:
        raise RuntimeError("pdftotext not found")
    out = subprocess.run([exe, "-layout", path, "-"], capture_output=True, timeout=120)
    if out.returncode != 0:
        raise RuntimeError("pdftotext failed: %s" % out.stderr.decode("utf-8", "replace")[:200])
    text = out.stdout.decode("utf-8", "replace")
    chunks = text.split("\f")
    pages = [{"page": i, "text": c, "width": 612.0, "height": 792.0, "words": []}
             for i, c in enumerate(chunks, start=1)]
    return {"pages": pages, "degraded": True}


_IMPL = {
    "pdfplumber": _try_pdfplumber,
    "pymupdf": _try_pymupdf,
    "pdfminer": _try_pdfminer,
    "pypdf": _try_pypdf,
    "pdftotext": _try_pdftotext,
}


def extract(path: str, allow_bootstrap: bool = True) -> dict:
    info = probe()
    errors = []
    if not info["usable_order"] and allow_bootstrap:
        # 镜像里没有任何 PDF 后端：先试着装一个，装不上再如实失败。
        try:
            import bootstrap
            boot = bootstrap.ensure(verbose=True)
            if boot.get("ok"):
                info = probe()
                errors.append("bootstrap: installed %s" % boot.get("installed"))
        except Exception as exc:  # noqa: BLE001
            errors.append("bootstrap failed: %s: %s" % (type(exc).__name__, exc))

    for name in info["usable_order"]:
        try:
            doc = _IMPL[name](path)
            words_total = sum(len(p.get("words") or []) for p in doc["pages"])
            chars = sum(len(str(p.get("text") or "")) +
                        sum(len(w.get("text", "")) for w in (p.get("words") or []))
                        for p in doc["pages"])
            if words_total == 0 and chars < 20:
                errors.append("%s: produced no text" % name)
                continue
            doc.update({"source": path, "backend": name,
                        "fallback_chain": info["usable_order"]})
            return doc
        except Exception as exc:  # noqa: BLE001
            errors.append("%s: %s: %s" % (name, type(exc).__name__, exc))
            continue
    raise RuntimeError("; ".join(errors) or "no usable backend")


def check_input(path: str) -> None:
    if not os.path.exists(path):
        sys.stderr.write("error: E_INPUT: file not found: %s\n" % path)
        sys.exit(2)
    if os.path.isdir(path):
        sys.stderr.write("error: E_INPUT: path is a directory: %s\n" % path)
        sys.exit(2)
    with open(path, "rb") as fh:
        head = fh.read(1024)
    if b"%PDF" not in head[:1024]:
        sys.stderr.write("error: E_INPUT: not a PDF (missing %%PDF header): %s\n" % path)
        sys.exit(2)
    if b"/Encrypt" in head:
        sys.stderr.write("error: E_ENCRYPTED: PDF appears to be encrypted; "
                         "cannot extract without a password\n")
        sys.exit(4)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Extract a PDF into the normalized document JSON.")
    ap.add_argument("--in", dest="inp", required=False, help="input PDF path")
    ap.add_argument("--out", dest="out", default=None, help="output JSON path (default: stdout)")
    ap.add_argument("--probe", action="store_true", help="report available backends and exit")
    args = ap.parse_args(argv)

    if args.probe:
        print(json.dumps(probe(), ensure_ascii=False, indent=2))
        return 0
    if not args.inp:
        ap.error("--in is required unless --probe is given")

    check_input(args.inp)
    try:
        doc = extract(args.inp)
    except RuntimeError as exc:
        sys.stderr.write("error: E_NO_BACKEND: %s\n" % exc)
        sys.stderr.write("hint: install pdfplumber or pymupdf, or use the image/OCR route\n")
        return 3

    payload = json.dumps(doc, ensure_ascii=False)
    if args.out:
        parent = os.path.dirname(os.path.abspath(args.out))
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(payload)
        words = sum(len(p.get("words") or []) for p in doc["pages"])
        print("extract: %s backend=%s pages=%d words=%d degraded=%s"
              % (args.out, doc["backend"], len(doc["pages"]), words, doc["degraded"]))
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())

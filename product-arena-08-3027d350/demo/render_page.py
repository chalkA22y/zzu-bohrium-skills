"""把 PDF 的某一页渲染成 JPEG，供体验页显示「真实页面缩略图」。

单独成文件而不是内联字符串，是因为 Windows 下把带引号/反斜杠的 Python
塞进命令行会被 PowerShell 反复转义出错（这个坑已经踩过好几次）。
"""
import argparse
import sys


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--page", type=int, default=1)
    ap.add_argument("--dpi", type=int, default=80)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)

    try:
        import fitz
    except Exception as e:  # 缺 PyMuPDF 时不要抛栈，交给调用方报可读错误
        print("PyMuPDF 不可用: %s" % e, file=sys.stderr)
        return 3

    # 输出目录可能还不存在（服务刚起、或单跑脚本时），先建好，
    # 否则 PyMuPDF 会报 "cannot open file ... No such file or directory"。
    import os
    d = os.path.dirname(os.path.abspath(a.out))
    if d:
        os.makedirs(d, exist_ok=True)

    try:
        with fitz.open(a.pdf) as doc:
            if not (1 <= a.page <= doc.page_count):
                print("页码越界: %d / %d" % (a.page, doc.page_count), file=sys.stderr)
                return 2
            pm = doc[a.page - 1].get_pixmap(dpi=a.dpi, colorspace=fitz.csRGB)
            pm.save(a.out, jpg_quality=72)
    except Exception as e:
        print("渲染失败: %s: %s" % (type(e).__name__, e), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

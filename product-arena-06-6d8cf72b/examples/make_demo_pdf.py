#!/usr/bin/env python3
"""Render examples/paper.md into a demo PDF (optional; needs reportlab).

Usage: python3 examples/make_demo_pdf.py /tmp/pdfcase/paper.pdf
The PDF is only a test fixture for the PDF extraction path; the markdown file is
the canonical runnable example. The demo content is synthetic.
"""
import os
import re
import sys


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "demo.pdf"
    twocol = len(sys.argv) > 2 and sys.argv[2] == "twocol"
    try:
        from reportlab.lib.pagesizes import LETTER
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.platypus import (SimpleDocTemplate, BaseDocTemplate, Frame,
                                        PageTemplate, Paragraph, Spacer)
    except Exception as e:
        print("reportlab not available: %s" % e, file=sys.stderr)
        return 2
    src_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "paper.md")
    with open(src_path, "r", encoding="utf-8") as f:
        src = f.read()
    src = src.replace(
        "This document is a SYNTHETIC example written only to demonstrate the skill interface. "
        "It is not a real study and its numbers must not be cited as scientific evidence.",
        "Synthetic demo document for interface testing only; not a real study.")
    styles = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=styles["BodyText"], fontSize=9.5, leading=13)
    head = ParagraphStyle("h", parent=styles["Heading2"], fontSize=12, spaceBefore=8, spaceAfter=3)
    flow = []
    for line in src.split("\n"):
        t = line.strip()
        if not t:
            flow.append(Spacer(1, 5)); continue
        t = re.sub(r"^#+\s*", "", t)
        if re.match(r"^(\d+\.?\d*\s+[A-Z]|Abstract|References)", t) and len(t) < 90:
            flow.append(Paragraph(t, head))
        else:
            flow.append(Paragraph(t.replace("&", "&amp;"), body))
    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    if twocol:
        margin, gap = 54, 24
        colw = (LETTER[0] - 2 * margin - gap) / 2.0
        h = LETTER[1] - 2 * margin
        f1 = Frame(margin, margin, colw, h, id="left", topPadding=0, bottomPadding=0)
        f2 = Frame(margin + colw + gap, margin, colw, h, id="right",
                   topPadding=0, bottomPadding=0)
        doc = BaseDocTemplate(out, pagesize=LETTER, leftMargin=margin,
                              rightMargin=margin, topMargin=margin, bottomMargin=margin)
        doc.addPageTemplates([PageTemplate(id="two", frames=[f1, f2])])
        doc.build(flow)
    else:
        SimpleDocTemplate(out, pagesize=LETTER, leftMargin=54, rightMargin=54,
                          topMargin=54, bottomMargin=54).build(flow)
    print("wrote %s%s" % (out, " (two-column)" if twocol else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())

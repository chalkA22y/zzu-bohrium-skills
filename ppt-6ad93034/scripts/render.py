"""Render inspection previews without LibreOffice.

The editable deliverable is the .pptx. For inspection we render each slide's
text/claim layout to a PDF (reportlab) and PNG thumbnails (matplotlib), so a
reviewer can confirm composition and spot overflow without PowerPoint. These
previews are drawn from the same plan that built the deck, not from parsing
the pptx, so they are honest about intended layout.
"""
import os

from pkgroute import pkg_import
fontfix = pkg_import("fontfix")


def render_pdf(plan, out_path):
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import inch
    from reportlab.pdfgen import canvas
    from reportlab.lib.colors import HexColor

    fontfix.register()
    w, h = landscape(A4)
    c = canvas.Canvas(out_path, pagesize=landscape(A4))
    ink = HexColor("#1F2937")
    accent = HexColor("#2F6FB0")
    muted = HexColor("#555F6B")
    foot = HexColor("#9AA3AD")
    for i, sp in enumerate(plan["slides"]):
        # header
        c.setStrokeColor(accent)
        c.setLineWidth(2)
        c.line(0.5 * inch, h - 0.7 * inch, 0.75 * inch, h - 0.7 * inch)
        c.setFillColor(ink)
        c.setFont("Helvetica-Bold", 22)
        c.drawString(0.85 * inch, h - 0.75 * inch, sp["title"][:70])
        y = h - 1.5 * inch
        c.setFont("Helvetica", 15)
        c.setFillColor(HexColor("#242A33"))
        if sp["bullets"]:
            for b in sp["bullets"]:
                c.setFillColor(accent)
                c.drawString(0.85 * inch, y, "\u2022")
                c.setFillColor(HexColor("#242A33"))
                for line in _wrap(b["text"], 90):
                    c.drawString(1.05 * inch, y, line)
                    y -= 0.32 * inch
                    if y < 0.7 * inch:
                        c.showPage()
                        y = h - 1.0 * inch
                y -= 0.15 * inch
        else:
            c.setFillColor(muted)
            c.drawString(0.85 * inch, y, "(no verbatim claim available)")
        # footer
        c.setFillColor(foot)
        c.setFont("Helvetica", 9)
        c.drawString(0.5 * inch, 0.4 * inch, plan["title"][:80])
        c.drawRightString(w - 0.5 * inch, 0.4 * inch, "%d / %d" % (
            i + 1, len(plan["slides"])))
        c.showPage()
    c.save()
    return out_path


def render_pngs(plan, out_dir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fontfix.register()
    files = []
    for i, sp in enumerate(plan["slides"]):
        fig, ax = plt.subplots(figsize=(6.67, 3.75), dpi=110)
        ax.axis("off")
        ax.set_xlim(0, 100)
        ax.set_ylim(0, 100)
        ax.text(4, 92, sp["title"][:60], fontsize=13, weight="bold",
                va="top", wrap=True)
        y = 82
        for b in sp.get("bullets", []):
            txt = "\u2022 " + b["text"][:150]
            ax.text(6, y, txt, fontsize=8.5, va="top", wrap=True)
            y -= max(3, 2.0 * (len(txt) // 60 + 1))
            if y < 6:
                break
        ax.text(4, 2, "%d/%d  |  %s" % (i + 1, len(plan["slides"]),
                plan["title"][:40]), fontsize=6.5, color="#9AA3AD")
        p = os.path.join(out_dir, "slide_%02d.png" % (i + 1))
        fig.savefig(p, dpi=110, bbox_inches="tight")
        plt.close(fig)
        files.append(p)
    return files


def _wrap(text, width):
    words = text.split()
    lines, cur = [], ""
    for wd in words:
        if len(cur) + len(wd) + 1 > width:
            if cur:
                lines.append(cur)
            cur = wd
        else:
            cur = (cur + " " + wd).strip()
    if cur:
        lines.append(cur)
    return lines or [""]
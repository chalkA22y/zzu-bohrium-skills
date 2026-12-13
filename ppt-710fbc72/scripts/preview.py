"""Render slides to PNG (+ a combined PDF) as a *text-layout preview*.

The evaluation image has no LibreOffice, so a native Office -> PDF render is not
possible there. What we do instead is a deterministic matplotlib text layout of
the SAME slide content (title / claim / bullets / footer) in theme colors, at
proportional sizes. This is honest and reproducible: the preview_kind is always
recorded, and PNG/PDF come from one drawing function so they are consistent
with each other.
"""
import os

from . import common, template


def _read_slide_text(slide):
    """Extract (title, body_lines, footer) from a slide's placeholders."""
    title = ""
    body = []
    footer = ""
    for ph in slide.placeholders:
        try:
            t = ph.placeholder_format.type
        except Exception:
            continue
        text = ph.text_frame.text if ph.text_frame else ""
        if t in (1, 3) and not title:            # TITLE / CENTER_TITLE
            title = text
        elif t in (7, 2):                        # OBJECT / BODY
            body = [ln for ln in text.split("\n") if ln.strip()]
        elif t == 15:                            # FOOTER
            footer = text
    return title, body, footer


def render_deck(pptx_path, out_dir, spec):
    """Render PNGs + a combined PDF of the deck's text layout. Returns meta."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages

    from pptx import Presentation
    prs = Presentation(pptx_path)

    out_dir = os.path.join(out_dir, "previews")
    os.makedirs(out_dir, exist_ok=True)

    accent = template.rgb_of(spec.get("theme", {}).get("colors", {}).get(
        "accent1", "1F4E79"))
    accent_c = tuple(c / 255.0 for c in accent)
    dark = template.rgb_of(spec.get("theme", {}).get("colors", {}).get("dk1", "1F2A44"))
    dark_c = tuple(c / 255.0 for c in dark)
    grey_c = (0.45, 0.45, 0.45)

    font_path = common.find_font()
    fp = None
    if font_path:
        try:
            from matplotlib.font_manager import FontProperties
            fp = FontProperties(fname=font_path)
        except Exception:
            fp = None
    cjk_found = bool(font_path) and any(
        k in font_path.lower() for k in ("msyh", "simhei", "simsun", "cjk", "wqy", "noto"))

    pngs = []
    W, H = spec["slide_size_in"]["width"], spec["slide_size_in"]["height"]
    pdf_path = os.path.join(out_dir, "deck_preview.pdf")

    with PdfPages(pdf_path) as pdf:
        for si, slide in enumerate(prs.slides):
            title, body, footer = _read_slide_text(slide)
            fig, ax = plt.subplots(figsize=(W, H))
            ax.set_xlim(0, W); ax.set_ylim(0, H)
            ax.axis("off")
            ax.add_patch(plt.Rectangle((0, 0), W, H, facecolor="#FFFFFF",
                                       edgecolor="none"))
            y = H - 0.65
            if title:
                ax.text(0.5, y, title, fontsize=20, color=accent_c, fontweight="bold",
                        va="top", ha="left", fontproperties=fp, wrap=True)
            y -= 1.0
            for line in body[:14]:
                ax.text(0.6, y, line, fontsize=12, color=dark_c, va="top", ha="left",
                        fontproperties=fp, wrap=True)
                y -= 0.42
            ax.text(0.5, 0.25, footer, fontsize=8, color=grey_c, va="bottom",
                    ha="left", fontproperties=fp, wrap=True)
            ax.text(W - 0.5, 0.25, str(si + 1), fontsize=9, color=grey_c,
                    va="bottom", ha="right")
            png = os.path.join(out_dir, "slide-%02d.png" % (si + 1))
            fig.savefig(png, dpi=90, facecolor="white")
            pdf.savefig(fig)
            plt.close(fig)
            pngs.append(os.path.basename(png))

    return {
        "preview_kind": "matplotlib-text-layout",
        "note": "Not a native Office render (LibreOffice unavailable on the eval "
                "image); text layout + theme colors only; CJK glyphs may be "
                "missing on Linux if no CJK font is installed.",
        "png": pngs, "pdf": "previews/deck_preview.pdf",
        "cjk_font_found": cjk_found, "font_path": font_path,
    }
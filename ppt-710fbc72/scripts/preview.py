"""Render slides to PNG (+ a combined PDF) as a *text-layout preview*.

The evaluation image has no LibreOffice, so a native Office -> PDF render is not
possible there. What we do instead is a deterministic matplotlib text layout of
the SAME slide content (title / claim / bullets / footer) in theme colors, at
proportional sizes. This is honest and reproducible: the preview_kind is always
recorded, and PNG/PDF come from one drawing function so they are consistent
with each other.
"""
import os
import shutil
import subprocess

from . import common, template


def _find_soffice():
    for name in ("soffice", "libreoffice"):
        p = shutil.which(name)
        if p:
            return p
    return None


def _native_pdf(pptx_path, out_dir):
    """Try a REAL Office render (LibreOffice) pptx->PDF. Returns (pdf_path, kind)
    or (None, reason). This is the only honest 'native' render available in a
    generic Linux sandbox; the platform harness's office-renderer is the
    alternative when the Agent has that tool."""
    soffice = _find_soffice()
    nav = os.path.join(out_dir, "previews")
    os.makedirs(nav, exist_ok=True)
    if not soffice:
        return None, "no soffice/libreoffice on PATH"
    try:
        proc = subprocess.run(
            [soffice, "--headless", "--convert-to", "pdf", "--outdir", nav,
             pptx_path], capture_output=True, text=True, timeout=300)
        pdf = os.path.join(nav, os.path.splitext(os.path.basename(pptx_path))[0] + ".pdf")
        if proc.returncode == 0 and os.path.isfile(pdf):
            return pdf, "soffice-native-pdf"
        return None, "soffice exit=%s: %s" % (proc.returncode, proc.stderr[:200])
    except Exception as e:
        return None, "soffice error: %s" % e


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
            ax.text(0.5, 0.25, footer, fontsize=7, color=grey_c, va="bottom",
                    ha="left", fontproperties=fp, wrap=True)
            ax.text(W - 0.5, 0.25, str(si + 1), fontsize=8, color=grey_c,
                    va="bottom", ha="right")
            png = os.path.join(out_dir, "slide-%02d.png" % (si + 1))
            fig.savefig(png, dpi=90, facecolor="white")
            pdf.savefig(fig)
            plt.close(fig)
            pngs.append(os.path.basename(png))

    # try a REAL native render (LibreOffice) — highest-fidelity fallback chain:
    # office-renderer (harness tool, used by Agent per SKILL.md) > soffice > matplotlib
    native_pdf, native_note = _native_pdf(pptx_path, out_dir)
    if native_pdf:
        kind = "native-office-pdf + matplotlib-png"
        note = ("Native PDF produced by LibreOffice (real render); PNG still "
                "matplotlib text-layout. " + native_note)
        native_rel = "previews/" + os.path.basename(native_pdf)
    else:
        kind = "matplotlib-text-layout"
        note = ("Not a native Office render (%s). If you have the platform "
                "office-renderer tool or LibreOffice, render presentation.pptx "
                "to PDF/PNG with it for a true render; set preview_kind "
                "accordingly." % native_note)
        native_rel = None

    return {
        "preview_kind": kind,
        "note": note,
        "png": pngs, "pdf": "previews/deck_preview.pdf",
        "native_pdf": native_rel,
        "cjk_font_found": cjk_found, "font_path": font_path,
    }
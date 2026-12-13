"""Render slide previews (PNG) from the content_plan.

Honest about scope: if LibreOffice is available we would render the actual
.pptx; when it is not (common in slim sandboxes) we draw a faithful *content
wireframe* of each slide with PIL. The result.json records `preview_kind`
so a reviewer knows exactly what they are looking at.
"""
import os
import subprocess
import textwrap

from . import common

_W, _H = 1280, 720


def _try_soffice(pptx_path, out_dir):
    """Attempt a real PPTX->PDF render via LibreOffice; return pdf path or None."""
    for exe in ("soffice", "libreoffice"):
        try:
            r = subprocess.run([exe, "--headless", "--convert-to", "pdf",
                                "--outdir", out_dir, pptx_path],
                               capture_output=True, timeout=120)
            pdf = os.path.join(out_dir,
                               os.path.splitext(os.path.basename(pptx_path))[0] + ".pdf")
            if r.returncode == 0 and os.path.isfile(pdf):
                return pdf
        except Exception:
            continue
    return None


def _draw_wireframe(plan, out_dir):
    """Draw per-slide PNG wireframes with PIL."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception as e:
        return [], "PIL unavailable: %s" % e

    font_path = common.find_font()
    # choose sizes by font availability; fall back to PIL default bitmap font
    try:
        title_f = ImageFont.truetype(font_path, 40) if font_path else ImageFont.load_default()
        body_f = ImageFont.truetype(font_path, 24) if font_path else ImageFont.load_default()
        small_f = ImageFont.truetype(font_path, 18) if font_path else ImageFont.load_default()
        _has_cjk = True
    except Exception:
        title_f = body_f = small_f = ImageFont.load_default()
        _has_cjk = False

    def draw_text(d, xy, txt, font, fill):
        x, y = xy
        for line in txt.split("\n"):
            d.text((x, y), line, font=font, fill=fill)
            y += font.getbbox(line)[3] + 6

    paths = []
    meta = plan.get("meta", {})
    title = meta.get("title", "(untitled)")
    # title slide
    img = Image.new("RGB", (_W, _H), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, _W, 70], fill=(31, 78, 121))
    draw_text(d, (40, 20), "Academic presentation (preview)", small_f, (255, 255, 255))
    draw_text(d, (40, 260), title[:70], title_f, (31, 78, 121))
    if meta.get("narrative_line"):
        draw_text(d, (40, 380), "Narrative: " + str(meta["narrative_line"])[:120],
                  body_f, (32, 32, 32))
    p = os.path.join(out_dir, "preview_000.png")
    img.save(p)
    paths.append(p)

    n = 0
    for section in plan.get("sections", []):
        for slide in section.get("slides", []):
            n += 1
            img = Image.new("RGB", (_W, _H), (255, 255, 255))
            d = ImageDraw.Draw(img)
            d.rectangle([0, 0, _W, 58], fill=(31, 78, 121))
            draw_text(d, (36, 16), str(section.get("heading", ""))[:80],
                      small_f, (220, 230, 245))
            draw_text(d, (40, 90), str(slide.get("title", ""))[:70],
                      title_f, (20, 20, 20))
            d.line([(40, 150), (_W - 40, 150)], fill=(31, 78, 121), width=2)
            if slide.get("claim"):
                draw_text(d, (40, 165),
                          "Key message: " + textwrap.shorten(str(slide["claim"]), 130),
                          body_f, (31, 78, 121))
            y = 230
            for b in slide.get("bullets", [])[:6]:
                wrapped = textwrap.shorten(str(b), 120)
                draw_text(d, (40, y), "\u2022 " + wrapped, body_f, (32, 32, 32))
                y += 44
            locs = ", ".join(e.get("source_id", "") for e in slide.get("evidence", []))
            draw_text(d, (36, _H - 46), ("Sources: " + locs)[:150],
                      small_f, (110, 110, 110))
            p = os.path.join(out_dir, "preview_%03d.png" % n)
            img.save(p)
            paths.append(p)

    return paths, ("wireframe (PIL, no LibreOffice)" +
                   ("" if _has_cjk else " [no CJK font; CJK may render as boxes]"))


def render(plan, pptx_path, out_dir):
    """Render previews; returns (paths, kind, notes)."""
    os.makedirs(out_dir, exist_ok=True)
    pdf = _try_soffice(pptx_path, out_dir)
    if pdf:
        # convert pdf pages to png via fitz if available
        pngs = []
        try:
            try:
                import fitz
            except ImportError:
                import pymupdf as fitz
            doc = fitz.open(pdf)
            for i in range(doc.page_count):
                pix = doc[i].get_pixmap(dpi=110)
                p = os.path.join(out_dir, "preview_%03d.png" % i)
                pix.save(p)
                pngs.append(p)
            doc.close()
            return pngs, "real-render (LibreOffice->PDF->PNG)", [pdf]
        except Exception as e:
            return [pdf], "real-render (LibreOffice PDF only)", \
                   "PDF generated but PNG conversion failed: %s" % e
    paths, note = _draw_wireframe(plan, out_dir)
    return paths, "content-wireframe", [note]
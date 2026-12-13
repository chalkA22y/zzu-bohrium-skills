# -*- coding: utf-8 -*-
"""render_preview.py -- PNG previews of the deck, drawn with Pillow.

Why not LibreOffice -> PDF: the cloud sandbox has no soffice, and python-pptx does not
render. These PNGs are drawn from the SAME slide plan / model the .pptx was built from,
so a reviewer can inspect slide content without opening PowerPoint. They are explicitly
labelled as previews, not a font-exact render of the .pptx.
"""
from __future__ import annotations

import os

from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 720
BLUE = (0x1F, 0x38, 0x64)
ACCENT = (0x44, 0x72, 0xC4)
TEXT = (0x33, 0x33, 0x33)
MUTED = (0x77, 0x77, 0x77)
WHITE = (255, 255, 255)
LIGHT = (0xF2, 0xF2, 0xF2)

_font_cache = {}


def _find_font(size):
    if size in _font_cache:
        return _font_cache[size]
    # prefer a CJK-capable font, then DejaVu, then PIL bitmap default
    cands = [
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\msyh.ttf",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\simsun.ttc",
        r"C:\Windows\Fonts\arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    font = None
    for c in cands:
        if os.path.isfile(c):
            try:
                font = ImageFont.truetype(c, size)
                break
            except Exception:
                continue
    if font is None:
        try:
            font = ImageFont.load_default()
        except Exception:
            font = None
    _font_cache[size] = font
    return font


def _fit(text, size, max_w, draw):
    font = _find_font(size)
    while size > 11 and font is not None:
        if draw.textlength(text, font=font) <= max_w:
            break
        size -= 1
        font = _find_font(size)
    return font, size


def _wrap(text, font, max_w, draw):
    lines, cur = [], ""
    for ch in text:
        if draw.textlength(cur + ch, font=font) > max_w and cur:
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def _draw_text(draw, xy, text, size, color=TEXT, max_w=None, center=False):
    font = _find_font(size)
    x, y = xy
    if max_w and font is not None:
        for ln in _wrap(text, font, max_w, draw):
            tw = draw.textlength(ln, font=font)
            draw.text((x - tw // 2 if center else x, y), ln, font=font, fill=color)
            y += size + 6
    else:
        if font is not None:
            draw.text(xy, text, font=font, fill=color)
    return y


def render_slide(sl, deck_title, page, total) -> Image.Image:
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    kind = sl.get("kind", "content")
    title = sl.get("title") or ""
    bullets = [b.get("text", "") for b in (sl.get("bullets") or [])]

    if kind == "title":
        d.rectangle([0, 0, W, H], fill=BLUE)
        _draw_text(d, (W // 2, 250), title, 46, WHITE, max_w=W - 160, center=True)
        if bullets:
            _draw_text(d, (W // 2, 390), bullets[0], 22, WHITE, max_w=W - 200, center=True)
    elif kind == "section":
        d.rectangle([0, 260, W, 460], fill=ACCENT)
        _draw_text(d, (W // 2, 380), title, 40, WHITE, max_w=W - 200, center=True)
    elif kind == "figure":
        d.rectangle([0, 0, W, 90], fill=BLUE)
        _draw_text(d, (40, 22), title, 30, WHITE, max_w=W - 160)
        d.rectangle([64, 130, W - 64, 480], fill=LIGHT, outline=ACCENT, width=3)
        _draw_text(d, (W // 2, 280), title, 26, BLUE, max_w=W - 200, center=True)
        if bullets:
            _draw_text(d, (64, 520), "图注：" + bullets[0], 17, MUTED, max_w=W - 128)
    elif kind == "references":
        d.rectangle([0, 0, W, 90], fill=BLUE)
        _draw_text(d, (40, 22), title, 30, WHITE)
        y = 130
        for b in bullets[:14]:
            y = _draw_text(d, (50, y), b[:110], 15, MUTED, max_w=W - 100)
    elif kind == "thank_you":
        d.rectangle([0, 0, W, H], fill=BLUE)
        _draw_text(d, (W // 2, 320), title or "谢谢 · 欢迎提问", 46, WHITE, max_w=W - 200, center=True)
    else:  # content / conclusion
        d.rectangle([0, 0, W, 90], fill=BLUE)
        _draw_text(d, (40, 22), title, 30, WHITE, max_w=W - 160)
        claim = sl.get("claim")
        y = 130
        if claim:
            y = _draw_text(d, (50, y), claim, 20, ACCENT, max_w=W - 100)
            y += 16
        for b in bullets[:7]:
            y = _draw_text(d, (50, y), "•  " + b, 18, TEXT, max_w=W - 100)
            y += 8
    # footer
    d.text((40, H - 34), deck_title[:70], font=_find_font(13), fill=MUTED)
    d.text((W - 90, H - 34), "%d/%d" % (page, total), font=_find_font(13), fill=MUTED)
    return img


def render_previews(plan: dict, out_dir: str) -> list[str]:
    os.makedirs(out_dir, exist_ok=True)
    slides = plan.get("slides") or []
    total = len(slides) + 1
    deck_title = plan.get("deck_title", "")
    paths = []
    for i, sl in enumerate(slides):
        img = render_slide(sl, deck_title, i + 1, total)
        p = os.path.join(out_dir, "slide_%02d.png" % (i + 1))
        img.save(p)
        paths.append(p)
    # thank-you preview
    img = render_slide({"kind": "thank_you"}, deck_title, total, total)
    p = os.path.join(out_dir, "slide_%02d.png" % total)
    img.save(p)
    paths.append(p)
    return paths
"""Minimal in-place editing of an existing .pptx.

The task is "generate AND edit". Editing loads the given deck (preserving its
master, colour scheme and footer — exactly the failure mode the brief calls
out: "改一页时顺手改坏母版"), then applies deterministic text edits and
records every before/after change. Supported actions (kept small and safe):

  * retitle  : replace the largest-font text box on target slides
  * compress : truncate long body text to N sentences (verbatim prefix + ellipsis)

Edits are verbatim truncations/substitutions only — no new facts, no
paraphrase, so evidence mapping stays valid.
"""
import os
import re

_SENT_END = re.compile(r"(?<=[.!?。！？])\s+")


def _truncate_sentences(text, n):
    if len(text) <= 160:
        return text, False
    parts = _SENT_END.split(text.strip())
    if len(parts) <= n:
        return text.strip(), False
    head = " ".join(parts[:n])
    return head.rstrip() + " ...", True


def _title_shape(slide):
    """Heuristic: the text box whose first run has the largest font size."""
    best = None
    best_sz = -1
    for shp in slide.shapes:
        if not shp.has_text_frame:
            continue
        txt = shp.text_frame.text.strip()
        if not txt:
            continue
        sz = 0
        for p in shp.text_frame.paragraphs:
            for r in p.runs:
                if r.font.size:
                    sz = max(sz, r.font.size.pt)
        if sz > best_sz:
            best_sz = sz
            best = shp
    return best


def edit_existing(pptx_path, edits, out_path):
    from pptx import Presentation
    prs = Presentation(pptx_path)  # keeps master/theme/footer intact
    records = []
    slides = list(prs.slides)

    for idx, e in enumerate(edits):
        if isinstance(e, str):
            e = {"action": e}
        action = (e.get("action") or e.get("type") or "").lower()
        target = e.get("slide")
        targets = slides if target is None else [
            slides[int(target)] if 0 <= int(target) < len(slides) else None]
        targets = [t for t in targets if t is not None]

        if action in ("retitle", "set_title"):
            for sl in targets:
                shp = _title_shape(sl)
                if shp is None:
                    records.append({"index": idx, "action": action,
                                    "status": "no_title_shape"})
                    continue
                before = shp.text_frame.text.strip()
                new = e.get("title") or e.get("text") or ""
                if new:
                    _replace_text(shp, new)
                    records.append({"index": idx, "action": action,
                                    "slide": sl.shapes[0].shape_id,
                                    "before": before, "after": new,
                                    "status": "ok"})
        elif action in ("compress", "shrink", "tighten"):
            n = int(e.get("sentences") or 3)
            for sl in targets:
                for shp in sl.shapes:
                    if not shp.has_text_frame:
                        continue
                    txt = shp.text_frame.text.strip()
                    if not txt:
                        continue
                    new, changed = _truncate_sentences(txt, n)
                    if changed:
                        _replace_text(shp, new)
                        records.append({"index": idx, "action": action,
                                        "before": txt, "after": new,
                                        "status": "ok"})
        else:
            records.append({"index": idx, "action": action,
                            "status": "unsupported"})

    prs.save(out_path)
    return records


def _replace_text(shape, text):
    tf = shape.text_frame
    tf.clear()
    first = True
    for para in text.split("\n"):
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        r = p.add_run()
        r.text = para


def detect_edit_request(case, input_dir):
    """Return (pptx_path, edits) when the case asks to edit an existing deck,
    else None. Looks in case.json keys and for any .pptx file in input_dir."""
    edits = case.get("edits") or case.get("edit_instructions") or \
        case.get("edit")
    if isinstance(edits, str):
        edits = [{"action": edits}]
    edits = edits if isinstance(edits, list) else None

    pptx = case.get("existing_pptx") or case.get("starting_deck") or \
        case.get("input_pptx") or case.get("deck")
    if isinstance(pptx, str):
        p = os.path.join(input_dir, pptx)
        if os.path.isfile(p):
            return p, edits

    # fallback: any .pptx in input_dir (excluding our own outputs)
    cands = [f for f in os.listdir(input_dir)
             if f.lower().endswith(".pptx") and
             not f.startswith("presentation")]
    if cands:
        return os.path.join(input_dir, cands[0]), edits

    return None
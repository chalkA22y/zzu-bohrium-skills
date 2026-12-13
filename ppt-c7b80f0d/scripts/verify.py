# -*- coding: utf-8 -*-
"""verify.py -- the anti-fabrication + evidence-traceability gate.

After a plan is drafted (by the agent or by the deterministic fallback), this module
checks, per slide, that:

  * every number written on the slide also exists somewhere in the paper (normalized);
  * every number+unit pair written on the slide also exists as a pair in the paper
    (catches "5 mL" -> "5 L", "17.3%" -> "17.3", "12 ms" -> "12 s" rewrites);
  * every "Figure N" / "Table N" reference matches a caption that actually exists;
  * every content bullet carries a source locator that resolves back to paper text.

Violations are typed and graded: "hard" violations must be fixed before the deck is
final (they are fabrication / dangling-reference risks); "soft" ones are traceability
completeness warnings reported for human review. Nothing here fabricates: the paper
is the only source of truth.
"""
from __future__ import annotations

import re

from common import extract_measurements, extract_numbers


def _figure_table_refs(text):
    out = []
    for m in re.finditer(r"(Figure|Fig\.?|Table|图|表)\s*(\d+)", text, re.IGNORECASE):
        w = m.group(1)
        kind = "table" if (w.lower().startswith("t") or w == "表") else "figure"
        out.append({"kind": kind, "number": int(m.group(2)), "raw": m.group(0)})
    return out


def verify_plan(plan: dict, model) -> dict:
    paper_numbers = model.all_numbers_norm()
    paper_measurements = model.all_measurements()
    fig_labels = model.figure_labels()
    tab_labels = model.table_labels()

    slides = []
    hard_count = 0
    soft_count = 0

    for i, sl in enumerate(plan.get("slides") or []):
        page = i + 1
        kind = sl.get("kind", "content")
        violations = []
        elements = []
        texts = [sl.get("claim") or ""] + [b.get("text", "") for b in (sl.get("bullets") or [])]

        for bi, t in enumerate(texts):
            if not t:
                continue
            # number membership
            for n in extract_numbers(t):
                if n["norm"] not in paper_numbers:
                    violations.append({
                        "type": "number_not_in_paper", "severity": "hard",
                        "number": n["raw"], "text": t[:120],
                    })
                    hard_count += 1
            # measurement pair membership (curated units only)
            for mm in extract_measurements(t):
                pid = (mm["norm"], mm["unit"])
                if pid not in paper_measurements:
                    violations.append({
                        "type": "measurement_rewritten", "severity": "hard",
                        "value": mm["display"], "text": t[:120],
                        "expected_in": "paper measurements do not contain %r %r" % (mm["norm"], mm["unit"]),
                    })
                    hard_count += 1
            # figure / table reference integrity
            for ref in _figure_table_refs(t):
                ok = (ref["kind"] == "figure" and ("Figure %d" % ref["number"]) in fig_labels) or \
                     (ref["kind"] == "table" and ("Table %d" % ref["number"]) in tab_labels)
                if not ok:
                    violations.append({
                        "type": "dangling_reference", "severity": "hard",
                        "ref": ref["raw"],
                        "text": t[:120],
                    })
                    hard_count += 1

        # per-element source resolution (for the evidence map + traceability)
        for b in (sl.get("bullets") or []):
            if not b.get("text"):
                continue
            src = b.get("source")
            if not src:
                # kinds where an unsourced bullet is expected (authors, bibliography,
                # section divider) do not count as a traceability gap.
                if kind in ("title", "references", "section", "thank_you"):
                    elements.append({"text": b["text"], "source": None, "resolved": None})
                    continue
                violations.append({
                    "type": "unsourced_bullet", "severity": "soft",
                    "text": b["text"][:120],
                })
                soft_count += 1
                elements.append({"text": b["text"], "source": None, "resolved": None})
                continue
            res = model.locate(src)
            if not res.get("ok"):
                violations.append({
                    "type": "source_unresolved", "severity": "hard",
                    "text": b["text"][:120], "reason": res.get("reason"),
                })
                hard_count += 1
                elements.append({"text": b["text"], "source": src, "resolved": None})
            else:
                elements.append({
                    "text": b["text"], "source": src,
                    "resolved": {
                        "kind": res.get("source"),
                        "label": res.get("label") or res.get("heading"),
                        "snippet": (res.get("text") or "")[:300],
                        "char_start": res.get("char_start"),
                    },
                })

        # figure slide: the figure field must also exist
        if sl.get("figure") and sl["figure"] not in fig_labels:
            violations.append({
                "type": "dangling_figure_field", "severity": "hard",
                "ref": sl["figure"],
            })
            hard_count += 1

        slides.append({
            "page": page, "kind": kind, "title": sl.get("title", ""),
            "violations": violations, "elements": elements,
        })

    return {
        "overall_pass": hard_count == 0,
        "hard_violations": hard_count,
        "soft_violations": soft_count,
        "slides": slides,
    }


def violation_summary(vreport: dict) -> str:
    kinds = {}
    for s in vreport.get("slides", []):
        for v in s.get("violations", []):
            kinds[v["type"]] = kinds.get(v["type"], 0) + 1
    return "; ".join("%s=%d" % (k, v) for k, v in sorted(kinds.items())) or "none"
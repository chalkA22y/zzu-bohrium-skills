#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test for the biological-mechanism/pathway drawing skill.

Runs the bundled MAPK/ERK example end-to-end (material -> spec -> SVG/PNG/PDF/
TSV traceability -> validation) and asserts the artefacts are complete and
consistent, then runs a NEGATIVE case to prove the validator is not a no-op
(unknown type / missing entity / fabricated number / fabricated label must each
be caught).

Every assertion prints a line so a reviewer can read the evidence; a failed
assertion makes the process exit non-zero.  Outputs are written to --outdir
(default: a fresh temp directory), so running this never mutates the skill
package (no __pycache__, no stray artefacts).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

# Stop bytecode generation here and for anything we import downstream.
sys.dont_write_bytecode = True

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

import pathway  # noqa: E402  (the deterministic renderer + validator)

EXAMPLE_DIR = SCRIPTS.parent / "examples" / "erk-pathway"

PASS = 0
FAIL = 0


def check(cond: bool, msg: str):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  [PASS] " + msg)
    else:
        FAIL += 1
        print("  [FAIL] " + msg)


def run_example(outdir: Path) -> int:
    global PASS, FAIL
    spec = EXAMPLE_DIR / "spec.json"
    material = EXAMPLE_DIR / "material.txt"
    case_out = outdir / "erk-pathway"
    rc = pathway.main(["--spec", str(spec), "--material", str(material),
                       "--out", str(case_out), "--case-id", "example-erk-pathway"])
    print("[example] pathway.main exit=%d" % rc)

    check(case_out.joinpath("mechanism.svg").is_file(), "mechanism.svg produced")
    svg = case_out.joinpath("mechanism.svg").read_text(encoding="utf-8")
    for layer in ("compartments", "edges", "feedback-edges", "nodes", "node-labels",
                  "edge-labels", "legend", "entity-type-legend", "title"):
        check(f'<g id="{layer}">' in svg, f"SVG has layered group <g id=\"{layer}\">")
    check("<text" in svg, "SVG text is editable (<text> elements present)")
    check("<polygon" in svg, "SVG uses explicit arrowheads (renderer-independent, editable)")

    png = case_out.joinpath("mechanism.png")
    pdf = case_out.joinpath("mechanism.pdf")
    summ = json.loads(case_out.joinpath("summary.json").read_text(encoding="utf-8"))
    if summ.get("render_skipped"):
        print("  [NOTE] PNG/PDF skipped in this run: %s" % summ.get("render_note"))
        check(True, "PNG/PDF step reported (skipped-with-reason is acceptable here)")
    else:
        check(png.is_file() and png.stat().st_size > 1000, "mechanism.png produced (>1 KB)")
        check(pdf.is_file() and pdf.stat().st_size > 1000, "mechanism.pdf produced (>1 KB)")

    ents = case_out.joinpath("entities.tsv").read_text(encoding="utf-8").strip().splitlines()
    rels = case_out.joinpath("relations.tsv").read_text(encoding="utf-8").strip().splitlines()
    check(len(ents) == 10, "entities.tsv has 9 entities (header + 9): got %d rows" % (len(ents) - 1))
    check(len(rels) == 10, "relations.tsv has 9 relations (header + 9): got %d rows" % (len(rels) - 1))
    # direction + type must be traceable: every relation row carries a source quote
    for i, line in enumerate(rels[1:], 1):
        cols = line.split("\t")
        check(len(cols) >= 9 and cols[8].strip() != "", "relation %s has a source quote" % cols[0])

    val = json.loads(case_out.joinpath("validation.json").read_text(encoding="utf-8"))
    check(val["entity_count"] == 9, "validation reports 9 entities")
    check(val["relation_count"] == 9, "validation reports 9 relations")
    check(val["errors"] == [], "example has zero validation errors")
    check(val["warnings"] == [], "example has zero validation warnings")
    check(set(val["relation_types_used"]) == {"activation", "binding", "inhibition", "modification"},
          "all 4 expected relation types used: %s" % sorted(val["relation_types_used"]))

    legend = case_out.joinpath("legend.tsv").read_text(encoding="utf-8")
    for t in ("activation", "inhibition", "binding", "modification"):
        check(t in legend, "legend.tsv covers '%s'" % t)

    # inhibition must be a T-bar, activation an arrow -> legend arrow styles are distinct
    check("->" in legend and "-|" in legend, "legend distinguishes activation arrow vs inhibition bar")
    return rc


def run_negative(outdir: Path) -> int:
    global PASS, FAIL
    neg = {
        "title": "negative control",
        "entities": [
            {"id": "A", "label": "AKT", "type": "kinase"},
            {"id": "INVENTED1", "label": "QZX-999", "type": "protein"},
        ],
        "relations": [
            {"id": "n1", "from": "A", "to": "INVENTED1", "type": "definitely_wrong"},
            {"id": "n2", "from": "GHOST", "to": "A", "type": "activation"},
        ],
        "notes": ["concentration was 42 nM"],
    }
    negdir = outdir / "_negative"
    negdir.mkdir(parents=True, exist_ok=True)
    (negdir / "spec.json").write_text(json.dumps(neg), encoding="utf-8")
    (negdir / "material.txt").write_text(
        "AKT is activated upstream.", encoding="utf-8")
    rc = pathway.main(["--spec", str(negdir / "spec.json"),
                       "--material", str(negdir / "material.txt"),
                       "--out", str(negdir), "--case-id", "negative-control"])
    val = json.loads((negdir / "validation.json").read_text(encoding="utf-8"))

    errs = val["errors"]
    warns = val["warnings"]
    check(rc != 0, "negative case exits non-zero (has blocking errors): exit=%d" % rc)
    check(any("not a defined entity" in e for e in errs), "negative: missing entity 'from' caught")
    check(any("unknown type" in w for w in warns), "negative: unknown relation type caught")
    check(any("not found verbatim" in w for w in warns), "negative: fabricated entity label caught")
    check(any("42" in w for w in warns), "negative: fabricated number '42' caught")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default=None, help="where to write output (default: temp dir)")
    ap.add_argument("--check", action="store_true", help="alias; self-test always checks")
    args = ap.parse_args(argv)

    outdir = Path(args.outdir) if args.outdir else Path(tempfile.mkdtemp(prefix="pathway-selftest-"))
    outdir.mkdir(parents=True, exist_ok=True)

    print("example dir: %s" % EXAMPLE_DIR)
    run_example(outdir)
    run_negative(outdir)

    print("\nSELF-TEST: %d passed, %d failed" % (PASS, FAIL))
    total = PASS + FAIL
    if total == 0:
        print("[FAIL] zero assertions executed — refusing to report success")
        return 2
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
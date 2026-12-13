"""Self-test: run the full pipeline on a synthetic in-memory case and check
the deliverables are traceable, editable, and that the anti-fabrication layer
actually flags a fabricated quote.

Rules honoured (from the sibling-agent lessons):
  * never writes into the package (uses tempdir only),
  * a "0 test cases" result is a FAILURE (empty sets must not pass),
  * all output is UTF-8,
  * the negative sample must be caught by the validator (prove it is not a no-op).
"""
import os
import sys
import tempfile

# Make this file runnable both as `python scripts/selftest.py` (direct) and as
# `python -m scripts.selftest` (from the package root): ensure the package root
# is importable, then import the `scripts` package absolutely.
_here = os.path.dirname(os.path.abspath(__file__))
_pkg_root = os.path.dirname(_here)
if _pkg_root not in sys.path:
    sys.path.insert(0, _pkg_root)

from scripts import common  # noqa: E402

common.setup_utf8_stdio()


# A small self-contained "scattered research material" (deliberately plain,
# English, and paraphrased-note flavoured so the demo is honest about input).
_MATERIAL = """\
Title: Reducing Retraining Cost via Layer Freezing

Abstract
We study how freezing early transformer layers during fine-tuning lowers
training cost while preserving accuracy on GLUE.

1 Introduction
Fine-tuning large language models is expensive. Freezing early layers is a
common strategy to cut compute.

2 Method
We freeze the first six layers of a 12-layer encoder and fine-tune the rest
on the STS-B task. All runs use a fixed random seed and batch size 32.

Figure 1 shows the accuracy vs. frozen-layer count curve.
Figure 2 shows wall-clock training time per epoch.

3 Results
The model achieves 88.4% Pearson correlation on STS-B, within 0.5% of the
fully fine-tuned baseline, while training time drops by 41%.

Table 1 lists per-layer ablation accuracy.

4 Limitations
We only evaluate on a single sentence-pair dataset, so generalisation to
generation tasks is unclear. Hyper-parameters were not tuned exhaustively.

References
[1] Devlin et al., BERT, 2019.
"""

_CASE = {
    "case_id": "demo-selftest",
    "task": "Organize this scattered material into an academic presentation "
            "with a clear narrative, page-level claims, and evidence mapping "
            "for every claim. Audience: ML graduate students. Time: 10 minutes. "
            "Slides: 6.",
    "material": [{"text": _MATERIAL}],
    "constraints": {"audience": "ML graduate students",
                    "time_minutes": 10, "slides": 6},
    "output_contract": {
        "outline": "a structured outline of the talk",
        "evidence_map": "per-page evidence mapping back to the source",
        "pptx": "an editable presentation file",
        "uncertainty": "list anything uncertain or missing",
    },
}

_AUTHORED_PLAN = {
    "meta": {
        "title": "Cheaper Fine-tuning via Layer Freezing",
        "narrative_line": "Freezing early layers cuts training cost with "
                          "negligible accuracy loss.",
        "research_question": "Does freezing early layers preserve task accuracy "
                             "while reducing training cost?",
        "generation": "authored",
    },
    "sections": [
        {
            "id": "s1", "heading": "Motivation", "purpose": "Why this matters",
            "slides": [
                {"title": "Fine-tuning is expensive",
                 "claim": "Fine-tuning large language models is expensive.",
                 "bullets": ["Freezing early layers is a common strategy to cut compute."],
                 "figure_refs": [],
                 "evidence": [{"source_id": "sec:1 Introduction", "kind": "sentence",
                               "quote": "Fine-tuning large language models is expensive. "
                                       "Freezing early layers is a common strategy to cut compute."}],
                 "speaker_notes": "Set up the cost problem.", "transition": "So we freeze."},
            ],
        },
        {
            "id": "s2", "heading": "Method", "purpose": "What we did",
            "slides": [
                {"title": "Freeze first six layers",
                 "claim": "We freeze the first six layers of a 12-layer encoder.",
                 "bullets": ["batch size 32", "fixed random seed"],
                 "figure_refs": ["fig:1", "fig:2"],
                 "evidence": [{"source_id": "fig:1", "kind": "figure",
                               "quote": "Figure 1 shows the accuracy vs. frozen-layer count curve."},
                              {"source_id": "fig:2", "kind": "figure",
                               "quote": "Figure 2 shows wall-clock training time per epoch."}],
                 "speaker_notes": "Describe setup and the two figures.",
                 "transition": "Here is what happened."},
            ],
        },
        {
            "id": "s3", "heading": "Results", "purpose": "Outcomes",
            "slides": [
                {"title": "88.4% correlation, 41% cheaper",
                 "claim": "Accuracy is preserved while training time drops.",
                 "bullets": ["88.4% Pearson correlation on STS-B",
                             "within 0.5% of the fully fine-tuned baseline",
                             "training time drops by 41%"],
                 "figure_refs": ["tab:1"],
                 "evidence": [{"source_id": "sec:3 Results", "kind": "sentence",
                               "quote": "The model achieves 88.4% Pearson correlation on STS-B, "
                                       "within 0.5% of the fully fine-tuned baseline, while "
                                       "training time drops by 41%."}],
                 "speaker_notes": "Present the headline numbers.",
                 "transition": "But with caveats."},
            ],
        },
        {
            "id": "s4", "heading": "Limitations", "purpose": "Honest caveats",
            "slides": [
                {"title": "Single dataset, no exhaustive tuning",
                 "claim": "Generalisation is unproven.",
                 "bullets": ["only one sentence-pair dataset",
                             "hyper-parameters not tuned exhaustively"],
                 "figure_refs": [],
                 "evidence": [{"source_id": "sec:4 Limitations", "kind": "sentence",
                               "quote": "We only evaluate on a single sentence-pair dataset, so "
                                       "generalisation to generation tasks is unclear."}],
                 "speaker_notes": "Close with honest limitations.",
                 "transition": ""},
            ],
        },
    ],
    "uncertainty": [],
    "change_records": [],
}


def _run_pipeline(case_path, plan_path, work, out):
    from scripts import pipeline
    return pipeline.run(case_path=case_path, plan_path=plan_path,
                        work_dir=work, out_dir=out)


def main():
    results = []
    failures = []

    def check(name, cond, detail=""):
        results.append((name, bool(cond)))
        if not cond:
            failures.append("%s: %s" % (name, detail))

    tmp = tempfile.mkdtemp(prefix="ppt-selftest-")
    work = os.path.join(tmp, "work")
    out = os.path.join(tmp, "out")
    case_path = os.path.join(tmp, "case.json")
    plan_path = os.path.join(tmp, "plan.json")
    common.dump_json(_CASE, case_path)
    common.dump_json(_AUTHORED_PLAN, plan_path)

    # ---- run full pipeline ----
    r = _run_pipeline(case_path, plan_path, work, out)

    check("case_id_present", r.get("case_id") == "demo-selftest", r.get("case_id"))
    check("status_field_present", "status" in r, str(r.get("status")))
    pptx_path = r.get("pptx", {}).get("path", "")
    check("pptx_exists", os.path.isfile(pptx_path), pptx_path)

    # ---- pptx really opens as editable (not empty / image-only) ----
    import pptx as pptx_mod
    prs = pptx_mod.Presentation(pptx_path)
    n_slides = len(prs.slides._sldIdLst)
    check("pptx_slide_count>0", n_slides > 0, "slides=%d" % n_slides)
    text_seen = 0
    for s in prs.slides:
        for shape in s.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                text_seen += 1
                break
    check("pptx_has_text", text_seen > 0, "slides_with_text=%d" % text_seen)

    # ---- evidence map populated and traceable ----
    em = common.load_json(os.path.join(out, "evidence_map.json"))
    pages = em["pages"]
    check("evidence_map_pages>0", len(pages) > 0, "pages=%d" % len(pages))
    s = em["summary"]
    check("evidence_items>0", s["evidence_items"] > 0, str(s))
    check("all_evidence_verified", s["unverified"] == 0,
          "verified=%d fuzzy=%d unverified=%d" % (s["verified"], s["fuzzy"], s["unverified"]))

    # ---- result.json contract fields lifted ----
    check("contract_outline_lifted", isinstance(r.get("outline"), list) and len(r["outline"]) > 0,
          str(type(r.get("outline"))))
    check("contract_evidence_lifted", isinstance(r.get("evidence_map"), dict),
          "evidence_map type")
    check("uncertainty_field", "uncertainty" in r)

    # ---- previews produced ----
    prev = r.get("previews", {}).get("files", [])
    check("previews>0", isinstance(prev, list) and len(prev) > 0,
          "previews=%s" % len(prev) if isinstance(prev, list) else "previews not list")

    # ---- NEGATIVE SAMPLE: fabricated quote must be caught ----
    bad_plan = common.load_json(plan_path)
    bad_plan["sections"][0]["slides"][0]["evidence"].append({
        "source_id": "sec:1", "kind": "sentence",
        "quote": "We achieved 99.9% accuracy on a fictional 1000-way benchmark."})
    bad_plan_path = os.path.join(tmp, "bad-plan.json")
    common.dump_json(bad_plan, bad_plan_path)
    bad_r = _run_pipeline(case_path, bad_plan_path, work, os.path.join(tmp, "bad-out"))
    bad_stats = bad_r.get("statistics", {})
    check("negative_flagged_unverified", bad_stats.get("unverified", 0) >= 1,
          "unverified=%s" % bad_stats.get("unverified"))
    check("negative_status_partial", bad_r.get("status") == "partial",
          "status=%s" % bad_r.get("status"))

    # ---- report ----
    total = len(results)
    passed = sum(1 for _, ok in results if ok)
    print("=" * 60)
    print("SELF-TEST  %d/%d passed" % (passed, total))
    for name, ok in results:
        print("  [%s] %s" % ("PASS" if ok else "FAIL", name))
    if failures:
        print("FAILURES:")
        for f in failures:
            print("  - " + f)
    print("=" * 60)
    # empty-set guard
    if total == 0:
        print("FATAL: self-test ran zero assertions (empty test set)")
        return 1
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
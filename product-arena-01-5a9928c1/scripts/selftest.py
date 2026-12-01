#!/usr/bin/env python3
"""Deterministic self-test for the literature-translation pipeline.

Run:  python3 scripts/selftest.py   (exit 0 = all pass)

Covers the four题目 requirements plus graceful degradation:

* 段落全  - cross-page continuation merges into one segment with the first page
* 术语稳  - glossary lock reports a measured consistency rate and lists violations
* 关系准  - numbers / citations survive; dropped tokens and dropped negation flagged
* 可核验  - every segment carries an evidence span; manual_review names the rest
* 可靠体验 - missing / scanned / empty inputs return ``unable`` instead of crashing
"""

from __future__ import annotations

import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import pdftext          # noqa: E402
import segment as seg   # noqa: E402
import glossary as glo  # noqa: E402
import protect as prot  # noqa: E402
import verify as ver    # noqa: E402
import pipeline         # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    return bool(cond)


def test_crosspage():
    pages = [
        {"page": 1, "text": "Introduction\nWe measured the effect of the",
         "file": "x.pdf"},
        {"page": 2, "text": "inhibitor on glucose uptake across groups.",
         "file": "x.pdf"},
    ]
    segs = seg.segment_pages(pages)
    body = [s for s in segs if s["kind"] == "paragraph"]
    check("crosspage.merges_one_paragraph", len(body) == 1,
          "paragraphs=%d" % len(body))
    if body:
        check("crosspage.page_is_first", body[0]["page"] == 1,
              "page=%s" % body[0]["page"])
        check("crosspage.text_complete",
              "inhibitor" in body[0]["text"] and "We measured" in body[0]["text"])
    heads = [s for s in segs if s["kind"] == "heading"]
    check("crosspage.heading_detected", any(h["text"] == "Introduction" for h in heads))


def test_segment_kinds():
    pages = [{"page": 1, "text":
              "A Study of Things\n\nAbstract\n\nBody sentence one.\n\n"
              "Table 1. Results by group.\nGroup  n  Value\nControl  6  3.1\n"
              "Inhibitor  6  1.9\n"
              "Uptake = Vmax [S] / (Km + [S])    (1)\n\n"
              "Figure 1. A diagram.\n\nReferences\n\n[1] Author A. Journal. 2020.",
              "file": None}]
    segs = seg.segment_pages(pages)
    check("seg.title", segs[0]["kind"] == "title", segs[0]["kind"])
    check("seg.caption", any(s["kind"] == "caption" for s in segs))
    check("seg.table_header", any(s["kind"] == "table_header" for s in segs))
    check("seg.table_row", any(s["kind"] == "table_row" for s in segs))
    check("seg.equation", any(s["kind"] == "equation" for s in segs))
    check("seg.reference", any(s["kind"] == "reference" for s in segs))
    check("seg.ids_stable",
          [s["id"] for s in segs] == ["P%04d" % (i + 1) for i in range(len(segs))])
    latex = [{"page": 1, "text":
              "Intro\n\n\\begin{equation}\nE = mc^2 \\tag{3}\n\\end{equation}\n\nDone.",
              "file": None}]
    lsegs = seg.segment_pages(latex)
    eqs = [s for s in lsegs if s["kind"] == "equation"]
    check("seg.math_env_single",
          len(eqs) == 1 and "mc^2" in eqs[0]["text"]
          and "\\end{equation}" in eqs[0]["text"],
          str([s["kind"] for s in lsegs]))


def test_protect_roundtrip():
    text = "At 25 mM for 2.5 h, uptake rose 3-fold [1] (Smith et al., 2019), p < 0.05."
    masked, mapping, _ = prot.protect(text)
    restored = prot.restore(masked, mapping)
    check("protect.roundtrip", restored == text, repr(restored))
    check("protect.numbers_kept", "2.5" in mapping.values() or "2.5" in restored)
    check("protect.citation_kept", "[1]" in mapping.values())
    good = prot.verify_sentinels(masked, masked)  # identical -> all kept
    check("protect.verify_all_kept", good["preservation_rate"] == 1.0)
    dropped = prot.verify_sentinels(masked, masked.replace("\u27e6T0001\u27e7", ""))
    check("protect.verify_detects_drop", dropped["missing"] == ["T0001"],
          str(dropped["missing"]))
    eq = "Uptake = Vmax [S] / (Km + [S])    (1)"
    meq, meqmap, _ = prot.protect(eq)
    check("protect.eqnum_kept", "(1)" in meqmap.values(), str(meqmap))
    check("protect.eqnum_roundtrip", prot.restore(meq, meqmap) == eq)
    tex = r"as shown \cite{Smith2020} in \tag{3} and \ref{fig:1}"
    mt, mtmap, _ = prot.protect(tex)
    check("protect.cite_kept", any("cite" in v for v in mtmap.values()))
    check("protect.tag_kept", any("tag" in v for v in mtmap.values()))
    check("protect.ref_kept", any("ref" in v for v in mtmap.values()))
    check("protect.latex_roundtrip", prot.restore(mt, mtmap) == tex)


def test_batches_and_traceability():
    with tempfile.TemporaryDirectory() as td:
        case = os.path.join(td, "case.json")
        with open(case, "w", encoding="utf-8") as fh:
            json.dump({"case_id": "b",
                       "text": ("The protein was overexpressed at 10 mM [1].\n\n"
                                "Results\n\nNo change was observed."),
                       "glossary": {"protein": "蛋白质",
                                    "overexpressed": "过表达"}}, fh)
        bd = os.path.join(td, "batches")
        res, _ = pipeline.run(case, os.path.join(td, "scaffold.json"),
                              batches_dir=bd, batch_chars=40, max_batches=4)
        idx = json.load(open(os.path.join(bd, "batches_index.json"),
                             encoding="utf-8"))
        check("batch.index_written", idx["batches"] >= 1, str(idx["batches"]))
        check("batch.prompts_written",
              all(os.path.exists(os.path.join(bd, it["prompt"]))
                  for it in idx["items"]))
        by_id = {p["id"]: p["source_masked"] for p in res["paragraphs"]}
        for it in idx["items"]:
            with open(os.path.join(bd, it["answer"]), "w", encoding="utf-8") as fh:
                json.dump({pid: by_id[pid] for pid in it["segments"]}, fh)
        res2, _ = pipeline.run(case, os.path.join(td, "final.json"),
                               translations_dir=bd)
        check("batch.assembled_success", res2["status"] == "success",
              res2["status"])
        check("batch.tokens_kept",
              res2["verification"]["tokens"]["preservation_rate"] == 1.0)
        check("traceability.sentence_spans",
              all(len(p["evidence"]["sentence_spans"]) >= 1
                  for p in res2["paragraphs"]))
        check("traceability.basis",
              all(p["evidence"]["translation_basis"]
                  for p in res2["paragraphs"]))
        check("traceability.coverage",
              res2["traceability"]["coverage_rate"] == 1.0,
              str(res2["traceability"]))
        check("efficiency.block",
              res2["efficiency"]["deterministic_model_requests"] == 0
              and res2["efficiency"]["protected_tokens"] >= 1,
              str(res2["efficiency"]))
        # request-budget guarantee even when many segments exceed the base cap
        big = [{"text": "x" * 3000} for _ in range(200)]
        b, cap = pipeline._make_batches(big, 3000, 48)
        check("batch.budget_respected", len(b) <= 48, str(len(b)))
        check("batch.cap_widened", cap > 3000, str(cap))


def test_glossary():
    pages = [{"page": 1, "text":
              "The protein was overexpressed. The protein increased.",
              "file": None}]
    segs = seg.segment_pages(pages)
    g = {"protein": "蛋白质"}
    locked = glo.lock_terms(g, segs)
    check("glossary.locked_occurrences", locked["protein"]["occurrences"] == 2,
          str(locked["protein"]["occurrences"]))
    good = glo.consistency_report(g, segs,
                                  {s["id"]: "蛋白质在这里过表达。蛋白质增加。" for s in segs})
    check("glossary.consistent_rate", good["consistency_rate"] == 1.0)
    bad = glo.consistency_report(g, segs, {s["id"]: "该蛋白过表达。" for s in segs})
    check("glossary.detects_inconsistency", bad["consistency_rate"] == 0.0
          and "protein" in bad["violations"], json.dumps(bad["violations"]))


def test_verify_relations_and_numbers():
    src = [{"id": "P0001", "page": 1, "kind": "paragraph",
            "text": "We did not see a change at 5 mg/mL [2].", "char_start": 0,
            "char_end": 40}]
    masked, mapping, _ = prot.protect(src[0]["text"])
    good_masked = {"P0001": masked}
    good_restored = {"P0001": prot.restore(masked, mapping)}
    rep = ver.verify(src, good_masked, good_restored, None, {"P0001": masked})
    check("verify.good_overall", rep["overall_pass_rate"] == 1.0,
          str(rep["overall_pass_rate"]))
    # drop negation + number
    bad_masked = {"P0001": masked}
    bad_restored = {"P0001": "我们观察到变化。"}
    rep2 = ver.verify(src, bad_masked, bad_restored, None, {"P0001": masked})
    check("verify.detects_negation", any(v["type"] == "negation_dropped"
                                         for v in rep2["relations"]["violations"]))
    check("verify.detects_number_loss", bool(rep2["numbers"]["missing"]))
    check("verify.number_missing_per_paragraph",
          "P0001" in rep2["numbers"]["per_paragraph_missing"],
          str(rep2["numbers"]["per_paragraph_missing"]))
    check("verify.number_review_has_id",
          any(m.get("reason") == "number_missing" and m.get("id") == "P0001"
              for m in rep2["manual_review"]))
    check("verify.citation_missing_per_paragraph",
          "P0001" in rep2["citations"]["per_paragraph_missing"],
          str(rep2["citations"]["per_paragraph_missing"]))
    check("verify.citation_review_has_id",
          any(m.get("reason") == "citation_missing" and m.get("id") == "P0001"
              for m in rep2["manual_review"]))
    # causal + concessive relations, and the "不同" false-negation guard
    src2 = [{"id": "P0001", "page": 1, "kind": "paragraph",
             "text": ("Because the dose was high, uptake increased; however, "
                      "toxicity was not observed."),
             "char_start": 0, "char_end": 80}]
    good = {"P0001": "由于剂量高，摄取增加；然而，未观察到毒性。"}
    rgood = ver.verify(src2, good, good, None, None)
    check("verify.causal_ok", rgood["relations"]["causal_dropped"] == 0)
    check("verify.concession_ok", rgood["relations"]["concession_dropped"] == 0)
    bad = {"P0001": "不同剂量下摄取增加，毒性低。"}
    rbad = ver.verify(src2, bad, bad, None, None)
    check("verify.detects_causal", rbad["relations"]["causal_dropped"] == 1,
          str(rbad["relations"]))
    check("verify.detects_concession",
          rbad["relations"]["concession_dropped"] == 1,
          str(rbad["relations"]))
    check("verify.detects_negation_not_budong",
          any(v["type"] == "negation_dropped"
              for v in rbad["relations"]["violations"]),
          str(rbad["relations"]))
    # a number moved to another paragraph keeps the document multiset but must
    # still fail the per-paragraph check
    src3 = [{"id": "P0001", "page": 1, "kind": "paragraph",
             "text": "Value was 10 mg.", "char_start": 0, "char_end": 17},
            {"id": "P0002", "page": 1, "kind": "paragraph",
             "text": "Value was 20 mg.", "char_start": 18, "char_end": 35}]
    moved = {"P0001": "值为 20 mg。", "P0002": "值为 10 mg。"}
    rmoved = ver.verify(src3, moved, moved, None, None)
    check("verify.per_paragraph_catches_move",
          rmoved["numbers"]["preservation_rate"] < 1.0
          and set(rmoved["numbers"]["per_paragraph_missing"]) == {"P0001", "P0002"},
          str(rmoved["numbers"]))
    stray = ver.verify(src3, {"P0001": "值 10 mg。", "P9999": "多出来的段落"},
                       {"P0001": "值 10 mg。", "P9999": "多出来的段落"},
                       None, None)
    check("verify.stray_id_review",
          any(m.get("reason") == "stray_id" and m.get("id") == "P9999"
              for m in stray["manual_review"]),
          str(stray["manual_review"]))


def test_repeat_run_idempotent():
    with tempfile.TemporaryDirectory() as td:
        case = os.path.join(td, "r.json")
        with open(case, "w", encoding="utf-8") as fh:
            json.dump({"case_id": "r",
                       "text": ("Alpha was 10 mg [1].\n\nResults\n\n"
                                "Beta was 20 mg [2].")}, fh)
        res0, _ = pipeline.run(case, os.path.join(td, "s.json"))
        tr = os.path.join(td, "t.json")
        with open(tr, "w", encoding="utf-8") as fh:
            json.dump({p["id"]: p["source_masked"] for p in res0["paragraphs"]}, fh)
        r1, _ = pipeline.run(case, os.path.join(td, "o1.json"),
                             translations_path=tr)
        r2, _ = pipeline.run(case, os.path.join(td, "o2.json"),
                             translations_path=tr)
        for r in (r1, r2):
            r["run"].pop("started_at", None)
        check("repeat.idempotent", r1 == r2)
        check("repeat.status", r1["status"] == "success", r1["status"])


def test_translation_loading_and_flags():
    with tempfile.TemporaryDirectory() as td:
        todo = os.path.join(td, "batch_01.json")
        with open(todo, "w", encoding="utf-8") as fh:
            json.dump({"P0001": None, "P0002": "译文"}, fh)
        tr = pipeline._load_translations(todo)
        check("translations.null_is_empty",
              tr.get("P0001") == "" and tr.get("P0002") == "译文", str(tr))
        d2 = os.path.join(td, "answers")
        os.makedirs(d2)
        with open(os.path.join(d2, "batch_09.json"), "w", encoding="utf-8") as fh:
            json.dump({"P0001": "甲"}, fh)
        with open(os.path.join(d2, "translations.json"), "w", encoding="utf-8") as fh:
            json.dump({"P0002": "乙"}, fh)
        with open(os.path.join(d2, "batch_10.todo.json"), "w", encoding="utf-8") as fh:
            json.dump({"P0003": None}, fh)
        with open(os.path.join(d2, "batches_index.json"), "w", encoding="utf-8") as fh:
            json.dump({"case_id": "x"}, fh)
        merged = pipeline._load_translations_dir(d2)
        check("translations.dir_variants",
              merged.get("P0001") == "甲" and merged.get("P0002") == "乙", str(merged))
        check("translations.template_ignored", "P0003" not in merged, str(merged))
    with tempfile.TemporaryDirectory() as td:
        case = os.path.join(td, "c.json")
        with open(case, "w", encoding="utf-8") as fh:
            json.dump({"case_id": "u", "text": "Alpha beta. Gamma delta."}, fh)
        trans = os.path.join(td, "t.json")
        with open(trans, "w", encoding="utf-8") as fh:
            json.dump({"P0001": "[UNTRANSLATED] cannot translate"}, fh)
        res, _ = pipeline.run(case, os.path.join(td, "o.json"),
                              translations_path=trans)
        p0 = res["paragraphs"][0]
        check("untranslated.flag", p0["untranslated"] is True)
        check("untranslated.review",
              any(m.get("reason") == "untranslated_marked"
                  for m in res["verification"]["manual_review"]))
    with tempfile.TemporaryDirectory() as td:
        case = os.path.join(td, "g.json")
        with open(case, "w", encoding="utf-8") as fh:
            json.dump({"case_id": "g", "text": "The protein was measured.",
                       "glossary": [{"source": "protein", "target": "蛋白质"}]}, fh)
        res, _ = pipeline.run(case, os.path.join(td, "o.json"))
        check("glossary.inline_list", "protein" in res["glossary"]["locked"],
              str(res["glossary"]["locked"]))


def test_qa_retrieval():
    with tempfile.TemporaryDirectory() as td:
        case = os.path.join(td, "q.json")
        with open(case, "w", encoding="utf-8") as fh:
            json.dump({"case_id": "q",
                       "text": ("Glucose uptake increased in cultured cells. "
                                "The inhibitor reduced transport.\n\n"
                                "Results\n\nThe protein was overexpressed."),
                       "questions": ["What happened to glucose uptake?",
                                     "Which molecule was overexpressed?"]}, fh)
        res, _ = pipeline.run(case, os.path.join(td, "o.json"))
        check("qa.questions_parsed", len(res["questions"]) == 2,
              str(len(res["questions"])))
        q1 = res["questions"][0]
        check("qa.evidence_retrieved", bool(q1["evidence"]["paragraphs"]),
              str(q1["evidence"]))
        check("qa.evidence_pages", bool(q1["evidence"]["pages"]))
        check("qa.unanswered_flagged",
              q1["answered"] is False and any("without an answer" in u
                                              for u in res["uncertainty"]))
        ans = os.path.join(td, "answers.json")
        with open(ans, "w", encoding="utf-8") as fh:
            json.dump({"Q001": "葡萄糖摄取增加。", "Q002": "蛋白质被过表达。"}, fh)
        res2, _ = pipeline.run(case, os.path.join(td, "o2.json"),
                               answers_path=ans)
        check("qa.answer_attached",
              res2["questions"][0]["answered"] is True
              and res2["questions"][0]["answer"] == "葡萄糖摄取增加。",
              str(res2["questions"][0]))
        ans_list = os.path.join(td, "ans_list.json")
        with open(ans_list, "w", encoding="utf-8") as fh:
            json.dump({"answers": [{"id": "Q001", "answer": "甲"},
                                   {"id": "Q002", "answer": "乙"}]}, fh)
        res_ans, _ = pipeline.run(case, os.path.join(td, "o_ans.json"),
                                  answers_path=ans_list)
        check("qa.answers_list_format",
              res_ans["questions"][0]["answer"] == "甲",
              str(res_ans["questions"][0]))
        one = os.path.join(td, "one.json")
        with open(one, "w", encoding="utf-8") as fh:
            json.dump({"case_id": "one", "text": "Alpha beta.",
                       "questions": "What is alpha?"}, fh)
        res3, _ = pipeline.run(one, os.path.join(td, "o3.json"))
        check("qa.single_string_question", len(res3["questions"]) == 1,
              str(len(res3["questions"])))


def test_long_document():
    pages = []
    for pg in range(1, 41):
        text = "Section %d\n\n" % pg + "\n".join(
            "Paragraph %d.%d discusses topic %d in detail." % (pg, i, pg)
            for i in range(5))
        pages.append({"page": pg, "text": text})
    segs = seg.segment_pages(pages)
    ids = [s["id"] for s in segs]
    check("longdoc.ids_unique", len(ids) == len(set(ids)), str(len(ids)))
    check("longdoc.ids_sequential",
          ids == ["P%04d" % (i + 1) for i in range(len(ids))], str(len(ids)))
    check("longdoc.pages", len({s["page"] for s in segs}) == 40,
          str(len({s["page"] for s in segs})))
    trans = {s["id"]: "译" + s["text"][:5] for s in segs}
    rep = ver.verify(segs, trans, trans, None, None)
    check("longdoc.completeness",
          rep["completeness"]["completeness_rate"] == 1.0)
    batches, _ = pipeline._make_batches(segs, 3000, 48)
    check("longdoc.batches_within_budget", len(batches) <= 48, str(len(batches)))


def test_term_across_kinds():
    pages = [{"page": 1, "text":
              ("Glucose Uptake in Cells\n\nAbstract\n\n"
               "Glucose uptake rose 2-fold.\n\n"
               "Figure 1. Glucose uptake over time.\n\n"
               "Conclusion\n\nGlucose uptake stayed high."), "file": None}]
    segs = seg.segment_pages(pages)
    g = {"glucose uptake": "葡萄糖摄取"}
    locked = glo.lock_terms(g, segs)
    kinds = set(locked["glucose uptake"]["kinds"])
    check("term.kinds_title_caption_body",
          {"title", "caption", "paragraph"} <= kinds, str(kinds))
    cap = [s for s in segs if s["kind"] == "caption"][0]
    tr = {s["id"]: "葡萄糖摄取" for s in segs}
    good = glo.consistency_report(g, segs, tr)
    check("term.caption_consistent", good["consistency_rate"] == 1.0)
    bad = dict(tr)
    bad[cap["id"]] = "摄取随时间变化"
    rep = glo.consistency_report(g, segs, bad)
    check("term.caption_violation",
          cap["id"] in rep["violations"].get("glucose uptake", {}).get("violations", []),
          str(rep["violations"]))


def test_language_pair():
    check("lang.explicit_pair",
          pipeline._language_pair({"language_pair": "en->zh"}) == "en->zh")
    check("lang.source_target",
          pipeline._language_pair({"source_language": "en",
                                   "target_language": "zh"}) == "en->zh")
    check("lang.dict",
          pipeline._language_pair({"language": {"source": "en",
                                                "target": "ja"}}) == "en->ja")
    check("lang.default", pipeline._language_pair({}) == "auto->zh")


def test_phase4_contract():
    with tempfile.TemporaryDirectory() as td:
        case = os.path.join(ROOT, "examples", "case.json")
        tr = os.path.join(ROOT, "examples", "translations.json")
        r, _ = pipeline.run(case, os.path.join(td, "ok.json"),
                            translations_path=tr)
        check("phase4.example_complete",
              r["case_status"] == "complete" and r["status"] == "success",
              "%s/%s" % (r["parse"]["status"], r["case_status"]))
        ae = r["answer_evidence"]
        check("phase4.answer_evidence",
              ae["checked"] == ae["verified"]
              and ae["numbers_checked"] == ae["numbers_verified"]
              and ae["table_checked"] == ae["table_verified"],
              str({k: ae[k] for k in ("checked", "verified", "numbers_checked",
                                      "numbers_verified")}))
        check("phase4.checks_all_pass",
              len(r["verification"]["checks"]) >= 5
              and all(c["status"] == "pass" for c in r["verification"]["checks"]),
              str(len(r["verification"]["checks"])))
        check("phase4.structure_pages",
              all(e.get("page") for e in r["document_structure"]["sections"]))
        r2, _ = pipeline.run(case, os.path.join(td, "scaffold.json"))
        check("phase4.skeleton_incomplete",
              r2["parse"]["status"] == "ok" and r2["case_status"] == "incomplete",
              "%s/%s" % (r2["parse"]["status"], r2["case_status"]))


def test_edge_cases():
    with tempfile.TemporaryDirectory() as td:
        miss = os.path.join(td, "missing.json")
        with open(miss, "w", encoding="utf-8") as fh:
            json.dump({"case_id": "m", "material": "nope.pdf"}, fh)
        res, _ = pipeline.run(miss, os.path.join(td, "out.json"))
        check("edge.missing_file_unable", res["status"] == "unable", res["status"])
        check("edge.missing_file_reason",
              any("not found" in u for u in res["uncertainty"]))

        empty = os.path.join(td, "empty.json")
        with open(empty, "w", encoding="utf-8") as fh:
            json.dump({"case_id": "e", "text": "  "}, fh)
        res2, _ = pipeline.run(empty, os.path.join(td, "out2.json"))
        check("edge.empty_unable", res2["status"] == "unable", res2["status"])

        good = os.path.join(td, "good.json")
        with open(good, "w", encoding="utf-8") as fh:
            json.dump({"case_id": "g", "text": "Hello world. Second sentence."}, fh)
        res3, out3 = pipeline.run(good, os.path.join(td, "out3.json"))
        check("edge.scaffold_needs_translation",
              res3["status"] == "needs_translation", res3["status"])
        check("edge.result_json_written", os.path.exists(out3))
        check("edge.output_contract_fields",
              all(k in res3 for k in ("case_id", "status", "paragraphs",
                                      "verification", "uncertainty")))

        bad = os.path.join(td, "bad.json")
        with open(bad, "w", encoding="utf-8") as fh:
            fh.write("{ this is not json ")
        res4, out4 = pipeline.run(bad, os.path.join(td, "out4.json"))
        check("edge.malformed_case_unable", res4["status"] == "unable",
              res4["status"])
        check("edge.malformed_case_reason",
              any("could not be parsed" in u for u in res4["uncertainty"]),
              str(res4["uncertainty"]))
        check("edge.malformed_writes_result", os.path.exists(out4))

        notdict = os.path.join(td, "list.json")
        with open(notdict, "w", encoding="utf-8") as fh:
            json.dump([1, 2, 3], fh)
        res5, _ = pipeline.run(notdict, os.path.join(td, "out5.json"))
        check("edge.nonobject_case_unable", res5["status"] == "unable",
              res5["status"])

        import subprocess
        cli_out = os.path.join(td, "cli_out.json")
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "src", "reproduce.py"),
             "--case", bad, "--out", cli_out],
            capture_output=True, text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        check("edge.cli_exit_zero", proc.returncode == 0, str(proc.returncode))
        check("edge.cli_writes_result", os.path.exists(cli_out))


def main():
    for fn in (test_crosspage, test_segment_kinds, test_protect_roundtrip,
               test_glossary, test_verify_relations_and_numbers,
               test_batches_and_traceability, test_translation_loading_and_flags,
               test_qa_retrieval, test_long_document, test_repeat_run_idempotent,
               test_term_across_kinds, test_language_pair, test_phase4_contract, test_edge_cases):
        try:
            fn()
        except Exception as exc:  # a crash is itself a failure
            check("%s.no_exception" % fn.__name__, False, repr(exc))

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    total = len(RESULTS)
    for name, ok, detail in RESULTS:
        print("%s  %s%s" % ("PASS" if ok else "FAIL", name,
                            ("  -> " + detail) if detail and not ok else ""))
    print("\n%d/%d checks passed" % (passed, total))
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())

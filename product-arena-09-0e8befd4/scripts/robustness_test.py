#!/usr/bin/env python3
"""Reliability tests beyond the abnormal-input selftest.

Covers the conditions named in the rubric that the basic selftest does not:
different formats and lengths, repeated runs, figure/table-only support,
conflicting assertion/evidence polarity, cross-figure evidence, and missing
metadata fields.  Every case asserts exit code 0 (no stack trace) and an honest
status.  Run with `--out evidence/robustness_report.json` to record raw results.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ENTRY = ROOT / "src" / "reproduce.py"

MARKDOWN = """# A Study of Treatment Effects

## Abstract

Treatment A reduced tumour volume by 42 percent in mice. Treatment B did not change body weight in rats.

## Introduction

Prior work has shown that Treatment A is associated with improved survival. However, the mechanism remains unclear.

## Results

Treatment A increased survival time in mice. Treatment Z did not increase tumour volume in mice. The effect was measured at 24 h after dosing.

Figure 1. Treatment A reduced tumour volume in all tested animals.

Table 1. Summary of measured survival times for each group.

## Conclusion

Treatment A improves survival in mice and is associated with reduced tumour volume.
"""

LONG_SECTIONS = ("Abstract", "Introduction", "Methods", "Results", "Discussion", "Conclusion")


def _long_text(n=120):
    out = ["# Long Synthetic Paper", ""]
    for si, sec in enumerate(LONG_SECTIONS):
        out.append(f"## {sec}")
        out.append("")
        for i in range(n // len(LONG_SECTIONS)):
            out.append(
                f"Marker {sec[:3]}{i} increased the measured response by {i + 1} percent "
                f"in sample {i} after 24 h of treatment. "
                f"Marker {sec[:3]}{i} is associated with a higher recovery score in mice."
            )
        out.append("")
    return "\n".join(out)


def run(input_dir: Path, out: Path, extra=None):
    cmd = [sys.executable, str(ENTRY), "--input-dir", str(input_dir),
           "--out", str(out), "--workdir", str(out.parent / "work")]
    if extra:
        cmd += extra
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    data = json.loads(out.read_text()) if out.exists() else {}
    return p.returncode, data, p.stdout, p.stderr


def _write_case(d: Path, case: dict, task: str, material_name: str, material: str):
    d.mkdir(parents=True, exist_ok=True)
    (d / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    (d / "task.md").write_text(task, encoding="utf-8")
    (d / material_name).write_text(material, encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    tmp = Path(tempfile.mkdtemp(prefix="nanopub_robust_"))
    report = {"tmp": str(tmp), "cases": []}

    # 1. repeated runs on the bundled example must be identical
    ex = ROOT / "examples"
    rc1, d1, _, _ = run(ex, tmp / "repeat1.json")
    rc2, d2, _, _ = run(ex, tmp / "repeat2.json")
    ids1 = [a["id"] for a in d1.get("assertions", [])]
    ids2 = [a["id"] for a in d2.get("assertions", [])]
    q1 = [a["evidence"]["quote"] for a in d1.get("assertions", [])]
    q2 = [a["evidence"]["quote"] for a in d2.get("assertions", [])]
    report["cases"].append({
        "case": "repeated_run_identical", "exit": [rc1, rc2],
        "text_hash_equal": d1.get("document", {}).get("text_sha256")
        == d2.get("document", {}).get("text_sha256"),
        "assertion_ids_equal": ids1 == ids2, "quotes_equal": q1 == q2,
        "assertions": len(ids1),
        "ok": rc1 == 0 and rc2 == 0 and ids1 == ids2 and q1 == q2,
    })

    # 2. Markdown paper with figure/table captions
    d = tmp / "md"
    _write_case(d, {"case_id": "md-figure"}, "What did Treatment A do?", "paper.md", MARKDOWN)
    rc, data, _, _ = run(d, tmp / "md.json")
    quotes = [a["evidence"]["quote"] for a in data.get("assertions", [])]
    caption_leak = [q for q in quotes
                    if q.lower().startswith(("figure", "table", "fig.", "tab."))]
    sections = data.get("document", {}).get("sections", [])
    report["cases"].append({
        "case": "markdown_with_figures", "exit": rc, "status": data.get("status"),
        "assertions": len(data.get("assertions", [])), "sections": sections,
        "caption_leaked_into_claims": caption_leak,
        "ok": rc == 0 and data.get("status") == "success"
        and data.get("assertions") and not caption_leak,
    })

    # 3. Long text (different length): must finish and produce claims
    d = tmp / "long"
    _write_case(d, {"case_id": "long-synthetic"}, "Summarise the findings.",
                "long.md", _long_text())
    rc, data, _, _ = run(d, tmp / "long.json")
    report["cases"].append({
        "case": "long_document", "exit": rc, "status": data.get("status"),
        "pages": data.get("document", {}).get("page_count"),
        "sentences": data.get("document", {}).get("sentence_count"),
        "assertions": len(data.get("assertions", [])),
        "run_seconds": data.get("run", {}).get("duration_seconds"),
        "ok": rc == 0 and data.get("status") == "success"
        and len(data.get("assertions", [])) > 20,
    })

    # 4. Missing optional metadata fields -> null + not_reported, never guessed
    d = tmp / "nometa"
    _write_case(d, {"case_id": "nometa", "material": "plain.md"},
                "What is reported?", "plain.md", MARKDOWN)
    rc, data, _, _ = run(d, tmp / "nometa.json")
    prov = data.get("provenance") or {}
    nr = prov.get("not_reported", [])
    title = prov.get("title")
    report["cases"].append({
        "case": "missing_metadata_fields", "exit": rc, "status": data.get("status"),
        "not_reported": nr,
        "title": title,
        "ok": rc == 0 and "authors" in nr and "year" in nr and "doi" in nr
        and (title is None or len(title) <= 120),
    })

    # 5. A different journal style: numbered headings + Results and Discussion
    journal = """# Journal-Style Trial Report

## 1. Introduction

The study asked whether drug Q affects blood pressure in adults. Prior trials reported mixed results.

## 2. Materials and Methods

We enrolled 120 adults and measured blood pressure at baseline and after 12 weeks of treatment.

## 3. Results and Discussion

Drug Q reduced systolic blood pressure by 8 mmHg compared with placebo. Drug Q increased the proportion of responders in the treatment group. These changes were observed at 12 weeks.

Figure 2. Drug Q reduced systolic blood pressure in the treatment group.

## 4. Conclusions

Drug Q is associated with lower systolic blood pressure in adults.
"""
    d = tmp / "journal"
    _write_case(d, {"case_id": "journal-style"}, "What did drug Q do?",
                "journal.md", journal)
    rc, data, _, _ = run(d, tmp / "journal.json")
    sections = data.get("document", {}).get("sections", [])
    quotes = [a["evidence"]["quote"] for a in data.get("assertions", [])]
    caption_leak = [q for q in quotes
                    if q.lower().startswith(("figure", "table", "fig.", "tab."))]
    report["cases"].append({
        "case": "journal_style_variants", "exit": rc, "status": data.get("status"),
        "sections": sections, "assertions": len(quotes),
        "caption_leaked_into_claims": caption_leak,
        "ok": rc == 0 and data.get("status") == "success" and len(quotes) >= 4
        and not caption_leak
        and any("results and discussion" in s for s in sections),
    })

    # 6. Unsupported format: never crash, fail honestly and say why
    d = tmp / "unsupported"
    d.mkdir(parents=True, exist_ok=True)
    (d / "case.json").write_text(json.dumps({"case_id": "unsupported",
                                             "material": "notes.docx"}))
    (d / "task.md").write_text("What is reported?", encoding="utf-8")
    (d / "notes.docx").write_bytes(b"PK\x03\x04fake docx content")
    rc, data, _, _ = run(d, tmp / "unsupported.json")
    unc = json.dumps(data.get("uncertainties", []), ensure_ascii=False).lower()
    report["cases"].append({
        "case": "unsupported_format", "exit": rc, "status": data.get("status"),
        "reason": (data.get("status_detail") or {}).get("reason"),
        "ok": rc == 0 and data.get("status") == "failed"
        and ("material" in unc or "no readable" in json.dumps(data).lower()),
    })

    # 6b. Malformed case.json must not crash; scanning still finds material.
    d = tmp / "badcase"
    d.mkdir(parents=True, exist_ok=True)
    (d / "case.json").write_text("{ this is not valid json", encoding="utf-8")
    (d / "task.md").write_text("What did Treatment A do?", encoding="utf-8")
    (d / "paper.md").write_text(MARKDOWN, encoding="utf-8")
    rc, data, _, _ = run(d, tmp / "badcase.json")
    report["cases"].append({
        "case": "malformed_case_json", "exit": rc, "status": data.get("status"),
        "has_result": bool(data.get("schema_version")),
        "ok": rc == 0 and bool(data.get("schema_version"))
        and data.get("status") in ("success", "partial", "failed"),
    })

    # 6c. Malformed claims_override.json is ignored, not fatal.
    d = tmp / "md"
    bad_ov = tmp / "bad_override.json"
    bad_ov.write_text("{ not valid override json", encoding="utf-8")
    rc, data, _, _ = run(d, tmp / "badoverride.json", ["--overrides", str(bad_ov)])
    report["cases"].append({
        "case": "malformed_override_json", "exit": rc, "status": data.get("status"),
        "override_report_present": "override_report" in data,
        "ok": rc == 0 and data.get("status") in ("success", "partial", "failed")
        and "override_report" not in data,
    })

    # 6d. Content-addressed identity: same bytes in a different filename -> same
    # source hash/version/assertion ids; changed bytes -> different text hash.
    base_md = MARKDOWN
    d = tmp / "id_a"; _write_case(d, {"case_id": "id-a", "material": "a.md"},
                                  "What did Treatment A do?", "a.md", base_md)
    _, ida, _, _ = run(d, tmp / "id_a.json")
    d = tmp / "id_b"; _write_case(d, {"case_id": "id-b", "material": "b.md"},
                                  "What did Treatment A do?", "b.md", base_md)
    _, idb, _, _ = run(d, tmp / "id_b.json")
    changed = base_md + "\n\n## Addendum\n\nTreatment C reduced blood pressure by 5 mmHg in adults.\n"
    d = tmp / "id_c"; _write_case(d, {"case_id": "id-c", "material": "c.md"},
                                  "What did Treatment A do?", "c.md", changed)
    _, idc, _, _ = run(d, tmp / "id_c.json")
    pa, pb, pc = ida.get("provenance", {}), idb.get("provenance", {}), idc.get("provenance", {})
    ia = [x["id"] for x in ida.get("assertions", [])]
    ib = [x["id"] for x in idb.get("assertions", [])]
    report["cases"].append({
        "case": "content_addressed_identity",
        "same_content_same_source_hash": pa.get("source_sha256") == pb.get("source_sha256"),
        "same_content_same_version": pa.get("version") == pb.get("version"),
        "same_content_same_text_hash": ida.get("document", {}).get("text_sha256")
        == idb.get("document", {}).get("text_sha256"),
        "same_content_same_ids": ia == ib,
        "changed_content_changes_source_hash": pa.get("source_sha256") != pc.get("source_sha256"),
        "changed_content_changes_text_hash": ida.get("document", {}).get("text_sha256")
        != idc.get("document", {}).get("text_sha256"),
        "ok": (pa.get("source_sha256") == pb.get("source_sha256") != pc.get("source_sha256")
               and pa.get("version") == pb.get("version")
               and ia == ib
               and ida.get("document", {}).get("text_sha256")
               != idc.get("document", {}).get("text_sha256")),
    })

    # 6e. Deduplication: identical triples merge (auto) and duplicate overrides
    # are skipped, not silently counted as extra assertions.
    duplicate_md = ("# Duplicate Study\n\n## Results\n\n"
                    "Treatment A reduced tumour volume by 42 percent in mice.\n\n"
                    "Treatment A reduced tumour volume by 42 percent in mice.\n\n"
                    "Treatment A reduced tumour volume by 42 percent in mice.\n")
    d = tmp / "dup"
    _write_case(d, {"case_id": "dup", "material": "dup.md"},
                "What did Treatment A do?", "dup.md", duplicate_md)
    rc, dup, _, _ = run(d, tmp / "dup.json")
    merged = [x for x in dup.get("assertions", []) if x.get("merged_from")]
    ov = tmp / "dup_override.json"
    ov.write_text(json.dumps({"mode": "replace", "claims": [
        {"claim": "Treatment A reduced tumour volume.", "quote":
         "Treatment A reduced tumour volume by 42 percent in mice.",
         "relation": "DECREASES", "subject": "Treatment A", "object": "tumour volume"},
        {"claim": "Treatment A decreased tumour volume.", "quote":
         "Treatment A reduced tumour volume by 42 percent in mice.",
         "relation": "DECREASES", "subject": "Treatment A", "object": "tumour volume"},
    ]}), encoding="utf-8")
    rc2, dup2, _, _ = run(d, tmp / "dup_override_out.json", ["--overrides", str(ov)])
    rep2 = dup2.get("override_report", {})
    report["cases"].append({
        "case": "duplicate_merge", "exit": [rc, rc2],
        "auto_assertions": len(dup.get("assertions", [])),
        "auto_merged_assertions": len(merged),
        "override_accepted": rep2.get("accepted"),
        "override_kept": rep2.get("kept"),
        "override_duplicates_skipped": rep2.get("duplicates_skipped"),
        "ok": rc == 0 and rc2 == 0 and len(merged) >= 1
        and rep2.get("accepted") == 2 and rep2.get("kept") == 1
        and rep2.get("duplicates_skipped") == 1,
    })

    # 6f. A replace request with any rejected item degrades to augment so the
    # deterministic claims are not silently discarded.
    d = tmp / "md"
    mixed = tmp / "mixed_replace.json"
    mixed.write_text(json.dumps({"mode": "replace", "claims": [
        {"claim": "Treatment A reduced tumour volume.",
         "quote": "Treatment A reduced tumour volume by 42 percent in mice.",
         "relation": "DECREASES", "subject": "Treatment A", "object": "tumour volume"},
        {"claim": "Fabricated claim.",
         "quote": "this quote is absent from the material", "relation": "CAUSES"},
    ]}), encoding="utf-8")
    rc, mixed_out, _, _ = run(d, tmp / "mixed_replace_out.json",
                             ["--overrides", str(mixed)])
    mr = mixed_out.get("override_report", {})
    report["cases"].append({
        "case": "replace_degraded_on_rejection", "exit": rc,
        "requested_mode": mr.get("requested_mode"),
        "effective_mode": mr.get("effective_mode"),
        "accepted": mr.get("accepted"), "rejected": mr.get("rejected"),
        "pipeline_assertions_replaced": mr.get("pipeline_assertions_replaced"),
        "assertions": len(mixed_out.get("assertions", [])),
        "degraded_reason": mr.get("degraded_reason"),
        "ok": rc == 0 and mr.get("requested_mode") == "replace"
        and mr.get("effective_mode") == "augment"
        and mr.get("rejected") == 1 and mr.get("accepted") == 1
        and mr.get("pipeline_assertions_replaced") == 0
        and len(mixed_out.get("assertions", [])) > 1,
    })

    # 7. Embedded long text in case.json, no material file
    d = tmp / "embedded"
    d.mkdir(parents=True, exist_ok=True)
    (d / "case.json").write_text(json.dumps({"case_id": "embedded-text",
                                             "text": MARKDOWN}, ensure_ascii=False))
    (d / "task.md").write_text("What did Treatment A do?", encoding="utf-8")
    rc, data, _, _ = run(d, tmp / "embedded.json")
    report["cases"].append({
        "case": "embedded_text_no_file", "exit": rc, "status": data.get("status"),
        "source_kind": (data.get("provenance") or {}).get("source_kind"),
        "assertions": len(data.get("assertions", [])),
        "ok": rc == 0 and data.get("status") == "success"
        and data.get("assertions")
        and (data.get("provenance") or {}).get("source_kind") == "inline_text",
    })

    # 8. Material is an unreachable URL -> honest failure, exit 0
    d = tmp / "url"
    d.mkdir(parents=True, exist_ok=True)
    (d / "case.json").write_text(json.dumps({"case_id": "url-material",
                                             "material": "https://example.invalid/paper.pdf"}))
    (d / "task.md").write_text("What is reported?", encoding="utf-8")
    rc, data, _, _ = run(d, tmp / "url.json")
    blob = json.dumps(data, ensure_ascii=False).lower()
    report["cases"].append({
        "case": "unreachable_url_material", "exit": rc, "status": data.get("status"),
        "reason": (data.get("status_detail") or {}).get("reason"),
        "ok": rc == 0 and data.get("status") == "failed"
        and ("no readable" in blob or "material" in blob),
    })

    # 9. Adversarial overrides: conflict, cross-figure, unsupported
    d = tmp / "md"
    quote_conflict = "Treatment Z did not increase tumour volume in mice."
    quote_figure = "Figure 1. Treatment A reduced tumour volume in all tested animals."
    claims = {
        "mode": "augment",
        "claims": [
            {"claim": "Treatment Z increased tumour volume in mice.",
             "quote": quote_conflict, "relation": "INCREASES",
             "subject": "Treatment Z", "object": "tumour volume"},
            {"claim": "Treatment A reduced tumour volume in all tested animals.",
             "quote": quote_figure, "relation": "DECREASES",
             "subject": "Treatment A", "object": "tumour volume"},
            {"claim": "Treatment A increased tumour volume by 42 percent in mice.",
             "quote": "Treatment A reduced tumour volume by 42 percent in mice.",
             "relation": "INCREASES", "subject": "Treatment A", "object": "tumour volume"},
            {"claim": "Aspirin increased survival time in mice.",
             "quote": "Treatment A increased survival time in mice.",
             "relation": "INCREASES", "subject": "Aspirin", "object": "survival time"},
            {"claim": "Treatment A increased body weight in mice.",
             "quote": "Treatment A increased survival time in mice.",
             "relation": "INCREASES", "subject": "Treatment A", "object": "body weight"},
            {"claim": "Unsupported fabricated claim.",
             "quote": "this sentence is absent from the paper", "relation": "CAUSES"},
        ],
    }
    ov = tmp / "adversarial_override.json"
    ov.write_text(json.dumps(claims, ensure_ascii=False), encoding="utf-8")
    rc, data, _, _ = run(d, tmp / "adversarial.json", ["--overrides", str(ov)])
    rep = data.get("override_report", {})
    flags = data.get("quality_report", {}).get("flag_counts", {})
    report["cases"].append({
        "case": "adversarial_overrides", "exit": rc, "status": data.get("status"),
        "accepted": rep.get("accepted"), "rejected": rep.get("rejected"),
        "flag_counts": flags,
        "rejected_reasons": [r.get("reason") for r in rep.get("rejected_items", [])],
        "ok": rc == 0 and rep.get("rejected") == 1 and rep.get("accepted") == 5
        and (flags.get("QC_POLARITY_REVIEW", 0) + flags.get("QC_EVIDENCE_CONFLICT", 0)) >= 1
        and flags.get("QC_EVIDENCE_FIGURE_TABLE", 0) >= 1
        and flags.get("QC_RELATION_TYPE_REVIEW", 0) >= 1
        and flags.get("QC_SUBJECT_CONFLICT", 0) >= 1
        and flags.get("QC_OBJECT_CONFLICT", 0) >= 1,
    })

    ok = all(c["ok"] for c in report["cases"])
    report["all_ok"] = ok
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(payload, encoding="utf-8")
    print(payload)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

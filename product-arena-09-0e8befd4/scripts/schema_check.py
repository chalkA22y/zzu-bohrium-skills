#!/usr/bin/env python3
"""Stdlib schema/invariant check for a result.json (no third-party dependency)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from scripts import relations  # noqa: E402

TOP_REQUIRED = ["schema_version", "result_type", "case_id", "status", "status_detail",
                "provenance", "sources", "document", "assertions", "question_answers",
                "quality_report", "uncertainties", "metrics", "change_records"]
ASSERT_REQUIRED = ["id", "nanopublication_id", "assertion", "evidence", "confidence",
                   "source", "provenance_chain"]
EVID_REQUIRED = ["quote", "char_start", "char_end", "page", "section", "evidence_type"]


def check(result):
    errors, warnings = [], []
    for k in TOP_REQUIRED:
        if k not in result:
            errors.append(f"missing top-level field: {k}")
    if result.get("result_type") != "nanopublication_bundle":
        errors.append("result_type must be 'nanopublication_bundle'")
    if result.get("status") not in ("success", "partial", "failed"):
        errors.append("invalid status")
    text = (result.get("document") or {}).get("text") or ""
    valid_rel = {r["id"] for r in relations.RELATIONS}
    ids, np_ids = set(), set()
    for a in result.get("assertions") or []:
        aid = a.get("id")
        if aid in ids:
            errors.append(f"duplicate assertion id: {aid}")
        ids.add(aid)
        for k in ASSERT_REQUIRED:
            if k not in a:
                errors.append(f"{aid}: missing {k}")
        ev = a.get("evidence") or {}
        for k in EVID_REQUIRED:
            if k not in ev:
                errors.append(f"{aid}: missing evidence.{k}")
        rel = ((a.get("assertion") or {}).get("relation") or {}).get("id")
        if rel is not None and rel not in valid_rel:
            warnings.append(f"{aid}: relation id not in vocabulary: {rel}")
        q, s, e = ev.get("quote"), ev.get("char_start"), ev.get("char_end")
        if isinstance(text, str) and isinstance(q, str):
            if q not in text:
                errors.append(f"{aid}: quote not a verbatim substring")
            if isinstance(s, int) and isinstance(e, int):
                if not (0 <= s <= e <= len(text)) or text[s:e] != q:
                    errors.append(f"{aid}: offsets do not reproduce quote")
        conf = a.get("confidence") or {}
        for k in ("score", "basis"):
            if k not in conf:
                errors.append(f"{aid}: missing confidence.{k}")
        score = conf.get("score")
        if not isinstance(score, (int, float)) or not (0 <= score <= 1):
            errors.append(f"{aid}: confidence.score must be a number in [0,1]")
        npid = a.get("nanopublication_id")
        if npid:
            if npid in np_ids:
                errors.append(f"{aid}: duplicate nanopublication_id")
            np_ids.add(npid)

    # Index structures must point into the canonical text and have unique ids.
    for name in ("paragraph_index", "sentence_index"):
        arr = (result.get("document") or {}).get(name)
        if arr is None:
            continue
        if not isinstance(arr, list):
            errors.append(f"document.{name} must be an array")
            continue
        seen_idx = set()
        for it in arr:
            if not isinstance(it, dict) or not it.get("id"):
                errors.append(f"document.{name} item missing id")
                continue
            if it["id"] in seen_idx:
                errors.append(f"document.{name} duplicate id: {it['id']}")
            seen_idx.add(it["id"])
            s, e = it.get("start"), it.get("end")
            if not (isinstance(s, int) and isinstance(e, int)
                    and 0 <= s <= e <= len(text)):
                errors.append(f"document.{name} {it['id']}: invalid start/end")
            if it.get("page") is None:
                warnings.append(f"document.{name} {it['id']}: missing page")

    # Question answers may reference assertion ids; every reference must resolve.
    qa = result.get("question_answers") or []
    for q in qa:
        refs = q.get("supporting_assertion_ids") or []
        if not isinstance(refs, list):
            errors.append(f"{q.get('question_id')}: supporting_assertion_ids must be an array")
            refs = []
        for ref in refs:
            if ref not in ids:
                errors.append(f"{q.get('question_id')}: unknown supporting_assertion_id {ref}")
        if "has_assertion_support" in q and not isinstance(q["has_assertion_support"], bool):
            errors.append(f"{q.get('question_id')}: has_assertion_support must be boolean")
        if q.get("has_assertion_support") and not refs:
            errors.append(f"{q.get('question_id')}: has_assertion_support=true but no ids")

    # Optional agent_workflow contract.
    aw = result.get("agent_workflow")
    if aw is not None:
        if not isinstance(aw, dict):
            errors.append("agent_workflow must be an object")
        else:
            for k in ("phase1_scaffold", "phase2_agent_decomposition", "required"):
                if k in aw and not isinstance(aw[k], bool):
                    errors.append(f"agent_workflow.{k} must be boolean")
            if aw.get("required") and not aw.get("next_command"):
                errors.append("agent_workflow.required=true needs next_command")
            b = aw.get("budget_total_model_requests")
            if b is not None and (not isinstance(b, int) or not (0 <= b <= 64)):
                warnings.append("agent_workflow budget exceeds the 64-request cap or is invalid")

    # Optional override_report contract.
    orp = result.get("override_report")
    if orp is not None:
        if not isinstance(orp, dict):
            errors.append("override_report must be an object")
        else:
            if orp.get("mode") not in (None, "augment", "replace"):
                errors.append("override_report.mode must be augment or replace")
            for k in ("requested_mode", "effective_mode"):
                if orp.get(k) not in (None, "augment", "replace"):
                    errors.append(f"override_report.{k} must be augment or replace")
            if orp.get("effective_mode") and orp.get("mode") \
                    and orp["effective_mode"] != orp["mode"]:
                errors.append("override_report mode/effective_mode disagree")
            if "degraded_reason" in orp and orp["degraded_reason"] is not None \
                    and not isinstance(orp["degraded_reason"], str):
                errors.append("override_report.degraded_reason must be a string or null")
            for k in ("submitted", "accepted", "rejected", "kept"):
                v = orp.get(k)
                if v is not None and (not isinstance(v, int) or v < 0):
                    errors.append(f"override_report.{k} must be a non-negative integer")
            if "rejected_items" in orp and not isinstance(orp["rejected_items"], list):
                errors.append("override_report.rejected_items must be an array")

    if isinstance((result.get("metrics") or {}).get("question_answers_with_assertion_support"), int):
        if result["metrics"]["question_answers_with_assertion_support"] > len(qa):
            errors.append("metrics.question_answers_with_assertion_support exceeds question count")

    return {"case_id": result.get("case_id"), "assertions": len(result.get("assertions") or []),
            "question_answers": len(qa), "errors": errors, "warnings": warnings,
            "verdict": "pass" if not errors else "fail"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    result = json.loads(Path(args.result).read_text(encoding="utf-8"))
    rep = check(result)
    payload = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(payload, encoding="utf-8")
    print(payload)
    return 0 if rep["verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())

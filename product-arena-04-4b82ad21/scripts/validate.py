"""Self-check rules for the produced result."""
from __future__ import annotations

from typing import Any, Dict, List


def run_checks(result: Dict[str, Any]) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str, severity: str = "error") -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail, "severity": severity})

    sec = (result.get("manuscript") or {}).get("sections") or {}
    add("four_sections_present",
        all(k in sec for k in ("background", "related_work", "research_gap", "contributions")),
        "background / related_work / research_gap / contributions must all exist")
    add("case_id_present", bool(result.get("case_id")), f"case_id={result.get('case_id')!r}")
    add("status_present", result.get("status") in ("complete", "incomplete", "blocked", "failed",
                                                   "ok", "partial"),
        f"status={result.get('status')!r} case_status={result.get('case_status')!r}")
    add("case_status_present", result.get("case_status") in ("complete", "incomplete", "blocked", "failed"),
        f"case_status={result.get('case_status')!r}")

    prov = result.get("provenance") or []
    add("provenance_rows", len(prov) > 0, f"{len(prov)} provenance row(s)")

    # every factual provenance row must point at a source
    bad_prov = [p for p in prov if not (p.get("source") or {})]
    add("provenance_has_source", not bad_prov, f"{len(bad_prov)} row(s) without a source")

    cov = result.get("citation_coverage") or {}
    add("coverage_reported", "items" in cov, "citation coverage items must be reported")
    add("no_orphan_citations", not cov.get("orphan_citations") or len(cov.get("orphan_citations", [])) == 0,
        f"{len(cov.get('orphan_citations', []))} citation marker(s) had no reference entry",
        severity="warning")

    # no fabricated empty claims: all four section texts non-empty
    empties = [k for k in ("background", "related_work", "research_gap", "contributions")
               if not str(sec.get(k, {}).get("text", "")).strip()]
    add("sections_nonempty", not empties, f"empty sections: {empties}")

    unc = result.get("uncertainty") or []
    add("uncertainty_reported", isinstance(unc, list), f"{len(unc)} uncertainty item(s)")

    errors = [c for c in checks if not c["ok"] and c["severity"] == "error"]
    warnings = [c for c in checks if not c["ok"] and c["severity"] == "warning"]
    return {
        "checks": checks,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "passed": len(errors) == 0,
        "summary": f"{len(checks) - len(errors) - len(warnings)}/{len(checks)} checks passed "
                   f"({len(warnings)} warning, {len(errors)} error)",
    }

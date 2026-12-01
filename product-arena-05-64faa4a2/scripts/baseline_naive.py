#!/usr/bin/env python3
"""Local, deliberately minimal 'no-skill' baseline.

This is NOT the platform's hidden baseline agent. It is a reproducible local
control used only to quantify what the deterministic skill pipeline adds:
  task_only : writes a generic section from the task text, never reads materials.
  raw_dump  : concatenates raw material text and dumps key=value lines with no
              provenance, table, conflict detection or gap reporting.
  flat_extract : naively lifts key=value pairs into a flat parameter list, but with
              no source locators, no conflict detection and no gap reporting.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PKG_ROOT / "scripts"))

from weekly_skill.ingest import discover  # noqa: E402
from weekly_skill.pipeline import _case_id, _task_text  # noqa: E402


def build(case_path: Path, task_path: Path, out: Path, variant: str = "task_only") -> dict:
    t0 = time.time()
    out.mkdir(parents=True, exist_ok=True)
    case, sources, warnings = discover(case_path, task_path)
    task = _task_text(case, task_path, sources)
    title = case.get("title") or "Methods and Experimental Setup"

    parts = [f"# {title}", "",
             "## Methods", "",
             "We describe the method and experimental setup. The dataset is prepared, "
             "the model is trained with the configured hyper-parameters, and results are "
             "evaluated on the test set. Details follow the original materials.", ""]
    flat_params = []
    if variant in {"raw_dump", "flat_extract"}:
        import re
        seen = set()
        for s in sources:
            if s.role == "task" or not s.readable:
                continue
            for ln in s.lines():
                for m in re.finditer(r"(?<![\w.])([A-Za-z_][\w.\-]{1,40})\s*[=:]\s*([^\s,;]+)", ln):
                    k, v = m.group(1), m.group(2)
                    if not re.search(r"\d", v):
                        continue
                    if (k, v) in seen:
                        continue
                    seen.add((k, v))
                    flat_params.append({"name": k, "value": v})
    if variant == "raw_dump":
        parts += ["## Raw material dump (no extraction, no provenance)", ""]
        for s in sources:
            if s.role == "task" or not s.readable:
                continue
            parts.append(f"### {s.path}")
            parts.append("")
            parts.append(s.text[:6000])
            parts.append("")
    else:
        parts += ["## Data", "",
                  "The dataset name, version and split are reported in the experiments. "
                  "We use a standard train/validation/test protocol.", "",
                  "## Experimental setup", "",
                  "Hardware, software versions, random seeds and repetitions are those "
                  "declared in the experiment configuration.", "",
                  "## Parameters", "",
                  "The key hyper-parameters follow the training configuration.", "",
                  "## Baselines and metrics", "",
                  "We compare against a baseline and report standard task metrics.", "",
                  "## Limitations", "",
                  "The method has limitations that should be considered.", ""]
    manuscript = "\n".join(parts)
    result = {
        "case_id": _case_id(case, case_path),
        "status": "success",
        "baseline_variant": variant,
        "manuscript": {"format": "markdown", "language": "en", "content": manuscript},
        "target_artifact": {"type": "methods_and_experiments_section", "content": manuscript},
        "parameter_table": flat_params,
        "source_map": [],
        "provenance": [],
        "gaps": [],
        "conflicts": [],
        "commands": [],
        "datasets": [],
        "splits": [],
        "baselines": [],
        "metrics": [],
        "hardware": [],
        "software": [],
        "seeds": [],
        "coverage": {},
        "warnings": warnings,
        "runtime": {"engine": f"baseline-{variant}", "model_requests": 0,
                    "elapsed_seconds": round(time.time() - t0, 3)},
    }
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "manuscript.md").write_text(manuscript, encoding="utf-8")
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--task", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--variant", choices=["task_only", "raw_dump", "flat_extract"], default="task_only")
    args = ap.parse_args(argv)
    r = build(Path(args.case), Path(args.task), Path(args.out), args.variant)
    print(json.dumps({"case_id": r["case_id"], "variant": args.variant,
                      "result_json": str(Path(args.out) / "result.json"),
                      "manuscript_chars": len(r["manuscript"]["content"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

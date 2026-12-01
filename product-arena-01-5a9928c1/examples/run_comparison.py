"""Reproducible same-case comparison: baseline vs skill-assisted.

Both runs use the *same* source case (``case.json``) and the same deterministic
verifier.  The only difference is the translation input:

* ``baseline_translation.json``  - free translation with no glossary lock and no
  sentinel protection (illustrative "without skill" output on the synthetic
  example);
* ``translations.json``          - translation produced under the skill's
  glossary lock + sentinel protection.

Run::

    python3 run_comparison.py

It prints a markdown table with the metrics computed by ``scripts/verify.py``.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

METRICS = [
    ("terminology", "terminology", "consistency_rate"),
    ("numbers", "numbers", "preservation_rate"),
    ("citations", "citations", "preservation_rate"),
    ("completeness", "completeness", "completeness_rate"),
    ("relations", "relations", "preservation_rate"),
]


def run_case(translations, out):
    subprocess.run(
        [sys.executable, os.path.join(ROOT, "src", "reproduce.py"),
         "--case", os.path.join(HERE, "case.json"),
         "--out", out, "--translations", translations],
        check=True, capture_output=True,
    )
    with open(out, "r", encoding="utf-8") as fh:
        return json.load(fh)


def metrics(verification):
    row = {}
    for label, group, key in METRICS:
        row[label] = (verification or {}).get(group, {}).get(key)
    row["overall"] = (verification or {}).get("overall_pass_rate")
    row["manual_review"] = (verification or {}).get("manual_review_count")
    return row


def main():
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        base = run_case(os.path.join(HERE, "baseline_translation.json"),
                        os.path.join(td, "base.json"))
        skill = run_case(os.path.join(HERE, "translations.json"),
                         os.path.join(td, "skill.json"))
        pert = run_case(os.path.join(HERE, "perturbed_translation.json"),
                        os.path.join(td, "pert.json"))
    b, s, p = (metrics(base["verification"]), metrics(skill["verification"]),
               metrics(pert["verification"]))
    cols = [c for c, _, _ in METRICS] + ["overall", "manual_review"]
    print("| metric | baseline (no skill) | with skill | perturbed (sensitivity) |")
    print("|-|-|-|-|")
    for c in cols:
        print("| %s | %s | %s | %s |" % (c, b[c], s[c], p[c]))
    print()
    print("baseline = free translation, no glossary lock / sentinel protection")
    print("with skill = glossary locked + sentinels protected (sentinel metric not")
    print("             shown because the baseline has no sentinels at all)")
    print("perturbed = skill translation with injected term swap, dropped negation,")
    print("            dropped citation and a removed number sentinel (detector test)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

# comparison — 2026-12-01T06:21:48+00:00
$ python3 examples/run_comparison.py
| metric | baseline (no skill) | with skill | perturbed (sensitivity) |
|-|-|-|-|
| terminology | 0.6 | 1.0 | 0.9 |
| numbers | 1.0 | 1.0 | 0.85 |
| citations | 0.5 | 1.0 | 0.5 |
| completeness | 1.0 | 1.0 | 1.0 |
| relations | 0.6667 | 1.0 | 0.6667 |
| overall | 0.8333 | 1.0 | 0.7833 |
| manual_review | 14 | 0 | 9 |

baseline = free translation, no glossary lock / sentinel protection
with skill = glossary locked + sentinels protected (sentinel metric not
             shown because the baseline has no sentinels at all)
perturbed = skill translation with injected term swap, dropped negation,
            dropped citation and a removed number sentinel (detector test)

# Demo case (example, not a formal test case)

This is a synthetic "research note" used only to exercise the skill end-to-end
on Windows and on the cloud Linux sandbox. **It is an example, not one of the
platform's three frozen cases** — the platform evaluates the skill on its own
hidden cases.

Run:

```bash
python src/reproduce.py --case examples/demo-case/case.json --work /tmp/demo-work --out /tmp/demo-out
```

Expected artifacts under `/tmp/demo-out`:
- `presentation.pptx` — editable deck, title -> intro -> method -> results -> discussion -> conclusion.
- `format_check.json` / `.md` — per-item font/size/color/alignment + master-layout inheritance + overflow estimate.
- `evidence_map.json` / `.md` — per-page claim -> source locator with verbatim verification.
- `result.json` — case_id + all output_contract fields + status/sources/uncertainty/change_records.
- `previews/*.png` + `previews/deck_preview.pdf` — text-layout previews (no LibreOffice on the eval image).
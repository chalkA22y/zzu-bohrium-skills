# Examples

All content here is **synthetic** and exists only to demonstrate the interface.
It is not real scientific data and not an official case answer.

## example_case — full runnable example

A fictional molecular-property-prediction paper with three material files, five
reference records, three contributions, one gap, one figure and one table.

```bash
python3 src/reproduce.py \
  --case examples/example_case/case.json \
  --task examples/example_case/task.md \
  --out /tmp/example_out
```

Expected: exit 0, `parse.status=ok` + `case_status=complete`, four non-empty
sections, a provenance row per claim, full citation coverage of the supplied library.

## edge_case — graceful degradation

Same entry point with empty materials, no references, no contributions, no gaps:

```bash
python3 src/reproduce.py \
  --case examples/edge_case/case.json \
  --task examples/example_case/task.md \
  --out /tmp/edge_out
```

Expected: exit 0, `parse.status=failed` + `case_status=failed`, labelled placeholders,
material gaps and uncertainty records instead of fabricated text.

## Checking a draft

After any run, walk through `references/checklist.md`; every item points at a
field in `result.json`, so the draft can be reviewed without reading the code.

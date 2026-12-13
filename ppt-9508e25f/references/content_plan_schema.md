# content_plan.json schema

The intermediate artifact the Agent writes at `/app/work/content_plan.json`. It is
validated for traceability and rendered to `.pptx` by the deterministic scripts.

## Top level

| key | type | required | meaning |
|-|-|-|-|
| `meta` | object | yes | deck-level metadata |
| `sections` | array | yes | ordered sections, each holding slides |
| `uncertainty` | array[str] | no | material conflicts / missing / cannot-judge items |
| `change_records` | array | no | edits made (for the "change records" contract) |

## meta

| key | type | meaning |
|-|-|-|
| `title` | str | deck title (one short sentence) |
| `narrative_line` | str | **one-line story arc** (问题→方法→结果→局限) |
| `research_question` | str | the question the talk answers |
| `paper_title` | str | source paper title (if known) |
| `authors` | str | authors (if present in material; else leave empty) |
| `venue_year` | str | venue/year (if present; else empty) |
| `audience` / `time_minutes` / `target_slides` | str/int | from case constraints |
| `generation` | str | "authored" (agent) or "skeleton" (deterministic fallback) |

## sections[] -> section

| key | type | meaning |
|-|-|-|
| `id` | str | stable id, e.g. "s1" |
| `heading` | str | section title, e.g. "Method" |
| `purpose` | str | its role in the narrative (why this section exists) |
| `slides` | array | the slides in this section |

## section.slides[] -> slide

| key | type | meaning |
|-|-|-|
| `title` | str | slide title |
| `claim` | str | **the single key message** of this slide |
| `bullets` | array[str] | supporting points that serve the claim |
| `figure_refs` | array[str] | `fig:N` / `tab:N` actually supporting this slide |
| `evidence` | array[object] | traceability anchors (see below) |
| `speaker_notes` | str |口语化 narration |
| `transition` | str | how to bridge to the next slide |
| `figure_refs` | array[str] | e.g. `["fig:1", "tab:1"]` |

## evidence[] -> item  (the anti-fabrication anchor)

| key | type | meaning |
|-|-|-|
| `source_id` | str | what it points to: `fig:N`, `tab:N`, or `sec:<heading>` |
| `kind` | str | "figure" / "table" / "sentence" / "data" |
| `quote` | str | **VERBATIM sentence(s) from the material**; must be located by the validator |
| `note` | str | optional explanation |

Rules:

1. `quote` must be **copied from the material**, not rephrased. The validator does
   NFKC-normalized substring matching; a paraphrase is flagged `fuzzy`/`unverified`.
2. `source_id: fig:N` / `tab:N` must match a real `Figure N` / `Table N` caption in
   the material. A missing ref is recorded as `unverified_ref`.
3. Numbers you put in `claim`/`bullets` (percentages, decimals >= 2 dp, `Nx`) must
   occur in the material or they are flagged `unverified_number`.

## Example

See `examples/demo-case/example_plan.json` (labeled as example).
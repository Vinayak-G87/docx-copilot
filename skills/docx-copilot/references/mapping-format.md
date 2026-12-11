# Mapping and Coverage Formats

Formats consumed by `scripts/generate.py`. Target IDs come from `outline`; checkbox IDs come from the `checkbox ...` lines under their owner paragraph.

## mapping.json

Only these keys are allowed. Every written value carries `sources`; unresolved values carry none.

```json
{
  "elements": {
    "body.t0.r0.c1.p0": {
      "value": "Alex Example",
      "sources": [{"uri": "source.docx", "locator": "body.p1", "excerpt": "Owner is Alex Example."}]
    },
    "body.t0.r1.c1.p0": {"value": "[REVIEW REQUIRED]"}
  },
  "runs": {
    "body.p5": [{"index": 1, "value": "Draft", "sources": [{"uri": "...", "locator": "...", "excerpt": "..."}]}]
  },
  "operations": [
    {"op": "set_checkbox", "target": "checkbox:<id>", "checked": true, "sources": []},
    {"op": "repeat_table_rows", "target": "body.t1", "template_row": 1,
     "row_targets": {"goal": "c1.p0", "metric": "c2.p0"},
     "rows": [{"goal": "...", "metric": "..."}],
     "sources": []},
    {"op": "insert_after", "target": "body.p3", "element": {"type": "paragraph", "text": "..."}, "sources": []},
    {"op": "append_to_cell", "target": "body.t0.r0.c1", "element": {"type": "paragraph", "text": "..."}, "sources": []},
    {"op": "delete", "target": "body.p9", "sources": []}
  ],
  "unresolved": [],
  "unsupported_edits": []
}
```

Rules:

* `expected` is optional; it defaults to the current template text and guards against editing a stale target.
* `repeat_table_rows` records must be complete. A record that mixes grounded and `[REVIEW REQUIRED]` cells is rejected; complete or drop the record. Use `row_sources` (one source list per row) when rows cite different evidence.
* `[REVIEW REQUIRED]` and empty values are omitted from the patch and logged in `sources.json` under `unresolved_fields`.
* `n/a - <reason>` and `To be decided later` are written values and need a source that states the reason or the open decision. Without one, use `[REVIEW REQUIRED]`.
* Blocked targets (`blocked:` in `outline`, for example content controls) cannot be edited.

## Coverage map

One map per source bundle. Source unit IDs are listed in `<source bundle>/inventory.json` under `units`. The two hashes are the SHA-256 of the source and target `profile.json` files.

```json
{
  "source_profile_sha256": "...",
  "target_profile_sha256": "...",
  "mappings": [
    {
      "source_units": ["section:body.p0"],
      "disposition": "represented",
      "target_ids": ["body.t0.r0.c1.p0"],
      "edit_keys": ["elements/body.t0.r0.c1.p0"],
      "reason": "Owner value used"
    }
  ]
}
```

* Dispositions: `planned`, `represented`, `summarized`, `retained`, `excluded`, `input_gap`, `conflict`, `tool_limited`.
* `planned` is accepted only before drafting; drafted maps must not contain it.
* `represented` and `summarized` entries must list `edit_keys` that exist in the patch (`elements/<id>`, `runs/<id>/<index>`, `operations/<n>/checked`, `operations/<n>/element/text`, `operations/<n>/rows/<row>/<field>`).
* Every source unit must be accounted for exactly once; `excluded` entries may omit `target_ids`.

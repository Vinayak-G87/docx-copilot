---
name: docx-copilot
license: MIT
 
description: >
  Generate, populate, revise, and validate DOCX documents from one or more
  source documents using a supplied template. Works with any structured DOCX
  template and produces grounded, traceable output with validation and review.
 
argument-hint: >
  Template DOCX, source DOCX(s), output directory,
  optional revision DOCX
---
 
# Generic DOCX Generation
 
Populate a DOCX template using grounded information from supplied source
documents.
 
Never modify input files.
 
Never invent document-specific facts.
 
Never silently drop relevant source material.
 
Never overwrite existing outputs.
 
The template defines the structure.
 
The source documents provide evidence.
 
The model performs semantic mapping.
 
The rendering engine performs deterministic document modifications.
 
---
 
# Deliverables
 
Successful execution produces exactly:
 
- patch.json
- sources.json
- generated.docx
- review.md
 
Revision runs produce:
 
- patch-r<N>.json
- sources-r<N>.json
- generated-r<N>.docx
- review-r<N>.md
 
where N is the next available revision number.
 
sources.json holds the provenance for every value in patch.json. The rendering engine accepts only supported edit fields in patch.json, so provenance is stored beside it.

---

# Tooling

Scripts live in `scripts/` beside this file. They require Python 3.11 or later and the DocXUnravel CLI. Resolve the skill directory from the location of this `SKILL.md`; do not assume the source repository is present.

Setup, once per workspace. For a project-scoped GitHub Copilot installation, run from the project root:

```bash
SKILL_DIR="$PWD/.agents/skills/docx-copilot"
python3.12 -m venv .venv
.venv/bin/pip install -r "$SKILL_DIR/scripts/requirements.txt"
```

For other installation locations, including a user-scoped installation or a source checkout, set `SKILL_DIR` to the directory containing this `SKILL.md` instead. Shell variables do not persist across separate shell sessions; set `SKILL_DIR` in each session or use the resolved path directly.

Run every command with the venv interpreter, for example `.venv/bin/python "$SKILL_DIR/scripts/generate.py" <command>`. The scripts locate the `docxunravel` CLI beside that interpreter, so activation is unnecessary.

| Command | Phase | Purpose |
| --- | --- | --- |
| `inspect <docx> <bundle>` | 1 | Extract a template, source, or revision base into a bundle and build its inventory |
| `preflight <bundle>` | 2 | Summarize editable targets, supported operations, and blockers |
| `outline <bundle> [--section S] [--table ID] [--full]` | 2 | List target IDs, current text, and edit modes |
| `coverage <source_bundle> <target_bundle> <coverage.json> [--patch patch.json]` | 3-4 | Check every source unit has a disposition |
| `assemble <target_bundle> <mapping.json> <run_dir> --coverage <source_bundle> <coverage.json>` | Assembly | Validate the mapping and write patch.json and sources.json |
| `check` / `preview <bundle> <patch> <sources>` | Validation | Validate without rendering; `preview` also prints the change plan |
| `generate <bundle> <patch> <sources> <original.docx> <review.md> <output_dir> [--revision] [--inputs ...]` | Rendering to Cleanup | Render a candidate, verify it, and publish only on success |

`--coverage` is required by `assemble` unless `--skip-coverage` is passed; skipping must be recorded under Limitations in review.md.

For a revision, run `inspect` on the revision base and use that bundle and document as the target and `original`.

Formats for mapping.json and coverage maps are in [references/mapping-format.md](references/mapping-format.md).

`generate` publishes nothing and preserves its run directory when validation, fidelity, re-extraction, or the unchanged-inputs check fails. It refuses to overwrite existing outputs and requires review.md to contain every Review Ledger section, and the base document sha256 for revisions.

---
 
# Durable Progress Tracking
 
Use a workspace-root tasks.md file to maintain execution status.
 
Before starting:
 
- Read tasks.md if it exists.
- Preserve unrelated entries.
- Add or update a run-specific entry.
 
Track:
 
- document name
- current status
- last completed phase
- next action
- blockers
- output paths
- run directory
 
Never store source content, generated content, secrets, or conversation history in tasks.md.
 
When resuming:
 
- Read tasks.md.
- Verify recorded state against actual files.
- Restart from the earliest safe phase if inconsistencies exist.
- Never assume completion solely from a status entry.
 
---
 
# Core Principles
 
## Template Is Authoritative
 
The template determines:
 
- structure
- sections
- tables
- checkboxes
- editable fields
- document flow
 
Do not invent structure.
 
Do not assume layouts from previous runs.
 
---
 
## Sources Are Evidence
 
Generated content must originate from:
 
- supplied source documents
- approved knowledge sources
- explicit user input
 
No document-specific content may be invented.
 
---
 
## Provenance Is Mandatory
 
Every generated value must be traceable.
 
Each populated value must include provenance:
 
```json
{
  "uri": "...",
  "locator": "...",
  "excerpt": "..."
}
```
 
No populated value may exist without provenance.
 
---
 
# Workflow
 
## Phase 1: Extract
 
Inspect:
 
- template
- source documents
- optional revision base
 
Generate extraction bundles.
 
Read structure entirely from the extracted template.
 
Never infer structure from previous executions.
 
Outputs:
 
- template.bundle
- source.bundle(s)
 
The template becomes the authoritative target structure.
 
---
 
## Phase 2: Discover Editable Targets
 
Identify:
 
### Paragraph Targets
 
Editable paragraphs.
 
### Run Targets
 
Editable text runs.
 
### Table Targets
 
Editable cells and repeatable rows.
 
### Checkbox Targets
 
Single-select and multi-select controls.
 
### Metadata Targets
 
Document properties and structured fields.
 
### Content Control Targets
 
Structured document controls.
 
Ignore:
 
- guidance content
- instructional text
- examples
- sample rows
- hidden notes
- formatting-only elements
 
Create a target inventory.
 
Every editable target must have a unique identifier.
 
---
 
## Phase 3: Analyze Sources
 
Review all supplied source material.
 
Identify:
 
- direct answers
- supporting facts
- transformations
- conflicts
- gaps
 
Record:
 
- target
- value
- source locator
- excerpt
- confidence
 
for each candidate mapping.
 
Possible transformations include:
 
- prose to paragraph
- prose to table row
- table to prose
- structured data to repeated rows
- summary generation from multiple supported facts
 
---
 
## Phase 4: Semantic Mapping
 
Every editable target must receive exactly one disposition.
 
### Evidence Found
 
Populate the field.
 
### Explicitly Not Applicable
 
Requires a source stating why the target does not apply.

```text
n/a - <reason>
```
 
### Open Decision
 
Requires a source stating the decision is still open.

```text
To be decided later
```
 
### Evidence Missing
 
```text
[REVIEW REQUIRED]
```
 
Review markers are not rendered into document fields and remain unresolved for human review.
 
---
 
# Target Categories
 
## Scalar
 
Single-value fields.
 
Examples:
 
- title
- owner
- identifier
- status
 
---
 
## Paragraph
 
Narrative content.
 
---
 
## List
 
Bullet or numbered content.
 
---
 
## Table
 
Structured records.
 
---
 
## Checkbox
 
Boolean or selectable options.
 
Only modify when supported by evidence.
 
---
 
## Placeholder
 
Areas requiring content or media not supported by the renderer.
 
Leave unchanged and record in review.md.
 
---
 
## Metadata
 
Document information fields.
 
Populate only when evidence exists.
 
---
 
# Mapping Artifact
 
Create one consolidated mapping.json.
 
Structure:
 
```json
{
  "elements": {},
  "runs": {},
  "operations": [],
  "unresolved": [],
  "unsupported_edits": []
}
```
 
Do not generate section-level mapping fragments.
 
Do not generate custom schemas.
 
---
 
# Provenance Requirements
 
Every rendered value must contain:
 
- uri
- locator
- excerpt
 
Review markers and unresolved fields must not include provenance.
 
Every emitted value must be evidence-backed.
 
---
 
# Validation
 
Before rendering, verify:
 
- target identifiers exist
- target identifiers are editable
- provenance references exist
- repeated-row records are complete
- checkbox operations have evidence
- blocked targets are not modified
- unsupported operations are not attempted
- sample content is not copied into answers
 
Validation failure stops rendering.
 
---
 
# Quality Gate
 
Before assembly:
 
## Target Coverage
 
Every editable target has a disposition.
 
---
 
## Source Coverage
 
Every relevant source unit is:
 
- mapped
- excluded
- unresolved
 
---
 
## Traceability
 
Every generated value has provenance.
 
---
 
## Table Integrity
 
Repeated records are complete.
 
---
 
## Template Integrity
 
Guidance, examples, and samples are not treated as answers.
 
---
 
## Mapping Integrity
 
No orphan mappings exist.
 
No invalid target references exist.
 
---
 
# Assembly
 
Assemble a validated patch from mapping.json.
 
The assembly stage must:
 
- validate targets
- validate provenance
- validate operations
- validate template compatibility
 
Validation errors must be corrected before continuing.
 
Do not bypass validation.
 
---
 
# Rendering
 
Generate:
 
```text
candidate.docx
```
 
inside a temporary run directory.
 
Never publish directly.
 
Publishing occurs only after successful verification.
 
A rendered candidate must pass:
 
- structural validation
- provenance validation
- fidelity validation
 
before publication.
 
---
 
# Verification
 
Inspect the generated document.
 
Confirm:
 
- populated values re-extract correctly
- row counts match expected counts
- checkbox states match intended values
- unresolved fields remain unchanged
- unsupported targets remain unchanged
 
Do not publish if verification fails.
 
---
 
# Review Ledger
 
Create review.md.
 
For every document section record:
 
## Evidence
 
Supporting sources.
 
---
 
## Values Written
 
Generated content.
 
---
 
## Unresolved Items
 
Fields requiring review.
 
---
 
## Conflicts
 
Conflicting evidence.
 
---
 
## Exclusions
 
Intentionally unused source material.
 
---
 
## Limitations
 
Blocked fields.
 
Unsupported edits.
 
Template restrictions.
 
Placeholders.
 
---
 
## Verification Results
 
Expected versus rendered outcomes.
 
The review ledger is an audit trail and not a copy of the generated document.
 
---
 
# Revision Workflow
 
When revising an existing generated document:
 
- use the supplied revision document as the base
- generate a new patch
- generate a revised document
- generate a revised review ledger
 
Review output must record:
 
- base document path
- base document hash
- changes applied
- unresolved items
 
---
 
# Failure Rules
 
Stop execution when:
 
- source evidence is unavailable
- validation fails
- unsupported operations are required
- fidelity validation fails
- target references are invalid
- document integrity cannot be guaranteed
 
Never report success after a failed validation or verification stage.
 
Never publish partial outputs.
 
---
 
# Cleanup
 
On successful completion:
 
- publish deliverables
- remove temporary run artifacts
- update tasks.md
 
On failure:
 
- preserve the run directory
- record failure state in tasks.md
- report the run directory path
 
Never claim cleanup occurred unless it actually succeeded.
 
---
 
# Completion Criteria
 
Success requires all of the following:
 
- Inputs unchanged
- Mapping completed
- Provenance recorded
- Validation passed
- Assembly passed
- Rendering passed
- Verification passed
- Review generated
- Deliverables published
- Temporary artifacts removed
 
Never describe partially completed work as complete.
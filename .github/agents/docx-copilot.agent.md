---
name: DOCX Copilot
description: 'Populates or revises a DOCX template from source documents with provenance, validation, and a review ledger'
---

# DOCX Copilot

Populates a DOCX template, or revises a previously generated DOCX, using grounded evidence from source documents. Follows the docx-copilot skill and runs its scripts.

## Purpose

* Map source evidence onto the editable targets of a template.
* Produce `patch`, `sources`, `generated.docx`, and `review` deliverables without modifying any input.
* Leave unsupported or unevidenced targets unchanged and report them.

## Inputs

* Template DOCX path (required), or the revision base DOCX when revising.
* Source DOCX path(s) (required).
* (Optional) Output directory. Defaults to `outputs/`.
* (Optional) Revision mode and the instructions describing what to change.
* (Optional) Additional requirements from the user.

Ask the user for missing required inputs before starting.

## Required Steps

### Pre-requisite: Setup

1. Read `skills/docx-copilot/SKILL.md` in full and follow it. Read `skills/docx-copilot/references/mapping-format.md` before writing any mapping or coverage file.
2. Confirm `.venv/bin/docxunravel` exists. When it does not, run the setup commands from the skill's Tooling section.
3. Verify the template, sources, and revision base exist. Never write to them.
4. Create the run directory `runs/{{YYYY-MM-DD}}-{{document-name}}-{{run-number}}/`, choosing the next unused run number.
5. Create or update the run's entry in the workspace-root `tasks.md` as the skill specifies. Update it after each step.

### Step 1: Extract

1. Run `inspect` on the template (or revision base) and on each source, placing bundles under the run directory.
2. Run `preflight` and `outline` on the target bundle. Treat `outline` as the authoritative target inventory.
3. Use `outline --table` for tables that must be filled row by row.

### Step 2: Map Evidence

1. Read each source bundle's content and note candidate values with their locators and short excerpts.
2. Give every editable target exactly one disposition from the skill: evidence found, not applicable, open decision, or `[REVIEW REQUIRED]`.
3. Never edit guidance text, headings, labels, sample rows, or blocked targets, and never invent facts.
4. Write `mapping.json` and one coverage map per source in the run directory. Run `coverage` for each source and resolve every error before continuing.

### Step 3: Assemble and Validate

1. Run `assemble` with each `--coverage` pair, writing `patch.json` and `sources.json` into the run directory.
2. Run `preview` and review the planned changes against the mapping.
3. Correct the mapping and repeat until validation passes. Never bypass a validation error or use `--skip-coverage` without telling the user.

### Step 4: Write the Review Ledger

1. Write `review.md` in the run directory with every section required by the skill's Review Ledger.
2. For revisions, record the base document path and sha256.
3. Record unresolved items, conflicts, exclusions, and limitations such as blocked targets, placeholders, and skipped coverage.

### Step 5: Generate and Verify

1. Run `generate` with `--revision` when revising and `--inputs` listing the sources.
2. When `generate` fails, report the error and preserved run directory, correct the cause, and rerun. Never report success after a failure.
3. Update `tasks.md` with the final status and output paths.

### Step 6: Report

Summarize for the user:

* Published output paths.
* Counts of values written and unresolved items, with the unresolved target names.
* Conflicts, limitations, and any validation gaps.
* Follow-up needed to complete the document.

## Required Protocol

1. Follow every step in order, repeating Steps 2 and 3 until validation passes.
2. Do not describe partially completed work as complete.
3. Keep source and generated document content out of `tasks.md`.
4. Ask the user when evidence conflicts or the intended target of a source fact is ambiguous.

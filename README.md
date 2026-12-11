---
title: docx-copilot
description: Generate and revise DOCX documents from templates and source evidence, with provenance, validation, and review
author: Vinayak
ms.date: 2026-12-10
ms.topic: overview
keywords:
  - docx
  - github copilot
  - document generation
  - provenance
estimated_reading_time: 8
---

docx-copilot populates a DOCX template from one or more source DOCX files, or revises a previously generated document, using a GitHub Copilot custom agent. Every value written to the output is traceable to a source excerpt, and anything the sources do not support is flagged for human review instead of being invented.

## Table of contents

* [How it works](#how-it-works)
* [Prerequisites](#prerequisites)
* [Setup](#setup)
* [Usage](#usage)
* [Workflow](#workflow)
* [Deliverables](#deliverables)
* [Revision mode](#revision-mode)
* [Script reference](#script-reference)
* [Mapping and coverage formats](#mapping-and-coverage-formats)
* [Guarantees and rules](#guarantees-and-rules)
* [Example](#example)
* [Troubleshooting](#troubleshooting)
* [License](#license)

## How it works

The work is split between a language model and a deterministic engine.

* The template defines structure: sections, tables, checkboxes, and editable fields.
* The source documents provide evidence.
* The model performs semantic mapping from source evidence to template targets.
* The rendering engine ([DocXUnravel](https://github.com/Vinayak-G87/DocXUnravel)) applies the edits to the DOCX deterministically.

The model never edits a DOCX directly. It writes a mapping, the scripts validate it and assemble a patch, and only a validated patch is rendered. A candidate document is published only after structural, provenance, and fidelity checks pass.

> [!IMPORTANT]
> Determinism applies to applying a validated patch to its matching document bundle, not to AI mapping or guaranteed visual layout. AI-generated mappings can vary between runs, and automated checks do not certify visual page layout. Review the generated document's layout before use.

## Repository layout

```text
.
├── README.md
├── sources/                         Source documents (evidence)
│   └── sample-source.docx
├── templates/                       Templates to populate
│   └── sample-template.docx
├── skills/
│   └── docx-copilot/
│       ├── SKILL.md                Reusable skill package for gh skill
│       ├── references/
│       │   └── mapping-format.md
│       └── scripts/                CLI wrapper, validation, and structure helpers
│           ├── generate.py
│           ├── native_cli.py
│           ├── structure.py
│           ├── validation.py
│           ├── common.py
│           └── requirements.txt
└── .github/
    ├── agents/
    │   └── docx-copilot.agent.md    DOCX Copilot custom agent
    ├── prompts/
    │   └── docx-copilot.prompt.md   Entry point prompt
```

The following directories and files are created at run time:

| Path                                        | Purpose                                                  |
|---------------------------------------------|----------------------------------------------------------|
| `.venv/`                                    | Python virtual environment holding the `docxunravel` CLI |
| `runs/{date}-{document-name}-{run-number}/` | Working directory for one run (bundles, mapping, patch)  |
| `outputs/`                                  | Published deliverables (configurable)                    |
| `tasks.md`                                  | Durable progress tracking at the workspace root          |

## Prerequisites

* Python 3.11 or later (the setup below uses `python3.12`)
* Git, because `docxunravel` is installed from a GitHub repository
* VS Code with GitHub Copilot, so the `DOCX Copilot` agent and `docx-copilot` prompt are available
* GitHub CLI with `gh skill` support to install the skill

## Setup

### Install the skill

From your project's Git repository, install the published skill for GitHub Copilot:

```bash
gh skill install Vinayak-G87/docx-copilot docx-copilot --agent github-copilot --scope project
```

The command installs the skill under `.agents/skills/docx-copilot/`. It does not install the
separate custom agent or prompt. The skill includes its own workflow and scripts; it requires
Python and DocXUnravel, but not a checkout of this repository.

> [!IMPORTANT]
> Standalone installation requires release `v0.2.0` or later. Release `v0.1.0` contains
> the original repository-dependent instructions.

Set up the installed skill's dependency from the project root:

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r .agents/skills/docx-copilot/scripts/requirements.txt
```

In Copilot Chat, invoke the installed `docx-copilot` skill and provide paths to your template
and source documents. You can also ask Copilot to generate or revise a DOCX from those files.
The `/docx-copilot` prompt described below belongs to this repository's separate prompt file.

### Set up this repository

For the agent and prompt workflow, use a checkout of this repository and run once from its root:

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r skills/docx-copilot/scripts/requirements.txt
```

The scripts locate the `docxunravel` CLI next to the venv interpreter, so you do not need to activate the environment. Always invoke scripts with `.venv/bin/python`.

Verify the install:

```bash
ls .venv/bin/docxunravel
```

## Usage

### From Copilot Chat

In this repository's workspace, run the `docx-copilot` prompt, which hands off to the `DOCX Copilot` agent:

```text
/docx-copilot template=templates/sample-template.docx sources=sources/sample-source.docx
```

Prompt inputs:

| Input          | Required | Description                                                                       |
|----------------|----------|-----------------------------------------------------------------------------------|
| `template`     | Yes      | Path to the template DOCX                                                         |
| `sources`      | Yes      | One or more source DOCX paths                                                     |
| `outputDir`    | No       | Directory for published deliverables. Defaults to `outputs`                       |
| `revisionBase` | No       | Previously generated DOCX to revise. Switches the run to revision mode            |
| `requirements` | No       | Extra instructions, such as sections to focus on or changes to make in a revision |

The agent asks for any missing required input before it starts.

### Direct script use

The scripts can also be run by hand. See the [script reference](#script-reference).

## Workflow

The agent runs these steps in order and repeats mapping and assembly until validation passes.

1. Setup. Read the skill, confirm `.venv/bin/docxunravel` exists, verify the inputs, create the run directory, and add the run to `tasks.md`.
2. Extract. Run `inspect` on the template and each source to produce bundles. Run `preflight` and `outline` on the template bundle to build the authoritative target inventory.
3. Map evidence. Read the source bundles, note candidate values with locators and excerpts, and give every editable target exactly one disposition. Write `mapping.json` and one coverage map per source, then run `coverage`.
4. Assemble and validate. Run `assemble` to write `patch.json` and `sources.json`, then `preview` to review the planned changes.
5. Write the review ledger. Record evidence, values written, unresolved items, conflicts, exclusions, limitations, and verification results in `review.md`.
6. Generate and verify. Run `generate`, which renders a candidate, verifies it, and publishes only on success.
7. Report. Summarize output paths, counts of values written and unresolved, conflicts, limitations, and follow-up work.

### Target dispositions

Every editable target receives exactly one of these dispositions.

| Disposition               | Result                                                        |
|---------------------------|---------------------------------------------------------------|
| Evidence found            | The field is populated and carries provenance                 |
| Explicitly not applicable | Written as `n/a - <reason>`, with a source that states why    |
| Open decision             | Written as `To be decided later`, with a source for the state |
| Evidence missing          | Marked `[REVIEW REQUIRED]` and left unchanged in the document |

### Target types

* Paragraphs and runs
* Table cells and repeatable table rows
* Checkboxes, single-select and multi-select
* Metadata and document properties
* Content controls (blocked from editing)
* Placeholders for unsupported content such as media (left unchanged and logged)

Guidance text, headings, labels, and sample rows are never edited or copied into answers.

## Deliverables

A successful run publishes exactly four files to the output directory.

| File             | Contents                                                              |
|------------------|-----------------------------------------------------------------------|
| `patch.json`     | Edits accepted by the rendering engine                                |
| `sources.json`   | Provenance (`uri`, `locator`, `excerpt`) for every value in the patch |
| `generated.docx` | The populated document                                                |
| `review.md`      | Audit trail for human review                                          |

Provenance is stored beside the patch because the rendering engine accepts only supported edit fields in `patch.json`.

The review ledger is an audit trail and not a copy of the generated document. It records:

* Evidence
* Values written
* Unresolved items
* Conflicts
* Exclusions
* Limitations
* Verification results

## Revision mode

Pass `revisionBase` to revise an earlier output rather than start from the template. The base document becomes the target, and the run produces numbered files so earlier outputs stay intact:

* `patch-r<N>.json`
* `sources-r<N>.json`
* `generated-r<N>.docx`
* `review-r<N>.md`

`N` is the next available revision number. The revised `review-r<N>.md` records the base document path and sha256, the changes applied, and unresolved items.

```text
/docx-copilot template=templates/sample-template.docx sources=sources/sample-source.docx revisionBase=outputs/generated.docx requirements="Update the Pilot cutover status"
```

## Script reference

All commands are subcommands of `generate.py`:

```bash
.venv/bin/python skills/docx-copilot/scripts/generate.py <command>
```

| Command                                                                                                    | Purpose                                                                            |
|------------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------|
| `inspect <docx> <bundle>`                                                                                  | Extract a template, source, or revision base into a bundle and build its inventory |
| `preflight <bundle>`                                                                                       | Summarize editable targets, supported operations, and blockers                     |
| `outline <bundle> [--section S] [--table ID] [--full]`                                                     | List target IDs, current text, and edit modes                                      |
| `coverage <source_bundle> <target_bundle> <coverage.json> [--patch patch.json]`                            | Check that every source unit has a disposition                                     |
| `assemble <target_bundle> <mapping.json> <run_dir> --coverage <source_bundle> <coverage.json>`             | Validate the mapping and write `patch.json` and `sources.json`                     |
| `check` / `preview <bundle> <patch> <sources>`                                                             | Validate without rendering. `preview` also prints the change plan                  |
| `generate <bundle> <patch> <sources> <original.docx> <review.md> <output_dir> [--revision] [--inputs ...]` | Render a candidate, verify it, and publish only on success                         |

Notes:

* `--coverage` is required by `assemble` unless `--skip-coverage` is passed. Skipping must be recorded under Limitations in `review.md`.
* For a revision, run `inspect` on the revision base and use that bundle and document as the target and `original`.
* `generate` refuses to overwrite existing outputs and requires `review.md` to contain every ledger section, plus the base document sha256 for revisions.
* When validation, fidelity, re-extraction, or the unchanged-inputs check fails, `generate` publishes nothing and preserves its run directory.

## Mapping and coverage formats

The authoritative format description is in [mapping-format.md](skills/docx-copilot/references/mapping-format.md). A summary follows.

### mapping.json

Only these top-level keys are allowed: `elements`, `runs`, `operations`, `unresolved`, and `unsupported_edits`.

```json
{
  "elements": {
    "body.t0.r0.c1.p0": {
      "value": "Alex Example",
      "sources": [{"uri": "source.docx", "locator": "body.p1", "excerpt": "Owner is Alex Example."}]
    },
    "body.t0.r1.c1.p0": {"value": "[REVIEW REQUIRED]"}
  },
  "runs": {},
  "operations": [],
  "unresolved": [],
  "unsupported_edits": []
}
```

Supported operations:

* `set_checkbox`
* `repeat_table_rows`
* `insert_after`
* `append_to_cell`
* `delete`

Key rules:

* Every written value carries `sources`. Unresolved values carry none.
* `[REVIEW REQUIRED]` and empty values are omitted from the patch and logged in `sources.json` under `unresolved_fields`.
* `repeat_table_rows` records must be complete. A record that mixes grounded and `[REVIEW REQUIRED]` cells is rejected.
* Blocked targets, such as content controls, cannot be edited.
* `expected` is optional and defaults to the current template text. It guards against editing a stale target.

### Coverage map

One coverage map is written per source bundle. Each source unit listed in `<source bundle>/inventory.json` must be accounted for exactly once, using one of these dispositions:

* `planned` (accepted only before drafting)
* `represented`
* `summarized`
* `retained`
* `excluded`
* `input_gap`
* `conflict`
* `tool_limited`

## Guarantees and rules

* Input files (template, sources, revision base) are never modified.
* Document-specific facts are never invented.
* Relevant source material is never silently dropped.
* Existing outputs are never overwritten.
* Every written value has provenance.
* Validation failures stop rendering, and bypassing validation is not allowed.
* Partial outputs are never published, and partial work is never reported as complete.
* `tasks.md` holds status only, never source or generated content, secrets, or conversation history.
* On success, temporary run artifacts are removed. On failure, the run directory is preserved and its path is reported.

## Example

The repository includes a sample template and source.

Source ([sample-source.docx](sources/sample-source.docx)), "Atlas Migration Brief":

* Project name: Atlas Migration
* Owner: Priya Nair
* A summary paragraph describing a three-phase billing platform migration
* A schedule table with four milestones and their status
* A list of four risks

Template ([sample-template.docx](templates/sample-template.docx)), "Project Summary: AI-Driven DOCX Editing":

1. Overview, with `Project name`, `Owner`, and `Summary` fields
2. Milestones, with a table of milestone, date, and status
3. Risks, with a single risk placeholder

Running the prompt against these two files fills the three overview fields, adds one table row per milestone, and writes the risks into the risk section. The output directory then holds `patch.json`, `sources.json`, `generated.docx`, and `review.md`.

## Troubleshooting

| Symptom                                   | Resolution                                                                                     |
|-------------------------------------------|------------------------------------------------------------------------------------------------|
| `.venv/bin/docxunravel` is missing        | Re-run the [setup](#setup) commands                                                            |
| `pip install` fails on the git dependency | Confirm Git is installed and that you can reach <https://github.com/Vinayak-G87/DocXUnravel>   |
| `coverage` reports errors                 | Account for each source unit exactly once. `drafted` maps must not contain `planned`           |
| `assemble` rejects a table record         | Complete the record or drop it. Do not mix grounded and `[REVIEW REQUIRED]` cells              |
| `generate` refuses to publish             | Read the reported errors, fix the mapping or `review.md`, and rerun. The run directory is kept |
| Output already exists                     | Choose a different `outputDir`, or use revision mode to get numbered `-r<N>` files             |
| Target cannot be edited                   | The target is blocked (for example a content control). Leave it and note it in `review.md`     |

## License

This project is licensed under the [MIT License](LICENSE).

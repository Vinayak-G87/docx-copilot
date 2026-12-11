---
description: 'Generate or revise a DOCX from a template and source documents with provenance and review'
argument-hint: "template=... sources=... [outputDir=outputs] [revisionBase=...] [requirements=...]"
agent: DOCX Copilot
---

# DOCX Copilot

## Inputs

* ${input:template}: (Required) Template DOCX path, for example `templates/sample-template.docx`.
* ${input:sources}: (Required) One or more source DOCX paths, for example `sources/sample-source.docx`.
* ${input:outputDir:outputs}: (Optional, defaults to `outputs`) Directory for published deliverables.
* ${input:revisionBase}: (Optional) Previously generated DOCX to revise. When provided, run in revision mode with this document as the target base.
* ${input:requirements}: (Optional) Extra instructions, such as sections to focus on or changes to make in a revision.

## Requirements

1. Populate the template from the sources, or revise `revisionBase`, following the DOCX Copilot protocol.
2. Do not modify the template, sources, or revision base.
3. Use the user's additional requirements when mapping evidence.

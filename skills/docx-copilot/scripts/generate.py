#!/usr/bin/env python3
"""Command-line entry point for the docx-copilot skill.

Commands run in skill order: inspect -> preflight/outline -> coverage -> assemble ->
check/preview -> generate. Every command prints JSON or text to stdout and exits
non-zero with "ERROR: ..." on stderr when validation fails.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from common import digest, load, write
from native_cli import extract, fidelity_report, render_bundle
from structure import inventory, outline, preflight
from validation import (
    build_mapping,
    checked_preview,
    patch_values,
    reconcile_fidelity,
    validate_coverage,
    validate_sources,
)

REVIEW_HEADINGS = (
    "Evidence", "Values Written", "Unresolved Items", "Conflicts",
    "Exclusions", "Limitations", "Verification Results",
)


def emit(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def inspect(args: argparse.Namespace) -> None:
    bundle = Path(args.bundle)
    extract(Path(args.docx), bundle)
    report = inventory(bundle)
    emit({
        "bundle": str(bundle),
        "sections": len(report["sections"]),
        "paragraphs": len(report["paragraphs"]),
        "tables": len(report["tables"]),
        "controls": len(report["controls"]),
        "units": len(report["units"]),
        "heading_candidates": report["heading_candidates"],
    })


def preflight_command(args: argparse.Namespace) -> None:
    report = preflight(Path(args.bundle))
    emit({
        "fields": len(report["fields"]),
        "editable_fields": sum(1 for field in report["fields"] if field["edit_modes"]),
        "tables": len(report["tables"]),
        "controls": len(report["controls"]),
        "helper_operations": report["helper_operations"],
        "blockers": report["blockers"],
        "authorization": report["authorization"],
    })


def outline_command(args: argparse.Namespace) -> None:
    print("\n".join(outline(preflight(Path(args.bundle)), args.section, args.table, args.full)))


def coverage(args: argparse.Namespace) -> None:
    patch = load(Path(args.patch)) if args.patch else None
    emit(validate_coverage(
        inventory(Path(args.source_bundle)), inventory(Path(args.target_bundle)),
        load(Path(args.mapping)), patch,
    ))


def assemble(args: argparse.Namespace) -> None:
    if not args.coverage and not args.skip_coverage:
        raise ValueError("Provide --coverage SOURCE_BUNDLE MAP for each source or --skip-coverage explicitly")
    bundle, run = Path(args.target_bundle), Path(args.run_dir)
    patch, sources = build_mapping(preflight(bundle), load(Path(args.mapping)))
    links = []
    for source_bundle, mapping in args.coverage or []:
        link = {"source_bundle": str(Path(source_bundle).resolve()),
                "target_bundle": str(bundle.resolve()),
                "mapping": str(Path(mapping).resolve())}
        validate_coverage(inventory(Path(link["source_bundle"])), inventory(bundle), load(Path(mapping)), patch)
        links.append(link)
    sources["coverage"] = links
    validate_sources(patch, sources)
    checked_preview(bundle, patch)
    write(run / "patch.json", patch)
    write(run / "sources.json", sources)
    emit({
        "patch": str(run / "patch.json"), "sources": str(run / "sources.json"),
        "edits": len(patch_values(patch)),
        "unresolved_fields": len(sources["unresolved_fields"]),
        "coverage_links": len(links),
        "coverage_skipped": not links,
    })


def check(args: argparse.Namespace) -> None:
    patch, sources = load(Path(args.patch)), load(Path(args.sources))
    validate_sources(patch, sources)
    preview = checked_preview(Path(args.bundle), patch)
    emit({"valid": True, "preview": preview} if args.preview else {"valid": True})


def _paragraph_texts(profile: dict[str, Any]) -> dict[str, str]:
    texts: dict[str, str] = {}

    def walk(items: list) -> None:
        for item in items:
            if item.get("type") == "paragraph":
                texts[item["id"]] = item.get("text", "")
            elif item.get("type") == "table":
                for row in item.get("rows", []):
                    for cell in row.get("cells", []):
                        walk(cell.get("elements", []))

    walk(profile.get("body", []))
    return texts


def verify_candidate(candidate: Path, patch: dict[str, Any], original_profile: dict[str, Any], scratch: Path) -> dict[str, Any]:
    """Re-extract the rendered document and compare it with the patch intent."""
    rebuilt = scratch / "candidate-bundle"
    extract(candidate, rebuilt)
    profile = load(rebuilt / "profile.json")
    texts, before = _paragraph_texts(profile), _paragraph_texts(original_profile)
    available = Counter(text.strip() for text in texts.values())
    failures: list[str] = []
    checked = 0

    def expect(text: str, where: str) -> None:
        nonlocal checked
        checked += 1
        if available[text.strip()] <= 0:
            failures.append(f"Written value not found after re-extraction: {where}")
        else:
            available[text.strip()] -= 1

    for key, record in patch_values(patch).items():
        writes_text = not key.startswith("operations/") or key.endswith("/element/text") or "/rows/" in key
        if writes_text and isinstance(record["value"], str):
            expect(record["value"], key)
    controls = {identifier: control for control in (profile.get("checkboxes") or {}).get("items", [])
                for identifier in (control.get("id"), control.get("stable_id")) if identifier}
    for number, operation in enumerate(patch.get("operations", [])):
        if operation["op"] == "set_checkbox":
            checked += 1
            control = controls.get(operation["target"])
            if control is None or control.get("checked") != operation["checked"]:
                failures.append(f"Checkbox state mismatch: operations/{number}")
    structural = {"repeat_table_rows", "insert_before", "insert_after", "append_to_cell", "delete"}
    if not any(operation["op"] in structural for operation in patch.get("operations", [])):
        edited = set(patch.get("elements", {})) | set(patch.get("runs", {}))
        for identifier, text in before.items():
            if identifier not in edited and texts.get(identifier) != text:
                failures.append(f"Unedited paragraph changed: {identifier}")
    return {"checked_values": checked, "failures": failures, "passed": not failures}


def _next_names(output: Path, revision: bool) -> tuple[str, str, str, str, str]:
    def names(suffix: str) -> tuple[str, ...]:
        return (f"patch{suffix}.json", f"sources{suffix}.json", f"generated{suffix}.docx", f"review{suffix}.md")

    if not revision:
        found = [name for name in names("") if (output / name).exists()]
        if found:
            raise ValueError(f"Refusing to overwrite existing outputs: {', '.join(found)}; use --revision")
        return ("", *names(""))
    number = 1
    while any((output / name).exists() for name in names(f"-r{number}")):
        number += 1
    return (f"-r{number}", *names(f"-r{number}"))


def generate(args: argparse.Namespace) -> None:
    bundle, original, output = Path(args.bundle), Path(args.original), Path(args.output_dir)
    patch_path, sources_path, review_path = Path(args.patch), Path(args.sources), Path(args.review)
    patch, sources = load(patch_path), load(sources_path)
    review = review_path.read_text(encoding="utf-8")
    missing = [heading for heading in REVIEW_HEADINGS if heading.lower() not in review.lower()]
    if missing:
        raise ValueError(f"review.md is missing required sections: {', '.join(missing)}")
    base_hash = digest(original)
    if args.revision and base_hash not in review:
        raise ValueError("Revision review must record the base document sha256")
    inputs = [original, *(Path(path) for path in args.inputs or [])]
    before = {str(path): digest(path) for path in inputs}
    validate_sources(patch, sources)
    checked_preview(bundle, patch)
    suffix, patch_name, sources_name, docx_name, review_name = _next_names(output, args.revision)

    output.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix=".docx-copilot-run-", dir=output))
    try:
        candidate = scratch / "candidate.docx"
        render_bundle(bundle, patch_path, candidate)
        report = fidelity_report(original, candidate, scratch / "fidelity.json", bundle, patch_path)
        fidelity = {"passed": report.get("passed") is True, "reconciliation": None}
        if not fidelity["passed"]:
            fidelity["reconciliation"] = reconcile_fidelity(load(bundle / "profile.json"), patch, report)
            fidelity["passed"] = fidelity["reconciliation"]["explained"]
        verification = verify_candidate(candidate, patch, load(bundle / "profile.json"), scratch)
        unchanged = all(digest(Path(path)) == value for path, value in before.items())
        if not (fidelity["passed"] and verification["passed"] and unchanged):
            emit({"published": False, "run_directory": str(scratch), "inputs_unchanged": unchanged,
                  "fidelity": fidelity, "verification": verification})
            sys.exit(f"ERROR: verification failed; run directory preserved at {scratch}")
        for source, name in ((patch_path, patch_name), (sources_path, sources_name),
                             (candidate, docx_name), (review_path, review_name)):
            if (output / name).exists():
                raise ValueError(f"Refusing to overwrite {output / name}")
        for source, name in ((patch_path, patch_name), (sources_path, sources_name),
                             (candidate, docx_name), (review_path, review_name)):
            shutil.copyfile(source, output / name)
    except ValueError:
        print(f"Run directory preserved at {scratch}", file=sys.stderr)
        raise
    shutil.rmtree(scratch)
    emit({
        "published": True, "revision": suffix or None, "base_sha256": base_hash,
        "outputs": [str(output / name) for name in (patch_name, sources_name, docx_name, review_name)],
        "generated_sha256": digest(output / docx_name),
        "fidelity": fidelity, "verification": verification, "inputs_unchanged": True,
    })


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = root.add_subparsers(dest="command", required=True)

    command = commands.add_parser("inspect", help="Extract a DOCX into a bundle and build its structure inventory")
    command.add_argument("docx")
    command.add_argument("bundle")
    command.set_defaults(run=inspect)

    command = commands.add_parser("preflight", help="Cache editable targets, capabilities, and blockers")
    command.add_argument("bundle")
    command.set_defaults(run=preflight_command)

    command = commands.add_parser("outline", help="Print editable targets by section or table")
    command.add_argument("bundle")
    command.add_argument("--section")
    command.add_argument("--table")
    command.add_argument("--full", action="store_true")
    command.set_defaults(run=outline_command)

    command = commands.add_parser("coverage", help="Validate source-accounting coverage and target mappings")
    command.add_argument("source_bundle")
    command.add_argument("target_bundle")
    command.add_argument("mapping")
    command.add_argument("--patch", help="Validate a drafted patch instead of planning")
    command.set_defaults(run=coverage)

    command = commands.add_parser("assemble", help="Validate mapping.json and write patch.json and sources.json")
    command.add_argument("target_bundle")
    command.add_argument("mapping")
    command.add_argument("run_dir")
    command.add_argument("--coverage", nargs=2, action="append", metavar=("SOURCE_BUNDLE", "COVERAGE_MAP"))
    command.add_argument("--skip-coverage", action="store_true", help="Record that source coverage was not validated")
    command.set_defaults(run=assemble)

    for name, helptext, preview in (("check", "Validate patch and provenance without rendering", False),
                                    ("preview", "Validate and display pending document changes", True)):
        command = commands.add_parser(name, help=helptext)
        command.add_argument("bundle")
        command.add_argument("patch")
        command.add_argument("sources")
        command.set_defaults(run=check, preview=preview)

    command = commands.add_parser("generate", help="Render, verify, and publish deliverables")
    command.add_argument("bundle", help="Bundle extracted from the template or revision base")
    command.add_argument("patch")
    command.add_argument("sources")
    command.add_argument("original", help="DOCX the bundle was extracted from")
    command.add_argument("review", help="Completed review.md")
    command.add_argument("output_dir")
    command.add_argument("--revision", action="store_true", help="Publish as patch-r<N>/generated-r<N>/review-r<N>")
    command.add_argument("--inputs", nargs="*", help="Additional input files that must remain unchanged")
    command.set_defaults(run=generate)
    return root


def main() -> None:
    args = parser().parse_args()
    try:
        args.run(args)
    except (ValueError, OSError, KeyError) as error:
        sys.exit(f"ERROR: {error}")


if __name__ == "__main__":
    main()

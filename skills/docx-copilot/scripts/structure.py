from __future__ import annotations
 
import json
import re
from importlib.metadata import version
from pathlib import Path
from typing import Any
 
from common import digest, load, write
 
 
def clip(text: Any, limit: int = 100) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 3] + "..."
 
 
def outline(report: dict[str, Any], section: str | None = None, table: str | None = None, full: bool = False) -> list[str]:
    """Compact, filterable view of answer targets so large JSON stays out of terminal output."""
    controls: dict[str, list] = {}
    for control in report.get("controls", []) or []:
        controls.setdefault(control.get("owner_paragraph"), []).append(control)
    tables = {entry["id"]: entry for entry in report["tables"]}
    lines: list[str] = []
 
    def path_of(context: dict | None) -> list[str]:
        context = context or {}
        return context.get("heading_path") or [context.get("section") or "Document control"]
 
    def emit(field: dict[str, Any], prefix: str = "") -> None:
        modes = ",".join(field["edit_modes"]) or "blocked:" + ",".join(field["blockers"])
        runs = f" runs={len(field['runs'])}" if len(field["runs"]) > 1 else ""
        style = field.get("style")
        style_tag = f" ({style})" if style and style != "Normal" else ""
        lines.append(f"  {field['id'][len(prefix):]} [{modes}]{style_tag}{runs} {json.dumps(clip(field['expected'], 10**9 if full else 100), ensure_ascii=False)}")
        # Merged cells expose checkboxes under alias IDs, not only the canonical field ID.
        for alias in field.get("aliases", [field["id"]]):
            for control in controls.get(alias, []):
                lines.append(f"    checkbox {control['id']} checked={control.get('checked')}")
 
    if table is not None:
        if table not in tables:
            raise ValueError(f"Unknown table: {table}")
        lines.append(f"TABLE {table} rows={tables[table]['rows']} in {' > '.join(path_of(tables[table].get('context')))}")
        for index in range(tables[table]["rows"]):
            prefix = f"{table}.r{index}."
            lines.append(f"row {index}")
            for field in report["fields"]:
                if field["id"].startswith(prefix):
                    emit(field, prefix)
        return lines
    heading, shown = None, set()
    for field in report["fields"]:
        path = path_of(field.get("context"))
        if section is not None and not any(section.lower() in title.lower() for title in path):
            continue
        if " > ".join(path) != heading:
            heading = " > ".join(path)
            lines.append(f"## {heading}")
        owner = re.match(r"^(.*?\.t\d+)\.r\d+\.", field["id"])
        if owner:
            if owner.group(1) not in shown:
                shown.add(owner.group(1))
                lines.append(f"  TABLE {owner.group(1)} rows={tables.get(owner.group(1), {}).get('rows', '?')} (outline --table {owner.group(1)})")
            if not full:
                continue
        emit(field)
    return lines
 
 
def profile_controls(profile: dict[str, Any]) -> list[dict[str, Any]]:
    checkbox_data = profile.get("checkboxes") or {}
    controls = checkbox_data.get("items", []) if isinstance(checkbox_data, dict) else checkbox_data
    if controls is None:
        return []
    if not isinstance(controls, list):
        raise ValueError("Profile checkbox controls must be an array")
    return controls
 
 
def build_inventory(profile: dict[str, Any]) -> dict[str, Any]:
    body = profile.get("body", [])
    native_levels = [
        int(entry["style"].split()[-1]) for entry in body
        if re.fullmatch(r"Heading \d+", str(entry.get("style", "")))
    ]
    baseline = min(native_levels, default=1)
    roots, root_native = [], None
    for position, entry in enumerate(body):
        native = re.fullmatch(r"Heading (\d+)", str(entry.get("style", "")))
        number = re.match(r"^(\d+(?:\.\d+)*)\.?\s+\S", entry.get("text", "").strip())
        title_root = entry.get("style") == "Title" and number and "." not in number.group(1)
        native_root = native and int(native.group(1)) == baseline and (
            baseline == 1 or (number and "." not in number.group(1)) or root_native == baseline
        )
        if title_root or native_root:
            roots.append((position, entry["id"]))
            root_native = int(native.group(1)) if native else None
    root_bases = {}
    for number, (position, identifier) in enumerate(roots):
        end = roots[number + 1][0] if number + 1 < len(roots) else len(body)
        children = [int(entry["style"].split()[-1]) for entry in body[position + 1:end]
                    if re.fullmatch(r"Heading \d+", str(entry.get("style", "")))]
        root_bases[identifier] = min(children, default=baseline + 1) - 1
    sections, paragraphs, tables, units, candidates = [], [], [], [], []
    physical, table_seen = {}, set()
 
    def consume(elements: list, inherited: list) -> None:
        stack = list(inherited)
        for entry in elements:
            kind, identifier = entry.get("type"), entry.get("id")
            if kind == "paragraph":
                text, style = entry.get("text", ""), str(entry.get("style", ""))
                locator = entry.get("locator", {})
                key = (locator.get("part"), locator.get("xpath"))
                if None in key:
                    raise ValueError(f"Missing inventory locator: {identifier}")
                if key in physical:
                    physical[key]["aliases"].append(identifier)
                    continue
                native = re.fullmatch(r"Heading (\d+)", style)
                number = re.match(r"^(\d+(?:\.\d+)*)\.?\s+\S", text.strip())
                root = identifier in root_bases
                level = None
                if root:
                    level = 1
                elif native:
                    native_level = int(native.group(1))
                    root_number = re.match(r"^(\d+)\.?\s", stack[0]["title"]) if stack else None
                    if number and root_number and number.group(1).startswith(root_number.group(1) + "."):
                        level = len(number.group(1).split("."))
                    else:
                        while len(stack) > 1 and stack[-1]["anchor_native"] >= native_level:
                            stack.pop()
                        level = max(1, stack[-1]["level"] + native_level - stack[-1]["anchor_native"]) if stack else max(1, native_level - baseline + 1)
                if level is not None and text.strip():
                    while stack and stack[-1]["level"] >= level:
                        stack.pop()
                    section = {"id": identifier, "title": text.strip(), "style": style,
                               "level": level, "native_level": int(native.group(1)) if native else None,
                               "anchor_native": root_bases[identifier] if root else int(native.group(1)),
                               "parent": stack[-1]["id"] if stack else None,
                               "detection": "heading_style" if native else "numbered_title"}
                    sections.append(section)
                    stack.append(section)
                    units.append({"id": f"section:{identifier}", "kind": "section", "source_id": identifier})
                elif text.strip() and len(text) <= 160 and re.match(r"^\d+(?:\.\d+)*\.?\s+\S", text.strip()):
                    candidates.append({"id": identifier, "text": text, "reason": "Numbered non-heading: coordinator must classify, not silently infer hierarchy."})
                record = {"id": identifier, "aliases": [identifier], "text": text, "style": style,
                          "section_path": [section["id"] for section in stack], "locator": locator,
                          "unsupported_edit_structures": entry.get("unsupported_edit_structures", [])}
                paragraphs.append(record)
                physical[key] = record
                nontext = [structure for structure in record["unsupported_edit_structures"] if any(token in structure.lower() for token in ("drawing", "pict", "textbox"))]
                if nontext:
                    units.append({"id": f"nontext:{identifier}", "kind": "nontext", "source_id": identifier, "structures": nontext})
            elif kind == "table":
                locator = entry.get("locator", {})
                key = (locator.get("part"), locator.get("xpath"))
                if key in table_seen:
                    continue
                table_seen.add(key)
                table = {"id": identifier, "section_path": [section["id"] for section in stack], "rows": []}
                tables.append(table)
                for number, row in enumerate(entry.get("rows", [])):
                    cells = []
                    for cell in row.get("cells", []):
                        cells.append({"id": cell["id"], "text": cell.get("text", ""),
                                      "locator": cell.get("locator"),
                                      "duplicate_merged_cell": cell.get("duplicate_merged_cell", False)})
                        consume(cell.get("elements", []), stack)
                    unit_id = f"row:{identifier}:{number}"
                    table["rows"].append({"unit_id": unit_id, "index": number, "cells": cells})
                    units.append({"id": unit_id, "kind": "table_row", "source_id": identifier, "row_index": number})
 
    consume(body, [])
    if any(entry["text"].strip() and not entry["section_path"] for entry in paragraphs):
        units.insert(0, {"id": "preamble", "kind": "preamble", "source_id": None})
    return {"schema_version": "1", "source": profile.get("source"), "contract": profile.get("patch_contract"),
            "sections": sections, "paragraphs": paragraphs, "tables": tables, "units": units,
            "controls": profile_controls(profile),
            "assets": profile.get("assets", []),
            "heading_candidates": candidates,
            "limits": "Deterministic structure, not business-fact extraction, source entailment or visible-layout certification."}
 
 
def inventory(bundle: Path, refresh: bool = False) -> dict[str, Any]:
    report = build_inventory(load(bundle / "profile.json"))
    report["profile_file_sha256"] = digest(bundle / "profile.json")
    path = bundle / "inventory.json"
    if path.exists():
        previous = load(path)
        if previous != report:
            if not refresh or previous.get("profile_file_sha256") != report["profile_file_sha256"]:
                raise ValueError("Inventory is stale; --refresh is allowed only for the unchanged frozen profile")
            backup = bundle / f"inventory-{digest(path)[:12]}.json"
            if backup.exists():
                if load(backup) != previous:
                    raise ValueError("Inventory backup collision")
                path.unlink()
            else:
                path.rename(backup)
            write(path, report)
    else:
        write(path, report)
    return report
 
 
def preflight(bundle: Path) -> dict[str, Any]:
    profile_path = bundle / "profile.json"
    profile = load(profile_path)
    docxunravel_version = version("docxunravel")
    path = bundle / "preflight.json"
    profile_hash = digest(profile_path)
    if path.exists():
        report = load(path)
        if report.get("profile_file_sha256") != profile_hash or report.get("docxunravel_version") != docxunravel_version:
            raise ValueError("Preflight is stale; do not reuse a modified profile or tool version")
        return report
    paragraphs, tables, contexts = {}, {}, {}
 
    def collect(value: Any, context: dict[str, Any] | None = None) -> None:
        if isinstance(value, dict):
            if value.get("type") == "paragraph" and value.get("id"):
                paragraphs[value["id"]] = value
                contexts[value["id"]] = context
            elif value.get("type") == "table" and value.get("id"):
                tables[value["id"]] = value
                contexts[value["id"]] = context
            for child in value.values():
                collect(child, context)
        elif isinstance(value, list):
            for child in value:
                collect(child, context)
 
    collect(profile)
    structure = build_inventory(profile)
    section_index = {section["id"]: section for section in structure["sections"]}
    for entry in structure["paragraphs"]:
        path_sections = [section_index[identifier] for identifier in entry["section_path"]]
        context = {"section": path_sections[0]["title"] if path_sections else "Document control",
                   "subsection": path_sections[1]["title"] if len(path_sections) > 1 else None,
                   "heading_path": [section["title"] for section in path_sections]}
        for alias in entry["aliases"]:
            contexts[alias] = context
    for entry in structure["tables"]:
        path_sections = [section_index[identifier] for identifier in entry["section_path"]]
        contexts[entry["id"]] = {"section": path_sections[0]["title"] if path_sections else "Document control",
                                 "subsection": path_sections[1]["title"] if len(path_sections) > 1 else None,
                                 "heading_path": [section["title"] for section in path_sections]}
    groups = {}
    for identifier, paragraph in paragraphs.items():
        locator = paragraph.get("locator", {})
        key = (locator.get("part"), locator.get("xpath"))
        if None in key:
            raise ValueError(f"Missing physical locator: {identifier}")
        groups.setdefault(key, []).append(identifier)
    fields = []
    for aliases in groups.values():
        entry = paragraphs[aliases[0]]
        if len({paragraphs[identifier]["text"] for identifier in aliases}) != 1:
            raise ValueError(f"Conflicting physical aliases: {aliases}")
        blockers = list(entry.get("unsupported_edit_structures", []))
        if entry.get("has_revisions"):
            blockers.append("tracked_revisions")
        modes = [] if blockers else ["runs"]
        if not blockers and not entry.get("has_mixed_run_formatting"):
            modes.insert(0, "paragraph")
        fields.append({
            "id": aliases[0], "aliases": aliases, "expected": entry["text"],
            "style": entry.get("style"), "locator": entry["locator"],
            "context": contexts.get(aliases[0]),
            "edit_modes": modes, "blockers": blockers,
            "runs": [{key: run.get(key) for key in ("index", "text")} for run in entry.get("runs", [])],
        })
    controls = profile_controls(profile)
    report = {
        "docxunravel_version": docxunravel_version, "contract": profile["patch_contract"],
        "profile_file_sha256": profile_hash, "capabilities": profile.get("capabilities", {}),
        "helper_operations": ["set_checkbox", "insert_before", "insert_after", "append_to_cell", "repeat_table_rows", "delete"],
        "fields": fields, "controls": controls,
        "tables": [{"id": entry["id"], "rows": len(entry.get("rows", [])), "context": contexts.get(entry["id"])} for entry in tables.values()],
        "blockers": [{"id": field["id"], "reasons": field["blockers"]} for field in fields if field["blockers"]],
        "visibility": "Not certified by the profile; do not infer hidden state from style names.",
        "authorization": "Edit modes describe tool support, not permission to change headings, labels or another task's fields.",
    }
    write(path, report)
    return report
 
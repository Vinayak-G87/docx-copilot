from __future__ import annotations
 
import re
from pathlib import Path
from typing import Any
 
from common import load
from native_cli import preview_patch
from structure import inventory, preflight
 
REVIEW_MARKER = "[REVIEW REQUIRED]"
DOCUMENT_COMMENTARY = re.compile(
    r"\b(?:kb-grounded|this sad is|this draft applies|the source pre-assessment|"
    r"the supplied (?:kb|knowledge base)|(?:i|we) (?:infer|assume|think)|"
    r"no [^.\n]* (?:fabricated|is asserted|are inferred))\b",
    re.IGNORECASE,
)
 
 
def patch_values(patch: dict[str, Any]) -> dict[str, dict[str, Any]]:
    unknown = set(patch) - {"contract", "elements", "runs", "operations"}
    if unknown or not isinstance(patch.get("contract"), dict):
        raise ValueError("Patch must contain only its contract and supported edits")
    values = {}
    elements = patch.get("elements", {})
    runs = patch.get("runs", {})
    operations = patch.get("operations", [])
    if not isinstance(elements, dict) or not isinstance(runs, dict) or not isinstance(operations, list):
        raise ValueError("elements/runs must be objects and operations an array")
    for element_id, edit in elements.items():
        if not isinstance(edit, dict) or set(edit) - {"expected", "value", "format_policy"}:
            raise ValueError(f"Unsupported paragraph edit fields: {element_id}")
        if not isinstance(edit.get("expected"), str):
            raise ValueError(f"Expected original text is required: {element_id}")
        values[f"elements/{element_id}"] = {"value": edit.get("value"), "element": element_id}
    for element_id, edits in runs.items():
        if not isinstance(edits, list):
            raise ValueError(f"Run edits must be an array: {element_id}")
        for edit in edits:
            if not isinstance(edit, dict) or set(edit) != {"index", "expected", "value"}:
                raise ValueError(f"Unsupported run edits: {element_id}")
            if not isinstance(edit["expected"], str):
                raise ValueError(f"Expected original run text is required: {element_id}")
            values[f"runs/{element_id}/{edit['index']}"] = {"value": edit["value"], "element": element_id}
    for number, operation in enumerate(operations):
        if not isinstance(operation, dict):
            raise ValueError("Each operation must be an object")
        name, target = operation.get("op"), operation.get("target")
        if not isinstance(target, str) or not target.strip():
            raise ValueError(f"Operation {number} requires a non-empty string target")
        allowed = {"op", "target"}
        if name == "set_checkbox":
            allowed |= {"checked", "expected"}
            if not isinstance(operation.get("checked"), bool) or not isinstance(operation.get("expected"), bool):
                raise ValueError("Checkbox edits require Boolean checked and expected states")
            values[f"operations/{number}/checked"] = {"value": operation["checked"], "element": target}
        elif name in {"insert_before", "insert_after", "append_to_cell"}:
            allowed.add("element")
            element = operation.get("element")
            if not isinstance(element, dict) or element.get("type") != "paragraph" or set(element) - {"type", "text", "style"}:
                raise ValueError("Helper insertions support paragraph type/text/style only")
            values[f"operations/{number}/element/text"] = {"value": element.get("text"), "element": target}
        elif name == "repeat_table_rows":
            allowed |= {"template_row", "row_targets", "rows", "empty_policy"}
            rows, template_row, row_targets = operation.get("rows"), operation.get("template_row"), operation.get("row_targets")
            if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
                raise ValueError("Repeated rows must be an array of objects")
            if not isinstance(template_row, int) or isinstance(template_row, bool) or template_row < 0:
                raise ValueError("Repeated rows require a non-negative integer template_row")
            if not isinstance(row_targets, dict) or not row_targets:
                raise ValueError("Repeated rows require a non-empty row_targets object")
            if any(not isinstance(field, str) or not field or "/" in field or "~" in field for field in row_targets):
                raise ValueError("Repeated-row field names must be non-empty and cannot contain '/' or '~'")
            if any(not isinstance(cell, str) or not cell.strip() for cell in row_targets.values()):
                raise ValueError("Repeated-row targets must be non-empty strings")
            expected_fields = set(row_targets)
            for row_number, row in enumerate(rows):
                if set(row) != expected_fields:
                    raise ValueError(f"Repeated row {row_number} fields must match row_targets exactly")
                for field, value in row.items():
                    values[f"operations/{number}/rows/{row_number}/{field}"] = {"value": value, "element": target}
        elif name == "delete":
            values[f"operations/{number}"] = {"value": "delete", "element": target}
        else:
            raise ValueError(f"Unsupported helper operation: {name}")
        if set(operation) - allowed:
            raise ValueError(f"Metadata or unknown fields inside operation {number}")
    for key, record in values.items():
        value = record["value"]
        if not isinstance(value, (str, bool)):
            raise ValueError(f"Edit value must be text or a checkbox state: {key}")
        if isinstance(value, str) and value in (REVIEW_MARKER, ""):
            raise ValueError(f"Unresolved values must be omitted so the template remains unchanged: {key}")
        if isinstance(value, str) and DOCUMENT_COMMENTARY.search(value):
            raise ValueError(f"Drafting commentary in document field {key}")
    return values
 
 
def validate_references(key: str, value: Any, record: Any) -> None:
    """Check provenance structure and correspondence, never factual entailment."""
    if not isinstance(record, dict) or record.get("value") != value:
        raise ValueError(f"Sources value differs from patch: {key}")
    references = record.get("sources")
    if not isinstance(references, list):
        raise ValueError(f"Sources must be an array: {key}")
    if record.get("status") == "review_required":
        if value not in (REVIEW_MARKER, "", False) or references:
            raise ValueError(f"Review fields must be markers or cleared selections: {key}")
    elif record.get("status") == "grounded" and references:
        for reference in references:
            if not isinstance(reference, dict) or any(
                not isinstance(reference.get(name), str) or not reference[name].strip()
                for name in ("uri", "locator", "excerpt")
            ):
                raise ValueError(f"Source requires uri, locator, excerpt: {key}")
    else:
        raise ValueError(f"Grounded fields require supporting sources: {key}")
 
 
def validate_sources(patch: dict[str, Any], sources: dict[str, Any]) -> None:
    """Require provenance coverage; factual support is independently reviewed."""
    values = patch_values(patch)
    if sources.get("contract") != patch["contract"]:
        raise ValueError("Sources contract does not match patch")
    coverage_links = sources.get("coverage", [])
    if not isinstance(coverage_links, list):
        raise ValueError("Source coverage links must be an array")
    for link in coverage_links:
        if not isinstance(link, dict) or set(link) != {"source_bundle", "target_bundle", "mapping"}:
            raise ValueError("Each coverage link requires source_bundle, target_bundle and mapping")
        target = inventory(Path(link["target_bundle"]))
        if target["contract"] != patch["contract"]:
            raise ValueError("Coverage destination does not match the patch contract")
        validate_coverage(inventory(Path(link["source_bundle"])), target, load(Path(link["mapping"])), patch)
    records = sources.get("values")
    if not isinstance(records, dict) or set(records) != set(values):
        raise ValueError("Sources must cover every edit exactly once")
    for key, record in values.items():
        validate_references(key, record["value"], records[key])
    for key in ("unresolved", "unsupported_edits"):
        if not isinstance(sources.get(key, []), list):
            raise ValueError(f"Sources {key} must be an array")
    unresolved_fields = sources.get("unresolved_fields", [])
    if not isinstance(unresolved_fields, list) or any(
        not isinstance(field, dict)
        or any(not isinstance(field.get(name), str) for name in ("target", "expected", "reason"))
        for field in unresolved_fields
    ):
        raise ValueError("Sources unresolved_fields must contain target, expected and reason strings")
 
 
def provenance(value: Any, sources: Any) -> dict[str, Any]:
    if not isinstance(sources, list):
        raise ValueError("sources must be an array")
    if value == REVIEW_MARKER or (value in ("", False) and not sources):
        return {"value": value, "status": "review_required", "sources": []}
    return {"value": value, "status": "grounded", "sources": sources}
 
 
def unresolved_field(target: str, expected: str) -> dict[str, str]:
    return {"target": target, "expected": expected, "reason": "No grounded value; template content left unchanged."}
 
 
def build_mapping(report: dict[str, Any], mapping: dict[str, Any]) -> tuple[dict, dict]:
    """Split one mapping with inline sources into a patch and provenance."""
    unknown = set(mapping) - {"elements", "runs", "operations", "unresolved", "unsupported_edits"}
    if unknown:
        raise ValueError(f"Unsupported mapping keys: {', '.join(sorted(unknown))}")
    fields = {alias: field for field in report["fields"] for alias in field["aliases"]}
    controls = {}
    for control in report.get("controls", []) or []:
        for key in ("id", "stable_id"):
            if control.get(key):
                controls[control[key]] = control
    patch = {"contract": report["contract"], "elements": {}, "runs": {}, "operations": []}
    records = {}
    unresolved_fields = []
    for element_id, entry in mapping.get("elements", {}).items():
        if not isinstance(entry, dict) or set(entry) - {"value", "expected", "format_policy", "sources"}:
            raise ValueError(f"Unsupported paragraph mapping: {element_id}")
        if element_id not in fields:
            raise ValueError(f"Unknown paragraph target: {element_id}")
        edit = {"expected": entry.get("expected", fields[element_id]["expected"]), "value": entry.get("value")}
        value_sources = entry.get("sources", [])
        if edit["value"] in (REVIEW_MARKER, ""):
            if value_sources:
                raise ValueError(f"Unresolved paragraph must not include sources: {element_id}")
            unresolved_fields.append(unresolved_field(element_id, fields[element_id]["expected"]))
            continue
        value_provenance = provenance(edit["value"], value_sources)
        if "format_policy" in entry:
            edit["format_policy"] = entry["format_policy"]
        patch["elements"][element_id] = edit
        records[f"elements/{element_id}"] = value_provenance
    for element_id, edits in mapping.get("runs", {}).items():
        if element_id not in fields or not isinstance(edits, list):
            raise ValueError(f"Unknown run target or invalid run edits: {element_id}")
        texts = {run["index"]: run["text"] for run in fields[element_id]["runs"]}
        patch["runs"][element_id] = []
        for entry in edits:
            if not isinstance(entry, dict) or set(entry) - {"index", "value", "expected", "sources"}:
                raise ValueError(f"Unsupported run mapping: {element_id}")
            index = entry.get("index")
            if index not in texts and "expected" not in entry:
                raise ValueError(f"Unknown run {index} in {element_id}")
            if entry.get("value") in (REVIEW_MARKER, ""):
                if entry.get("sources", []):
                    raise ValueError(f"Unresolved run must not include sources: {element_id}/{index}")
                unresolved_fields.append(unresolved_field(
                    f"{element_id}.run{index}", texts.get(index, entry.get("expected", ""))
                ))
                continue
            value_provenance = provenance(entry.get("value"), entry.get("sources", []))
            patch["runs"][element_id].append({"index": index, "expected": entry.get("expected", texts.get(index)), "value": entry.get("value")})
            records[f"runs/{element_id}/{index}"] = value_provenance
        if not patch["runs"][element_id]:
            del patch["runs"][element_id]
    for number, entry in enumerate(mapping.get("operations", [])):
        if not isinstance(entry, dict):
            raise ValueError("Each operation must be an object")
        operation = {key: value for key, value in entry.items() if key not in ("sources", "row_sources")}
        sources, name = entry.get("sources", []), operation.get("op")
        target = operation.get("target")
        if not isinstance(target, str) or not target.strip():
            raise ValueError(f"Operation {number} requires a non-empty string target")
        if name == "set_checkbox":
            if not isinstance(operation.get("checked"), bool):
                raise ValueError("Checkbox edits require a Boolean checked state")
            if target not in controls:
                raise ValueError(f"Unknown checkbox target: {target}")
            current_state = controls[target].get("checked")
            if not isinstance(current_state, bool):
                raise ValueError(f"Checkbox target has no Boolean current state: {target}")
            if "expected" not in operation:
                operation["expected"] = current_state
            elif not isinstance(operation["expected"], bool):
                raise ValueError("Checkbox edits require a Boolean expected state")
        if name == "repeat_table_rows":
            rows = operation.get("rows")
            if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
                raise ValueError("Repeated rows must be an array of objects")
            row_sources = entry.get("row_sources", [None] * len(rows))
            if not isinstance(row_sources, list) or len(row_sources) != len(rows):
                raise ValueError(f"row_sources must match rows in operation {number}")
            row_targets = operation.get("row_targets", {})
            kept_rows = []
            for row_number, (row, override) in enumerate(zip(rows, row_sources)):
                if set(row) - set(row_targets):
                    raise ValueError(f"Repeated row {row_number} contains a field without a row target")
                kept_row, row_records = {}, {}
                unresolved_cells = []
                kept_row_index = len(kept_rows)
                for field, relative_target in row_targets.items():
                    value = row.get(field, REVIEW_MARKER)
                    cell_id = f"{target}.r{operation.get('template_row')}.{relative_target}"
                    if value in (REVIEW_MARKER, ""):
                        template_field = fields.get(cell_id)
                        if template_field is None:
                            raise ValueError(f"Repeated-row target is not in the template profile: {cell_id}")
                        unresolved_fields.append(unresolved_field(
                            f"{cell_id} (record {row_number + 1})", template_field["expected"]
                        ))
                        unresolved_cells.append(field)
                        continue
                    if not isinstance(value, str):
                        raise ValueError(f"Repeated-row values must be strings: {cell_id}")
                    kept_row[field] = value
                    value_sources = sources if override is None else override
                    row_records[field] = provenance(value, value_sources)
                if unresolved_cells:
                    if row_records:
                        raise ValueError(
                            f"Repeated row {row_number + 1} has grounded and unresolved cells "
                            f"({', '.join(unresolved_cells)}); complete or exclude the record explicitly"
                        )
                    continue
                kept_rows.append(kept_row)
                for field, record in row_records.items():
                    records[f"operations/{number}/rows/{kept_row_index}/{field}"] = record
            if kept_rows:
                operation["rows"] = kept_rows
                patch["operations"].append(operation)
        elif name == "set_checkbox":
            operation_index = len(patch["operations"])
            patch["operations"].append(operation)
            records[f"operations/{operation_index}/checked"] = provenance(operation["checked"], sources)
        elif name in {"insert_before", "insert_after", "append_to_cell"}:
            element = operation.get("element")
            value = element.get("text") if isinstance(element, dict) else None
            if value in (REVIEW_MARKER, ""):
                if sources:
                    raise ValueError(f"Unresolved insertion must not include sources: {target}")
                unresolved_fields.append(unresolved_field(target, fields.get(target, {}).get("expected", "")))
                continue
            operation_index = len(patch["operations"])
            patch["operations"].append(operation)
            records[f"operations/{operation_index}/element/text"] = provenance(value, sources)
        elif name == "delete":
            operation_index = len(patch["operations"])
            patch["operations"].append(operation)
            records[f"operations/{operation_index}"] = provenance("delete", sources)
        else:
            raise ValueError(f"Unsupported helper operation: {name}")
    references = {"contract": report["contract"], "values": records,
                  "unresolved": mapping.get("unresolved", []), "unresolved_fields": unresolved_fields,
                  "unsupported_edits": mapping.get("unsupported_edits", [])}
    validate_sources(patch, references)
    return patch, references
 
 
def validate_coverage(source: dict[str, Any], target: dict[str, Any], mapping: dict[str, Any], patch: dict[str, Any] | None = None) -> dict[str, Any]:
    if mapping.get("source_profile_sha256") != source["profile_file_sha256"] or mapping.get("target_profile_sha256") != target["profile_file_sha256"]:
        raise ValueError("Coverage map does not match its source/target profiles")
    allowed = {"planned", "represented", "summarized", "retained", "excluded", "input_gap", "conflict", "tool_limited"}
    required = {unit["id"] for unit in source["units"]}
    target_entries = {entry["id"]: entry for entry in target["paragraphs"] + target["tables"]}
    controls = {entry["id"]: entry for entry in target.get("controls", []) or []}
    targets = set(target_entries) | set(controls)
    target_aliases = {alias: entry["id"] for entry in target["paragraphs"] for alias in entry["aliases"]}
    seen, dispositions = set(), {}
    edit_values = patch_values(patch) if patch is not None else None
    entries = mapping.get("mappings")
    if not isinstance(entries, list):
        raise ValueError("Coverage map requires a mappings array")
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Each coverage entry must be an object")
        units, destination = entry.get("source_units"), entry.get("target_ids", [])
        disposition, reason = entry.get("disposition"), entry.get("reason")
        if not isinstance(units, list) or not units or not all(isinstance(unit, str) for unit in units):
            raise ValueError("Each coverage entry must identify source units")
        if len(set(units)) != len(units) or set(units) - required or seen & set(units):
            raise ValueError("Unknown or duplicate source units in coverage map")
        if disposition not in allowed or not isinstance(reason, str) or not reason.strip():
            raise ValueError("Coverage disposition and concise reason are required")
        if not isinstance(destination, list) or any(identifier not in targets or target_aliases.get(identifier, identifier) != identifier for identifier in destination):
            raise ValueError("Coverage destinations must be canonical target IDs")
        if disposition != "excluded" and not destination:
            raise ValueError("Non-excluded source units require target destinations")
        if patch is not None and disposition == "planned":
            raise ValueError("Drafted coverage still contains planned, undelivered units")
        if edit_values is not None and disposition in {"represented", "summarized"}:
            keys = entry.get("edit_keys")
            if not isinstance(keys, list) or not keys or any(key not in edit_values for key in keys):
                raise ValueError("Represented/summarized coverage must reference actual patch values")
            for key in keys:
                owner = edit_values[key]["element"]
                paragraph_owner = controls.get(owner, {}).get("owner_paragraph", owner)
                paragraph_owner = target_aliases.get(paragraph_owner, paragraph_owner)
                context = target_entries.get(paragraph_owner, {}).get("section_path", [])
                if owner not in destination and paragraph_owner not in destination and not set(context) & set(destination) and not any(str(owner).startswith(identifier + ".") for identifier in destination):
                    raise ValueError("Coverage patch value is outside its stated target destination")
        seen.update(units)
        dispositions[disposition] = dispositions.get(disposition, 0) + len(units)
    missing = sorted(required - seen)
    if missing:
        raise ValueError(f"Unaccounted source coverage units ({len(missing)}): {', '.join(missing[:8])}")
    return {"accounted_units": len(seen), "total_units": len(required), "dispositions": dispositions,
            "stage": "drafted" if patch is not None else "planning",
            "semantic_completeness": "Not certified: Copilot and the independent reviewer must assess fact preservation and justified exclusions."}
 
 
def checked_preview(bundle: Path, patch: dict[str, Any]) -> dict[str, Any]:
    patch_values(patch)
    report = preflight(bundle)
    aliases = {alias: field["id"] for field in report["fields"] for alias in field["aliases"]}
    paragraph_ids = set(aliases)
    table_rows = {table["id"]: table["rows"] for table in report["tables"]}
    control_ids = {
        identifier
        for control in report.get("controls", []) or []
        for identifier in (control.get("id"), control.get("stable_id"))
        if identifier
    }
    cell_ids = {
        match.group(1)
        for identifier in paragraph_ids
        if (match := re.match(r"^(.*\.c\d+)\.p\d+$", identifier))
    }
    for number, operation in enumerate(patch.get("operations", [])):
        name, target = operation["op"], operation["target"]
        if name == "set_checkbox":
            valid = target in control_ids
        elif name == "repeat_table_rows":
            valid = target in table_rows
            if valid and operation["template_row"] >= table_rows[target]:
                raise ValueError(f"Operation {number} template_row is outside table {target}")
        elif name == "append_to_cell":
            valid = target in cell_ids
        else:
            valid = target in paragraph_ids
        if not valid:
            raise ValueError(f"Operation {number} has an unknown {name} target: {target}")
    seen = set()
    for identifier in list(patch.get("elements", {})) + list(patch.get("runs", {})):
        canonical = aliases.get(identifier)
        if canonical is None or canonical in seen:
            raise ValueError(f"Unknown or duplicate physical paragraph target: {identifier}")
        seen.add(canonical)
    preview = preview_patch(bundle, patch)
    if preview.get("valid") is not True:
        raise ValueError("DocXUnravel did not validate the patch")
    return preview
 
 
CHECKBOX_GLYPHS = {"☐": False, "☒": True, "☑": True}
STRUCTURAL_CHECKS = ("package_integrity", "untouched_part_hash_preservation", "style_and_numbering_preservation")
 
 
def _profile_paragraphs(profile: dict[str, Any]) -> tuple[dict[str, str], dict[str, dict]]:
    texts, tables = {}, {}
 
    def walk(items: list) -> None:
        for item in items:
            if item.get("type") == "paragraph":
                texts[item["id"]] = item.get("text", "")
            elif item.get("type") == "table":
                tables[item["id"]] = item
                for row in item.get("rows", []):
                    for cell in row.get("cells", []):
                        walk(cell.get("elements", []))
 
    walk(profile.get("body", []))
    return texts, tables
 
 
def reconcile_fidelity(profile: dict[str, Any], patch: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    """Explain semantic-text differences the native report does not model; never relax structural checks."""
    failed = [name for name in STRUCTURAL_CHECKS if (report.get(name) or {}).get("passed") is False]
    semantic = report.get("semantic_text_preservation") or {}
    if failed or semantic.get("passed") is not False:
        return {"explained": False, "reason": f"structural checks failed: {failed}" if failed else "not a semantic-only failure"}
    texts, tables = _profile_paragraphs(profile)
    removable: dict[str, int] = {}
    addable: dict[str, int] = {}
 
    def allow(bucket: dict[str, int], text: str) -> None:
        key = text.strip()
        if key:
            bucket[key] = bucket.get(key, 0) + 1
 
    for operation in patch.get("operations", []):
        if operation.get("op") == "repeat_table_rows":
            table = tables.get(operation["target"], {})
            row = (table.get("rows") or [])[operation["template_row"]]
            for cell in row.get("cells", []):
                if not cell.get("duplicate_merged_cell"):
                    for element in cell.get("elements", []):
                        allow(removable, element.get("text", ""))
        elif operation.get("op") == "set_checkbox":
            owner = next((item.get("owner_paragraph") for item in (profile.get("checkboxes") or {}).get("items", [])
                          if operation["target"] in (item.get("id"), item.get("stable_id"))), None)
            text = texts.get(owner, "")
            if any(glyph in text for glyph in CHECKBOX_GLYPHS):
                allow(removable, text)
                for glyph, state in CHECKBOX_GLYPHS.items():
                    if state == bool(operation.get("checked")):
                        allow(addable, re.sub("[☐☒☑]", glyph, text, count=1))
    unexplained = {"removed": [], "added": []}
    for kind, bucket in (("removed", removable), ("added", addable)):
        for text in semantic.get(f"unexpected_{kind}_text", []):
            key = text.strip()
            if bucket.get(key, 0) > 0:
                bucket[key] -= 1
            elif key:
                unexplained[kind].append(text)
    explained = not unexplained["removed"] and not unexplained["added"]
    return {
        "explained": explained,
        "reason": "differences come only from replaced repeat-row templates and glyph checkboxes" if explained else "unexplained text differences",
        "unexplained": unexplained,
        "flagged": {kind: len(semantic.get(f"unexpected_{kind}_text", [])) for kind in ("removed", "added")},
    }
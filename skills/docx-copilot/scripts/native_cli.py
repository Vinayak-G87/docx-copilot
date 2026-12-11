from __future__ import annotations
 
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any
 
 
def _command(*arguments: str | Path, allow_failure: bool = False) -> subprocess.CompletedProcess[str]:
    # Prefer the CLI installed beside the running interpreter so an unactivated venv works.
    sibling = Path(sys.executable).parent / "docxunravel"
    executable = str(sibling) if sibling.exists() else shutil.which("docxunravel")
    if executable is None:
        raise ValueError("DocXUnravel CLI was not found; install scripts/requirements.txt")
    result = subprocess.run(
        [executable, *(str(argument) for argument in arguments)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode and not allow_failure:
        detail = result.stderr.strip() or result.stdout.strip()
        raise ValueError(f"DocXUnravel command failed ({result.returncode}): {detail}")
    return result
 
 
def _json_output(*arguments: str | Path) -> dict[str, Any]:
    result = _command(*arguments)
    try:
        value = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise ValueError(f"DocXUnravel returned invalid JSON: {error}") from error
    if not isinstance(value, dict):
        raise ValueError("DocXUnravel returned an unexpected JSON value")
    return value
 
 
def extract(source: Path, bundle: Path) -> dict[str, Any]:
    return _json_output("extract", source, bundle)
 
 
def preview(bundle: Path, data: Path) -> dict[str, Any]:
    return _json_output("preview", bundle, data)
 
 
def preview_patch(bundle: Path, patch: dict[str, Any]) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="docxunravel-preview-") as temporary:
        patch_path = Path(temporary) / "patch.json"
        patch_path.write_text(json.dumps(patch, ensure_ascii=False), encoding="utf-8")
        return preview(bundle, patch_path)
 
 
def render_bundle(bundle: Path, patch: Path, output: Path) -> dict[str, Any]:
    return _json_output("render-bundle", bundle, patch, output)
 
 
def fidelity_report(
    original: Path,
    generated: Path,
    output: Path,
    bundle: Path,
    patch: Path,
) -> dict[str, Any]:
    _command(
        "fidelity-report", original, generated, output,
        "--bundle", bundle,
        "--patch", patch,
        allow_failure=True,
    )
    try:
        report = json.loads(output.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"DocXUnravel wrote an invalid fidelity report: {error}") from error
    except OSError as error:
        raise ValueError(f"DocXUnravel did not write the fidelity report: {error}") from error
    if not isinstance(report, dict):
        raise ValueError("DocXUnravel wrote an unexpected fidelity report")
    return report
#!/usr/bin/env python3
"""Audit that a Jianying/CapCut handoff package is importable and claim-safe."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from audience_text_policy import file_violations


GUI_REQUIRED_PROOF_FIELDS = [
    "appPath",
    "stateAuditJson",
    "importOrigin",
    "importedFromHandoffDir",
    "importedMediaCount",
    "ttsScriptSource",
    "ttsVoicePreset",
    "ttsGeneratedInApp",
    "ttsAudioAuditioned",
    "bgmImported",
    "sourceMediaUntouched",
    "exportFile",
    "exportOrigin",
    "ffprobeVideoAccepted",
    "ffprobeAudioAccepted",
    "subtitleVisibilityChecked",
    "postExportAuditJson",
]
GUI_TRUE_PROOF_FIELDS = {
    "ttsGeneratedInApp",
    "ttsAudioAuditioned",
    "sourceMediaUntouched",
    "ffprobeVideoAccepted",
    "ffprobeAudioAccepted",
    "subtitleVisibilityChecked",
}
GUI_ORIGIN_PROOF_FIELDS = {"importOrigin", "exportOrigin"}
GUI_POSITIVE_INT_FIELDS = {"importedMediaCount"}


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    return data if isinstance(data, dict) else {}


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def listed_paths(rows: Any, key: str = "path") -> list[Path]:
    if not isinstance(rows, list):
        return []
    out: list[Path] = []
    for row in rows:
        if isinstance(row, dict) and row.get(key):
            out.append(Path(str(row[key])).expanduser())
    return out


def path_exists(path_value: Any) -> bool:
    return bool(path_value and Path(str(path_value)).expanduser().exists())


def resolve_path_value(path_value: Any) -> Path | None:
    if not path_value:
        return None
    return Path(str(path_value)).expanduser().resolve()


def add_check(checks: list[dict[str, Any]], name: str, passed: bool, evidence: Any, *, warning: bool = False, detail: str = "") -> None:
    status = "passed" if passed else ("warning" if warning else "blocked")
    checks.append({"name": name, "status": status, "detail": detail, "evidence": evidence})


def gui_pending_proof_fields(fields: dict[str, Any], required_fields: list[str]) -> list[str]:
    pending: list[str] = []
    for field in required_fields:
        value = fields.get(field)
        if field not in fields or value in (None, "", [], {}):
            pending.append(field)
        elif field in GUI_TRUE_PROOF_FIELDS and value is not True:
            pending.append(field)
        elif field in GUI_ORIGIN_PROOF_FIELDS and value != "gui":
            pending.append(field)
        elif field in GUI_POSITIVE_INT_FIELDS:
            try:
                if int(value) <= 0:
                    pending.append(field)
            except (TypeError, ValueError):
                pending.append(field)
    return pending


def text_policy_files(handoff_dir: Path, manifest: dict[str, Any]) -> list[Path]:
    files = manifest.get("files") if isinstance(manifest.get("files"), dict) else {}
    candidates: list[Path] = []
    candidates.extend(listed_paths(files.get("subtitles")))
    candidates.extend(listed_paths(files.get("textForTts")))
    tts_import = files.get("ttsImport") if isinstance(files.get("ttsImport"), dict) else {}
    for key in ["scriptTxt"]:
        if tts_import.get(key):
            candidates.append(Path(str(tts_import[key])).expanduser())
    if not candidates:
        candidates.extend(sorted((handoff_dir / "subtitles").glob("*.srt")))
        candidates.extend(sorted((handoff_dir / "text_for_tts").glob("*.*")))
        script = handoff_dir / "tts_import" / "tts_script.txt"
        if script.exists():
            candidates.append(script)
    unique: dict[str, Path] = {}
    for path in candidates:
        resolved = path.resolve() if path.exists() else path
        unique[str(resolved)] = resolved
    return sorted(unique.values(), key=lambda path: str(path))


def build_report(handoff_dir: Path, require_bgm: bool = False) -> dict[str, Any]:
    handoff_dir = handoff_dir.expanduser().resolve()
    manifest_path = handoff_dir / "jianying_handoff_manifest.json"
    manifest = read_json(manifest_path)
    files = manifest.get("files") if isinstance(manifest.get("files"), dict) else {}
    summary = manifest.get("summary") if isinstance(manifest.get("summary"), dict) else {}
    capabilities = manifest.get("capabilities") if isinstance(manifest.get("capabilities"), dict) else {}
    tts_import = files.get("ttsImport") if isinstance(files.get("ttsImport"), dict) else {}
    gui_smoke_checklist = files.get("guiSmokeChecklist") if isinstance(files.get("guiSmokeChecklist"), dict) else {}

    media_paths = listed_paths(files.get("media"))
    subtitle_paths = listed_paths(files.get("subtitles"))
    text_paths = listed_paths(files.get("textForTts"))
    audio_paths = listed_paths(files.get("audio"))
    missing_media = [str(path) for path in media_paths if not path.exists()]
    missing_text_assets = [str(path) for path in [*subtitle_paths, *text_paths] if not path.exists()]

    text_files = text_policy_files(handoff_dir, manifest)
    violations: list[dict[str, Any]] = []
    for path in text_files:
        violations.extend(file_violations(path))

    tts_segments_json = read_json(Path(str(tts_import.get("segmentsJson") or handoff_dir / "tts_import" / "tts_segments.json")))
    tts_segments = tts_segments_json.get("segments") if isinstance(tts_segments_json.get("segments"), list) else []
    empty_tts_segments = [row for row in tts_segments if not str(row.get("text") or "").strip()] if isinstance(tts_segments, list) else []
    local_gui_checklist_path = (handoff_dir / "gui_smoke_checklist.json").resolve()
    manifest_gui_checklist_path = resolve_path_value(gui_smoke_checklist.get("path"))
    gui_checklist_path = local_gui_checklist_path if local_gui_checklist_path.exists() else (manifest_gui_checklist_path or local_gui_checklist_path)
    manifest_gui_checklist_path_matches_local = manifest_gui_checklist_path is None or manifest_gui_checklist_path == local_gui_checklist_path
    gui_checklist_path_is_local = gui_checklist_path == local_gui_checklist_path
    gui_checklist = read_json(gui_checklist_path)
    gui_steps = gui_checklist.get("requiredSteps") if isinstance(gui_checklist.get("requiredSteps"), list) else []
    gui_proof_fields = gui_checklist.get("proofFieldsToFillAfterGui") if isinstance(gui_checklist.get("proofFieldsToFillAfterGui"), dict) else {}
    required_gui_proof_fields = (
        gui_checklist.get("requiredProofFieldsForGuiClaim")
        if isinstance(gui_checklist.get("requiredProofFieldsForGuiClaim"), list)
        else GUI_REQUIRED_PROOF_FIELDS
    )
    required_gui_proof_fields = [str(field) for field in required_gui_proof_fields]
    missing_required_gui_proof_fields = [
        field for field in GUI_REQUIRED_PROOF_FIELDS if field not in required_gui_proof_fields or field not in gui_proof_fields
    ]
    gui_proof_pending_fields = gui_pending_proof_fields(gui_proof_fields, required_gui_proof_fields)

    checks: list[dict[str, Any]] = []
    add_check(checks, "Jianying handoff manifest exists", bool(manifest), {"path": str(manifest_path)})
    add_check(checks, "Handoff type is Jianying/CapCut", manifest.get("handoffType") == "jianying-capcut", manifest.get("handoffType"))
    add_check(checks, "Handoff status is ready", str(manifest.get("status") or "").startswith("ready"), manifest.get("status"))
    add_check(checks, "Media files are present and copied", bool(media_paths) and not missing_media, {"mediaFiles": len(media_paths), "missing": missing_media})
    add_check(
        checks,
        "Subtitle or TTS text exists",
        bool(subtitle_paths or text_paths),
        {"subtitleFiles": len(subtitle_paths), "textForTtsFiles": len(text_paths), "missing": missing_text_assets},
    )
    add_check(
        checks,
        "TTS import package exists",
        path_exists(tts_import.get("segmentsJson")) and path_exists(tts_import.get("scriptTxt")) and path_exists(tts_import.get("timingCsv")),
        tts_import,
    )
    add_check(
        checks,
        "TTS import segments are nonempty",
        int(summary.get("ttsImportSegments") or 0) > 0 and bool(tts_segments) and not empty_tts_segments,
        {"summarySegments": summary.get("ttsImportSegments"), "segments": len(tts_segments), "emptySegments": len(empty_tts_segments)},
    )
    add_check(
        checks,
        "GUI smoke checklist is prepared",
        gui_checklist.get("contractType") == "jianying-capcut-gui-smoke-checklist"
        and path_exists(gui_checklist_path)
        and len(gui_steps) >= 6
        and gui_proof_fields.get("exportOrigin") == "gui"
        and not missing_required_gui_proof_fields,
        {
            "path": str(gui_checklist_path),
            "contractType": gui_checklist.get("contractType"),
            "requiredSteps": len(gui_steps),
            "requiredProofFields": required_gui_proof_fields,
            "missingRequiredProofFields": missing_required_gui_proof_fields,
            "proofFields": gui_proof_fields,
        },
        detail="Regenerate the handoff package so GUI import/TTS/export proof fields are auditable.",
    )
    add_check(
        checks,
        "GUI smoke checklist path is package-local",
        bool(gui_checklist) and gui_checklist_path_is_local and manifest_gui_checklist_path_matches_local,
        {
            "selectedChecklistPath": str(gui_checklist_path),
            "localChecklistPath": str(local_gui_checklist_path),
            "manifestChecklistPath": str(manifest_gui_checklist_path) if manifest_gui_checklist_path else None,
            "selectedChecklistPathIsLocal": gui_checklist_path_is_local,
            "manifestChecklistPathMatchesLocal": manifest_gui_checklist_path_matches_local,
        },
        detail="Regenerate or repair the handoff manifest before using a copied Jianying/CapCut handoff folder; stale absolute checklist paths can bind GUI proof to the wrong package.",
    )
    add_check(
        checks,
        "GUI proof field state is explicit",
        gui_checklist.get("proofStatus") in {"pending_gui_proof", "completed_gui_proof"} and bool(required_gui_proof_fields),
        {
            "proofStatus": gui_checklist.get("proofStatus"),
            "pendingFields": gui_proof_pending_fields,
            "initialPendingFields": gui_checklist.get("guiProofPendingFields"),
        },
        detail="Do not treat prepared proof fields as completed GUI TTS/export evidence.",
    )
    add_check(
        checks,
        "Viewer text is audience-facing",
        not violations and bool(text_files),
        {"checkedFiles": [str(path) for path in text_files], "violationCount": len(violations), "violations": violations[:50]},
    )
    add_check(
        checks,
        "Direct Jianying API and TTS/export claims are not fabricated",
        capabilities.get("directApiAssumed") is False
        and capabilities.get("ttsGeneratedInApp") is False
        and capabilities.get("exportVerified") is False,
        capabilities,
    )
    add_check(
        checks,
        "Source safety is explicit",
        capabilities.get("modifiesSourceFootage") is False and capabilities.get("sourceMediaCopied") is True,
        capabilities,
    )
    add_check(
        checks,
        "BGM/audio asset is included when required",
        bool(audio_paths) or not require_bgm,
        {"audioFiles": len(audio_paths), "requireBgm": require_bgm},
        warning=not require_bgm,
        detail="Add approved BGM before claiming a final Jianying/CapCut export path.",
    )

    blockers = [check["name"] for check in checks if check["status"] == "blocked"]
    warnings = [check["name"] for check in checks if check["status"] == "warning"]
    status = "blocked" if blockers else ("passed_with_warnings" if warnings else "passed")
    return {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "handoffDir": str(handoff_dir),
        "manifestPath": str(manifest_path),
        "summary": {
            "mediaFiles": len(media_paths),
            "subtitleFiles": len(subtitle_paths),
            "textForTtsFiles": len(text_paths),
            "audioFiles": len(audio_paths),
            "ttsImportSegments": len(tts_segments),
            "guiSmokeChecklistPrepared": bool(gui_checklist),
            "guiSmokeRequiredSteps": len(gui_steps),
            "guiSmokeChecklistPathMatchesLocal": manifest_gui_checklist_path_matches_local,
            "guiProofPendingFields": gui_proof_pending_fields,
            "missingRequiredGuiProofFields": missing_required_gui_proof_fields,
            "checkedTextFiles": len(text_files),
            "textViolationCount": len(violations),
            "passed": sum(1 for check in checks if check["status"] == "passed"),
            "blocked": len(blockers),
            "warnings": len(warnings),
            "total": len(checks),
        },
        "checks": checks,
        "blockers": blockers,
        "warnings": warnings,
        "capabilities": {
            "handoffOnly": True,
            "directApiAssumed": False,
            "ttsInputPrepared": bool(tts_segments),
            "guiSmokeChecklistPrepared": bool(gui_checklist),
            "guiSmokeChecklistPathMatchesLocal": manifest_gui_checklist_path_matches_local,
            "guiProofPendingFields": gui_proof_pending_fields,
            "missingRequiredGuiProofFields": missing_required_gui_proof_fields,
            "ttsGeneratedInApp": False,
            "exportVerified": False,
            "guiRequiredForTtsOrExport": True,
        },
        "guiProofContract": {
            "checklistPath": str(gui_checklist_path),
            "localChecklistPath": str(local_gui_checklist_path),
            "manifestChecklistPath": str(manifest_gui_checklist_path) if manifest_gui_checklist_path else None,
            "checklistPathIsLocal": gui_checklist_path_is_local,
            "checklistPathMatchesLocal": manifest_gui_checklist_path_matches_local,
            "proofStatus": gui_checklist.get("proofStatus"),
            "requiredProofFields": required_gui_proof_fields,
            "pendingFields": gui_proof_pending_fields,
            "missingRequiredFields": missing_required_gui_proof_fields,
            "proofFields": gui_proof_fields,
        },
        "safety": {
            "launchesJianyingOrCapCut": False,
            "writesEditorProject": False,
            "queuesRender": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
        },
    }


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Jianying/CapCut Handoff Contract Audit",
        "",
        f"Status: `{report['status']}`",
        f"Handoff: `{report['handoffDir']}`",
        "",
        "## Summary",
        "",
        "```json",
        json.dumps(report["summary"], ensure_ascii=False, indent=2),
        "```",
    ]
    if report["blockers"]:
        lines.extend(["", "## Blockers"])
        lines.extend(f"- {item}" for item in report["blockers"])
    if report["warnings"]:
        lines.extend(["", "## Warnings"])
        lines.extend(f"- {item}" for item in report["warnings"])
    lines.extend(["", "## Checks"])
    for check in report["checks"]:
        lines.append(f"- `{check['status']}` {check['name']}")
        if check.get("detail") and check["status"] != "passed":
            lines.append(f"  - Next: {check['detail']}")
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit a Jianying/CapCut handoff package.")
    parser.add_argument("--handoff-dir", required=True)
    parser.add_argument("--output-dir")
    parser.add_argument("--require-bgm", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    report = build_report(Path(args.handoff_dir), require_bgm=args.require_bgm)
    output_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else Path(args.handoff_dir).expanduser().resolve()
    write_json(output_dir / "jianying_handoff_contract_audit.json", report)
    write_markdown(output_dir / "jianying_handoff_contract_audit.md", report)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"], "warnings": report["warnings"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

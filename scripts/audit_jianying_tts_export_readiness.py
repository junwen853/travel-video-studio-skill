#!/usr/bin/env python3
"""Audit Jianying/CapCut TTS/export readiness without launching GUI apps."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

import audit_jianying_capcut_state
import audit_jianying_handoff_contract


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_json(path: Path | None) -> dict[str, Any]:
    if not path or not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    return data if isinstance(data, dict) else {}


def ffprobe_export(path: Path | None, *, origin: str = "unknown") -> dict[str, Any]:
    counts_as_gui_export_proof = origin == "gui"
    if not path:
        return {
            "provided": False,
            "origin": origin if counts_as_gui_export_proof else "none",
            "countsAsGuiExportProof": counts_as_gui_export_proof,
            "missingExportFileForGuiOrigin": counts_as_gui_export_proof,
        }
    path = path.expanduser().resolve()
    if not path.exists():
        return {
            "provided": True,
            "exists": False,
            "path": str(path),
            "origin": origin,
            "countsAsGuiExportProof": counts_as_gui_export_proof,
        }
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return {
            "provided": True,
            "exists": True,
            "path": str(path),
            "origin": origin,
            "countsAsGuiExportProof": counts_as_gui_export_proof,
            "error": "ffprobe not found",
        }
    result = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration,bit_rate:stream=codec_type,codec_name,width,height,avg_frame_rate",
            "-of",
            "json",
            str(path),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return {
            "provided": True,
            "exists": True,
            "path": str(path),
            "origin": origin,
            "countsAsGuiExportProof": counts_as_gui_export_proof,
            "error": result.stderr.strip() or result.stdout.strip(),
        }
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        return {
            "provided": True,
            "exists": True,
            "path": str(path),
            "origin": origin,
            "countsAsGuiExportProof": counts_as_gui_export_proof,
            "error": str(exc),
        }
    streams = data.get("streams") or []
    return {
        "provided": True,
        "exists": True,
        "path": str(path),
        "origin": origin,
        "countsAsGuiExportProof": counts_as_gui_export_proof,
        "durationSeconds": float((data.get("format") or {}).get("duration") or 0),
        "bitRate": (data.get("format") or {}).get("bit_rate"),
        "videoStreams": [stream for stream in streams if stream.get("codec_type") == "video"],
        "audioStreams": [stream for stream in streams if stream.get("codec_type") == "audio"],
    }


def resolve_proof_path(path_value: Any, handoff_dir: Path | None) -> Path | None:
    if not path_value:
        return None
    path = Path(str(path_value)).expanduser()
    if not path.is_absolute() and handoff_dir:
        path = handoff_dir / path
    return path.resolve()


def export_file_matches_gui_checklist(export_probe: dict[str, Any], proof_fields: dict[str, Any], handoff_dir: Path | None) -> dict[str, Any]:
    export_path = resolve_proof_path(export_probe.get("path"), None)
    checklist_path = resolve_proof_path(proof_fields.get("exportFile"), handoff_dir)
    matches = bool(export_path and checklist_path and export_path == checklist_path)
    return {
        "exportProbePath": str(export_path) if export_path else None,
        "checklistExportFile": str(checklist_path) if checklist_path else None,
        "matches": matches,
    }


GUI_PATH_PROOF_FIELDS = [
    "appPath",
    "stateAuditJson",
    "importedFromHandoffDir",
    "ttsScriptSource",
    "exportFile",
    "postExportAuditJson",
]


def proof_path_report(proof_fields: dict[str, Any], handoff_dir: Path | None) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    missing_or_invalid: list[str] = []
    mismatched_handoff_fields: list[str] = []
    for field in GUI_PATH_PROOF_FIELDS:
        path = resolve_proof_path(proof_fields.get(field), handoff_dir)
        exists = bool(path and path.exists())
        is_handoff_field = field == "importedFromHandoffDir"
        handoff_matches = True
        if is_handoff_field and path and handoff_dir:
            handoff_matches = path == handoff_dir.resolve()
        row = {
            "field": field,
            "value": proof_fields.get(field),
            "resolvedPath": str(path) if path else None,
            "exists": exists,
            "handoffMatches": handoff_matches,
        }
        rows.append(row)
        if not exists:
            missing_or_invalid.append(field)
        if not handoff_matches:
            mismatched_handoff_fields.append(field)
    return {
        "requiredPathFields": GUI_PATH_PROOF_FIELDS,
        "rows": rows,
        "missingOrInvalidPathFields": missing_or_invalid,
        "mismatchedHandoffFields": mismatched_handoff_fields,
        "allRequiredPathsExist": not missing_or_invalid,
        "handoffPathMatches": not mismatched_handoff_fields,
    }


def add_check(
    checks: list[dict[str, Any]],
    name: str,
    passed: bool,
    evidence: Any,
    *,
    warning: bool = False,
    detail: str = "",
) -> None:
    checks.append(
        {
            "name": name,
            "status": "passed" if passed else ("warning" if warning else "blocked"),
            "detail": detail,
            "evidence": evidence,
        }
    )


def build_gui_contract(
    state: dict[str, Any],
    handoff: dict[str, Any],
    export_probe: dict[str, Any],
    handoff_dir: Path | None,
) -> dict[str, Any]:
    handoff_summary = handoff.get("summary") if isinstance(handoff.get("summary"), dict) else {}
    handoff_capabilities = handoff.get("capabilities") if isinstance(handoff.get("capabilities"), dict) else {}
    handoff_gui_proof_contract = handoff.get("guiProofContract") if isinstance(handoff.get("guiProofContract"), dict) else {}
    gui_proof_pending_fields = handoff_gui_proof_contract.get("pendingFields")
    missing_required_gui_proof_fields = handoff_gui_proof_contract.get("missingRequiredFields")
    proof_fields = handoff_gui_proof_contract.get("proofFields") if isinstance(handoff_gui_proof_contract.get("proofFields"), dict) else {}
    export_identity = export_file_matches_gui_checklist(export_probe, proof_fields, handoff_dir)
    paths = proof_path_report(proof_fields, handoff_dir)
    return {
        "contractType": "jianying-capcut-gui-tts-export-smoke",
        "appInstalled": bool((state.get("summary") or {}).get("installed")),
        "handoffReady": str(handoff.get("status") or "").startswith("passed"),
        "guiSmokeChecklistPrepared": bool(
            handoff_summary.get("guiSmokeChecklistPrepared") or handoff_capabilities.get("guiSmokeChecklistPrepared")
        ),
        "guiProofStatus": handoff_gui_proof_contract.get("proofStatus"),
        "guiProofPendingFields": gui_proof_pending_fields if isinstance(gui_proof_pending_fields, list) else [],
        "missingRequiredGuiProofFields": missing_required_gui_proof_fields if isinstance(missing_required_gui_proof_fields, list) else [],
        "proofPathReport": paths,
        "exportProvided": bool(export_probe.get("provided")),
        "exportOrigin": export_probe.get("origin"),
        "exportCountsAsGuiProof": bool(export_probe.get("countsAsGuiExportProof")),
        "missingExportFileForGuiOrigin": bool(export_probe.get("missingExportFileForGuiOrigin")),
        "exportFileMatchesChecklist": export_identity["matches"],
        "exportIdentity": export_identity,
        "allowedClaimsBeforeGui": {
            "handoffPackagePrepared": str(handoff.get("status") or "").startswith("passed"),
            "inAppTtsGenerated": False,
            "jianyingProjectWritten": False,
            "jianyingExportVerified": False,
        },
        "requiredGuiProofForTtsExportClaim": [
            "Jianying/CapCut app bundle detected and executable readable",
            "GUI import starts from the audited handoff package",
            "media files are imported",
            "tts_import/tts_script.txt or segment text is pasted into in-app TTS",
            "selected in-app voice and generated audio are visible in the project",
            "BGM/audio assets are imported only if approved/licensed",
            "a short test export is completed",
            "the exported file is audited with --export-origin gui",
            "the exported file is read back with ffprobe and normal travel-video QA",
        ],
        "forbiddenClaimsWithoutExportProbe": [
            "Jianying generated TTS",
            "Jianying effects were applied",
            "Jianying export is deliverable",
            "Jianying is better than Resolve for the current package",
        ],
    }


def build_report(
    handoff_dir: Path | None,
    *,
    state_json: Path | None = None,
    export_file: Path | None = None,
    export_origin: str = "unknown",
    require_installed: bool = False,
) -> dict[str, Any]:
    state = load_json(state_json) if state_json else audit_jianying_capcut_state.build_report(require_installed=False)
    handoff = audit_jianying_handoff_contract.build_report(handoff_dir) if handoff_dir else {}
    export_probe = ffprobe_export(export_file, origin=export_origin)
    state_summary = state.get("summary") if isinstance(state.get("summary"), dict) else {}
    handoff_summary = handoff.get("summary") if isinstance(handoff.get("summary"), dict) else {}
    handoff_capabilities = handoff.get("capabilities") if isinstance(handoff.get("capabilities"), dict) else {}
    handoff_gui_proof_contract = handoff.get("guiProofContract") if isinstance(handoff.get("guiProofContract"), dict) else {}
    gui_proof_fields = (
        handoff_gui_proof_contract.get("proofFields") if isinstance(handoff_gui_proof_contract.get("proofFields"), dict) else {}
    )
    gui_proof_pending_fields = (
        handoff_gui_proof_contract.get("pendingFields") if isinstance(handoff_gui_proof_contract.get("pendingFields"), list) else []
    )
    missing_required_gui_proof_fields = (
        handoff_gui_proof_contract.get("missingRequiredFields")
        if isinstance(handoff_gui_proof_contract.get("missingRequiredFields"), list)
        else []
    )
    installed = bool(state_summary.get("installed"))
    handoff_ready = str(handoff.get("status") or "").startswith("passed")
    tts_input_prepared = bool((handoff.get("capabilities") or {}).get("ttsInputPrepared"))
    gui_smoke_checklist_prepared = bool(
        handoff_summary.get("guiSmokeChecklistPrepared") or handoff_capabilities.get("guiSmokeChecklistPrepared")
    )
    export_counts_as_gui_proof = bool(export_probe.get("countsAsGuiExportProof"))
    export_video_readable = bool(export_probe.get("videoStreams")) and float(export_probe.get("durationSeconds") or 0) > 0
    export_audio_detected = bool(export_probe.get("audioStreams"))
    export_video_ok = export_counts_as_gui_proof and export_video_readable
    export_audio_ok = export_counts_as_gui_proof and export_audio_detected
    gui_proof_complete_for_claim = not gui_proof_pending_fields and not missing_required_gui_proof_fields
    export_identity = export_file_matches_gui_checklist(export_probe, gui_proof_fields, handoff_dir)
    export_file_matches_checklist = bool(export_identity["matches"])
    proof_status = handoff_gui_proof_contract.get("proofStatus")
    proof_paths = proof_path_report(gui_proof_fields, handoff_dir)
    gui_proof_status_completed = proof_status == "completed_gui_proof"
    gui_proof_paths_accepted = bool(
        proof_paths["allRequiredPathsExist"] and proof_paths["handoffPathMatches"]
    )
    app_required_for_gui_claim = require_installed or export_counts_as_gui_proof
    video_check_name = (
        "GUI export proof is provided and ffprobe-readable"
        if export_probe.get("provided")
        else "GUI export proof is not supplied yet"
    )
    audio_check_name = (
        "GUI export proof contains audio after Jianying TTS/BGM work"
        if export_probe.get("provided")
        else "GUI export audio proof is not supplied yet"
    )

    checks: list[dict[str, Any]] = []
    add_check(
        checks,
        "Jianying/CapCut app availability for GUI TTS/export",
        installed,
        {"stateStatus": state.get("status"), "summary": state_summary},
        warning=not app_required_for_gui_claim,
        detail="Install Jianying/CapCut before in-app TTS or GUI export can be tested.",
    )
    add_check(
        checks,
        "Audited Jianying handoff package is ready",
        handoff_ready,
        {"handoffDir": str(handoff_dir) if handoff_dir else None, "handoffStatus": handoff.get("status"), "summary": handoff_summary},
        detail="Run prepare_jianying_handoff_package.py and audit_jianying_handoff_contract.py first.",
    )
    add_check(
        checks,
        "TTS input text is prepared",
        tts_input_prepared and int(handoff_summary.get("ttsImportSegments") or 0) > 0,
        {"ttsInputPrepared": tts_input_prepared, "ttsImportSegments": handoff_summary.get("ttsImportSegments")},
        detail="The handoff must include nonempty tts_import/tts_script.txt and segment metadata.",
    )
    add_check(
        checks,
        "GUI smoke checklist is prepared",
        gui_smoke_checklist_prepared,
        {
            "guiSmokeChecklistPrepared": gui_smoke_checklist_prepared,
            "handoffSummary": handoff_summary,
            "handoffCapabilities": handoff_capabilities,
        },
        detail="Regenerate the handoff with prepare_jianying_handoff_package.py so GUI import/TTS/export proof is auditable.",
    )
    add_check(
        checks,
        "GUI proof fields are complete before any GUI export claim",
        (not export_counts_as_gui_proof) or gui_proof_complete_for_claim,
        {
            "exportCountsAsGuiProof": export_counts_as_gui_proof,
            "guiProofPendingFields": gui_proof_pending_fields,
            "missingRequiredGuiProofFields": missing_required_gui_proof_fields,
        },
        warning=not export_counts_as_gui_proof,
        detail="Fill gui_smoke_checklist.json proof fields during the real Jianying/CapCut GUI run before claiming TTS/export success.",
    )
    add_check(
        checks,
        "GUI proof status is completed before any GUI export claim",
        (not export_counts_as_gui_proof) or gui_proof_status_completed,
        {
            "exportCountsAsGuiProof": export_counts_as_gui_proof,
            "proofStatus": proof_status,
            "requiredProofStatus": "completed_gui_proof",
        },
        warning=not export_counts_as_gui_proof,
        detail="Set gui_smoke_checklist.json proofStatus to completed_gui_proof only after the real GUI import/TTS/export run is complete.",
    )
    add_check(
        checks,
        "GUI proof path fields exist before any GUI export claim",
        (not export_counts_as_gui_proof) or gui_proof_paths_accepted,
        {
            "exportCountsAsGuiProof": export_counts_as_gui_proof,
            "proofPathReport": proof_paths,
        },
        warning=not export_counts_as_gui_proof,
        detail="Proof paths such as appPath, stateAuditJson, ttsScriptSource, exportFile, and postExportAuditJson must exist and importedFromHandoffDir must match the audited handoff folder.",
    )
    add_check(
        checks,
        "No direct Jianying API is assumed",
        (state.get("capabilities") or {}).get("directApiAssumed") is False
        and (handoff.get("capabilities") or {}).get("directApiAssumed") is False,
        {
            "stateCapabilities": state.get("capabilities"),
            "handoffCapabilities": handoff.get("capabilities"),
        },
    )
    add_check(
        checks,
        "GUI export proof origin is explicit when an export file is supplied",
        not export_probe.get("provided") or export_counts_as_gui_proof,
        {
            "exportProvided": bool(export_probe.get("provided")),
            "exportOrigin": export_probe.get("origin"),
            "countsAsGuiExportProof": export_counts_as_gui_proof,
        },
        detail="Pass --export-origin gui only for a file actually exported from Jianying/CapCut after GUI import/TTS/export.",
    )
    add_check(
        checks,
        "GUI export file is supplied when GUI origin is claimed",
        (not export_counts_as_gui_proof) or bool(export_probe.get("provided")),
        {
            "exportProvided": bool(export_probe.get("provided")),
            "exportOrigin": export_probe.get("origin"),
            "countsAsGuiExportProof": export_counts_as_gui_proof,
            "missingExportFileForGuiOrigin": bool(export_probe.get("missingExportFileForGuiOrigin")),
        },
        warning=not export_counts_as_gui_proof,
        detail="Do not pass --export-origin gui without the actual Jianying/CapCut GUI export file.",
    )
    add_check(
        checks,
        "GUI export file matches checklist identity",
        (not export_counts_as_gui_proof) or export_file_matches_checklist,
        {
            "exportCountsAsGuiProof": export_counts_as_gui_proof,
            "exportIdentity": export_identity,
        },
        warning=not export_counts_as_gui_proof,
        detail="Fill gui_smoke_checklist.json exportFile with the exact Jianying/CapCut GUI export path and audit that same file.",
    )
    add_check(
        checks,
        video_check_name,
        export_video_ok,
        {
            "exportProvided": bool(export_probe.get("provided")),
            "countsAsGuiExportProof": export_counts_as_gui_proof,
            "ffprobeVideoReadable": export_video_readable,
            "exportProbe": export_probe,
        },
        warning=not export_probe.get("provided") and not export_counts_as_gui_proof,
        detail="After GUI export, pass --export-file and --export-origin gui before claiming Jianying delivery.",
    )
    add_check(
        checks,
        audio_check_name,
        export_audio_ok,
        {
            "exportProvided": bool(export_probe.get("provided")),
            "countsAsGuiExportProof": export_counts_as_gui_proof,
            "ffprobeAudioDetected": export_audio_detected,
            "exportProbe": export_probe,
        },
        warning=not export_probe.get("provided") and not export_counts_as_gui_proof,
        detail="A Jianying TTS/export claim needs an exported file with an audio stream.",
    )

    blockers = [check["name"] for check in checks if check["status"] == "blocked"]
    warnings = [check["name"] for check in checks if check["status"] == "warning"]
    status = "blocked" if blockers else ("passed_with_warnings" if warnings else "passed")
    if installed and handoff_ready and tts_input_prepared and not export_probe.get("provided") and not blockers:
        status = "ready_for_gui_tts_export_smoke"

    return {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "appInstalled": installed,
            "handoffReady": handoff_ready,
            "ttsInputPrepared": tts_input_prepared,
            "guiSmokeChecklistPrepared": gui_smoke_checklist_prepared,
            "exportProvided": bool(export_probe.get("provided")),
            "exportOrigin": export_probe.get("origin"),
            "exportCountsAsGuiProof": export_counts_as_gui_proof,
            "missingExportFileForGuiOrigin": bool(export_probe.get("missingExportFileForGuiOrigin")),
            "exportVideoReadable": export_video_readable,
            "exportHasAudio": export_audio_detected,
            "guiProofPendingFields": gui_proof_pending_fields,
            "missingRequiredGuiProofFields": missing_required_gui_proof_fields,
            "guiProofCompleteForClaim": gui_proof_complete_for_claim,
            "guiProofStatus": proof_status,
            "guiProofStatusCompleted": gui_proof_status_completed,
            "guiProofPathFieldsAccepted": gui_proof_paths_accepted,
            "guiProofMissingPathFields": proof_paths["missingOrInvalidPathFields"],
            "guiProofMismatchedPathFields": proof_paths["mismatchedHandoffFields"],
            "exportFileMatchesChecklist": export_file_matches_checklist,
            "guiExportVideoProofAccepted": export_video_ok,
            "guiExportAudioProofAccepted": export_audio_ok,
            "passed": sum(1 for check in checks if check["status"] == "passed"),
            "blocked": len(blockers),
            "warnings": len(warnings),
            "total": len(checks),
        },
        "checks": checks,
        "blockers": blockers,
        "warnings": warnings,
        "state": {
            "status": state.get("status"),
            "summary": state_summary,
            "applications": state.get("applications", []),
        },
        "handoff": {
            "status": handoff.get("status"),
            "summary": handoff_summary,
            "capabilities": handoff.get("capabilities"),
        },
        "exportProbe": export_probe,
        "exportIdentity": export_identity,
        "proofPathReport": proof_paths,
        "guiSmokeContract": build_gui_contract(state, handoff, export_probe, handoff_dir),
        "safety": {
            "launchesJianyingOrCapCut": False,
            "writesEditorProject": False,
            "queuesRender": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
            "claimsInAppTtsWithoutGuiProof": False,
            "claimsExportWithoutFfprobe": False,
        },
    }


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Jianying/CapCut TTS Export Readiness Audit",
        "",
        f"Status: `{report['status']}`",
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
    lines.extend(["", "## GUI Smoke Contract", "", "```json", json.dumps(report["guiSmokeContract"], ensure_ascii=False, indent=2), "```"])
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit Jianying/CapCut TTS/export readiness without launching GUI apps.")
    parser.add_argument("--handoff-dir")
    parser.add_argument("--state-json")
    parser.add_argument("--export-file")
    parser.add_argument(
        "--export-origin",
        default="unknown",
        choices=["gui", "synthetic_fixture", "unknown"],
        help="Use 'gui' only for a file actually exported from Jianying/CapCut after GUI import/TTS/export.",
    )
    parser.add_argument("--output-dir")
    parser.add_argument("--require-installed", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(
        Path(args.handoff_dir).expanduser().resolve() if args.handoff_dir else None,
        state_json=Path(args.state_json).expanduser().resolve() if args.state_json else None,
        export_file=Path(args.export_file).expanduser().resolve() if args.export_file else None,
        export_origin=args.export_origin,
        require_installed=args.require_installed,
    )
    if args.output_dir:
        output_dir = Path(args.output_dir).expanduser().resolve()
        write_json(output_dir / "jianying_tts_export_readiness_audit.json", report)
        write_markdown(output_dir / "jianying_tts_export_readiness_audit.md", report)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"], "warnings": report["warnings"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

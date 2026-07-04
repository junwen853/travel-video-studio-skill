#!/usr/bin/env python3
"""Fill Jianying/CapCut GUI proof fields without fabricating GUI proof."""

from __future__ import annotations

import argparse
import copy
import json
import shutil
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import audit_jianying_handoff_contract
import audit_jianying_tts_export_readiness
import run_jianying_gui_tts_export_smoke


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


def shell_quote(value: str) -> str:
    return "'" + value.replace("'", "'\"'\"'") + "'"


def parse_bool(value: str) -> bool:
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "y"}:
        return True
    if normalized in {"0", "false", "no", "n"}:
        return False
    raise argparse.ArgumentTypeError(f"expected true/false, got {value!r}")


def path_value(value: str | None) -> Path | None:
    return Path(value).expanduser().resolve() if value else None


def proof_pending_fields(fields: dict[str, Any], required_fields: list[str]) -> list[str]:
    return audit_jianying_handoff_contract.gui_pending_proof_fields(fields, required_fields)


def media_count_from_manifest(handoff_dir: Path) -> int:
    manifest = load_json(handoff_dir / "jianying_handoff_manifest.json")
    files = manifest.get("files") if isinstance(manifest.get("files"), dict) else {}
    media_rows = files.get("media") if isinstance(files.get("media"), list) else []
    if media_rows:
        return len(media_rows)
    media_dir = handoff_dir / "media"
    return len([path for path in media_dir.rglob("*") if path.is_file()]) if media_dir.exists() else 0


def video_audio_flags(export_probe: dict[str, Any]) -> tuple[bool, bool]:
    has_video = bool(export_probe.get("videoStreams")) and float(export_probe.get("durationSeconds") or 0) > 0
    has_audio = bool(export_probe.get("audioStreams"))
    return has_video, has_audio


def add_check(
    checks: list[dict[str, Any]],
    blockers: list[str],
    name: str,
    passed: bool,
    evidence: Any,
    *,
    detail: str = "",
) -> None:
    checks.append(
        {
            "name": name,
            "status": "passed" if passed else "blocked",
            "detail": detail,
            "evidence": evidence,
        }
    )
    if not passed:
        blockers.append(name if not detail else f"{name}: {detail}")


def build_post_export_command(skill_dir: Path, handoff_dir: Path, state_json: Path, export_file: Path, post_export_dir: Path) -> str:
    return (
        f"python3 {shell_quote(str(skill_dir / 'scripts' / 'run_jianying_gui_tts_export_smoke.py'))} "
        f"--handoff-dir {shell_quote(str(handoff_dir))} "
        f"--state-json {shell_quote(str(state_json))} "
        f"--export-file {shell_quote(str(export_file))} "
        f"--export-origin gui "
        f"--output-dir {shell_quote(str(post_export_dir))} "
        "--overwrite --json"
    )


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Jianying/CapCut GUI Proof Field Filler",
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
    lines.extend(
        [
            "",
            "## Candidate",
            "",
            f"- Candidate checklist: `{report['outputs']['candidateChecklistJson']}`",
            f"- Applied checklist: `{report['outputs']['appliedChecklistJson']}`",
            "",
            "## Post-Export Audit",
            "",
            "```bash",
            report["commands"]["postExportFocusedSmokeCommand"],
            "```",
            "",
            "## Safety",
            "",
            "```json",
            json.dumps(report["safety"], ensure_ascii=False, indent=2),
            "```",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    handoff_dir = Path(args.handoff_dir).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else handoff_dir / "gui_proof_filler"
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    skill_dir = Path(args.skill_dir).expanduser().resolve()
    checklist_path = handoff_dir / "gui_smoke_checklist.json"
    original_checklist = load_json(checklist_path)
    candidate = copy.deepcopy(original_checklist)
    state_json = Path(args.state_json).expanduser().resolve()
    app_path = Path(args.app_path).expanduser().resolve()
    export_file = Path(args.export_file).expanduser().resolve()
    post_export_dir = Path(args.post_export_output_dir).expanduser().resolve() if args.post_export_output_dir else output_dir / "post_export_focused_smoke"
    post_export_audit_json = (
        Path(args.post_export_audit_json).expanduser().resolve()
        if args.post_export_audit_json
        else post_export_dir / "jianying_tts_export_readiness" / "jianying_tts_export_readiness_audit.json"
    )
    tts_script_source = (
        Path(args.tts_script_source).expanduser().resolve()
        if args.tts_script_source
        else handoff_dir / "tts_import" / "tts_script.txt"
    )
    imported_media_count = args.imported_media_count if args.imported_media_count is not None else media_count_from_manifest(handoff_dir)

    export_probe = audit_jianying_tts_export_readiness.ffprobe_export(export_file, origin="gui")
    ffprobe_video_accepted, ffprobe_audio_accepted = video_audio_flags(export_probe)
    proof_fields = candidate.get("proofFieldsToFillAfterGui") if isinstance(candidate.get("proofFieldsToFillAfterGui"), dict) else {}
    proof_fields = dict(proof_fields)
    proof_fields.update(
        {
            "appPath": str(app_path),
            "stateAuditJson": str(state_json),
            "importOrigin": "gui",
            "importedFromHandoffDir": str(handoff_dir),
            "importedMediaCount": imported_media_count,
            "ttsScriptSource": str(tts_script_source),
            "ttsVoicePreset": args.tts_voice_preset,
            "ttsGeneratedInApp": bool(args.tts_generated_in_app),
            "ttsAudioAuditioned": bool(args.tts_audio_auditioned),
            "bgmImported": bool(args.bgm_imported),
            "sourceMediaUntouched": bool(args.source_media_untouched),
            "exportFile": str(export_file),
            "exportOrigin": "gui",
            "ffprobeVideoAccepted": ffprobe_video_accepted,
            "ffprobeAudioAccepted": ffprobe_audio_accepted,
            "subtitleVisibilityChecked": bool(args.subtitle_visibility_checked),
            "postExportAuditJson": str(post_export_audit_json),
        }
    )

    required_fields = (
        candidate.get("requiredProofFieldsForGuiClaim")
        if isinstance(candidate.get("requiredProofFieldsForGuiClaim"), list)
        else audit_jianying_handoff_contract.GUI_REQUIRED_PROOF_FIELDS
    )
    required_fields = [str(field) for field in required_fields]
    pending_fields = proof_pending_fields(proof_fields, required_fields)

    state = load_json(state_json)
    state_identity = audit_jianying_tts_export_readiness.state_app_identity_report(
        state,
        state_json,
        proof_fields,
        handoff_dir,
    )
    export_input_identity = audit_jianying_tts_export_readiness.handoff_input_identity_report(export_probe, handoff_dir)
    proof_paths = audit_jianying_tts_export_readiness.proof_path_report(
        proof_fields,
        handoff_dir,
        post_export_audit_json,
    )
    export_identity = audit_jianying_tts_export_readiness.export_file_matches_gui_checklist(
        export_probe,
        proof_fields,
        handoff_dir,
    )

    blockers: list[str] = []
    warnings: list[str] = []
    checks: list[dict[str, Any]] = []
    add_check(
        checks,
        blockers,
        "GUI smoke checklist exists",
        bool(original_checklist) and checklist_path.exists(),
        {"path": str(checklist_path), "contractType": original_checklist.get("contractType")},
        detail="Run prepare_jianying_handoff_package.py or prepare_jianying_gui_verification_pack.py first.",
    )
    add_check(
        checks,
        blockers,
        "State audit JSON exists and loads",
        bool(state) and state_json.exists(),
        {"stateJson": str(state_json), "loaded": bool(state)},
    )
    add_check(
        checks,
        blockers,
        "App proof matches audited Jianying/CapCut state",
        bool(state_identity.get("accepted")),
        state_identity,
        detail="appPath must be a recognized executable Jianying/CapCut app from stateAuditJson under a trusted Applications root.",
    )
    add_check(
        checks,
        blockers,
        "Imported media count is positive",
        isinstance(imported_media_count, int) and imported_media_count > 0,
        {"importedMediaCount": imported_media_count},
    )
    add_check(
        checks,
        blockers,
        "TTS script source exists",
        tts_script_source.exists() and tts_script_source.is_file(),
        {"ttsScriptSource": str(tts_script_source)},
    )
    add_check(
        checks,
        blockers,
        "TTS voice preset is recorded",
        bool(str(args.tts_voice_preset or "").strip()),
        {"ttsVoicePreset": args.tts_voice_preset},
    )
    add_check(
        checks,
        blockers,
        "GUI TTS generation and audition were explicitly confirmed",
        bool(args.tts_generated_in_app and args.tts_audio_auditioned),
        {
            "ttsGeneratedInApp": bool(args.tts_generated_in_app),
            "ttsAudioAuditioned": bool(args.tts_audio_auditioned),
        },
    )
    add_check(
        checks,
        blockers,
        "Source media untouched and subtitle visibility were explicitly checked",
        bool(args.source_media_untouched and args.subtitle_visibility_checked),
        {
            "sourceMediaUntouched": bool(args.source_media_untouched),
            "subtitleVisibilityChecked": bool(args.subtitle_visibility_checked),
        },
    )
    add_check(
        checks,
        blockers,
        "GUI export file exists and is ffprobe-readable",
        bool(export_probe.get("exists")) and not export_probe.get("error") and ffprobe_video_accepted and ffprobe_audio_accepted,
        export_probe,
        detail="Use the real Jianying/CapCut GUI export MP4; it must contain video and audio.",
    )
    add_check(
        checks,
        blockers,
        "GUI export file is not handoff/source input media",
        bool(export_input_identity.get("accepted")),
        export_input_identity,
        detail="Do not use source media, copied handoff media, subtitle/text input, or BGM input as GUI export proof.",
    )
    add_check(
        checks,
        blockers,
        "GUI export file matches checklist identity",
        bool(export_identity.get("matches")),
        export_identity,
    )
    add_check(
        checks,
        blockers,
        "Required proof paths exist or are current-audit output",
        bool(proof_paths.get("allRequiredPathsExist") and proof_paths.get("handoffPathMatches")),
        proof_paths,
        detail="postExportAuditJson may be planned only when it equals the current post-export audit path.",
    )
    add_check(
        checks,
        blockers,
        "No GUI proof fields remain pending",
        not pending_fields,
        {"pendingFields": pending_fields, "requiredFields": required_fields},
    )

    proof_complete = not blockers and not pending_fields
    candidate["proofFieldsToFillAfterGui"] = proof_fields
    candidate["guiProofPendingFields"] = pending_fields
    candidate["status"] = "completed_gui_smoke" if proof_complete else "pending_gui_smoke"
    candidate["proofStatus"] = "completed_gui_proof" if proof_complete else "pending_gui_proof"
    candidate["lastProofFill"] = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "tool": "fill_jianying_gui_proof_fields.py",
        "applied": bool(args.apply and proof_complete),
        "postExportAuditJson": str(post_export_audit_json),
    }

    candidate_checklist_json = output_dir / "gui_smoke_checklist.candidate.json"
    write_json(candidate_checklist_json, candidate)
    applied = False
    if args.apply and proof_complete:
        write_json(checklist_path, candidate)
        applied = True
    elif args.apply and not proof_complete:
        warnings.append("Checklist was not modified because proof is incomplete or invalid.")

    post_export_report: dict[str, Any] | None = None
    if args.run_post_export_audit and applied:
        smoke_args = SimpleNamespace(
            output_dir=str(post_export_dir),
            overwrite=True,
            duration_seconds=0.5,
            handoff_dir=str(handoff_dir),
            package_dir=None,
            source_dir=None,
            subtitle_file=None,
            text_file=None,
            bgm_file=None,
            state_json=str(state_json),
            export_file=str(export_file),
            export_origin="gui",
            require_installed=True,
            json=True,
        )
        post_export_report = run_jianying_gui_tts_export_smoke.build_report(smoke_args)
        if str(post_export_report.get("status") or "").startswith("blocked"):
            blockers.extend(f"post_export_audit: {item}" for item in post_export_report.get("blockers", []))
    elif args.run_post_export_audit and not applied:
        warnings.append("Post-export audit was not run because the checklist was not safely applied.")

    command = build_post_export_command(skill_dir, handoff_dir, state_json, export_file, post_export_dir)
    if blockers:
        status = "blocked"
    elif post_export_report and post_export_report.get("status") == "passed":
        status = "passed"
    elif applied:
        status = "applied_ready_for_post_export_audit"
    else:
        status = "ready_to_apply"

    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "handoffDir": str(handoff_dir),
            "checklistPath": str(checklist_path),
            "candidateChecklistJson": str(candidate_checklist_json),
            "applied": applied,
            "proofComplete": proof_complete,
            "proofStatus": candidate.get("proofStatus"),
            "pendingFields": pending_fields,
            "appPathMatchesStateApplication": state_identity.get("appPathMatchesStateApplication"),
            "stateProofIdentityAccepted": state_identity.get("accepted"),
            "exportProvided": export_probe.get("provided"),
            "exportOrigin": export_probe.get("origin"),
            "exportFileMatchesChecklist": export_identity.get("matches"),
            "exportFileIsPreparedInput": export_input_identity.get("exportFileIsPreparedInput"),
            "guiExportVideoProofAccepted": ffprobe_video_accepted,
            "guiExportAudioProofAccepted": ffprobe_audio_accepted,
            "postExportAuditJson": str(post_export_audit_json),
            "postExportAuditRun": bool(post_export_report),
            "postExportAuditStatus": post_export_report.get("status") if post_export_report else None,
            "blockers": len(blockers),
            "warnings": len(warnings),
        },
        "blockers": blockers,
        "warnings": warnings,
        "checks": checks,
        "candidateGuiSmokeChecklist": candidate,
        "stateProofIdentity": state_identity,
        "exportProbe": export_probe,
        "exportInputIdentity": export_input_identity,
        "proofPathReport": proof_paths,
        "postExportAudit": post_export_report,
        "commands": {
            "postExportFocusedSmokeCommand": command,
        },
        "outputs": {
            "outputDir": str(output_dir),
            "reportJson": str(output_dir / "jianying_gui_proof_field_filler_report.json"),
            "reportMd": str(output_dir / "jianying_gui_proof_field_filler_report.md"),
            "candidateChecklistJson": str(candidate_checklist_json),
            "appliedChecklistJson": str(checklist_path) if applied else None,
            "postExportAuditJson": str(post_export_audit_json),
        },
        "safety": {
            "launchesJianyingOrCapCut": False,
            "assumesJianyingDirectApi": False,
            "writesCompletedProofOnlyWhenValidated": True,
            "usesRealGuiExportOnly": True,
            "rejectsSourceOrHandoffInputAsExport": True,
            "claimsJianyingTtsOrExport": bool(post_export_report and post_export_report.get("status") == "passed"),
            "writesResolve": False,
            "queuesRender": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
        },
    }
    write_json(output_dir / "jianying_gui_proof_field_filler_report.json", report)
    write_markdown(output_dir / "jianying_gui_proof_field_filler_report.md", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Fill Jianying/CapCut GUI proof fields after a real GUI export.")
    parser.add_argument("--handoff-dir", required=True)
    parser.add_argument("--state-json", required=True)
    parser.add_argument("--app-path", required=True)
    parser.add_argument("--export-file", required=True)
    parser.add_argument("--tts-voice-preset", required=True)
    parser.add_argument("--skill-dir", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--output-dir")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--tts-script-source")
    parser.add_argument("--imported-media-count", type=int)
    parser.add_argument("--bgm-imported", type=parse_bool, default=False)
    parser.add_argument("--tts-generated-in-app", action="store_true")
    parser.add_argument("--tts-audio-auditioned", action="store_true")
    parser.add_argument("--source-media-untouched", action="store_true")
    parser.add_argument("--subtitle-visibility-checked", action="store_true")
    parser.add_argument("--post-export-output-dir")
    parser.add_argument("--post-export-audit-json")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--run-post-export-audit", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {
        "status": report["status"],
        "summary": report["summary"],
        "blockers": report["blockers"],
        "warnings": report["warnings"],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

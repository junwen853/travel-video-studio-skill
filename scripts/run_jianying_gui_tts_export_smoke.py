#!/usr/bin/env python3
"""Run a focused Jianying/CapCut GUI TTS/export smoke without launching the app."""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import audit_jianying_capcut_state
import audit_jianying_handoff_contract
import audit_jianying_tts_export_readiness
import create_skill_benchmark_fixture
import prepare_jianying_handoff_package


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


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Jianying/CapCut GUI TTS Export Smoke",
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
            "## Outputs",
            "",
            f"- State audit: `{report['outputs']['stateAuditJson']}`",
            f"- Handoff dir: `{report['outputs']['handoffDir']}`",
            f"- Handoff contract: `{report['outputs']['handoffContractJson']}`",
            f"- TTS/export readiness: `{report['outputs']['ttsExportReadinessJson']}`",
        ]
    )
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def status_is_blocked(report: dict[str, Any]) -> bool:
    return str(report.get("status") or "").startswith("blocked")


def status_has_warning(report: dict[str, Any]) -> bool:
    return "warning" in str(report.get("status") or "") or bool(report.get("warnings"))


def prepare_fixture_handoff(output_dir: Path, args: argparse.Namespace) -> tuple[Path | None, Path, dict[str, Any]]:
    if args.handoff_dir:
        handoff_dir = Path(args.handoff_dir).expanduser().resolve()
        return None, handoff_dir, {"status": "using_existing_handoff", "handoffDir": str(handoff_dir)}

    fixture_dir: Path | None = None
    source_dir = Path(args.source_dir).expanduser().resolve() if args.source_dir else None
    subtitle_file = Path(args.subtitle_file).expanduser().resolve() if args.subtitle_file else None
    text_file = Path(args.text_file).expanduser().resolve() if args.text_file else None

    if not source_dir:
        fixture_dir = output_dir / "benchmark_fixture"
        fixture_manifest = create_skill_benchmark_fixture.build_fixture(
            fixture_dir,
            args.duration_seconds,
            overwrite=True,
        )
        source_dir = fixture_dir / "source_media_read_only"
        subtitle_file = fixture_dir / "viewer_subtitles.srt"
        text_file = fixture_dir / "text_only_narration_export.txt"
    else:
        fixture_manifest = {"status": "not_created", "sourceDir": str(source_dir)}

    handoff_dir = output_dir / "jianying_handoff"
    handoff_args = SimpleNamespace(
        package_dir=args.package_dir,
        source_dir=str(source_dir) if source_dir else None,
        subtitle_file=str(subtitle_file) if subtitle_file else None,
        text_file=str(text_file) if text_file else None,
        bgm_file=args.bgm_file,
        output_dir=str(handoff_dir),
        overwrite=True,
        json=True,
    )
    prepare_jianying_handoff_package.build_handoff(handoff_args)
    return fixture_dir, handoff_dir, fixture_manifest


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    fixture_dir, handoff_dir, fixture_manifest = prepare_fixture_handoff(output_dir, args)

    state_output_dir = output_dir / "jianying_state"
    provided_state_json = Path(args.state_json).expanduser().resolve() if args.state_json else None
    if provided_state_json:
        state_report = load_json(provided_state_json)
        state_json_path = provided_state_json
    else:
        state_report = audit_jianying_capcut_state.build_report(require_installed=args.require_installed)
        state_json_path = state_output_dir / "jianying_capcut_state_audit.json"
        write_json(state_json_path, state_report)
        audit_jianying_capcut_state.write_markdown(
            state_output_dir / "jianying_capcut_state_audit.md",
            state_report,
        )

    handoff_contract = audit_jianying_handoff_contract.build_report(handoff_dir)
    handoff_contract_json = handoff_dir / "jianying_handoff_contract_audit.json"
    audit_jianying_handoff_contract.write_json(handoff_contract_json, handoff_contract)
    audit_jianying_handoff_contract.write_markdown(
        handoff_dir / "jianying_handoff_contract_audit.md",
        handoff_contract,
    )

    export_file = Path(args.export_file).expanduser().resolve() if args.export_file else None
    readiness_dir = output_dir / "jianying_tts_export_readiness"
    current_audit_json = readiness_dir / "jianying_tts_export_readiness_audit.json"
    readiness = audit_jianying_tts_export_readiness.build_report(
        handoff_dir,
        state_json=state_json_path,
        export_file=export_file,
        export_origin=args.export_origin,
        require_installed=args.require_installed,
        current_audit_json=current_audit_json,
    )
    audit_jianying_tts_export_readiness.write_json(current_audit_json, readiness)
    audit_jianying_tts_export_readiness.write_markdown(
        readiness_dir / "jianying_tts_export_readiness_audit.md",
        readiness,
    )

    blockers: list[str] = []
    warnings: list[str] = []
    for prefix, report in [
        ("jianying_state", state_report),
        ("jianying_handoff_contract", handoff_contract),
        ("jianying_tts_export_readiness", readiness),
    ]:
        if status_is_blocked(report):
            blockers.extend(f"{prefix}: {item}" for item in report.get("blockers", []))
        elif status_has_warning(report):
            warnings.extend(f"{prefix}: {item}" for item in report.get("warnings", []))

    readiness_summary = readiness.get("summary") if isinstance(readiness.get("summary"), dict) else {}
    state_summary = state_report.get("summary") if isinstance(state_report.get("summary"), dict) else {}
    handoff_summary = handoff_contract.get("summary") if isinstance(handoff_contract.get("summary"), dict) else {}
    claims_jianying_tts_or_export = bool(
        readiness.get("status") == "passed"
        and readiness_summary.get("exportCountsAsGuiProof") is True
        and readiness_summary.get("guiExportVideoProofAccepted") is True
        and readiness_summary.get("guiExportAudioProofAccepted") is True
        and readiness_summary.get("guiProofCompleteForClaim") is True
        and readiness_summary.get("stateProofIdentityAccepted") is True
        and readiness_summary.get("exportFileIsPreparedInput") is False
        and readiness_summary.get("postExportProofIdentityAccepted") is True
    )
    ready_for_gui_tts_export_smoke = readiness.get("status") == "ready_for_gui_tts_export_smoke"
    blocked_by_missing_app = bool(args.require_installed and not state_summary.get("installed"))

    if blockers:
        status = "blocked"
    elif ready_for_gui_tts_export_smoke:
        status = "ready_for_gui_tts_export_smoke"
    elif warnings:
        status = "passed_with_warnings"
    else:
        status = "passed"

    fixture_status = fixture_manifest.get("status") or ("created" if fixture_dir else "using_existing_handoff")

    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "fixtureCreated": bool(fixture_dir),
            "fixtureStatus": fixture_status,
            "appInstalled": bool(state_summary.get("installed")),
            "appCount": state_summary.get("appCount"),
            "executableAppCount": state_summary.get("executableAppCount"),
            "blockedByMissingApp": blocked_by_missing_app,
            "handoffReady": str(handoff_contract.get("status") or "").startswith("passed"),
            "handoffMediaFiles": handoff_summary.get("mediaFiles"),
            "ttsInputPrepared": readiness_summary.get("ttsInputPrepared"),
            "guiSmokeChecklistPrepared": readiness_summary.get("guiSmokeChecklistPrepared"),
            "readyForGuiTtsExportSmoke": ready_for_gui_tts_export_smoke,
            "exportProvided": readiness_summary.get("exportProvided"),
            "exportOrigin": readiness_summary.get("exportOrigin"),
            "exportCountsAsGuiProof": readiness_summary.get("exportCountsAsGuiProof"),
            "guiProofPendingFields": readiness_summary.get("guiProofPendingFields"),
            "guiProofCompleteForClaim": readiness_summary.get("guiProofCompleteForClaim"),
            "appPathMatchesStateApplication": readiness_summary.get("appPathMatchesStateApplication"),
            "exportFileMatchesChecklist": readiness_summary.get("exportFileMatchesChecklist"),
            "exportFileIsPreparedInput": readiness_summary.get("exportFileIsPreparedInput"),
            "postExportProofIdentityAccepted": readiness_summary.get("postExportProofIdentityAccepted"),
            "currentAuditJsonWillBeWritten": readiness_summary.get("currentAuditJsonWillBeWritten"),
            "currentAuditJsonMatchesChecklist": readiness_summary.get("currentAuditJsonMatchesChecklist"),
            "acceptedByCurrentRun": readiness_summary.get("postExportProofAcceptedByCurrentRun"),
            "guiExportVideoProofAccepted": readiness_summary.get("guiExportVideoProofAccepted"),
            "guiExportAudioProofAccepted": readiness_summary.get("guiExportAudioProofAccepted"),
            "claimsJianyingTtsOrExport": claims_jianying_tts_or_export,
            "handoffOnlyMode": not readiness_summary.get("exportProvided"),
            "warnings": len(warnings),
            "blockers": len(blockers),
        },
        "blockers": blockers,
        "warnings": warnings,
        "stateAudit": state_report,
        "handoffContract": {
            "status": handoff_contract.get("status"),
            "summary": handoff_contract.get("summary"),
            "warnings": handoff_contract.get("warnings", []),
            "blockers": handoff_contract.get("blockers", []),
            "guiProofContract": handoff_contract.get("guiProofContract"),
        },
        "ttsExportReadiness": {
            "status": readiness.get("status"),
            "summary": readiness.get("summary"),
            "warnings": readiness.get("warnings", []),
            "blockers": readiness.get("blockers", []),
            "guiSmokeContract": readiness.get("guiSmokeContract"),
            "stateProofIdentity": readiness.get("stateProofIdentity"),
            "exportInputIdentity": readiness.get("exportInputIdentity"),
            "postExportProofIdentity": readiness.get("postExportProofIdentity"),
            "exportProbe": readiness.get("exportProbe"),
        },
        "outputs": {
            "outputDir": str(output_dir),
            "reportJson": str(output_dir / "jianying_gui_tts_export_smoke_report.json"),
            "reportMd": str(output_dir / "jianying_gui_tts_export_smoke_report.md"),
            "fixtureDir": str(fixture_dir) if fixture_dir else None,
            "handoffDir": str(handoff_dir),
            "stateAuditJson": str(state_json_path),
            "handoffContractJson": str(handoff_contract_json),
            "ttsExportReadinessJson": str(current_audit_json),
        },
        "safety": {
            "launchesJianyingOrCapCut": False,
            "assumesJianyingDirectApi": False,
            "createsHandoffOnly": True,
            "claimsJianyingTtsOrExport": claims_jianying_tts_or_export,
            "writesResolve": False,
            "queuesRender": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
        },
    }
    write_json(output_dir / "jianying_gui_tts_export_smoke_report.json", report)
    write_markdown(output_dir / "jianying_gui_tts_export_smoke_report.md", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a focused Jianying/CapCut GUI TTS/export smoke.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--duration-seconds", type=float, default=0.5)
    parser.add_argument("--handoff-dir")
    parser.add_argument("--package-dir")
    parser.add_argument("--source-dir")
    parser.add_argument("--subtitle-file")
    parser.add_argument("--text-file")
    parser.add_argument("--bgm-file")
    parser.add_argument("--state-json")
    parser.add_argument("--export-file")
    parser.add_argument("--export-origin", default="unknown")
    parser.add_argument("--require-installed", action="store_true")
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

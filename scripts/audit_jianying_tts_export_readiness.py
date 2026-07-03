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


def ffprobe_export(path: Path | None) -> dict[str, Any]:
    if not path:
        return {"provided": False}
    path = path.expanduser().resolve()
    if not path.exists():
        return {"provided": True, "exists": False, "path": str(path)}
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return {"provided": True, "exists": True, "path": str(path), "error": "ffprobe not found"}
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
            "error": result.stderr.strip() or result.stdout.strip(),
        }
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        return {"provided": True, "exists": True, "path": str(path), "error": str(exc)}
    streams = data.get("streams") or []
    return {
        "provided": True,
        "exists": True,
        "path": str(path),
        "durationSeconds": float((data.get("format") or {}).get("duration") or 0),
        "bitRate": (data.get("format") or {}).get("bit_rate"),
        "videoStreams": [stream for stream in streams if stream.get("codec_type") == "video"],
        "audioStreams": [stream for stream in streams if stream.get("codec_type") == "audio"],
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


def build_gui_contract(state: dict[str, Any], handoff: dict[str, Any], export_probe: dict[str, Any]) -> dict[str, Any]:
    return {
        "contractType": "jianying-capcut-gui-tts-export-smoke",
        "appInstalled": bool((state.get("summary") or {}).get("installed")),
        "handoffReady": str(handoff.get("status") or "").startswith("passed"),
        "exportProvided": bool(export_probe.get("provided")),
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
    require_installed: bool = False,
) -> dict[str, Any]:
    state = load_json(state_json) if state_json else audit_jianying_capcut_state.build_report(require_installed=False)
    handoff = audit_jianying_handoff_contract.build_report(handoff_dir) if handoff_dir else {}
    export_probe = ffprobe_export(export_file)
    state_summary = state.get("summary") if isinstance(state.get("summary"), dict) else {}
    handoff_summary = handoff.get("summary") if isinstance(handoff.get("summary"), dict) else {}
    installed = bool(state_summary.get("installed"))
    handoff_ready = str(handoff.get("status") or "").startswith("passed")
    tts_input_prepared = bool((handoff.get("capabilities") or {}).get("ttsInputPrepared"))
    export_video_ok = bool(export_probe.get("videoStreams")) and float(export_probe.get("durationSeconds") or 0) > 0
    export_audio_ok = bool(export_probe.get("audioStreams"))

    checks: list[dict[str, Any]] = []
    add_check(
        checks,
        "Jianying/CapCut app availability for GUI TTS/export",
        installed,
        {"stateStatus": state.get("status"), "summary": state_summary},
        warning=not require_installed,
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
        "Export file was provided and ffprobe-readable",
        export_video_ok,
        export_probe,
        warning=not export_probe.get("provided"),
        detail="After GUI export, pass --export-file and rerun this audit before claiming Jianying delivery.",
    )
    add_check(
        checks,
        "Export contains audio after Jianying TTS/BGM work",
        export_audio_ok,
        export_probe,
        warning=not export_probe.get("provided"),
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
            "exportProvided": bool(export_probe.get("provided")),
            "exportVideoReadable": export_video_ok,
            "exportHasAudio": export_audio_ok,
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
        "guiSmokeContract": build_gui_contract(state, handoff, export_probe),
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
    parser.add_argument("--output-dir")
    parser.add_argument("--require-installed", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(
        Path(args.handoff_dir).expanduser().resolve() if args.handoff_dir else None,
        state_json=Path(args.state_json).expanduser().resolve() if args.state_json else None,
        export_file=Path(args.export_file).expanduser().resolve() if args.export_file else None,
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

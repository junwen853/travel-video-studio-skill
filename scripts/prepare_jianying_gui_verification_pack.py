#!/usr/bin/env python3
"""Prepare a Jianying/CapCut GUI verification pack without launching the app."""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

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


def write_post_export_script(path: Path, report: dict[str, Any]) -> None:
    commands = report["commands"]
    body = f"""#!/usr/bin/env bash
set -euo pipefail

if [ "$#" -lt 1 ]; then
  echo "Usage: $0 /absolute/path/to/jianying-or-capcut-gui-export.mp4" >&2
  exit 64
fi

EXPORT_FILE="$1"
SKILL_DIR="${{SKILL_DIR:-{commands['skillDir']}}}"

python3 "$SKILL_DIR/scripts/run_jianying_gui_tts_export_smoke.py" \\
  --handoff-dir {shell_quote(commands['handoffDir'])} \\
  --state-json {shell_quote(commands['stateAuditJson'])} \\
  --export-file "$EXPORT_FILE" \\
  --export-origin gui \\
  --output-dir {shell_quote(commands['postExportFocusedSmokeDir'])} \\
  --overwrite \\
  --json
"""
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    summary = report["summary"]
    commands = report["commands"]
    lines = [
        "# Jianying/CapCut GUI Verification Pack",
        "",
        f"Status: `{report['status']}`",
        "",
        "## Summary",
        "",
        "```json",
        json.dumps(summary, ensure_ascii=False, indent=2),
        "```",
        "",
        "## GUI Inputs",
        "",
        f"- Handoff dir: `{commands['handoffDir']}`",
        f"- Media dir: `{commands['mediaDir']}`",
        f"- Subtitle dir: `{commands['subtitleDir']}`",
        f"- TTS script: `{commands['ttsScriptTxt']}`",
        f"- GUI checklist: `{commands['guiChecklistJson']}`",
        "",
        "## GUI Operator Steps",
        "",
        "1. Open Jianying/CapCut manually.",
        "2. Import media from the handoff `media/` folder.",
        "3. Import the SRT or paste `tts_import/tts_script.txt` into in-app TTS.",
        "4. Generate in-app TTS, audition it, import approved BGM if available, then export a short proof MP4.",
        "5. Prefer `fill_jianying_gui_proof_fields.py` to fill `gui_smoke_checklist.json` proof fields; it blocks if app/state/export/handoff identity does not match.",
        "6. Run the post-export audit command below with the GUI-exported MP4.",
        "",
        "Proof-field filler template:",
        "",
        "```bash",
        commands["guiProofFillerCommandTemplate"],
        "```",
        "",
        "```bash",
        commands["postExportShellUsage"],
        "```",
        "",
        "Equivalent direct command:",
        "",
        "```bash",
        commands["postExportFocusedSmokeCommand"],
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
            "## Guardrails",
            "",
            "- This pack does not launch Jianying/CapCut.",
            "- This pack does not claim Jianying TTS/export until the post-export audit passes with real GUI proof.",
            "- A source/handoff input media file must not be used as the GUI export proof.",
            "- A Resolve export, synthetic fixture, arbitrary MP4, stale checklist, or missing export file does not count as Jianying GUI proof.",
        ]
    )
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def proof_pending_fields(checklist: dict[str, Any]) -> list[str]:
    fields = checklist.get("proofFieldsToFillAfterGui")
    if not isinstance(fields, dict):
        return []
    return [key for key, value in fields.items() if value in (None, "", [], {})]


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    skill_dir = Path(args.skill_dir).expanduser().resolve()
    focused_args = SimpleNamespace(
        output_dir=str(output_dir / "focused_gui_smoke"),
        overwrite=True,
        duration_seconds=args.duration_seconds,
        handoff_dir=args.handoff_dir,
        package_dir=args.package_dir,
        source_dir=args.source_dir,
        subtitle_file=args.subtitle_file,
        text_file=args.text_file,
        bgm_file=args.bgm_file,
        state_json=args.state_json,
        export_file=None,
        export_origin="unknown",
        require_installed=args.require_installed,
        json=True,
    )
    focused_report = run_jianying_gui_tts_export_smoke.build_report(focused_args)
    focused_summary = focused_report.get("summary") if isinstance(focused_report.get("summary"), dict) else {}
    outputs = focused_report.get("outputs") if isinstance(focused_report.get("outputs"), dict) else {}

    handoff_dir = Path(str(outputs.get("handoffDir") or "")).expanduser().resolve()
    checklist_json = handoff_dir / "gui_smoke_checklist.json"
    checklist = load_json(checklist_json)
    tts_import = checklist.get("preparedInputs") if isinstance(checklist.get("preparedInputs"), dict) else {}

    media_dir = handoff_dir / "media"
    subtitle_dir = handoff_dir / "subtitles"
    audio_dir = handoff_dir / "audio"
    state_audit_json = Path(str(outputs.get("stateAuditJson") or "")).expanduser().resolve()
    post_export_dir = output_dir / "post_export_focused_smoke"
    post_export_script = output_dir / "POST_EXPORT_AUDIT_COMMANDS.sh"
    placeholder_export = "/absolute/path/to/jianying-or-capcut-gui-export.mp4"
    post_export_command = (
        f"python3 {shell_quote(str(skill_dir / 'scripts' / 'run_jianying_gui_tts_export_smoke.py'))} "
        f"--handoff-dir {shell_quote(str(handoff_dir))} "
        f"--state-json {shell_quote(str(state_audit_json))} "
        f"--export-file {shell_quote(placeholder_export)} "
        f"--export-origin gui "
        f"--output-dir {shell_quote(str(post_export_dir))} "
        "--overwrite --json"
    )
    gui_proof_filler_command = (
        f"python3 {shell_quote(str(skill_dir / 'scripts' / 'fill_jianying_gui_proof_fields.py'))} "
        f"--handoff-dir {shell_quote(str(handoff_dir))} "
        f"--state-json {shell_quote(str(state_audit_json))} "
        "--app-path '/Applications/CapCut.app' "
        f"--export-file {shell_quote(placeholder_export)} "
        "--tts-voice-preset '<voice-name-used-in-jianying>' "
        "--tts-generated-in-app --tts-audio-auditioned --source-media-untouched --subtitle-visibility-checked "
        f"--post-export-output-dir {shell_quote(str(post_export_dir))} "
        "--apply --json"
    )

    blockers: list[str] = []
    warnings: list[str] = []
    if str(focused_report.get("status") or "").startswith("blocked"):
        blockers.extend(f"focused_gui_smoke: {item}" for item in focused_report.get("blockers", []))
    else:
        warnings.extend(f"focused_gui_smoke: {item}" for item in focused_report.get("warnings", []))

    app_installed = bool(focused_summary.get("appInstalled"))
    handoff_ready = bool(focused_summary.get("handoffReady"))
    tts_input_prepared = bool(focused_summary.get("ttsInputPrepared"))
    gui_checklist_prepared = bool(focused_summary.get("guiSmokeChecklistPrepared")) and checklist_json.exists()
    ready_for_gui_operator = bool(app_installed and handoff_ready and tts_input_prepared and gui_checklist_prepared)
    ready_for_install_then_gui_proof = bool(handoff_ready and tts_input_prepared and gui_checklist_prepared and not app_installed)

    if args.require_installed and not app_installed:
        blockers.append("Jianying/CapCut is required for this verification pack but no installed app was detected.")
    if not handoff_ready:
        blockers.append("Jianying/CapCut handoff contract is not ready.")
    if not tts_input_prepared:
        blockers.append("TTS input text is not prepared.")
    if not gui_checklist_prepared:
        blockers.append("GUI smoke checklist is missing or not prepared.")

    if blockers:
        status = "blocked"
    elif ready_for_gui_operator:
        status = "ready_for_gui_operator"
    elif ready_for_install_then_gui_proof:
        status = "ready_for_install_then_gui_proof"
    elif warnings:
        status = "ready_with_warnings"
    else:
        status = "passed"

    commands = {
        "skillDir": str(skill_dir),
        "handoffDir": str(handoff_dir),
        "mediaDir": str(media_dir),
        "subtitleDir": str(subtitle_dir),
        "audioDir": str(audio_dir),
        "ttsScriptTxt": str(handoff_dir / "tts_import" / "tts_script.txt"),
        "guiChecklistJson": str(checklist_json),
        "stateAuditJson": str(state_audit_json),
        "postExportFocusedSmokeDir": str(post_export_dir),
        "postExportScript": str(post_export_script),
        "guiProofFillerCommandTemplate": gui_proof_filler_command,
        "postExportShellUsage": f"{shell_quote(str(post_export_script))} {shell_quote(placeholder_export)}",
        "postExportFocusedSmokeCommand": post_export_command,
    }
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "installedAppRequired": bool(args.require_installed),
            "appInstalled": app_installed,
            "blockedByMissingApp": bool(args.require_installed and not app_installed),
            "handoffReady": handoff_ready,
            "ttsInputPrepared": tts_input_prepared,
            "guiSmokeChecklistPrepared": gui_checklist_prepared,
            "readyForGuiOperator": ready_for_gui_operator,
            "readyForInstallThenGuiProof": ready_for_install_then_gui_proof,
            "handoffOnlyNotGuiProof": True,
            "requiresRealGuiExport": True,
            "claimsJianyingTtsOrExport": False,
            "handoffDir": str(handoff_dir),
            "mediaDir": str(media_dir),
            "subtitleDir": str(subtitle_dir),
            "ttsScriptTxt": commands["ttsScriptTxt"],
            "guiChecklistJson": str(checklist_json),
            "guiProofPendingFields": proof_pending_fields(checklist),
            "guiProofFillerAvailable": (skill_dir / "scripts" / "fill_jianying_gui_proof_fields.py").exists(),
            "postExportScript": str(post_export_script),
            "focusedSmokeStatus": focused_report.get("status"),
            "warnings": len(warnings),
            "blockers": len(blockers),
        },
        "blockers": blockers,
        "warnings": warnings,
        "focusedGuiSmoke": {
            "status": focused_report.get("status"),
            "summary": focused_report.get("summary"),
            "warnings": focused_report.get("warnings", []),
            "blockers": focused_report.get("blockers", []),
            "outputs": focused_report.get("outputs"),
            "safety": focused_report.get("safety"),
        },
        "guiChecklist": {
            "path": str(checklist_json),
            "loaded": bool(checklist),
            "proofStatus": checklist.get("proofStatus"),
            "guiProofPendingFields": proof_pending_fields(checklist),
            "requiredProofFieldsForGuiClaim": checklist.get("requiredProofFieldsForGuiClaim"),
        },
        "commands": commands,
        "outputs": {
            "outputDir": str(output_dir),
            "reportJson": str(output_dir / "jianying_gui_verification_pack_report.json"),
            "reportMd": str(output_dir / "Jianying_GUI_VERIFICATION_PACK.md"),
            "postExportScript": str(post_export_script),
            "focusedGuiSmokeJson": str(output_dir / "focused_gui_smoke" / "jianying_gui_tts_export_smoke_report.json"),
            "handoffDir": str(handoff_dir),
            "guiChecklistJson": str(checklist_json),
        },
        "safety": {
            "launchesJianyingOrCapCut": False,
            "assumesJianyingDirectApi": False,
            "createsHandoffOnly": True,
            "claimsJianyingTtsOrExport": False,
            "requiresRealGuiExport": True,
            "writesResolve": False,
            "queuesRender": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
        },
    }
    write_json(output_dir / "jianying_gui_verification_pack_report.json", report)
    write_markdown(output_dir / "Jianying_GUI_VERIFICATION_PACK.md", report)
    write_post_export_script(post_export_script, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare a Jianying/CapCut GUI verification pack.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--skill-dir", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--duration-seconds", type=float, default=0.5)
    parser.add_argument("--handoff-dir")
    parser.add_argument("--package-dir")
    parser.add_argument("--source-dir")
    parser.add_argument("--subtitle-file")
    parser.add_argument("--text-file")
    parser.add_argument("--bgm-file")
    parser.add_argument("--state-json")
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

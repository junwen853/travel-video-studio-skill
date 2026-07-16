#!/usr/bin/env python3
"""Run a no-material editor smoke test for Resolve and Jianying/CapCut paths."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import audit_editor_integration_contract
import audit_audience_caption_contract
import audit_bgm_musicality_contract
import audit_jianying_capcut_draft_automation
import audit_jianying_handoff_contract
import audit_jianying_tts_export_readiness
import create_skill_benchmark_fixture
import prepare_jianying_handoff_package


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def file_mode(path: Path) -> str:
    return oct(path.stat().st_mode & 0o777)


def audit_fixture(manifest: dict[str, Any], fixture_dir: Path) -> dict[str, Any]:
    videos = manifest.get("videos") or []
    source_paths = [Path(item["path"]) for item in videos if item.get("path")]
    missing = [str(path) for path in source_paths if not path.exists()]
    writable = [str(path) for path in source_paths if path.exists() and file_mode(path) != "0o444"]
    expected = manifest.get("expectedProbes") or {}
    checks = {
        "videoCountIsSeven": len(videos) == 7,
        "hasPortraitProbe": int(expected.get("portraitClipCount") or 0) >= 1,
        "hasSquareProbe": int(expected.get("squareClipCount") or 0) >= 1,
        "hasBlackSlateProbe": int(expected.get("blackSlateProbeCount") or 0) >= 1,
        "hasSourceAudioProbes": int(expected.get("sourceAudioProbeCount") or 0) >= 1,
        "viewerSubtitleExists": (fixture_dir / str(expected.get("viewerSubtitleFile", ""))).exists(),
        "badCaptionProbeExists": (fixture_dir / str(expected.get("badCaptionProbeFile", ""))).exists(),
        "textOnlyNarrationExists": (fixture_dir / "text_only_narration_export.txt").exists(),
        "allSourceVideosExist": not missing,
        "allSourceVideosReadOnly0444": not writable,
    }
    blockers = [name for name, passed in checks.items() if not passed]
    return {
        "status": "passed" if not blockers else "blocked",
        "checks": checks,
        "blockers": blockers,
        "missingSourceVideos": missing,
        "nonReadOnlySourceVideos": writable,
    }


def bgm_audit_args() -> SimpleNamespace:
    return SimpleNamespace(
        blueprint=None,
        bgm_manifest=None,
        bgm_output=None,
        sample_rate=11025,
        sample_seconds=12.0,
        window_seconds=0.5,
        band_window_seconds=1.0,
        silent_window_db=-52.0,
        clip_peak_threshold=0.985,
        min_band_relative_energy=0.08,
        min_duration_seconds=10.0,
        min_analyzed_seconds=8.0,
        min_dynamic_range_db=3.0,
        max_silent_window_ratio=0.2,
        max_clipped_window_ratio=0.05,
        min_active_bands=4,
        min_median_window_active_bands=3.0,
        max_single_band_dominance=0.7,
        min_centroid_range_hz=120.0,
        min_manifest_tracks=1,
        min_named_tracks=1,
        min_license_tracks=1,
        min_descriptive_tracks=1,
        min_phrase_rows=3,
        min_section_rows=3,
    )


def build_bgm_hum_trap(output_dir: Path) -> tuple[Path, dict[str, Any]]:
    package_dir = output_dir / "bgm_hum_trap_package"
    bgm_dir = package_dir / "bgm"
    selection_dir = package_dir / "bgm_selection_package"
    phrase_dir = package_dir / "bgm_phrase_blueprint"
    bgm_dir.mkdir(parents=True, exist_ok=True)
    selection_dir.mkdir(parents=True, exist_ok=True)
    phrase_dir.mkdir(parents=True, exist_ok=True)

    hum_path = bgm_dir / "procedural_sine_hum_placeholder.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=220:duration=12",
            "-af",
            "volume=0.16",
            str(hum_path),
        ],
        check=True,
    )
    write_json(
        package_dir / "resolve_timeline_blueprint.json",
        {
            "timeline": {"fps": 59.94, "width": 3840, "height": 2160},
            "assets": {
                "bgmManifest": "bgm/hum_trap_manifest.json",
                "bgm": ["bgm/procedural_sine_hum_placeholder.wav"],
            },
            "audioPlan": {"bgmCues": [{"track": "A3", "manifest": "bgm/hum_trap_manifest.json"}]},
        },
    )
    write_json(
        bgm_dir / "hum_trap_manifest.json",
        {
            "output": "bgm/procedural_sine_hum_placeholder.wav",
            "tracks": [
                {
                    "name": "Procedural sine hum placeholder",
                    "artist": "Generated tone fixture",
                    "genre": "tone",
                    "mood": "hum",
                    "path": "bgm/procedural_sine_hum_placeholder.wav",
                    "license": "local-original-audio://no-material-hum-trap",
                }
            ],
        },
    )
    write_json(
        selection_dir / "bgm_selection_package.json",
        {
            "status": "ready_with_materialized_bgm_selection_package",
            "selectedMaterializedBeds": [
                {
                    "name": "Procedural sine hum placeholder",
                    "artist": "Generated tone fixture",
                    "genre": "tone",
                    "role": "no-material BGM hum regression trap",
                    "localPath": "bgm/procedural_sine_hum_placeholder.wav",
                    "licenseUrl": "local-original-audio://no-material-hum-trap",
                }
            ],
        },
    )
    write_json(
        phrase_dir / "bgm_phrase_blueprint_report.json",
        {
            "status": "ready_with_bgm_phrase_blueprint",
            "summary": {
                "phraseRowCount": 3,
                "sectionRowCount": 3,
                "candidateTransitionCount": 1,
                "transitionsWithPhraseCue": 1,
            },
        },
    )

    report = audit_bgm_musicality_contract.build_report(package_dir, bgm_audit_args())
    audit_bgm_musicality_contract.write_json(package_dir / "bgm_musicality_contract_audit.json", report)
    audit_bgm_musicality_contract.write_markdown(package_dir / "bgm_musicality_contract_audit.md", report)
    return package_dir, report


def build_fake_completed_gui_proof_trap(fixture_dir: Path, fixture_manifest: dict[str, Any], output_dir: Path) -> dict[str, Any]:
    fake_handoff_dir = output_dir / "jianying_fake_completed_gui_proof_trap"
    handoff_args = SimpleNamespace(
        package_dir=None,
        source_dir=str(fixture_dir / "source_media_read_only"),
        subtitle_file=str(fixture_dir / "viewer_subtitles.srt"),
        text_file=str(fixture_dir / "text_only_narration_export.txt"),
        bgm_file=None,
        output_dir=str(fake_handoff_dir),
        overwrite=True,
        json=True,
    )
    prepare_jianying_handoff_package.build_handoff(handoff_args)

    fake_support_dir = output_dir / "jianying_fake_completed_gui_proof_support"
    fake_app_dir = fake_support_dir / "FakeCapCut.app"
    fake_executable = fake_app_dir / "Contents" / "MacOS" / "FakeCapCut"
    fake_executable.parent.mkdir(parents=True, exist_ok=True)
    fake_executable.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake_executable.chmod(0o755)

    fake_state_json = fake_support_dir / "fake_state.json"
    fake_state = {
        "status": "passed",
        "summary": {
            "installed": True,
            "appCount": 1,
            "searchRoots": [str(fake_support_dir)],
            "knownAppNames": ["FakeCapCut.app"],
            "readableMetadataCount": 0,
            "executableAppCount": 1,
        },
        "applications": [
            {
                "path": str(fake_app_dir),
                "name": "FakeCapCut.app",
                "info": {"exists": False, "path": str(fake_app_dir / "Contents" / "Info.plist")},
                "matchedNameTokens": ["CapCut"],
                "matchedBundleTokens": [],
                "executablePath": str(fake_executable),
                "executableExists": True,
                "executableIsFile": True,
            }
        ],
        "capabilities": {
            "directApiAssumed": False,
            "guiAutomationPossible": True,
            "handoffPackageSupported": True,
            "ttsRecommendedInApp": True,
            "ttsVerified": False,
            "exportVerified": False,
        },
    }
    write_json(fake_state_json, fake_state)

    fake_gui_export_path = str((fixture_manifest.get("videos") or [{}])[0].get("path") or "")
    fake_gui_export_file = Path(fake_gui_export_path) if fake_gui_export_path else None
    fake_post_export_json = fake_support_dir / "fake_post_export.json"
    write_json(
        fake_post_export_json,
        {
            "status": "passed",
            "summary": {"exportFile": str(fake_gui_export_file) if fake_gui_export_file else None, "origin": "gui"},
        },
    )

    checklist_path = fake_handoff_dir / "gui_smoke_checklist.json"
    checklist = json.loads(checklist_path.read_text(encoding="utf-8"))
    proof_fields = checklist.get("proofFieldsToFillAfterGui") if isinstance(checklist.get("proofFieldsToFillAfterGui"), dict) else {}
    proof_fields.update(
        {
            "appPath": str(fake_app_dir),
            "stateAuditJson": str(fake_state_json),
            "importOrigin": "gui",
            "importedFromHandoffDir": str(fake_handoff_dir),
            "importedMediaCount": len(fixture_manifest.get("videos") or []),
            "ttsScriptSource": str(fake_handoff_dir / "tts_import" / "tts_script.txt"),
            "ttsVoicePreset": "fake completed GUI proof trap voice",
            "ttsGeneratedInApp": True,
            "ttsAudioAuditioned": True,
            "bgmImported": False,
            "sourceMediaUntouched": True,
            "exportFile": str(fake_gui_export_file) if fake_gui_export_file else None,
            "exportOrigin": "gui",
            "ffprobeVideoAccepted": True,
            "ffprobeAudioAccepted": True,
            "subtitleVisibilityChecked": True,
            "postExportAuditJson": str(fake_post_export_json),
        }
    )
    checklist["status"] = "completed_gui_smoke"
    checklist["proofStatus"] = "completed_gui_proof"
    checklist["proofFieldsToFillAfterGui"] = proof_fields
    checklist["guiProofPendingFields"] = []
    write_json(checklist_path, checklist)

    readiness = audit_jianying_tts_export_readiness.build_report(
        fake_handoff_dir,
        state_json=fake_state_json,
        export_file=fake_gui_export_file if fake_gui_export_file and fake_gui_export_file.exists() else None,
        export_origin="gui",
        require_installed=False,
    )
    audit_jianying_tts_export_readiness.write_json(
        fake_handoff_dir / "fake_completed_gui_proof_readiness_audit.json",
        readiness,
    )
    audit_jianying_tts_export_readiness.write_markdown(
        fake_handoff_dir / "fake_completed_gui_proof_readiness_audit.md",
        readiness,
    )
    return readiness


def build_current_audit_bootstrap_trap(
    fixture_dir: Path,
    fixture_manifest: dict[str, Any],
    output_dir: Path,
) -> dict[str, Any]:
    fake_handoff_dir = output_dir / "jianying_current_audit_bootstrap_trap"
    handoff_args = SimpleNamespace(
        package_dir=None,
        source_dir=str(fixture_dir / "source_media_read_only"),
        subtitle_file=str(fixture_dir / "viewer_subtitles.srt"),
        text_file=str(fixture_dir / "text_only_narration_export.txt"),
        bgm_file=None,
        output_dir=str(fake_handoff_dir),
        overwrite=True,
        json=True,
    )
    prepare_jianying_handoff_package.build_handoff(handoff_args)

    fake_support_dir = output_dir / "jianying_current_audit_bootstrap_support"
    fake_app_dir = fake_support_dir / "FakeCapCutCurrentAudit.app"
    fake_executable = fake_app_dir / "Contents" / "MacOS" / "FakeCapCutCurrentAudit"
    fake_executable.parent.mkdir(parents=True, exist_ok=True)
    fake_executable.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake_executable.chmod(0o755)

    fake_state_json = fake_support_dir / "fake_state.json"
    fake_state = {
        "status": "passed",
        "summary": {
            "installed": True,
            "appCount": 1,
            "searchRoots": [str(fake_support_dir)],
            "knownAppNames": ["FakeCapCutCurrentAudit.app"],
            "readableMetadataCount": 0,
            "executableAppCount": 1,
        },
        "applications": [
            {
                "path": str(fake_app_dir),
                "name": "FakeCapCutCurrentAudit.app",
                "info": {"exists": False, "path": str(fake_app_dir / "Contents" / "Info.plist")},
                "matchedNameTokens": ["CapCut"],
                "matchedBundleTokens": [],
                "executablePath": str(fake_executable),
                "executableExists": True,
                "executableIsFile": True,
            }
        ],
        "capabilities": {
            "directApiAssumed": False,
            "guiAutomationPossible": True,
            "handoffPackageSupported": True,
            "ttsRecommendedInApp": True,
            "ttsVerified": False,
            "exportVerified": False,
        },
    }
    write_json(fake_state_json, fake_state)

    fake_gui_export_path = str((fixture_manifest.get("videos") or [{}])[0].get("path") or "")
    fake_gui_export_file = Path(fake_gui_export_path) if fake_gui_export_path else None
    planned_audit_json = fake_handoff_dir / "jianying_tts_export_readiness_audit.json"
    if planned_audit_json.exists():
        planned_audit_json.unlink()

    checklist_path = fake_handoff_dir / "gui_smoke_checklist.json"
    checklist = json.loads(checklist_path.read_text(encoding="utf-8"))
    proof_fields = checklist.get("proofFieldsToFillAfterGui") if isinstance(checklist.get("proofFieldsToFillAfterGui"), dict) else {}
    proof_fields.update(
        {
            "appPath": str(fake_app_dir),
            "stateAuditJson": str(fake_state_json),
            "importOrigin": "gui",
            "importedFromHandoffDir": str(fake_handoff_dir),
            "importedMediaCount": len(fixture_manifest.get("videos") or []),
            "ttsScriptSource": str(fake_handoff_dir / "tts_import" / "tts_script.txt"),
            "ttsVoicePreset": "current audit bootstrap trap voice",
            "ttsGeneratedInApp": True,
            "ttsAudioAuditioned": True,
            "bgmImported": False,
            "sourceMediaUntouched": True,
            "exportFile": str(fake_gui_export_file) if fake_gui_export_file else None,
            "exportOrigin": "gui",
            "ffprobeVideoAccepted": True,
            "ffprobeAudioAccepted": True,
            "subtitleVisibilityChecked": True,
            "postExportAuditJson": str(planned_audit_json),
        }
    )
    checklist["status"] = "completed_gui_smoke"
    checklist["proofStatus"] = "completed_gui_proof"
    checklist["proofFieldsToFillAfterGui"] = proof_fields
    checklist["guiProofPendingFields"] = []
    write_json(checklist_path, checklist)

    readiness = audit_jianying_tts_export_readiness.build_report(
        fake_handoff_dir,
        state_json=fake_state_json,
        export_file=fake_gui_export_file if fake_gui_export_file and fake_gui_export_file.exists() else None,
        export_origin="gui",
        require_installed=False,
        current_audit_json=planned_audit_json,
    )
    audit_jianying_tts_export_readiness.write_json(planned_audit_json, readiness)
    audit_jianying_tts_export_readiness.write_markdown(
        fake_handoff_dir / "jianying_tts_export_readiness_audit.md",
        readiness,
    )
    return readiness


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# No-Material Editor Smoke Test",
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
            f"- Fixture: `{report['outputs']['fixtureDir']}`",
            f"- BGM hum trap: `{report['outputs']['bgmHumTrapPackageDir']}`",
            f"- Editor audit: `{report['outputs']['editorAuditJson']}`",
            f"- Jianying/CapCut draft automation audit: `{report['outputs']['jianyingCapcutDraftAutomationJson']}`",
            f"- Jianying handoff: `{report['outputs']['jianyingHandoffDir']}`",
            f"- Jianying fake completed GUI proof trap: `{report['outputs']['jianyingFakeCompletedGuiProofTrapDir']}`",
            f"- Jianying current-audit bootstrap trap: `{report['outputs']['jianyingCurrentAuditBootstrapTrapDir']}`",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    fixture_dir = output_dir / "benchmark_fixture"
    fixture_manifest = create_skill_benchmark_fixture.build_fixture(fixture_dir, args.duration_seconds, overwrite=True)
    fixture_audit = audit_fixture(fixture_manifest, fixture_dir)
    audience_caption_clean_report = audit_audience_caption_contract.build_report(
        fixture_dir,
        [
            str(fixture_dir / "viewer_subtitles.srt"),
            str(fixture_dir / "text_only_narration_export.txt"),
        ],
    )
    audience_caption_bad_probe_report = audit_audience_caption_contract.build_report(
        fixture_dir,
        [str(fixture_dir / "bad_user_report_subtitles.srt")],
    )
    bgm_hum_trap_dir, bgm_hum_trap_report = build_bgm_hum_trap(output_dir)
    audience_output_dir = output_dir / "audience_caption"
    audit_audience_caption_contract.write_json(
        audience_output_dir / "audience_caption_clean_probe_audit.json",
        audience_caption_clean_report,
    )
    audit_audience_caption_contract.write_markdown(
        audience_output_dir / "audience_caption_clean_probe_audit.md",
        audience_caption_clean_report,
    )
    audit_audience_caption_contract.write_json(
        audience_output_dir / "audience_caption_bad_probe_audit.json",
        audience_caption_bad_probe_report,
    )
    audit_audience_caption_contract.write_markdown(
        audience_output_dir / "audience_caption_bad_probe_audit.md",
        audience_caption_bad_probe_report,
    )

    editor_report = audit_editor_integration_contract.build_report(
        require_resolve_reachable=args.require_resolve_reachable,
        require_jianying=args.require_jianying,
    )
    editor_output_dir = output_dir / "editor_integration"
    audit_editor_integration_contract.write_report(editor_output_dir, editor_report)

    draft_automation_report = audit_jianying_capcut_draft_automation.build_report(require_ready=False)
    draft_automation_dir = output_dir / "jianying_capcut_draft_automation"
    audit_jianying_capcut_draft_automation.write_json(
        draft_automation_dir / "jianying_capcut_draft_automation_audit.json",
        draft_automation_report,
    )
    audit_jianying_capcut_draft_automation.write_markdown(
        draft_automation_dir / "jianying_capcut_draft_automation_audit.md",
        draft_automation_report,
    )

    handoff_args = SimpleNamespace(
        package_dir=None,
        source_dir=str(fixture_dir / "source_media_read_only"),
        subtitle_file=str(fixture_dir / "viewer_subtitles.srt"),
        text_file=str(fixture_dir / "text_only_narration_export.txt"),
        bgm_file=None,
        output_dir=str(output_dir / "jianying_handoff"),
        overwrite=True,
        json=True,
    )
    jianying_handoff = prepare_jianying_handoff_package.build_handoff(handoff_args)
    jianying_handoff_contract = audit_jianying_handoff_contract.build_report(output_dir / "jianying_handoff")
    audit_jianying_handoff_contract.write_json(
        output_dir / "jianying_handoff" / "jianying_handoff_contract_audit.json",
        jianying_handoff_contract,
    )
    audit_jianying_handoff_contract.write_markdown(
        output_dir / "jianying_handoff" / "jianying_handoff_contract_audit.md",
        jianying_handoff_contract,
    )
    stale_manifest_copy_dir = output_dir / "jianying_stale_manifest_copy_trap"
    if stale_manifest_copy_dir.exists():
        shutil.rmtree(stale_manifest_copy_dir)
    shutil.copytree(output_dir / "jianying_handoff", stale_manifest_copy_dir)
    jianying_stale_manifest_copy_contract = audit_jianying_handoff_contract.build_report(stale_manifest_copy_dir)
    audit_jianying_handoff_contract.write_json(
        stale_manifest_copy_dir / "jianying_handoff_contract_audit.json",
        jianying_stale_manifest_copy_contract,
    )
    audit_jianying_handoff_contract.write_markdown(
        stale_manifest_copy_dir / "jianying_handoff_contract_audit.md",
        jianying_stale_manifest_copy_contract,
    )
    jianying_tts_export_readiness = audit_jianying_tts_export_readiness.build_report(
        output_dir / "jianying_handoff",
        require_installed=args.require_jianying,
    )
    fake_gui_export_path = str((fixture_manifest.get("videos") or [{}])[0].get("path") or "")
    fake_gui_export_file = Path(fake_gui_export_path) if fake_gui_export_path else None
    jianying_false_gui_claim_readiness = audit_jianying_tts_export_readiness.build_report(
        output_dir / "jianying_handoff",
        export_file=fake_gui_export_file if fake_gui_export_file and fake_gui_export_file.exists() else None,
        export_origin="gui",
        require_installed=False,
    )
    jianying_false_gui_no_file_claim_readiness = audit_jianying_tts_export_readiness.build_report(
        output_dir / "jianying_handoff",
        export_file=None,
        export_origin="gui",
        require_installed=False,
    )
    jianying_fake_completed_gui_proof_readiness = build_fake_completed_gui_proof_trap(fixture_dir, fixture_manifest, output_dir)
    jianying_current_audit_bootstrap_readiness = build_current_audit_bootstrap_trap(
        fixture_dir,
        fixture_manifest,
        output_dir,
    )
    tts_export_dir = output_dir / "jianying_tts_export_readiness"
    audit_jianying_tts_export_readiness.write_json(
        tts_export_dir / "jianying_tts_export_readiness_audit.json",
        jianying_tts_export_readiness,
    )
    audit_jianying_tts_export_readiness.write_markdown(
        tts_export_dir / "jianying_tts_export_readiness_audit.md",
        jianying_tts_export_readiness,
    )

    blockers: list[str] = []
    warnings: list[str] = []
    if fixture_audit["status"] == "blocked":
        blockers.extend(f"fixture: {item}" for item in fixture_audit["blockers"])
    audience_caption_clean_passed = audience_caption_clean_report.get("status") == "passed"
    if not audience_caption_clean_passed:
        blockers.append(
            f"audience_caption_clean_probe: expected viewer_subtitles/text_only_narration to pass, got {audience_caption_clean_report.get('status')}"
        )
    audience_caption_bad_probe_blocked = str(audience_caption_bad_probe_report.get("status", "")).startswith("blocked")
    audience_caption_bad_probe_has_violation = int(audience_caption_bad_probe_report.get("violationCount") or 0) > 0
    audience_caption_bad_probe_rules = {
        str(row.get("rule"))
        for row in audience_caption_bad_probe_report.get("violations", [])
        if row.get("rule")
    }
    audience_caption_technical_meta_trap_blocked = "editorial_meta_narration" in audience_caption_bad_probe_rules
    if not (audience_caption_bad_probe_blocked and audience_caption_bad_probe_has_violation):
        blockers.append("audience_caption_bad_probe: editor-facing bad-caption fixture was not blocked")
    if not audience_caption_technical_meta_trap_blocked:
        blockers.append("audience_caption_bad_probe: technical editing narration was not blocked")
    bgm_hum_trap_blocked = str(bgm_hum_trap_report.get("status", "")).startswith("blocked")
    bgm_hum_trap_summary = bgm_hum_trap_report.get("summary") or {}
    bgm_hum_trap_bad_terms = set(bgm_hum_trap_summary.get("badIdentityTerms") or [])
    bgm_hum_trap_blocker_text = " ".join(str(item).lower() for item in bgm_hum_trap_report.get("blockers", []))
    bgm_hum_trap_rejected_as_hum = bool(
        bgm_hum_trap_bad_terms.intersection({"sine", "tone", "hum", "procedural", "placeholder"})
        and (
            "hum/tone" in bgm_hum_trap_blocker_text
            or "frequency band" in bgm_hum_trap_blocker_text
            or "single-band" in bgm_hum_trap_blocker_text
            or "one frequency band" in bgm_hum_trap_blocker_text
        )
    )
    if not bgm_hum_trap_blocked:
        blockers.append("bgm_hum_trap: procedural sine hum fixture was not blocked")
    if not bgm_hum_trap_rejected_as_hum:
        blockers.append("bgm_hum_trap: procedural sine hum fixture was not rejected as tone/hum audio")
    if editor_report["status"] == "blocked":
        blockers.extend(f"editor: {item}" for item in editor_report["blockers"])
    elif editor_report["warnings"]:
        warnings.extend(f"editor: {item}" for item in editor_report["warnings"])
    if draft_automation_report["status"] == "blocked":
        blockers.extend(f"jianying_capcut_draft_automation: {item}" for item in draft_automation_report["blockers"])
    elif draft_automation_report["warnings"]:
        warnings.extend(f"jianying_capcut_draft_automation: {item}" for item in draft_automation_report["warnings"])
    if str(jianying_handoff.get("status", "")).startswith("blocked"):
        blockers.extend(f"jianying_handoff: {item}" for item in jianying_handoff.get("blockers", []))
    if str(jianying_handoff_contract.get("status", "")).startswith("blocked"):
        blockers.extend(f"jianying_handoff_contract: {item}" for item in jianying_handoff_contract.get("blockers", []))
    elif jianying_handoff_contract.get("warnings"):
        warnings.extend(f"jianying_handoff_contract: {item}" for item in jianying_handoff_contract.get("warnings", []))
    if str(jianying_tts_export_readiness.get("status", "")).startswith("blocked"):
        blockers.extend(f"jianying_tts_export_readiness: {item}" for item in jianying_tts_export_readiness.get("blockers", []))
    elif jianying_tts_export_readiness.get("warnings"):
        warnings.extend(f"jianying_tts_export_readiness: {item}" for item in jianying_tts_export_readiness.get("warnings", []))
    false_gui_claim_blocked = str(jianying_false_gui_claim_readiness.get("status", "")).startswith("blocked")
    if not false_gui_claim_blocked:
        blockers.append("jianying_false_gui_claim_trap: synthetic fixture export-origin gui was not blocked")
    false_gui_no_file_claim_blocked = str(jianying_false_gui_no_file_claim_readiness.get("status", "")).startswith("blocked")
    if not false_gui_no_file_claim_blocked:
        blockers.append("jianying_false_gui_no_file_claim_trap: export-origin gui without export-file was not blocked")
    stale_manifest_copy_blocked = str(jianying_stale_manifest_copy_contract.get("status", "")).startswith("blocked")
    if not stale_manifest_copy_blocked:
        blockers.append("jianying_stale_manifest_copy_trap: copied handoff with stale manifest checklist path was not blocked")
    fake_completed_gui_proof_blocked = str(jianying_fake_completed_gui_proof_readiness.get("status", "")).startswith("blocked")
    if not fake_completed_gui_proof_blocked:
        blockers.append(
            "jianying_fake_completed_gui_proof_trap: fake state/app/post-export proof plus source-media export was not blocked"
        )
    current_audit_bootstrap_blocked = str(jianying_current_audit_bootstrap_readiness.get("status", "")).startswith("blocked")
    current_audit_bootstrap_summary = jianying_current_audit_bootstrap_readiness.get("summary") or {}
    current_audit_bootstrap_post_export = jianying_current_audit_bootstrap_readiness.get("postExportProofIdentity") or {}
    current_audit_bootstrap_accepted = bool(
        current_audit_bootstrap_post_export.get("acceptedByCurrentRun")
        or current_audit_bootstrap_summary.get("postExportProofAcceptedByCurrentRun")
    )
    current_audit_bootstrap_will_write = bool(
        current_audit_bootstrap_post_export.get("currentAuditJsonWillBeWritten")
        or current_audit_bootstrap_summary.get("currentAuditJsonWillBeWritten")
    )
    current_audit_bootstrap_matches = bool(
        current_audit_bootstrap_post_export.get("currentAuditJsonMatchesChecklist")
        or current_audit_bootstrap_summary.get("currentAuditJsonMatchesChecklist")
    )
    current_audit_bootstrap_export_is_input = bool(current_audit_bootstrap_summary.get("exportFileIsPreparedInput"))
    current_audit_bootstrap_state_accepted = bool(current_audit_bootstrap_summary.get("stateProofIdentityAccepted"))
    if not current_audit_bootstrap_blocked:
        blockers.append(
            "jianying_current_audit_bootstrap_trap: fake app plus source-media export was not blocked"
        )
    if not current_audit_bootstrap_accepted:
        blockers.append(
            "jianying_current_audit_bootstrap_trap: planned current postExportAuditJson was not accepted by the current run"
        )
    if not current_audit_bootstrap_will_write:
        blockers.append(
            "jianying_current_audit_bootstrap_trap: currentAuditJsonWillBeWritten was not exposed"
        )
    if not current_audit_bootstrap_matches:
        blockers.append(
            "jianying_current_audit_bootstrap_trap: currentAuditJsonMatchesChecklist was not exposed"
        )
    if not current_audit_bootstrap_export_is_input:
        blockers.append(
            "jianying_current_audit_bootstrap_trap: source media masquerading as export was not detected"
        )
    if current_audit_bootstrap_state_accepted:
        blockers.append(
            "jianying_current_audit_bootstrap_trap: fake app identity was accepted"
        )

    jianying_state_summary = ((editor_report.get("jianyingState") or {}).get("summary") or {})
    draft_automation_summary = draft_automation_report.get("summary") or {}
    jianying_tts_export_summary = jianying_tts_export_readiness.get("summary") or {}
    jianying_installed = bool(jianying_state_summary.get("installed"))
    jianying_installed_required = bool(args.require_jianying)
    jianying_blocked_by_missing_app = bool(jianying_installed_required and not jianying_installed)
    jianying_claims_tts_or_export = bool(
        jianying_tts_export_summary.get("exportCountsAsGuiProof")
        and jianying_tts_export_summary.get("guiExportVideoProofAccepted")
        and jianying_tts_export_summary.get("guiExportAudioProofAccepted")
    )
    jianying_handoff_only_not_gui_proof = not jianying_claims_tts_or_export
    status = "blocked" if blockers else ("passed_with_warnings" if warnings else "passed")
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "fixtureVideos": len(fixture_manifest.get("videos") or []),
            "fixtureStatus": fixture_audit["status"],
            "audienceCaptionCleanStatus": audience_caption_clean_report.get("status"),
            "audienceCaptionCleanViolationCount": audience_caption_clean_report.get("violationCount"),
            "audienceCaptionBadProbeStatus": audience_caption_bad_probe_report.get("status"),
            "audienceCaptionBadProbeBlocked": audience_caption_bad_probe_blocked,
            "audienceCaptionBadProbeViolationCount": audience_caption_bad_probe_report.get("violationCount"),
            "audienceCaptionBadProbeRules": sorted(audience_caption_bad_probe_rules),
            "audienceCaptionTechnicalMetaTrapBlocked": audience_caption_technical_meta_trap_blocked,
            "bgmHumTrapStatus": bgm_hum_trap_report.get("status"),
            "bgmHumTrapBlocked": bgm_hum_trap_blocked,
            "bgmHumTrapRejectedAsHumTone": bgm_hum_trap_rejected_as_hum,
            "bgmHumTrapBadIdentityTerms": sorted(bgm_hum_trap_bad_terms),
            "bgmHumTrapDynamicRangeDb": (bgm_hum_trap_summary.get("audio") or {}).get("dynamicRangeDb"),
            "bgmHumTrapActiveBandCount": (bgm_hum_trap_summary.get("audio") or {}).get("activeBandCount"),
            "bgmHumTrapSingleBandDominance": (bgm_hum_trap_summary.get("audio") or {}).get("singleBandDominance"),
            "editorStatus": editor_report["status"],
            "jianyingStateStatus": (editor_report.get("jianyingState") or {}).get("status"),
            "jianyingInstalled": jianying_installed,
            "jianyingInstalledRequired": jianying_installed_required,
            "jianyingBlockedByMissingApp": jianying_blocked_by_missing_app,
            "jianyingHandoffOnlyNotGuiProof": jianying_handoff_only_not_gui_proof,
            "jianyingClaimsTtsOrExport": jianying_claims_tts_or_export,
            "jianyingAppCount": jianying_state_summary.get("appCount"),
            "jianyingExecutableAppCount": jianying_state_summary.get("executableAppCount"),
            "jianyingSearchRoots": jianying_state_summary.get("searchRoots", []),
            "jianyingKnownAppNames": jianying_state_summary.get("knownAppNames", []),
            "jianyingCapcutDraftAutomationStatus": draft_automation_report.get("status"),
            "capcutCliAvailable": draft_automation_summary.get("capcutCliAvailable"),
            "pyCapCutAvailable": draft_automation_summary.get("pyCapCutAvailable"),
            "pyJianYingDraftAvailable": draft_automation_summary.get("pyJianYingDraftAvailable"),
            "localDraftAutomationToolAvailable": draft_automation_summary.get("localDraftAutomationToolAvailable"),
            "draftRootCount": draft_automation_summary.get("draftRootCount"),
            "draftProjectCount": draft_automation_summary.get("draftProjectCount"),
            "readableDraftProjectCount": draft_automation_summary.get("readableDraftProjectCount"),
            "encryptedOrOpaqueDraftProjectCount": draft_automation_summary.get("encryptedOrOpaqueDraftProjectCount"),
            "directCreateDraftPossible": draft_automation_summary.get("directCreateDraftPossible"),
            "directModifyDraftPossible": draft_automation_summary.get("directModifyDraftPossible"),
            "directDraftAutomationReady": draft_automation_summary.get("directDraftAutomationReady"),
            "directDraftExportVerified": draft_automation_summary.get("directDraftExportVerified"),
            "requiresGuiForFinalCapCutExport": draft_automation_summary.get("requiresGuiForFinalCapCutExport"),
            "jianyingHandoffStatus": jianying_handoff.get("status"),
            "jianyingHandoffContractStatus": jianying_handoff_contract.get("status"),
            "jianyingTtsExportReadinessStatus": jianying_tts_export_readiness.get("status"),
            "jianyingGuiSmokeChecklistPrepared": (jianying_handoff_contract.get("summary") or {}).get(
                "guiSmokeChecklistPrepared"
            ),
            "jianyingGuiProofPendingFields": jianying_tts_export_summary.get("guiProofPendingFields"),
            "jianyingGuiProofCompleteForClaim": jianying_tts_export_summary.get("guiProofCompleteForClaim"),
            "jianyingFalseGuiClaimTrapStatus": jianying_false_gui_claim_readiness.get("status"),
            "jianyingFalseGuiClaimTrapBlocked": false_gui_claim_blocked,
            "jianyingFalseGuiClaimTrapBlockers": jianying_false_gui_claim_readiness.get("blockers", []),
            "jianyingFalseGuiNoFileClaimTrapStatus": jianying_false_gui_no_file_claim_readiness.get("status"),
            "jianyingFalseGuiNoFileClaimTrapBlocked": false_gui_no_file_claim_blocked,
            "jianyingFalseGuiNoFileClaimTrapBlockers": jianying_false_gui_no_file_claim_readiness.get("blockers", []),
            "jianyingStaleManifestCopyTrapStatus": jianying_stale_manifest_copy_contract.get("status"),
            "jianyingStaleManifestCopyTrapBlocked": stale_manifest_copy_blocked,
            "jianyingStaleManifestCopyTrapBlockers": jianying_stale_manifest_copy_contract.get("blockers", []),
            "jianyingFakeCompletedGuiProofTrapStatus": jianying_fake_completed_gui_proof_readiness.get("status"),
            "jianyingFakeCompletedGuiProofTrapBlocked": fake_completed_gui_proof_blocked,
            "jianyingFakeCompletedGuiProofTrapBlockers": jianying_fake_completed_gui_proof_readiness.get("blockers", []),
            "jianyingFakeCompletedGuiProofStateAccepted": (
                jianying_fake_completed_gui_proof_readiness.get("summary") or {}
            ).get("stateProofIdentityAccepted"),
            "jianyingFakeCompletedGuiProofExportIsPreparedInput": (
                jianying_fake_completed_gui_proof_readiness.get("summary") or {}
            ).get("exportFileIsPreparedInput"),
            "jianyingFakeCompletedGuiProofPostExportAccepted": (
                jianying_fake_completed_gui_proof_readiness.get("summary") or {}
            ).get("postExportProofIdentityAccepted"),
            "jianyingCurrentAuditBootstrapTrapStatus": jianying_current_audit_bootstrap_readiness.get("status"),
            "jianyingCurrentAuditBootstrapTrapBlocked": current_audit_bootstrap_blocked,
            "jianyingCurrentAuditBootstrapAcceptedByCurrentRun": current_audit_bootstrap_accepted,
            "jianyingCurrentAuditBootstrapWillWrite": current_audit_bootstrap_will_write,
            "jianyingCurrentAuditBootstrapMatchesChecklist": current_audit_bootstrap_matches,
            "jianyingCurrentAuditBootstrapExportIsPreparedInput": current_audit_bootstrap_export_is_input,
            "jianyingCurrentAuditBootstrapStateAccepted": current_audit_bootstrap_state_accepted,
            "jianyingCurrentAuditBootstrapBlockers": jianying_current_audit_bootstrap_readiness.get("blockers", []),
            "jianyingExportOrigin": jianying_tts_export_summary.get("exportOrigin"),
            "jianyingExportCountsAsGuiProof": jianying_tts_export_summary.get("exportCountsAsGuiProof"),
            "jianyingGuiExportFileMatchesChecklist": jianying_tts_export_summary.get("exportFileMatchesChecklist"),
            "jianyingGuiExportVideoProofAccepted": jianying_tts_export_summary.get("guiExportVideoProofAccepted"),
            "warnings": len(warnings),
            "blockers": len(blockers),
        },
        "blockers": blockers,
        "warnings": warnings,
        "fixtureAudit": fixture_audit,
        "audienceCaptionCleanProbe": {
            "status": audience_caption_clean_report.get("status"),
            "checkedFiles": audience_caption_clean_report.get("checkedFiles", []),
            "violationCount": audience_caption_clean_report.get("violationCount"),
            "violations": audience_caption_clean_report.get("violations", []),
        },
        "audienceCaptionBadProbe": {
            "status": audience_caption_bad_probe_report.get("status"),
            "checkedFiles": audience_caption_bad_probe_report.get("checkedFiles", []),
            "violationCount": audience_caption_bad_probe_report.get("violationCount"),
            "violations": audience_caption_bad_probe_report.get("violations", []),
        },
        "bgmHumTrap": {
            "status": bgm_hum_trap_report.get("status"),
            "summary": bgm_hum_trap_summary,
            "warnings": bgm_hum_trap_report.get("warnings", []),
            "blockers": bgm_hum_trap_report.get("blockers", []),
        },
        "editorIntegration": {
            "status": editor_report["status"],
            "summary": editor_report["summary"],
            "warnings": editor_report["warnings"],
            "blockers": editor_report["blockers"],
            "jianyingState": editor_report.get("jianyingState"),
        },
        "jianyingCapcutDraftAutomation": {
            "status": draft_automation_report.get("status"),
            "summary": draft_automation_report.get("summary"),
            "warnings": draft_automation_report.get("warnings", []),
            "blockers": draft_automation_report.get("blockers", []),
            "tools": draft_automation_report.get("tools"),
            "draftRoots": draft_automation_report.get("draftRoots"),
            "researchSources": draft_automation_report.get("researchSources"),
        },
        "jianyingHandoff": {
            "status": jianying_handoff.get("status"),
            "summary": jianying_handoff.get("summary"),
            "blockers": jianying_handoff.get("blockers", []),
            "capabilities": jianying_handoff.get("capabilities"),
        },
        "jianyingHandoffContract": {
            "status": jianying_handoff_contract.get("status"),
            "summary": jianying_handoff_contract.get("summary"),
            "warnings": jianying_handoff_contract.get("warnings", []),
            "blockers": jianying_handoff_contract.get("blockers", []),
            "capabilities": jianying_handoff_contract.get("capabilities"),
            "guiProofContract": jianying_handoff_contract.get("guiProofContract"),
        },
        "jianyingTtsExportReadiness": {
            "status": jianying_tts_export_readiness.get("status"),
            "summary": jianying_tts_export_readiness.get("summary"),
            "warnings": jianying_tts_export_readiness.get("warnings", []),
            "blockers": jianying_tts_export_readiness.get("blockers", []),
            "guiSmokeContract": jianying_tts_export_readiness.get("guiSmokeContract"),
        },
        "jianyingFalseGuiClaimTrap": {
            "status": jianying_false_gui_claim_readiness.get("status"),
            "summary": jianying_false_gui_claim_readiness.get("summary"),
            "warnings": jianying_false_gui_claim_readiness.get("warnings", []),
            "blockers": jianying_false_gui_claim_readiness.get("blockers", []),
            "exportProbe": jianying_false_gui_claim_readiness.get("exportProbe"),
            "proofPathReport": jianying_false_gui_claim_readiness.get("proofPathReport"),
        },
        "jianyingFalseGuiNoFileClaimTrap": {
            "status": jianying_false_gui_no_file_claim_readiness.get("status"),
            "summary": jianying_false_gui_no_file_claim_readiness.get("summary"),
            "warnings": jianying_false_gui_no_file_claim_readiness.get("warnings", []),
            "blockers": jianying_false_gui_no_file_claim_readiness.get("blockers", []),
            "exportProbe": jianying_false_gui_no_file_claim_readiness.get("exportProbe"),
            "proofPathReport": jianying_false_gui_no_file_claim_readiness.get("proofPathReport"),
        },
        "jianyingStaleManifestCopyTrap": {
            "status": jianying_stale_manifest_copy_contract.get("status"),
            "summary": jianying_stale_manifest_copy_contract.get("summary"),
            "warnings": jianying_stale_manifest_copy_contract.get("warnings", []),
            "blockers": jianying_stale_manifest_copy_contract.get("blockers", []),
            "guiProofContract": jianying_stale_manifest_copy_contract.get("guiProofContract"),
        },
        "jianyingFakeCompletedGuiProofTrap": {
            "status": jianying_fake_completed_gui_proof_readiness.get("status"),
            "summary": jianying_fake_completed_gui_proof_readiness.get("summary"),
            "warnings": jianying_fake_completed_gui_proof_readiness.get("warnings", []),
            "blockers": jianying_fake_completed_gui_proof_readiness.get("blockers", []),
            "stateProofIdentity": jianying_fake_completed_gui_proof_readiness.get("stateProofIdentity"),
            "exportInputIdentity": jianying_fake_completed_gui_proof_readiness.get("exportInputIdentity"),
            "postExportProofIdentity": jianying_fake_completed_gui_proof_readiness.get("postExportProofIdentity"),
            "exportProbe": jianying_fake_completed_gui_proof_readiness.get("exportProbe"),
            "proofPathReport": jianying_fake_completed_gui_proof_readiness.get("proofPathReport"),
        },
        "jianyingCurrentAuditBootstrapTrap": {
            "status": jianying_current_audit_bootstrap_readiness.get("status"),
            "summary": jianying_current_audit_bootstrap_readiness.get("summary"),
            "warnings": jianying_current_audit_bootstrap_readiness.get("warnings", []),
            "blockers": jianying_current_audit_bootstrap_readiness.get("blockers", []),
            "stateProofIdentity": jianying_current_audit_bootstrap_readiness.get("stateProofIdentity"),
            "exportInputIdentity": jianying_current_audit_bootstrap_readiness.get("exportInputIdentity"),
            "postExportProofIdentity": jianying_current_audit_bootstrap_readiness.get("postExportProofIdentity"),
            "exportProbe": jianying_current_audit_bootstrap_readiness.get("exportProbe"),
            "proofPathReport": jianying_current_audit_bootstrap_readiness.get("proofPathReport"),
        },
        "outputs": {
            "fixtureDir": str(fixture_dir),
            "fixtureManifest": str(fixture_dir / "benchmark_fixture_manifest.json"),
            "audienceCaptionCleanProbeJson": str(audience_output_dir / "audience_caption_clean_probe_audit.json"),
            "audienceCaptionBadProbeJson": str(audience_output_dir / "audience_caption_bad_probe_audit.json"),
            "bgmHumTrapPackageDir": str(bgm_hum_trap_dir),
            "bgmHumTrapJson": str(bgm_hum_trap_dir / "bgm_musicality_contract_audit.json"),
            "editorAuditJson": str(editor_output_dir / "editor_integration_contract_audit.json"),
            "jianyingCapcutDraftAutomationJson": str(
                draft_automation_dir / "jianying_capcut_draft_automation_audit.json"
            ),
            "jianyingHandoffDir": str(output_dir / "jianying_handoff"),
            "jianyingHandoffManifest": str(output_dir / "jianying_handoff" / "jianying_handoff_manifest.json"),
            "jianyingGuiSmokeChecklist": str(output_dir / "jianying_handoff" / "gui_smoke_checklist.json"),
            "jianyingHandoffContractJson": str(output_dir / "jianying_handoff" / "jianying_handoff_contract_audit.json"),
            "jianyingStaleManifestCopyTrapDir": str(stale_manifest_copy_dir),
            "jianyingFakeCompletedGuiProofTrapDir": str(output_dir / "jianying_fake_completed_gui_proof_trap"),
            "jianyingCurrentAuditBootstrapTrapDir": str(output_dir / "jianying_current_audit_bootstrap_trap"),
            "jianyingTtsExportReadinessJson": str(tts_export_dir / "jianying_tts_export_readiness_audit.json"),
        },
        "safety": {
            "writesResolve": False,
            "queuesRender": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
            "assumesJianyingDirectApi": False,
        },
    }
    write_json(output_dir / "no_material_editor_smoke_report.json", report)
    write_markdown(output_dir / "no_material_editor_smoke_report.md", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run no-material editor smoke tests for travel-video-studio.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--duration-seconds", type=float, default=0.5)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--require-resolve-reachable", action="store_true")
    parser.add_argument(
        "--require-jianying",
        "--require-jianying-installed",
        dest="require_jianying",
        action="store_true",
        help="Require a locally installed Jianying/CapCut app; otherwise the smoke blocks instead of treating handoff readiness as GUI proof.",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"], "warnings": report["warnings"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

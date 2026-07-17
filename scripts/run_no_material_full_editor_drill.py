#!/usr/bin/env python3
"""Run the full no-material editor drill for release and toolchain confidence."""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import run_editor_delivery_matrix
import run_jianying_gui_tts_export_smoke
import prepare_jianying_gui_verification_pack
import fill_jianying_gui_proof_fields
import run_resolve_render_export_smoke
import run_no_material_final_render_quality_bundle_smoke
import run_no_material_whole_film_satisfaction_smoke
import run_no_material_one_shot_autonomy_smoke
import run_no_material_forward_test_smoke
import run_skill_release_audit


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


def first_handoff_media(handoff_dir: Path) -> Path | None:
    manifest = load_json(handoff_dir / "jianying_handoff_manifest.json")
    files = manifest.get("files") if isinstance(manifest.get("files"), dict) else {}
    media_rows = files.get("media") if isinstance(files.get("media"), list) else []
    for row in media_rows:
        if not isinstance(row, dict) or not row.get("path"):
            continue
        path = Path(str(row["path"])).expanduser().resolve()
        if path.exists():
            return path
    media_dir = handoff_dir / "media"
    for path in sorted(media_dir.rglob("*")) if media_dir.exists() else []:
        if path.is_file():
            return path.resolve()
    return None


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# No-Material Full Editor Drill",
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
            f"- Skill release audit: `{report['outputs']['skillReleaseAuditJson']}`",
            f"- Editor delivery matrix: `{report['outputs']['editorDeliveryMatrixJson']}`",
            f"- Jianying/CapCut focused smoke: `{report['outputs']['jianyingGuiTtsExportSmokeJson']}`",
            f"- Jianying/CapCut GUI verification pack: `{report['outputs']['jianyingGuiVerificationPackJson']}`",
            f"- Jianying/CapCut proof filler trap: `{report['outputs']['jianyingGuiProofFillerJson']}`",
            f"- Resolve render export smoke: `{report['outputs']['resolveRenderExportSmokeJson']}`",
            f"- Final render quality bundle smoke: `{report['outputs']['finalRenderQualityBundleSmokeJson']}`",
            f"- Whole-film satisfaction smoke: `{report['outputs']['wholeFilmSatisfactionSmokeJson']}`",
            f"- One-shot autonomy smoke: `{report['outputs']['oneShotAutonomySmokeJson']}`",
            f"- Forward-test contract smoke: `{report['outputs']['forwardTestSmokeJson']}`",
        ]
    )
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def status_is_blocked(report: dict[str, Any]) -> bool:
    return str(report.get("status") or "").startswith("blocked")


def status_has_warning(report: dict[str, Any]) -> bool:
    return "warning" in str(report.get("status") or "") or bool(report.get("warnings"))


def compact_report(report: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": report.get("status"),
        "summary": report.get("summary"),
        "blockers": report.get("blockers", []),
        "warnings": report.get("warnings", []),
        "outputs": report.get("outputs"),
        "safety": report.get("safety"),
    }


def resolve_export_args(args: argparse.Namespace, output_dir: Path) -> SimpleNamespace:
    export_args = SimpleNamespace(
        output_dir=str(output_dir / "resolve_render_export_smoke"),
        overwrite=True,
        apply=bool(args.apply_resolve_render_export),
        quality_profile=args.quality_profile,
        resolve_project_name=args.resolve_render_export_project_name,
        resolve_timeline_name=args.resolve_render_export_timeline_name,
        duration_seconds=args.duration_seconds,
        clip_seconds=args.clip_seconds,
        clip_count=args.clip_count,
        timeline_fps=None,
        timeline_width=None,
        timeline_height=None,
        width=None,
        height=None,
        fps=None,
        video_quality=None,
        render_format=args.render_format,
        codec=args.render_codec,
        custom_name=args.render_custom_name,
        timeout_seconds=args.render_timeout_seconds,
        poll_seconds=args.render_poll_seconds,
        interactive=args.interactive,
        min_duration_seconds=args.min_render_duration_seconds,
        min_size_mb=args.min_render_size_mb,
        min_width=None,
        min_height=None,
        min_fps=None,
        min_video_quality=None,
        min_video_bitrate_mbps=None,
        json=True,
    )
    run_resolve_render_export_smoke.apply_quality_profile(export_args)
    return export_args


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    apply_resolve_all = bool(getattr(args, "apply_resolve_all", False))
    apply_resolve_live_write = bool(args.apply_resolve_live_write or apply_resolve_all)
    apply_resolve_delivery_structure = bool(args.apply_resolve_delivery_structure or apply_resolve_all)
    apply_resolve_render_settings = bool(args.apply_resolve_render_settings or apply_resolve_all)

    skill_dir = Path(args.skill_dir).expanduser().resolve()
    release_audit_dir = output_dir / "skill_release_audit"
    release_report = run_skill_release_audit.build_report(
        skill_dir,
        release_audit_dir,
        args.expected_version,
    )
    run_skill_release_audit.write_json(release_audit_dir / "skill_release_audit.json", release_report)
    run_skill_release_audit.write_markdown(release_audit_dir / "skill_release_audit.md", release_report)

    matrix_args = SimpleNamespace(
        output_dir=str(output_dir / "editor_delivery_matrix"),
        overwrite=True,
        require_resolve_reachable=(
            args.require_resolve_reachable
            or apply_resolve_live_write
            or apply_resolve_delivery_structure
            or apply_resolve_render_settings
            or args.apply_resolve_render_export
        ),
        require_jianying=args.require_jianying,
        apply_resolve_all=apply_resolve_all,
        apply_resolve_live_write=apply_resolve_live_write,
        apply_resolve_delivery_structure=apply_resolve_delivery_structure,
        resolve_project_name=args.resolve_project_name,
        resolve_timeline_name=args.resolve_timeline_name,
        resolve_structure_project_name=args.resolve_structure_project_name,
        resolve_structure_timeline_name=args.resolve_structure_timeline_name,
        duration_seconds=args.duration_seconds,
        clip_seconds=args.clip_seconds,
        clip_count=args.clip_count,
        fps=args.fps,
        render_width=3840,
        render_height=2160,
        render_fps=59.94,
        render_video_quality=80000,
        render_min_width=3840,
        render_min_height=2160,
        render_min_fps=50.0,
        render_min_video_quality=80000,
        render_format=args.render_format,
        render_codec=args.render_codec,
        apply_resolve_render_settings=apply_resolve_render_settings,
        resolve_render_project_name=args.resolve_render_project_name,
        resolve_render_timeline_name=args.resolve_render_timeline_name,
        render_settings_timeline_width=3840,
        render_settings_timeline_height=2160,
        json=True,
    )
    matrix_report = run_editor_delivery_matrix.build_report(matrix_args)

    jianying_args = SimpleNamespace(
        output_dir=str(output_dir / "jianying_gui_tts_export_smoke"),
        overwrite=True,
        duration_seconds=args.duration_seconds,
        handoff_dir=None,
        package_dir=None,
        source_dir=None,
        subtitle_file=None,
        text_file=None,
        bgm_file=None,
        state_json=None,
        export_file=None,
        export_origin="unknown",
        require_installed=args.require_jianying,
        json=True,
    )
    jianying_report = run_jianying_gui_tts_export_smoke.build_report(jianying_args)

    jianying_pack_args = SimpleNamespace(
        output_dir=str(output_dir / "jianying_gui_verification_pack"),
        overwrite=True,
        skill_dir=str(skill_dir),
        duration_seconds=args.duration_seconds,
        handoff_dir=None,
        package_dir=None,
        source_dir=None,
        subtitle_file=None,
        text_file=None,
        bgm_file=None,
        state_json=None,
        require_installed=args.require_jianying,
        json=True,
    )
    jianying_pack_report = prepare_jianying_gui_verification_pack.build_report(jianying_pack_args)

    jianying_pack_outputs = jianying_pack_report.get("outputs") if isinstance(jianying_pack_report.get("outputs"), dict) else {}
    jianying_pack_commands = jianying_pack_report.get("commands") if isinstance(jianying_pack_report.get("commands"), dict) else {}
    proof_handoff_dir = Path(str(jianying_pack_outputs.get("handoffDir") or output_dir / "missing_handoff")).expanduser().resolve()
    proof_state_json = Path(str(jianying_pack_commands.get("stateAuditJson") or proof_handoff_dir / "missing_state.json")).expanduser().resolve()
    fake_gui_export = first_handoff_media(proof_handoff_dir) or proof_handoff_dir / "media" / "missing_input_media.mp4"
    proof_filler_args = SimpleNamespace(
        output_dir=str(output_dir / "jianying_gui_proof_filler_trap"),
        overwrite=True,
        skill_dir=str(skill_dir),
        handoff_dir=str(proof_handoff_dir),
        state_json=str(proof_state_json),
        app_path="/Applications/CapCut.app",
        export_file=str(fake_gui_export),
        tts_voice_preset="trap-voice",
        tts_script_source=None,
        imported_media_count=None,
        bgm_imported=False,
        tts_generated_in_app=True,
        tts_audio_auditioned=True,
        source_media_untouched=True,
        subtitle_visibility_checked=True,
        post_export_output_dir=None,
        post_export_audit_json=None,
        apply=True,
        run_post_export_audit=False,
        json=True,
    )
    proof_filler_report = fill_jianying_gui_proof_fields.build_report(proof_filler_args)

    export_args = resolve_export_args(args, output_dir)
    resolve_export_report = run_resolve_render_export_smoke.build_report(export_args)
    final_render_bundle_smoke_args = SimpleNamespace(
        output_dir=str(output_dir / "final_render_quality_bundle_smoke"),
        overwrite=True,
        json=True,
    )
    final_render_bundle_smoke_report = run_no_material_final_render_quality_bundle_smoke.build_report(
        final_render_bundle_smoke_args
    )
    whole_film_satisfaction_smoke_args = SimpleNamespace(
        output_dir=str(output_dir / "whole_film_satisfaction_smoke"),
        overwrite=True,
        json=True,
    )
    whole_film_satisfaction_smoke_report = run_no_material_whole_film_satisfaction_smoke.build_report(
        whole_film_satisfaction_smoke_args
    )
    one_shot_autonomy_smoke_args = SimpleNamespace(
        output_dir=str(output_dir / "one_shot_autonomy_smoke"),
        overwrite=True,
        json=True,
    )
    one_shot_autonomy_smoke_report = run_no_material_one_shot_autonomy_smoke.build_report(
        one_shot_autonomy_smoke_args
    )
    forward_test_smoke_args = SimpleNamespace(
        skill_dir=str(skill_dir),
        output_dir=str(output_dir / "forward_test_smoke"),
        overwrite=True,
        json=True,
    )
    forward_test_smoke_report = run_no_material_forward_test_smoke.build_report(forward_test_smoke_args)

    blockers: list[str] = []
    warnings: list[str] = []
    primary_stage_reports = [
        ("skill_release_audit", "skillReleaseAudit", release_report),
        ("editor_delivery_matrix", "editorDeliveryMatrix", matrix_report),
        ("jianying_gui_tts_export_smoke", "jianyingGuiTtsExportSmoke", jianying_report),
        ("jianying_gui_verification_pack", "jianyingGuiVerificationPack", jianying_pack_report),
        ("resolve_render_export_smoke", "resolveRenderExportSmoke", resolve_export_report),
        (
            "final_render_quality_bundle_smoke",
            "finalRenderQualityBundleSmoke",
            final_render_bundle_smoke_report,
        ),
        (
            "whole_film_satisfaction_smoke",
            "wholeFilmSatisfactionSmoke",
            whole_film_satisfaction_smoke_report,
        ),
        (
            "one_shot_autonomy_smoke",
            "oneShotAutonomySmoke",
            one_shot_autonomy_smoke_report,
        ),
        (
            "forward_test_smoke",
            "forwardTestSmoke",
            forward_test_smoke_report,
        ),
    ]
    for prefix, _stage_key, report in primary_stage_reports:
        if status_is_blocked(report):
            blockers.extend(f"{prefix}: {item}" for item in report.get("blockers", []))
        elif (
            prefix == "resolve_render_export_smoke"
            and not args.apply_resolve_render_export
            and str(report.get("status")) == "ready_for_apply"
        ):
            warnings.append(
                "resolve_render_export_smoke: dry-run only; add --apply-resolve-render-export "
                "to queue/start and ffprobe a synthetic Resolve export."
            )
        elif status_has_warning(report):
            warnings.extend(f"{prefix}: {item}" for item in report.get("warnings", []))

    proof_filler_summary = proof_filler_report.get("summary") if isinstance(proof_filler_report.get("summary"), dict) else {}
    if not status_is_blocked(proof_filler_report):
        blockers.append("jianying_gui_proof_filler_trap: source/handoff input media or fake app proof was not blocked.")
    all_stage_reports = primary_stage_reports + [
        ("jianying_gui_proof_filler_trap", "jianyingGuiProofFillerTrap", proof_filler_report)
    ]
    stage_statuses = {stage_key: report.get("status") for _prefix, stage_key, report in all_stage_reports}
    stage_blocker_counts = {
        stage_key: len(report.get("blockers", []) or []) for _prefix, stage_key, report in all_stage_reports
    }
    stage_warning_counts = {
        stage_key: len(report.get("warnings", []) or []) for _prefix, stage_key, report in all_stage_reports
    }

    export_summary = resolve_export_report.get("summary") or {}
    final_render_bundle_summary = final_render_bundle_smoke_report.get("summary") or {}
    whole_film_satisfaction_summary = whole_film_satisfaction_smoke_report.get("summary") or {}
    one_shot_autonomy_summary = one_shot_autonomy_smoke_report.get("summary") or {}
    forward_test_summary = forward_test_smoke_report.get("summary") or {}
    jianying_summary = jianying_report.get("summary") or {}
    jianying_pack_summary = jianying_pack_report.get("summary") or {}
    matrix_summary = matrix_report.get("summary") or {}
    release_summary = release_report.get("summary") or {}
    status = "blocked" if blockers else "passed_with_warnings" if warnings else "passed"
    jianying_installed_required = bool(args.require_jianying)
    jianying_missing_app_blocks_when_required = bool(
        jianying_installed_required
        and (
            jianying_summary.get("blockedByMissingApp")
            or jianying_pack_summary.get("blockedByMissingApp")
        )
    )
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "releaseAuditStatus": release_report.get("status"),
            "skillReleaseAuditStatus": release_report.get("status"),
            "releaseAuditPassed": release_summary.get("passed"),
            "skillReleaseAuditPassed": release_summary.get("passed"),
            "releaseAuditTotal": release_summary.get("total"),
            "skillReleaseAuditTotal": release_summary.get("total"),
            "editorMatrixStatus": matrix_report.get("status"),
            "editorDeliveryMatrixStatus": matrix_report.get("status"),
            "noMaterialDrillStageStatuses": stage_statuses,
            "noMaterialDrillStageBlockerCounts": stage_blocker_counts,
            "noMaterialDrillStageWarningCounts": stage_warning_counts,
            "transitionSmoothnessSmokeStatus": matrix_summary.get("transitionSmoothnessSmokeStatus"),
            "goodTransitionRowsPassed": matrix_summary.get("goodTransitionRowsPassed"),
            "badTransitionTrapBlocked": matrix_summary.get("badTransitionTrapBlocked"),
            "badTransitionTrapBlockerCount": matrix_summary.get("badTransitionTrapBlockerCount"),
            "smoothImportantTransitionsHaveBridgeOrMatch": matrix_summary.get(
                "smoothImportantTransitionsHaveBridgeOrMatch"
            ),
            "motionAccentRarityPassed": matrix_summary.get("motionAccentRarityPassed"),
            "motionAccentBgmHitPassed": matrix_summary.get("motionAccentBgmHitPassed"),
            "motionAccentTitleSafePassed": matrix_summary.get("motionAccentTitleSafePassed"),
            "motionAccentLandingHoldPassed": matrix_summary.get("motionAccentLandingHoldPassed"),
            "noBackToBackMotionEffects": matrix_summary.get("noBackToBackMotionEffects"),
            "noTemplateEffectLanguage": matrix_summary.get("noTemplateEffectLanguage"),
            "requiresRealFootageForFinalSmoothness": matrix_summary.get("requiresRealFootageForFinalSmoothness"),
            "claimsFinalTransitionSmoothness": matrix_summary.get("claimsFinalTransitionSmoothness"),
            "musicPacingSmokeStatus": matrix_summary.get("musicPacingSmokeStatus"),
            "goodMusicPacingRowsPassed": matrix_summary.get("goodMusicPacingRowsPassed"),
            "badMusicPacingTrapBlocked": matrix_summary.get("badMusicPacingTrapBlocked"),
            "badMusicPacingTrapBlockerCount": matrix_summary.get("badMusicPacingTrapBlockerCount"),
            "allRowsHaveBgmFileOrSearchBrief": matrix_summary.get("allRowsHaveBgmFileOrSearchBrief"),
            "allRowsHaveBeatGridEvidence": matrix_summary.get("allRowsHaveBeatGridEvidence"),
            "importantCutsLandOnBgmHitOrPhrase": matrix_summary.get("importantCutsLandOnBgmHitOrPhrase"),
            "scenicBridgesHaveMusicBreath": matrix_summary.get("scenicBridgesHaveMusicBreath"),
            "sourceVoiceMutedForBgmOnly": matrix_summary.get("sourceVoiceMutedForBgmOnly"),
            "noHumOrPlaceholderBgm": matrix_summary.get("noHumOrPlaceholderBgm"),
            "rhythmVarietyPassed": matrix_summary.get("rhythmVarietyPassed"),
            "cutDensityPassed": matrix_summary.get("cutDensityPassed"),
            "moodMatchPassed": matrix_summary.get("moodMatchPassed"),
            "requiresRealBgmForFinalMusicPacing": matrix_summary.get("requiresRealBgmForFinalMusicPacing"),
            "claimsFinalMusicPacing": matrix_summary.get("claimsFinalMusicPacing"),
            "bgmMusicalitySmokeStatus": matrix_summary.get("bgmMusicalitySmokeStatus"),
            "goodBgmMusicalityPassed": matrix_summary.get("goodBgmMusicalityPassed"),
            "badBgmMusicalityTrapBlocked": matrix_summary.get("badBgmMusicalityTrapBlocked"),
            "badBgmMusicalityRejectedAsHumTone": matrix_summary.get("badBgmMusicalityRejectedAsHumTone"),
            "goodBgmDynamicRangeDb": matrix_summary.get("goodBgmDynamicRangeDb"),
            "goodBgmActiveBandCount": matrix_summary.get("goodBgmActiveBandCount"),
            "goodBgmSingleBandDominance": matrix_summary.get("goodBgmSingleBandDominance"),
            "requiresRealBgmForFinalMusicality": matrix_summary.get("requiresRealBgmForFinalMusicality"),
            "humanListenStillRequiredForFinalBgm": matrix_summary.get("humanListenStillRequiredForFinalBgm"),
            "claimsFinalBgmMusicality": matrix_summary.get("claimsFinalBgmMusicality"),
            "coverTitleCompositionSmokeStatus": matrix_summary.get("coverTitleCompositionSmokeStatus"),
            "goodCoverTitleRowsPassed": matrix_summary.get("goodCoverTitleRowsPassed"),
            "badCoverTitleTrapBlocked": matrix_summary.get("badCoverTitleTrapBlocked"),
            "badCoverTitleTrapBlockerCount": matrix_summary.get("badCoverTitleTrapBlockerCount"),
            "singleMainTitleLayer": matrix_summary.get("singleMainTitleLayer"),
            "cleanDestinationTitlePassed": matrix_summary.get("cleanDestinationTitlePassed"),
            "bilingualHierarchyPassed": matrix_summary.get("bilingualHierarchyPassed"),
            "noDuplicateOrGhostedTitle": matrix_summary.get("noDuplicateOrGhostedTitle"),
            "noRouteDateInternalOverlay": matrix_summary.get("noRouteDateInternalOverlay"),
            "titleSubtitleSafeZonePassed": matrix_summary.get("titleSubtitleSafeZonePassed"),
            "scenicEstablishingEvidencePassed": matrix_summary.get("scenicEstablishingEvidencePassed"),
            "titleContrastAndStrokePassed": matrix_summary.get("titleContrastAndStrokePassed"),
            "noPortraitOpeningRegression": matrix_summary.get("noPortraitOpeningRegression"),
            "bgmOnlyOpeningTitlePassed": matrix_summary.get("bgmOnlyOpeningTitlePassed"),
            "requiresRealFrameProofForFinalCoverTitle": matrix_summary.get("requiresRealFrameProofForFinalCoverTitle"),
            "claimsFinalCoverTitle": matrix_summary.get("claimsFinalCoverTitle"),
            "viewerFrictionSmokeStatus": matrix_summary.get("viewerFrictionSmokeStatus"),
            "goodViewerFrictionRowsPassed": matrix_summary.get("goodViewerFrictionRowsPassed"),
            "badViewerFrictionTrapBlocked": matrix_summary.get("badViewerFrictionTrapBlocked"),
            "badViewerFrictionTrapBlockerCount": matrix_summary.get("badViewerFrictionTrapBlockerCount"),
            "viewerFacingCaptionsPassed": matrix_summary.get("viewerFacingCaptionsPassed"),
            "noInternalWorkflowText": matrix_summary.get("noInternalWorkflowText"),
            "noBlackSlateOpeningOrEnding": matrix_summary.get("noBlackSlateOpeningOrEnding"),
            "viewerNoPortraitRegression": matrix_summary.get("viewerNoPortraitRegression"),
            "viewerBgmOnlyNoSourceVoicePassed": matrix_summary.get("viewerBgmOnlyNoSourceVoicePassed"),
            "noHumPlaceholderBgmPassed": matrix_summary.get("noHumPlaceholderBgmPassed"),
            "bridgeContinuityPassed": matrix_summary.get("bridgeContinuityPassed"),
            "subtitleDensityCuePassed": matrix_summary.get("subtitleDensityCuePassed"),
            "viewerTransitionMotivationPassed": matrix_summary.get("viewerTransitionMotivationPassed"),
            "viewerPurposePassed": matrix_summary.get("viewerPurposePassed"),
            "endingAftertastePassed": matrix_summary.get("endingAftertastePassed"),
            "requiresRealRenderWatchdownForFinalViewerFriction": matrix_summary.get(
                "requiresRealRenderWatchdownForFinalViewerFriction"
            ),
            "claimsFinalViewerFriction": matrix_summary.get("claimsFinalViewerFriction"),
            "renderedWatchdownSmokeStatus": matrix_summary.get("renderedWatchdownSmokeStatus"),
            "goodRenderedWatchdownPassed": matrix_summary.get("goodRenderedWatchdownPassed"),
            "badRenderedWatchdownTrapBlocked": matrix_summary.get("badRenderedWatchdownTrapBlocked"),
            "badRenderedWatchdownTrapBlockerCount": matrix_summary.get("badRenderedWatchdownTrapBlockerCount"),
            "goodFrameSamplesNonblank": matrix_summary.get("goodFrameSamplesNonblank"),
            "goodFrameSamplesLandscape": matrix_summary.get("goodFrameSamplesLandscape"),
            "goodAudioStreamPresent": matrix_summary.get("goodAudioStreamPresent"),
            "goodAudioNotHumLike": matrix_summary.get("goodAudioNotHumLike"),
            "badBlackFrameTrapBlocked": matrix_summary.get("badBlackFrameTrapBlocked"),
            "badPortraitTrapBlocked": matrix_summary.get("badPortraitTrapBlocked"),
            "badInternalTextTrapBlocked": matrix_summary.get("badInternalTextTrapBlocked"),
            "badHumAudioTrapBlocked": matrix_summary.get("badHumAudioTrapBlocked"),
            "badFinalClaimTrapBlocked": matrix_summary.get("badFinalClaimTrapBlocked"),
            "requiresRealRenderWatchdownForFinalQuality": matrix_summary.get(
                "requiresRealRenderWatchdownForFinalQuality"
            ),
            "claimsFinalRenderedWatchdown": matrix_summary.get("claimsFinalRenderedWatchdown"),
            "capcutDraftAutomationSmokeStatus": matrix_summary.get("capcutDraftAutomationSmokeStatus"),
            "goodPlaintextDraftExperimentReady": matrix_summary.get("goodPlaintextDraftExperimentReady"),
            "opaqueDraftTrapBlocked": matrix_summary.get("opaqueDraftTrapBlocked"),
            "opaqueDraftTrapBlockerCount": matrix_summary.get("opaqueDraftTrapBlockerCount"),
            "plaintextDraftDetected": matrix_summary.get("plaintextDraftDetected"),
            "encryptedDraftDetectedNotModified": matrix_summary.get("encryptedDraftDetectedNotModified"),
            "directDraftExportStillUnverified": matrix_summary.get("directDraftExportStillUnverified"),
            "toolCandidateCount": matrix_summary.get("toolCandidateCount"),
            "draftAutomationCandidateCount": matrix_summary.get("draftAutomationCandidateCount"),
            "cloudRenderCandidateCount": matrix_summary.get("cloudRenderCandidateCount"),
            "cloudRenderVerified": matrix_summary.get("cloudRenderVerified"),
            "cutcliAvailableInFixture": matrix_summary.get("cutcliAvailableInFixture"),
            "cutcliCloudRenderVerified": matrix_summary.get("cutcliCloudRenderVerified"),
            "claimsCutcliCloudRender": matrix_summary.get("claimsCutcliCloudRender"),
            "macosNoGuiFinalExportStillUnverified": matrix_summary.get("macosNoGuiFinalExportStillUnverified"),
            "requiresSeparateCloudRenderExperiment": matrix_summary.get("requiresSeparateCloudRenderExperiment"),
            "claimsFinalCapcutBackendAutomation": matrix_summary.get("claimsFinalCapcutBackendAutomation"),
            "claimsFinalCapcutDraftAutomation": matrix_summary.get("claimsFinalCapcutDraftAutomation"),
            "capcutToolingBootstrapSmokeStatus": matrix_summary.get("capcutToolingBootstrapSmokeStatus"),
            "toolingBootstrapReady": matrix_summary.get("toolingBootstrapReady"),
            "safeThrowawayExperimentReady": matrix_summary.get("safeThrowawayExperimentReady"),
            "missingToolTrapBlocked": matrix_summary.get("missingToolTrapBlocked"),
            "temporaryInstallPlanPrepared": matrix_summary.get("temporaryInstallPlanPrepared"),
            "postInstallProofCommandsPrepared": matrix_summary.get("postInstallProofCommandsPrepared"),
            "allInstallCommandsSandboxScoped": matrix_summary.get("allInstallCommandsSandboxScoped"),
            "downloadOrInstallRan": matrix_summary.get("downloadOrInstallRan"),
            "realDraftModificationAllowed": matrix_summary.get("realDraftModificationAllowed"),
            "requiresDaVinciDefaultFinish": matrix_summary.get("requiresDaVinciDefaultFinish"),
            "capcutToolingCloudRenderVerified": matrix_summary.get("capcutToolingCloudRenderVerified"),
            "capcutToolingClaimsCutcliCloudRender": matrix_summary.get(
                "capcutToolingClaimsCutcliCloudRender"
            ),
            "capcutToolingClaimsFinalCapcutBackendAutomation": matrix_summary.get(
                "capcutToolingClaimsFinalCapcutBackendAutomation"
            ),
            "capcutToolingClaimsFinalCapcutDraftAutomation": matrix_summary.get(
                "capcutToolingClaimsFinalCapcutDraftAutomation"
            ),
            "jianyingNativeRoundtripSmokeStatus": matrix_summary.get("jianyingNativeRoundtripSmokeStatus"),
            "freeNativeAssetAccepted": matrix_summary.get("freeNativeAssetAccepted"),
            "vipNativeAssetTrapBlocked": matrix_summary.get("vipNativeAssetTrapBlocked"),
            "freeTtsVoiceDetectedFromLocalCache": matrix_summary.get("freeTtsVoiceDetectedFromLocalCache"),
            "subtitleDoesNotAutoEnableTts": matrix_summary.get("subtitleDoesNotAutoEnableTts"),
            "preparedJianyingSamiTtsAccepted": matrix_summary.get(
                "preparedJianyingSamiTtsAccepted"
            ),
            "preparedTtsStaleSrtTrapBlocked": matrix_summary.get(
                "preparedTtsStaleSrtTrapBlocked"
            ),
            "preparedTtsWrongVoiceTrapBlocked": matrix_summary.get(
                "preparedTtsWrongVoiceTrapBlocked"
            ),
            "preparedTtsFallbackVoiceForbidden": matrix_summary.get(
                "preparedTtsFallbackVoiceForbidden"
            ),
            "preparedTtsDoesNotClaimPlaybackBeforeProof": matrix_summary.get(
                "preparedTtsDoesNotClaimPlaybackBeforeProof"
            ),
            "preparedTtsPlaybackAndListenVerified": matrix_summary.get(
                "preparedTtsPlaybackAndListenVerified"
            ),
            "preservedSourceAudioPolicyAccepted": matrix_summary.get("preservedSourceAudioPolicyAccepted"),
            "mutedSpeechTrapBlocked": matrix_summary.get("mutedSpeechTrapBlocked"),
            "audiblePureScenicDroneTrapBlocked": matrix_summary.get(
                "audiblePureScenicDroneTrapBlocked"
            ),
            "highVolumeBgmOverSourceAudioTrapBlocked": matrix_summary.get(
                "highVolumeBgmOverSourceAudioTrapBlocked"
            ),
            "ttsOverSourceAudioTrapBlocked": matrix_summary.get("ttsOverSourceAudioTrapBlocked"),
            "missingDroneScenicBgmTrapBlocked": matrix_summary.get(
                "missingDroneScenicBgmTrapBlocked"
            ),
            "missingAction4ScenicBgmTrapBlocked": matrix_summary.get(
                "missingAction4ScenicBgmTrapBlocked"
            ),
            "mutedAudioDesertTrapBlocked": matrix_summary.get("mutedAudioDesertTrapBlocked"),
            "opaqueJianying11RoundtripAccepted": matrix_summary.get(
                "opaqueJianying11RoundtripAccepted"
            ),
            "ttsFilesAloneDoNotClaimPlayback": matrix_summary.get("ttsFilesAloneDoNotClaimPlayback"),
            "ttsGeneratedAndPlaybackVerified": matrix_summary.get("ttsGeneratedAndPlaybackVerified"),
            "jianyingExportReadBackVerified": matrix_summary.get("jianyingExportReadBackVerified"),
            "jianyingVideoOnlyExportTrapBlocked": matrix_summary.get("jianyingVideoOnlyExportTrapBlocked"),
            "claimsFinalTravelFilmFromJianyingNativeSmoke": matrix_summary.get(
                "claimsFinalTravelFilmFromJianyingNativeSmoke"
            ),
            "resolveAllApplyRequested": apply_resolve_all,
            "resolveReachable": matrix_summary.get("resolveReachable"),
            "resolveWriteabilityStatus": matrix_summary.get("resolveWriteabilityStatus"),
            "resolveLiveWriteStatus": matrix_summary.get("resolveLiveWriteStatus"),
            "resolveLiveWriteApplied": matrix_summary.get("resolveLiveWriteApplied"),
            "resolveLiveWriteReadbackIdentityAccepted": matrix_summary.get(
                "resolveLiveWriteReadbackIdentityAccepted"
            ),
            "resolveLiveWriteReadbackSourcePathsMatch": matrix_summary.get(
                "resolveLiveWriteReadbackSourcePathsMatch"
            ),
            "resolveDeliveryStructureStatus": matrix_summary.get("resolveDeliveryStructureStatus"),
            "resolveDeliveryStructureApplied": matrix_summary.get("resolveDeliveryStructureApplied"),
            "resolveDeliveryStructureReadbackIdentityAccepted": matrix_summary.get(
                "resolveDeliveryStructureReadbackIdentityAccepted"
            ),
            "resolveDeliveryStructureReadbackSourcePathsMatch": matrix_summary.get(
                "resolveDeliveryStructureReadbackSourcePathsMatch"
            ),
            "resolveRenderReadinessStatus": matrix_summary.get("resolveRenderReadinessStatus"),
            "resolveRenderSettingsApplied": matrix_summary.get("resolveRenderSettingsApplied"),
            "resolveSetRenderSettingsAccepted": matrix_summary.get("resolveSetRenderSettingsAccepted"),
            "resolveRenderJobCountDelta": matrix_summary.get("resolveRenderJobCountDelta"),
            "resolveRenderStructurePrerequisiteReadbackIdentityAccepted": matrix_summary.get(
                "resolveRenderStructurePrerequisiteReadbackIdentityAccepted"
            ),
            "resolveRenderStructurePrerequisiteSourcePathsMatch": matrix_summary.get(
                "resolveRenderStructurePrerequisiteSourcePathsMatch"
            ),
            "resolveFullRenderSettingsReadbackAvailable": matrix_summary.get(
                "resolveFullRenderSettingsReadbackAvailable"
            ),
            "resolveRenderReadinessWidth": matrix_summary.get("resolveRenderWidth"),
            "resolveRenderReadinessHeight": matrix_summary.get("resolveRenderHeight"),
            "resolveRenderReadinessFps": matrix_summary.get("resolveRenderFps"),
            "resolveRenderReadinessVideoQuality": matrix_summary.get("resolveRenderVideoQuality"),
            "resolveRenderExportStatus": resolve_export_report.get("status"),
            "resolveRenderExportApplied": bool(args.apply_resolve_render_export),
            "resolveRenderExportQualityProfile": export_summary.get("qualityProfile"),
            "resolveRenderExportStarted": export_summary.get("renderStarted"),
            "resolveRenderExportCompleted": export_summary.get("renderCompleted"),
            "resolveRenderExportWidth": export_summary.get("outputWidth"),
            "resolveRenderExportHeight": export_summary.get("outputHeight"),
            "resolveRenderExportFps": export_summary.get("outputFps"),
            "resolveRenderExportVideoQuality": export_summary.get("renderVideoQuality"),
            "resolveRenderExportHasAudio": export_summary.get("outputHasAudio"),
            "resolveRenderExportClaimsFinalRender": export_summary.get("claimsFinalRender"),
            "finalRenderQualityBundleSmokeStatus": final_render_bundle_smoke_report.get("status"),
            "goodFinalRenderQualityBundlePassed": final_render_bundle_summary.get(
                "goodFinalRenderQualityBundlePassed"
            ),
            "badFinalRenderQualityBundleTrapBlocked": final_render_bundle_summary.get(
                "badFinalRenderQualityBundleTrapBlocked"
            ),
            "goodFinalRenderQualityBundleReady": final_render_bundle_summary.get(
                "goodFinalRenderQualityBundleReady"
            ),
            "goodAllRequiredReportsPassed": final_render_bundle_summary.get("goodAllRequiredReportsPassed"),
            "goodOutputMatchesRenderVerification": final_render_bundle_summary.get(
                "goodOutputMatchesRenderVerification"
            ),
            "requiresRenderReportBundle": final_render_bundle_summary.get("requiresRenderReportBundle"),
            "claimsDaVinciLevelWithoutBundle": final_render_bundle_summary.get(
                "claimsDaVinciLevelWithoutBundle"
            ),
            "claimsFinalRenderQualityFromNoMaterial": final_render_bundle_summary.get(
                "claimsFinalRenderQualityFromNoMaterial"
            ),
            "wholeFilmSatisfactionSmokeStatus": whole_film_satisfaction_smoke_report.get("status"),
            "goodWholeFilmSatisfactionPassed": whole_film_satisfaction_summary.get(
                "goodWholeFilmSatisfactionPassed"
            ),
            "badWholeFilmSatisfactionTrapBlocked": whole_film_satisfaction_summary.get(
                "badWholeFilmSatisfactionTrapBlocked"
            ),
            "goodRequiredWholeFilmReportCount": whole_film_satisfaction_summary.get(
                "goodRequiredWholeFilmReportCount"
            ),
            "goodPassedWholeFilmReportCount": whole_film_satisfaction_summary.get(
                "goodPassedWholeFilmReportCount"
            ),
            "requiresCurrentFinalOutputWatchdown": whole_film_satisfaction_summary.get(
                "requiresCurrentFinalOutputWatchdown"
            ),
            "requiresNoOpenUnattendedRepairRows": whole_film_satisfaction_summary.get(
                "requiresNoOpenUnattendedRepairRows"
            ),
            "claimsReferenceLevelWithoutWholeFilmGate": whole_film_satisfaction_summary.get(
                "claimsReferenceLevelWithoutWholeFilmGate"
            ),
            "claimsWholeFilmSatisfactionFromNoMaterial": whole_film_satisfaction_summary.get(
                "claimsWholeFilmSatisfactionFromNoMaterial"
            ),
            "oneShotAutonomySmokeStatus": one_shot_autonomy_smoke_report.get("status"),
            "goodOneShotAutonomyPassed": one_shot_autonomy_summary.get("goodOneShotAutonomyPassed"),
            "badOneShotAutonomyTrapBlocked": one_shot_autonomy_summary.get(
                "badOneShotAutonomyTrapBlocked"
            ),
            "goodRequiredOneShotReportCount": one_shot_autonomy_summary.get(
                "goodRequiredOneShotReportCount"
            ),
            "goodPassedOneShotReportCount": one_shot_autonomy_summary.get(
                "goodPassedOneShotReportCount"
            ),
            "requiresRawFolderToFinalChain": one_shot_autonomy_summary.get(
                "requiresRawFolderToFinalChain"
            ),
            "requiresNoExtraDiagnosis": one_shot_autonomy_summary.get("requiresNoExtraDiagnosis"),
            "requiresResolveBlueprintPreflight": one_shot_autonomy_summary.get(
                "requiresResolveBlueprintPreflight"
            ),
            "claimsOneShotV14FromNoMaterial": one_shot_autonomy_summary.get(
                "claimsOneShotV14FromNoMaterial"
            ),
            "claimsDaVinciLevelFirstRunFromNoMaterial": one_shot_autonomy_summary.get(
                "claimsDaVinciLevelFirstRunFromNoMaterial"
            ),
            "forwardTestSmokeStatus": forward_test_smoke_report.get("status"),
            "goodForwardTestContractPassed": forward_test_summary.get("goodForwardTestContractPassed"),
            "badForwardTestTrapBlocked": forward_test_summary.get("badForwardTestTrapBlocked"),
            "goodForwardTestPassedChecks": forward_test_summary.get("goodForwardTestPassedChecks"),
            "goodForwardTestTotalChecks": forward_test_summary.get("goodForwardTestTotalChecks"),
            "badForwardTestBlockedChecks": forward_test_summary.get("badForwardTestBlockedChecks"),
            "requiresKnownGoodRenderedPackage": forward_test_summary.get("requiresKnownGoodRenderedPackage"),
            "requiresMatchedBlockedProject": forward_test_summary.get("requiresMatchedBlockedProject"),
            "requiresUnknownMountedRoot": forward_test_summary.get("requiresUnknownMountedRoot"),
            "requiresBlockedProjectRecoveryPlan": forward_test_summary.get("requiresBlockedProjectRecoveryPlan"),
            "claimsCrossTripGeneralizationFromNoMaterial": forward_test_summary.get(
                "claimsCrossTripGeneralizationFromNoMaterial"
            ),
            "claimsFutureTripPerfectionFromNoMaterial": forward_test_summary.get(
                "claimsFutureTripPerfectionFromNoMaterial"
            ),
            "jianyingFocusedSmokeStatus": jianying_report.get("status"),
            "jianyingGuiVerificationPackStatus": jianying_pack_report.get("status"),
            "jianyingInstalledRequired": jianying_installed_required,
            "jianyingInstalled": jianying_summary.get("appInstalled"),
            "jianyingBlockedByMissingApp": jianying_summary.get("blockedByMissingApp"),
            "jianyingVerificationPackBlockedByMissingApp": jianying_pack_summary.get("blockedByMissingApp"),
            "jianyingMissingAppBlocksWhenRequired": jianying_missing_app_blocks_when_required,
            "jianyingCapcutDraftAutomationStatus": matrix_summary.get("jianyingCapcutDraftAutomationStatus"),
            "capcutCliAvailable": matrix_summary.get("capcutCliAvailable"),
            "pyCapCutAvailable": matrix_summary.get("pyCapCutAvailable"),
            "pyJianYingDraftAvailable": matrix_summary.get("pyJianYingDraftAvailable"),
            "localDraftAutomationToolAvailable": matrix_summary.get("localDraftAutomationToolAvailable"),
            "draftRootCount": matrix_summary.get("draftRootCount"),
            "draftProjectCount": matrix_summary.get("draftProjectCount"),
            "readableDraftProjectCount": matrix_summary.get("readableDraftProjectCount"),
            "encryptedOrOpaqueDraftProjectCount": matrix_summary.get("encryptedOrOpaqueDraftProjectCount"),
            "directCreateDraftPossible": matrix_summary.get("directCreateDraftPossible"),
            "directModifyDraftPossible": matrix_summary.get("directModifyDraftPossible"),
            "directDraftAutomationReady": matrix_summary.get("directDraftAutomationReady"),
            "directDraftExportVerified": matrix_summary.get("directDraftExportVerified"),
            "requiresGuiForFinalCapCutExport": matrix_summary.get("requiresGuiForFinalCapCutExport"),
            "jianyingHandoffReady": jianying_summary.get("handoffReady"),
            "jianyingHandoffOnlyNotGuiProof": not bool(jianying_summary.get("claimsJianyingTtsOrExport")),
            "jianyingTtsInputPrepared": jianying_summary.get("ttsInputPrepared"),
            "jianyingGuiSmokeChecklistPrepared": jianying_summary.get("guiSmokeChecklistPrepared"),
            "jianyingVerificationPackReadyForGuiOperator": jianying_pack_summary.get("readyForGuiOperator"),
            "jianyingVerificationPackReadyForInstallThenGuiProof": jianying_pack_summary.get(
                "readyForInstallThenGuiProof"
            ),
            "jianyingVerificationPackPostExportScript": jianying_pack_summary.get("postExportScript"),
            "jianyingGuiProofFillerTrapStatus": proof_filler_report.get("status"),
            "jianyingGuiProofFillerTrapBlocked": status_is_blocked(proof_filler_report),
            "jianyingGuiProofFillerTrapExportFileIsPreparedInput": proof_filler_summary.get("exportFileIsPreparedInput"),
            "jianyingGuiProofFillerTrapApplied": proof_filler_summary.get("applied"),
            "jianyingClaimsTtsOrExport": jianying_summary.get("claimsJianyingTtsOrExport"),
            "jianyingExportCountsAsGuiProof": jianying_summary.get("exportCountsAsGuiProof"),
            "audienceCaptionBadProbeBlocked": matrix_summary.get("audienceCaptionBadProbeBlocked"),
            "audienceCaptionTechnicalMetaTrapBlocked": matrix_summary.get(
                "audienceCaptionTechnicalMetaTrapBlocked"
            ),
            "bgmHumTrapBlocked": matrix_summary.get("bgmHumTrapBlocked"),
            "toolchainOnlyNoRealFootage": True,
            "blockers": len(blockers),
            "warnings": len(warnings),
        },
        "blockers": blockers,
        "warnings": warnings,
        "skillReleaseAudit": compact_report(release_report),
        "editorDeliveryMatrix": compact_report(matrix_report),
        "jianyingGuiTtsExportSmoke": compact_report(jianying_report),
        "jianyingGuiVerificationPack": compact_report(jianying_pack_report),
        "jianyingGuiProofFillerTrap": compact_report(proof_filler_report),
        "resolveRenderExportSmoke": compact_report(resolve_export_report),
        "finalRenderQualityBundleSmoke": compact_report(final_render_bundle_smoke_report),
        "wholeFilmSatisfactionSmoke": compact_report(whole_film_satisfaction_smoke_report),
        "oneShotAutonomySmoke": compact_report(one_shot_autonomy_smoke_report),
        "forwardTestSmoke": compact_report(forward_test_smoke_report),
        "outputs": {
            "outputDir": str(output_dir),
            "reportJson": str(output_dir / "no_material_full_editor_drill_report.json"),
            "reportMd": str(output_dir / "no_material_full_editor_drill_report.md"),
            "skillReleaseAuditJson": str(release_audit_dir / "skill_release_audit.json"),
            "editorDeliveryMatrixJson": str(output_dir / "editor_delivery_matrix" / "editor_delivery_matrix_report.json"),
            "jianyingGuiTtsExportSmokeJson": str(
                output_dir / "jianying_gui_tts_export_smoke" / "jianying_gui_tts_export_smoke_report.json"
            ),
            "jianyingGuiVerificationPackJson": str(
                output_dir / "jianying_gui_verification_pack" / "jianying_gui_verification_pack_report.json"
            ),
            "jianyingGuiProofFillerJson": str(
                output_dir / "jianying_gui_proof_filler_trap" / "jianying_gui_proof_field_filler_report.json"
            ),
            "resolveRenderExportSmokeJson": str(
                output_dir / "resolve_render_export_smoke" / "resolve_render_export_smoke_report.json"
            ),
            "finalRenderQualityBundleSmokeJson": str(
                output_dir
                / "final_render_quality_bundle_smoke"
                / "no_material_final_render_quality_bundle_smoke_report.json"
            ),
            "wholeFilmSatisfactionSmokeJson": str(
                output_dir
                / "whole_film_satisfaction_smoke"
                / "no_material_whole_film_satisfaction_smoke.json"
            ),
            "oneShotAutonomySmokeJson": str(
                output_dir
                / "one_shot_autonomy_smoke"
                / "no_material_one_shot_autonomy_smoke.json"
            ),
            "forwardTestSmokeJson": str(
                output_dir
                / "forward_test_smoke"
                / "no_material_forward_test_smoke.json"
            ),
        },
        "safety": {
            "writesResolve": bool(
                apply_resolve_live_write
                or apply_resolve_delivery_structure
                or apply_resolve_render_settings
                or args.apply_resolve_render_export
            ),
            "setsResolveRenderSettings": bool(apply_resolve_render_settings or args.apply_resolve_render_export),
            "createsNewResolveProjectOnly": bool(
                apply_resolve_live_write
                or apply_resolve_delivery_structure
                or apply_resolve_render_settings
                or args.apply_resolve_render_export
            ),
            "queuesRender": bool(args.apply_resolve_render_export),
            "startsRender": bool(args.apply_resolve_render_export),
            "launchesJianyingOrCapCut": False,
            "assumesJianyingDirectApi": False,
            "claimsJianyingTtsOrExport": bool(jianying_summary.get("claimsJianyingTtsOrExport")),
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
            "claimsFinalRender": False,
            "usesUserFootage": False,
        },
    }
    write_json(output_dir / "no_material_full_editor_drill_report.json", report)
    write_markdown(output_dir / "no_material_full_editor_drill_report.md", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a full no-material editor drill for release confidence.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--skill-dir", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--expected-version")
    parser.add_argument("--require-resolve-reachable", action="store_true")
    parser.add_argument(
        "--require-jianying",
        "--require-jianying-installed",
        dest="require_jianying",
        action="store_true",
        help=(
            "Require a locally installed Jianying/CapCut app. Without this flag, the no-material drill "
            "may pass with handoff-ready warnings; with it, a missing app is a blocker."
        ),
    )
    parser.add_argument(
        "--apply-resolve-all",
        action="store_true",
        help=(
            "Apply all safe non-render Resolve proofs through the editor matrix: live write, "
            "V1/V3/A3 structure, and render settings. This does not queue/start a render."
        ),
    )
    parser.add_argument("--apply-resolve-live-write", action="store_true")
    parser.add_argument("--apply-resolve-delivery-structure", action="store_true")
    parser.add_argument("--apply-resolve-render-settings", action="store_true")
    parser.add_argument("--apply-resolve-render-export", action="store_true")
    parser.add_argument(
        "--quality-profile",
        choices=sorted(run_resolve_render_export_smoke.QUALITY_PROFILES),
        default="delivery-4k",
    )
    parser.add_argument("--resolve-project-name")
    parser.add_argument("--resolve-timeline-name")
    parser.add_argument("--resolve-structure-project-name")
    parser.add_argument("--resolve-structure-timeline-name")
    parser.add_argument("--resolve-render-project-name")
    parser.add_argument("--resolve-render-timeline-name")
    parser.add_argument("--resolve-render-export-project-name")
    parser.add_argument("--resolve-render-export-timeline-name")
    parser.add_argument("--duration-seconds", type=float, default=0.8)
    parser.add_argument("--clip-seconds", type=float, default=0.45)
    parser.add_argument("--clip-count", type=int, default=3)
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--render-format", default="mp4")
    parser.add_argument("--render-codec", default="H.264")
    parser.add_argument("--render-custom-name")
    parser.add_argument("--render-timeout-seconds", type=float, default=120.0)
    parser.add_argument("--render-poll-seconds", type=float, default=2.0)
    parser.add_argument("--min-render-duration-seconds", type=float, default=0.8)
    parser.add_argument("--min-render-size-mb", type=float, default=0.02)
    parser.add_argument("--interactive", action="store_true")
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

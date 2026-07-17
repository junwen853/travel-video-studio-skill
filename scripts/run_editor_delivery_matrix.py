#!/usr/bin/env python3
"""Run the no-material editor delivery matrix for Resolve and Jianying/CapCut."""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import audit_resolve_writeability_state
import run_no_material_capcut_draft_automation_smoke
import run_no_material_capcut_tooling_bootstrap_smoke
import run_no_material_jianying_native_roundtrip_smoke
import run_no_material_jianying_homeward_story_smoke
import run_no_material_reference_full_timeline_smoke
import run_no_material_bgm_musicality_smoke
import run_no_material_editor_smoke
import run_no_material_cover_title_composition_smoke
import run_no_material_music_pacing_smoke
import run_no_material_rendered_watchdown_smoke
import run_no_material_transition_smoothness_smoke
import run_no_material_viewer_friction_smoke
import run_resolve_delivery_structure_smoke
import run_resolve_live_write_smoke
import run_resolve_render_readiness_smoke


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def status_is_blocked(status: str | None) -> bool:
    return str(status or "").startswith("blocked")


def status_has_warning(status: str | None, warnings: list[Any] | None = None) -> bool:
    return "warning" in str(status or "") or bool(warnings)


def compact_smoke(report: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": report.get("status"),
        "summary": report.get("summary"),
        "warnings": report.get("warnings", []),
        "blockers": report.get("blockers", []),
        "outputs": report.get("outputs"),
    }


def compact_writeability(report: dict[str, Any]) -> dict[str, Any]:
    resolve_status = report.get("resolveStatus") or {}
    return {
        "status": report.get("status"),
        "summary": report.get("summary"),
        "warnings": report.get("warnings", []),
        "blockers": report.get("blockers", []),
        "resolve": {
            "reachable": resolve_status.get("reachable"),
            "productName": resolve_status.get("productName"),
            "version": resolve_status.get("version"),
            "currentProject": resolve_status.get("currentProject"),
            "currentTimeline": resolve_status.get("currentTimeline"),
            "currentPage": resolve_status.get("currentPage"),
            "database": resolve_status.get("database"),
        },
    }


def compact_live_write(report: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": report.get("status"),
        "summary": report.get("summary"),
        "warnings": report.get("warnings", []),
        "blockers": report.get("blockers", []),
        "readbackIdentityProof": report.get("readbackIdentityProof"),
        "outputs": report.get("outputs"),
        "safety": report.get("safety"),
    }


def compact_structure_smoke(report: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": report.get("status"),
        "summary": report.get("summary"),
        "warnings": report.get("warnings", []),
        "blockers": report.get("blockers", []),
        "readbackIdentityProof": report.get("readbackIdentityProof"),
        "outputs": report.get("outputs"),
        "safety": report.get("safety"),
        "qualityCaveats": (report.get("writeContract") or {}).get("qualityCaveats", []),
    }


def compact_render_readiness(report: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": report.get("status"),
        "summary": report.get("summary"),
        "warnings": report.get("warnings", []),
        "blockers": report.get("blockers", []),
        "outputs": report.get("outputs"),
        "safety": report.get("safety"),
        "qualityCaveats": report.get("qualityCaveats", []),
    }


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Editor Delivery Matrix",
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
            f"- No-material smoke: `{report['outputs']['noMaterialSmokeDir']}`",
            f"- Transition smoothness smoke: `{report['outputs']['transitionSmoothnessSmokeDir']}`",
            f"- Music pacing smoke: `{report['outputs']['musicPacingSmokeDir']}`",
            f"- BGM musicality smoke: `{report['outputs']['bgmMusicalitySmokeDir']}`",
            f"- Cover title composition smoke: `{report['outputs']['coverTitleCompositionSmokeDir']}`",
            f"- Viewer friction smoke: `{report['outputs']['viewerFrictionSmokeDir']}`",
            f"- Rendered watchdown smoke: `{report['outputs']['renderedWatchdownSmokeDir']}`",
            f"- CapCut/Jianying draft automation smoke: `{report['outputs']['capcutDraftAutomationSmokeDir']}`",
            f"- CapCut/Jianying tooling bootstrap smoke: `{report['outputs']['capcutToolingBootstrapSmokeDir']}`",
            f"- Jianying native roundtrip smoke: `{report['outputs']['jianyingNativeRoundtripSmokeDir']}`",
            f"- Jianying homeward story smoke: `{report['outputs']['jianyingHomewardStorySmokeDir']}`",
            f"- Reference full-timeline smoke: `{report['outputs']['referenceFullTimelineSmokeDir']}`",
            f"- Resolve writeability: `{report['outputs']['resolveWriteabilityDir']}`",
            f"- Resolve live-write smoke: `{report['outputs']['resolveLiveWriteDir']}`",
            f"- Resolve delivery-structure smoke: `{report['outputs']['resolveDeliveryStructureDir']}`",
            f"- Resolve render-readiness smoke: `{report['outputs']['resolveRenderReadinessDir']}`",
        ]
    )
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    apply_resolve_all = bool(getattr(args, "apply_resolve_all", False))
    apply_resolve_live_write = bool(args.apply_resolve_live_write or apply_resolve_all)
    apply_resolve_delivery_structure = bool(args.apply_resolve_delivery_structure or apply_resolve_all)
    apply_resolve_render_settings = bool(args.apply_resolve_render_settings or apply_resolve_all)

    no_material_args = SimpleNamespace(
        output_dir=str(output_dir / "no_material_editor_smoke"),
        duration_seconds=args.duration_seconds,
        overwrite=True,
        require_resolve_reachable=(
            args.require_resolve_reachable
            or apply_resolve_live_write
            or apply_resolve_delivery_structure
            or apply_resolve_render_settings
        ),
        require_jianying=args.require_jianying,
        json=True,
    )
    no_material_report = run_no_material_editor_smoke.build_report(no_material_args)

    transition_smoothness_args = SimpleNamespace(
        output_dir=str(output_dir / "transition_smoothness_smoke"),
        overwrite=True,
        max_motion_effect_ratio=0.35,
        max_motion_intensity=2,
        min_landing_hold_seconds=0.8,
        min_bad_trap_blockers=6,
        json=True,
    )
    transition_smoothness_report = run_no_material_transition_smoothness_smoke.build_report(transition_smoothness_args)

    music_pacing_args = SimpleNamespace(
        output_dir=str(output_dir / "music_pacing_smoke"),
        overwrite=True,
        min_music_breath_seconds=1.2,
        min_landing_hold_seconds=0.8,
        max_cut_density_per_minute=36.0,
        min_bad_trap_blockers=8,
        json=True,
    )
    music_pacing_report = run_no_material_music_pacing_smoke.build_report(music_pacing_args)

    bgm_musicality_args = SimpleNamespace(
        output_dir=str(output_dir / "bgm_musicality_smoke"),
        overwrite=True,
        duration_seconds=12.0,
        sample_rate=11025,
        sample_seconds=12.0,
        min_duration_seconds=10.0,
        min_analyzed_seconds=8.0,
        min_dynamic_range_db=3.0,
        min_active_bands=4,
        min_median_window_active_bands=3.0,
        max_single_band_dominance=0.7,
        min_centroid_range_hz=120.0,
        min_bad_trap_blockers=4,
        json=True,
    )
    bgm_musicality_report = run_no_material_bgm_musicality_smoke.build_report(bgm_musicality_args)

    cover_title_args = SimpleNamespace(
        output_dir=str(output_dir / "cover_title_composition_smoke"),
        overwrite=True,
        min_title_contrast_ratio=4.5,
        min_title_hold_seconds=1.5,
        min_bad_trap_blockers=12,
        json=True,
    )
    cover_title_report = run_no_material_cover_title_composition_smoke.build_report(cover_title_args)

    viewer_friction_args = SimpleNamespace(
        output_dir=str(output_dir / "viewer_friction_smoke"),
        overwrite=True,
        max_subtitle_gap_seconds=8.0,
        min_hold_seconds=0.8,
        min_bad_trap_blockers=14,
        json=True,
    )
    viewer_friction_report = run_no_material_viewer_friction_smoke.build_report(viewer_friction_args)

    rendered_watchdown_args = SimpleNamespace(
        output_dir=str(output_dir / "rendered_watchdown_smoke"),
        overwrite=True,
        min_duration_seconds=1.8,
        min_width=1280,
        min_height=720,
        min_fps=24.0,
        audio_sample_rate=8000,
        min_audio_rms=0.001,
        min_active_audio_bands=4,
        max_dominant_band_share=0.62,
        min_bad_trap_blockers=8,
        json=True,
    )
    rendered_watchdown_report = run_no_material_rendered_watchdown_smoke.build_report(rendered_watchdown_args)

    capcut_draft_args = SimpleNamespace(
        output_dir=str(output_dir / "capcut_draft_automation_smoke"),
        overwrite=True,
        draft_root=[],
        json=True,
    )
    capcut_draft_report = run_no_material_capcut_draft_automation_smoke.build_report(capcut_draft_args)

    capcut_tooling_args = SimpleNamespace(
        output_dir=str(output_dir / "capcut_tooling_bootstrap_smoke"),
        overwrite=True,
        json=True,
    )
    capcut_tooling_report = run_no_material_capcut_tooling_bootstrap_smoke.build_report(capcut_tooling_args)

    jianying_native_args = SimpleNamespace(
        output_dir=str(output_dir / "jianying_native_roundtrip_smoke"),
        overwrite=True,
        json=True,
    )
    jianying_native_report = run_no_material_jianying_native_roundtrip_smoke.build_report(jianying_native_args)

    skill_dir = Path(__file__).resolve().parent.parent
    jianying_homeward_args = SimpleNamespace(
        skill_dir=str(skill_dir),
        output_dir=str(output_dir / "jianying_homeward_story_smoke"),
        overwrite=True,
        json=True,
    )
    jianying_homeward_report = run_no_material_jianying_homeward_story_smoke.build_report(jianying_homeward_args)

    reference_full_timeline_args = SimpleNamespace(
        skill_dir=str(skill_dir),
        output_dir=str(output_dir / "reference_full_timeline_smoke"),
        overwrite=True,
        json=True,
    )
    reference_full_timeline_report = run_no_material_reference_full_timeline_smoke.build_report(
        reference_full_timeline_args
    )

    resolve_writeability_report = audit_resolve_writeability_state.build_report()
    resolve_writeability_dir = output_dir / "resolve_writeability"
    audit_resolve_writeability_state.write_json(
        resolve_writeability_dir / "resolve_writeability_state_audit.json",
        resolve_writeability_report,
    )
    audit_resolve_writeability_state.write_markdown(
        resolve_writeability_dir / "resolve_writeability_state_audit.md",
        resolve_writeability_report,
    )

    live_write_args = SimpleNamespace(
        output_dir=str(output_dir / "resolve_live_write_smoke"),
        overwrite=True,
        apply=apply_resolve_live_write,
        allow_current_project_fallback=False,
        fallback_project_name=None,
        project_name=args.resolve_project_name,
        timeline_name=args.resolve_timeline_name,
        duration_seconds=args.duration_seconds,
        clip_seconds=args.clip_seconds,
        clip_count=args.clip_count,
        fps=args.fps,
        json=True,
    )
    resolve_live_write_report = run_resolve_live_write_smoke.build_report(live_write_args)

    structure_args = SimpleNamespace(
        output_dir=str(output_dir / "resolve_delivery_structure_smoke"),
        overwrite=True,
        apply=apply_resolve_delivery_structure,
        allow_current_project_fallback=False,
        fallback_project_name=None,
        project_name=args.resolve_structure_project_name,
        timeline_name=args.resolve_structure_timeline_name,
        duration_seconds=args.duration_seconds,
        clip_seconds=args.clip_seconds,
        clip_count=args.clip_count,
        fps=args.fps,
        width=1920,
        height=1080,
        json=True,
    )
    resolve_structure_report = run_resolve_delivery_structure_smoke.build_report(structure_args)

    render_readiness_args = SimpleNamespace(
        output_dir=str(output_dir / "resolve_render_readiness_smoke"),
        overwrite=True,
        width=args.render_width,
        height=args.render_height,
        fps=args.render_fps,
        video_quality=args.render_video_quality,
        min_width=args.render_min_width,
        min_height=args.render_min_height,
        min_fps=args.render_min_fps,
        min_video_quality=args.render_min_video_quality,
        render_format=args.render_format,
        codec=args.render_codec,
        apply_resolve_settings=apply_resolve_render_settings,
        resolve_project_name=args.resolve_render_project_name,
        resolve_timeline_name=args.resolve_render_timeline_name,
        duration_seconds=args.duration_seconds,
        clip_seconds=args.clip_seconds,
        clip_count=args.clip_count,
        timeline_fps=args.render_fps,
        timeline_width=args.render_settings_timeline_width,
        timeline_height=args.render_settings_timeline_height,
        json=True,
    )
    resolve_render_readiness_report = run_resolve_render_readiness_smoke.build_report(render_readiness_args)

    blockers: list[str] = []
    warnings: list[str] = []
    if status_is_blocked(no_material_report.get("status")):
        blockers.extend(f"no_material_editor_smoke: {item}" for item in no_material_report.get("blockers", []))
    elif status_has_warning(no_material_report.get("status"), no_material_report.get("warnings", [])):
        warnings.extend(f"no_material_editor_smoke: {item}" for item in no_material_report.get("warnings", []))

    if status_is_blocked(transition_smoothness_report.get("status")):
        blockers.extend(f"transition_smoothness_smoke: {item}" for item in transition_smoothness_report.get("blockers", []))
    elif status_has_warning(transition_smoothness_report.get("status"), transition_smoothness_report.get("warnings", [])):
        warnings.extend(f"transition_smoothness_smoke: {item}" for item in transition_smoothness_report.get("warnings", []))

    if status_is_blocked(music_pacing_report.get("status")):
        blockers.extend(f"music_pacing_smoke: {item}" for item in music_pacing_report.get("blockers", []))
    elif status_has_warning(music_pacing_report.get("status"), music_pacing_report.get("warnings", [])):
        warnings.extend(f"music_pacing_smoke: {item}" for item in music_pacing_report.get("warnings", []))

    if status_is_blocked(bgm_musicality_report.get("status")):
        blockers.extend(f"bgm_musicality_smoke: {item}" for item in bgm_musicality_report.get("blockers", []))
    elif status_has_warning(bgm_musicality_report.get("status"), bgm_musicality_report.get("warnings", [])):
        warnings.extend(f"bgm_musicality_smoke: {item}" for item in bgm_musicality_report.get("warnings", []))

    if status_is_blocked(cover_title_report.get("status")):
        blockers.extend(f"cover_title_composition_smoke: {item}" for item in cover_title_report.get("blockers", []))
    elif status_has_warning(cover_title_report.get("status"), cover_title_report.get("warnings", [])):
        warnings.extend(f"cover_title_composition_smoke: {item}" for item in cover_title_report.get("warnings", []))

    if status_is_blocked(viewer_friction_report.get("status")):
        blockers.extend(f"viewer_friction_smoke: {item}" for item in viewer_friction_report.get("blockers", []))
    elif status_has_warning(viewer_friction_report.get("status"), viewer_friction_report.get("warnings", [])):
        warnings.extend(f"viewer_friction_smoke: {item}" for item in viewer_friction_report.get("warnings", []))

    if status_is_blocked(rendered_watchdown_report.get("status")):
        blockers.extend(f"rendered_watchdown_smoke: {item}" for item in rendered_watchdown_report.get("blockers", []))
    elif status_has_warning(rendered_watchdown_report.get("status"), rendered_watchdown_report.get("warnings", [])):
        warnings.extend(f"rendered_watchdown_smoke: {item}" for item in rendered_watchdown_report.get("warnings", []))

    if status_is_blocked(capcut_draft_report.get("status")):
        blockers.extend(f"capcut_draft_automation_smoke: {item}" for item in capcut_draft_report.get("blockers", []))
    elif status_has_warning(capcut_draft_report.get("status"), capcut_draft_report.get("warnings", [])):
        warnings.extend(f"capcut_draft_automation_smoke: {item}" for item in capcut_draft_report.get("warnings", []))

    if status_is_blocked(capcut_tooling_report.get("status")):
        blockers.extend(f"capcut_tooling_bootstrap_smoke: {item}" for item in capcut_tooling_report.get("blockers", []))
    elif status_has_warning(capcut_tooling_report.get("status"), capcut_tooling_report.get("warnings", [])):
        warnings.extend(f"capcut_tooling_bootstrap_smoke: {item}" for item in capcut_tooling_report.get("warnings", []))

    if status_is_blocked(jianying_native_report.get("status")):
        blockers.extend(f"jianying_native_roundtrip_smoke: {item}" for item in jianying_native_report.get("blockers", []))
    elif status_has_warning(jianying_native_report.get("status"), jianying_native_report.get("warnings", [])):
        warnings.extend(f"jianying_native_roundtrip_smoke: {item}" for item in jianying_native_report.get("warnings", []))

    if status_is_blocked(jianying_homeward_report.get("status")):
        blockers.extend(f"jianying_homeward_story_smoke: {item}" for item in jianying_homeward_report.get("blockers", []))
    elif status_has_warning(jianying_homeward_report.get("status"), jianying_homeward_report.get("warnings", [])):
        warnings.extend(f"jianying_homeward_story_smoke: {item}" for item in jianying_homeward_report.get("warnings", []))

    if status_is_blocked(reference_full_timeline_report.get("status")):
        blockers.extend(
            f"reference_full_timeline_smoke: {item}" for item in reference_full_timeline_report.get("blockers", [])
        )
    elif status_has_warning(
        reference_full_timeline_report.get("status"), reference_full_timeline_report.get("warnings", [])
    ):
        warnings.extend(
            f"reference_full_timeline_smoke: {item}" for item in reference_full_timeline_report.get("warnings", [])
        )

    if status_is_blocked(resolve_writeability_report.get("status")):
        prefix = "resolve_writeability"
        if (
            apply_resolve_live_write
            or apply_resolve_delivery_structure
            or apply_resolve_render_settings
            or args.require_resolve_reachable
        ):
            blockers.extend(f"{prefix}: {item}" for item in resolve_writeability_report.get("blockers", []))
        else:
            warnings.extend(f"{prefix}: {item}" for item in resolve_writeability_report.get("blockers", []))
    elif resolve_writeability_report.get("warnings"):
        warnings.extend(f"resolve_writeability: {item}" for item in resolve_writeability_report.get("warnings", []))

    if status_is_blocked(resolve_live_write_report.get("status")):
        blockers.extend(f"resolve_live_write_smoke: {item}" for item in resolve_live_write_report.get("blockers", []))
    elif status_has_warning(resolve_live_write_report.get("status"), resolve_live_write_report.get("warnings", [])):
        warnings.extend(f"resolve_live_write_smoke: {item}" for item in resolve_live_write_report.get("warnings", []))
    elif not apply_resolve_live_write and str(resolve_live_write_report.get("status")) == "ready_for_apply":
        warnings.append("resolve_live_write_smoke: dry-run only; add --apply-resolve-live-write to prove Resolve write/readback.")

    if status_is_blocked(resolve_structure_report.get("status")):
        blockers.extend(f"resolve_delivery_structure_smoke: {item}" for item in resolve_structure_report.get("blockers", []))
    elif status_has_warning(resolve_structure_report.get("status"), resolve_structure_report.get("warnings", [])):
        warnings.extend(f"resolve_delivery_structure_smoke: {item}" for item in resolve_structure_report.get("warnings", []))
    elif not apply_resolve_delivery_structure and str(resolve_structure_report.get("status")) == "ready_for_apply":
        warnings.append(
            "resolve_delivery_structure_smoke: dry-run only; add --apply-resolve-delivery-structure "
            "to prove V1/V3/A3 Resolve write/readback."
        )

    if status_is_blocked(resolve_render_readiness_report.get("status")):
        blockers.extend(f"resolve_render_readiness_smoke: {item}" for item in resolve_render_readiness_report.get("blockers", []))
    elif status_has_warning(resolve_render_readiness_report.get("status"), resolve_render_readiness_report.get("warnings", [])):
        warnings.extend(f"resolve_render_readiness_smoke: {item}" for item in resolve_render_readiness_report.get("warnings", []))
    elif not apply_resolve_render_settings and str(resolve_render_readiness_report.get("status")) == "passed":
        warnings.append(
            "resolve_render_readiness_smoke: dry-run settings only; add --apply-resolve-render-settings "
            "to prove Resolve SetRenderSettings/GetRenderSettings readback without queueing a render."
        )

    if blockers:
        status = "blocked"
    elif warnings:
        status = "passed_with_warnings"
    else:
        status = "passed"

    no_material_summary = no_material_report.get("summary") or {}
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "noMaterialEditorSmokeStatus": no_material_report.get("status"),
            "transitionSmoothnessSmokeStatus": transition_smoothness_report.get("status"),
            "goodTransitionRowsPassed": (transition_smoothness_report.get("summary") or {}).get("goodTransitionRowsPassed"),
            "badTransitionTrapBlocked": (transition_smoothness_report.get("summary") or {}).get("badTransitionTrapBlocked"),
            "badTransitionTrapBlockerCount": (transition_smoothness_report.get("summary") or {}).get("badTransitionTrapBlockerCount"),
            "smoothImportantTransitionsHaveBridgeOrMatch": (transition_smoothness_report.get("summary") or {}).get(
                "smoothImportantTransitionsHaveBridgeOrMatch"
            ),
            "motionAccentRarityPassed": (transition_smoothness_report.get("summary") or {}).get("motionAccentRarityPassed"),
            "motionAccentBgmHitPassed": (transition_smoothness_report.get("summary") or {}).get("motionAccentBgmHitPassed"),
            "motionAccentTitleSafePassed": (transition_smoothness_report.get("summary") or {}).get("motionAccentTitleSafePassed"),
            "motionAccentLandingHoldPassed": (transition_smoothness_report.get("summary") or {}).get(
                "motionAccentLandingHoldPassed"
            ),
            "noBackToBackMotionEffects": (transition_smoothness_report.get("summary") or {}).get("noBackToBackMotionEffects"),
            "noTemplateEffectLanguage": (transition_smoothness_report.get("summary") or {}).get("noTemplateEffectLanguage"),
            "requiresRealFootageForFinalSmoothness": (transition_smoothness_report.get("summary") or {}).get(
                "requiresRealFootageForFinalSmoothness"
            ),
            "claimsFinalTransitionSmoothness": (transition_smoothness_report.get("summary") or {}).get(
                "claimsFinalTransitionSmoothness"
            ),
            "musicPacingSmokeStatus": music_pacing_report.get("status"),
            "goodMusicPacingRowsPassed": (music_pacing_report.get("summary") or {}).get("goodMusicPacingRowsPassed"),
            "badMusicPacingTrapBlocked": (music_pacing_report.get("summary") or {}).get("badMusicPacingTrapBlocked"),
            "badMusicPacingTrapBlockerCount": (music_pacing_report.get("summary") or {}).get(
                "badMusicPacingTrapBlockerCount"
            ),
            "allRowsHaveBgmFileOrSearchBrief": (music_pacing_report.get("summary") or {}).get(
                "allRowsHaveBgmFileOrSearchBrief"
            ),
            "allRowsHaveBeatGridEvidence": (music_pacing_report.get("summary") or {}).get(
                "allRowsHaveBeatGridEvidence"
            ),
            "importantCutsLandOnBgmHitOrPhrase": (music_pacing_report.get("summary") or {}).get(
                "importantCutsLandOnBgmHitOrPhrase"
            ),
            "scenicBridgesHaveMusicBreath": (music_pacing_report.get("summary") or {}).get(
                "scenicBridgesHaveMusicBreath"
            ),
            "sourceVoiceMutedForBgmOnly": (music_pacing_report.get("summary") or {}).get(
                "sourceVoiceMutedForBgmOnly"
            ),
            "noHumOrPlaceholderBgm": (music_pacing_report.get("summary") or {}).get("noHumOrPlaceholderBgm"),
            "rhythmVarietyPassed": (music_pacing_report.get("summary") or {}).get("rhythmVarietyPassed"),
            "cutDensityPassed": (music_pacing_report.get("summary") or {}).get("cutDensityPassed"),
            "moodMatchPassed": (music_pacing_report.get("summary") or {}).get("moodMatchPassed"),
            "requiresRealBgmForFinalMusicPacing": (music_pacing_report.get("summary") or {}).get(
                "requiresRealBgmForFinalMusicPacing"
            ),
            "claimsFinalMusicPacing": (music_pacing_report.get("summary") or {}).get("claimsFinalMusicPacing"),
            "bgmMusicalitySmokeStatus": bgm_musicality_report.get("status"),
            "goodBgmMusicalityPassed": (bgm_musicality_report.get("summary") or {}).get("goodBgmMusicalityPassed"),
            "badBgmMusicalityTrapBlocked": (bgm_musicality_report.get("summary") or {}).get(
                "badBgmMusicalityTrapBlocked"
            ),
            "badBgmMusicalityRejectedAsHumTone": (bgm_musicality_report.get("summary") or {}).get(
                "badBgmMusicalityRejectedAsHumTone"
            ),
            "goodBgmDynamicRangeDb": (bgm_musicality_report.get("summary") or {}).get("goodBgmDynamicRangeDb"),
            "goodBgmActiveBandCount": (bgm_musicality_report.get("summary") or {}).get("goodBgmActiveBandCount"),
            "goodBgmSingleBandDominance": (bgm_musicality_report.get("summary") or {}).get(
                "goodBgmSingleBandDominance"
            ),
            "requiresRealBgmForFinalMusicality": (bgm_musicality_report.get("summary") or {}).get(
                "requiresRealBgmForFinalMusicality"
            ),
            "humanListenStillRequiredForFinalBgm": (bgm_musicality_report.get("summary") or {}).get(
                "humanListenStillRequiredForFinalBgm"
            ),
            "claimsFinalBgmMusicality": (bgm_musicality_report.get("summary") or {}).get(
                "claimsFinalBgmMusicality"
            ),
            "coverTitleCompositionSmokeStatus": cover_title_report.get("status"),
            "goodCoverTitleRowsPassed": (cover_title_report.get("summary") or {}).get("goodCoverTitleRowsPassed"),
            "badCoverTitleTrapBlocked": (cover_title_report.get("summary") or {}).get("badCoverTitleTrapBlocked"),
            "badCoverTitleTrapBlockerCount": (cover_title_report.get("summary") or {}).get(
                "badCoverTitleTrapBlockerCount"
            ),
            "singleMainTitleLayer": (cover_title_report.get("summary") or {}).get("singleMainTitleLayer"),
            "cleanDestinationTitlePassed": (cover_title_report.get("summary") or {}).get(
                "cleanDestinationTitlePassed"
            ),
            "bilingualHierarchyPassed": (cover_title_report.get("summary") or {}).get("bilingualHierarchyPassed"),
            "noDuplicateOrGhostedTitle": (cover_title_report.get("summary") or {}).get("noDuplicateOrGhostedTitle"),
            "noRouteDateInternalOverlay": (cover_title_report.get("summary") or {}).get(
                "noRouteDateInternalOverlay"
            ),
            "titleSubtitleSafeZonePassed": (cover_title_report.get("summary") or {}).get(
                "titleSubtitleSafeZonePassed"
            ),
            "scenicEstablishingEvidencePassed": (cover_title_report.get("summary") or {}).get(
                "scenicEstablishingEvidencePassed"
            ),
            "titleContrastAndStrokePassed": (cover_title_report.get("summary") or {}).get(
                "titleContrastAndStrokePassed"
            ),
            "noPortraitOpeningRegression": (cover_title_report.get("summary") or {}).get(
                "noPortraitOpeningRegression"
            ),
            "bgmOnlyOpeningTitlePassed": (cover_title_report.get("summary") or {}).get(
                "bgmOnlyOpeningTitlePassed"
            ),
            "requiresRealFrameProofForFinalCoverTitle": (cover_title_report.get("summary") or {}).get(
                "requiresRealFrameProofForFinalCoverTitle"
            ),
            "claimsFinalCoverTitle": (cover_title_report.get("summary") or {}).get("claimsFinalCoverTitle"),
            "viewerFrictionSmokeStatus": viewer_friction_report.get("status"),
            "goodViewerFrictionRowsPassed": (viewer_friction_report.get("summary") or {}).get(
                "goodViewerFrictionRowsPassed"
            ),
            "badViewerFrictionTrapBlocked": (viewer_friction_report.get("summary") or {}).get(
                "badViewerFrictionTrapBlocked"
            ),
            "badViewerFrictionTrapBlockerCount": (viewer_friction_report.get("summary") or {}).get(
                "badViewerFrictionTrapBlockerCount"
            ),
            "viewerFacingCaptionsPassed": (viewer_friction_report.get("summary") or {}).get(
                "viewerFacingCaptionsPassed"
            ),
            "noInternalWorkflowText": (viewer_friction_report.get("summary") or {}).get("noInternalWorkflowText"),
            "noBlackSlateOpeningOrEnding": (viewer_friction_report.get("summary") or {}).get(
                "noBlackSlateOpeningOrEnding"
            ),
            "viewerNoPortraitRegression": (viewer_friction_report.get("summary") or {}).get("noPortraitRegression"),
            "viewerBgmOnlyNoSourceVoicePassed": (viewer_friction_report.get("summary") or {}).get(
                "bgmOnlyNoSourceVoicePassed"
            ),
            "noHumPlaceholderBgmPassed": (viewer_friction_report.get("summary") or {}).get(
                "noHumPlaceholderBgmPassed"
            ),
            "bridgeContinuityPassed": (viewer_friction_report.get("summary") or {}).get("bridgeContinuityPassed"),
            "subtitleDensityCuePassed": (viewer_friction_report.get("summary") or {}).get(
                "subtitleDensityCuePassed"
            ),
            "viewerTransitionMotivationPassed": (viewer_friction_report.get("summary") or {}).get(
                "transitionMotivationPassed"
            ),
            "viewerPurposePassed": (viewer_friction_report.get("summary") or {}).get("viewerPurposePassed"),
            "endingAftertastePassed": (viewer_friction_report.get("summary") or {}).get("endingAftertastePassed"),
            "requiresRealRenderWatchdownForFinalViewerFriction": (viewer_friction_report.get("summary") or {}).get(
                "requiresRealRenderWatchdownForFinalViewerFriction"
            ),
            "claimsFinalViewerFriction": (viewer_friction_report.get("summary") or {}).get(
                "claimsFinalViewerFriction"
            ),
            "renderedWatchdownSmokeStatus": rendered_watchdown_report.get("status"),
            "goodRenderedWatchdownPassed": (rendered_watchdown_report.get("summary") or {}).get(
                "goodRenderedWatchdownPassed"
            ),
            "badRenderedWatchdownTrapBlocked": (rendered_watchdown_report.get("summary") or {}).get(
                "badRenderedWatchdownTrapBlocked"
            ),
            "badRenderedWatchdownTrapBlockerCount": (rendered_watchdown_report.get("summary") or {}).get(
                "badRenderedWatchdownTrapBlockerCount"
            ),
            "goodFrameSamplesNonblank": (rendered_watchdown_report.get("summary") or {}).get(
                "goodFrameSamplesNonblank"
            ),
            "goodFrameSamplesLandscape": (rendered_watchdown_report.get("summary") or {}).get(
                "goodFrameSamplesLandscape"
            ),
            "goodAudioStreamPresent": (rendered_watchdown_report.get("summary") or {}).get(
                "goodAudioStreamPresent"
            ),
            "goodAudioNotHumLike": (rendered_watchdown_report.get("summary") or {}).get(
                "goodAudioNotHumLike"
            ),
            "badBlackFrameTrapBlocked": (rendered_watchdown_report.get("summary") or {}).get(
                "badBlackFrameTrapBlocked"
            ),
            "badPortraitTrapBlocked": (rendered_watchdown_report.get("summary") or {}).get(
                "badPortraitTrapBlocked"
            ),
            "badInternalTextTrapBlocked": (rendered_watchdown_report.get("summary") or {}).get(
                "badInternalTextTrapBlocked"
            ),
            "badHumAudioTrapBlocked": (rendered_watchdown_report.get("summary") or {}).get(
                "badHumAudioTrapBlocked"
            ),
            "badFinalClaimTrapBlocked": (rendered_watchdown_report.get("summary") or {}).get(
                "badFinalClaimTrapBlocked"
            ),
            "requiresRealRenderWatchdownForFinalQuality": (rendered_watchdown_report.get("summary") or {}).get(
                "requiresRealRenderWatchdownForFinalQuality"
            ),
            "claimsFinalRenderedWatchdown": (rendered_watchdown_report.get("summary") or {}).get(
                "claimsFinalRenderedWatchdown"
            ),
            "capcutDraftAutomationSmokeStatus": capcut_draft_report.get("status"),
            "goodPlaintextDraftExperimentReady": (capcut_draft_report.get("summary") or {}).get(
                "goodPlaintextDraftExperimentReady"
            ),
            "opaqueDraftTrapBlocked": (capcut_draft_report.get("summary") or {}).get("opaqueDraftTrapBlocked"),
            "opaqueDraftTrapBlockerCount": (capcut_draft_report.get("summary") or {}).get(
                "opaqueDraftTrapBlockerCount"
            ),
            "plaintextDraftDetected": (capcut_draft_report.get("summary") or {}).get("plaintextDraftDetected"),
            "encryptedDraftDetectedNotModified": (capcut_draft_report.get("summary") or {}).get(
                "encryptedDraftDetectedNotModified"
            ),
            "directDraftExportStillUnverified": (capcut_draft_report.get("summary") or {}).get(
                "directDraftExportStillUnverified"
            ),
            "toolCandidateCount": (capcut_draft_report.get("summary") or {}).get("toolCandidateCount"),
            "draftAutomationCandidateCount": (capcut_draft_report.get("summary") or {}).get(
                "draftAutomationCandidateCount"
            ),
            "cloudRenderCandidateCount": (capcut_draft_report.get("summary") or {}).get(
                "cloudRenderCandidateCount"
            ),
            "cloudRenderVerified": (capcut_draft_report.get("summary") or {}).get("cloudRenderVerified"),
            "cutcliAvailableInFixture": (capcut_draft_report.get("summary") or {}).get(
                "cutcliAvailableInFixture"
            ),
            "cutcliCloudRenderVerified": (capcut_draft_report.get("summary") or {}).get(
                "cutcliCloudRenderVerified"
            ),
            "claimsCutcliCloudRender": (capcut_draft_report.get("summary") or {}).get(
                "claimsCutcliCloudRender"
            ),
            "macosNoGuiFinalExportStillUnverified": (capcut_draft_report.get("summary") or {}).get(
                "macosNoGuiFinalExportStillUnverified"
            ),
            "requiresSeparateCloudRenderExperiment": (capcut_draft_report.get("summary") or {}).get(
                "requiresSeparateCloudRenderExperiment"
            ),
            "claimsFinalCapcutBackendAutomation": (capcut_draft_report.get("summary") or {}).get(
                "claimsFinalCapcutBackendAutomation"
            ),
            "claimsFinalCapcutDraftAutomation": (capcut_draft_report.get("summary") or {}).get(
                "claimsFinalCapcutDraftAutomation"
            ),
            "capcutToolingBootstrapSmokeStatus": capcut_tooling_report.get("status"),
            "toolingBootstrapReady": (capcut_tooling_report.get("summary") or {}).get(
                "toolingBootstrapReady"
            ),
            "safeThrowawayExperimentReady": (capcut_tooling_report.get("summary") or {}).get(
                "safeThrowawayExperimentReady"
            ),
            "missingToolTrapBlocked": (capcut_tooling_report.get("summary") or {}).get(
                "missingToolTrapBlocked"
            ),
            "temporaryInstallPlanPrepared": (capcut_tooling_report.get("summary") or {}).get(
                "temporaryInstallPlanPrepared"
            ),
            "postInstallProofCommandsPrepared": (capcut_tooling_report.get("summary") or {}).get(
                "postInstallProofCommandsPrepared"
            ),
            "allInstallCommandsSandboxScoped": (capcut_tooling_report.get("summary") or {}).get(
                "allInstallCommandsSandboxScoped"
            ),
            "downloadOrInstallRan": (capcut_tooling_report.get("summary") or {}).get(
                "downloadOrInstallRan"
            ),
            "realDraftModificationAllowed": (capcut_tooling_report.get("summary") or {}).get(
                "realDraftModificationAllowed"
            ),
            "requiresDaVinciDefaultFinish": (capcut_tooling_report.get("summary") or {}).get(
                "requiresDaVinciDefaultFinish"
            ),
            "capcutToolingCloudRenderVerified": (capcut_tooling_report.get("summary") or {}).get(
                "cloudRenderVerified"
            ),
            "capcutToolingClaimsCutcliCloudRender": (capcut_tooling_report.get("summary") or {}).get(
                "claimsCutcliCloudRender"
            ),
            "capcutToolingClaimsFinalCapcutBackendAutomation": (
                capcut_tooling_report.get("summary") or {}
            ).get("claimsFinalCapcutBackendAutomation"),
            "capcutToolingClaimsFinalCapcutDraftAutomation": (
                capcut_tooling_report.get("summary") or {}
            ).get("claimsFinalCapcutDraftAutomation"),
            "jianyingNativeRoundtripSmokeStatus": jianying_native_report.get("status"),
            "freeNativeAssetAccepted": (jianying_native_report.get("summary") or {}).get("freeNativeAssetAccepted"),
            "vipNativeAssetTrapBlocked": (jianying_native_report.get("summary") or {}).get("vipNativeAssetTrapBlocked"),
            "freeTtsVoiceDetectedFromLocalCache": (jianying_native_report.get("summary") or {}).get(
                "freeTtsVoiceDetectedFromLocalCache"
            ),
            "subtitleDoesNotAutoEnableTts": (jianying_native_report.get("summary") or {}).get(
                "subtitleDoesNotAutoEnableTts"
            ),
            "preparedJianyingSamiTtsAccepted": (jianying_native_report.get("summary") or {}).get(
                "preparedJianyingSamiTtsAccepted"
            ),
            "preparedTtsStaleSrtTrapBlocked": (jianying_native_report.get("summary") or {}).get(
                "preparedTtsStaleSrtTrapBlocked"
            ),
            "preparedTtsWrongVoiceTrapBlocked": (jianying_native_report.get("summary") or {}).get(
                "preparedTtsWrongVoiceTrapBlocked"
            ),
            "preparedTtsFallbackVoiceForbidden": (jianying_native_report.get("summary") or {}).get(
                "preparedTtsFallbackVoiceForbidden"
            ),
            "preparedTtsDoesNotClaimPlaybackBeforeProof": (
                jianying_native_report.get("summary") or {}
            ).get("preparedTtsDoesNotClaimPlaybackBeforeProof"),
            "preparedTtsPlaybackAndListenVerified": (jianying_native_report.get("summary") or {}).get(
                "preparedTtsPlaybackAndListenVerified"
            ),
            "preservedSourceAudioPolicyAccepted": (jianying_native_report.get("summary") or {}).get(
                "preservedSourceAudioPolicyAccepted"
            ),
            "mutedSpeechTrapBlocked": (jianying_native_report.get("summary") or {}).get(
                "mutedSpeechTrapBlocked"
            ),
            "audiblePureScenicDroneTrapBlocked": (jianying_native_report.get("summary") or {}).get(
                "audiblePureScenicDroneTrapBlocked"
            ),
            "highVolumeBgmOverSourceAudioTrapBlocked": (
                jianying_native_report.get("summary") or {}
            ).get("highVolumeBgmOverSourceAudioTrapBlocked"),
            "ttsOverSourceAudioTrapBlocked": (jianying_native_report.get("summary") or {}).get(
                "ttsOverSourceAudioTrapBlocked"
            ),
            "missingDroneScenicBgmTrapBlocked": (
                jianying_native_report.get("summary") or {}
            ).get("missingDroneScenicBgmTrapBlocked"),
            "missingAction4ScenicBgmTrapBlocked": (
                jianying_native_report.get("summary") or {}
            ).get("missingAction4ScenicBgmTrapBlocked"),
            "mutedAudioDesertTrapBlocked": (jianying_native_report.get("summary") or {}).get(
                "mutedAudioDesertTrapBlocked"
            ),
            "opaqueJianying11RoundtripAccepted": (
                jianying_native_report.get("summary") or {}
            ).get("opaqueJianying11RoundtripAccepted"),
            "ttsFilesAloneDoNotClaimPlayback": (jianying_native_report.get("summary") or {}).get(
                "ttsFilesAloneDoNotClaimPlayback"
            ),
            "ttsGeneratedAndPlaybackVerified": (jianying_native_report.get("summary") or {}).get(
                "ttsGeneratedAndPlaybackVerified"
            ),
            "jianyingExportReadBackVerified": (jianying_native_report.get("summary") or {}).get(
                "exportReadBackVerified"
            ),
            "jianyingVideoOnlyExportTrapBlocked": (jianying_native_report.get("summary") or {}).get(
                "videoOnlyExportTrapBlocked"
            ),
            "claimsFinalTravelFilmFromJianyingNativeSmoke": (jianying_native_report.get("summary") or {}).get(
                "claimsFinalTravelFilm"
            ),
            "jianyingHomewardStorySmokeStatus": jianying_homeward_report.get("status"),
            "goodHomewardStoryPolicyPassed": (jianying_homeward_report.get("summary") or {}).get(
                "goodHomewardStoryPolicyPassed"
            ),
            "badHomewardStoryTrapBlocked": (jianying_homeward_report.get("summary") or {}).get(
                "badHomewardStoryTrapBlocked"
            ),
            "upwardMotionAccentRare": (jianying_homeward_report.get("summary") or {}).get(
                "upwardMotionAccentRare"
            ),
            "minimumFiveStableBoundariesPolicy": (jianying_homeward_report.get("summary") or {}).get(
                "minimumFiveStableBoundariesPolicy"
            ),
            "homewardTaskChainRequired": (jianying_homeward_report.get("summary") or {}).get(
                "homewardTaskChainRequired"
            ),
            "homewardBgmCoversVisualTimeline": (jianying_homeward_report.get("summary") or {}).get(
                "bgmCoversVisualTimeline"
            ),
            "homewardHumanBgmListenRequired": (jianying_homeward_report.get("summary") or {}).get(
                "humanBgmListenRequired"
            ),
            "homewardFullExportWatchdownRequired": (jianying_homeward_report.get("summary") or {}).get(
                "fullExportWatchdownRequired"
            ),
            "claimsFinalJianyingFilmFromStaticSmoke": (jianying_homeward_report.get("summary") or {}).get(
                "claimsFinalJianyingFilmFromStaticSmoke"
            ),
            "referenceFullTimelineSmokeStatus": reference_full_timeline_report.get("status"),
            "referenceFullDecodeCoveragePassed": (reference_full_timeline_report.get("summary") or {}).get(
                "fullDecodeCoveragePassed"
            ),
            "fastMotionPerFrameOvercountPrevented": (reference_full_timeline_report.get("summary") or {}).get(
                "fastMotionPerFrameOvercountPrevented"
            ),
            "referenceTimelineStripSheetsExist": (reference_full_timeline_report.get("summary") or {}).get(
                "timelineStripSheetsExist"
            ),
            "referenceBoundaryEvidenceComplete": (reference_full_timeline_report.get("summary") or {}).get(
                "boundaryEvidenceComplete"
            ),
            "shallowReferenceTrapBlocked": (reference_full_timeline_report.get("summary") or {}).get(
                "shallowReferenceTrapBlocked"
            ),
            "claimsReferenceStyleLearnedFromSyntheticFixture": (
                reference_full_timeline_report.get("summary") or {}
            ).get("claimsReferenceStyleLearnedFromSyntheticFixture"),
            "resolveAllApplyRequested": apply_resolve_all,
            "resolveWriteabilityStatus": resolve_writeability_report.get("status"),
            "resolveLiveWriteStatus": resolve_live_write_report.get("status"),
            "resolveLiveWriteApplied": apply_resolve_live_write,
            "resolveLiveWriteReadbackIdentityAccepted": (resolve_live_write_report.get("summary") or {}).get(
                "readbackIdentityAccepted"
            ),
            "resolveLiveWriteReadbackSourcePathsMatch": (resolve_live_write_report.get("summary") or {}).get(
                "readbackSourcePathsMatch"
            ),
            "resolveDeliveryStructureStatus": resolve_structure_report.get("status"),
            "resolveDeliveryStructureApplied": apply_resolve_delivery_structure,
            "resolveDeliveryStructureReadbackIdentityAccepted": (resolve_structure_report.get("summary") or {}).get(
                "readbackIdentityAccepted"
            ),
            "resolveDeliveryStructureReadbackSourcePathsMatch": (resolve_structure_report.get("summary") or {}).get(
                "readbackSourcePathsMatch"
            ),
            "resolveRenderReadinessStatus": resolve_render_readiness_report.get("status"),
            "resolveRenderSettingsApplied": apply_resolve_render_settings,
            "resolveRenderWidth": (resolve_render_readiness_report.get("summary") or {}).get("width"),
            "resolveRenderHeight": (resolve_render_readiness_report.get("summary") or {}).get("height"),
            "resolveRenderFps": (resolve_render_readiness_report.get("summary") or {}).get("fps"),
            "resolveRenderVideoQuality": (resolve_render_readiness_report.get("summary") or {}).get("videoQuality"),
            "resolveReadbackWidth": (resolve_render_readiness_report.get("summary") or {}).get("resolveReadbackWidth"),
            "resolveReadbackHeight": (resolve_render_readiness_report.get("summary") or {}).get("resolveReadbackHeight"),
            "resolveReadbackFps": (resolve_render_readiness_report.get("summary") or {}).get("resolveReadbackFps"),
            "resolveReadbackVideoQuality": (resolve_render_readiness_report.get("summary") or {}).get("resolveReadbackVideoQuality"),
            "resolveRenderJobCountDelta": (resolve_render_readiness_report.get("summary") or {}).get("resolveRenderJobCountDelta"),
            "resolveCurrentFormat": (resolve_render_readiness_report.get("summary") or {}).get("resolveCurrentFormat"),
            "resolveCurrentCodec": (resolve_render_readiness_report.get("summary") or {}).get("resolveCurrentCodec"),
            "resolveSetRenderSettingsAccepted": (resolve_render_readiness_report.get("summary") or {}).get(
                "resolveSetRenderSettingsAccepted"
            ),
            "resolveRenderStructurePrerequisiteReadbackIdentityAccepted": (
                resolve_render_readiness_report.get("summary") or {}
            ).get("resolveStructurePrerequisiteReadbackIdentityAccepted"),
            "resolveRenderStructurePrerequisiteSourcePathsMatch": (
                resolve_render_readiness_report.get("summary") or {}
            ).get("resolveStructurePrerequisiteSourcePathsMatch"),
            "resolveFullRenderSettingsReadbackAvailable": (resolve_render_readiness_report.get("summary") or {}).get(
                "resolveFullRenderSettingsReadbackAvailable"
            ),
            "resolveReachable": (resolve_writeability_report.get("resolveStatus") or {}).get("reachable"),
            "audienceCaptionCleanStatus": no_material_summary.get("audienceCaptionCleanStatus"),
            "audienceCaptionBadProbeStatus": no_material_summary.get("audienceCaptionBadProbeStatus"),
            "audienceCaptionBadProbeBlocked": no_material_summary.get("audienceCaptionBadProbeBlocked"),
            "audienceCaptionBadProbeViolationCount": no_material_summary.get("audienceCaptionBadProbeViolationCount"),
            "audienceCaptionTechnicalMetaTrapBlocked": no_material_summary.get(
                "audienceCaptionTechnicalMetaTrapBlocked"
            ),
            "bgmHumTrapStatus": no_material_summary.get("bgmHumTrapStatus"),
            "bgmHumTrapBlocked": no_material_summary.get("bgmHumTrapBlocked"),
            "bgmHumTrapRejectedAsHumTone": no_material_summary.get("bgmHumTrapRejectedAsHumTone"),
            "bgmHumTrapBadIdentityTerms": no_material_summary.get("bgmHumTrapBadIdentityTerms", []),
            "bgmHumTrapDynamicRangeDb": no_material_summary.get("bgmHumTrapDynamicRangeDb"),
            "bgmHumTrapActiveBandCount": no_material_summary.get("bgmHumTrapActiveBandCount"),
            "bgmHumTrapSingleBandDominance": no_material_summary.get("bgmHumTrapSingleBandDominance"),
            "jianyingInstalled": no_material_summary.get("jianyingInstalled"),
            "jianyingAppCount": no_material_summary.get("jianyingAppCount"),
            "jianyingExecutableAppCount": no_material_summary.get("jianyingExecutableAppCount"),
            "jianyingSearchRoots": no_material_summary.get("jianyingSearchRoots", []),
            "jianyingKnownAppNames": no_material_summary.get("jianyingKnownAppNames", []),
            "jianyingCapcutDraftAutomationStatus": no_material_summary.get("jianyingCapcutDraftAutomationStatus"),
            "capcutCliAvailable": no_material_summary.get("capcutCliAvailable"),
            "pyCapCutAvailable": no_material_summary.get("pyCapCutAvailable"),
            "pyJianYingDraftAvailable": no_material_summary.get("pyJianYingDraftAvailable"),
            "localDraftAutomationToolAvailable": no_material_summary.get("localDraftAutomationToolAvailable"),
            "draftRootCount": no_material_summary.get("draftRootCount"),
            "draftProjectCount": no_material_summary.get("draftProjectCount"),
            "readableDraftProjectCount": no_material_summary.get("readableDraftProjectCount"),
            "encryptedOrOpaqueDraftProjectCount": no_material_summary.get("encryptedOrOpaqueDraftProjectCount"),
            "directCreateDraftPossible": no_material_summary.get("directCreateDraftPossible"),
            "directModifyDraftPossible": no_material_summary.get("directModifyDraftPossible"),
            "directDraftAutomationReady": no_material_summary.get("directDraftAutomationReady"),
            "directDraftExportVerified": no_material_summary.get("directDraftExportVerified"),
            "requiresGuiForFinalCapCutExport": no_material_summary.get("requiresGuiForFinalCapCutExport"),
            "jianyingInstalledRequired": no_material_summary.get("jianyingInstalledRequired", bool(args.require_jianying)),
            "jianyingBlockedByMissingApp": no_material_summary.get("jianyingBlockedByMissingApp"),
            "jianyingHandoffOnlyNotGuiProof": no_material_summary.get("jianyingHandoffOnlyNotGuiProof"),
            "jianyingClaimsTtsOrExport": no_material_summary.get("jianyingClaimsTtsOrExport"),
            "jianyingHandoffStatus": (no_material_report.get("jianyingHandoff") or {}).get("status"),
            "jianyingHandoffContractStatus": (no_material_report.get("jianyingHandoffContract") or {}).get("status"),
            "jianyingTtsExportReadinessStatus": (no_material_report.get("jianyingTtsExportReadiness") or {}).get("status"),
            "jianyingGuiSmokeChecklistPrepared": (no_material_report.get("summary") or {}).get(
                "jianyingGuiSmokeChecklistPrepared"
            ),
            "jianyingGuiProofPendingFields": (no_material_report.get("summary") or {}).get(
                "jianyingGuiProofPendingFields"
            ),
            "jianyingGuiProofCompleteForClaim": (no_material_report.get("summary") or {}).get(
                "jianyingGuiProofCompleteForClaim"
            ),
            "jianyingFalseGuiClaimTrapStatus": no_material_summary.get("jianyingFalseGuiClaimTrapStatus"),
            "jianyingFalseGuiClaimTrapBlocked": no_material_summary.get("jianyingFalseGuiClaimTrapBlocked"),
            "jianyingFalseGuiNoFileClaimTrapStatus": no_material_summary.get("jianyingFalseGuiNoFileClaimTrapStatus"),
            "jianyingFalseGuiNoFileClaimTrapBlocked": no_material_summary.get("jianyingFalseGuiNoFileClaimTrapBlocked"),
            "jianyingStaleManifestCopyTrapStatus": no_material_summary.get("jianyingStaleManifestCopyTrapStatus"),
            "jianyingStaleManifestCopyTrapBlocked": no_material_summary.get("jianyingStaleManifestCopyTrapBlocked"),
            "jianyingFakeCompletedGuiProofTrapStatus": no_material_summary.get("jianyingFakeCompletedGuiProofTrapStatus"),
            "jianyingFakeCompletedGuiProofTrapBlocked": no_material_summary.get("jianyingFakeCompletedGuiProofTrapBlocked"),
            "jianyingFakeCompletedGuiProofStateAccepted": no_material_summary.get("jianyingFakeCompletedGuiProofStateAccepted"),
            "jianyingFakeCompletedGuiProofExportIsPreparedInput": no_material_summary.get(
                "jianyingFakeCompletedGuiProofExportIsPreparedInput"
            ),
            "jianyingFakeCompletedGuiProofPostExportAccepted": no_material_summary.get(
                "jianyingFakeCompletedGuiProofPostExportAccepted"
            ),
            "jianyingCurrentAuditBootstrapTrapStatus": no_material_summary.get(
                "jianyingCurrentAuditBootstrapTrapStatus"
            ),
            "jianyingCurrentAuditBootstrapTrapBlocked": no_material_summary.get(
                "jianyingCurrentAuditBootstrapTrapBlocked"
            ),
            "jianyingCurrentAuditBootstrapAcceptedByCurrentRun": no_material_summary.get(
                "jianyingCurrentAuditBootstrapAcceptedByCurrentRun"
            ),
            "jianyingCurrentAuditBootstrapWillWrite": no_material_summary.get(
                "jianyingCurrentAuditBootstrapWillWrite"
            ),
            "jianyingCurrentAuditBootstrapMatchesChecklist": no_material_summary.get(
                "jianyingCurrentAuditBootstrapMatchesChecklist"
            ),
            "jianyingCurrentAuditBootstrapExportIsPreparedInput": no_material_summary.get(
                "jianyingCurrentAuditBootstrapExportIsPreparedInput"
            ),
            "jianyingCurrentAuditBootstrapStateAccepted": no_material_summary.get(
                "jianyingCurrentAuditBootstrapStateAccepted"
            ),
            "jianyingExportOrigin": (no_material_report.get("summary") or {}).get("jianyingExportOrigin"),
            "jianyingExportCountsAsGuiProof": (no_material_report.get("summary") or {}).get("jianyingExportCountsAsGuiProof"),
            "jianyingGuiExportFileMatchesChecklist": (no_material_report.get("summary") or {}).get(
                "jianyingGuiExportFileMatchesChecklist"
            ),
            "jianyingGuiExportVideoProofAccepted": (no_material_report.get("summary") or {}).get(
                "jianyingGuiExportVideoProofAccepted"
            ),
            "blockers": len(blockers),
            "warnings": len(warnings),
        },
        "blockers": blockers,
        "warnings": warnings,
        "noMaterialEditorSmoke": compact_smoke(no_material_report),
        "transitionSmoothnessSmoke": compact_smoke(transition_smoothness_report),
        "musicPacingSmoke": compact_smoke(music_pacing_report),
        "bgmMusicalitySmoke": compact_smoke(bgm_musicality_report),
        "coverTitleCompositionSmoke": compact_smoke(cover_title_report),
        "viewerFrictionSmoke": compact_smoke(viewer_friction_report),
        "renderedWatchdownSmoke": compact_smoke(rendered_watchdown_report),
        "capcutDraftAutomationSmoke": compact_smoke(capcut_draft_report),
        "capcutToolingBootstrapSmoke": compact_smoke(capcut_tooling_report),
        "jianyingNativeRoundtripSmoke": compact_smoke(jianying_native_report),
        "jianyingHomewardStorySmoke": compact_smoke(jianying_homeward_report),
        "referenceFullTimelineSmoke": compact_smoke(reference_full_timeline_report),
        "resolveWriteability": compact_writeability(resolve_writeability_report),
        "resolveLiveWriteSmoke": compact_live_write(resolve_live_write_report),
        "resolveDeliveryStructureSmoke": compact_structure_smoke(resolve_structure_report),
        "resolveRenderReadinessSmoke": compact_render_readiness(resolve_render_readiness_report),
        "outputs": {
            "outputDir": str(output_dir),
            "reportJson": str(output_dir / "editor_delivery_matrix_report.json"),
            "reportMd": str(output_dir / "editor_delivery_matrix_report.md"),
            "noMaterialSmokeDir": str(output_dir / "no_material_editor_smoke"),
            "transitionSmoothnessSmokeDir": str(output_dir / "transition_smoothness_smoke"),
            "musicPacingSmokeDir": str(output_dir / "music_pacing_smoke"),
            "bgmMusicalitySmokeDir": str(output_dir / "bgm_musicality_smoke"),
            "coverTitleCompositionSmokeDir": str(output_dir / "cover_title_composition_smoke"),
            "viewerFrictionSmokeDir": str(output_dir / "viewer_friction_smoke"),
            "renderedWatchdownSmokeDir": str(output_dir / "rendered_watchdown_smoke"),
            "capcutDraftAutomationSmokeDir": str(output_dir / "capcut_draft_automation_smoke"),
            "capcutToolingBootstrapSmokeDir": str(output_dir / "capcut_tooling_bootstrap_smoke"),
            "jianyingNativeRoundtripSmokeDir": str(output_dir / "jianying_native_roundtrip_smoke"),
            "jianyingHomewardStorySmokeDir": str(output_dir / "jianying_homeward_story_smoke"),
            "referenceFullTimelineSmokeDir": str(output_dir / "reference_full_timeline_smoke"),
            "resolveWriteabilityDir": str(resolve_writeability_dir),
            "resolveLiveWriteDir": str(output_dir / "resolve_live_write_smoke"),
            "resolveDeliveryStructureDir": str(output_dir / "resolve_delivery_structure_smoke"),
            "resolveRenderReadinessDir": str(output_dir / "resolve_render_readiness_smoke"),
        },
        "safety": {
            "writesResolve": bool(
                apply_resolve_live_write or apply_resolve_delivery_structure or apply_resolve_render_settings
            ),
            "setsResolveRenderSettings": apply_resolve_render_settings,
            "createsNewResolveProjectOnly": bool(
                apply_resolve_live_write or apply_resolve_delivery_structure or apply_resolve_render_settings
            ),
            "queuesRender": False,
            "startsRender": False,
            "launchesJianyingOrCapCut": False,
            "assumesJianyingDirectApi": False,
            "claimsJianyingTtsOrExport": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
        },
    }
    write_json(output_dir / "editor_delivery_matrix_report.json", report)
    write_markdown(output_dir / "editor_delivery_matrix_report.md", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the no-material editor delivery matrix.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--require-resolve-reachable", action="store_true")
    parser.add_argument(
        "--require-jianying",
        "--require-jianying-installed",
        dest="require_jianying",
        action="store_true",
        help="Require a locally installed Jianying/CapCut app; otherwise the matrix blocks instead of treating handoff readiness as GUI proof.",
    )
    parser.add_argument(
        "--apply-resolve-all",
        action="store_true",
        help=(
            "Apply all safe non-render Resolve proofs: live write, V1/V3/A3 structure, "
            "and render settings. This never queues or starts a render."
        ),
    )
    parser.add_argument("--apply-resolve-live-write", action="store_true")
    parser.add_argument("--apply-resolve-delivery-structure", action="store_true")
    parser.add_argument("--resolve-project-name")
    parser.add_argument("--resolve-timeline-name")
    parser.add_argument("--resolve-structure-project-name")
    parser.add_argument("--resolve-structure-timeline-name")
    parser.add_argument("--duration-seconds", type=float, default=0.8)
    parser.add_argument("--clip-seconds", type=float, default=0.45)
    parser.add_argument("--clip-count", type=int, default=3)
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--render-width", type=int, default=3840)
    parser.add_argument("--render-height", type=int, default=2160)
    parser.add_argument("--render-fps", type=float, default=59.94)
    parser.add_argument("--render-video-quality", type=int, default=80000)
    parser.add_argument("--render-min-width", type=int, default=3840)
    parser.add_argument("--render-min-height", type=int, default=2160)
    parser.add_argument("--render-min-fps", type=float, default=50.0)
    parser.add_argument("--render-min-video-quality", type=int, default=80000)
    parser.add_argument("--render-format", default="mp4")
    parser.add_argument("--render-codec", default="H.264")
    parser.add_argument("--apply-resolve-render-settings", action="store_true")
    parser.add_argument("--resolve-render-project-name")
    parser.add_argument("--resolve-render-timeline-name")
    parser.add_argument("--render-settings-timeline-width", type=int, default=3840)
    parser.add_argument("--render-settings-timeline-height", type=int, default=2160)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"], "warnings": report["warnings"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

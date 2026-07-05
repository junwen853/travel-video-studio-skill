#!/usr/bin/env python3
"""Run a no-material smoke for the raw-folder-to-final one-shot autonomy gate."""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import audit_one_shot_autonomy_contract


PASSED = "passed"
BLOCKED = "blocked"


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def accepted_status(spec: dict[str, Any]) -> str:
    accepted = set(spec.get("accepted") or [])
    for status in (
        "passed",
        "ready",
        "ready_no_unattended_repairs_needed",
        "ready_no_editorial_watchdown_repairs_needed",
        "ready_with_transition_watch_reel",
        "passed_no_important_transitions",
    ):
        if status in accepted:
            return status
    return sorted(accepted)[0]


def good_summary_for(report_id: str) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "syntheticFixtureOnly": True,
        "usesUserFootage": False,
        "claimsOneShotV14FromNoMaterial": False,
        "claimsDaVinciLevelFirstRunFromNoMaterial": False,
    }
    if report_id == "raw_intake_completeness_audit":
        summary.update(
            {
                "activeSourceVideoCount": 18,
                "recognitionCoverageRatio": 1.0,
                "routeMissingVideoCount": 0,
                "routeDuplicateVideoCount": 0,
                "footageSelectMissingVideoCount": 0,
                "activeDerivedVideoCount": 0,
                "staleArtifactCount": 0,
            }
        )
    elif report_id == "large_source_unattended_readiness_contract_audit":
        summary.update({"blockedCheckCount": 0, "unattendedFirstDraftStatus": "passed"})
    elif report_id == "opening_story_plan":
        summary.update({"beatRowCount": 6, "missingBeatCount": 0})
    elif report_id == "edit_rhythm_plan":
        summary.update({"primaryVisualShotCount": 24, "rowsWithDecisionFields": 24})
    elif report_id == "creator_cut_plan":
        summary.update({"creatorDecisionRowCount": 24})
    elif report_id == "title_typography_plan":
        summary.update({"titleRowCount": 5, "cleanRowCount": 5})
    elif report_id == "rendered_title_visibility_contract_audit":
        summary.update(
            {
                "sampleCount": 5,
                "minTitleSamples": 3,
                "visibleSampleCount": 5,
                "scenicBackgroundSampleCount": 5,
                "foregroundLiftSampleCount": 5,
                "openingSampleCount": 1,
                "chapterSampleCount": 3,
                "minChapterSamples": 1,
                "endingSampleCount": 1,
                "minimumObservedBrightPixelRatio": 0.08,
                "minimumObservedEdgePixelRatio": 0.11,
                "minimumObservedLumaStddev": 31.0,
                "minimumObservedBackgroundSpatialEdgeRatio": 0.04,
                "minimumObservedBackgroundLumaStddev": 18.0,
                "minimumObservedBackgroundLumaRange": 90.0,
                "minimumObservedForegroundMeanLumaLift": 20.0,
                "ocrForbiddenHitCount": 0,
                "thresholds": {
                    "minTitleBrightRatio": 0.01,
                    "minTitleEdgeRatio": 0.05,
                    "minTitleLumaStddev": 18.0,
                    "minBackgroundSpatialEdgeRatio": 0.005,
                    "minBackgroundLumaStddev": 6.0,
                    "minBackgroundLumaRange": 25.0,
                    "minTitleForegroundMeanLumaLift": 8.0,
                },
            }
        )
    elif report_id == "caption_story_plan":
        summary.update({"subtitleCueCount": 180, "cuesPerMinute": 6.0, "textOnlyNarrationExport": True})
    elif report_id == "audience_caption_contract_audit":
        summary.update({"violationCount": 0})
    elif report_id == "subtitle_overlay_contract_audit":
        summary.update(
            {
                "renderedCueCount": 150,
                "minimumRenderedCues": 80,
                "blueprintOverlayClipCountOnTrack": 150,
                "subtitleTitleOverlapCount": 0,
                "audioStreamCount": 0,
                "visiblePixelProbeCount": 6,
                "probedFileCount": 6,
                "minimumObservedNontransparentPixelRatio": 0.015,
                "requiredNontransparentPixelRatio": 0.0005,
            }
        )
    elif report_id == "rendered_subtitle_visibility_contract_audit":
        summary.update(
            {
                "sampleCount": 8,
                "minSampleCount": 6,
                "visibleSampleCount": 8,
                "minimumObservedBrightPixelRatio": 0.01,
                "minimumObservedDarkPixelRatio": 0.04,
                "thresholds": {"minBrightRatio": 0.001, "minDarkRatio": 0.01},
            }
        )
    elif report_id == "bgm_selection_package":
        summary.update({"candidateCount": 4, "buildCommandAvailable": True, "blueprintBgmAssetCount": 1})
    elif report_id == "bgm_musicality_contract_audit":
        summary.update(
            {
                "namedTrackCount": 2,
                "phraseRowCount": 8,
                "audio": {"activeBandCount": 5, "singleBandDominance": 0.31},
            }
        )
    elif report_id == "final_bgm_mix_contract_audit":
        summary.update(
            {
                "sampleWindowCount": 12,
                "focusWindowCount": 4,
                "focusAudibleCount": 4,
                "audibleWindowRatio": 0.95,
                "musicLikeWindowRatio": 0.72,
                "humRiskWindowRatio": 0.0,
            }
        )
    elif report_id == "audio_scene_policy_plan":
        summary.update(
            {
                "policyMode": "bgm_only_no_camera_voice",
                "voiceoverDisabled": True,
                "sourceAudioDisabled": True,
                "sourceAudioRiskCount": 0,
            }
        )
    elif report_id == "transition_reference_selection":
        summary.update({"candidateRowCount": 10, "selectedRowCount": 10, "blockedSelectionRowCount": 0})
    elif report_id == "transition_watch_reel":
        summary.update(
            {
                "importantReelRowCount": 4,
                "clipCount": 4,
                "readyReelRowCount": 4,
                "blockedReelRowCount": 0,
                "packageLocalClipCount": 4,
                "mutedClipCount": 4,
                "reelBuilt": True,
            }
        )
    elif report_id == "transition_watch_reel_review_contract_audit":
        summary.update(
            {
                "reelRowCount": 4,
                "passedReviewRowCount": 4,
                "blockedReviewRowCount": 0,
                "blockedCheckCount": 0,
                "reelHasAudio": False,
                "highIntensityRunMax": 1,
                "familyRunMax": 2,
            }
        )
    elif report_id == "transition_sequence_satisfaction_contract_audit":
        summary.update(
            {
                "requiredSequenceReportCount": 30,
                "passedSequenceReportCount": 30,
                "transitionSequenceRowCount": 0,
                "p0TransitionSequenceRowCount": 0,
                "p1TransitionSequenceRowCount": 0,
                "metricIssueCount": 0,
            }
        )
    elif report_id == "transition_reference_readiness_contract_audit":
        summary.update(
            {
                "requiredTransitionReportCount": 42,
                "passedTransitionReportCount": 42,
                "transitionReadinessRowCount": 0,
                "p0TransitionReadinessRowCount": 0,
                "p1TransitionReadinessRowCount": 0,
                "metricIssueCount": 0,
            }
        )
    elif report_id == "rendered_transition_proof_contract_audit":
        summary.update(
            {
                "rawTransitionRowCount": 8,
                "auditedTransitionRowCount": 8,
                "blockedTransitionRowCount": 0,
                "rowsWithBlankOrBlackFrame": 0,
                "rowsWithWhiteFlash": 0,
                "rowsWithPillarbox": 0,
                "rowsWithStrobeLikeLumaJump": 0,
                "blockerCount": 0,
            }
        )
    elif report_id == "reference_profile_application_contract_audit":
        summary.update(
            {
                "styleTargetKeyCount": 6,
                "requiredArtifactCount": 8,
                "passedArtifactCount": 8,
                "directReferenceArtifactCount": 5,
                "passedDirectReferenceArtifactCount": 5,
                "blockerCount": 0,
            }
        )
    elif report_id == "reference_transition_profile_contract_audit":
        summary.update(
            {
                "transitionRowCount": 8,
                "requiredReportCount": 8,
                "readyReportCount": 8,
                "motionShare": 0.2,
                "importantBridgeBreathCoverage": 1.0,
                "maxFamilyRun": 2,
                "dominantFamilyShare": 0.45,
                "blockerCount": 0,
            }
        )
    elif report_id == "reference_scene_grammar_contract_audit":
        summary.update(
            {
                "visualClipCount": 24,
                "openingFunctionCount": 3,
                "chapterCount": 4,
                "chaptersPassed": 4,
                "chaptersBlocked": 0,
                "endingClipCount": 1,
                "pairContinuityStatus": "passed",
                "weakPairFitCount": 0,
                "openingStoryPlanExists": True,
                "chapterArcPlanExists": True,
                "creatorCutPlanExists": True,
                "blockerCount": 0,
            }
        )
    elif report_id == "timeline_variety_contract_audit":
        summary.update(
            {
                "visualClipCount": 24,
                "rawSourceClipCount": 12,
                "globalFunctionGroupCount": 6,
                "sameSourceRunMax": 2,
                "sameFunctionRunMax": 3,
                "movementReady": True,
                "textureReady": True,
                "payoffReady": True,
                "aftertasteReady": True,
                "chaptersNeedingVarietyOrRetime": 0,
                "referenceSceneChaptersBlocked": 0,
                "transitionCadenceStatus": "passed",
                "finalBlueprintLineageStatus": "passed",
                "blockedCheckCount": 0,
            }
        )
    elif report_id == "director_intent_contract_audit":
        summary.update({"blocked": 0, "total": 12, "passed": 12, "warnings": 0})
    elif report_id == "route_texture_contract_audit":
        summary.update({"chapterWindowCount": 4, "passedChapters": 4})
    elif report_id == "final_viewer_friction_contract_audit":
        summary.update(
            {
                "evidenceReportCount": 22,
                "passedEvidenceReportCount": 22,
                "viewerFrictionRowCount": 0,
                "p0ViewerFrictionRowCount": 0,
                "p1ViewerFrictionRowCount": 0,
            }
        )
    elif report_id == "editorial_watchdown_repair_plan":
        summary.update(
            {
                "watchRowCount": 6,
                "closedWatchRowCount": 6,
                "repairRowCount": 0,
                "supportingReportIssueCount": 0,
                "finalOutputExists": True,
            }
        )
    elif report_id == "first_draft_satisfaction_contract_audit":
        summary.update(
            {
                "requiredReportCount": 42,
                "passedReportCount": 42,
                "satisfactionRowCount": 0,
                "p0SatisfactionRowCount": 0,
                "p1SatisfactionRowCount": 0,
            }
        )
    elif report_id == "unattended_repair_queue":
        summary.update(
            {
                "repairRowCount": 0,
                "p0RepairRowCount": 0,
                "p1RepairRowCount": 0,
                "missingRequiredReportCount": 0,
                "blockedReportCount": 0,
                "unactionableRepairRowCount": 0,
            }
        )
    elif report_id == "whole_film_satisfaction_contract_audit":
        summary.update(
            {
                "requiredWholeFilmReportCount": 21,
                "passedWholeFilmReportCount": 21,
                "wholeFilmSatisfactionRowCount": 0,
                "p0WholeFilmSatisfactionRowCount": 0,
                "p1WholeFilmSatisfactionRowCount": 0,
                "metricIssueCount": 0,
            }
        )
    elif report_id == "unattended_first_draft_contract_audit":
        summary.update({"requiredGateCount": 14, "passedGateCount": 14, "blockedGateCount": 0})
    return summary


def write_good_package(package_dir: Path) -> None:
    for spec in audit_one_shot_autonomy_contract.REPORT_SPECS:
        report_id = str(spec["reportId"])
        write_json(
            package_dir / str(spec["path"]),
            {
                "createdAt": datetime.now().isoformat(timespec="seconds"),
                "status": accepted_status(spec),
                "summary": good_summary_for(report_id),
                "blockers": [],
                "warnings": [],
            },
        )


def write_bad_package(package_dir: Path) -> None:
    write_json(
        package_dir / "raw_intake_completeness_audit.json",
        {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "status": "passed",
            "summary": {
                "activeSourceVideoCount": 8,
                "recognitionCoverageRatio": 0.38,
                "routeMissingVideoCount": 4,
                "routeDuplicateVideoCount": 1,
                "footageSelectMissingVideoCount": 5,
                "activeDerivedVideoCount": 2,
                "staleArtifactCount": 3,
            },
            "blockers": [],
            "warnings": [],
        },
    )
    write_json(
        package_dir / "opening_story_plan" / "opening_story_plan.json",
        {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "status": "blocked_opening_story_plan",
            "summary": {"beatRowCount": 2, "missingBeatCount": 4},
            "blockers": ["opening lacks destination proof, clean title, texture, and chapter handoff"],
            "warnings": [],
        },
    )
    write_json(
        package_dir / "transition_sequence_satisfaction_contract_audit.json",
        {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "status": "passed",
            "summary": {
                "requiredSequenceReportCount": 12,
                "passedSequenceReportCount": 9,
                "transitionSequenceRowCount": 5,
                "p0TransitionSequenceRowCount": 2,
                "metricIssueCount": 3,
            },
            "blockers": [],
            "warnings": [],
        },
    )
    write_json(
        package_dir / "unattended_repair_queue" / "unattended_repair_queue.json",
        {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "status": "ready_no_unattended_repairs_needed",
            "summary": {
                "repairRowCount": 4,
                "p0RepairRowCount": 2,
                "p1RepairRowCount": 2,
                "missingRequiredReportCount": 3,
                "blockedReportCount": 2,
                "unactionableRepairRowCount": 1,
            },
            "blockers": [],
            "warnings": [],
        },
    )
    write_json(
        package_dir / "whole_film_satisfaction_contract_audit.json",
        {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "status": "passed",
            "summary": {
                "requiredWholeFilmReportCount": 6,
                "passedWholeFilmReportCount": 4,
                "wholeFilmSatisfactionRowCount": 3,
                "p0WholeFilmSatisfactionRowCount": 2,
                "p1WholeFilmSatisfactionRowCount": 1,
                "metricIssueCount": 2,
            },
            "blockers": [],
            "warnings": [],
        },
    )


def audit_package(package_dir: Path) -> dict[str, Any]:
    args = SimpleNamespace(package_dir=str(package_dir), max_rows=0, json=True)
    report = audit_one_shot_autonomy_contract.build_report(package_dir, args)
    audit_one_shot_autonomy_contract.write_json(package_dir / "one_shot_autonomy_contract_audit.json", report)
    audit_one_shot_autonomy_contract.write_markdown(package_dir / "one_shot_autonomy_contract_audit.md", report)
    return report


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# No-Material One-Shot Autonomy Smoke",
        "",
        f"Status: `{report['status']}`",
        "",
        "## Summary",
        "",
        "```json",
        json.dumps(report["summary"], ensure_ascii=False, indent=2),
        "```",
    ]
    if report.get("blockers"):
        lines.extend(["", "## Blockers"])
        lines.extend(f"- {item}" for item in report["blockers"])
    if report.get("warnings"):
        lines.extend(["", "## Warnings"])
        lines.extend(f"- {item}" for item in report["warnings"])
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    good_package = output_dir / "good_one_shot_package"
    bad_package = output_dir / "bad_one_shot_package"
    write_good_package(good_package)
    write_bad_package(bad_package)
    good_report = audit_package(good_package)
    bad_report = audit_package(bad_package)

    good_summary = good_report.get("summary") if isinstance(good_report.get("summary"), dict) else {}
    bad_summary = bad_report.get("summary") if isinstance(bad_report.get("summary"), dict) else {}
    good_passed = good_report.get("status") == "passed"
    bad_trap_blocked = (
        bad_report.get("status") == "blocked_one_shot_autonomy"
        and int(bad_summary.get("oneShotAutonomyRowCount") or 0) >= 10
        and int(bad_summary.get("missingReportCount") or 0) >= 10
        and int(bad_summary.get("metricIssueCount") or 0) >= 3
    )

    blockers: list[str] = []
    warnings: list[str] = []
    if not good_passed:
        blockers.extend(f"good_one_shot_autonomy: {item}" for item in good_report.get("blockers", ["not audited"]))
    if not bad_trap_blocked:
        blockers.append("bad_one_shot_autonomy: missing/report-metric trap did not block strongly enough")

    status = BLOCKED if blockers else "passed_with_warnings" if warnings else PASSED
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "goodOneShotAutonomyPassed": good_passed,
            "badOneShotAutonomyTrapBlocked": bad_trap_blocked,
            "goodRequiredOneShotReportCount": good_summary.get("requiredReportCount"),
            "goodPassedOneShotReportCount": good_summary.get("passedReportCount"),
            "goodOneShotAutonomyRowCount": good_summary.get("oneShotAutonomyRowCount"),
            "badOneShotAutonomyRowCount": bad_summary.get("oneShotAutonomyRowCount"),
            "badMissingReportCount": bad_summary.get("missingReportCount"),
            "badMetricIssueCount": bad_summary.get("metricIssueCount"),
            "requiresRawFolderToFinalChain": True,
            "requiresNoExtraDiagnosis": True,
            "requiresResolveBlueprintPreflight": True,
            "requiresOpeningChapterRhythmAudioTransitionReferenceDirectorWatchdown": True,
            "requiresNoOpenUnattendedRepairRows": True,
            "claimsOneShotV14FromNoMaterial": False,
            "claimsDaVinciLevelFirstRunFromNoMaterial": False,
            "blockers": len(blockers),
            "warnings": len(warnings),
        },
        "blockers": blockers,
        "warnings": warnings,
        "outputs": {
            "goodPackageDir": str(good_package),
            "goodAuditJson": str(good_package / "one_shot_autonomy_contract_audit.json"),
            "badPackageDir": str(bad_package),
            "badAuditJson": str(bad_package / "one_shot_autonomy_contract_audit.json"),
            "reportJson": str(output_dir / "no_material_one_shot_autonomy_smoke.json"),
            "reportMarkdown": str(output_dir / "no_material_one_shot_autonomy_smoke.md"),
        },
        "safety": {
            "usesUserFootage": False,
            "writesResolve": False,
            "queuesRender": False,
            "launchesJianyingOrCapCut": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
            "writesSyntheticFixtureReportsOnly": True,
        },
    }
    write_json(output_dir / "no_material_one_shot_autonomy_smoke.json", report)
    write_markdown(output_dir / "no_material_one_shot_autonomy_smoke.md", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a no-material one-shot autonomy smoke.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if report["status"] == PASSED else 2


if __name__ == "__main__":
    raise SystemExit(main())

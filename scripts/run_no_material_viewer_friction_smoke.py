#!/usr/bin/env python3
"""Run a no-material viewer-friction contract smoke."""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any


INTERNAL_TERMS = (
    "qa",
    "v14",
    "codex",
    "resolve",
    "davinci",
    "skill",
    "export",
    "render",
    "fixed",
    "removed",
    "timeline",
    "handoff",
    "交付",
    "修复",
    "本次剪辑",
    "已经完成",
)
BAD_BGM_TERMS = ("hum", "sine", "tone", "beep", "placeholder", "test")
BAD_TRANSITION_TERMS = ("random", "template", "spin", "glitch", "strobe")


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def clean(value: Any) -> str:
    return " ".join(str(value or "").split()).strip()


def as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def viewer_fixture_rows(kind: str) -> list[dict[str, Any]]:
    if kind == "bad":
        return [
            {
                "rowIndex": 0,
                "role": "opening_title",
                "viewerCaption": "本次剪辑已完成 Tokyo QA 修复",
                "visualType": "black_slate",
                "orientation": "portrait",
                "hasScenicOrPlaceEvidence": False,
                "hasRouteBridge": False,
                "transitionStyle": "random_template_spin",
                "bgmIdentity": "procedural_sine_hum_placeholder",
                "bgmOnlyNoSourceVoice": False,
                "subtitleCueGapSeconds": 26.0,
                "holdSeconds": 0.2,
                "hasAudiencePurpose": False,
                "endingAftertaste": False,
                "notes": "internal report caption, portrait slate, source voice, hum BGM",
            },
            {
                "rowIndex": 1,
                "role": "chapter_bridge",
                "viewerCaption": "Removed vertical clip and exported SRT",
                "visualType": "hard_cut_landmark_jump",
                "orientation": "landscape",
                "hasScenicOrPlaceEvidence": False,
                "hasRouteBridge": False,
                "transitionStyle": "glitch_template",
                "bgmIdentity": "test tone",
                "bgmOnlyNoSourceVoice": True,
                "subtitleCueGapSeconds": 18.0,
                "holdSeconds": 0.3,
                "hasAudiencePurpose": False,
                "endingAftertaste": False,
                "notes": "tool-facing caption and no viewer orientation",
            },
        ]
    return [
        {
            "rowIndex": 0,
            "role": "opening_title",
            "viewerCaption": "The city wakes before the first train.",
            "visualType": "aerial_city_title",
            "orientation": "landscape",
            "hasScenicOrPlaceEvidence": True,
            "hasRouteBridge": True,
            "transitionStyle": "soft_downbeat_dissolve",
            "bgmIdentity": "licensed_warm_travel_bed",
            "bgmOnlyNoSourceVoice": True,
            "subtitleCueGapSeconds": 4.0,
            "holdSeconds": 2.0,
            "hasAudiencePurpose": True,
            "endingAftertaste": False,
            "notes": "clean opening title with BGM-only scenic hook",
        },
        {
            "rowIndex": 1,
            "role": "chapter_bridge",
            "viewerCaption": "By afternoon, the route turns toward the station.",
            "visualType": "station_bridge",
            "orientation": "landscape",
            "hasScenicOrPlaceEvidence": True,
            "hasRouteBridge": True,
            "transitionStyle": "match_cut_on_bgm_hit",
            "bgmIdentity": "licensed_warm_travel_bed",
            "bgmOnlyNoSourceVoice": True,
            "subtitleCueGapSeconds": 5.5,
            "holdSeconds": 1.4,
            "hasAudiencePurpose": True,
            "endingAftertaste": False,
            "notes": "transport bridge explains the chapter move",
        },
        {
            "rowIndex": 2,
            "role": "lived_in_texture",
            "viewerCaption": "Small details make the day feel local.",
            "visualType": "street_food_detail",
            "orientation": "landscape",
            "hasScenicOrPlaceEvidence": True,
            "hasRouteBridge": True,
            "transitionStyle": "straight_cut_with_visual_match",
            "bgmIdentity": "licensed_warm_travel_bed",
            "bgmOnlyNoSourceVoice": True,
            "subtitleCueGapSeconds": 6.0,
            "holdSeconds": 1.0,
            "hasAudiencePurpose": True,
            "endingAftertaste": False,
            "notes": "viewer-facing caption and texture beat",
        },
        {
            "rowIndex": 3,
            "role": "ending_aftertaste",
            "viewerCaption": "The last light stays on the water a little longer.",
            "visualType": "sunset_wide_ending",
            "orientation": "landscape",
            "hasScenicOrPlaceEvidence": True,
            "hasRouteBridge": True,
            "transitionStyle": "slow_phrase_tail",
            "bgmIdentity": "licensed_soft_ending_bed",
            "bgmOnlyNoSourceVoice": True,
            "subtitleCueGapSeconds": 7.0,
            "holdSeconds": 2.6,
            "hasAudiencePurpose": True,
            "endingAftertaste": True,
            "notes": "quiet ending, no workflow text",
        },
    ]


def row_issues(row: dict[str, Any], args: argparse.Namespace) -> list[str]:
    issues: list[str] = []
    text = f"{clean(row.get('viewerCaption'))} {clean(row.get('notes'))}".lower()
    bgm = clean(row.get("bgmIdentity")).lower()
    transition = clean(row.get("transitionStyle")).lower()
    visual_type = clean(row.get("visualType")).lower()
    role = clean(row.get("role")).lower()

    if not clean(row.get("viewerCaption")):
        issues.append("missing_viewer_caption")
    if any(term in text for term in INTERNAL_TERMS):
        issues.append("internal_workflow_text_visible_to_viewer")
    if "black" in visual_type or "slate" in visual_type:
        issues.append("black_or_slate_opening_or_bridge")
    if clean(row.get("orientation")).lower() != "landscape":
        issues.append("portrait_or_non_landscape_visual_regression")
    if not row.get("hasScenicOrPlaceEvidence"):
        issues.append("missing_scenic_or_place_evidence")
    if not row.get("hasRouteBridge"):
        issues.append("missing_route_or_scene_bridge")
    if any(term in transition for term in BAD_TRANSITION_TERMS):
        issues.append("random_or_template_transition_language")
    if any(term in bgm for term in BAD_BGM_TERMS):
        issues.append("hum_tone_or_placeholder_bgm")
    if not row.get("bgmOnlyNoSourceVoice"):
        issues.append("source_voice_leaks_into_bgm_only_section")
    if as_float(row.get("subtitleCueGapSeconds")) > args.max_subtitle_gap_seconds:
        issues.append("subtitle_gap_too_sparse_for_viewer_context")
    if as_float(row.get("holdSeconds")) < args.min_hold_seconds:
        issues.append("visual_hold_too_short_for_viewer_orientation")
    if not row.get("hasAudiencePurpose"):
        issues.append("missing_viewer_readable_story_purpose")
    if role == "ending_aftertaste" and not row.get("endingAftertaste"):
        issues.append("ending_missing_aftertaste")
    return issues


def audit_rows(rows: list[dict[str, Any]], args: argparse.Namespace) -> dict[str, Any]:
    audited: list[dict[str, Any]] = []
    for row in rows:
        issues = row_issues(row, args)
        audited.append({**row, "status": "passed" if not issues else "blocked", "issues": issues})
    blockers = [f"row {row.get('rowIndex')}: {issue}" for row in audited for issue in row["issues"]]
    return {
        "status": "blocked" if blockers else "passed",
        "rows": audited,
        "blockers": blockers,
        "summary": {
            "rowCount": len(rows),
            "passedRowCount": sum(1 for row in audited if row["status"] == "passed"),
            "blockedRowCount": sum(1 for row in audited if row["status"] == "blocked"),
            "viewerFacingCaptionsPassed": all(
                clean(row.get("viewerCaption"))
                and not any(term in f"{clean(row.get('viewerCaption'))} {clean(row.get('notes'))}".lower() for term in INTERNAL_TERMS)
                for row in rows
            ),
            "noInternalWorkflowText": not any(
                any(term in f"{clean(row.get('viewerCaption'))} {clean(row.get('notes'))}".lower() for term in INTERNAL_TERMS)
                for row in rows
            ),
            "noBlackSlateOpeningOrEnding": not any(
                ("black" in clean(row.get("visualType")).lower() or "slate" in clean(row.get("visualType")).lower())
                for row in rows
            ),
            "noPortraitRegression": all(clean(row.get("orientation")).lower() == "landscape" for row in rows),
            "bgmOnlyNoSourceVoicePassed": all(row.get("bgmOnlyNoSourceVoice") for row in rows),
            "noHumPlaceholderBgmPassed": not any(
                any(term in clean(row.get("bgmIdentity")).lower() for term in BAD_BGM_TERMS) for row in rows
            ),
            "bridgeContinuityPassed": all(row.get("hasRouteBridge") and row.get("hasScenicOrPlaceEvidence") for row in rows),
            "subtitleDensityCuePassed": all(
                as_float(row.get("subtitleCueGapSeconds")) <= args.max_subtitle_gap_seconds for row in rows
            ),
            "transitionMotivationPassed": not any(
                any(term in clean(row.get("transitionStyle")).lower() for term in BAD_TRANSITION_TERMS) for row in rows
            ),
            "viewerPurposePassed": all(row.get("hasAudiencePurpose") for row in rows),
            "endingAftertastePassed": any(row.get("endingAftertaste") for row in rows if clean(row.get("role")).lower() == "ending_aftertaste"),
        },
    }


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    good_report = audit_rows(viewer_fixture_rows("good"), args)
    bad_report = audit_rows(viewer_fixture_rows("bad"), args)
    bad_trap_blocked = bad_report["status"] == "blocked" and len(bad_report["blockers"]) >= args.min_bad_trap_blockers

    blockers: list[str] = []
    warnings: list[str] = []
    if good_report["status"] != "passed":
        blockers.extend(f"good_fixture: {item}" for item in good_report["blockers"])
    if not bad_trap_blocked:
        blockers.append("bad_viewer_friction_trap: AI-looking viewer-friction fixture did not block strongly enough")

    status = "blocked" if blockers else ("passed_with_warnings" if warnings else "passed")
    good_summary = good_report["summary"]
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "goodViewerFrictionRowsPassed": good_report["status"] == "passed",
            "badViewerFrictionTrapBlocked": bad_trap_blocked,
            "badViewerFrictionTrapBlockerCount": len(bad_report["blockers"]),
            "viewerFacingCaptionsPassed": good_summary["viewerFacingCaptionsPassed"],
            "noInternalWorkflowText": good_summary["noInternalWorkflowText"],
            "noBlackSlateOpeningOrEnding": good_summary["noBlackSlateOpeningOrEnding"],
            "noPortraitRegression": good_summary["noPortraitRegression"],
            "bgmOnlyNoSourceVoicePassed": good_summary["bgmOnlyNoSourceVoicePassed"],
            "noHumPlaceholderBgmPassed": good_summary["noHumPlaceholderBgmPassed"],
            "bridgeContinuityPassed": good_summary["bridgeContinuityPassed"],
            "subtitleDensityCuePassed": good_summary["subtitleDensityCuePassed"],
            "transitionMotivationPassed": good_summary["transitionMotivationPassed"],
            "viewerPurposePassed": good_summary["viewerPurposePassed"],
            "endingAftertastePassed": good_summary["endingAftertastePassed"],
            "requiresRealRenderWatchdownForFinalViewerFriction": True,
            "claimsFinalViewerFriction": False,
            "blockers": len(blockers),
            "warnings": len(warnings),
        },
        "blockers": blockers,
        "warnings": warnings,
        "goodFixture": good_report,
        "badTrapFixture": bad_report,
        "outputs": {
            "outputDir": str(output_dir),
            "reportJson": str(output_dir / "no_material_viewer_friction_smoke_report.json"),
            "reportMd": str(output_dir / "no_material_viewer_friction_smoke_report.md"),
        },
        "safety": {
            "writesResolve": False,
            "queuesRender": False,
            "startsRender": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
        },
    }
    write_json(output_dir / "no_material_viewer_friction_smoke_report.json", report)
    write_markdown(output_dir / "no_material_viewer_friction_smoke_report.md", report)
    return report


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# No-Material Viewer Friction Smoke",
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
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a no-material viewer-friction smoke.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--max-subtitle-gap-seconds", type=float, default=8.0)
    parser.add_argument("--min-hold-seconds", type=float, default=0.8)
    parser.add_argument("--min-bad-trap-blockers", type=int, default=14)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Run a no-material transition smoothness contract smoke."""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any


IMPORTANT_BOUNDARIES = {"chapter_boundary", "title_boundary", "ending_transition", "timeline_gap"}
MOTION_STYLES = {"whip_pan", "rotation_match_cut", "rotation", "speed_ramp", "push_slide", "speed_ramp_bridge"}
FORBIDDEN_TERMS = ("random", "template", "flash", "glitch", "strobe", "spin", "shake")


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


def as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def transition_fixture_rows(kind: str) -> list[dict[str, Any]]:
    if kind == "bad":
        return [
            {
                "rowIndex": 0,
                "boundaryCategory": "chapter_boundary",
                "style": "random_template_rotation_spin",
                "important": True,
                "hasPhysicalBridge": False,
                "hasVisualMatch": False,
                "sourceMotionEvidence": False,
                "bgmHitAligned": False,
                "titleSafe": False,
                "landingHoldSeconds": 0.1,
                "bgmOnlyNoSourceVoice": False,
                "intensity": 5,
                "outgoingAnchor": "previous clip just ends",
                "bridgeAnchor": "",
                "landingAnchor": "",
                "notes": "random template spin with source voice leak",
            },
            {
                "rowIndex": 1,
                "boundaryCategory": "title_boundary",
                "style": "whip_pan",
                "important": True,
                "hasPhysicalBridge": False,
                "hasVisualMatch": False,
                "sourceMotionEvidence": True,
                "bgmHitAligned": True,
                "titleSafe": False,
                "landingHoldSeconds": 0.2,
                "bgmOnlyNoSourceVoice": True,
                "intensity": 4,
                "outgoingAnchor": "motion leaves",
                "bridgeAnchor": "",
                "landingAnchor": "",
                "notes": "back to back flashy motion effect",
            },
        ]
    return [
        {
            "rowIndex": 0,
            "boundaryCategory": "same_scene",
            "style": "straight_cut",
            "important": False,
            "hasPhysicalBridge": False,
            "hasVisualMatch": True,
            "sourceMotionEvidence": False,
            "bgmHitAligned": True,
            "titleSafe": True,
            "landingHoldSeconds": 1.0,
            "bgmOnlyNoSourceVoice": True,
            "intensity": 0,
            "outgoingAnchor": "street sign pan finishes",
            "bridgeAnchor": "matched street direction",
            "landingAnchor": "same street landing",
            "notes": "simple motivated cut",
        },
        {
            "rowIndex": 1,
            "boundaryCategory": "chapter_boundary",
            "style": "bridge_insert",
            "important": True,
            "hasPhysicalBridge": True,
            "hasVisualMatch": False,
            "sourceMotionEvidence": True,
            "bgmHitAligned": True,
            "titleSafe": True,
            "landingHoldSeconds": 1.4,
            "bgmOnlyNoSourceVoice": True,
            "intensity": 1,
            "outgoingAnchor": "hotel window aftertaste",
            "bridgeAnchor": "train station route bridge",
            "landingAnchor": "new city street sign",
            "notes": "physical route bridge before new chapter",
        },
        {
            "rowIndex": 2,
            "boundaryCategory": "chapter_boundary",
            "style": "push_slide",
            "important": True,
            "hasPhysicalBridge": True,
            "hasVisualMatch": True,
            "sourceMotionEvidence": True,
            "bgmHitAligned": True,
            "titleSafe": True,
            "landingHoldSeconds": 1.2,
            "bgmOnlyNoSourceVoice": True,
            "intensity": 2,
            "outgoingAnchor": "left-to-right road motion",
            "bridgeAnchor": "direction-matched airport approach",
            "landingAnchor": "title-safe skyline hold",
            "notes": "rare restrained Jianying horizontal split accent on BGM hit",
        },
        {
            "rowIndex": 3,
            "boundaryCategory": "ending_transition",
            "style": "mood_dissolve_breath",
            "important": True,
            "hasPhysicalBridge": True,
            "hasVisualMatch": True,
            "sourceMotionEvidence": False,
            "bgmHitAligned": True,
            "titleSafe": True,
            "landingHoldSeconds": 2.0,
            "bgmOnlyNoSourceVoice": True,
            "intensity": 1,
            "outgoingAnchor": "last walking shot slows",
            "bridgeAnchor": "sunset harbor aftertaste",
            "landingAnchor": "quiet ending skyline",
            "notes": "soft ending dissolve with scenic breathing room",
        },
    ]


def is_motion_style(row: dict[str, Any]) -> bool:
    text = clean(row.get("style")).lower()
    return any(style in text for style in MOTION_STYLES)


def row_issues(row: dict[str, Any], previous_motion: bool, next_motion: bool, args: argparse.Namespace) -> list[str]:
    issues: list[str] = []
    category = clean(row.get("boundaryCategory")).lower()
    style_text = clean(row.get("style")).lower() + " " + clean(row.get("notes")).lower()
    important = bool(row.get("important") or category in IMPORTANT_BOUNDARIES)
    motion = is_motion_style(row)
    if important and not (row.get("hasPhysicalBridge") or row.get("hasVisualMatch")):
        issues.append("important_boundary_missing_bridge_or_visual_match")
    if any(term in style_text for term in FORBIDDEN_TERMS):
        issues.append("forbidden_template_or_random_effect_language")
    if important and clean(row.get("style")).lower() == "straight_cut":
        issues.append("important_boundary_is_plain_hard_cut")
    if motion:
        if not row.get("sourceMotionEvidence"):
            issues.append("motion_effect_without_source_motion_evidence")
        if not row.get("bgmHitAligned"):
            issues.append("motion_effect_not_bgm_hit_aligned")
        if not row.get("titleSafe"):
            issues.append("motion_effect_not_title_safe")
        if not row.get("bgmOnlyNoSourceVoice"):
            issues.append("motion_effect_not_bgm_only")
        if as_float(row.get("landingHoldSeconds")) < args.min_landing_hold_seconds:
            issues.append("motion_effect_landing_hold_too_short")
        if as_int(row.get("intensity")) > args.max_motion_intensity:
            issues.append("motion_effect_intensity_too_high")
        if previous_motion or next_motion:
            issues.append("back_to_back_motion_effects_without_breath")
    if important or motion:
        if not clean(row.get("outgoingAnchor")):
            issues.append("missing_outgoing_action_anchor")
        if not clean(row.get("bridgeAnchor")):
            issues.append("missing_bridge_or_motion_anchor")
        if not clean(row.get("landingAnchor")):
            issues.append("missing_landing_action_anchor")
    return issues


def audit_rows(rows: list[dict[str, Any]], args: argparse.Namespace) -> dict[str, Any]:
    motion_flags = [is_motion_style(row) for row in rows]
    audited: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        issues = row_issues(
            row,
            previous_motion=bool(index > 0 and motion_flags[index - 1]),
            next_motion=bool(index + 1 < len(motion_flags) and motion_flags[index + 1]),
            args=args,
        )
        audited.append(
            {
                **row,
                "status": "passed" if not issues else "blocked",
                "motionStyle": motion_flags[index],
                "issues": issues,
            }
        )
    blockers = [f"row {row.get('rowIndex')}: {issue}" for row in audited for issue in row["issues"]]
    motion_count = sum(1 for flag in motion_flags if flag)
    important_count = sum(1 for row in rows if row.get("important") or clean(row.get("boundaryCategory")).lower() in IMPORTANT_BOUNDARIES)
    return {
        "status": "blocked" if blockers else "passed",
        "rows": audited,
        "blockers": blockers,
        "summary": {
            "rowCount": len(rows),
            "passedRowCount": sum(1 for row in audited if row["status"] == "passed"),
            "blockedRowCount": sum(1 for row in audited if row["status"] == "blocked"),
            "importantTransitionCount": important_count,
            "motionEffectCount": motion_count,
            "motionEffectRatio": round(motion_count / len(rows), 3) if rows else 0.0,
            "importantTransitionsHaveBridgeOrMatch": all(
                bool(row.get("hasPhysicalBridge") or row.get("hasVisualMatch"))
                for row in rows
                if row.get("important") or clean(row.get("boundaryCategory")).lower() in IMPORTANT_BOUNDARIES
            ),
            "motionAccentRarityPassed": (motion_count / len(rows) if rows else 0.0) <= args.max_motion_effect_ratio,
            "motionAccentBgmHitPassed": all(row.get("bgmHitAligned") for row in rows if is_motion_style(row)),
            "motionAccentTitleSafePassed": all(row.get("titleSafe") for row in rows if is_motion_style(row)),
            "motionAccentLandingHoldPassed": all(
                as_float(row.get("landingHoldSeconds")) >= args.min_landing_hold_seconds for row in rows if is_motion_style(row)
            ),
            "noBackToBackMotionEffects": not any(motion_flags[index] and motion_flags[index + 1] for index in range(max(0, len(motion_flags) - 1))),
            "noTemplateEffectLanguage": not any(
                any(term in (clean(row.get("style")).lower() + " " + clean(row.get("notes")).lower()) for term in FORBIDDEN_TERMS)
                for row in rows
            ),
        },
    }


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    good_rows = transition_fixture_rows("good")
    bad_rows = transition_fixture_rows("bad")
    good_report = audit_rows(good_rows, args)
    bad_report = audit_rows(bad_rows, args)
    bad_trap_blocked = bad_report["status"] == "blocked" and len(bad_report["blockers"]) >= args.min_bad_trap_blockers
    blockers: list[str] = []
    warnings: list[str] = []
    if good_report["status"] != "passed":
        blockers.extend(f"good_fixture: {item}" for item in good_report["blockers"])
    if not bad_trap_blocked:
        blockers.append("bad_transition_trap: random/flashy transition fixture did not block strongly enough")
    if good_report["summary"]["motionEffectRatio"] > args.max_motion_effect_ratio:
        blockers.append("good_fixture: motion effect ratio exceeds restraint threshold")

    status = "blocked" if blockers else ("passed_with_warnings" if warnings else "passed")
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "goodTransitionRowsPassed": good_report["status"] == "passed",
            "badTransitionTrapBlocked": bad_trap_blocked,
            "badTransitionTrapBlockerCount": len(bad_report["blockers"]),
            "smoothImportantTransitionsHaveBridgeOrMatch": good_report["summary"]["importantTransitionsHaveBridgeOrMatch"],
            "motionAccentRarityPassed": good_report["summary"]["motionAccentRarityPassed"],
            "motionAccentBgmHitPassed": good_report["summary"]["motionAccentBgmHitPassed"],
            "motionAccentTitleSafePassed": good_report["summary"]["motionAccentTitleSafePassed"],
            "motionAccentLandingHoldPassed": good_report["summary"]["motionAccentLandingHoldPassed"],
            "noBackToBackMotionEffects": good_report["summary"]["noBackToBackMotionEffects"],
            "noTemplateEffectLanguage": good_report["summary"]["noTemplateEffectLanguage"],
            "requiresRealFootageForFinalSmoothness": True,
            "claimsFinalTransitionSmoothness": False,
            "goodMotionEffectRatio": good_report["summary"]["motionEffectRatio"],
            "maxMotionEffectRatio": args.max_motion_effect_ratio,
            "blockers": len(blockers),
            "warnings": len(warnings),
        },
        "blockers": blockers,
        "warnings": warnings,
        "goodFixture": good_report,
        "badTrapFixture": bad_report,
        "outputs": {
            "outputDir": str(output_dir),
            "reportJson": str(output_dir / "no_material_transition_smoothness_smoke_report.json"),
            "reportMd": str(output_dir / "no_material_transition_smoothness_smoke_report.md"),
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
    write_json(output_dir / "no_material_transition_smoothness_smoke_report.json", report)
    write_markdown(output_dir / "no_material_transition_smoothness_smoke_report.md", report)
    return report


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# No-Material Transition Smoothness Smoke",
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
    parser = argparse.ArgumentParser(description="Run a no-material transition smoothness smoke.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--max-motion-effect-ratio", type=float, default=0.35)
    parser.add_argument("--max-motion-intensity", type=int, default=2)
    parser.add_argument("--min-landing-hold-seconds", type=float, default=0.8)
    parser.add_argument("--min-bad-trap-blockers", type=int, default=6)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

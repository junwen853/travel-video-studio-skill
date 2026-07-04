#!/usr/bin/env python3
"""Run a no-material music pacing contract smoke."""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any


IMPORTANT_ROLES = {"opening", "chapter_bridge", "motion_transition", "ending"}
FORBIDDEN_BGM_TERMS = ("hum", "sine", "beep", "tone", "placeholder", "test", "random")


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


def music_fixture_rows(kind: str) -> list[dict[str, Any]]:
    if kind == "bad":
        return [
            {
                "rowIndex": 0,
                "role": "opening",
                "cueName": "procedural_sine_hum_placeholder",
                "sourceKind": "generated_placeholder",
                "hasBgmFileOrSearchBrief": False,
                "beatGridEvidence": False,
                "phraseBoundary": False,
                "cutOnBgmHit": False,
                "scenicBridge": True,
                "musicBreathSeconds": 0.1,
                "bgmOnlyNoSourceVoice": False,
                "cutsEveryBeat": True,
                "cutDensityPerMinute": 64,
                "moodMatchesScene": False,
                "chapterLandingHoldSeconds": 0.2,
                "notes": "random hum tone under voice; no phrase plan",
            },
            {
                "rowIndex": 1,
                "role": "motion_transition",
                "cueName": "template beat spam",
                "sourceKind": "unknown",
                "hasBgmFileOrSearchBrief": False,
                "beatGridEvidence": True,
                "phraseBoundary": False,
                "cutOnBgmHit": False,
                "scenicBridge": False,
                "musicBreathSeconds": 0.0,
                "bgmOnlyNoSourceVoice": True,
                "cutsEveryBeat": True,
                "cutDensityPerMinute": 72,
                "moodMatchesScene": False,
                "chapterLandingHoldSeconds": 0.1,
                "notes": "effect is driven by template timing instead of footage or music phrase",
            },
        ]
    return [
        {
            "rowIndex": 0,
            "role": "opening",
            "cueName": "warm_city_establishing_bed",
            "sourceKind": "licensed_or_user_supplied",
            "hasBgmFileOrSearchBrief": True,
            "beatGridEvidence": True,
            "phraseBoundary": True,
            "cutOnBgmHit": True,
            "scenicBridge": True,
            "musicBreathSeconds": 2.2,
            "bgmOnlyNoSourceVoice": True,
            "cutsEveryBeat": False,
            "cutDensityPerMinute": 12,
            "moodMatchesScene": True,
            "chapterLandingHoldSeconds": 2.0,
            "notes": "title arrives on first downbeat with skyline breathing room",
        },
        {
            "rowIndex": 1,
            "role": "chapter_bridge",
            "cueName": "train_day_change_phrase",
            "sourceKind": "licensed_or_user_supplied",
            "hasBgmFileOrSearchBrief": True,
            "beatGridEvidence": True,
            "phraseBoundary": True,
            "cutOnBgmHit": True,
            "scenicBridge": True,
            "musicBreathSeconds": 1.5,
            "bgmOnlyNoSourceVoice": True,
            "cutsEveryBeat": False,
            "cutDensityPerMinute": 18,
            "moodMatchesScene": True,
            "chapterLandingHoldSeconds": 1.4,
            "notes": "day-to-day bridge lands on a phrase turn before the next city sign",
        },
        {
            "rowIndex": 2,
            "role": "motion_transition",
            "cueName": "restrained_rotation_accent",
            "sourceKind": "licensed_or_user_supplied",
            "hasBgmFileOrSearchBrief": True,
            "beatGridEvidence": True,
            "phraseBoundary": False,
            "cutOnBgmHit": True,
            "scenicBridge": False,
            "musicBreathSeconds": 0.9,
            "bgmOnlyNoSourceVoice": True,
            "cutsEveryBeat": False,
            "cutDensityPerMinute": 26,
            "moodMatchesScene": True,
            "chapterLandingHoldSeconds": 1.0,
            "notes": "rare motion accent tied to the snare hit, then holds the landing",
        },
        {
            "rowIndex": 3,
            "role": "ending",
            "cueName": "soft_aftertaste_tail",
            "sourceKind": "licensed_or_user_supplied",
            "hasBgmFileOrSearchBrief": True,
            "beatGridEvidence": True,
            "phraseBoundary": True,
            "cutOnBgmHit": True,
            "scenicBridge": True,
            "musicBreathSeconds": 2.8,
            "bgmOnlyNoSourceVoice": True,
            "cutsEveryBeat": False,
            "cutDensityPerMinute": 10,
            "moodMatchesScene": True,
            "chapterLandingHoldSeconds": 2.4,
            "notes": "final scenic shot resolves after the last phrase instead of hard stopping",
        },
    ]


def row_issues(row: dict[str, Any], args: argparse.Namespace) -> list[str]:
    issues: list[str] = []
    role = clean(row.get("role")).lower()
    important = role in IMPORTANT_ROLES
    text = (clean(row.get("cueName")) + " " + clean(row.get("notes")) + " " + clean(row.get("sourceKind"))).lower()

    if not row.get("hasBgmFileOrSearchBrief"):
        issues.append("missing_bgm_file_or_search_brief")
    if any(term in text for term in FORBIDDEN_BGM_TERMS):
        issues.append("forbidden_placeholder_or_random_bgm_identity")
    if not row.get("bgmOnlyNoSourceVoice"):
        issues.append("source_voice_leaks_under_bgm_only_section")
    if not row.get("beatGridEvidence"):
        issues.append("missing_beat_grid_or_waveform_evidence")
    if important and not (row.get("phraseBoundary") or row.get("cutOnBgmHit")):
        issues.append("important_cut_not_landed_on_phrase_or_bgm_hit")
    if role in {"opening", "chapter_bridge", "ending"} and as_float(row.get("musicBreathSeconds")) < args.min_music_breath_seconds:
        issues.append("scenic_or_chapter_music_breath_too_short")
    if role in {"opening", "chapter_bridge", "ending"} and as_float(row.get("chapterLandingHoldSeconds")) < args.min_landing_hold_seconds:
        issues.append("chapter_or_ending_landing_hold_too_short")
    if row.get("cutsEveryBeat"):
        issues.append("cuts_every_beat_instead_of_phrase_pacing")
    if as_float(row.get("cutDensityPerMinute")) > args.max_cut_density_per_minute:
        issues.append("cut_density_too_high_for_travel_pacing")
    if not row.get("moodMatchesScene"):
        issues.append("bgm_mood_does_not_match_scene_role")
    return issues


def audit_rows(rows: list[dict[str, Any]], args: argparse.Namespace) -> dict[str, Any]:
    audited: list[dict[str, Any]] = []
    for row in rows:
        issues = row_issues(row, args)
        audited.append({**row, "status": "passed" if not issues else "blocked", "issues": issues})
    blockers = [f"row {row.get('rowIndex')}: {issue}" for row in audited for issue in row["issues"]]
    important_rows = [row for row in rows if clean(row.get("role")).lower() in IMPORTANT_ROLES]
    return {
        "status": "blocked" if blockers else "passed",
        "rows": audited,
        "blockers": blockers,
        "summary": {
            "rowCount": len(rows),
            "passedRowCount": sum(1 for row in audited if row["status"] == "passed"),
            "blockedRowCount": sum(1 for row in audited if row["status"] == "blocked"),
            "importantCueCount": len(important_rows),
            "allRowsHaveBgmFileOrSearchBrief": all(row.get("hasBgmFileOrSearchBrief") for row in rows),
            "allRowsHaveBeatGridEvidence": all(row.get("beatGridEvidence") for row in rows),
            "importantCutsLandOnBgmHitOrPhrase": all(
                bool(row.get("phraseBoundary") or row.get("cutOnBgmHit")) for row in important_rows
            ),
            "scenicBridgesHaveMusicBreath": all(
                as_float(row.get("musicBreathSeconds")) >= args.min_music_breath_seconds
                for row in rows
                if clean(row.get("role")).lower() in {"opening", "chapter_bridge", "ending"}
            ),
            "sourceVoiceMutedForBgmOnly": all(row.get("bgmOnlyNoSourceVoice") for row in rows),
            "noHumOrPlaceholderBgm": not any(
                any(
                    term
                    in (
                        clean(row.get("cueName"))
                        + " "
                        + clean(row.get("notes"))
                        + " "
                        + clean(row.get("sourceKind"))
                    ).lower()
                    for term in FORBIDDEN_BGM_TERMS
                )
                for row in rows
            ),
            "rhythmVarietyPassed": not any(row.get("cutsEveryBeat") for row in rows),
            "cutDensityPassed": all(as_float(row.get("cutDensityPerMinute")) <= args.max_cut_density_per_minute for row in rows),
            "moodMatchPassed": all(row.get("moodMatchesScene") for row in rows),
        },
    }


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    good_report = audit_rows(music_fixture_rows("good"), args)
    bad_report = audit_rows(music_fixture_rows("bad"), args)
    bad_trap_blocked = bad_report["status"] == "blocked" and len(bad_report["blockers"]) >= args.min_bad_trap_blockers

    blockers: list[str] = []
    warnings: list[str] = []
    if good_report["status"] != "passed":
        blockers.extend(f"good_fixture: {item}" for item in good_report["blockers"])
    if not bad_trap_blocked:
        blockers.append("bad_music_pacing_trap: placeholder BGM / beat-spam fixture did not block strongly enough")

    status = "blocked" if blockers else ("passed_with_warnings" if warnings else "passed")
    good_summary = good_report["summary"]
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "goodMusicPacingRowsPassed": good_report["status"] == "passed",
            "badMusicPacingTrapBlocked": bad_trap_blocked,
            "badMusicPacingTrapBlockerCount": len(bad_report["blockers"]),
            "allRowsHaveBgmFileOrSearchBrief": good_summary["allRowsHaveBgmFileOrSearchBrief"],
            "allRowsHaveBeatGridEvidence": good_summary["allRowsHaveBeatGridEvidence"],
            "importantCutsLandOnBgmHitOrPhrase": good_summary["importantCutsLandOnBgmHitOrPhrase"],
            "scenicBridgesHaveMusicBreath": good_summary["scenicBridgesHaveMusicBreath"],
            "sourceVoiceMutedForBgmOnly": good_summary["sourceVoiceMutedForBgmOnly"],
            "noHumOrPlaceholderBgm": good_summary["noHumOrPlaceholderBgm"],
            "rhythmVarietyPassed": good_summary["rhythmVarietyPassed"],
            "cutDensityPassed": good_summary["cutDensityPassed"],
            "moodMatchPassed": good_summary["moodMatchPassed"],
            "requiresRealBgmForFinalMusicPacing": True,
            "claimsFinalMusicPacing": False,
            "maxCutDensityPerMinute": args.max_cut_density_per_minute,
            "minMusicBreathSeconds": args.min_music_breath_seconds,
            "blockers": len(blockers),
            "warnings": len(warnings),
        },
        "blockers": blockers,
        "warnings": warnings,
        "goodFixture": good_report,
        "badTrapFixture": bad_report,
        "outputs": {
            "outputDir": str(output_dir),
            "reportJson": str(output_dir / "no_material_music_pacing_smoke_report.json"),
            "reportMd": str(output_dir / "no_material_music_pacing_smoke_report.md"),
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
    write_json(output_dir / "no_material_music_pacing_smoke_report.json", report)
    write_markdown(output_dir / "no_material_music_pacing_smoke_report.md", report)
    return report


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# No-Material Music Pacing Smoke",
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
    parser = argparse.ArgumentParser(description="Run a no-material music pacing smoke.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--min-music-breath-seconds", type=float, default=1.2)
    parser.add_argument("--min-landing-hold-seconds", type=float, default=0.8)
    parser.add_argument("--max-cut-density-per-minute", type=float, default=36.0)
    parser.add_argument("--min-bad-trap-blockers", type=int, default=8)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

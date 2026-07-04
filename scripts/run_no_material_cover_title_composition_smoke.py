#!/usr/bin/env python3
"""Run a no-material cover/title composition contract smoke."""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any


FORBIDDEN_LABEL_TERMS = ("route", "date", "day ", "internal", "draft", "v14", "todo", "debug")
SCENIC_BACKGROUND_TYPES = {"aerial_city", "landmark_wide", "coast_wide", "street_establishing"}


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


def title_fixture_rows(kind: str) -> list[dict[str, Any]]:
    if kind == "bad":
        return [
            {
                "rowIndex": 0,
                "destinationTitle": "TOKYO TOKYO",
                "subtitleTitle": "DAY 1 route draft",
                "backgroundType": "random_portrait_clip",
                "landmarkOrPlaceEvidence": False,
                "isLandscapeSafe": False,
                "mainTitleLayerCount": 2,
                "ghostedDuplicateTitle": True,
                "routeDateInternalOverlay": True,
                "subtitleOverlapsTitleZone": True,
                "titleContrastRatio": 1.4,
                "titleHasStrokeOrShadow": False,
                "bilingualHierarchyClear": False,
                "romanizedSubtitlePresent": False,
                "openingBgmOnlyNoSourceVoice": False,
                "holdSeconds": 0.3,
                "notes": "duplicated title, route label, portrait source, subtitle overlap, camera voice",
            },
            {
                "rowIndex": 1,
                "destinationTitle": "",
                "subtitleTitle": "OSAKA / KYOTO / MAP / DEBUG",
                "backgroundType": "black_slate",
                "landmarkOrPlaceEvidence": False,
                "isLandscapeSafe": True,
                "mainTitleLayerCount": 0,
                "ghostedDuplicateTitle": False,
                "routeDateInternalOverlay": True,
                "subtitleOverlapsTitleZone": False,
                "titleContrastRatio": 1.0,
                "titleHasStrokeOrShadow": False,
                "bilingualHierarchyClear": False,
                "romanizedSubtitlePresent": False,
                "openingBgmOnlyNoSourceVoice": True,
                "holdSeconds": 0.2,
                "notes": "missing destination title and no scenic establishing proof",
            },
        ]
    return [
        {
            "rowIndex": 0,
            "destinationTitle": "TOKYO",
            "subtitleTitle": "Tokyo",
            "backgroundType": "aerial_city",
            "landmarkOrPlaceEvidence": True,
            "isLandscapeSafe": True,
            "mainTitleLayerCount": 1,
            "ghostedDuplicateTitle": False,
            "routeDateInternalOverlay": False,
            "subtitleOverlapsTitleZone": False,
            "titleContrastRatio": 4.8,
            "titleHasStrokeOrShadow": True,
            "bilingualHierarchyClear": True,
            "romanizedSubtitlePresent": True,
            "openingBgmOnlyNoSourceVoice": True,
            "holdSeconds": 2.2,
            "notes": "single clean city title over title-safe skyline hold",
        },
        {
            "rowIndex": 1,
            "destinationTitle": "OSAKA",
            "subtitleTitle": "Osaka",
            "backgroundType": "landmark_wide",
            "landmarkOrPlaceEvidence": True,
            "isLandscapeSafe": True,
            "mainTitleLayerCount": 1,
            "ghostedDuplicateTitle": False,
            "routeDateInternalOverlay": False,
            "subtitleOverlapsTitleZone": False,
            "titleContrastRatio": 5.2,
            "titleHasStrokeOrShadow": True,
            "bilingualHierarchyClear": True,
            "romanizedSubtitlePresent": True,
            "openingBgmOnlyNoSourceVoice": True,
            "holdSeconds": 1.8,
            "notes": "large primary destination with smaller romanized support",
        },
        {
            "rowIndex": 2,
            "destinationTitle": "MALTA",
            "subtitleTitle": "Mediterranean Coast",
            "backgroundType": "coast_wide",
            "landmarkOrPlaceEvidence": True,
            "isLandscapeSafe": True,
            "mainTitleLayerCount": 1,
            "ghostedDuplicateTitle": False,
            "routeDateInternalOverlay": False,
            "subtitleOverlapsTitleZone": False,
            "titleContrastRatio": 4.6,
            "titleHasStrokeOrShadow": True,
            "bilingualHierarchyClear": True,
            "romanizedSubtitlePresent": True,
            "openingBgmOnlyNoSourceVoice": True,
            "holdSeconds": 2.5,
            "notes": "reference-style scenic cover with clean subtitle hierarchy",
        },
    ]


def row_issues(row: dict[str, Any], args: argparse.Namespace) -> list[str]:
    issues: list[str] = []
    title = clean(row.get("destinationTitle"))
    subtitle = clean(row.get("subtitleTitle"))
    text = f"{title} {subtitle} {clean(row.get('notes'))}".lower()
    background = clean(row.get("backgroundType")).lower()

    if not title:
        issues.append("missing_destination_title")
    title_words = title.lower().split()
    if len(title_words) >= 2 and len(set(title_words)) < len(title_words):
        issues.append("duplicated_destination_title_text")
    if as_int(row.get("mainTitleLayerCount")) != 1:
        issues.append("main_title_layer_count_not_one")
    if row.get("ghostedDuplicateTitle"):
        issues.append("ghosted_or_stacked_duplicate_title")
    if row.get("routeDateInternalOverlay") or any(term in text for term in FORBIDDEN_LABEL_TERMS):
        issues.append("route_date_or_internal_label_visible")
    if row.get("subtitleOverlapsTitleZone"):
        issues.append("subtitle_overlaps_title_zone")
    if not row.get("isLandscapeSafe"):
        issues.append("opening_cover_not_landscape_safe")
    if background not in SCENIC_BACKGROUND_TYPES:
        issues.append("background_not_scenic_establishing_type")
    if not row.get("landmarkOrPlaceEvidence"):
        issues.append("missing_landmark_or_place_evidence")
    if as_float(row.get("titleContrastRatio")) < args.min_title_contrast_ratio:
        issues.append("title_contrast_too_low")
    if not row.get("titleHasStrokeOrShadow"):
        issues.append("title_missing_stroke_or_shadow_for_readability")
    if not row.get("bilingualHierarchyClear"):
        issues.append("bilingual_or_subtitle_hierarchy_unclear")
    if not row.get("romanizedSubtitlePresent"):
        issues.append("romanized_or_support_title_missing")
    if not row.get("openingBgmOnlyNoSourceVoice"):
        issues.append("opening_title_not_bgm_only")
    if as_float(row.get("holdSeconds")) < args.min_title_hold_seconds:
        issues.append("title_hold_too_short")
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
            "singleMainTitleLayer": all(as_int(row.get("mainTitleLayerCount")) == 1 for row in rows),
            "cleanDestinationTitlePassed": all(
                bool(clean(row.get("destinationTitle"))) and not row.get("ghostedDuplicateTitle") for row in rows
            ),
            "bilingualHierarchyPassed": all(row.get("bilingualHierarchyClear") and row.get("romanizedSubtitlePresent") for row in rows),
            "noDuplicateOrGhostedTitle": not any(row.get("ghostedDuplicateTitle") for row in rows),
            "noRouteDateInternalOverlay": not any(
                row.get("routeDateInternalOverlay")
                or any(
                    term
                    in (
                        clean(row.get("destinationTitle"))
                        + " "
                        + clean(row.get("subtitleTitle"))
                        + " "
                        + clean(row.get("notes"))
                    ).lower()
                    for term in FORBIDDEN_LABEL_TERMS
                )
                for row in rows
            ),
            "titleSubtitleSafeZonePassed": not any(row.get("subtitleOverlapsTitleZone") for row in rows),
            "scenicEstablishingEvidencePassed": all(
                clean(row.get("backgroundType")).lower() in SCENIC_BACKGROUND_TYPES and row.get("landmarkOrPlaceEvidence")
                for row in rows
            ),
            "titleContrastAndStrokePassed": all(
                as_float(row.get("titleContrastRatio")) >= args.min_title_contrast_ratio and row.get("titleHasStrokeOrShadow")
                for row in rows
            ),
            "noPortraitOpeningRegression": all(row.get("isLandscapeSafe") for row in rows),
            "bgmOnlyOpeningTitlePassed": all(row.get("openingBgmOnlyNoSourceVoice") for row in rows),
            "titleHoldPassed": all(as_float(row.get("holdSeconds")) >= args.min_title_hold_seconds for row in rows),
        },
    }


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    good_report = audit_rows(title_fixture_rows("good"), args)
    bad_report = audit_rows(title_fixture_rows("bad"), args)
    bad_trap_blocked = bad_report["status"] == "blocked" and len(bad_report["blockers"]) >= args.min_bad_trap_blockers

    blockers: list[str] = []
    warnings: list[str] = []
    if good_report["status"] != "passed":
        blockers.extend(f"good_fixture: {item}" for item in good_report["blockers"])
    if not bad_trap_blocked:
        blockers.append("bad_cover_title_trap: ghosted/route/portrait cover fixture did not block strongly enough")

    status = "blocked" if blockers else ("passed_with_warnings" if warnings else "passed")
    good_summary = good_report["summary"]
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "goodCoverTitleRowsPassed": good_report["status"] == "passed",
            "badCoverTitleTrapBlocked": bad_trap_blocked,
            "badCoverTitleTrapBlockerCount": len(bad_report["blockers"]),
            "singleMainTitleLayer": good_summary["singleMainTitleLayer"],
            "cleanDestinationTitlePassed": good_summary["cleanDestinationTitlePassed"],
            "bilingualHierarchyPassed": good_summary["bilingualHierarchyPassed"],
            "noDuplicateOrGhostedTitle": good_summary["noDuplicateOrGhostedTitle"],
            "noRouteDateInternalOverlay": good_summary["noRouteDateInternalOverlay"],
            "titleSubtitleSafeZonePassed": good_summary["titleSubtitleSafeZonePassed"],
            "scenicEstablishingEvidencePassed": good_summary["scenicEstablishingEvidencePassed"],
            "titleContrastAndStrokePassed": good_summary["titleContrastAndStrokePassed"],
            "noPortraitOpeningRegression": good_summary["noPortraitOpeningRegression"],
            "bgmOnlyOpeningTitlePassed": good_summary["bgmOnlyOpeningTitlePassed"],
            "titleHoldPassed": good_summary["titleHoldPassed"],
            "requiresRealFrameProofForFinalCoverTitle": True,
            "claimsFinalCoverTitle": False,
            "blockers": len(blockers),
            "warnings": len(warnings),
        },
        "blockers": blockers,
        "warnings": warnings,
        "goodFixture": good_report,
        "badTrapFixture": bad_report,
        "outputs": {
            "outputDir": str(output_dir),
            "reportJson": str(output_dir / "no_material_cover_title_composition_smoke_report.json"),
            "reportMd": str(output_dir / "no_material_cover_title_composition_smoke_report.md"),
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
    write_json(output_dir / "no_material_cover_title_composition_smoke_report.json", report)
    write_markdown(output_dir / "no_material_cover_title_composition_smoke_report.md", report)
    return report


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# No-Material Cover Title Composition Smoke",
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
    parser = argparse.ArgumentParser(description="Run a no-material cover/title composition smoke.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--min-title-contrast-ratio", type=float, default=4.5)
    parser.add_argument("--min-title-hold-seconds", type=float, default=1.5)
    parser.add_argument("--min-bad-trap-blockers", type=int, default=12)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

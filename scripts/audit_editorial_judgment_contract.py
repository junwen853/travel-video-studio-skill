#!/usr/bin/env python3
"""Audit highlight retention and Jianying-native music decisions."""

from __future__ import annotations

import argparse
import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any


SCENIC_WINDOW_CLASSES = {
    "drone_pure_scenic",
    "action4_pure_scenic",
    "in_car_outward_scenic",
    "scenic_establishing",
    "scenic_title_bridge",
    "scenic_ending",
}
HIGH_VALUE_TAGS = {
    "visual_impact",
    "story_value",
    "emotional_value",
    "humor",
    "unique_moment",
    "route_clarity",
    "human_authenticity",
    "destination_payoff",
}
REQUIRED_INVARIANTS = {
    "sourceFilesDeleted": False,
    "sourceMediaReadOnly": True,
    "onlyDedicatedBgmGraphChanged": True,
    "videoTrackStructureUnchanged": True,
    "subtitleTracksUnchanged": True,
    "authenticAudioTracksUnchanged": True,
}


def load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected a JSON object: {path}")
    return payload


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def add_check(checks: list[dict[str, Any]], name: str, passed: bool, evidence: Any) -> None:
    checks.append({"name": name, "status": "passed" if passed else "blocked", "evidence": evidence})


def expected_unique_songs(cue_count: int) -> int:
    if cue_count <= 0:
        return 0
    if cue_count >= 20:
        return max(12, math.ceil(cue_count * 0.35))
    return max(1, math.ceil(cue_count * 0.5))


def is_high_value(row: dict[str, Any]) -> bool:
    tags = {str(value) for value in row.get("editorialValues") or []}
    return as_float(row.get("highlightScore")) >= 70 or bool(tags & HIGH_VALUE_TAGS)


def evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    source_rows = [row for row in payload.get("sourceRows") or [] if isinstance(row, dict)]
    highlights = [row for row in payload.get("highlightWindows") or [] if isinstance(row, dict)]
    usages = [row for row in payload.get("timelineUsages") or [] if isinstance(row, dict)]
    cues = [row for row in payload.get("musicCues") or [] if isinstance(row, dict)]
    omission = payload.get("omissionChallenge") if isinstance(payload.get("omissionChallenge"), dict) else {}
    invariants = payload.get("invariants") if isinstance(payload.get("invariants"), dict) else {}
    listen = payload.get("humanListen") if isinstance(payload.get("humanListen"), dict) else {}
    checks: list[dict[str, Any]] = []

    source_ids = {str(row.get("sourceId") or "") for row in source_rows if row.get("sourceId")}
    incomplete_sources: list[str] = []
    for row in source_rows:
        review = row.get("review") if isinstance(row.get("review"), dict) else {}
        duration = as_float(row.get("durationSeconds"))
        playback = as_float(review.get("candidatePlaybackReviewedSeconds"))
        candidate_duration = as_float(review.get("candidateWindowDurationSeconds"))
        complete = (
            duration > 0
            and as_float(review.get("fullTemporalScanCoverageRatio")) >= 0.995
            and review.get("shotBoundaryScanCompleted") is True
            and (review.get("hasAudio") is False or review.get("audioSpeechScanCompleted") is True)
            and review.get("allCandidateWindowsPlaybackReviewed") is True
            and playback + 0.05 >= candidate_duration
        )
        if not complete:
            incomplete_sources.append(str(row.get("sourceId") or row.get("sourcePath") or "unknown"))
    add_check(
        checks,
        "Every active source received full-duration temporal review",
        bool(source_rows) and not incomplete_sources,
        {"sourceCount": len(source_rows), "incompleteSources": incomplete_sources},
    )

    invalid_ranges: list[str] = []
    missing_sources: list[str] = []
    unsupported_high_rejects: list[str] = []
    unresolved_highlights: list[str] = []
    highlight_ids: set[str] = set()
    high_ids: set[str] = set()
    keep_ids: set[str] = set()
    for row in highlights:
        row_id = str(row.get("id") or "")
        source_id = str(row.get("sourceId") or "")
        start = as_float(row.get("startSeconds"), -1.0)
        end = as_float(row.get("endSeconds"), -1.0)
        decision = str(row.get("decision") or "")
        if row_id:
            highlight_ids.add(row_id)
        if source_id not in source_ids:
            missing_sources.append(row_id or source_id or "unknown")
        if not row_id or start < 0 or end <= start:
            invalid_ranges.append(row_id or "unknown")
        high = is_high_value(row)
        if high:
            high_ids.add(row_id)
        if decision == "keep":
            keep_ids.add(row_id)
        if decision not in {"keep", "reserve", "reject"}:
            unresolved_highlights.append(row_id or "unknown")
        if high and decision == "reject":
            supported = (
                row.get("secondPassReviewed") is True
                and bool(str(row.get("rejectReason") or "").strip())
                and bool(str(row.get("strongerAlternateHighlightId") or "").strip())
            )
            if not supported:
                unsupported_high_rejects.append(row_id or "unknown")
    add_check(
        checks,
        "Highlight windows are time-ranged and bound to reviewed sources",
        bool(highlights) and not invalid_ranges and not missing_sources,
        {"highlightCount": len(highlights), "invalidRanges": invalid_ranges, "missingSources": missing_sources},
    )
    add_check(
        checks,
        "High-value windows cannot be silently rejected",
        not unsupported_high_rejects and not unresolved_highlights,
        {"unsupportedHighRejects": unsupported_high_rejects, "unresolvedHighlights": unresolved_highlights},
    )

    used_ids = {str(row.get("highlightId") or "") for row in usages if row.get("highlightId")}
    missing_keep_usage = sorted(keep_ids - used_ids)
    invalid_usage = sorted(used_ids - highlight_ids)
    add_check(
        checks,
        "Every keep window survives into the timeline ledger",
        not missing_keep_usage and not invalid_usage,
        {"keepCount": len(keep_ids), "missingKeepUsage": missing_keep_usage, "invalidUsage": invalid_usage},
    )

    challenged = {str(value) for value in omission.get("reviewedHighlightIds") or []}
    omission_ready = (
        omission.get("completed") is True
        and high_ids.issubset(challenged)
        and int(omission.get("unresolvedBetterUnusedWindowCount") or 0) == 0
    )
    add_check(
        checks,
        "The strongest unused windows received an omission challenge",
        omission_ready,
        {
            "highValueCount": len(high_ids),
            "challengedHighValueCount": len(high_ids & challenged),
            "missingHighValueChallenges": sorted(high_ids - challenged),
            "unresolvedBetterUnusedWindowCount": omission.get("unresolvedBetterUnusedWindowCount"),
        },
    )

    wrong_invariants = {
        key: {"expected": expected, "actual": invariants.get(key)}
        for key, expected in REQUIRED_INVARIANTS.items()
        if invariants.get(key) is not expected
    }
    add_check(
        checks,
        "Selection and music work remains non-destructive and track-scoped",
        not wrong_invariants,
        {"wrongInvariants": wrong_invariants},
    )

    bad_native_rows: list[str] = []
    bad_scene_rows: list[str] = []
    bad_alignment_rows: list[str] = []
    for cue in cues:
        cue_id = str(cue.get("cueId") or "unknown")
        native_ok = (
            cue.get("provider") == "jianying_native_catalog"
            and bool(str(cue.get("nativeAssetId") or "").strip())
            and bool(str(cue.get("title") or "").strip())
            and cue.get("selectedInJianying") is True
            and cue.get("entitlementVerified") is True
            and cue.get("humanAuditionApproved") is True
            and cue.get("timelinePlaybackVerified") is True
        )
        if not native_ok:
            bad_native_rows.append(cue_id)
        scenic_ok = (
            cue.get("windowClass") in SCENIC_WINDOW_CLASSES
            and as_float(cue.get("speechOverlapSeconds")) <= 0.01
            and as_float(cue.get("authenticSourceAudioOverlapSeconds")) <= 0.01
        )
        if not scenic_ok:
            bad_scene_rows.append(cue_id)
        if cue.get("strongBeatOrPhraseAligned") is not True or cue.get("pictureBoundaryAligned") is not True:
            bad_alignment_rows.append(cue_id)
    add_check(
        checks,
        "Every music cue is an auditioned Jianying native-catalog asset",
        bool(cues) and not bad_native_rows,
        {"cueCount": len(cues), "badNativeRows": bad_native_rows},
    )
    add_check(
        checks,
        "Music is scenic-only and never covers authentic speech",
        bool(cues) and not bad_scene_rows,
        {"badSceneOrSpeechRows": bad_scene_rows},
    )
    add_check(
        checks,
        "Music phrases land on strong musical and picture boundaries",
        bool(cues) and not bad_alignment_rows,
        {"badAlignmentRows": bad_alignment_rows},
    )

    song_ids = [str(row.get("nativeAssetId") or "") for row in cues]
    unique_count = len(set(song_ids))
    required_unique = expected_unique_songs(len(cues))
    short_repeats: list[dict[str, Any]] = []
    for index, song_id in enumerate(song_ids):
        prior = song_ids[max(0, index - 6) : index]
        if song_id and song_id in prior and cues[index].get("documentedRepriseException") is not True:
            short_repeats.append({"cueId": cues[index].get("cueId"), "nativeAssetId": song_id})
    add_check(
        checks,
        "The Jianying music pass uses a varied catalog instead of two or three repeated songs",
        unique_count >= required_unique and not short_repeats,
        {
            "cueCount": len(cues),
            "uniqueSongCount": unique_count,
            "requiredUniqueSongCount": required_unique,
            "undocumentedShortRepeats": short_repeats,
        },
    )

    listen_ok = (
        listen.get("completed") is True
        and listen.get("openingChecked") is True
        and listen.get("allMajorScenicLiftsChecked") is True
        and listen.get("speechBoundariesChecked") is True
        and listen.get("endingChecked") is True
    )
    add_check(
        checks,
        "A human reviewed music taste, level, boundaries, and the ending inside Jianying",
        listen_ok,
        listen,
    )

    blockers = [row["name"] for row in checks if row["status"] == "blocked"]
    return {
        "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": "passed" if not blockers else "blocked",
        "summary": {
            "sourceCount": len(source_rows),
            "highlightCount": len(highlights),
            "keepCount": len(keep_ids),
            "musicCueCount": len(cues),
            "uniqueSongCount": unique_count,
            "passedCheckCount": len(checks) - len(blockers),
            "blockedCheckCount": len(blockers),
        },
        "checks": checks,
        "blockers": blockers,
        "policy": {
            "sourceDeletionForbidden": True,
            "fullDurationReviewBeforeReject": True,
            "omissionChallengeRequired": True,
            "jianyingNativeMusicRequired": True,
            "humanListenRequired": True,
        },
        "claimsFinalEditorialTaste": False,
    }


def good_fixture() -> dict[str, Any]:
    source_rows = []
    highlights = []
    usages = []
    for index in range(3):
        source_id = f"source-{index + 1}"
        source_rows.append(
            {
                "sourceId": source_id,
                "durationSeconds": 120,
                "review": {
                    "fullTemporalScanCoverageRatio": 1.0,
                    "shotBoundaryScanCompleted": True,
                    "hasAudio": True,
                    "audioSpeechScanCompleted": True,
                    "allCandidateWindowsPlaybackReviewed": True,
                    "candidateWindowDurationSeconds": 24,
                    "candidatePlaybackReviewedSeconds": 24,
                },
            }
        )
        highlight_id = f"highlight-{index + 1}"
        highlights.append(
            {
                "id": highlight_id,
                "sourceId": source_id,
                "startSeconds": 20,
                "endSeconds": 30,
                "highlightScore": 90,
                "editorialValues": ["visual_impact", "story_value"],
                "decision": "keep",
            }
        )
        usages.append({"highlightId": highlight_id, "timelineStartSeconds": 10 + index * 20})
    cues = []
    for index in range(12):
        cues.append(
            {
                "cueId": f"cue-{index + 1}",
                "provider": "jianying_native_catalog",
                "nativeAssetId": f"native-song-{(index % 7) + 1}",
                "title": f"Song {(index % 7) + 1}",
                "selectedInJianying": True,
                "entitlementVerified": True,
                "humanAuditionApproved": True,
                "timelinePlaybackVerified": True,
                "windowClass": "drone_pure_scenic" if index % 2 == 0 else "action4_pure_scenic",
                "speechOverlapSeconds": 0,
                "authenticSourceAudioOverlapSeconds": 0,
                "strongBeatOrPhraseAligned": True,
                "pictureBoundaryAligned": True,
            }
        )
    return {
        "sourceRows": source_rows,
        "highlightWindows": highlights,
        "timelineUsages": usages,
        "omissionChallenge": {
            "completed": True,
            "reviewedHighlightIds": [row["id"] for row in highlights],
            "unresolvedBetterUnusedWindowCount": 0,
        },
        "musicCues": cues,
        "invariants": dict(REQUIRED_INVARIANTS),
        "humanListen": {
            "completed": True,
            "openingChecked": True,
            "allMajorScenicLiftsChecked": True,
            "speechBoundariesChecked": True,
            "endingChecked": True,
        },
    }


def run_self_test() -> dict[str, Any]:
    good = evaluate(good_fixture())
    bad_payload = good_fixture()
    bad_payload["highlightWindows"][0].update({"decision": "reject", "secondPassReviewed": False})
    bad_payload["timelineUsages"] = bad_payload["timelineUsages"][1:]
    bad_payload["musicCues"] = [dict(row, nativeAssetId="same-song") for row in bad_payload["musicCues"]]
    bad_payload["musicCues"][0].update(
        {
            "provider": "external_placeholder",
            "selectedInJianying": False,
            "strongBeatOrPhraseAligned": False,
            "speechOverlapSeconds": 8,
        }
    )
    bad_payload["invariants"]["sourceFilesDeleted"] = True
    bad = evaluate(bad_payload)
    good_passed = good.get("status") == "passed"
    bad_blocked = bad.get("status") == "blocked"
    return {
        "status": "passed" if good_passed and bad_blocked else "blocked",
        "goodFixturePassed": good_passed,
        "goodFullSourceReviewPassed": not any("full-duration" in item for item in good.get("blockers") or []),
        "goodJianyingNativeMusicPassed": not any("Jianying native-catalog" in item for item in good.get("blockers") or []),
        "badDeletedHighlightTrapBlocked": bad_blocked and bool(bad.get("blockers")),
        "badRepeatedNonNativeMusicTrapBlocked": any("varied catalog" in item for item in bad.get("blockers") or []),
        "humanListenStillRequired": True,
        "claimsFinalEditorialTaste": False,
        "good": good,
        "bad": bad,
    }


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Editorial Judgment Contract Audit",
        "",
        f"Status: `{report.get('status')}`",
        "",
        "## Summary",
        "",
        "```json",
        json.dumps(report.get("summary") or {}, ensure_ascii=False, indent=2),
        "```",
    ]
    if report.get("blockers"):
        lines.extend(["", "## Blockers"])
        lines.extend(f"- {item}" for item in report["blockers"])
    lines.extend(["", "## Checks"])
    for row in report.get("checks") or []:
        lines.append(f"- `{row.get('status')}` {row.get('name')}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit editorial highlight retention and Jianying-native music use.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--report", type=Path)
    mode.add_argument("--self-test", action="store_true")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--json", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.self_test:
        report = run_self_test()
    else:
        report_path = args.report.expanduser().resolve()
        report = evaluate(load_json(report_path))
        output_dir = args.output_dir.expanduser().resolve() if args.output_dir else report_path.parent
        write_json(output_dir / "editorial_judgment_contract_audit.json", report)
        write_markdown(output_dir / "editorial_judgment_contract_audit.md", report)
    payload = report if args.json else {"status": report.get("status"), "summary": report.get("summary"), "blockers": report.get("blockers")}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report.get("status") == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

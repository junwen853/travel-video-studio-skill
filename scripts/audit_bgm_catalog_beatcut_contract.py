#!/usr/bin/env python3
"""Audit a varied, beat-cut BGM catalog application without editing the project."""

from __future__ import annotations

import argparse
import copy
import json
import math
import subprocess
from pathlib import Path
from typing import Any


US = 1_000_000
MIN_SCENIC_COVERAGE = 0.995
MIN_LONGFORM_UNIQUE_RATIO = 0.35
MIN_LONGFORM_UNIQUE_COUNT = 12
MIN_REPEAT_GAP_CUES = 6
PROTECTED_INVARIANTS = (
    "durationUnchanged",
    "nonScenicTracksDeepEqual",
    "nonScenicMaterialsDeepEqual",
    "allTextTracksUntouched",
    "allVideoTracksUntouched",
    "allOriginalAudioTracksUntouched",
    "allCueStartsStrongBeatAligned",
    "scenicCoverageComplete",
    "authenticSourceAudioOverlapBlocked",
    "songVarietyGatePassed",
    "noExportPerformed",
    "externalSourceMediaReadOnly",
)


def load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected a JSON object: {path}")
    return payload


def as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def bool_value(value: Any) -> bool:
    return value is True


def resolve_path(value: Any, base: Path) -> Path | None:
    if not value:
        return None
    path = Path(str(value)).expanduser()
    return (path if path.is_absolute() else base / path).resolve()


def ffprobe_duration(path: Path) -> float:
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0:
        return -1.0
    return as_float(proc.stdout.strip(), -1.0)


def video_boundaries(timeline_path: Path | None) -> set[int] | None:
    if not timeline_path or not timeline_path.exists():
        return None
    try:
        timeline = load_json(timeline_path)
    except Exception:
        return None
    tracks = timeline.get("tracks") if isinstance(timeline.get("tracks"), list) else []
    track = next(
        (
            row
            for row in tracks
            if isinstance(row, dict)
            and row.get("type") == "video"
            and row.get("name") == "main_video"
        ),
        None,
    )
    if not track:
        track = next(
            (row for row in tracks if isinstance(row, dict) and row.get("type") == "video"),
            None,
        )
    if not isinstance(track, dict):
        return None
    boundaries = {0}
    cursor = 0
    for segment in track.get("segments") or []:
        if not isinstance(segment, dict):
            continue
        target = segment.get("target_timerange") or {}
        start = as_int(target.get("start"), cursor)
        duration = as_int(target.get("duration"), 0)
        if duration <= 0:
            continue
        end = start + duration
        boundaries.update((start, end))
        cursor = end
    return boundaries if len(boundaries) > 1 else None


def expected_unique_song_count(cue_count: int) -> int:
    if cue_count < 20:
        return min(cue_count, max(1, math.ceil(cue_count * 0.5)))
    return max(MIN_LONGFORM_UNIQUE_COUNT, math.ceil(cue_count * MIN_LONGFORM_UNIQUE_RATIO))


def evaluate(report: dict[str, Any], report_path: Path | None, probe_media: bool) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def add(name: str, passed: bool, evidence: Any) -> None:
        checks.append({"name": name, "passed": bool(passed), "evidence": evidence})

    base = report_path.parent if report_path else Path.cwd()
    cues = [row for row in report.get("cues") or [] if isinstance(row, dict)]
    placements = [row for row in report.get("placements") or [] if isinstance(row, dict)]
    stable = [row for row in report.get("stableLibrary") or [] if isinstance(row, dict)]
    invariants = report.get("invariants") if isinstance(report.get("invariants"), dict) else {}
    used_catalog_numbers = {as_int(row.get("catalogNumber"), -1) for row in cues}

    document_count = as_int(report.get("documentUniqueTrackCount"))
    resolved_count = as_int(report.get("onlineResolvedCount"))
    approved_count = as_int(report.get("editorApprovedCount"))
    add(
        "catalog_counts_are_coherent",
        document_count > 0 and 0 < approved_count <= resolved_count <= document_count,
        {
            "documentUniqueTracks": document_count,
            "onlineResolved": resolved_count,
            "editorApproved": approved_count,
        },
    )
    add(
        "stable_library_matches_approval_count",
        len(stable) == approved_count and len({row.get("catalogNumber") for row in stable}) == len(stable),
        {"stableRows": len(stable), "approvedRows": approved_count},
    )

    durations: dict[int, float] = {}
    missing_audio: list[str] = []
    undecodable_audio: list[str] = []
    missing_beats: list[str] = []
    if probe_media:
        for row in stable:
            number = as_int(row.get("catalogNumber"), -1)
            audio = resolve_path(row.get("audio"), base)
            beat = resolve_path(row.get("beat"), base)
            if not audio or not audio.is_file():
                missing_audio.append(str(audio or row.get("audio") or number))
            else:
                duration = ffprobe_duration(audio)
                durations[number] = duration
                if duration <= 0:
                    undecodable_audio.append(str(audio))
            if number in used_catalog_numbers and (not beat or not beat.is_file() or beat.stat().st_size <= 0):
                missing_beats.append(str(beat or row.get("beat") or number))
        add("all_approved_audio_is_decodable", not missing_audio and not undecodable_audio, {
            "probed": len(durations),
            "missing": missing_audio,
            "undecodable": undecodable_audio,
        })
        add("all_placed_tracks_have_beat_evidence", not missing_beats, {"missing": missing_beats})
    else:
        add("media_probe_explicitly_skipped", True, {"probeMedia": False})

    cue_count = as_int(report.get("cueCount"), len(cues))
    cue_songs = [str(row.get("song") or "").strip() for row in cues]
    unique_songs = {song for song in cue_songs if song}
    reported_unique = as_int(report.get("uniqueSongCount"), len(unique_songs))
    required_unique = expected_unique_song_count(cue_count)
    add(
        "cue_and_unique_song_counts_match_rows",
        cue_count == len(cues) and reported_unique == len(unique_songs),
        {"reportedCues": cue_count, "cueRows": len(cues), "reportedUnique": reported_unique, "rowUnique": len(unique_songs)},
    )
    add(
        "longform_song_variety_passed",
        len(unique_songs) >= required_unique,
        {"uniqueSongs": len(unique_songs), "requiredUniqueSongs": required_unique, "cueCount": cue_count},
    )

    repeat_violations: list[dict[str, Any]] = []
    for index, song in enumerate(cue_songs):
        if not song:
            continue
        for previous in range(max(0, index - MIN_REPEAT_GAP_CUES), index):
            if cue_songs[previous] == song:
                repeat_violations.append({"previousCue": previous, "cue": index, "song": song})
    add(
        "nearby_song_repetition_blocked",
        not repeat_violations,
        {"minimumGapCues": MIN_REPEAT_GAP_CUES, "violations": repeat_violations},
    )

    timeline_path = resolve_path(report.get("output"), base)
    boundaries = video_boundaries(timeline_path)
    bad_cues: list[dict[str, Any]] = []
    bad_source_ranges: list[dict[str, Any]] = []
    off_cut_boundaries: list[dict[str, Any]] = []
    for index, cue in enumerate(cues):
        start = as_int(cue.get("timelineStartUs"), -1)
        end = as_int(cue.get("timelineEndUs"), -1)
        duration = as_float(cue.get("durationSeconds"), -1.0)
        source_start = as_float(cue.get("sourceStartSeconds"), -1.0)
        number = as_int(cue.get("catalogNumber"), -1)
        expected_duration = (end - start) / US if end > start else -1.0
        valid = (
            start >= 0
            and end > start
            and duration > 0
            and abs(duration - expected_duration) <= 0.05
            and source_start >= 0
            and bool_value(cue.get("beatAligned"))
            and bool(str(cue.get("song") or "").strip())
            and number >= 0
        )
        if not valid:
            bad_cues.append({"cue": index, "song": cue.get("song"), "startUs": start, "endUs": end})
        if number in durations and source_start + duration > durations[number] + 0.05:
            bad_source_ranges.append({
                "cue": index,
                "song": cue.get("song"),
                "sourceEndSeconds": source_start + duration,
                "fileDurationSeconds": durations[number],
            })
        if boundaries is not None:
            if start not in boundaries or end not in boundaries:
                off_cut_boundaries.append({"cue": index, "startOnCut": start in boundaries, "endOnCut": end in boundaries})
    add("all_cues_have_valid_ranges_and_strong_beats", not bad_cues, {"badCues": bad_cues})
    add("all_source_ranges_fit_local_audio", not bad_source_ranges, {"badSourceRanges": bad_source_ranges})
    boundary_passed = not off_cut_boundaries if boundaries is not None else bool_value(invariants.get("allCueBoundariesAtVideoCuts"))
    add(
        "all_cue_boundaries_land_on_picture_cuts",
        boundary_passed,
        {"derivedFromTimeline": boundaries is not None, "offCutBoundaries": off_cut_boundaries},
    )

    coverage = as_float(report.get("coverageRatio"), 0.0)
    overlap_count = as_int(report.get("forbiddenAuthenticAudioOverlapCount"), -1)
    add("required_scenic_windows_are_covered", coverage >= MIN_SCENIC_COVERAGE, {"coverageRatio": coverage})
    add("new_music_does_not_cover_authentic_audio", overlap_count == 0, {"overlapCount": overlap_count})

    duck_rows = [row for row in placements if bool_value(row.get("duckedForNarration"))]
    bad_ducks = [
        {"segmentId": row.get("segmentId"), "volume": row.get("volume")}
        for row in duck_rows
        if not (0.0 < as_float(row.get("volume"), -1.0) <= 0.10)
    ]
    add(
        "narration_ducking_preserves_music_below_voice",
        not bad_ducks and as_int(report.get("duckedSegmentCount"), len(duck_rows)) == len(duck_rows),
        {"duckedRows": len(duck_rows), "badDucks": bad_ducks},
    )

    protected_failures = [name for name in PROTECTED_INVARIANTS if not bool_value(invariants.get(name))]
    if report.get("exactRequestedSongSegmentId"):
        if not bool_value(report.get("exactRequestedSongPreserved")):
            protected_failures.append("exactRequestedSongPreserved")
        if not bool_value(invariants.get("exactRequestedSongDeepEqual")):
            protected_failures.append("exactRequestedSongDeepEqual")
    add("only_dedicated_bgm_graph_changed", not protected_failures, {"failedInvariants": protected_failures})

    forest = report.get("forestLift") if isinstance(report.get("forestLift"), dict) else None
    if forest:
        stages = [forest.get(name) for name in ("calm", "lift", "climax")]
        stage_songs = [str((row or {}).get("song") or "") for row in stages]
        ordered = all(isinstance(row, dict) for row in stages)
        if ordered:
            ordered = all(
                as_int(stages[index].get("timelineEndUs")) <= as_int(stages[index + 1].get("timelineStartUs"))
                for index in range(2)
            )
        lift_passed = ordered and len(set(stage_songs)) == 3 and all(bool_value((row or {}).get("beatAligned")) for row in stages)
        add("hero_sequence_has_calm_lift_climax_arc", lift_passed, {"songs": stage_songs, "ordered": ordered})

    failed = [row for row in checks if not row["passed"]]
    return {
        "status": "passed" if not failed else "blocked",
        "passed": len(checks) - len(failed),
        "total": len(checks),
        "checks": checks,
        "summary": {
            "documentUniqueTracks": document_count,
            "editorApprovedTracks": approved_count,
            "cueCount": cue_count,
            "uniqueSongCount": len(unique_songs),
            "requiredUniqueSongCount": required_unique,
            "scenicCoverageRatio": coverage,
            "authenticAudioOverlapCount": overlap_count,
            "humanListenStillRequiredForFinalTaste": True,
            "claimsFinalBgmTaste": False,
        },
        "safety": {
            "writesEditorProject": False,
            "downloadsAudio": False,
            "exportsFilm": False,
            "modifiesSourceFootage": False,
        },
    }


def write_markdown(path: Path, result: dict[str, Any]) -> None:
    lines = [
        "# BGM Catalog Beat-Cut Audit",
        "",
        f"Status: **{result['status']}** ({result['passed']}/{result['total']})",
        "",
    ]
    for row in result["checks"]:
        marker = "PASS" if row["passed"] else "BLOCK"
        lines.append(f"- {marker}: `{row['name']}`")
    lines.extend(
        [
            "",
            "A passing contract still requires a human listen pass in the target editor.",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")


def self_test_report() -> dict[str, Any]:
    songs = [f"Song {index:02d}" for index in range(12)]
    cues = []
    for index in range(24):
        cues.append(
            {
                "cueNumber": index,
                "timelineStartUs": index * 25 * US,
                "timelineEndUs": (index + 1) * 25 * US,
                "durationSeconds": 25.0,
                "sourceStartSeconds": 10.0,
                "catalogNumber": index % 12 + 1,
                "song": songs[index % 12],
                "beatAligned": True,
            }
        )
    return {
        "status": "passed",
        "documentUniqueTrackCount": 40,
        "onlineResolvedCount": 30,
        "editorApprovedCount": 20,
        "stableLibrary": [
            {"catalogNumber": index + 1, "title": f"Song {index + 1:02d}"}
            for index in range(20)
        ],
        "cueCount": len(cues),
        "uniqueSongCount": len(songs),
        "coverageRatio": 1.0,
        "forbiddenAuthenticAudioOverlapCount": 0,
        "duckedSegmentCount": 0,
        "cues": cues,
        "placements": [],
        "invariants": {**{name: True for name in PROTECTED_INVARIANTS}, "allCueBoundariesAtVideoCuts": True},
    }


def run_self_test() -> dict[str, Any]:
    good = self_test_report()
    good_result = evaluate(good, None, False)
    bad = copy.deepcopy(good)
    for index, cue in enumerate(bad["cues"]):
        cue["song"] = "Repeated Song"
        cue["catalogNumber"] = 1
        cue["beatAligned"] = index != 0
    bad["uniqueSongCount"] = 1
    bad["coverageRatio"] = 0.72
    bad["forbiddenAuthenticAudioOverlapCount"] = 2
    bad["invariants"]["allCueStartsStrongBeatAligned"] = False
    bad["invariants"]["songVarietyGatePassed"] = False
    bad_result = evaluate(bad, None, False)
    passed = good_result["status"] == "passed" and bad_result["status"] == "blocked"
    return {
        "status": "passed" if passed else "blocked",
        "goodFixturePassed": good_result["status"] == "passed",
        "badRepeatedOffBeatFixtureBlocked": bad_result["status"] == "blocked",
        "good": good_result,
        "bad": bad_result,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", help="BGM catalog beat-cut report JSON")
    parser.add_argument("--output-dir", help="Output directory; defaults next to --report")
    parser.add_argument("--skip-media-probe", action="store_true", help="Skip ffprobe and beat-file checks")
    parser.add_argument("--self-test", action="store_true", help="Run built-in good/bad regression fixtures")
    parser.add_argument("--json", action="store_true", help="Print the full JSON result")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.self_test:
        result = run_self_test()
        print(json.dumps(result if args.json else {"status": result["status"]}, ensure_ascii=False, indent=2))
        return 0 if result["status"] == "passed" else 1
    if not args.report:
        raise SystemExit("--report is required unless --self-test is used")
    report_path = Path(args.report).expanduser().resolve()
    result = evaluate(load_json(report_path), report_path, not args.skip_media_probe)
    output_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else report_path.parent
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "bgm_catalog_beatcut_contract_audit.json"
    md_path = output_dir / "bgm_catalog_beatcut_contract_audit.md"
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_markdown(md_path, result)
    payload = result if args.json else {
        "status": result["status"],
        "passed": result["passed"],
        "total": result["total"],
        "auditJson": str(json_path),
        "auditMarkdown": str(md_path),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())

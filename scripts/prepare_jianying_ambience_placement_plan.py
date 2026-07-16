#!/usr/bin/env python3
"""Prepare a conservative ambience placement plan from reviewed Jianying candidates."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any


def load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def key(row: dict[str, Any]) -> tuple[str, int, int]:
    return (
        str(row.get("sourcePath") or ""),
        round(as_float(row.get("sourceStartSeconds")) * 1000),
        round(as_float(row.get("durationSeconds")) * 1000),
    )


def intervals(rows: list[dict[str, Any]]) -> list[tuple[float, float]]:
    result = []
    for row in rows:
        start = as_float(row.get("timelineStartSeconds"))
        end = as_float(row.get("timelineEndSeconds"))
        if end <= start:
            end = start + as_float(row.get("durationSeconds"))
        if end > start:
            result.append((start, end))
    return result


def overlap_seconds(start: float, end: float, ranges: list[tuple[float, float]]) -> float:
    return sum(max(0.0, min(end, right) - max(start, left)) for left, right in ranges)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prepare a Jianying natural-ambience placement plan.")
    parser.add_argument("--candidate-plan", type=Path, required=True)
    parser.add_argument("--snippet-plan", type=Path, required=True)
    parser.add_argument("--music-placement-plan", type=Path, required=True)
    parser.add_argument("--approved-speech-plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--gain-db-in-music", type=float, default=-34.0)
    parser.add_argument("--gain-db-in-natural-gap", type=float, default=-26.0)
    parser.add_argument("--json", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    candidates = load(args.candidate_plan.expanduser().resolve())
    snippets = load(args.snippet_plan.expanduser().resolve())
    music = load(args.music_placement_plan.expanduser().resolve())
    speech = load(args.approved_speech_plan.expanduser().resolve())

    snippet_by_key = {
        key(row): row
        for row in snippets.get("ambienceCandidates") or []
        if isinstance(row, dict) and row.get("candidateSnippet")
    }
    music_ranges = intervals([row for row in music.get("placements") or [] if isinstance(row, dict)])
    speech_ranges = intervals(
        [
            row
            for row in speech.get("approvedSpeech") or []
            if isinstance(row, dict) and row.get("approvedForFilm") is True
        ]
    )

    placements = []
    blockers = []
    for index, row in enumerate(candidates.get("ambienceCandidates") or [], start=1):
        if not isinstance(row, dict) or row.get("decision") != "possible_clean_ambience_review":
            continue
        snippet = snippet_by_key.get(key(row))
        if not snippet:
            blockers.append(f"ambience candidate {index} has no matching extracted snippet")
            continue
        path = Path(str(snippet.get("candidateSnippet") or "")).expanduser().resolve()
        if not path.is_file() or path.stat().st_size <= 0:
            blockers.append(f"ambience candidate {index} snippet is missing or empty: {path}")
            continue
        start = as_float(row.get("timelineStartSeconds"))
        duration = as_float(row.get("durationSeconds"))
        end = start + duration
        if overlap_seconds(start, end, speech_ranges) > 0.05:
            continue
        under_music = overlap_seconds(start, end, music_ranges) > duration * 0.25
        placements.append(
            {
                "cueId": f"AMBIENCE-{index:03d}",
                "chapter": row.get("date"),
                "storyBeat": "Reviewed natural production ambience with no detected speech overlap",
                "title": row.get("sourceName"),
                "artist": "camera ambience",
                "path": str(path),
                "timelineStartSeconds": round(start, 3),
                "durationSeconds": round(duration, 3),
                "sourceStartSeconds": 0.0,
                "gainDb": args.gain_db_in_music if under_music else args.gain_db_in_natural_gap,
                "fadeInSeconds": min(0.35, duration / 4.0),
                "fadeOutSeconds": min(0.45, duration / 4.0),
                "role": "natural_ambience",
                "underMusic": under_music,
                "noiseFloorDb": row.get("noiseFloorDb"),
                "privacyBasis": "No VAD speech overlaps the selected source range; publish claim does not imply human listening.",
                "humanAuditionApproved": False,
            }
        )

    placements.sort(key=lambda row: row["timelineStartSeconds"])
    report = {
        "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "schemaVersion": 1,
        "status": "blocked_ambience_placement_plan" if blockers else "ready_ambience_placement_plan_human_audition_pending",
        "placements": placements,
        "summary": {
            "candidateCount": len(candidates.get("ambienceCandidates") or []),
            "placementCount": len(placements),
            "underMusicCount": sum(row["underMusic"] for row in placements),
            "naturalGapCount": sum(not row["underMusic"] for row in placements),
            "coverageSeconds": round(sum(row["durationSeconds"] for row in placements), 3),
            "humanAuditionPendingCount": len(placements),
            "blockerCount": len(blockers),
        },
        "blockers": blockers,
        "policy": {
            "generatedToneAllowed": False,
            "sourceSpeechOverlapAllowed": False,
            "privacyVADRequired": True,
            "humanAuditionClaimRequiresExplicitEvidence": True,
        },
    }
    write_json(args.output.expanduser().resolve(), report)
    if args.json:
        print(json.dumps({"status": report["status"], "summary": report["summary"], "output": str(args.output.expanduser().resolve())}, ensure_ascii=False))
    return 2 if blockers else 0


if __name__ == "__main__":
    raise SystemExit(main())

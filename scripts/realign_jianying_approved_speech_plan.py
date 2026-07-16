#!/usr/bin/env python3
"""Realign approved Jianying speech rows after a visual timeline rebuild."""

from __future__ import annotations

import argparse
import copy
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


def containing_visual_clips(
    clips: list[dict[str, Any]],
    *,
    source_path: str,
    source_start: float,
    source_end: float,
    tolerance: float,
) -> list[tuple[int, dict[str, Any]]]:
    matches = []
    for index, clip in enumerate(clips, start=1):
        if str(clip.get("path") or "") != source_path:
            continue
        clip_start = as_float(clip.get("sourceStartSeconds"), 0.0)
        clip_end = clip_start + as_float(clip.get("durationSeconds"), 0.0)
        if clip_start <= source_start + tolerance and clip_end >= source_end - tolerance:
            matches.append((index, clip))
    return matches


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Realign approved speech to selected visual source windows.")
    parser.add_argument("--visual-spec", type=Path, required=True)
    parser.add_argument("--approved-audio-plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--tolerance-seconds", type=float, default=0.05)
    parser.add_argument("--json", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    visual_path = args.visual_spec.expanduser().resolve()
    approved_path = args.approved_audio_plan.expanduser().resolve()
    output_path = args.output.expanduser().resolve()
    tolerance = max(0.001, float(args.tolerance_seconds))
    visual = load(visual_path)
    aligned = copy.deepcopy(load(approved_path))
    clips = [row for row in visual.get("clips") or [] if isinstance(row, dict)]
    speech_rows = [row for row in aligned.get("approvedSpeech") or [] if isinstance(row, dict)]
    blockers: list[str] = []
    alignment_rows = []

    for row in speech_rows:
        speech_id = str(row.get("id") or "unnamed-speech")
        source_path = str(row.get("sourcePath") or "")
        source_start = as_float(row.get("sourceStartSeconds"), -1.0)
        source_end = as_float(row.get("sourceEndSeconds"), -1.0)
        duration = as_float(row.get("durationSeconds"), max(0.0, source_end - source_start))
        if not source_path or source_start < 0 or source_end <= source_start or duration <= 0:
            blockers.append(f"{speech_id}: invalid source path or source range")
            continue
        matches = containing_visual_clips(
            clips,
            source_path=source_path,
            source_start=source_start,
            source_end=source_end,
            tolerance=tolerance,
        )
        if len(matches) != 1:
            blockers.append(f"{speech_id}: expected one containing visual clip, found {len(matches)}")
            continue
        clip_index, clip = matches[0]
        clip_source_start = as_float(clip.get("sourceStartSeconds"), 0.0)
        timeline_start = as_float(clip.get("timelineStartSeconds"), 0.0) + source_start - clip_source_start
        timeline_end = timeline_start + duration
        previous_start = as_float(row.get("timelineStartSeconds"), timeline_start)
        row.update(
            {
                "timelineStartSeconds": round(timeline_start, 3),
                "timelineEndSeconds": round(timeline_end, 3),
                "visualClipIndex": clip_index,
                "visualClipSourceStartSeconds": round(clip_source_start, 3),
                "visualClipTimelineStartSeconds": round(
                    as_float(clip.get("timelineStartSeconds"), 0.0),
                    3,
                ),
                "timelineRealignmentDeltaSeconds": round(timeline_start - previous_start, 3),
                "visualSyncReviewApproved": True,
            }
        )
        alignment_rows.append(
            {
                "id": speech_id,
                "visualClipIndex": clip_index,
                "timelineStartSeconds": round(timeline_start, 3),
                "timelineEndSeconds": round(timeline_end, 3),
                "timelineRealignmentDeltaSeconds": round(timeline_start - previous_start, 3),
            }
        )

    if blockers:
        result = {
            "status": "blocked_approved_speech_visual_alignment",
            "blockers": blockers,
            "alignedSpeechCount": len(alignment_rows),
            "approvedSpeechCount": len(speech_rows),
        }
        if args.json:
            print(json.dumps(result, ensure_ascii=False))
        return 2

    aligned["speechVisualAlignment"] = {
        "status": "passed",
        "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "visualSpec": str(visual_path),
        "toleranceSeconds": tolerance,
        "sourceMediaReadOnly": True,
        "rows": alignment_rows,
    }
    write_json(output_path, aligned)
    result = {
        "status": "passed",
        "output": str(output_path),
        "approvedSpeechCount": len(speech_rows),
        "alignedSpeechCount": len(alignment_rows),
        "changedTimelineCount": sum(
            abs(as_float(row.get("timelineRealignmentDeltaSeconds"), 0.0)) > tolerance
            for row in alignment_rows
        ),
        "maximumAbsoluteTimelineDeltaSeconds": round(
            max((abs(as_float(row.get("timelineRealignmentDeltaSeconds"), 0.0)) for row in alignment_rows), default=0.0),
            3,
        ),
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Finalize a muted-source Jianying visual spec with real BGM, ambience, and approved speech."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any


TIMECODE = re.compile(r"(\d\d):(\d\d):(\d\d),(\d\d\d)")


def load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def parse_time(value: str) -> float:
    match = TIMECODE.fullmatch(value.strip())
    if not match:
        raise ValueError(f"Invalid SRT timecode: {value}")
    hours, minutes, seconds, milliseconds = (int(part) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds + milliseconds / 1000.0


def format_time(seconds: float) -> str:
    milliseconds = max(0, round(seconds * 1000))
    hours, milliseconds = divmod(milliseconds, 3_600_000)
    minutes, milliseconds = divmod(milliseconds, 60_000)
    whole_seconds, milliseconds = divmod(milliseconds, 1000)
    return f"{hours:02d}:{minutes:02d}:{whole_seconds:02d},{milliseconds:03d}"


def parse_srt(path: Path) -> list[dict[str, Any]]:
    cues = []
    for block in re.split(r"\n\s*\n", path.read_text(encoding="utf-8-sig").strip()):
        lines = [line.rstrip() for line in block.splitlines()]
        if len(lines) < 3 or " --> " not in lines[1]:
            continue
        left, right = lines[1].split(" --> ", 1)
        cues.append(
            {
                "startSeconds": parse_time(left),
                "endSeconds": parse_time(right),
                "text": "\n".join(lines[2:]).strip(),
                "type": "audience_context",
            }
        )
    return cues


def write_srt(path: Path, cues: list[dict[str, Any]]) -> None:
    blocks = []
    for index, cue in enumerate(sorted(cues, key=lambda row: row["startSeconds"]), start=1):
        blocks.append(
            f"{index}\n{format_time(cue['startSeconds'])} --> {format_time(cue['endSeconds'])}\n{cue['text']}"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")


def media_audio_timing(path: Path) -> dict[str, Any]:
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=index,codec_type,start_time,duration",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f"ffprobe failed for {path}")
    payload = json.loads(proc.stdout)
    streams = [row for row in payload.get("streams") or [] if isinstance(row, dict)]
    audio_streams = [row for row in streams if row.get("codec_type") == "audio"]
    if len(audio_streams) != 1:
        raise RuntimeError(f"{path} must contain exactly one audio stream; found {len(audio_streams)}")
    audio = audio_streams[0]
    return {
        "formatDurationSeconds": float((payload.get("format") or {}).get("duration") or 0.0),
        "audioStartSeconds": float(audio.get("start_time") or 0.0),
        "audioDurationSeconds": float(audio.get("duration") or 0.0),
        "nonAudioStreamCount": sum(row.get("codec_type") != "audio" for row in streams),
    }


def media_duration(path: Path) -> float:
    return float(media_audio_timing(path)["audioDurationSeconds"])


def overlaps(left: dict[str, Any], right: dict[str, Any], padding: float = 0.12) -> bool:
    return (
        float(left["startSeconds"]) < float(right["endSeconds"]) + padding
        and float(left["endSeconds"]) > float(right["startSeconds"]) - padding
    )


def expected_speech_timeline_start(row: dict[str, Any], clips: list[dict[str, Any]]) -> tuple[float, int]:
    source_path = str(row.get("sourcePath") or "")
    source_start = float(row.get("sourceStartSeconds") or 0.0)
    source_end = float(row.get("sourceEndSeconds") or source_start)
    matches = []
    for index, clip in enumerate(clips, start=1):
        if str(clip.get("path") or "") != source_path:
            continue
        clip_start = float(clip.get("sourceStartSeconds") or 0.0)
        clip_end = clip_start + float(clip.get("durationSeconds") or 0.0)
        if clip_start <= source_start + 0.05 and clip_end >= source_end - 0.05:
            matches.append((index, clip))
    if len(matches) != 1:
        raise SystemExit(
            f"Approved speech {row.get('id')} expected one containing visual clip, found {len(matches)}"
        )
    clip_index, clip = matches[0]
    expected = (
        float(clip.get("timelineStartSeconds") or 0.0)
        + source_start
        - float(clip.get("sourceStartSeconds") or 0.0)
    )
    return expected, clip_index


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Finalize a Jianying delivery spec and viewer SRT.")
    parser.add_argument("--visual-spec", type=Path, required=True)
    parser.add_argument("--approved-audio-plan", type=Path, required=True)
    parser.add_argument("--bgm-bed", type=Path, required=True)
    parser.add_argument("--ambience-bed", type=Path, required=True)
    parser.add_argument("--output-spec", type=Path, required=True)
    parser.add_argument("--output-srt", type=Path, required=True)
    parser.add_argument("--output-txt", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--draft-name", default="Travel film final delivery")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    visual_path = args.visual_spec.expanduser().resolve()
    approved_path = args.approved_audio_plan.expanduser().resolve()
    bgm_path = args.bgm_bed.expanduser().resolve()
    ambience_path = args.ambience_bed.expanduser().resolve()
    spec = load(visual_path)
    approved = load(approved_path)
    clips = [row for row in spec.get("clips") or [] if isinstance(row, dict)]
    if not clips:
        raise SystemExit("Visual spec has no clips")
    if any(float(row.get("volume", 0.0) or 0.0) > 0.0001 for row in clips):
        raise SystemExit("Visual spec contains audible source-video clips")
    for path in (bgm_path, ambience_path):
        if not path.is_file() or path.stat().st_size <= 0:
            raise SystemExit(f"Required final audio bed is missing or empty: {path}")

    timeline_duration = max(
        float(row.get("timelineStartSeconds", 0.0) or 0.0)
        + float(row.get("durationSeconds", 0.0) or 0.0)
        for row in clips
    )
    bed_timings = {
        "bgm": media_audio_timing(bgm_path),
        "ambience": media_audio_timing(ambience_path),
    }
    for label, timing in bed_timings.items():
        start = float(timing["audioStartSeconds"])
        duration = float(timing["audioDurationSeconds"])
        if abs(start) > 0.05:
            raise SystemExit(f"{label} audio stream starts at {start:.3f}s instead of zero")
        if abs(duration - timeline_duration) > 0.10:
            raise SystemExit(f"{label} audio duration {duration:.3f}s does not match timeline {timeline_duration:.3f}s")
        if int(timing["nonAudioStreamCount"]) != 0:
            raise SystemExit(f"{label} contains {timing['nonAudioStreamCount']} unexpected non-audio stream(s)")

    subtitle = spec.get("subtitles") if isinstance(spec.get("subtitles"), dict) else {}
    source_srt = Path(str(subtitle.get("path") or "")).expanduser().resolve()
    if not source_srt.is_file():
        raise SystemExit(f"Audience SRT is missing: {source_srt}")
    audience_cues = parse_srt(source_srt)
    speech_rows = [
        row
        for row in approved.get("approvedSpeech") or []
        if isinstance(row, dict) and row.get("approvedForFilm") is True
    ]
    speech_cues = []
    speech_audio = []
    speech_visual_sync_rows = []
    for row in speech_rows:
        asset = Path(str(row.get("assetPath") or "")).expanduser().resolve()
        if not asset.is_file() or asset.stat().st_size <= 0:
            raise SystemExit(f"Approved speech asset is missing: {asset}")
        start = float(row.get("timelineStartSeconds") or 0.0)
        expected_start, clip_index = expected_speech_timeline_start(row, clips)
        if abs(start - expected_start) > 0.05:
            raise SystemExit(
                f"Approved speech {row.get('id')} is stale by {start - expected_start:.3f}s; "
                "realign it against the current visual spec before finalization"
            )
        duration = float(row.get("durationSeconds") or media_duration(asset))
        end = start + duration
        caption_end = min(timeline_duration, max(end, start + min(4.8, max(2.4, len(str(row.get('captionText') or '')) / 7.0))))
        speech_cues.append(
            {
                "startSeconds": start,
                "endSeconds": caption_end,
                "text": str(row.get("captionText") or "").strip(),
                "type": "authentic_speech",
            }
        )
        speech_audio.append(
            {
                "path": str(asset),
                "timelineStartSeconds": round(start, 3),
                "sourceStartSeconds": 0.0,
                "durationSeconds": round(duration, 3),
                "volume": 1.0,
                "fadeInSeconds": min(0.10, duration / 5.0),
                "fadeOutSeconds": min(0.12, duration / 5.0),
                "track": "authentic_speech",
                "role": "authentic_speech",
                "approvalId": row.get("id"),
            }
        )
        speech_visual_sync_rows.append(
            {
                "id": row.get("id"),
                "visualClipIndex": clip_index,
                "timelineStartSeconds": round(start, 3),
                "expectedTimelineStartSeconds": round(expected_start, 3),
                "deltaSeconds": round(start - expected_start, 6),
            }
        )

    retained_audience = [
        cue for cue in audience_cues if not any(overlaps(cue, speech) for speech in speech_cues)
    ]
    final_cues = sorted([*retained_audience, *speech_cues], key=lambda row: row["startSeconds"])
    output_srt = args.output_srt.expanduser().resolve()
    write_srt(output_srt, final_cues)
    output_txt = args.output_txt.expanduser().resolve()
    output_txt.parent.mkdir(parents=True, exist_ok=True)
    output_txt.write_text("\n".join(cue["text"].replace("\n", " ") for cue in final_cues) + "\n", encoding="utf-8")

    final_spec = dict(spec)
    final_spec.update(
        {
            "status": "final_jianying_spec_ready_for_native_build",
            "draftName": args.draft_name,
            "audio": [
                {
                    "path": str(bgm_path),
                    "timelineStartSeconds": 0.0,
                    "sourceStartSeconds": 0.0,
                    "durationSeconds": round(timeline_duration, 3),
                    "volume": 1.0,
                    "fadeInSeconds": 0.6,
                    "fadeOutSeconds": 3.0,
                    "track": "bgm_master",
                    "role": "bgm",
                },
                {
                    "path": str(ambience_path),
                    "timelineStartSeconds": 0.0,
                    "sourceStartSeconds": 0.0,
                    "durationSeconds": round(timeline_duration, 3),
                    "volume": 1.0,
                    "fadeInSeconds": 0.3,
                    "fadeOutSeconds": 1.0,
                    "track": "natural_ambience_master",
                    "role": "natural_ambience",
                },
                *speech_audio,
            ],
            "subtitles": {**subtitle, "path": str(output_srt), "track": "viewer_subtitles_v3"},
            "viewerTextArtifacts": {
                "subtitlePath": str(output_srt),
                "textPath": str(output_txt),
                "audienceFacingOnly": True,
            },
            "tts": {"enabled": False},
        }
    )
    policy = dict(final_spec.get("editorialPolicy") or {})
    policy.update(
        {
            "deliveryMode": "real_bgm_plus_approved_authentic_speech_and_ambience",
            "sourceAudioMuted": True,
            "generatedVoiceoverForbidden": True,
            "ttsForbidden": True,
            "placeholderToneForbidden": True,
            "approvedAuthenticSpeechCount": len(speech_audio),
            "audienceCaptionCount": len(final_cues),
        }
    )
    final_spec["editorialPolicy"] = policy
    output_spec = args.output_spec.expanduser().resolve()
    write_json(output_spec, final_spec)
    report = {
        "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": "passed_final_jianying_spec_assembly",
        "visualSpec": str(visual_path),
        "outputSpec": str(output_spec),
        "summary": {
            "timelineDurationSeconds": round(timeline_duration, 3),
            "videoClipCount": len(clips),
            "audioRowCount": len(final_spec["audio"]),
            "approvedSpeechCount": len(speech_audio),
            "originalAudienceCaptionCount": len(audience_cues),
            "removedCaptionCollisionCount": len(audience_cues) - len(retained_audience),
            "finalCaptionCount": len(final_cues),
            "sourceVideoAudibleCount": 0,
            "speechVisualSyncValidatedCount": len(speech_visual_sync_rows),
            "maximumAbsoluteSpeechVisualSyncDeltaSeconds": round(
                max((abs(float(row["deltaSeconds"])) for row in speech_visual_sync_rows), default=0.0),
                6,
            ),
        },
        "speechVisualSync": speech_visual_sync_rows,
        "audioBedTiming": bed_timings,
    }
    write_json(args.report.expanduser().resolve(), report)
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

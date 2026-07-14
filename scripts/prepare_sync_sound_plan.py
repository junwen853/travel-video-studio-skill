#!/usr/bin/env python3
"""Find authentic camera speech and plan source-audio retention plus BGM ducking."""

from __future__ import annotations

import argparse
import array
import json
import math
import re
import shutil
import statistics
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


SAMPLE_RATE = 16000
FRAME_SECONDS = 0.03


def load_json(path: Path | None) -> Any | None:
    if not path or not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    position = (len(ordered) - 1) * max(0.0, min(1.0, fraction))
    low = math.floor(position)
    high = math.ceil(position)
    if low == high:
        return ordered[low]
    return ordered[low] * (high - position) + ordered[high] * (position - low)


def media_rows(media_index: dict[str, Any]) -> list[dict[str, Any]]:
    rows = media_index.get("files") if isinstance(media_index.get("files"), list) else []
    return [row for row in rows if isinstance(row, dict) and row.get("kind") == "video" and row.get("path")]


def camera_lookup(multicamera: dict[str, Any]) -> dict[str, dict[str, Any]]:
    lookup: dict[str, dict[str, Any]] = {}
    rows = multicamera.get("sourceRows") if isinstance(multicamera.get("sourceRows"), list) else []
    for row in rows:
        if not isinstance(row, dict):
            continue
        for key in ("sourcePath", "sourceName", "fileId"):
            value = str(row.get(key) or "")
            if value:
                lookup[value] = row
    return lookup


def camera_row(media: dict[str, Any], lookup: dict[str, dict[str, Any]]) -> dict[str, Any]:
    path = str(media.get("path") or "")
    name = str(media.get("name") or Path(path).name)
    return lookup.get(path) or lookup.get(name) or lookup.get(str(media.get("fileId") or "")) or {}


def probe_audio(path: Path) -> dict[str, Any]:
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=index,codec_type,codec_name,channels,sample_rate",
            "-of",
            "json",
            str(path),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return {}
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {}
    audio = [row for row in payload.get("streams") or [] if row.get("codec_type") == "audio"]
    return {
        "durationSeconds": as_float((payload.get("format") or {}).get("duration")),
        "audioStreamCount": len(audio),
        "audioStreams": audio,
    }


def pcm_frame_features(frame_bytes: bytes) -> dict[str, float]:
    values = array.array("h")
    values.frombytes(frame_bytes)
    if sys.byteorder != "little":
        values.byteswap()
    if not values:
        return {"db": -160.0, "zcr": 0.0, "difference": 0.0}
    rms = math.sqrt(sum(value * value for value in values) / len(values)) / 32768.0
    db = 20.0 * math.log10(max(rms, 1e-8))
    zero_crossings = sum(1 for left, right in zip(values, values[1:]) if (left < 0 <= right) or (right < 0 <= left))
    zcr = zero_crossings / max(1, len(values) - 1)
    difference = (
        sum(abs(right - left) for left, right in zip(values, values[1:]))
        / max(1, len(values) - 1)
        / 32768.0
    )
    return {"db": db, "zcr": zcr, "difference": difference}


def decode_audio_features(path: Path) -> tuple[list[dict[str, float]], int]:
    proc = subprocess.Popen(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(SAMPLE_RATE),
            "-f",
            "s16le",
            "-",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    if proc.stdout is None:
        proc.kill()
        return [], 0
    samples_per_frame = max(1, round(SAMPLE_RATE * FRAME_SECONDS))
    bytes_per_frame = samples_per_frame * 2
    pending = bytearray()
    features: list[dict[str, float]] = []
    decoded_samples = 0
    while True:
        chunk = proc.stdout.read(64 * 1024)
        if not chunk:
            break
        pending.extend(chunk)
        complete_bytes = len(pending) - (len(pending) % bytes_per_frame)
        for offset in range(0, complete_bytes, bytes_per_frame):
            features.append(pcm_frame_features(bytes(pending[offset : offset + bytes_per_frame])))
            decoded_samples += samples_per_frame
        if complete_bytes:
            del pending[:complete_bytes]
    proc.wait()
    if proc.returncode != 0:
        return [], 0
    return features, decoded_samples


def merge_activity(active: list[bool], merge_gap_seconds: float, min_segment_seconds: float) -> list[tuple[float, float]]:
    if not active:
        return []
    gap_frames = max(1, round(merge_gap_seconds / FRAME_SECONDS))
    filled = list(active)
    index = 0
    while index < len(filled):
        if filled[index]:
            index += 1
            continue
        start = index
        while index < len(filled) and not filled[index]:
            index += 1
        if start > 0 and index < len(filled) and index - start <= gap_frames:
            for cursor in range(start, index):
                filled[cursor] = True
    segments = []
    index = 0
    while index < len(filled):
        if not filled[index]:
            index += 1
            continue
        start = index
        while index < len(filled) and filled[index]:
            index += 1
        end = index
        if (end - start) * FRAME_SECONDS >= min_segment_seconds:
            segments.append((start * FRAME_SECONDS, end * FRAME_SECONDS))
    return segments


def parse_srt(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8", errors="replace")
    pattern = re.compile(
        r"(?P<start>\d{2}:\d{2}:\d{2}[,.]\d{3})\s*-->\s*(?P<end>\d{2}:\d{2}:\d{2}[,.]\d{3})\s*\n(?P<text>.*?)(?=\n\s*\n|\Z)",
        re.DOTALL,
    )

    def seconds(value: str) -> float:
        hours, minutes, tail = value.replace(",", ".").split(":")
        return int(hours) * 3600 + int(minutes) * 60 + float(tail)

    rows = []
    for match in pattern.finditer(text):
        caption = re.sub(r"\s+", " ", match.group("text")).strip()
        if caption:
            rows.append(
                {
                    "startSeconds": round(seconds(match.group("start")), 3),
                    "endSeconds": round(seconds(match.group("end")), 3),
                    "text": caption,
                }
            )
    return rows


def parse_whisper_json(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    segments = payload.get("segments") if isinstance(payload, dict) else None
    if not isinstance(segments, list):
        return []
    rows = []
    for segment in segments:
        if not isinstance(segment, dict):
            continue
        start = as_float(segment.get("start"), -1.0)
        end = as_float(segment.get("end"), -1.0)
        no_speech = as_float(segment.get("no_speech_prob"), 1.0)
        avg_logprob = as_float(segment.get("avg_logprob"), -10.0)
        text = re.sub(r"\s+", " ", str(segment.get("text") or "")).strip()
        if start < 0 or end <= start or no_speech > 0.78:
            continue
        rows.append(
            {
                "startSeconds": round(start, 3),
                "endSeconds": round(end, 3),
                "text": "",
                "rawTranscript": text,
                "captionTextApproved": False,
                "transcriptAvgLogprob": round(avg_logprob, 4),
                "transcriptNoSpeechProbability": round(no_speech, 4),
            }
        )
    if not rows:
        return []
    median_logprob = statistics.median(float(row["transcriptAvgLogprob"]) for row in rows)
    individually_plausible = [
        row
        for row in rows
        if row.get("rawTranscript")
        and float(row["transcriptAvgLogprob"]) >= -0.62
        and float(row["transcriptNoSpeechProbability"]) <= 0.32
    ]
    plausible_ratio = len(individually_plausible) / len(rows)
    file_quality_approved = median_logprob >= -0.58 and plausible_ratio >= 0.55
    for row in rows:
        approved = file_quality_approved and row in individually_plausible
        row["captionTextApproved"] = approved
        row["text"] = row["rawTranscript"] if approved else ""
        row["transcriptFileQualityApproved"] = file_quality_approved
        row["transcriptFileMedianLogprob"] = round(median_logprob, 4)
        row["transcriptFilePlausibleSegmentRatio"] = round(plausible_ratio, 4)
    return rows


def interval_union_seconds(rows: list[dict[str, Any]]) -> float:
    intervals = sorted(
        (
            float(row.get("startSeconds") or 0.0),
            float(row.get("endSeconds") or 0.0),
        )
        for row in rows
        if float(row.get("endSeconds") or 0.0) > float(row.get("startSeconds") or 0.0)
    )
    total = 0.0
    cursor_start = None
    cursor_end = None
    for start, end in intervals:
        if cursor_start is None:
            cursor_start, cursor_end = start, end
        elif start <= float(cursor_end):
            cursor_end = max(float(cursor_end), end)
        else:
            total += float(cursor_end) - float(cursor_start)
            cursor_start, cursor_end = start, end
    if cursor_start is not None:
        total += float(cursor_end) - float(cursor_start)
    return total


def sidecar_rows(path: Path, transcript_dir: Path | None) -> tuple[list[dict[str, Any]], str | None, str | None]:
    candidates: list[tuple[Path, str]] = []
    if transcript_dir:
        candidates.extend(
            [
                (transcript_dir / f"{path.stem}.json", "whisper_json"),
                (transcript_dir / f"{path.stem}.whisper.json", "whisper_json"),
                (transcript_dir / f"{path.stem}.srt", "approved_srt"),
            ]
        )
    candidates.extend(
        [
            (path.with_suffix(".json"), "whisper_json"),
            (path.with_name(f"{path.stem}.whisper.json"), "whisper_json"),
            (path.with_suffix(".srt"), "approved_srt"),
            (path.with_name(f"{path.stem}.whisper.srt"), "approved_srt"),
        ]
    )
    for candidate, kind in candidates:
        if kind == "whisper_json":
            rows = parse_whisper_json(candidate)
        else:
            rows = [
                {**row, "captionTextApproved": True, "rawTranscript": row.get("text") or ""}
                for row in parse_srt(candidate)
            ]
        if rows:
            return rows, str(candidate), kind
    return [], None, None


def analyze_speech(path: Path, transcript_dir: Path | None, args: argparse.Namespace) -> dict[str, Any]:
    probe = probe_audio(path)
    if not probe.get("audioStreamCount"):
        return {
            "sourcePath": str(path),
            **probe,
            "speechCandidateDetected": False,
            "speechSegments": [],
            "reason": "no_audio_stream",
        }
    sidecar, sidecar_path, sidecar_kind = sidecar_rows(path, transcript_dir)
    features, decoded_sample_count = decode_audio_features(path)
    db_values = [row["db"] for row in features]
    noise_floor = percentile(db_values, 0.20) if db_values else -80.0
    active_threshold = max(args.absolute_activity_db, noise_floor + args.noise_margin_db)
    active = [
        row["db"] >= active_threshold
        and args.min_zcr <= row["zcr"] <= args.max_zcr
        and row["difference"] >= args.min_difference
        for row in features
    ]
    segments = merge_activity(active, args.merge_gap_seconds, args.min_segment_seconds)
    duration = as_float(probe.get("durationSeconds"))
    rows = []
    if sidecar:
        rows = [
            {
                "startSeconds": max(0.0, row["startSeconds"] - args.pad_seconds),
                "endSeconds": min(duration, row["endSeconds"] + args.pad_seconds),
                "durationSeconds": round(min(duration, row["endSeconds"] + args.pad_seconds) - max(0.0, row["startSeconds"] - args.pad_seconds), 3),
                "transcript": row.get("text") or "",
                "rawTranscript": row.get("rawTranscript") or row.get("text") or "",
                "captionTextApproved": bool(row.get("captionTextApproved")),
                "confidence": "high" if sidecar_kind == "approved_srt" else "medium",
                "evidence": "approved_local_srt" if sidecar_kind == "approved_srt" else "local_whisper_timing_json",
                **(
                    {"transcriptAvgLogprob": row.get("transcriptAvgLogprob"), "transcriptNoSpeechProbability": row.get("transcriptNoSpeechProbability")}
                    if sidecar_kind == "whisper_json"
                    else {}
                ),
            }
            for row in sidecar
            if row["endSeconds"] > row["startSeconds"]
        ]
    else:
        for start, end in segments:
            segment_duration = end - start
            if segment_duration > args.max_segment_seconds:
                cursor = start
                while cursor < end:
                    split_end = min(end, cursor + args.max_segment_seconds)
                    rows.append((cursor, split_end))
                    cursor = split_end
            else:
                rows.append((start, end))
        rows = [
            {
                "startSeconds": round(max(0.0, start - args.pad_seconds), 3),
                "endSeconds": round(min(duration, end + args.pad_seconds), 3),
                "durationSeconds": round(min(duration, end + args.pad_seconds) - max(0.0, start - args.pad_seconds), 3),
                "transcript": "",
                "rawTranscript": "",
                "captionTextApproved": False,
                "confidence": "medium",
                "evidence": "local_energy_cadence_vad",
            }
            for start, end in rows
        ]
    active_seconds = interval_union_seconds(rows)
    active_ratio = active_seconds / duration if duration else 0.0
    # Continuous loud clips are usually traffic/wind. Keep them as review candidates, not dialogue.
    speech_candidate = bool(rows) and active_ratio <= args.max_speech_ratio
    if sidecar:
        speech_candidate = bool(rows)
    if not speech_candidate and not sidecar:
        rows = []
    return {
        "sourcePath": str(path),
        **probe,
        "decodedAudioSeconds": round(decoded_sample_count / SAMPLE_RATE, 3),
        "noiseFloorDb": round(noise_floor, 3),
        "activityThresholdDb": round(active_threshold, 3),
        "activeSpeechSeconds": round(active_seconds, 3),
        "activeSpeechRatio": round(active_ratio if rows else 0.0, 4),
        "speechCandidateDetected": speech_candidate,
        "speechSegmentCount": len(rows),
        "speechSegments": rows,
        "transcriptSidecar": sidecar_path,
        "transcriptSidecarType": sidecar_kind,
        "transcriptTimingAvailable": bool(sidecar),
        "transcriptAvailable": any(row.get("captionTextApproved") for row in rows),
        "captionReviewRequired": bool(rows) and not all(row.get("captionTextApproved") for row in rows),
    }


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Authentic Sync-Sound Plan",
        "",
        f"Status: `{report['status']}`",
        "",
        "## Summary",
        "",
        "```json",
        json.dumps(report["summary"], ensure_ascii=False, indent=2),
        "```",
        "",
        "## Retained Speech Candidates",
    ]
    rows = [row for row in report.get("clipRows") or [] if row.get("speechCandidateDetected")]
    if not rows:
        lines.append("- None.")
    for row in rows:
        lines.append(f"- `{row['sourcePath']}`: {row['speechSegmentCount']} segments")
        for segment in row.get("speechSegments") or []:
            lines.append(
                f"  - `{segment['startSeconds']:.2f}-{segment['endSeconds']:.2f}s`: "
                f"keep A1 sync speech, duck A3 to -25 dB, confidence `{segment['confidence']}`, "
                f"caption approved `{bool(segment.get('captionTextApproved'))}`"
            )
    lines.extend(
        [
            "",
            "## Mix Contract",
            "",
            "- Keep authentic on-camera speech only; generated voiceover/TTS remains disabled.",
            "- Duck the A3 music bed under retained speech, with 350 ms attack and 700 ms release.",
            "- Mute wind, handling noise, drone audio, dashcam noise, and non-story camera speech.",
            "- Derive audience-facing SRT/TXT from approved spoken segments; never expose workflow status to viewers.",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    project_dir = Path(args.project_dir).expanduser().resolve()
    media_index_path = Path(args.media_index).expanduser().resolve() if args.media_index else project_dir / "media_index.json"
    multicamera_path = (
        Path(args.multicamera_plan).expanduser().resolve()
        if args.multicamera_plan
        else project_dir / "multicamera_intake_plan" / "multicamera_intake_plan.json"
    )
    transcript_dir = Path(args.transcript_dir).expanduser().resolve() if args.transcript_dir else None
    media_index = load_json(media_index_path) or {}
    multicamera = load_json(multicamera_path) or {}
    lookup = camera_lookup(multicamera)
    rows = []
    for media in media_rows(media_index):
        camera = camera_row(media, lookup)
        family = str(camera.get("deviceFamily") or media.get("deviceFamily") or "")
        if family not in {"action_camera", "phone"} and not args.scan_all_video:
            continue
        source = Path(str(media.get("path"))).expanduser()
        if not source.exists():
            continue
        row = analyze_speech(source.resolve(), transcript_dir, args)
        row.update(
            {
                "fileId": media.get("fileId"),
                "sourceName": media.get("name") or source.name,
                "deviceFamily": family or "unknown_camera",
                "deviceModel": camera.get("deviceModel") or media.get("deviceModel"),
                "sourceAudioDecision": (
                    "retain_only_listed_authentic_speech_segments"
                    if row.get("speechCandidateDetected")
                    else "mute_source_audio_unless_editor_proves_story_ambience"
                ),
            }
        )
        rows.append(row)
    speech_rows = [row for row in rows if row.get("speechCandidateDetected")]
    segments = [segment for row in speech_rows for segment in row.get("speechSegments") or []]
    blockers = []
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        blockers.append("ffmpeg and ffprobe are required for local sync-sound analysis")
    status = "blocked" if blockers else "ready_with_authentic_sync_sound_plan"
    return {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "projectDir": str(project_dir),
        "summary": {
            "eligibleClipCount": len(rows),
            "speechCandidateClipCount": len(speech_rows),
            "speechSegmentCount": len(segments),
            "transcribedSpeechSegmentCount": sum(1 for row in speech_rows for segment in row.get("speechSegments") or [] if segment.get("transcript")),
            "captionApprovedSegmentCount": sum(
                1
                for row in speech_rows
                for segment in row.get("speechSegments") or []
                if segment.get("captionTextApproved")
            ),
            "captionReviewRequiredSegmentCount": sum(
                1
                for row in speech_rows
                for segment in row.get("speechSegments") or []
                if not segment.get("captionTextApproved")
            ),
            "generatedVoiceoverAllowed": False,
            "bgmDuckingRequired": bool(segments),
            "sourceFootageModified": False,
        },
        "mixPolicy": {
            "mode": "authentic_sync_speech_plus_bgm_no_generated_voiceover",
            "sourceSpeechTrack": "A1",
            "generatedVoiceoverTrack": "A2_disabled",
            "bgmTrack": "A3",
            "bgmTargetDbOutsideSpeech": -17.0,
            "bgmTargetDbUnderSpeech": -25.0,
            "duckAttackSeconds": 0.35,
            "duckReleaseSeconds": 0.7,
            "captionPolicy": "audience-facing SRT/TXT derived from approved authentic speech",
        },
        "clipRows": rows,
        "blockers": blockers,
        "warnings": [] if rows else ["No Action-camera or phone clips were available for sync-sound analysis."],
        "safety": {
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
            "writesResolve": False,
            "queuesRender": False,
            "externalCloudCalls": False,
            "downloadsModels": False,
            "generatesVoiceover": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Detect authentic camera speech and prepare A1/A3 mix decisions.")
    parser.add_argument("--project-dir", required=True)
    parser.add_argument("--media-index")
    parser.add_argument("--multicamera-plan")
    parser.add_argument("--transcript-dir")
    parser.add_argument("--output-dir")
    parser.add_argument("--scan-all-video", action="store_true")
    parser.add_argument("--absolute-activity-db", type=float, default=-44.0)
    parser.add_argument("--noise-margin-db", type=float, default=9.0)
    parser.add_argument("--min-zcr", type=float, default=0.012)
    parser.add_argument("--max-zcr", type=float, default=0.38)
    parser.add_argument("--min-difference", type=float, default=0.002)
    parser.add_argument("--merge-gap-seconds", type=float, default=0.42)
    parser.add_argument("--min-segment-seconds", type=float, default=0.75)
    parser.add_argument("--max-segment-seconds", type=float, default=28.0)
    parser.add_argument("--max-speech-ratio", type=float, default=0.72)
    parser.add_argument("--pad-seconds", type=float, default=0.35)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    project_dir = Path(args.project_dir).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else project_dir / "sync_sound_plan"
    report = build_report(args)
    write_json(output_dir / "sync_sound_plan.json", report)
    write_markdown(output_dir / "sync_sound_plan.md", report)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

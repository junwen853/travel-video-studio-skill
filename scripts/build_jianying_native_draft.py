#!/usr/bin/env python3
"""Build a Jianying-native draft from an explicit edit specification."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import math
import os
import plistlib
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


ENGINE_PACKAGE = "pyJianYingDraft"
VERIFIED_ENGINE_VERSION = "0.3.0"
DEFAULT_APP_PATH = Path("/Applications/VideoFusion-macOS.app")
DEFAULT_NEW_VERSION = "139.0.0"
SRT_TIMING_RE = re.compile(
    r"(?P<start>\d{2}:\d{2}:\d{2}[,.]\d{3})\s*-->\s*(?P<end>\d{2}:\d{2}:\d{2}[,.]\d{3})"
)
DEFAULT_MUTED_SOURCE_AUDIO_CLASSIFICATIONS = {
    "action4_pure_scenic",
    "drone_pure_scenic",
    "generated_graphic_or_title",
    "in_car_outward_dashboard_view",
    "in_car_outward_horgos_arrival",
}


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def as_float(value: Any, default: float | None = None) -> float | None:
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def seconds_text(value: float) -> str:
    return f"{float(value):.6f}s"


def resolve_timeline_start(
    row: dict[str, Any],
    *,
    index: int,
    requested_start: float,
    sequential_cursor: float,
    snap_tolerance: float,
) -> tuple[float, bool, bool]:
    preserve_timeline_gap = bool(row.get("preserveTimelineGap"))
    timeline_start_snapped = (
        index > 1
        and not preserve_timeline_gap
        and snap_tolerance > 0
        and abs(requested_start - sequential_cursor) <= snap_tolerance
    )
    target_start = sequential_cursor if timeline_start_snapped else requested_start
    return target_start, timeline_start_snapped, preserve_timeline_gap


def run_ffprobe(path: Path) -> dict[str, Any]:
    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=index,codec_type,codec_name,width,height,avg_frame_rate,duration",
        "-of",
        "json",
        str(path),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return {"passed": False, "command": command, "error": str(exc)}
    try:
        payload = json.loads(result.stdout) if result.stdout.strip() else {}
    except json.JSONDecodeError:
        payload = {}
    format_duration = as_float((payload.get("format") or {}).get("duration"), 0.0) or 0.0
    streams = payload.get("streams") or []
    video_streams = [row for row in streams if row.get("codec_type") == "video"]
    timed_video_streams = [
        row
        for row in video_streams
        if str(row.get("avg_frame_rate") or "0/0") != "0/0" and (as_float(row.get("duration"), 0.0) or 0.0) > 0
    ]
    primary_video = max(
        timed_video_streams or video_streams,
        key=lambda row: int(row.get("width") or 0) * int(row.get("height") or 0),
        default=None,
    )
    video_duration = as_float((primary_video or {}).get("duration"), 0.0) or 0.0
    audio_durations = [
        as_float(row.get("duration"), 0.0) or 0.0
        for row in streams
        if row.get("codec_type") == "audio"
    ]
    audio_duration = max(audio_durations, default=0.0)
    duration = video_duration or audio_duration or format_duration
    return {
        "passed": result.returncode == 0 and duration > 0,
        "command": command,
        "returncode": result.returncode,
        "durationSeconds": duration,
        "formatDurationSeconds": format_duration,
        "videoDurationSeconds": video_duration,
        "audioDurationSeconds": audio_duration,
        "primaryVideoStreamIndex": (primary_video or {}).get("index"),
        "durationSource": "primary_video_stream" if video_duration else "audio_stream" if audio_duration else "format",
        "streams": streams,
        "stderr": result.stderr.strip()[:2000],
    }


def installed_app_version(app_path: Path) -> str | None:
    info_path = app_path / "Contents" / "Info.plist"
    if not info_path.exists():
        return None
    try:
        payload = plistlib.loads(info_path.read_bytes())
    except Exception:  # noqa: BLE001
        return None
    return str(payload.get("CFBundleShortVersionString") or payload.get("CFBundleVersion") or "") or None


def load_engine(allow_unverified: bool) -> tuple[Any, str]:
    try:
        import pyJianYingDraft as draft  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "pyJianYingDraft is not installed. Run this script with the isolated Jianying runtime prepared by "
            "prepare_capcut_jianying_tooling_bootstrap.py."
        ) from exc
    version = importlib.metadata.version(ENGINE_PACKAGE)
    if version != VERIFIED_ENGINE_VERSION and not allow_unverified:
        raise RuntimeError(
            f"Unverified {ENGINE_PACKAGE} version {version}; expected {VERIFIED_ENGINE_VERSION}. "
            "Pass --allow-unverified-engine only after a fresh native-draft roundtrip test."
        )
    return draft, version


def enum_value(enum_type: Any, name: str, field: str) -> Any:
    text = str(name or "").strip()
    if not text:
        raise ValueError(f"{field} name is empty")
    try:
        return enum_type.from_name(text)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Unknown {field}: {text}") from exc


def native_asset(
    enum_type: Any,
    name: str,
    field: str,
    *,
    allow_vip_assets: bool,
    audit_rows: list[dict[str, Any]],
) -> Any:
    member = enum_value(enum_type, name, field)
    meta = member.value
    resolved_name = str(getattr(meta, "name", None) or getattr(meta, "title", None) or name)
    row = {
        "type": field,
        "requestedName": str(name),
        "resolvedName": resolved_name,
        "isVip": bool(getattr(meta, "is_vip", False)),
        "resourceId": str(getattr(meta, "resource_id", "") or ""),
    }
    audit_rows.append(row)
    if row["isVip"] and not allow_vip_assets:
        raise ValueError(
            f"VIP {field} '{resolved_name}' is blocked by the free-delivery policy. "
            "Choose a free native asset or pass --allow-vip-assets only when the editor account entitlement is known."
        )
    return member


def source_path(row: dict[str, Any], field: str = "path") -> Path:
    value = row.get(field)
    if not value:
        raise ValueError(f"Missing {field}")
    path = Path(str(value)).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def unique_copy(source: Path, target_dir: Path, prefix: str) -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    clean_name = re.sub(r"[^A-Za-z0-9._-]+", "_", source.name).strip("_") or "media"
    target = target_dir / f"{prefix}_{clean_name}"
    suffix = 2
    while target.exists():
        target = target_dir / f"{prefix}_{suffix}_{clean_name}"
        suffix += 1
    shutil.copy2(source, target)
    return target


def parse_srt(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    text = path.read_text(encoding="utf-8", errors="ignore")
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        timing = next((SRT_TIMING_RE.search(line) for line in lines if "-->" in line), None)
        body = [line for line in lines if "-->" not in line and not line.isdigit()]
        caption = " ".join(body).strip()
        if not caption:
            continue
        rows.append(
            {
                "index": len(rows) + 1,
                "start": timing.group("start").replace(",", ".") if timing else None,
                "end": timing.group("end").replace(",", ".") if timing else None,
                "text": caption,
            }
        )
    return rows


def srt_timestamp_seconds(value: str | None) -> float | None:
    if not value:
        return None
    try:
        hours, minutes, seconds = value.replace(",", ".").split(":")
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    except (TypeError, ValueError):
        return None


def interval_overlap_seconds(left_start: float, left_end: float, right_start: float, right_end: float) -> float:
    return max(0.0, min(left_end, right_end) - max(left_start, right_start))


def interval_union_duration(intervals: list[tuple[float, float]]) -> float:
    merged: list[list[float]] = []
    for start, end in sorted(intervals):
        if end <= start:
            continue
        if not merged or start > merged[-1][1]:
            merged.append([start, end])
        else:
            merged[-1][1] = max(merged[-1][1], end)
    return sum(end - start for start, end in merged)


def uncovered_intervals(
    start: float,
    end: float,
    coverage: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    clipped = sorted(
        (max(start, row_start), min(end, row_end))
        for row_start, row_end in coverage
        if row_end > start and row_start < end
    )
    gaps: list[tuple[float, float]] = []
    cursor = start
    for row_start, row_end in clipped:
        if row_end <= row_start:
            continue
        if row_start > cursor:
            gaps.append((cursor, row_start))
        cursor = max(cursor, row_end)
    if cursor < end:
        gaps.append((cursor, end))
    return gaps


def collect_track_names(spec: dict[str, Any]) -> dict[str, list[str]]:
    names: dict[str, list[str]] = {"audio": [], "video": [], "effect": [], "filter": [], "text": []}

    def add(kind: str, name: str) -> None:
        if name not in names[kind]:
            names[kind].append(name)

    for row in spec.get("clips") or []:
        if isinstance(row, dict):
            add("video", str(row.get("track") or "main_video"))
    for row in spec.get("audio") or []:
        if isinstance(row, dict):
            add("audio", str(row.get("track") or "bgm"))
    for row in spec.get("timelineEffects") or []:
        if isinstance(row, dict):
            add("effect", str(row.get("track") or "timeline_effects"))
    for row in spec.get("textOverlays") or []:
        if isinstance(row, dict) and str(row.get("text") or "").strip():
            add("text", str(row.get("track") or "chapter_titles"))
    subtitle = spec.get("subtitles") if isinstance(spec.get("subtitles"), dict) else {}
    if subtitle.get("path"):
        add("text", str(subtitle.get("track") or "viewer_subtitles"))
    return names


def jianying_story_contract(spec: dict[str, Any], clips: list[dict[str, Any]]) -> dict[str, Any]:
    policy = spec.get("editorialPolicy") if isinstance(spec.get("editorialPolicy"), dict) else {}
    if not policy:
        return {
            "status": "not_requested",
            "policy": {},
            "summary": {"motionAccentCount": 0, "motionAccentShare": 0.0},
            "blockers": [],
            "warnings": ["No editorialPolicy was supplied; native draft construction will enforce structure but not story-profile intent."],
        }

    blockers: list[str] = []
    warnings: list[str] = []
    profile = str(policy.get("profile") or "").strip().lower()
    visual_boundaries = max(0, len(clips) - 1)
    transition_rows: list[dict[str, Any]] = []
    motion_rows: list[dict[str, Any]] = []
    clip_timeline_rows: list[dict[str, Any]] = []
    sequential_cursor = 0.0
    for clip_index, clip in enumerate(clips):
        start = float(as_float(clip.get("timelineStartSeconds"), sequential_cursor) or 0.0)
        duration = float(as_float(clip.get("durationSeconds"), 0.0) or 0.0)
        clip_timeline_rows.append({"index": clip_index, "start": start, "end": start + duration, "clip": clip})
        sequential_cursor = max(sequential_cursor, start + duration)
        transition = clip.get("transitionAfter") if isinstance(clip.get("transitionAfter"), dict) else None
        if not transition:
            continue
        row = {**transition, "boundaryIndex": clip_index}
        transition_rows.append(row)
        if transition.get("motionAccent") is True:
            motion_rows.append(row)

    audible_clip_rows = [
        row
        for row in clip_timeline_rows
        if float(as_float(row["clip"].get("volume"), 1.0) or 0.0) > 0.0001
    ]
    muted_clip_rows = [row for row in clip_timeline_rows if row not in audible_clip_rows]
    source_audio_violations: list[dict[str, Any]] = []
    allowed_muted_classifications = {
        str(value).strip().lower()
        for value in (
            policy.get("allowedMutedSourceAudioClassifications")
            or DEFAULT_MUTED_SOURCE_AUDIO_CLASSIFICATIONS
        )
        if str(value).strip()
    }
    preserve_source_audio = policy.get("preserveOriginalSourceAudioByDefault") is True
    require_speech_audio = policy.get("faceToCameraOriginalAudioRequired") is True
    if preserve_source_audio or require_speech_audio:
        for row in clip_timeline_rows:
            clip = row["clip"]
            classification = str(clip.get("sourceAudioClassification") or "").strip().lower()
            audible = row in audible_clip_rows
            speech_evidence = bool(clip.get("sourceSpeechEvidence")) or classification == "authentic_source_speech"
            if speech_evidence and not audible:
                source_audio_violations.append(
                    {
                        "clipIndex": int(row["index"]) + 1,
                        "classification": classification,
                        "reason": "speech_or_face_to_camera_source_audio_was_muted",
                    }
                )
            if preserve_source_audio and not audible and classification not in allowed_muted_classifications:
                source_audio_violations.append(
                    {
                        "clipIndex": int(row["index"]) + 1,
                        "classification": classification or "missing",
                        "reason": "muted_without_an_allowed_pure_scenic_or_outward_view_classification",
                    }
                )
        if source_audio_violations:
            preview = ", ".join(
                f"{row['clipIndex']}:{row['reason']}" for row in source_audio_violations[:12]
            )
            blockers.append(f"Original-source-audio policy violations: {preview}")

    required_muted_prefixes: list[str] = []
    if policy.get("droneOriginalAudioMuted") is True:
        required_muted_prefixes.append("drone")
    if policy.get("pureScenicAction4OriginalAudioMuted") is True:
        required_muted_prefixes.append("action4_pure_scenic")
    if policy.get("inCarOutwardOriginalAudioMuted") is True:
        required_muted_prefixes.append("in_car_outward")
    incorrectly_audible_muted_classes: list[dict[str, Any]] = []
    for row in audible_clip_rows:
        classification = str(row["clip"].get("sourceAudioClassification") or "").strip().lower()
        if any(classification.startswith(prefix) for prefix in required_muted_prefixes):
            incorrectly_audible_muted_classes.append(
                {
                    "clipIndex": int(row["index"]) + 1,
                    "classification": classification,
                }
            )
    if incorrectly_audible_muted_classes:
        preview = ", ".join(
            f"{row['clipIndex']}:{row['classification']}" for row in incorrectly_audible_muted_classes[:12]
        )
        blockers.append(f"Pure-scenic/outward-view source audio must be muted: {preview}")

    bgm_rows = [
        row
        for row in (spec.get("audio") or [])
        if isinstance(row, dict) and str(row.get("role") or "bgm").strip().lower() == "bgm"
    ]
    high_volume_source_overlaps: list[dict[str, Any]] = []
    forbidden_bgm_overlaps: list[dict[str, Any]] = []
    low_bed_maximum = float(as_float(policy.get("peopleAndWalkingLowBedMaximumVolume"), 0.06) or 0.06)
    for audio_index, audio in enumerate(bgm_rows, start=1):
        start = float(as_float(audio.get("timelineStartSeconds"), 0.0) or 0.0)
        end = start + float(as_float(audio.get("durationSeconds"), 0.0) or 0.0)
        volume = float(as_float(audio.get("volume"), 0.35) or 0.0)
        if end <= start:
            blockers.append(f"BGM row {audio_index} has an invalid timeline range")
            continue
        if not str(audio.get("sceneType") or "").strip():
            warnings.append(f"BGM row {audio_index} has no sceneType evidence")
        for clip_row in clip_timeline_rows:
            overlap = interval_overlap_seconds(start, end, clip_row["start"], clip_row["end"])
            if overlap <= 0.05:
                continue
            if clip_row["clip"].get("bgmForbidden") is True:
                forbidden_bgm_overlaps.append(
                    {
                        "audioIndex": audio_index,
                        "clipIndex": int(clip_row["index"]) + 1,
                        "overlapSeconds": round(overlap, 3),
                    }
                )
            if (
                policy.get("highVolumeBgmOverAudibleSourceForbidden") is True
                and clip_row in audible_clip_rows
                and volume > low_bed_maximum + 0.0001
            ):
                high_volume_source_overlaps.append(
                    {
                        "audioIndex": audio_index,
                        "clipIndex": int(clip_row["index"]) + 1,
                        "volume": volume,
                        "overlapSeconds": round(overlap, 3),
                    }
                )
    if forbidden_bgm_overlaps:
        blockers.append(
            "BGM overlaps explicitly music-forbidden picture windows: "
            + ", ".join(
                f"A{row['audioIndex']}/V{row['clipIndex']}" for row in forbidden_bgm_overlaps[:12]
            )
        )
    if high_volume_source_overlaps:
        blockers.append(
            "High-volume BGM overlaps audible original source audio: "
            + ", ".join(
                f"A{row['audioIndex']}/V{row['clipIndex']}" for row in high_volume_source_overlaps[:12]
            )
        )

    bgm_intervals = [
        (
            float(as_float(row.get("timelineStartSeconds"), 0.0) or 0.0),
            float(as_float(row.get("timelineStartSeconds"), 0.0) or 0.0)
            + float(as_float(row.get("durationSeconds"), 0.0) or 0.0),
        )
        for row in bgm_rows
        if float(as_float(row.get("volume"), 0.0) or 0.0) > 0.0001
    ]
    scenic_coverage_minimum = float(
        as_float(policy.get("requiredScenicBgmMinimumCoverageRatio"), 0.995) or 0.995
    )
    required_scenic_classifications: set[str] = set()
    if policy.get("droneScenicBgmCoverageRequired") is True:
        required_scenic_classifications.add("drone_pure_scenic")
    if policy.get("pureScenicAction4BgmCoverageRequired") is True:
        required_scenic_classifications.add("action4_pure_scenic")

    scenic_coverage_rows: list[dict[str, Any]] = []
    scenic_coverage_violations: list[dict[str, Any]] = []
    scenic_totals: dict[str, dict[str, float | int]] = {}
    for classification in sorted(required_scenic_classifications):
        rows = [
            row
            for row in clip_timeline_rows
            if str(row["clip"].get("sourceAudioClassification") or "").strip().lower()
            == classification
        ]
        total_seconds = sum(float(row["end"]) - float(row["start"]) for row in rows)
        covered_seconds = 0.0
        for row in rows:
            duration = float(row["end"]) - float(row["start"])
            overlaps = [
                (max(float(row["start"]), start), min(float(row["end"]), end))
                for start, end in bgm_intervals
                if end > float(row["start"]) and start < float(row["end"])
            ]
            covered = interval_union_duration(overlaps)
            covered_seconds += covered
            ratio = covered / duration if duration > 0.0 else 0.0
            coverage_row = {
                "clipIndex": int(row["index"]) + 1,
                "classification": classification,
                "timelineStartSeconds": round(float(row["start"]), 3),
                "durationSeconds": round(duration, 3),
                "bgmCoveredSeconds": round(covered, 3),
                "bgmCoverageRatio": round(ratio, 4),
            }
            scenic_coverage_rows.append(coverage_row)
            if ratio + 0.0001 < scenic_coverage_minimum:
                scenic_coverage_violations.append(coverage_row)
        scenic_totals[classification] = {
            "clipCount": len(rows),
            "durationSeconds": round(total_seconds, 3),
            "bgmCoveredSeconds": round(covered_seconds, 3),
            "bgmCoverageRatio": round(covered_seconds / total_seconds, 4)
            if total_seconds > 0.0
            else 0.0,
        }
    if scenic_coverage_violations:
        preview = ", ".join(
            f"V{row['clipIndex']}:{row['bgmCoverageRatio']:.1%}"
            for row in scenic_coverage_violations[:12]
        )
        blockers.append(
            "Required drone/Action4 pure-scenic BGM coverage is incomplete: " + preview
        )

    active_audio_intervals = [
        (
            float(as_float(row.get("timelineStartSeconds"), 0.0) or 0.0),
            float(as_float(row.get("timelineStartSeconds"), 0.0) or 0.0)
            + float(as_float(row.get("durationSeconds"), 0.0) or 0.0),
        )
        for row in (spec.get("audio") or [])
        if isinstance(row, dict)
        and str(row.get("role") or "bgm").strip().lower() in {"bgm", "tts"}
        and float(as_float(row.get("volume"), 0.0) or 0.0) > 0.0001
    ]
    muted_audio_deserts: list[tuple[float, float]] = []
    for row in muted_clip_rows:
        muted_audio_deserts.extend(
            uncovered_intervals(
                float(row["start"]),
                float(row["end"]),
                active_audio_intervals,
            )
        )
    merged_audio_deserts: list[list[float]] = []
    for start, end in sorted(muted_audio_deserts):
        if end - start <= 0.05:
            continue
        if not merged_audio_deserts or start > merged_audio_deserts[-1][1] + 0.05:
            merged_audio_deserts.append([start, end])
        else:
            merged_audio_deserts[-1][1] = max(merged_audio_deserts[-1][1], end)
    maximum_audio_desert = float(
        as_float(policy.get("maximumMutedAudioDesertSeconds"), 0.0) or 0.0
    )
    audio_desert_violations = [
        {
            "timelineStartSeconds": round(start, 3),
            "timelineEndSeconds": round(end, 3),
            "durationSeconds": round(end - start, 3),
        }
        for start, end in merged_audio_deserts
        if maximum_audio_desert > 0.0 and end - start > maximum_audio_desert + 0.05
    ]
    if audio_desert_violations:
        preview = ", ".join(
            f"{row['timelineStartSeconds']:.3f}-{row['timelineEndSeconds']:.3f}s"
            for row in audio_desert_violations[:12]
        )
        blockers.append(
            f"Muted picture has audio deserts longer than {maximum_audio_desert:g}s: {preview}"
        )

    tts = spec.get("tts") if isinstance(spec.get("tts"), dict) else {}
    tts_source_audio_overlaps: list[dict[str, Any]] = []
    prepared_tts_manifest_valid = False
    prepared_tts_audio_row_count = 0
    prepared_tts_expected_segment_count = 0
    prepared_tts_mode = bool(
        tts.get("enabled") is True
        and (
            str(tts.get("generationMode") or "").strip().lower() == "prepared_audio"
            or str(tts.get("generatedAudioManifest") or "").strip()
        )
    )
    subtitle_captions: list[dict[str, Any]] = []
    subtitle_path: Path | None = None
    if tts.get("enabled") is True and tts.get("narrationScheduledOnlyOnMutedPictureWindows") is True:
        subtitles = spec.get("subtitles") if isinstance(spec.get("subtitles"), dict) else {}
        subtitle_path_text = str(subtitles.get("path") or "").strip()
        subtitle_path = Path(subtitle_path_text).expanduser().resolve() if subtitle_path_text else None
        if not subtitle_path or not subtitle_path.is_file():
            blockers.append("TTS muted-picture scheduling requires a readable subtitles.path")
        else:
            subtitle_captions = parse_srt(subtitle_path)
            for caption in subtitle_captions:
                caption_start = srt_timestamp_seconds(caption.get("start"))
                caption_end = srt_timestamp_seconds(caption.get("end"))
                if caption_start is None or caption_end is None or caption_end <= caption_start:
                    blockers.append(f"TTS caption {caption.get('index')} has invalid timing")
                    continue
                for clip_row in audible_clip_rows:
                    overlap = interval_overlap_seconds(
                        caption_start,
                        caption_end,
                        clip_row["start"],
                        clip_row["end"],
                    )
                    if overlap > 0.05:
                        tts_source_audio_overlaps.append(
                            {
                                "captionIndex": caption.get("index"),
                                "clipIndex": int(clip_row["index"]) + 1,
                                "overlapSeconds": round(overlap, 3),
                            }
                        )
    if tts_source_audio_overlaps:
        blockers.append(
            "Jianying TTS captions overlap audible original source audio: "
            + ", ".join(
                f"S{row['captionIndex']}/V{row['clipIndex']}" for row in tts_source_audio_overlaps[:12]
            )
        )

    if prepared_tts_mode:
        manifest_text = str(tts.get("generatedAudioManifest") or "").strip()
        manifest_path = Path(manifest_text).expanduser().resolve() if manifest_text else None
        prepared_tts_audio_rows = [
            row
            for row in (spec.get("audio") or [])
            if isinstance(row, dict) and str(row.get("role") or "").strip().lower() == "tts"
        ]
        prepared_tts_audio_row_count = len(prepared_tts_audio_rows)
        prepared_tts_expected_segment_count = len(subtitle_captions)
        if not manifest_path or not manifest_path.is_file():
            blockers.append("Prepared Jianying TTS requires a readable generatedAudioManifest")
        else:
            try:
                manifest = load_json(manifest_path)
            except Exception as exc:  # noqa: BLE001
                manifest = None
                blockers.append(f"Prepared Jianying TTS manifest is invalid JSON: {exc}")
            if isinstance(manifest, dict):
                manifest_rows = [
                    row
                    for row in (manifest.get("audioRows") or [])
                    if isinstance(row, dict)
                ]
                expected_voice_id = str(tts.get("speakerId") or "").strip()
                expected_voice_name = str(tts.get("preferredVoice") or "").strip()
                if manifest.get("status") != "passed":
                    blockers.append("Prepared Jianying TTS manifest status is not passed")
                if expected_voice_id and str(manifest.get("speakerId") or "") != expected_voice_id:
                    blockers.append("Prepared Jianying TTS manifest does not use the required speakerId")
                if expected_voice_name and str(manifest.get("speakerName") or "") != expected_voice_name:
                    blockers.append("Prepared Jianying TTS manifest does not use the required preferredVoice")
                if subtitle_path and manifest.get("sourceSrtSha256") != sha256_file(subtitle_path):
                    blockers.append("Prepared Jianying TTS manifest was generated from a stale SRT")
                if len(manifest_rows) != prepared_tts_expected_segment_count:
                    blockers.append(
                        "Prepared Jianying TTS manifest/audio row count does not match the subtitle count"
                    )
                if prepared_tts_audio_row_count != prepared_tts_expected_segment_count:
                    blockers.append(
                        "Prepared Jianying TTS rows embedded in spec.audio do not match the subtitle count"
                    )
                manifest_paths = {
                    str(Path(str(row.get("path") or "")).expanduser().resolve())
                    for row in manifest_rows
                    if str(row.get("path") or "").strip()
                }
                spec_paths = {
                    str(Path(str(row.get("path") or "")).expanduser().resolve())
                    for row in prepared_tts_audio_rows
                    if str(row.get("path") or "").strip()
                }
                missing_audio = [path for path in manifest_paths if not Path(path).is_file()]
                if missing_audio:
                    blockers.append(
                        f"Prepared Jianying TTS has {len(missing_audio)} missing audio files"
                    )
                if manifest_paths != spec_paths:
                    blockers.append(
                        "Prepared Jianying TTS manifest paths do not match the TTS rows in spec.audio"
                    )
                prepared_tts_manifest_valid = not any(
                    text.startswith("Prepared Jianying TTS")
                    for text in blockers
                )

    delivery_mode = str(policy.get("deliveryMode") or "").strip().lower()
    if delivery_mode == "bgm_only":
        audible_source_rows = [int(row["index"]) + 1 for row in audible_clip_rows]
        if audible_source_rows:
            blockers.append(f"BGM-only policy has audible source clips: {audible_source_rows}")
        if not bgm_rows:
            blockers.append("BGM-only policy requires at least one BGM audio row")
        else:
            intervals = sorted(
                (
                    float(as_float(row.get("timelineStartSeconds"), 0.0) or 0.0),
                    float(as_float(row.get("timelineStartSeconds"), 0.0) or 0.0)
                    + float(as_float(row.get("durationSeconds"), 0.0) or 0.0),
                )
                for row in bgm_rows
            )
            coverage_end = 0.0
            for start, end in intervals:
                if start > coverage_end + 0.10:
                    blockers.append(f"BGM-only policy has an uncovered music gap at {coverage_end:.3f}-{start:.3f}s")
                    break
                coverage_end = max(coverage_end, end)
            if intervals and intervals[0][0] > 0.10:
                blockers.append("BGM-only policy does not start the music bed at the opening")
            if coverage_end < sequential_cursor - 0.10:
                blockers.append(
                    f"BGM-only music coverage ends at {coverage_end:.3f}s before the {sequential_cursor:.3f}s visual timeline"
                )
        tts = spec.get("tts") if isinstance(spec.get("tts"), dict) else {}
        if tts.get("enabled") is True:
            blockers.append("BGM-only policy forbids enabled Jianying TTS")

    if policy.get("sourceAudioMuted") is True:
        if any(float(as_float(clip.get("volume"), 1.0) or 0.0) > 0.0001 for clip in clips):
            blockers.append("sourceAudioMuted=true but one or more clips have non-zero volume")
    if policy.get("ttsForbidden") is True:
        tts = spec.get("tts") if isinstance(spec.get("tts"), dict) else {}
        if tts.get("enabled") is True:
            blockers.append("ttsForbidden=true but TTS is enabled")
    if policy.get("viewerFacingCaptionsRequired") is True:
        subtitles = spec.get("subtitles") if isinstance(spec.get("subtitles"), dict) else {}
        if not str(subtitles.get("path") or "").strip():
            blockers.append("viewerFacingCaptionsRequired=true but subtitles.path is missing")
    if policy.get("cleanTitleRequired") is True:
        title_rows = [clip for clip in clips if str(clip.get("role") or "") == "clean_title_establishing"]
        if len(title_rows) != 1:
            blockers.append(f"cleanTitleRequired=true requires exactly one clean_title_establishing clip; found {len(title_rows)}")

    if profile == "homeward_flight_pov":
        canvas = spec.get("canvas") if isinstance(spec.get("canvas"), dict) else {}
        minimum_width = int(as_float(policy.get("minimumWidth"), 3840) or 3840)
        minimum_height = int(as_float(policy.get("minimumHeight"), 2160) or 2160)
        minimum_fps = float(as_float(policy.get("minimumFps"), 50.0) or 50.0)
        if int(as_float(canvas.get("width"), 0.0) or 0) < minimum_width:
            blockers.append(f"homeward profile canvas width is below {minimum_width}")
        if int(as_float(canvas.get("height"), 0.0) or 0) < minimum_height:
            blockers.append(f"homeward profile canvas height is below {minimum_height}")
        if float(as_float(canvas.get("fps"), 0.0) or 0.0) < minimum_fps:
            blockers.append(f"homeward profile frame rate is below {minimum_fps:g} fps")
        if not clips or str(clips[0].get("role") or "") != "cold_open_departure_action":
            blockers.append("homeward profile must start with a cold_open_departure_action clip")
        if not clips or str(clips[-1].get("role") or "") != "settled_ending_aftertaste":
            blockers.append("homeward profile must end on a settled_ending_aftertaste clip")
        title_timeline_rows = [
            row for row in clip_timeline_rows if str(row["clip"].get("role") or "") == "clean_title_establishing"
        ]
        if title_timeline_rows and float(title_timeline_rows[0]["start"]) > 12.0:
            blockers.append("homeward clean title starts after the first 12 seconds")
        expected_phases = ["leave", "handoff", "travel", "arrive", "process", "threshold", "new_state"]
        observed_phases = [str(clip.get("phase") or "") for clip in clips]
        cursor = 0
        for phase in observed_phases:
            if cursor < len(expected_phases) and phase == expected_phases[cursor]:
                cursor += 1
        if cursor != len(expected_phases):
            blockers.append("homeward task chain is missing or misorders leave/handoff/travel/arrive/process/threshold/new_state")
        for index, clip in enumerate(clips, start=1):
            if not str(clip.get("continuityAnchor") or "").strip():
                blockers.append(f"homeward clip {index} lacks a continuityAnchor")
            if not str(clip.get("viewerPurpose") or "").strip():
                blockers.append(f"homeward clip {index} lacks a viewerPurpose")
        if policy.get("humanBgmListenRequired") is not True:
            blockers.append("homeward profile must require a human BGM listen")
        if policy.get("fullExportWatchdownRequired") is not True:
            blockers.append("homeward profile must require a beginning-to-end export watchdown")

    max_motion_share = float(as_float(policy.get("motionTransitionShareMax"), 0.18) or 0.18)
    motion_share = len(motion_rows) / visual_boundaries if visual_boundaries else 0.0
    if motion_share > max_motion_share + 0.0001:
        blockers.append(f"motion transition share {motion_share:.3f} exceeds {max_motion_share:.3f}")
    minimum_stable = int(as_float(policy.get("minimumStableBoundariesBetweenMotionAccents"), 5) or 5)
    motion_indexes = [int(row["boundaryIndex"]) for row in motion_rows]
    for previous, current in zip(motion_indexes, motion_indexes[1:]):
        if current - previous - 1 < minimum_stable:
            blockers.append(
                f"motion accents at boundaries {previous + 1} and {current + 1} have fewer than {minimum_stable} stable boundaries between them"
            )
    for row in motion_rows:
        boundary_number = int(row["boundaryIndex"]) + 1
        if not str(row.get("motionEvidence") or "").strip():
            blockers.append(f"motion accent boundary {boundary_number} lacks two-sided motionEvidence")
        if row.get("bgmHitAligned") is not True:
            blockers.append(f"motion accent boundary {boundary_number} is not BGM-hit aligned")
        if row.get("titleSafe") is not True:
            blockers.append(f"motion accent boundary {boundary_number} is not title-safe")
        duration = float(as_float(row.get("durationSeconds"), 0.0) or 0.0)
        if duration < 0.24 or duration > 0.50:
            blockers.append(f"motion accent boundary {boundary_number} duration {duration:.3f}s is outside 0.24-0.50s")
        if float(as_float(row.get("minimumLandingHoldSeconds"), 0.0) or 0.0) < 0.8:
            blockers.append(f"motion accent boundary {boundary_number} lacks a >=0.8s landing-hold requirement")

    if not transition_rows:
        warnings.append("Editorial policy has no transitions; confirm that clean/action cuts still make every phase change legible")
    return {
        "status": "passed" if not blockers else "blocked",
        "policy": policy,
        "summary": {
            "clipCount": len(clips),
            "visualBoundaryCount": visual_boundaries,
            "transitionCount": len(transition_rows),
            "motionAccentCount": len(motion_rows),
            "motionAccentShare": round(motion_share, 4),
            "maxMotionAccentShare": max_motion_share,
            "minimumStableBoundariesBetweenMotionAccents": minimum_stable,
            "bgmOnly": delivery_mode == "bgm_only",
            "sourceAudioMuted": policy.get("sourceAudioMuted") is True,
            "viewerFacingCaptionsRequired": policy.get("viewerFacingCaptionsRequired") is True,
            "cleanTitleRequired": policy.get("cleanTitleRequired") is True,
            "ttsForbidden": policy.get("ttsForbidden") is True,
            "profile": profile,
            "visualTimelineDurationSeconds": round(sequential_cursor, 3),
            "homewardTaskChainRequired": profile == "homeward_flight_pov",
            "humanBgmListenRequired": policy.get("humanBgmListenRequired") is True,
            "fullExportWatchdownRequired": policy.get("fullExportWatchdownRequired") is True,
            "audibleOriginalSourceClipCount": len(audible_clip_rows),
            "mutedOriginalSourceClipCount": len(muted_clip_rows),
            "sourceAudioPolicyViolationCount": len(source_audio_violations),
            "incorrectlyAudibleMutedClassCount": len(incorrectly_audible_muted_classes),
            "highVolumeBgmSourceOverlapCount": len(high_volume_source_overlaps),
            "forbiddenBgmOverlapCount": len(forbidden_bgm_overlaps),
            "ttsSourceAudioOverlapCount": len(tts_source_audio_overlaps),
            "preparedTtsMode": prepared_tts_mode,
            "preparedTtsManifestValid": prepared_tts_manifest_valid,
            "preparedTtsExpectedSegmentCount": prepared_tts_expected_segment_count,
            "preparedTtsAudioRowCount": prepared_tts_audio_row_count,
            "lowBedMaximumVolume": low_bed_maximum,
            "requiredScenicBgmMinimumCoverageRatio": scenic_coverage_minimum,
            "requiredScenicBgmClassifications": sorted(required_scenic_classifications),
            "requiredScenicBgmCoverage": scenic_totals,
            "requiredScenicBgmViolationCount": len(scenic_coverage_violations),
            "maximumMutedAudioDesertSeconds": maximum_audio_desert,
            "maximumMutedAudioDesertObservedSeconds": round(
                max((end - start for start, end in merged_audio_deserts), default=0.0),
                3,
            ),
            "mutedAudioDesertViolationCount": len(audio_desert_violations),
        },
        "blockers": blockers,
        "warnings": warnings,
    }


def resolve_media(
    source: Path,
    *,
    media_mode: str,
    media_dir: Path,
    prefix: str,
    copied: list[dict[str, Any]],
) -> Path:
    if media_mode == "reference":
        return source
    target = unique_copy(source, media_dir, prefix)
    copied.append(
        {
            "source": str(source),
            "path": str(target),
            "sizeBytes": target.stat().st_size,
        }
    )
    return target


def external_reference_authorization_roots(paths: list[Path]) -> list[str]:
    """Return the narrowest common user-selectable root for each external volume."""
    by_volume: dict[str, list[str]] = {}
    for path in paths:
        resolved = path.expanduser().resolve()
        parts = resolved.parts
        if len(parts) < 4 or parts[1] != "Volumes":
            continue
        volume_root = str(Path("/Volumes") / parts[2])
        by_volume.setdefault(volume_root, []).append(str(resolved))

    roots: list[str] = []
    for source_paths in by_volume.values():
        common = Path(os.path.commonpath(source_paths))
        if common.is_file():
            common = common.parent
        roots.append(str(common))
    return sorted(set(roots))


def add_video_clip(
    draft: Any,
    script: Any,
    row: dict[str, Any],
    index: int,
    target_start: float,
    resolved_path: Path,
    *,
    probe: dict[str, Any] | None = None,
    allow_vip_assets: bool,
    native_asset_audit: list[dict[str, Any]],
) -> dict[str, Any]:
    probe = probe or run_ffprobe(resolved_path)
    if not probe.get("passed"):
        raise ValueError(f"ffprobe rejected video {resolved_path}: {probe.get('stderr') or probe.get('error')}")
    source_start = as_float(row.get("sourceStartSeconds"), 0.0) or 0.0
    source_duration = float(probe.get("videoDurationSeconds") or probe["durationSeconds"])
    available = max(0.0, source_duration - source_start)
    requested_duration = as_float(row.get("durationSeconds"), available) or 0.0
    duration = requested_duration
    if duration <= 0 or duration > available + 0.05:
        raise ValueError(
            f"clip {index} duration {duration:.3f}s is outside available source range {available:.3f}s"
        )
    duration_clamped = duration > available
    if duration_clamped:
        duration = max(0.0, available - 0.001)
    volume = as_float(row.get("volume"), 1.0)
    segment = draft.VideoSegment(
        str(resolved_path),
        draft.trange(seconds_text(target_start), seconds_text(duration)),
        source_timerange=draft.trange(seconds_text(source_start), seconds_text(duration)),
        volume=float(volume if volume is not None else 1.0),
        clip_settings=draft.ClipSettings(
            alpha=float(as_float(row.get("alpha"), 1.0) or 1.0),
            rotation=float(as_float(row.get("rotation"), 0.0) or 0.0),
            scale_x=float(as_float(row.get("scaleX"), 1.0) or 1.0),
            scale_y=float(as_float(row.get("scaleY"), 1.0) or 1.0),
            transform_x=float(as_float(row.get("transformX"), 0.0) or 0.0),
            transform_y=float(as_float(row.get("transformY"), 0.0) or 0.0),
        ),
    )

    transitions: list[dict[str, Any]] = []
    transition = row.get("transitionAfter") if isinstance(row.get("transitionAfter"), dict) else None
    if transition:
        transition_name = str(transition.get("name") or "").strip()
        transition_duration = as_float(transition.get("durationSeconds"), 0.4) or 0.4
        segment.add_transition(
            native_asset(
                draft.TransitionType,
                transition_name,
                "transition",
                allow_vip_assets=allow_vip_assets,
                audit_rows=native_asset_audit,
            ),
            duration=seconds_text(transition_duration),
        )
        transitions.append(
            {
                "name": transition_name,
                "durationSeconds": transition_duration,
                "family": transition.get("family"),
                "intent": transition.get("intent"),
                "motionAccent": transition.get("motionAccent") is True,
                "motionEvidence": transition.get("motionEvidence"),
                "bgmHitAligned": transition.get("bgmHitAligned"),
                "titleSafe": transition.get("titleSafe"),
                "minimumLandingHoldSeconds": transition.get("minimumLandingHoldSeconds"),
            }
        )

    effects: list[dict[str, Any]] = []
    for effect in row.get("effects") or []:
        if not isinstance(effect, dict):
            continue
        name = str(effect.get("name") or "").strip()
        params = effect.get("params") if isinstance(effect.get("params"), list) else None
        segment.add_effect(
            native_asset(
                draft.VideoSceneEffectType,
                name,
                "video effect",
                allow_vip_assets=allow_vip_assets,
                audit_rows=native_asset_audit,
            ),
            params,
        )
        effects.append({"name": name, "params": params})

    filters: list[dict[str, Any]] = []
    for filter_row in row.get("filters") or []:
        if not isinstance(filter_row, dict):
            continue
        name = str(filter_row.get("name") or "").strip()
        intensity = as_float(filter_row.get("intensity"), 100.0) or 100.0
        segment.add_filter(
            native_asset(
                draft.FilterType,
                name,
                "filter",
                allow_vip_assets=allow_vip_assets,
                audit_rows=native_asset_audit,
            ),
            intensity=float(intensity),
        )
        filters.append({"name": name, "intensity": intensity})

    adjustments: dict[str, float] = {}
    adjustment_spec = row.get("adjustments") if isinstance(row.get("adjustments"), dict) else {}
    adjustment_properties = {
        "saturation": draft.KeyframeProperty.saturation,
        "contrast": draft.KeyframeProperty.contrast,
        "brightness": draft.KeyframeProperty.brightness,
    }
    for adjustment_name, keyframe_property in adjustment_properties.items():
        value = as_float(adjustment_spec.get(adjustment_name))
        if value is None:
            continue
        value = max(-1.0, min(1.0, float(value)))
        segment.add_keyframe(keyframe_property, "0s", value)
        if duration > 0.01:
            segment.add_keyframe(keyframe_property, seconds_text(max(0.001, duration - 0.001)), value)
        adjustments[adjustment_name] = value

    animations: list[dict[str, Any]] = []
    animation_types = {
        "intro": draft.IntroType,
        "outro": draft.OutroType,
        "group": draft.GroupAnimationType,
    }
    for animation in row.get("animations") or []:
        if not isinstance(animation, dict):
            continue
        kind = str(animation.get("kind") or "intro").lower()
        enum_type = animation_types.get(kind)
        if enum_type is None:
            raise ValueError(f"Unknown animation kind: {kind}")
        name = str(animation.get("name") or "").strip()
        duration_value = as_float(animation.get("durationSeconds"))
        segment.add_animation(
            native_asset(
                enum_type,
                name,
                f"{kind} animation",
                allow_vip_assets=allow_vip_assets,
                audit_rows=native_asset_audit,
            ),
            duration=seconds_text(duration_value) if duration_value else None,
        )
        animations.append({"kind": kind, "name": name, "durationSeconds": duration_value})

    script.add_segment(segment, str(row.get("track") or "main_video"))
    return {
        "index": index,
        "source": str(row.get("path")),
        "resolvedPath": str(resolved_path),
        "track": str(row.get("track") or "main_video"),
        "timelineStartSeconds": target_start,
        "sourceStartSeconds": source_start,
        "requestedDurationSeconds": requested_duration,
        "durationSeconds": duration,
        "durationClampedToPrimaryVideo": duration_clamped,
        "timelineEndSeconds": target_start + duration,
        "probe": probe,
        "transitions": transitions,
        "effects": effects,
        "filters": filters,
        "adjustments": adjustments,
        "animations": animations,
        "editorialIntent": {
            "phase": row.get("phase"),
            "role": row.get("role"),
            "continuityAnchor": row.get("continuityAnchor"),
            "viewerPurpose": row.get("viewerPurpose"),
        },
    }


def apply_macos_compatibility(
    project_dir: Path,
    *,
    app_version: str,
    new_version: str,
    material_size: int,
) -> dict[str, Any]:
    content_path = project_dir / "draft_content.json"
    meta_path = project_dir / "draft_meta_info.json"
    content = load_json(content_path)
    meta = load_json(meta_path)
    draft_id = str(meta.get("draft_id") or content.get("id") or "")
    if not draft_id:
        raise ValueError("Draft metadata has no draft_id")
    platform = {
        "os": "mac",
        "app_id": 3704,
        "app_version": app_version,
        "app_source": "lv",
    }
    content["id"] = draft_id
    content["new_version"] = new_version
    content["platform"] = platform
    content["last_modified_platform"] = platform
    content["render_index_track_mode_on"] = True
    content["path"] = ""
    serialized = json.dumps(content, ensure_ascii=False, separators=(",", ":"))
    wrapper_files = ("draft_info.json", "template-2.tmp", "template.tmp", "draft_info.json.bak")
    for name in wrapper_files:
        (project_dir / name).write_text(serialized, encoding="utf-8")
    meta["draft_new_version"] = new_version
    meta["tm_duration"] = int(content.get("duration") or 0)
    meta["draft_timeline_materials_size_"] = int(material_size)
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return {
        "applied": True,
        "draftIdMatchesMetadata": content.get("id") == meta.get("draft_id"),
        "appVersion": app_version,
        "newVersion": new_version,
        "wrapperFiles": [str(project_dir / name) for name in wrapper_files],
        "durationUs": int(content.get("duration") or 0),
    }


def material_reference_audit(content: dict[str, Any]) -> dict[str, Any]:
    materials = content.get("materials") if isinstance(content.get("materials"), dict) else {}
    material_ids = {
        str(row.get("id"))
        for rows in materials.values()
        if isinstance(rows, list)
        for row in rows
        if isinstance(row, dict) and row.get("id")
    }
    missing_primary: list[dict[str, Any]] = []
    missing_extra: list[dict[str, Any]] = []
    ignored_text_extra: list[dict[str, Any]] = []
    segment_count = 0
    for track in content.get("tracks") or []:
        if not isinstance(track, dict):
            continue
        for segment in track.get("segments") or []:
            if not isinstance(segment, dict):
                continue
            segment_count += 1
            primary = segment.get("material_id")
            if primary and str(primary) not in material_ids:
                missing_primary.append(
                    {"track": track.get("name"), "segment": segment.get("id"), "materialId": primary}
                )
            for ref in segment.get("extra_material_refs") or []:
                if not ref or str(ref) in material_ids:
                    continue
                row = {"track": track.get("name"), "segment": segment.get("id"), "materialId": ref}
                # pyJianYingDraft 0.3.0 emits an unregistered default speed ref for SRT text
                # segments. Jianying 10.9 accepts and normalizes it during the first save.
                if track.get("type") == "text" and primary and str(primary) in material_ids:
                    ignored_text_extra.append(row)
                else:
                    missing_extra.append(row)
    return {
        "segmentCount": segment_count,
        "materialIdCount": len(material_ids),
        "missingPrimaryMaterialReferences": missing_primary,
        "missingExtraMaterialReferences": missing_extra,
        "ignoredPyJianYingTextSpeedReferences": ignored_text_extra,
        "allRequiredMaterialReferencesResolve": not missing_primary and not missing_extra,
    }


def add_text_overlay(
    draft: Any,
    script: Any,
    row: dict[str, Any],
    index: int,
    *,
    allow_vip_assets: bool,
    native_asset_audit: list[dict[str, Any]],
) -> dict[str, Any]:
    text = str(row.get("text") or "").strip()
    if not text:
        raise ValueError(f"text overlay {index} has no text")
    start = float(as_float(row.get("timelineStartSeconds"), 0.0) or 0.0)
    duration = float(as_float(row.get("durationSeconds"), 0.0) or 0.0)
    if start < 0 or duration <= 0:
        raise ValueError(f"text overlay {index} has an invalid timeline range")

    style = row.get("style") if isinstance(row.get("style"), dict) else {}
    text_style = draft.TextStyle(
        size=float(as_float(style.get("size"), 8.0) or 8.0),
        bold=bool(style.get("bold", False)),
        italic=bool(style.get("italic", False)),
        underline=bool(style.get("underline", False)),
        color=tuple(style.get("color") or [1.0, 1.0, 1.0]),
        alpha=float(as_float(style.get("alpha"), 1.0) or 1.0),
        align=int(as_float(style.get("align"), 1) if as_float(style.get("align"), 1) is not None else 1),
        vertical=bool(style.get("vertical", False)),
        letter_spacing=int(as_float(style.get("letterSpacing"), 0) or 0),
        line_spacing=int(as_float(style.get("lineSpacing"), 0) or 0),
        auto_wrapping=bool(style.get("autoWrapping", True)),
        max_line_width=float(as_float(style.get("maxLineWidth"), 0.82) or 0.82),
    )
    clip_settings = draft.ClipSettings(
        alpha=float(as_float(style.get("clipAlpha"), 1.0) or 1.0),
        rotation=float(as_float(style.get("rotation"), 0.0) or 0.0),
        scale_x=float(as_float(style.get("scaleX"), 1.0) or 1.0),
        scale_y=float(as_float(style.get("scaleY"), 1.0) or 1.0),
        transform_x=float(as_float(style.get("transformX"), 0.0) or 0.0),
        transform_y=float(as_float(style.get("transformY"), 0.0) or 0.0),
    )
    font_name = str(style.get("font") or "").strip()
    font = (
        native_asset(
            draft.FontType,
            font_name,
            "font",
            allow_vip_assets=allow_vip_assets,
            audit_rows=native_asset_audit,
        )
        if font_name
        else None
    )
    border_spec = style.get("border") if isinstance(style.get("border"), dict) else None
    border = (
        draft.TextBorder(
            alpha=float(as_float(border_spec.get("alpha"), 0.88) or 0.88),
            color=tuple(border_spec.get("color") or [0.02, 0.025, 0.025]),
            width=float(as_float(border_spec.get("width"), 22.0) or 22.0),
        )
        if border_spec
        else None
    )
    shadow_spec = style.get("shadow") if isinstance(style.get("shadow"), dict) else None
    shadow = (
        draft.TextShadow(
            alpha=float(as_float(shadow_spec.get("alpha"), 0.70) or 0.70),
            color=tuple(shadow_spec.get("color") or [0.0, 0.0, 0.0]),
            diffuse=float(as_float(shadow_spec.get("diffuse"), 13.0) or 13.0),
            distance=float(as_float(shadow_spec.get("distance"), 4.0) or 4.0),
            angle=float(as_float(shadow_spec.get("angle"), -45.0) or -45.0),
        )
        if shadow_spec
        else None
    )
    background_spec = style.get("background") if isinstance(style.get("background"), dict) else None
    background = (
        draft.TextBackground(
            color=str(background_spec.get("color") or "#000000"),
            style=int(as_float(background_spec.get("style"), 1) or 1),
            alpha=float(as_float(background_spec.get("alpha"), 0.0) or 0.0),
            round_radius=float(as_float(background_spec.get("roundRadius"), 0.0) or 0.0),
            height=float(as_float(background_spec.get("height"), 0.14) or 0.14),
            width=float(as_float(background_spec.get("width"), 0.14) or 0.14),
            horizontal_offset=float(as_float(background_spec.get("horizontalOffset"), 0.5) or 0.5),
            vertical_offset=float(as_float(background_spec.get("verticalOffset"), 0.5) or 0.5),
        )
        if background_spec
        else None
    )
    segment = draft.TextSegment(
        text,
        draft.trange(seconds_text(start), seconds_text(duration)),
        font=font,
        style=text_style,
        clip_settings=clip_settings,
        border=border,
        shadow=shadow,
        background=background,
    )

    animations: list[dict[str, Any]] = []
    requested_animations = [
        *[item for item in (row.get("animations") or []) if isinstance(item, dict)],
    ]
    intro = row.get("introAnimation") if isinstance(row.get("introAnimation"), dict) else None
    outro = row.get("outroAnimation") if isinstance(row.get("outroAnimation"), dict) else None
    if intro:
        requested_animations.append({"kind": "intro", **intro})
    if outro:
        requested_animations.append({"kind": "outro", **outro})
    animation_types = {"intro": draft.TextIntro, "outro": draft.TextOutro}
    for animation in requested_animations:
        kind = str(animation.get("kind") or "").strip().lower()
        enum_type = animation_types.get(kind)
        if enum_type is None:
            raise ValueError(f"Unknown text animation kind: {kind}")
        name = str(animation.get("name") or "").strip()
        animation_duration = as_float(animation.get("durationSeconds"))
        segment.add_animation(
            native_asset(
                enum_type,
                name,
                f"text {kind} animation",
                allow_vip_assets=allow_vip_assets,
                audit_rows=native_asset_audit,
            ),
            duration=seconds_text(animation_duration) if animation_duration else None,
        )
        animations.append({"kind": kind, "name": name, "durationSeconds": animation_duration})

    track = str(row.get("track") or "chapter_titles")
    script.add_segment(segment, track)
    return {
        "index": index,
        "text": text,
        "track": track,
        "timelineStartSeconds": start,
        "durationSeconds": duration,
        "timelineEndSeconds": start + duration,
        "font": font_name or None,
        "animations": animations,
        "role": str(row.get("role") or "viewer_title"),
    }


def build_tts_job(
    spec: dict[str, Any],
    project_dir: Path,
    subtitle_path: Path | None,
    audio_reports: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    tts_spec = spec.get("tts") if isinstance(spec.get("tts"), dict) else {}
    enabled = bool(tts_spec.get("enabled", False))
    captions = parse_srt(subtitle_path) if enabled and subtitle_path else []
    manifest_text = str(tts_spec.get("generatedAudioManifest") or "").strip()
    manifest_path = Path(manifest_text).expanduser().resolve() if manifest_text else None
    manifest = load_json(manifest_path) if manifest_path and manifest_path.is_file() else None
    prepared_audio_reports = [
        row
        for row in (audio_reports or [])
        if str(row.get("role") or "").strip().lower() == "tts"
    ]
    manifest_audio_rows = (
        [row for row in (manifest.get("audioRows") or []) if isinstance(row, dict)]
        if isinstance(manifest, dict)
        else []
    )
    prepared_ready = bool(
        enabled
        and manifest_path
        and isinstance(manifest, dict)
        and manifest.get("status") == "passed"
        and len(captions) > 0
        and len(manifest_audio_rows) == len(captions)
        and len(prepared_audio_reports) == len(captions)
        and all((row.get("probe") or {}).get("passed") for row in prepared_audio_reports)
    )
    if prepared_ready:
        status = "prepared_jianying_sami_tts_audio"
        provider = "jianying_sami"
    elif enabled and manifest_text:
        status = "blocked_invalid_prepared_tts_audio"
        provider = "jianying_sami"
    elif enabled:
        status = "pending_jianying_in_app_tts"
        provider = "jianying_in_app"
    else:
        status = "disabled"
        provider = "jianying_in_app"
    job = {
        "schemaVersion": 1,
        "status": status,
        "provider": provider,
        "sourceType": "srt" if subtitle_path else None,
        "sourcePath": str(subtitle_path) if subtitle_path else None,
        "voicePolicy": str(tts_spec.get("voicePolicy") or "natural_warm_travel_narration"),
        "preferredVoice": tts_spec.get("preferredVoice"),
        "freeVoiceFallbacks": tts_spec.get("freeVoiceFallbacks")
        or ["沉稳男声", "女生", "解说小帅", "男生", "台湾小哥", "广告男声"],
        "allowVipVoice": bool(tts_spec.get("allowVipVoice", False)),
        "entitlementPolicy": "allow_vip" if tts_spec.get("allowVipVoice") else "free_only",
        "segments": captions,
        "ttsGeneratedInApp": False,
        "ttsGeneratedByJianyingService": prepared_ready,
        "preparedAudioManifest": str(manifest_path) if manifest_path else None,
        "preparedAudioFiles": [
            str(row.get("source"))
            for row in prepared_audio_reports
            if str(row.get("source") or "").strip()
        ],
        "preparedAudioCount": len(prepared_audio_reports),
        "exactVoicePrepared": bool(
            prepared_ready
            and isinstance(manifest, dict)
            and str(manifest.get("speakerId") or "") == str(tts_spec.get("speakerId") or "")
            and str(manifest.get("speakerName") or "") == str(tts_spec.get("preferredVoice") or "")
        ),
        "ttsAudioAuditioned": False,
        "requiresGuiReadback": enabled,
        "forbiddenClaimUntilProof": (
            "Prepared Jianying TTS timeline playback approved"
            if prepared_ready
            else "Jianying TTS generated"
        ),
    }
    write_json(project_dir / "codex_jianying_tts_job.json", job)
    return job


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Jianying Native Draft Build",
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
        lines.extend(["", "## Blockers", *[f"- {item}" for item in report["blockers"]]])
    if report["warnings"]:
        lines.extend(["", "## Warnings", *[f"- {item}" for item in report["warnings"]]])
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_draft(args: argparse.Namespace) -> dict[str, Any]:
    draft, engine_version = load_engine(args.allow_unverified_engine)
    spec_path = Path(args.spec).expanduser().resolve()
    spec = load_json(spec_path)
    if not isinstance(spec, dict):
        raise ValueError("Edit specification must be a JSON object")
    draft_root = Path(args.draft_root).expanduser().resolve()
    draft_root.mkdir(parents=True, exist_ok=True)
    draft_name = str(args.draft_name or spec.get("draftName") or "").strip()
    if not draft_name or draft_name in {".", ".."} or "/" in draft_name:
        raise ValueError("A safe draftName is required")

    canvas = spec.get("canvas") if isinstance(spec.get("canvas"), dict) else {}
    width = int(as_float(canvas.get("width"), 3840) or 3840)
    height = int(as_float(canvas.get("height"), 2160) or 2160)
    fps = max(1, int(round(float(as_float(canvas.get("fps"), 60) or 60))))
    clips = [row for row in (spec.get("clips") or []) if isinstance(row, dict)]
    if not clips:
        raise ValueError("At least one video clip is required")
    story_contract = jianying_story_contract(spec, clips)
    if story_contract["blockers"]:
        raise ValueError("Jianying story contract blocked the edit specification: " + "; ".join(story_contract["blockers"]))

    folder = draft.DraftFolder(str(draft_root))
    script = folder.create_draft(draft_name, width, height, fps=fps, allow_replace=args.replace)
    project_dir = draft_root / draft_name
    media_dir = project_dir / "Resources" / "CodexMedia"
    copied: list[dict[str, Any]] = []
    track_names = collect_track_names(spec)
    track_types = {
        "audio": draft.TrackType.audio,
        "video": draft.TrackType.video,
        "effect": draft.TrackType.effect,
        "filter": draft.TrackType.filter,
        "text": draft.TrackType.text,
    }
    track_specs = [
        draft.TrackSpec(track_types[kind], name)
        for kind in ("audio", "video", "effect", "filter", "text")
        for name in track_names[kind]
    ]
    script.append_tracks(track_specs)

    clip_reports: list[dict[str, Any]] = []
    native_asset_audit: list[dict[str, Any]] = []
    probe_cache: dict[str, dict[str, Any]] = {}
    sequential_cursor = 0.0
    snap_tolerance = float(as_float((spec.get("editorialPolicy") or {}).get("sequentialSnapToleranceSeconds"), 0.25) or 0.0)
    for index, row in enumerate(clips, start=1):
        original = source_path(row)
        resolved = resolve_media(
            original,
            media_mode=args.media_mode,
            media_dir=media_dir,
            prefix=f"video_{index:04d}",
            copied=copied,
        )
        requested_target_start = as_float(row.get("timelineStartSeconds"), sequential_cursor) or 0.0
        target_start, timeline_start_snapped, preserve_timeline_gap = resolve_timeline_start(
            row,
            index=index,
            requested_start=requested_target_start,
            sequential_cursor=sequential_cursor,
            snap_tolerance=snap_tolerance,
        )
        probe_key = str(resolved)
        if probe_key not in probe_cache:
            probe_cache[probe_key] = run_ffprobe(resolved)
        report = add_video_clip(
            draft,
            script,
            row,
            index,
            target_start,
            resolved,
            probe=probe_cache[probe_key],
            allow_vip_assets=args.allow_vip_assets,
            native_asset_audit=native_asset_audit,
        )
        report["requestedTimelineStartSeconds"] = requested_target_start
        report["timelineStartSnappedToPreviousEnd"] = timeline_start_snapped
        report["timelineGapPreservedByRequest"] = preserve_timeline_gap
        clip_reports.append(report)
        sequential_cursor = max(sequential_cursor, float(report["timelineEndSeconds"]))

    audio_reports: list[dict[str, Any]] = []
    for index, row in enumerate((spec.get("audio") or []), start=1):
        if not isinstance(row, dict):
            continue
        original = source_path(row)
        resolved = resolve_media(
            original,
            media_mode=args.media_mode,
            media_dir=media_dir,
            prefix=f"audio_{index:04d}",
            copied=copied,
        )
        probe_key = str(resolved)
        if probe_key not in probe_cache:
            probe_cache[probe_key] = run_ffprobe(resolved)
        probe = probe_cache[probe_key]
        if not probe.get("passed"):
            raise ValueError(f"ffprobe rejected audio {resolved}")
        start = as_float(row.get("timelineStartSeconds"), 0.0) or 0.0
        source_start = as_float(row.get("sourceStartSeconds"), 0.0) or 0.0
        source_duration = float(probe.get("audioDurationSeconds") or probe["durationSeconds"])
        safe_source_duration = max(0.0, math.floor(source_duration * 1000.0) / 1000.0 - 0.001)
        available = max(0.0, safe_source_duration - source_start)
        speed = float(as_float(row.get("playbackSpeed"), as_float(row.get("speed"), 1.0)) or 1.0)
        if speed <= 0:
            raise ValueError(f"audio {index} playback speed must be positive")
        available_target_duration = available / speed
        requested_duration = (
            as_float(
                row.get("durationSeconds"),
                min(available_target_duration, max(0.0, sequential_cursor - start)),
            )
            or available_target_duration
        )
        duration = requested_duration
        if duration <= 0 or duration > available_target_duration + 0.05:
            raise ValueError(f"audio {index} duration is outside its source range")
        duration_clamped = duration > available_target_duration
        if duration_clamped:
            duration = max(0.0, available_target_duration - 0.001)
        used_source_duration = duration * speed
        segment = draft.AudioSegment(
            str(resolved),
            draft.trange(seconds_text(start), seconds_text(duration)),
            source_timerange=draft.trange(seconds_text(source_start), seconds_text(used_source_duration)),
            speed=speed,
            volume=float(as_float(row.get("volume"), 0.35) or 0.35),
            change_pitch=bool(row.get("changePitch", False)),
        )
        fade_in = as_float(row.get("fadeInSeconds"), 0.0) or 0.0
        fade_out = as_float(row.get("fadeOutSeconds"), 0.0) or 0.0
        if fade_in or fade_out:
            segment.add_fade(seconds_text(fade_in), seconds_text(fade_out))
        track = str(row.get("track") or "bgm")
        script.add_segment(segment, track)
        audio_reports.append(
            {
                "index": index,
                "source": str(original),
                "resolvedPath": str(resolved),
                "track": track,
                "title": row.get("title"),
                "provider": row.get("provider"),
                "sceneType": row.get("sceneType"),
                "use": row.get("use"),
                "requestedReference": row.get("requestedReference"),
                "matchType": row.get("matchType"),
                "timelineStartSeconds": start,
                "requestedDurationSeconds": requested_duration,
                "durationSeconds": duration,
                "sourceDurationSeconds": used_source_duration,
                "probedSourceDurationSeconds": source_duration,
                "safeSourceDurationSeconds": safe_source_duration,
                "sourceDurationSafetyTrimSeconds": max(0.0, source_duration - safe_source_duration),
                "durationClampedToPrimaryAudio": duration_clamped,
                "playbackSpeed": speed,
                "changePitch": bool(row.get("changePitch", False)),
                "volume": float(as_float(row.get("volume"), 0.35) or 0.35),
                "fadeInSeconds": fade_in,
                "fadeOutSeconds": fade_out,
                "role": str(row.get("role") or "bgm"),
                "probe": probe,
            }
        )

    timeline_effect_reports: list[dict[str, Any]] = []
    for index, row in enumerate((spec.get("timelineEffects") or []), start=1):
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        start = as_float(row.get("timelineStartSeconds"), 0.0) or 0.0
        duration = as_float(row.get("durationSeconds"), 0.3) or 0.3
        params = row.get("params") if isinstance(row.get("params"), list) else None
        track = str(row.get("track") or "timeline_effects")
        script.add_effect(
            native_asset(
                draft.VideoSceneEffectType,
                name,
                "timeline video effect",
                allow_vip_assets=args.allow_vip_assets,
                audit_rows=native_asset_audit,
            ),
            draft.trange(seconds_text(start), seconds_text(duration)),
            track,
            params=params,
        )
        timeline_effect_reports.append(
            {"index": index, "name": name, "track": track, "timelineStartSeconds": start, "durationSeconds": duration, "params": params}
        )

    text_overlay_reports: list[dict[str, Any]] = []
    for index, row in enumerate((spec.get("textOverlays") or []), start=1):
        if not isinstance(row, dict):
            continue
        text_overlay_reports.append(
            add_text_overlay(
                draft,
                script,
                row,
                index,
                allow_vip_assets=args.allow_vip_assets,
                native_asset_audit=native_asset_audit,
            )
        )

    subtitle_path: Path | None = None
    subtitle_report: dict[str, Any] | None = None
    subtitle = spec.get("subtitles") if isinstance(spec.get("subtitles"), dict) else {}
    if subtitle.get("path"):
        original_subtitle = source_path(subtitle)
        subtitle_path = resolve_media(
            original_subtitle,
            media_mode=args.media_mode,
            media_dir=media_dir,
            prefix="subtitles",
            copied=copied,
        )
        style = subtitle.get("style") if isinstance(subtitle.get("style"), dict) else {}
        track = str(subtitle.get("track") or "viewer_subtitles")
        text_style = draft.TextStyle(
            size=float(as_float(style.get("size"), 7.5) or 7.5),
            bold=bool(style.get("bold", True)),
            italic=bool(style.get("italic", False)),
            underline=bool(style.get("underline", False)),
            color=tuple(style.get("color") or [1.0, 1.0, 1.0]),
            alpha=float(as_float(style.get("alpha"), 1.0) or 1.0),
            align=int(as_float(style.get("align"), 1) or 1),
            letter_spacing=int(as_float(style.get("letterSpacing"), 0) or 0),
            line_spacing=int(as_float(style.get("lineSpacing"), 0) or 0),
            auto_wrapping=bool(style.get("autoWrapping", True)),
            max_line_width=float(as_float(style.get("maxLineWidth"), 0.76) or 0.76),
        )
        subtitle_clip_settings = draft.ClipSettings(
            transform_x=float(as_float(style.get("transformX"), 0.0) or 0.0),
            transform_y=float(as_float(style.get("transformY"), -0.74) or -0.74),
        )
        font_name = str(style.get("font") or "").strip()
        border_spec = style.get("border") if isinstance(style.get("border"), dict) else None
        shadow_spec = style.get("shadow") if isinstance(style.get("shadow"), dict) else None
        background_spec = style.get("background") if isinstance(style.get("background"), dict) else None
        style_reference = None
        if font_name or border_spec or shadow_spec or background_spec:
            font = (
                native_asset(
                    draft.FontType,
                    font_name,
                    "font",
                    allow_vip_assets=args.allow_vip_assets,
                    audit_rows=native_asset_audit,
                )
                if font_name
                else None
            )
            border = (
                draft.TextBorder(
                    alpha=float(as_float(border_spec.get("alpha"), 0.86) or 0.86),
                    color=tuple(border_spec.get("color") or [0.03, 0.04, 0.04]),
                    width=float(as_float(border_spec.get("width"), 24.0) or 24.0),
                )
                if border_spec
                else None
            )
            shadow = (
                draft.TextShadow(
                    alpha=float(as_float(shadow_spec.get("alpha"), 0.72) or 0.72),
                    color=tuple(shadow_spec.get("color") or [0.0, 0.0, 0.0]),
                    diffuse=float(as_float(shadow_spec.get("diffuse"), 12.0) or 12.0),
                    distance=float(as_float(shadow_spec.get("distance"), 4.0) or 4.0),
                    angle=float(as_float(shadow_spec.get("angle"), -45.0) or -45.0),
                )
                if shadow_spec
                else None
            )
            background = (
                draft.TextBackground(
                    color=str(background_spec.get("color") or "#000000"),
                    style=int(as_float(background_spec.get("style"), 1) or 1),
                    alpha=float(as_float(background_spec.get("alpha"), 0.0) or 0.0),
                    round_radius=float(as_float(background_spec.get("roundRadius"), 0.0) or 0.0),
                    height=float(as_float(background_spec.get("height"), 0.14) or 0.14),
                    width=float(as_float(background_spec.get("width"), 0.14) or 0.14),
                    horizontal_offset=float(as_float(background_spec.get("horizontalOffset"), 0.5) or 0.5),
                    vertical_offset=float(as_float(background_spec.get("verticalOffset"), 0.5) or 0.5),
                )
                if background_spec
                else None
            )
            style_reference = draft.TextSegment(
                "字幕样式",
                draft.trange("0s", "1s"),
                font=font,
                style=text_style,
                clip_settings=subtitle_clip_settings,
                border=border,
                shadow=shadow,
                background=background,
            )
        script.import_srt(
            str(subtitle_path),
            track,
            time_offset=seconds_text(as_float(subtitle.get("timeOffsetSeconds"), 0.0) or 0.0),
            style_reference=style_reference,
            text_style=text_style,
            clip_settings=subtitle_clip_settings,
        )
        subtitle_report = {
            "source": str(original_subtitle),
            "resolvedPath": str(subtitle_path),
            "track": track,
            "captionCount": len(parse_srt(subtitle_path)),
            "font": font_name or None,
            "hasBorder": border_spec is not None,
            "hasShadow": shadow_spec is not None,
            "hasBackground": background_spec is not None,
        }

    script.save()
    material_size = sum(int(row.get("sizeBytes") or 0) for row in copied)
    app_version = args.app_version or installed_app_version(Path(args.app_path).expanduser().resolve()) or "10.9.0"
    compatibility = apply_macos_compatibility(
        project_dir,
        app_version=app_version,
        new_version=args.new_version,
        material_size=material_size,
    )
    tts_job = build_tts_job(spec, project_dir, subtitle_path, audio_reports)

    reference_paths = [Path(str(row["resolvedPath"])) for row in [*clip_reports, *audio_reports]]
    if subtitle_report and subtitle_report.get("resolvedPath"):
        reference_paths.append(Path(str(subtitle_report["resolvedPath"])))
    reference_authorization_roots = (
        external_reference_authorization_roots(reference_paths)
        if args.media_mode == "reference"
        else []
    )

    content = load_json(project_dir / "draft_info.json")
    ref_audit = material_reference_audit(content)
    materials = content.get("materials") if isinstance(content.get("materials"), dict) else {}
    transition_count = len(materials.get("transitions") or [])
    effect_count = len(materials.get("video_effects") or [])
    filter_count = sum(1 for row in (materials.get("effects") or []) if isinstance(row, dict) and row.get("type") == "filter")
    expected_transition_count = sum(len(row.get("transitions") or []) for row in clip_reports)
    expected_effect_count = sum(len(row.get("effects") or []) for row in clip_reports) + len(timeline_effect_reports)
    expected_filter_count = sum(len(row.get("filters") or []) for row in clip_reports)
    blockers: list[str] = []
    if not ref_audit["allRequiredMaterialReferencesResolve"]:
        blockers.append("Generated draft contains unresolved material references")
    if transition_count != expected_transition_count:
        blockers.append(f"Transition material count {transition_count} does not match requested {expected_transition_count}")
    if effect_count != expected_effect_count:
        blockers.append(f"Video effect count {effect_count} does not match requested {expected_effect_count}")
    if filter_count != expected_filter_count:
        blockers.append(f"Filter count {filter_count} does not match requested {expected_filter_count}")
    warnings: list[str] = []
    if args.media_mode == "reference":
        warnings.append(
            "Referenced media requires one-time Jianying folder authorization on this Mac; "
            "authorize the reported root folders instead of relinking files one by one"
        )
    if tts_job["status"] == "pending_jianying_in_app_tts":
        warnings.append("Jianying in-app TTS is prepared but not yet generated or auditioned")
    elif tts_job["status"] == "prepared_jianying_sami_tts_audio":
        warnings.append(
            "Exact Jianying SAMI TTS audio is embedded, but timeline playback and human audition are still required"
        )
    vip_assets = [row for row in native_asset_audit if row["isVip"]]
    if vip_assets:
        warnings.append(
            f"Draft contains {len(vip_assets)} VIP native assets and may require an entitled Jianying account to export"
        )

    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": "ready_for_jianying_gui_roundtrip" if not blockers else "blocked_invalid_native_draft",
        "schemaVersion": 1,
        "specPath": str(spec_path),
        "draftRoot": str(draft_root),
        "projectDir": str(project_dir),
        "draftName": draft_name,
        "engine": {"package": ENGINE_PACKAGE, "version": engine_version, "verifiedVersion": VERIFIED_ENGINE_VERSION},
        "canvas": {"width": width, "height": height, "fps": fps},
        "summary": {
            "videoClipCount": len(clip_reports),
            "audioClipCount": len(audio_reports),
            "uniqueMediaProbeCount": len(probe_cache),
            "timelineStartSnapCount": sum(
                1 for row in clip_reports if row.get("timelineStartSnappedToPreviousEnd") is True
            ),
            "intentionalTimelineGapCount": sum(
                1 for row in clip_reports if row.get("timelineGapPreservedByRequest") is True
            ),
            "sequentialSnapToleranceSeconds": snap_tolerance,
            "nativeTextOverlayCount": len(text_overlay_reports),
            "subtitleCount": int((subtitle_report or {}).get("captionCount") or 0),
            "nativeTransitionCount": transition_count,
            "nativeVideoEffectCount": effect_count,
            "nativeFilterCount": filter_count,
            "timelineEffectCount": len(timeline_effect_reports),
            "trackCount": len(content.get("tracks") or []),
            "durationUs": int(content.get("duration") or 0),
            "mediaMode": args.media_mode,
            "referenceMediaAuthorizationRequiredOnThisMac": bool(reference_authorization_roots),
            "referenceMediaAuthorizationRootCount": len(reference_authorization_roots),
            "copiedAssetCount": len(copied),
            "copiedAssetBytes": material_size,
            "allMaterialReferencesResolve": ref_audit["allRequiredMaterialReferencesResolve"],
            "macosCompatibilityWrapperApplied": compatibility["applied"],
            "nativeAssetCount": len(native_asset_audit),
            "nativeVipAssetCount": len(vip_assets),
            "freeDeliveryPolicyEnforced": not args.allow_vip_assets,
            "ttsStatus": tts_job["status"],
            "claimsTtsGenerated": tts_job["status"] == "prepared_jianying_sami_tts_audio",
            "claimsTtsGeneratedInApp": False,
            "claimsExactTtsVoicePrepared": tts_job.get("exactVoicePrepared") is True,
            "claimsFinalExport": False,
            "storyContractStatus": story_contract["status"],
            "motionAccentCount": story_contract["summary"]["motionAccentCount"],
            "motionAccentShare": story_contract["summary"]["motionAccentShare"],
        },
        "clips": clip_reports,
        "audio": audio_reports,
        "timelineEffects": timeline_effect_reports,
        "nativeAssetEntitlements": native_asset_audit,
        "subtitles": subtitle_report,
        "ttsJob": tts_job,
        "editorialPolicy": spec.get("editorialPolicy") if isinstance(spec.get("editorialPolicy"), dict) else {},
        "storyContract": story_contract,
        "textOverlays": text_overlay_reports,
        "copiedAssets": copied,
        "referenceMediaAuthorization": {
            "requiredOnThisMac": bool(reference_authorization_roots),
            "roots": reference_authorization_roots,
            "portableAcrossMachines": False,
            "requiresGuiProof": bool(reference_authorization_roots),
            "workflow": [
                "Open the generated draft once and cancel any per-file relink loop.",
                "Use Jianying Import to select each reported root folder once.",
                "Close and reopen the draft; the relink dialog must stay absent.",
                "Sample readable pictures near the opening, middle, and ending before export.",
            ],
        },
        "compatibility": compatibility,
        "materialReferenceAudit": ref_audit,
        "blockers": blockers,
        "warnings": warnings,
        "safety": {
            "modifiesSourceMedia": False,
            "copiesSourceMedia": args.media_mode == "copy",
            "writesOnlySelectedDraftRoot": True,
            "launchesJianying": False,
            "generatesJianyingTts": False,
            "queuesExport": False,
            "allowsVipNativeAssets": args.allow_vip_assets,
            "claimsJianyingTtsOrExport": False,
        },
    }
    write_json(project_dir / "codex_native_draft_build.json", report)
    write_markdown(project_dir / "codex_native_draft_build.md", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a Jianying-native draft from an explicit JSON edit specification.")
    parser.add_argument("--spec", required=True)
    parser.add_argument("--draft-root", required=True)
    parser.add_argument("--draft-name")
    parser.add_argument("--media-mode", choices=("reference", "copy"), default="reference")
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--app-path", default=str(DEFAULT_APP_PATH))
    parser.add_argument("--app-version")
    parser.add_argument("--new-version", default=DEFAULT_NEW_VERSION)
    parser.add_argument("--allow-unverified-engine", action="store_true")
    parser.add_argument("--allow-vip-assets", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        report = build_draft(args)
    except Exception as exc:  # noqa: BLE001
        payload = {"status": "blocked_native_draft_build_failed", "error": str(exc), "errorType": type(exc).__name__}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 2
    payload = report if args.json else {
        "status": report["status"],
        "summary": report["summary"],
        "projectDir": report["projectDir"],
        "blockers": report["blockers"],
        "warnings": report["warnings"],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["blockers"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

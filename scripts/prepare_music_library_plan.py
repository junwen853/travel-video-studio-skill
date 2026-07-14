#!/usr/bin/env python3
"""Analyze user-supplied music and place it against a travel-film blueprint."""

from __future__ import annotations

import argparse
import array
import json
import math
import shutil
import statistics
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any


SAMPLE_RATE = 8000
HOP_SECONDS = 0.10
AUDIO_EXTENSIONS = {".aac", ".aif", ".aiff", ".flac", ".m4a", ".mp3", ".ogg", ".wav", ".wma"}
HARD_TITLE_TERMS = {
    "phonk",
    "remix",
    "slowed",
    "montagem",
    "revenge",
    "battle",
    "march",
    "hardstyle",
    "techno",
    "bass",
    "shots",
    "move up",
    "passo",
    "dj",
    "战斗",
    "进行曲",
    "咏春",
    "大展鸿图",
}


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    position = (len(ordered) - 1) * clamp(fraction)
    low = math.floor(position)
    high = math.ceil(position)
    if low == high:
        return ordered[low]
    return ordered[low] * (high - position) + ordered[high] * (position - low)


def run(command: list[str]) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(command, check=False, capture_output=True)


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


def probe_audio(path: Path) -> dict[str, Any]:
    proc = run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,bit_rate:format_tags=title,artist,album",
            "-show_entries",
            "stream=index,codec_type,codec_name,channels,sample_rate",
            "-of",
            "json",
            str(path),
        ]
    )
    if proc.returncode != 0:
        return {}
    try:
        payload = json.loads(proc.stdout.decode("utf-8", "replace"))
    except json.JSONDecodeError:
        return {}
    audio_streams = [row for row in payload.get("streams") or [] if row.get("codec_type") == "audio"]
    tags = (payload.get("format") or {}).get("tags") or {}
    return {
        "durationSeconds": float((payload.get("format") or {}).get("duration") or 0.0),
        "bitRate": int(float((payload.get("format") or {}).get("bit_rate") or 0)),
        "audioStreams": audio_streams,
        "title": str(tags.get("title") or path.stem),
        "artist": str(tags.get("artist") or ""),
        "album": str(tags.get("album") or ""),
    }


def decode_mono(path: Path, max_seconds: float) -> list[float]:
    command = [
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
    ]
    if max_seconds > 0:
        command.extend(["-t", f"{max_seconds:.3f}"])
    command.extend(["-f", "s16le", "-"])
    proc = run(command)
    if proc.returncode != 0 or not proc.stdout:
        return []
    values = array.array("h")
    values.frombytes(proc.stdout)
    return [value / 32768.0 for value in values]


def estimate_bpm(onsets: list[float]) -> tuple[float, float]:
    if len(onsets) < 80 or max(onsets, default=0.0) <= 0:
        return 0.0, 0.0
    centered = [max(0.0, value - statistics.median(onsets)) for value in onsets]
    best_bpm = 0.0
    best_score = 0.0
    total = sum(value * value for value in centered) or 1.0
    for bpm in range(60, 181):
        lag = max(1, round(60.0 / (bpm * HOP_SECONDS)))
        score = sum(centered[index] * centered[index - lag] for index in range(lag, len(centered))) / total
        if score > best_score:
            best_score = score
            best_bpm = float(bpm)
    return best_bpm, clamp(best_score * 3.0)


def analyze_track(path: Path, max_analysis_seconds: float) -> dict[str, Any]:
    probe = probe_audio(path)
    samples = decode_mono(path, max_analysis_seconds)
    hop = max(1, round(SAMPLE_RATE * HOP_SECONDS))
    window = hop * 2
    rms_values: list[float] = []
    zcr_values: list[float] = []
    for start in range(0, max(0, len(samples) - window + 1), hop):
        frame = samples[start : start + window]
        rms_values.append(math.sqrt(sum(value * value for value in frame) / max(1, len(frame))))
        crossings = sum(1 for left, right in zip(frame, frame[1:]) if (left < 0 <= right) or (right < 0 <= left))
        zcr_values.append(crossings / max(1, len(frame) - 1))
    db_values = [20.0 * math.log10(max(value, 1e-8)) for value in rms_values]
    onsets = [0.0] + [max(0.0, right - left) for left, right in zip(rms_values, rms_values[1:])]
    bpm, bpm_confidence = estimate_bpm(onsets)
    p20 = percentile(db_values, 0.20)
    p80 = percentile(db_values, 0.80)
    p95 = percentile(db_values, 0.95)
    dynamics_db = max(0.0, p95 - p20)
    onset_threshold = percentile(onsets, 0.82)
    onset_density = sum(1 for value in onsets if value > max(0.002, onset_threshold)) / max(1, len(onsets))
    brightness = clamp(statistics.mean(zcr_values) / 0.16) if zcr_values else 0.0
    energy = clamp((p80 + 42.0) / 28.0)
    dynamics = clamp(dynamics_db / 18.0)
    title_blob = f"{probe.get('title', '')} {probe.get('artist', '')} {path.stem}".lower()
    keyword_hits = sorted(term for term in HARD_TITLE_TERMS if term in title_blob)
    keyword_score = clamp(len(keyword_hits) * 0.28)
    tempo_score = clamp((bpm - 78.0) / 70.0) if bpm else 0.0
    percussive = clamp(onset_density / 0.17)
    hard_score = clamp(energy * 0.34 + tempo_score * 0.22 + percussive * 0.20 + brightness * 0.10 + keyword_score * 0.24)
    calm_score = clamp((1.0 - hard_score) * 0.50 + dynamics * 0.22 + (1.0 - brightness) * 0.16 + 0.12)
    melodic_score = clamp(dynamics * 0.32 + energy * 0.22 + (1.0 - percussive) * 0.24 + (1.0 - abs(0.55 - brightness)) * 0.22)

    highlight_window = max(1, round(12.0 / HOP_SECONDS))
    highlight_index = 0
    gentle_index = 0
    if rms_values:
        window_means = [
            statistics.mean(rms_values[index : index + highlight_window])
            for index in range(0, len(rms_values), highlight_window)
            if rms_values[index : index + highlight_window]
        ]
        if window_means:
            highlight_index = max(range(len(window_means)), key=window_means.__getitem__)
            lower_half = sorted(range(len(window_means)), key=window_means.__getitem__)[: max(1, len(window_means) // 2)]
            gentle_index = min(lower_half, key=lambda index: abs(index - len(window_means) * 0.65))
    duration = float(probe.get("durationSeconds") or 0.0)
    highlight_start = min(max(0.0, duration - 12.0), highlight_index * 12.0)
    gentle_start = min(max(0.0, duration - 12.0), gentle_index * 12.0)
    role_scores = {
        "opening_hook": clamp(hard_score * 0.46 + energy * 0.26 + dynamics * 0.16 + melodic_score * 0.12),
        "scenic_drone": clamp(hard_score * 0.28 + melodic_score * 0.34 + dynamics * 0.22 + energy * 0.16),
        "driving_momentum": clamp(hard_score * 0.56 + energy * 0.22 + percussive * 0.16 + tempo_score * 0.06),
        "transition_bridge": clamp(hard_score * 0.38 + percussive * 0.30 + dynamics * 0.18 + energy * 0.14),
        "lived_in_texture": clamp(calm_score * 0.40 + melodic_score * 0.34 + dynamics * 0.16 + (1.0 - hard_score) * 0.10),
        "authentic_speech_bed": clamp(calm_score * 0.54 + melodic_score * 0.24 + (1.0 - energy) * 0.12 + dynamics * 0.10),
        "ending_aftertaste": clamp(
            melodic_score * 0.38 + calm_score * 0.38 + dynamics * 0.14 + energy * 0.10 - hard_score * 0.30
        ),
    }
    return {
        "path": str(path),
        **probe,
        "analysis": {
            "decodedSeconds": round(len(samples) / SAMPLE_RATE, 3),
            "bpm": round(bpm, 2),
            "bpmConfidence": round(bpm_confidence, 4),
            "energyScore": round(energy, 4),
            "hardScore": round(hard_score, 4),
            "calmScore": round(calm_score, 4),
            "melodicScore": round(melodic_score, 4),
            "percussiveScore": round(percussive, 4),
            "brightnessScore": round(brightness, 4),
            "dynamicRangeDb": round(dynamics_db, 3),
            "hardTitleKeywordHits": keyword_hits,
            "highlightStartSeconds": round(highlight_start, 3),
            "gentleStartSeconds": round(gentle_start, 3),
        },
        "roleScores": {key: round(value, 4) for key, value in role_scores.items()},
        "rightsStatus": "user_supplied_local_media_rights_unverified",
    }


def scan_music(directories: list[Path], recursive: bool) -> list[Path]:
    found: set[Path] = set()
    for directory in directories:
        if not directory.exists() or not directory.is_dir():
            continue
        iterator = directory.rglob("*") if recursive else directory.glob("*")
        for path in iterator:
            if path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS:
                found.add(path.resolve())
    return sorted(found, key=lambda path: str(path).lower())


def role_for_interval(start: float, end: float, target: float, clips: list[dict[str, Any]]) -> str:
    if start < min(35.0, target * 0.07):
        return "opening_hook"
    if end > target - min(40.0, target * 0.09):
        return "ending_aftertaste"
    overlaps = [
        row
        for row in clips
        if float(row.get("timelineEndSeconds") or 0.0) > start
        and float(row.get("timelineStartSeconds") or 0.0) < end
    ]
    if any(row.get("includeSourceAudio") and row.get("syncSoundMode") == "authentic_sync_speech" for row in overlaps):
        return "authentic_speech_bed"
    families = [str(row.get("deviceFamily") or "") for row in overlaps]
    roles = [str(row.get("role") or "") for row in overlaps]
    if "drone" in families:
        return "scenic_drone"
    if "action_camera" in families:
        return "driving_momentum"
    if any("bridge" in role for role in roles):
        return "transition_bridge"
    return "lived_in_texture"


def timeline_segments(blueprint: dict[str, Any] | None, target_seconds: float) -> list[dict[str, Any]]:
    target = float((blueprint or {}).get("targetDurationSeconds") or target_seconds or 0.0)
    if target <= 0:
        return []
    clips = [row for row in (blueprint or {}).get("clips") or [] if isinstance(row, dict)]
    bucket = 24.0 if target >= 240.0 else max(12.0, target / 8.0)
    raw = []
    cursor = 0.0
    while cursor < target - 0.05:
        end = min(target, cursor + bucket)
        raw.append({"timelineStartSeconds": cursor, "timelineEndSeconds": end, "musicRole": role_for_interval(cursor, end, target, clips)})
        cursor = end
    merged: list[dict[str, Any]] = []
    for row in raw:
        if merged and merged[-1]["musicRole"] == row["musicRole"]:
            merged[-1]["timelineEndSeconds"] = row["timelineEndSeconds"]
        else:
            merged.append(dict(row))
    return merged


def select_placements(tracks: list[dict[str, Any]], segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not tracks:
        return []
    placements = []
    previous_path = ""
    role_usage: dict[tuple[str, str], int] = {}
    gains = {
        "opening_hook": -16.0,
        "scenic_drone": -17.0,
        "driving_momentum": -16.0,
        "transition_bridge": -16.0,
        "lived_in_texture": -18.0,
        "authentic_speech_bed": -17.0,
        "ending_aftertaste": -18.0,
    }
    for index, segment in enumerate(segments):
        role = str(segment["musicRole"])
        ranked = sorted(
            tracks,
            key=lambda track: (
                -float((track.get("roleScores") or {}).get(role) or 0.0)
                + role_usage.get((role, str(track.get("path"))), 0) * 0.16
                + (
                    0.22
                    if str(track.get("path")) == previous_path
                    and len(tracks) > 1
                    and role not in {"authentic_speech_bed", "ending_aftertaste"}
                    else 0.0
                ),
                str(track.get("path")),
            ),
        )
        selected = ranked[0]
        path = str(selected.get("path"))
        role_usage[(role, path)] = role_usage.get((role, path), 0) + 1
        previous_path = path
        analysis = selected.get("analysis") or {}
        source_start = (
            float(analysis.get("gentleStartSeconds") or 0.0)
            if role in {"lived_in_texture", "authentic_speech_bed", "ending_aftertaste"}
            else float(analysis.get("highlightStartSeconds") or 0.0)
        )
        start = float(segment["timelineStartSeconds"])
        end = float(segment["timelineEndSeconds"])
        placements.append(
            {
                "placementId": f"music-{index + 1:03d}",
                "musicRole": role,
                "timelineStartSeconds": round(start, 3),
                "timelineEndSeconds": round(end, 3),
                "durationSeconds": round(end - start, 3),
                "path": path,
                "title": selected.get("title"),
                "artist": selected.get("artist"),
                "sourceStartSeconds": round(source_start, 3),
                "gainDb": gains.get(role, -17.0),
                "fadeInSeconds": 1.2 if index else 0.8,
                "fadeOutSeconds": 1.6,
                "roleScore": (selected.get("roleScores") or {}).get(role),
                "hardScore": analysis.get("hardScore"),
                "bpm": analysis.get("bpm"),
                "selectionReason": "local audio features plus timeline camera/story role",
                "rightsStatus": selected.get("rightsStatus"),
            }
        )
    return placements


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Local Music Placement Plan",
        "",
        f"Status: `{report['status']}`",
        "",
        "## Summary",
        "",
        "```json",
        json.dumps(report.get("summary") or {}, ensure_ascii=False, indent=2),
        "```",
        "",
        "## Placements",
    ]
    if not report.get("placements"):
        lines.append("- No local music files were available. Final delivery must not substitute a tone or hum.")
    for row in report.get("placements") or []:
        lines.append(
            f"- `{row['timelineStartSeconds']:.1f}-{row['timelineEndSeconds']:.1f}s` "
            f"`{row['musicRole']}`: {row.get('title') or Path(row['path']).name} "
            f"(BPM {row.get('bpm')}, hard {row.get('hardScore')}, gain {row.get('gainDb')} dB)"
        )
    lines.extend(
        [
            "",
            "## Contract",
            "",
            "- Only real user-supplied local music is eligible; a generated tone, hum, or diagnostic beep is never BGM.",
            "- Hard tracks may drive drone reveals, road momentum, and motivated transitions; authentic speech keeps priority.",
            "- A3 must cover the full intended film and duck around approved A1 sync speech.",
            "- Rights remain the user's responsibility unless a traceable license is attached.",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    project_dir = Path(args.project_dir).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else project_dir / "music_library_plan"
    directories = [Path(value).expanduser().resolve() for value in args.music_dir]
    blueprint_path = Path(args.blueprint).expanduser().resolve() if args.blueprint else None
    blueprint = load_json(blueprint_path) if blueprint_path else None
    paths = scan_music(directories, args.recursive)
    tracks = [analyze_track(path, args.max_analysis_seconds) for path in paths]
    tracks = [row for row in tracks if row.get("durationSeconds") and row.get("audioStreams")]
    segments = timeline_segments(blueprint if isinstance(blueprint, dict) else None, args.target_duration_seconds)
    placements = select_placements(tracks, segments)
    blockers = []
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        blockers.append("ffmpeg and ffprobe are required for local music analysis")
    if not tracks:
        blockers.append("no decodable local music files were supplied")
    status = "blocked" if blockers and not tracks else "ready_with_local_music_placement_plan"
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "projectDir": str(project_dir),
        "inputs": {
            "musicDirs": [str(path) for path in directories],
            "blueprint": str(blueprint_path) if blueprint_path else None,
            "recursive": args.recursive,
        },
        "summary": {
            "localMusicFileCount": len(paths),
            "analyzedTrackCount": len(tracks),
            "timelineSegmentCount": len(segments),
            "placementCount": len(placements),
            "plannedCoverageSeconds": round(sum(row["durationSeconds"] for row in placements), 3),
            "hardTrackCount": sum(1 for row in tracks if float((row.get("analysis") or {}).get("hardScore") or 0) >= 0.62),
            "generatedToneUsed": False,
            "sourceFilesModified": False,
        },
        "tracks": tracks,
        "timelineSegments": segments,
        "placements": placements,
        "mixPolicy": {
            "track": "A3",
            "normalTargetDb": -17.0,
            "speechDuckTargetDb": -25.0,
            "duckAttackSeconds": 0.35,
            "duckReleaseSeconds": 0.7,
            "fullCoverageRequired": True,
            "generatedToneForbidden": True,
        },
        "blockers": blockers,
        "warnings": ["Local music rights were not verified by this analyzer."] if tracks else [],
        "safety": {
            "modifiesMusicFiles": False,
            "modifiesSourceFootage": False,
            "downloadsMusic": False,
            "externalCloudCalls": False,
            "writesResolve": False,
        },
    }
    write_json(output_dir / "music_library_plan.json", report)
    write_markdown(output_dir / "music_library_plan.md", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze local music and place it against a travel-film timeline.")
    parser.add_argument("--project-dir", required=True)
    parser.add_argument("--music-dir", action="append", default=[])
    parser.add_argument("--blueprint")
    parser.add_argument("--output-dir")
    parser.add_argument("--target-duration-seconds", type=float, default=1200.0)
    parser.add_argument("--max-analysis-seconds", type=float, default=180.0)
    parser.add_argument("--recursive", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

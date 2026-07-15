#!/usr/bin/env python3
"""Analyze a local long-form reference video into a reusable style profile."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import statistics
from datetime import datetime
from pathlib import Path
from typing import Any


FRAME_W = 426
FRAME_H = 240
TIMELINE_SHEET_COLS = 5
TIMELINE_SHEET_ROWS = 5
BOUNDARY_OFFSETS_SECONDS = (-0.20, -1 / 30, 1 / 30, 0.20)


def default_reference_video() -> str | None:
    configured = os.environ.get("TRAVEL_VIDEO_REFERENCE")
    if not configured:
        return None
    return str(Path(configured).expanduser())


def run_json(cmd: list[str]) -> Any:
    result = subprocess.run(cmd, check=False, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "command failed")
    return json.loads(result.stdout)


def probe(path: Path) -> dict[str, Any]:
    return run_json(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,size,bit_rate:stream=index,codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,duration,bit_rate,nb_frames",
            "-of",
            "json",
            str(path),
        ]
    )


def frame_rate_value(value: str | None) -> float | None:
    if not value or value == "0/0":
        return None
    if "/" in value:
        num, den = value.split("/", 1)
        try:
            denominator = float(den)
            return float(num) / denominator if denominator else None
        except ValueError:
            return None
    try:
        return float(value)
    except ValueError:
        return None


def video_summary(data: dict[str, Any]) -> dict[str, Any]:
    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
    audio = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), {})
    fmt = data.get("format") or {}
    width = int(video.get("width") or 0)
    height = int(video.get("height") or 0)
    duration = float(fmt.get("duration") or video.get("duration") or 0)
    frame_rate = frame_rate_value(video.get("avg_frame_rate") or video.get("r_frame_rate"))
    return {
        "durationSeconds": duration,
        "durationMinutes": round(duration / 60, 2) if duration else 0,
        "width": width,
        "height": height,
        "aspectRatio": round(width / height, 4) if height else 0,
        "frameRate": round(frame_rate, 3) if frame_rate else None,
        "containerBitrateMbps": round(float(fmt.get("bit_rate") or 0) / 1_000_000, 3),
        "videoBitrateMbps": round(float(video.get("bit_rate") or 0) / 1_000_000, 3),
        "videoCodec": video.get("codec_name"),
        "audioCodec": audio.get("codec_name"),
        "audioBitrateMbps": round(float(audio.get("bit_rate") or 0) / 1_000_000, 3) if audio else 0,
        "audioStreams": len([s for s in data.get("streams", []) if s.get("codec_type") == "audio"]),
        "videoStreams": len([s for s in data.get("streams", []) if s.get("codec_type") == "video"]),
    }


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * fraction)))
    return ordered[index]


def run_text(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=False, capture_output=True, text=True)


def parse_scene_score_rows(text: str) -> list[dict[str, float]]:
    rows: list[dict[str, float]] = []
    second: float | None = None
    for line in text.splitlines():
        timestamp = re.search(r"pts_time:([0-9.]+)", line)
        if timestamp:
            try:
                second = float(timestamp.group(1))
            except ValueError:
                second = None
            continue
        score = re.search(r"lavfi\.scene_score=([0-9.]+)", line)
        if not score or second is None:
            continue
        try:
            rows.append({"second": second, "score": float(score.group(1))})
        except ValueError:
            continue
    return rows


def select_boundary_candidates(
    rows: list[dict[str, float]],
    *,
    requested_threshold: float,
    frame_rate: float,
    min_separation_seconds: float = 1.0,
) -> tuple[list[dict[str, float]], dict[str, Any]]:
    if not rows:
        return [], {
            "adaptiveCandidateThreshold": requested_threshold,
            "rawThresholdFrameCount": 0,
            "localPeakCount": 0,
            "suppressedCandidateFrameCount": 0,
        }
    scores = [float(row["score"]) for row in rows]
    p99 = percentile(scores, 0.99)
    adaptive_threshold = max(0.001, min(float(requested_threshold), max(0.02, p99)))
    local_radius = max(2, round(max(1.0, frame_rate) * 0.5))
    local_peaks: list[dict[str, float]] = []
    for index, row in enumerate(rows):
        score = float(row["score"])
        if score < adaptive_threshold:
            continue
        neighborhood = rows[max(0, index - local_radius) : index + local_radius + 1]
        if score >= max(float(item["score"]) for item in neighborhood):
            local_peaks.append(row)

    selected: list[dict[str, float]] = []
    for row in sorted(local_peaks, key=lambda item: float(item["score"]), reverse=True):
        second = float(row["second"])
        if second < 0.25:
            continue
        if all(abs(second - float(kept["second"])) >= min_separation_seconds for kept in selected):
            selected.append(row)
    selected.sort(key=lambda item: float(item["second"]))
    for index, row in enumerate(selected, start=1):
        row["candidateIndex"] = index
    raw_threshold_frames = sum(1 for score in scores if score >= adaptive_threshold)
    return selected, {
        "adaptiveCandidateThreshold": round(adaptive_threshold, 6),
        "scoreP99": round(p99, 6),
        "rawThresholdFrameCount": raw_threshold_frames,
        "localPeakCount": len(local_peaks),
        "suppressedCandidateFrameCount": max(0, raw_threshold_frames - len(selected)),
        "minimumCandidateSeparationSeconds": min_separation_seconds,
    }


def detect_scene_cuts(
    path: Path,
    threshold: float,
    *,
    duration: float,
    frame_rate: float,
) -> dict[str, Any]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {"status": "skipped", "reason": "ffmpeg not found", "sceneThreshold": threshold}
    result = run_text(
        [
            ffmpeg,
            "-hide_banner",
            "-i",
            str(path),
            "-an",
            "-vf",
            "scale=320:-2,select='gte(scene,0)',metadata=print:key=lavfi.scene_score:file=-",
            "-f",
            "null",
            "-",
        ]
    )
    if result.returncode != 0:
        return {
            "status": "failed",
            "reason": (result.stderr or result.stdout).strip()[-1200:],
            "sceneThreshold": threshold,
        }
    score_rows = parse_scene_score_rows(result.stdout)
    candidates, suppression = select_boundary_candidates(
        score_rows,
        requested_threshold=threshold,
        frame_rate=frame_rate,
    )
    timestamps = [round(float(row["second"]), 3) for row in candidates]
    cut_points = [0.0, *sorted(set(timestamps))]
    if duration > 0 and (not cut_points or cut_points[-1] < duration):
        cut_points.append(duration)
    shot_lengths = [
        round(max(0.0, cut_points[index + 1] - cut_points[index]), 3)
        for index in range(len(cut_points) - 1)
        if cut_points[index + 1] > cut_points[index]
    ]
    expected_frame_count = round(duration * frame_rate) if duration > 0 and frame_rate > 0 else 0
    decoded_frame_count = len(score_rows)
    frame_coverage = decoded_frame_count / expected_frame_count if expected_frame_count else 0.0
    last_score_second = float(score_rows[-1]["second"]) if score_rows else 0.0
    time_coverage = min(1.0, last_score_second / duration) if duration > 0 else 0.0
    high_confidence = [row for row in candidates if float(row["score"]) >= threshold]
    return {
        "status": "analyzed",
        "sceneThreshold": threshold,
        "sceneScoreFrameCount": decoded_frame_count,
        "expectedFrameCount": expected_frame_count,
        "fullDecodeFrameCoverage": round(frame_coverage, 5),
        "fullDecodeTimeCoverage": round(time_coverage, 5),
        "fullDecodeCoveragePassed": frame_coverage >= 0.95 and time_coverage >= 0.95,
        "firstDecodedSecond": round(float(score_rows[0]["second"]), 3) if score_rows else None,
        "lastDecodedSecond": round(last_score_second, 3) if score_rows else None,
        **suppression,
        "sceneCutCount": len(timestamps),
        "boundaryCandidateCount": len(timestamps),
        "highConfidenceSceneCutCount": len(high_confidence),
        "estimatedShotCount": len(shot_lengths),
        "sceneCutTimestampsSeconds": timestamps[:500],
        "boundaryCandidates": [
            {
                "candidateIndex": int(row["candidateIndex"]),
                "second": round(float(row["second"]), 3),
                "timecode": seconds_to_timecode(float(row["second"])),
                "score": round(float(row["score"]), 6),
                "requiresHumanConfirmation": True,
            }
            for row in candidates[:500]
        ],
        "truncatedSceneCuts": max(0, len(timestamps) - 500),
        "averageShotLengthSeconds": round(statistics.fmean(shot_lengths), 3) if shot_lengths else 0,
        "medianShotLengthSeconds": round(statistics.median(shot_lengths), 3) if shot_lengths else 0,
        "p10ShotLengthSeconds": round(percentile(shot_lengths, 0.10), 3),
        "p90ShotLengthSeconds": round(percentile(shot_lengths, 0.90), 3),
        "longShotCountOver20s": sum(1 for value in shot_lengths if value >= 20),
        "shortShotCountUnder3s": sum(1 for value in shot_lengths if 0 < value <= 3),
        "estimateConfidence": "candidate_boundaries_require_human_confirmation",
        "warning": "Automated scene scores are navigation evidence, not final editorial truth; confirm stylized transitions and fast-motion false positives in the boundary sheets.",
    }


def make_audio_evidence(path: Path, output_dir: Path) -> dict[str, Any]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {"waveform": None, "spectrogram": None}
    outputs = {
        "waveform": output_dir / "reference_audio_waveform.png",
        "spectrogram": output_dir / "reference_audio_spectrogram.png",
    }
    commands = {
        "waveform": [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(path),
            "-vn",
            "-filter_complex",
            "showwavespic=s=1600x320:colors=0x1677ff",
            "-frames:v",
            "1",
            str(outputs["waveform"]),
        ],
        "spectrogram": [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(path),
            "-vn",
            "-lavfi",
            "showspectrumpic=s=1600x600:legend=disabled:scale=log",
            "-frames:v",
            "1",
            str(outputs["spectrogram"]),
        ],
    }
    result: dict[str, Any] = {}
    for key, command in commands.items():
        completed = run_text(command)
        result[key] = str(outputs[key]) if completed.returncode == 0 and outputs[key].exists() else None
    return result


def analyze_audio(path: Path, output_dir: Path) -> dict[str, Any]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {"status": "skipped", "reason": "ffmpeg not found"}
    volume = run_text([ffmpeg, "-hide_banner", "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-"])
    silence = run_text(
        [
            ffmpeg,
            "-hide_banner",
            "-i",
            str(path),
            "-vn",
            "-af",
            "silencedetect=noise=-45dB:d=1",
            "-f",
            "null",
            "-",
        ]
    )
    out: dict[str, Any] = {"status": "analyzed"}
    text = volume.stderr
    for key, pattern in {
        "meanVolumeDb": r"mean_volume:\s*([-0-9.]+) dB",
        "maxVolumeDb": r"max_volume:\s*([-0-9.]+) dB",
    }.items():
        match = re.search(pattern, text)
        if match:
            out[key] = float(match.group(1))
    silence_events = []
    starts: list[float] = []
    for line in silence.stderr.splitlines():
        start = re.search(r"silence_start:\s*([0-9.]+)", line)
        if start:
            starts.append(float(start.group(1)))
            continue
        end = re.search(r"silence_end:\s*([0-9.]+)\s*\|\s*silence_duration:\s*([0-9.]+)", line)
        if end:
            start_value = starts.pop(0) if starts else None
            silence_events.append(
                {
                    "startSeconds": round(start_value, 3) if start_value is not None else None,
                    "endSeconds": round(float(end.group(1)), 3),
                    "durationSeconds": round(float(end.group(2)), 3),
                }
            )
    out["silenceEventCount"] = len(silence_events)
    out["silenceEvents"] = silence_events[:100]
    out["truncatedSilenceEvents"] = max(0, len(silence_events) - 100)
    out["totalDetectedSilenceSeconds"] = round(sum(float(item["durationSeconds"]) for item in silence_events), 3)
    out["wholeFilmAudioEvidence"] = make_audio_evidence(path, output_dir)
    if volume.returncode != 0:
        out["volumeWarning"] = volume.stderr.strip()[-800:]
    if silence.returncode != 0:
        out["silenceWarning"] = silence.stderr.strip()[-800:]
    return out


def sample_times(duration: float, frames: int) -> list[float]:
    if duration <= 0 or frames <= 0:
        return []
    margin = min(8.0, duration * 0.01)
    start = margin
    end = max(start, duration - margin)
    if frames == 1:
        return [round(duration / 2, 3)]
    return [round(start + (end - start) * index / (frames - 1), 3) for index in range(frames)]


def extract_sample_frames(path: Path, output_dir: Path, times: list[float]) -> list[dict[str, Any]]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return []
    frames_dir = output_dir / "reference_frame_samples"
    if frames_dir.exists():
        shutil.rmtree(frames_dir)
    frames_dir.mkdir(parents=True, exist_ok=True)
    samples: list[dict[str, Any]] = []
    for index, second in enumerate(times, start=1):
        frame_path = frames_dir / f"{index:03d}_{second:08.3f}s.jpg"
        result = subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-ss",
                f"{second:.3f}",
                "-i",
                str(path),
                "-frames:v",
                "1",
                "-vf",
                f"scale={FRAME_W}:{FRAME_H}:force_original_aspect_ratio=decrease,pad={FRAME_W}:{FRAME_H}:(ow-iw)/2:(oh-ih)/2:black",
                "-q:v",
                "2",
                str(frame_path),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        if result.returncode == 0 and frame_path.exists():
            samples.append(
                {
                    "index": index,
                    "second": second,
                    "timecode": seconds_to_timecode(second),
                    "framePath": str(frame_path),
                    "visualReviewPrompt": "Classify as transport, street, lived-in detail, landmark, food/interior, talking-head, title/context insert, or scenic breathing shot.",
                }
            )
    return samples


def make_labeled_contact_sheet(samples: list[dict[str, Any]], output: Path) -> Path | None:
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None
    if not samples:
        return None
    cols = 6
    rows = math.ceil(len(samples) / cols)
    label_h = 34
    sheet = Image.new("RGB", (cols * FRAME_W, rows * (FRAME_H + label_h)), "white")
    draw = ImageDraw.Draw(sheet)
    for sample in samples:
        path = Path(sample["framePath"])
        if not path.exists():
            continue
        image = Image.open(path).convert("RGB")
        index = int(sample["index"]) - 1
        x = (index % cols) * FRAME_W
        y = (index // cols) * (FRAME_H + label_h)
        sheet.paste(image, (x, y))
        label = f"{sample['index']:02d} {sample['timecode']}"
        draw.rectangle((x, y + FRAME_H, x + FRAME_W, y + FRAME_H + label_h), fill=(245, 245, 245))
        draw.text((x + 8, y + FRAME_H + 9), label, fill=(20, 20, 20))
    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output, quality=92)
    return output


def make_contact_sheet(path: Path, output: Path, frames: int = 24) -> Path | None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None
    data = probe(path)
    duration = float(data.get("format", {}).get("duration") or 0)
    if duration <= 0:
        return None
    fps_expr = f"fps={frames / duration:.8f},scale=360:-1,tile=6x4"
    output.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [ffmpeg, "-y", "-i", str(path), "-frames:v", "1", "-vf", fps_expr, str(output)],
        check=False,
        capture_output=True,
        text=True,
    )
    return output if result.returncode == 0 and output.exists() else None


def make_ffmpeg_tile_sheets(
    *,
    frame_pattern: Path,
    output_pattern: Path,
    frame_count: int,
    cols: int,
    rows: int,
) -> list[str]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or frame_count <= 0:
        return []
    output_pattern.parent.mkdir(parents=True, exist_ok=True)
    for stale in output_pattern.parent.glob(output_pattern.name.replace("%03d", "*")):
        stale.unlink()
    sheet_count = math.ceil(frame_count / (cols * rows))
    result = run_text(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-framerate",
            "1",
            "-start_number",
            "1",
            "-i",
            str(frame_pattern),
            "-vf",
            f"tile={cols}x{rows}:nb_frames={cols * rows}:padding=4:margin=4:color=white",
            "-frames:v",
            str(sheet_count),
            str(output_pattern),
        ]
    )
    outputs = sorted(output_pattern.parent.glob(output_pattern.name.replace("%03d", "*")))
    return [str(path) for path in outputs] if result.returncode == 0 and len(outputs) == sheet_count else []


def make_timeline_sheets(rows: list[dict[str, Any]], output_dir: Path) -> list[str]:
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return make_ffmpeg_tile_sheets(
            frame_pattern=output_dir / "timeline_strip_frames" / "timeline_%06d.jpg",
            output_pattern=output_dir / "timeline_strip_sheets" / "timeline_sheet_%03d.jpg",
            frame_count=len(rows),
            cols=TIMELINE_SHEET_COLS,
            rows=TIMELINE_SHEET_ROWS,
        )
    sheets_dir = output_dir / "timeline_strip_sheets"
    sheets_dir.mkdir(parents=True, exist_ok=True)
    per_sheet = TIMELINE_SHEET_COLS * TIMELINE_SHEET_ROWS
    label_h = 30
    outputs: list[str] = []
    for sheet_index, start in enumerate(range(0, len(rows), per_sheet), start=1):
        group = rows[start : start + per_sheet]
        sheet = Image.new(
            "RGB",
            (TIMELINE_SHEET_COLS * FRAME_W, TIMELINE_SHEET_ROWS * (FRAME_H + label_h)),
            "white",
        )
        draw = ImageDraw.Draw(sheet)
        for local_index, row in enumerate(group):
            frame_path = Path(str(row["framePath"]))
            if not frame_path.exists():
                continue
            with Image.open(frame_path) as source:
                frame = source.convert("RGB")
            x = (local_index % TIMELINE_SHEET_COLS) * FRAME_W
            y = (local_index // TIMELINE_SHEET_COLS) * (FRAME_H + label_h)
            sheet.paste(frame, (x, y))
            draw.rectangle((x, y + FRAME_H, x + FRAME_W, y + FRAME_H + label_h), fill=(248, 248, 248))
            draw.text(
                (x + 7, y + FRAME_H + 8),
                f"{int(row['index']):04d} {row['timecode']}",
                fill=(20, 20, 20),
            )
        output = sheets_dir / f"timeline_sheet_{sheet_index:03d}.jpg"
        sheet.save(output, quality=90)
        outputs.append(str(output))
    return outputs


def extract_timeline_strip(
    path: Path,
    output_dir: Path,
    *,
    duration: float,
    interval_seconds: float,
) -> dict[str, Any]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {"status": "skipped", "reason": "ffmpeg not found"}
    interval_seconds = max(0.5, float(interval_seconds))
    frames_dir = output_dir / "timeline_strip_frames"
    sheets_dir = output_dir / "timeline_strip_sheets"
    if frames_dir.exists():
        shutil.rmtree(frames_dir)
    if sheets_dir.exists():
        shutil.rmtree(sheets_dir)
    frames_dir.mkdir(parents=True, exist_ok=True)
    result = run_text(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(path),
            "-an",
            "-vf",
            (
                f"fps=1/{interval_seconds:.6f},"
                f"scale={FRAME_W}:{FRAME_H}:force_original_aspect_ratio=decrease,"
                f"pad={FRAME_W}:{FRAME_H}:(ow-iw)/2:(oh-ih)/2:black"
            ),
            "-q:v",
            "3",
            str(frames_dir / "timeline_%06d.jpg"),
        ]
    )
    paths = sorted(frames_dir.glob("timeline_*.jpg"))
    if result.returncode != 0 or not paths:
        return {
            "status": "failed",
            "reason": (result.stderr or result.stdout).strip()[-1200:],
            "intervalSeconds": interval_seconds,
        }
    rows = [
        {
            "index": index,
            "second": round(min(duration, (index - 1) * interval_seconds), 3),
            "timecode": seconds_to_timecode(min(duration, (index - 1) * interval_seconds)),
            "framePath": str(frame_path),
        }
        for index, frame_path in enumerate(paths, start=1)
    ]
    sheets = make_timeline_sheets(rows, output_dir)
    manifest = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": "timeline_strip_extracted",
        "referencePath": str(path),
        "durationSeconds": duration,
        "intervalSeconds": interval_seconds,
        "frameCount": len(rows),
        "firstSecond": rows[0]["second"],
        "lastSecond": rows[-1]["second"],
        "sheets": sheets,
        "frames": rows,
        "reviewInstruction": "Review every sheet in numerical order from the opening through the ending; these frames are navigation evidence, not permission to skip playback around transitions or audio decisions.",
    }
    manifest_path = output_dir / "timeline_strip_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "status": "extracted",
        "intervalSeconds": interval_seconds,
        "frameCount": len(rows),
        "firstSecond": rows[0]["second"],
        "lastSecond": rows[-1]["second"],
        "timelineCoverage": round(min(1.0, (float(rows[-1]["second"]) + interval_seconds) / duration), 5)
        if duration > 0
        else 0.0,
        "manifestPath": str(manifest_path),
        "sheetCount": len(sheets),
        "sheetPaths": sheets,
        "individualFrameDirectory": str(frames_dir),
        "allSheetsExist": bool(sheets) and all(Path(sheet).exists() for sheet in sheets),
        "sheetGenerationAvailable": bool(sheets),
    }


def make_boundary_sheets(rows: list[dict[str, Any]], output_dir: Path) -> list[str]:
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return make_ffmpeg_tile_sheets(
            frame_pattern=output_dir / "boundary_candidate_frames" / "boundary_%06d.jpg",
            output_pattern=output_dir / "boundary_candidate_sheets" / "boundary_sheet_%03d.jpg",
            frame_count=len(rows),
            cols=len(BOUNDARY_OFFSETS_SECONDS),
            rows=8,
        )
    if not rows:
        return []
    sheets_dir = output_dir / "boundary_candidate_sheets"
    sheets_dir.mkdir(parents=True, exist_ok=True)
    candidate_indexes = sorted({int(row["candidateIndex"]) for row in rows})
    outputs: list[str] = []
    candidates_per_sheet = 8
    label_h = 29
    for sheet_index, start in enumerate(range(0, len(candidate_indexes), candidates_per_sheet), start=1):
        group = candidate_indexes[start : start + candidates_per_sheet]
        sheet = Image.new(
            "RGB",
            (len(BOUNDARY_OFFSETS_SECONDS) * 320, len(group) * (180 + label_h)),
            "white",
        )
        draw = ImageDraw.Draw(sheet)
        for row_index, candidate_index in enumerate(group):
            candidate_rows = [row for row in rows if int(row["candidateIndex"]) == candidate_index]
            for col_index, row in enumerate(candidate_rows):
                frame_path = Path(str(row["framePath"]))
                if not frame_path.exists():
                    continue
                with Image.open(frame_path) as source:
                    frame = source.convert("RGB").resize((320, 180))
                x = col_index * 320
                y = row_index * (180 + label_h)
                sheet.paste(frame, (x, y))
                draw.rectangle((x, y + 180, x + 320, y + 180 + label_h), fill=(248, 248, 248))
                draw.text(
                    (x + 5, y + 188),
                    f"{candidate_index:03d} {row['timecode']} {float(row['offsetSeconds']):+.3f}s score={float(row['score']):.3f}",
                    fill=(20, 20, 20),
                )
        output = sheets_dir / f"boundary_sheet_{sheet_index:03d}.jpg"
        sheet.save(output, quality=90)
        outputs.append(str(output))
    return outputs


def extract_boundary_evidence(
    path: Path,
    output_dir: Path,
    *,
    candidates: list[dict[str, Any]],
    frame_rate: float,
) -> dict[str, Any]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {"status": "skipped", "reason": "ffmpeg not found"}
    if not candidates:
        return {
            "status": "no_candidates",
            "candidateCount": 0,
            "frameCount": 0,
            "sheetCount": 0,
            "sheetPaths": [],
        }
    effective_rate = max(1.0, frame_rate)
    frames_dir = output_dir / "boundary_candidate_frames"
    sheets_dir = output_dir / "boundary_candidate_sheets"
    if frames_dir.exists():
        shutil.rmtree(frames_dir)
    if sheets_dir.exists():
        shutil.rmtree(sheets_dir)
    frames_dir.mkdir(parents=True, exist_ok=True)
    mapping: list[dict[str, Any]] = []
    frame_numbers: list[int] = []
    used_numbers: set[int] = set()
    for candidate in candidates:
        for offset in BOUNDARY_OFFSETS_SECONDS:
            number = max(0, round((float(candidate["second"]) + offset) * effective_rate))
            while number in used_numbers:
                number += 1
            used_numbers.add(number)
            frame_numbers.append(number)
            mapping.append(
                {
                    "candidateIndex": int(candidate["candidateIndex"]),
                    "second": float(candidate["second"]),
                    "timecode": str(candidate["timecode"]),
                    "score": float(candidate["score"]),
                    "offsetSeconds": offset,
                    "frameNumber": number,
                }
            )
    expression = "+".join(f"eq(n\\,{number})" for number in frame_numbers)
    result = run_text(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(path),
            "-an",
            "-vf",
            f"select='{expression}',scale=320:180:force_original_aspect_ratio=decrease,pad=320:180:(ow-iw)/2:(oh-ih)/2:black",
            "-vsync",
            "0",
            str(frames_dir / "boundary_%06d.jpg"),
        ]
    )
    paths = sorted(frames_dir.glob("boundary_*.jpg"))
    if result.returncode != 0 or len(paths) != len(mapping):
        return {
            "status": "failed",
            "reason": (result.stderr or result.stdout).strip()[-1200:],
            "candidateCount": len(candidates),
            "expectedFrameCount": len(mapping),
            "frameCount": len(paths),
        }
    for row, frame_path in zip(mapping, paths):
        row["framePath"] = str(frame_path)
    sheets = make_boundary_sheets(mapping, output_dir)
    manifest = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": "boundary_candidates_extracted",
        "referencePath": str(path),
        "candidateCount": len(candidates),
        "frameCount": len(mapping),
        "sheetPaths": sheets,
        "candidates": mapping,
        "reviewInstruction": "Inspect every row across all offsets and classify it as a real cut, stylized transition, hidden cut, or fast-motion false positive before using pacing statistics as editorial truth.",
    }
    manifest_path = output_dir / "boundary_candidate_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "status": "extracted",
        "candidateCount": len(candidates),
        "frameCount": len(mapping),
        "manifestPath": str(manifest_path),
        "sheetCount": len(sheets),
        "sheetPaths": sheets,
        "allSheetsExist": bool(sheets) and all(Path(sheet).exists() for sheet in sheets),
        "sheetGenerationAvailable": bool(sheets),
    }


def build_full_timeline_review(
    path: Path,
    output_dir: Path,
    *,
    duration: float,
    frame_rate: float,
    pacing: dict[str, Any],
    audio: dict[str, Any],
    timeline_strip_seconds: float,
) -> dict[str, Any]:
    timeline = extract_timeline_strip(
        path,
        output_dir,
        duration=duration,
        interval_seconds=timeline_strip_seconds,
    )
    candidates = pacing.get("boundaryCandidates") if isinstance(pacing.get("boundaryCandidates"), list) else []
    all_candidates_included = len(candidates) == int(pacing.get("boundaryCandidateCount") or 0)
    boundaries = extract_boundary_evidence(
        path,
        output_dir,
        candidates=candidates,
        frame_rate=frame_rate,
    )
    decode_passed = bool(pacing.get("fullDecodeCoveragePassed"))
    timeline_passed = timeline.get("status") == "extracted" and float(timeline.get("timelineCoverage") or 0) >= 0.95
    boundary_passed = boundaries.get("status") in {"extracted", "no_candidates"}
    audio_evidence = audio.get("wholeFilmAudioEvidence") if isinstance(audio.get("wholeFilmAudioEvidence"), dict) else {}
    return {
        "status": "evidence_ready_human_review_required"
        if decode_passed and timeline_passed and boundary_passed and all_candidates_included
        else "blocked_incomplete_full_timeline_evidence",
        "required": True,
        "fullDecodeCoveragePassed": decode_passed,
        "sceneScoreFrameCount": int(pacing.get("sceneScoreFrameCount") or 0),
        "expectedFrameCount": int(pacing.get("expectedFrameCount") or 0),
        "fullDecodeFrameCoverage": pacing.get("fullDecodeFrameCoverage"),
        "fullDecodeTimeCoverage": pacing.get("fullDecodeTimeCoverage"),
        "timelineStrip": timeline,
        "boundaryEvidence": boundaries,
        "allBoundaryCandidatesIncluded": all_candidates_included,
        "wholeFilmAudioEvidence": audio_evidence,
        "humanReviewRequired": True,
        "automatedEvidenceDoesNotApproveLearning": True,
        "requiredHumanSequence": [
            "review every timeline sheet in order from opening to ending",
            "inspect every candidate boundary row and reject fast-motion false positives",
            "play the full film continuously around opening, phase changes, transitions, dialogue/BGM changes, and ending",
            "write non-copying observations and explicitly list weak reference habits that must not be inherited",
        ],
    }


def seconds_to_timecode(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    hours = total // 3600
    minutes = (total % 3600) // 60
    sec = total % 60
    return f"{hours:02d}:{minutes:02d}:{sec:02d}"


def style_targets(summary: dict[str, Any], pacing: dict[str, Any]) -> dict[str, Any]:
    avg = float(pacing.get("averageShotLengthSeconds") or 0)
    median = float(pacing.get("medianShotLengthSeconds") or 0)
    if avg <= 0:
        avg_range = [6, 42]
    else:
        lower = max(3.0, round(avg * 0.55, 1))
        upper = min(45.0, max(lower, round(avg * 1.65, 1)))
        avg_range = [lower, upper]
    return {
        "referenceDurationMinutes": summary.get("durationMinutes"),
        "longFormTarget": "20+ minute travel film with breathing room; do not compress into a short recap.",
        "frameRateGuidance": "Match source/project delivery, but final client exports should remain high-frame-rate when footage supports it.",
        "averageShotLengthTargetSeconds": avg_range,
        "medianShotLengthReferenceSeconds": round(median, 3),
        "structureTarget": [
            "transport and arrival moments",
            "street/city impression",
            "lived-in details such as food, hotel, waiting, conversations, interiors",
            "landmark payoff",
            "quiet bridge before the next day/place",
        ],
        "audioTarget": "BGM or intentional ambience should carry scenic/title/transition sections; do not let accidental camera voice lead those sections.",
        "textTarget": "Use frequent natural Chinese captions outside title-safe zones when voiceover is rejected.",
    }


def build_report(
    path: Path,
    output_dir: Path,
    skip_contact_sheet: bool,
    skip_scene_detect: bool,
    skip_audio_analysis: bool,
    scene_threshold: float,
    frames: int,
    skip_full_timeline_review: bool,
    timeline_strip_seconds: float,
) -> dict[str, Any]:
    data = probe(path)
    summary = video_summary(data)
    duration = float(summary.get("durationSeconds") or 0)
    video_streams = [s for s in data.get("streams", []) if s.get("codec_type") == "video"]
    audio_streams = [s for s in data.get("streams", []) if s.get("codec_type") == "audio"]
    output_dir.mkdir(parents=True, exist_ok=True)
    sample_rows = extract_sample_frames(path, output_dir, sample_times(duration, frames))
    contact = make_labeled_contact_sheet(sample_rows, output_dir / "reference_contact_sheet.jpg") if not skip_contact_sheet else None
    if not skip_contact_sheet:
        contact = contact or make_contact_sheet(path, output_dir / "reference_contact_sheet.jpg", frames=frames)
    pacing = {"status": "skipped", "reason": "disabled", "sceneThreshold": scene_threshold}
    if not skip_scene_detect:
        pacing = detect_scene_cuts(
            path,
            scene_threshold,
            duration=duration,
            frame_rate=float(summary.get("frameRate") or 0.0),
        )
    audio = {"status": "skipped", "reason": "disabled"}
    if not skip_audio_analysis:
        audio = analyze_audio(path, output_dir)
    full_timeline_review: dict[str, Any]
    if skip_full_timeline_review:
        full_timeline_review = {
            "status": "skipped_full_timeline_review",
            "required": True,
            "humanReviewRequired": True,
            "automatedEvidenceDoesNotApproveLearning": True,
        }
    elif pacing.get("status") != "analyzed":
        full_timeline_review = {
            "status": "blocked_missing_full_decode_scene_scores",
            "required": True,
            "humanReviewRequired": True,
            "automatedEvidenceDoesNotApproveLearning": True,
        }
    else:
        full_timeline_review = build_full_timeline_review(
            path,
            output_dir,
            duration=duration,
            frame_rate=float(summary.get("frameRate") or 0.0),
            pacing=pacing,
            audio=audio,
            timeline_strip_seconds=timeline_strip_seconds,
        )
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "referencePath": str(path),
        "durationSeconds": duration,
        "durationMinutes": round(duration / 60, 2),
        "summary": summary,
        "format": data.get("format", {}),
        "videoStreams": video_streams,
        "audioStreams": audio_streams,
        "pacingProfile": pacing,
        "audioProfile": audio,
        "fullTimelineReview": full_timeline_review,
        "sampleFrames": sample_rows,
        "contactSheet": str(contact) if contact else None,
        "styleTargets": style_targets(summary, pacing),
        "referenceUsageContract": {
            "allowed": "Use pacing, route rhythm, audio/text balance, and shot-category observations as non-copying guidance.",
            "forbidden": "Do not copy exact footage, title design, music, narration, subtitles, or creator branding.",
        },
        "fullReviewContract": {
            "requiredBeforeSkillLearning": True,
            "repairPlanScript": "prepare_reference_review_repair_plan.py",
            "requiredObservations": [
                "full decoded scene-score coverage plus every timeline strip sheet reviewed in order",
                "every candidate boundary classified as cut, transition, hidden cut, or motion false positive",
                "opening/title construction",
                "chapter rhythm and shot-function alternation",
                "transition language and bridge/breath/match balance",
                "ending aftertaste",
                "BGM/audio/caption behavior",
                "non-copying reusable Skill takeaways",
            ],
            "acceptedStatus": "ready_no_reference_review_repairs_needed",
            "automatedEvidenceAloneCanCloseReview": False,
        },
        "styleImplications": (
            [
                "This is long-form reference material, not a short recap.",
                "Use sparse narration and long visual passages.",
                "Treat chapter rhythm, transport, street texture, and emotional aftertaste as equal to landmark coverage.",
                "Use confirmed full-film observations rather than automated candidate counts as the pacing truth.",
            ]
            if duration >= 20 * 60
            else [
                "This is a short reference chapter; learn its scene and transition grammar without copying its total duration.",
                "Do not extrapolate its shot density into a 20-minute film without chapter-level breathing-room evidence.",
                "Treat route tasks, transport, lived-in texture, and ending state as reusable structure rather than exact timing.",
                "Use confirmed full-film observations rather than automated candidate counts as the pacing truth.",
            ]
        ),
    }
    (output_dir / "reference_analysis.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md = [
        "# Reference Analysis",
        "",
        f"Reference: `{path}`",
        f"Duration: {duration / 60:.2f} minutes",
        f"Primary video: `{summary['width']}x{summary['height']}` at `{summary['frameRate']}` fps",
        f"Bitrate: container `{summary['containerBitrateMbps']}` Mbps, video `{summary['videoBitrateMbps']}` Mbps",
        f"Video streams: {len(video_streams)}",
        f"Audio streams: {len(audio_streams)}",
    ]
    if contact:
        md.append(f"Contact sheet: `{contact}`")
    md.extend(
        [
            "",
            "## Full Timeline Evidence",
            f"- Evidence status: `{full_timeline_review.get('status')}`",
            f"- Full decode frame coverage: `{full_timeline_review.get('fullDecodeFrameCoverage')}`",
            f"- Timeline strip interval: `{(full_timeline_review.get('timelineStrip') or {}).get('intervalSeconds')}` seconds",
            f"- Timeline strip frames: `{(full_timeline_review.get('timelineStrip') or {}).get('frameCount', 0)}`",
            f"- Timeline strip sheets: `{(full_timeline_review.get('timelineStrip') or {}).get('sheetCount', 0)}`",
            f"- Boundary candidates: `{(full_timeline_review.get('boundaryEvidence') or {}).get('candidateCount', 0)}`",
            f"- Boundary sheets: `{(full_timeline_review.get('boundaryEvidence') or {}).get('sheetCount', 0)}`",
            "- Automated evidence is only a navigation pack. Human beginning-to-end review and candidate classification are still mandatory.",
            "",
            "## Pacing Profile",
            f"- Scene detection: `{pacing.get('status')}` at threshold `{pacing.get('sceneThreshold')}`",
            f"- Estimated shots: `{pacing.get('estimatedShotCount', 0)}`",
            f"- Average shot length: `{pacing.get('averageShotLengthSeconds', 0)}` seconds",
            f"- Median shot length: `{pacing.get('medianShotLengthSeconds', 0)}` seconds",
            f"- Long shots >=20s: `{pacing.get('longShotCountOver20s', 0)}`",
            f"- Short shots <=3s: `{pacing.get('shortShotCountUnder3s', 0)}`",
            "",
            "## Audio Profile",
            f"- Audio analysis: `{audio.get('status')}`",
            f"- Mean volume: `{audio.get('meanVolumeDb')}` dB",
            f"- Max volume: `{audio.get('maxVolumeDb')}` dB",
            f"- Detected silence: `{audio.get('totalDetectedSilenceSeconds', 0)}` seconds across `{audio.get('silenceEventCount', 0)}` events",
            "",
            "## Style Targets",
        ]
    )
    for key, value in report["styleTargets"].items():
        md.append(f"- `{key}`: {json.dumps(value, ensure_ascii=False)}")
    md.extend(["", "## Sample Frame Review Worksheet"])
    for sample in sample_rows:
        md.append(f"- `{sample['timecode']}` `{sample['framePath']}` - {sample['visualReviewPrompt']}")
    md.extend(
        [
            "",
            "## Full-Film Review Contract",
            "- Run `prepare_reference_review_repair_plan.py` after batch profiling.",
            "- Review every generated timeline sheet in order and classify every candidate boundary before using the pacing estimate.",
            "- Close the repair row with full-decode/timeline evidence, opening/title observations, chapter rhythm, transition language, ending aftertaste, BGM/audio/caption behavior, and non-copying Skill takeaways.",
            "- Do not treat this per-video analysis as complete reference learning until the repair plan returns `ready_no_reference_review_repairs_needed`.",
        ]
    )
    md.extend(["", "## Style Implications"])
    md.extend(f"- {item}" for item in report["styleImplications"])
    md.extend(
        [
            "",
            "## Usage Contract",
            f"- Allowed: {report['referenceUsageContract']['allowed']}",
            f"- Forbidden: {report['referenceUsageContract']['forbidden']}",
        ]
    )
    (output_dir / "reference_analysis.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze long-form travel reference video.")
    parser.add_argument("--reference", default=default_reference_video(), help="Reference video path. Defaults to TRAVEL_VIDEO_REFERENCE when set.")
    parser.add_argument("--output-dir", required=True, help="Output directory.")
    parser.add_argument("--skip-contact-sheet", action="store_true")
    parser.add_argument("--skip-scene-detect", action="store_true")
    parser.add_argument("--skip-audio-analysis", action="store_true")
    parser.add_argument("--scene-threshold", type=float, default=0.35)
    parser.add_argument("--frames", type=int, default=24)
    parser.add_argument("--timeline-strip-seconds", type=float, default=2.0)
    parser.add_argument("--skip-full-timeline-review", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if not args.reference:
        parser.error("--reference is required unless TRAVEL_VIDEO_REFERENCE is set")
    report = build_report(
        Path(args.reference).expanduser().resolve(),
        Path(args.output_dir).expanduser().resolve(),
        args.skip_contact_sheet,
        args.skip_scene_detect,
        args.skip_audio_analysis,
        args.scene_threshold,
        args.frames,
        args.skip_full_timeline_review,
        args.timeline_strip_seconds,
    )
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"Reference duration: {report['durationMinutes']} minutes")
        if report.get("contactSheet"):
            print(f"Contact sheet: {report['contactSheet']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

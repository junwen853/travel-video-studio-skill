#!/usr/bin/env python3
"""Detect persistent lower-frame vehicle obstructions and plan Resolve reframes."""

from __future__ import annotations

import argparse
import json
import math
import shutil
import statistics
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any


ANALYSIS_WIDTH = 320
ANALYSIS_HEIGHT = 180
RESOLVE_REFERENCE_HEIGHT = 2160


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


def probe_video(path: Path) -> dict[str, Any]:
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "format=duration:stream=width,height",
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
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {}


def extract_gray_frame(path: Path, second: float) -> bytes | None:
    proc = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{max(0.0, second):.3f}",
            "-i",
            str(path),
            "-frames:v",
            "1",
            "-vf",
            f"scale={ANALYSIS_WIDTH}:{ANALYSIS_HEIGHT}:force_original_aspect_ratio=disable,format=gray",
            "-f",
            "rawvideo",
            "-",
        ],
        check=False,
        capture_output=True,
    )
    expected = ANALYSIS_WIDTH * ANALYSIS_HEIGHT
    return proc.stdout[:expected] if proc.returncode == 0 and len(proc.stdout) >= expected else None


def sample_times(duration: float, count: int) -> list[float]:
    if duration <= 0:
        return []
    count = max(3, count)
    margin = min(1.0, duration * 0.08)
    start = margin
    end = max(start, duration - margin)
    if end <= start:
        return [duration / 2.0]
    return [start + (end - start) * index / (count - 1) for index in range(count)]


def region_stats(frame: bytes, boundary: int) -> dict[str, float]:
    width = ANALYSIS_WIDTH
    height = ANALYSIS_HEIGHT
    top = frame[: boundary * width]
    bottom = frame[boundary * width : height * width]
    if not top or not bottom:
        return {}
    top_mean = sum(top) / len(top)
    bottom_mean = sum(bottom) / len(bottom)
    dark_ratio = sum(1 for value in bottom if value <= 56) / len(bottom)
    very_dark_ratio = sum(1 for value in bottom if value <= 28) / len(bottom)
    lower_rows = []
    for row in range(boundary, height):
        pixels = frame[row * width : (row + 1) * width]
        lower_rows.append(sum(pixels) / width)
    row_stability = statistics.pstdev(lower_rows) if len(lower_rows) > 1 else 0.0
    contrast = top_mean - bottom_mean
    return {
        "topMean": top_mean,
        "bottomMean": bottom_mean,
        "darkRatio": dark_ratio,
        "veryDarkRatio": very_dark_ratio,
        "rowStability": row_stability,
        "contrast": contrast,
    }


def score_candidate(frames: list[bytes], crop_fraction: float) -> dict[str, Any]:
    boundary = max(1, min(ANALYSIS_HEIGHT - 1, round(ANALYSIS_HEIGHT * (1.0 - crop_fraction))))
    samples = [region_stats(frame, boundary) for frame in frames]
    samples = [row for row in samples if row]
    if not samples:
        return {"cropFraction": crop_fraction, "score": 0.0, "persistence": 0.0}
    valid = [
        row
        for row in samples
        if row["bottomMean"] <= 78.0
        and row["darkRatio"] >= 0.48
        and row["contrast"] >= 14.0
    ]
    persistence = len(valid) / len(samples)
    dark = statistics.median(row["darkRatio"] for row in samples)
    very_dark = statistics.median(row["veryDarkRatio"] for row in samples)
    contrast = statistics.median(row["contrast"] for row in samples)
    bottom_mean = statistics.median(row["bottomMean"] for row in samples)
    stability = statistics.median(row["rowStability"] for row in samples)
    score = (
        persistence * 0.42
        + dark * 0.28
        + very_dark * 0.10
        + max(0.0, min(1.0, contrast / 85.0)) * 0.16
        + max(0.0, min(1.0, (85.0 - bottom_mean) / 85.0)) * 0.08
        - max(0.0, min(1.0, stability / 70.0)) * 0.04
    )
    return {
        "cropFraction": round(crop_fraction, 3),
        "boundaryRow": boundary,
        "score": round(score, 4),
        "persistence": round(persistence, 4),
        "medianBottomMean": round(bottom_mean, 3),
        "medianDarkRatio": round(dark, 4),
        "medianVeryDarkRatio": round(very_dark, 4),
        "medianTopBottomContrast": round(contrast, 3),
    }


def analyze_path(path: Path, sample_count: int, min_score: float, min_persistence: float) -> dict[str, Any]:
    probe = probe_video(path)
    stream = (probe.get("streams") or [{}])[0]
    duration = as_float((probe.get("format") or {}).get("duration"))
    width = int(as_float(stream.get("width")))
    height = int(as_float(stream.get("height")))
    times = sample_times(duration, sample_count)
    frames = [frame for second in times if (frame := extract_gray_frame(path, second)) is not None]
    candidates = [score_candidate(frames, value / 100.0) for value in range(15, 36)]
    viable = [
        row
        for row in candidates
        if row.get("score", 0.0) >= min_score and row.get("persistence", 0.0) >= min_persistence
    ]
    best = None
    if viable:
        peak_score = max(row["score"] for row in viable)
        # A solid dashboard makes every smaller lower crop look equally black.
        # Choose the largest near-peak crop before scenery begins contaminating it.
        near_peak = [row for row in viable if row["score"] >= peak_score - 0.005]
        best = max(near_peak, key=lambda row: row["cropFraction"])
    detected = bool(best)
    crop_fraction = float(best.get("cropFraction") or 0.0) if best else 0.0
    zoom = min(1.6, 1.0 / max(0.62, 1.0 - crop_fraction)) if detected else 1.0
    source_height = height or 2160
    # Resolve's positive Tilt moves this image upward. Move it down after zooming
    # so the obstructed lower source region is cropped outside the output frame.
    tilt = -(crop_fraction * RESOLVE_REFERENCE_HEIGHT * zoom / 2.0) if detected else 0.0
    transform = {
        "ZoomGang": True,
        "ZoomX": round(zoom, 5),
        "ZoomY": round(zoom, 5),
        "Pan": 0.0,
        "Tilt": round(tilt, 3),
        "CropBottom": 0.0,
    }
    confidence = "high" if detected and best["score"] >= 0.78 and best["persistence"] >= 0.78 else "medium" if detected else "low"
    return {
        "sourcePath": str(path),
        "durationSeconds": round(duration, 3),
        "width": width,
        "height": height,
        "sampleTimesSeconds": [round(value, 3) for value in times],
        "decodedSampleCount": len(frames),
        "dashboardObstructionDetected": detected,
        "confidence": confidence,
        "cropBottomFraction": round(crop_fraction, 3),
        "cropBottomPixels": round(crop_fraction * source_height, 1),
        "resolveTransform": transform,
        "resolveTransformReferenceHeight": RESOLVE_REFERENCE_HEIGHT,
        "bestCandidate": best,
        "topCandidates": sorted(candidates, key=lambda row: row["score"], reverse=True)[:5],
        "qualityPolicy": (
            "apply Resolve zoom/tilt reframe, then inspect horizon and subject-safe frame"
            if detected
            else "leave transform unchanged; no persistent dark lower obstruction proved"
        ),
    }


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Dashboard Reframe Plan",
        "",
        f"Status: `{report['status']}`",
        "",
        "## Summary",
        "",
        "```json",
        json.dumps(report["summary"], ensure_ascii=False, indent=2),
        "```",
        "",
        "## Detected Clips",
    ]
    detected = [row for row in report.get("clipRows") or [] if row.get("dashboardObstructionDetected")]
    if not detected:
        lines.append("- None.")
    for row in detected:
        lines.append(
            f"- `{row['sourcePath']}`: crop `{row['cropBottomFraction']:.1%}`, "
            f"confidence `{row['confidence']}`, Resolve `{row['resolveTransform']}`"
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
    media_index = load_json(media_index_path) or {}
    multicamera = load_json(multicamera_path) or {}
    lookup = camera_lookup(multicamera)
    candidates = []
    for media in media_rows(media_index):
        camera = camera_row(media, lookup)
        family = str(camera.get("deviceFamily") or media.get("deviceFamily") or "")
        if family != "action_camera" and not args.scan_all_video:
            continue
        path = Path(str(media.get("path"))).expanduser()
        if not path.exists():
            continue
        row = analyze_path(path.resolve(), args.sample_count, args.min_score, args.min_persistence)
        row.update(
            {
                "fileId": media.get("fileId"),
                "sourceName": media.get("name") or path.name,
                "deviceFamily": family or "unknown_camera",
                "deviceModel": camera.get("deviceModel") or media.get("deviceModel"),
            }
        )
        candidates.append(row)
    detected = [row for row in candidates if row.get("dashboardObstructionDetected")]
    blockers = []
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        blockers.append("ffmpeg and ffprobe are required for dashboard obstruction analysis")
    status = "blocked" if blockers else "ready_with_dashboard_reframe_plan"
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "projectDir": str(project_dir),
        "summary": {
            "eligibleClipCount": len(candidates),
            "dashboardObstructionClipCount": len(detected),
            "highConfidenceDetectionCount": sum(1 for row in detected if row.get("confidence") == "high"),
            "resolveTransformReadyCount": sum(1 for row in detected if row.get("resolveTransform")),
            "sourceFootageModified": False,
        },
        "policy": {
            "targetPattern": "persistent dark or black lower 15-35 percent from vehicle/dashboard obstruction",
            "neverStretch": True,
            "preserveSixteenByNine": True,
            "applyInResolve": True,
            "postApplyVisualReadbackRequired": True,
            "rejectIfSubjectOrHorizonCannotBeProtected": True,
        },
        "clipRows": candidates,
        "blockers": blockers,
        "warnings": [] if candidates else ["No eligible Action-camera clips were available for dashboard analysis."],
        "safety": {
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
            "writesResolve": False,
            "queuesRender": False,
            "externalCloudCalls": False,
        },
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Detect lower-frame vehicle obstructions and prepare Resolve reframes.")
    parser.add_argument("--project-dir", required=True)
    parser.add_argument("--media-index")
    parser.add_argument("--multicamera-plan")
    parser.add_argument("--output-dir")
    parser.add_argument("--sample-count", type=int, default=9)
    parser.add_argument("--min-score", type=float, default=0.58)
    parser.add_argument("--min-persistence", type=float, default=0.6)
    parser.add_argument("--scan-all-video", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    project_dir = Path(args.project_dir).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else project_dir / "dashboard_reframe_plan"
    report = build_report(args)
    write_json(output_dir / "dashboard_reframe_plan.json", report)
    write_markdown(output_dir / "dashboard_reframe_plan.md", report)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

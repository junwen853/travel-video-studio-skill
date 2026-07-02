#!/usr/bin/env python3
"""Audit that visible subtitle overlay cues survive into the final rendered MP4."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any


def load_json(path: Path | None) -> Any | None:
    if not path or not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def to_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def to_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def infer_output(package_dir: Path, explicit: str | None) -> Path | None:
    if explicit:
        return Path(explicit).expanduser().resolve()
    for report_name in ("render_delivery_verification.json", "FINAL_DELIVERY_REPORT.json"):
        report = load_json(package_dir / report_name) or {}
        if not isinstance(report, dict):
            continue
        candidate = report.get("output") or report.get("finalOutput")
        if candidate:
            path = Path(str(candidate)).expanduser()
            if path.exists():
                return path.resolve()
    renders = sorted((package_dir / "renders").glob("*.mp4"), key=lambda path: path.stat().st_mtime, reverse=True)
    return renders[0].resolve() if renders else None


def ffprobe_duration(video: Path) -> float:
    binary = shutil.which("ffprobe")
    if not binary:
        return 0.0
    proc = subprocess.run(
        [binary, "-v", "error", "-show_format", "-of", "json", str(video)],
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return 0.0
    data = json.loads(proc.stdout)
    return to_float((data.get("format") or {}).get("duration"), 0.0) if isinstance(data, dict) else 0.0


def subtitle_overlay_clips(blueprint: dict[str, Any], track_index: int) -> list[dict[str, Any]]:
    clips = blueprint.get("clips") if isinstance(blueprint.get("clips"), list) else []
    rows: list[dict[str, Any]] = []
    for clip in clips:
        if not isinstance(clip, dict):
            continue
        role = str(clip.get("role") or "")
        source = str(clip.get("sourcePath") or "")
        if role != "subtitle_overlay_video" and ("subtitle" not in source.lower() or "overlay" not in source.lower()):
            continue
        if to_int(clip.get("trackIndex"), track_index) != track_index:
            continue
        start = to_float(clip.get("timelineStartSeconds"), -1.0)
        duration = to_float(clip.get("durationSeconds"), 0.0)
        end = to_float(clip.get("timelineEndSeconds"), start + duration)
        if end <= start:
            end = start + duration
        if start < 0 or end <= start:
            continue
        row = dict(clip)
        row["_start"] = start
        row["_end"] = end
        row["_duration"] = end - start
        rows.append(row)
    return sorted(rows, key=lambda row: (float(row["_start"]), float(row["_end"])))


def choose_samples(clips: list[dict[str, Any]], limit: int, min_duration: float, video_duration: float) -> list[dict[str, Any]]:
    eligible = [clip for clip in clips if float(clip.get("_duration") or 0.0) >= min_duration]
    if not eligible:
        eligible = clips
    if limit <= 0 or len(eligible) <= limit:
        selected = eligible
    else:
        indexes = {0, len(eligible) - 1, len(eligible) // 2}
        step = max(1, len(eligible) // max(1, limit - 1))
        indexes.update(range(0, len(eligible), step))
        selected = [eligible[idx] for idx in sorted(indexes)[:limit]]
    rows: list[dict[str, Any]] = []
    for clip in selected:
        start = float(clip["_start"])
        end = float(clip["_end"])
        midpoint = start + (end - start) / 2.0
        second = min(max(0.0, midpoint), max(0.0, video_duration - 0.05)) if video_duration > 0 else midpoint
        rows.append(
            {
                "cueIndex": clip.get("subtitleCueIndex"),
                "timelineStartSeconds": round(start, 3),
                "timelineEndSeconds": round(end, 3),
                "sampleSecond": round(second, 3),
                "sourcePath": clip.get("sourcePath"),
                "textPreview": str(clip.get("text") or clip.get("subtitle") or "")[:120],
            }
        )
    return rows


def extract_rgb_frame(video: Path, second: float, width: int) -> tuple[bytes, int, int, str | None]:
    binary = shutil.which("ffmpeg")
    if not binary:
        return b"", 0, 0, "ffmpeg not found"
    vf = f"scale={width}:-2,format=rgb24"
    proc = subprocess.run(
        [
            binary,
            "-v",
            "error",
            "-ss",
            f"{max(0.0, second):.3f}",
            "-i",
            str(video),
            "-frames:v",
            "1",
            "-vf",
            vf,
            "-f",
            "rawvideo",
            "pipe:1",
        ],
        check=False,
        capture_output=True,
    )
    if proc.returncode != 0:
        return b"", 0, 0, proc.stderr.decode("utf-8", errors="ignore")[:500]
    data = proc.stdout
    if not data:
        return b"", 0, 0, "no decoded frame bytes"
    height = len(data) // (width * 3)
    if height <= 0:
        return b"", 0, 0, "decoded frame had invalid height"
    return data, width, height, None


def save_jpeg_frame(video: Path, second: float, path: Path) -> None:
    binary = shutil.which("ffmpeg")
    if not binary:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            binary,
            "-v",
            "error",
            "-y",
            "-ss",
            f"{max(0.0, second):.3f}",
            "-i",
            str(video),
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(path),
        ],
        check=False,
        capture_output=True,
    )


def frame_caption_metrics(data: bytes, width: int, height: int, args: argparse.Namespace) -> dict[str, Any]:
    if not data or width <= 0 or height <= 0:
        return {"ok": False, "error": "missing frame data"}
    y0 = int(height * args.roi_top_ratio)
    y1 = int(height * args.roi_bottom_ratio)
    x0 = int(width * args.roi_left_ratio)
    x1 = int(width * args.roi_right_ratio)
    y0 = max(0, min(height - 1, y0))
    y1 = max(y0 + 1, min(height, y1))
    x0 = max(0, min(width - 1, x0))
    x1 = max(x0 + 1, min(width, x1))
    bright = 0
    dark = 0
    contrast = 0
    total = 0
    luma_values: list[int] = []
    for y in range(y0, y1):
        offset = y * width * 3
        for x in range(x0, x1):
            idx = offset + x * 3
            r, g, b = data[idx], data[idx + 1], data[idx + 2]
            hi = max(r, g, b)
            lo = min(r, g, b)
            luma = int(0.2126 * r + 0.7152 * g + 0.0722 * b)
            if hi >= args.bright_threshold and lo >= args.bright_min_channel:
                bright += 1
            if hi <= args.dark_threshold:
                dark += 1
            if hi - lo >= args.color_contrast_threshold or luma <= args.dark_luma_threshold or luma >= args.bright_luma_threshold:
                contrast += 1
            luma_values.append(luma)
            total += 1
    if total <= 0:
        return {"ok": False, "error": "empty ROI"}
    mean_luma = sum(luma_values) / total
    variance = sum((item - mean_luma) ** 2 for item in luma_values) / total
    bright_ratio = bright / total
    dark_ratio = dark / total
    contrast_ratio = contrast / total
    stddev_luma = variance ** 0.5
    ok = (
        bright_ratio >= args.min_bright_ratio
        and dark_ratio >= args.min_dark_ratio
        and contrast_ratio >= args.min_contrast_ratio
        and stddev_luma >= args.min_luma_stddev
    )
    return {
        "ok": ok,
        "roi": {"x0": x0, "x1": x1, "y0": y0, "y1": y1, "width": x1 - x0, "height": y1 - y0},
        "pixelCount": total,
        "brightPixelRatio": round(bright_ratio, 6),
        "darkPixelRatio": round(dark_ratio, 6),
        "contrastPixelRatio": round(contrast_ratio, 6),
        "meanLuma": round(mean_luma, 3),
        "stddevLuma": round(stddev_luma, 3),
        "thresholds": {
            "minBrightRatio": args.min_bright_ratio,
            "minDarkRatio": args.min_dark_ratio,
            "minContrastRatio": args.min_contrast_ratio,
            "minLumaStddev": args.min_luma_stddev,
        },
    }


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    package_dir = Path(args.package_dir).expanduser().resolve()
    output = infer_output(package_dir, args.output)
    blueprint_path = Path(args.blueprint).expanduser() if args.blueprint else package_dir / "resolve_timeline_blueprint.json"
    blueprint = load_json(blueprint_path) or {}
    overlay_audit = load_json(package_dir / "subtitle_overlay_contract_audit.json") or {}
    output_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else package_dir / "rendered_subtitle_visibility"
    frames_dir = output_dir / "frames"
    checks: list[dict[str, Any]] = []
    blockers: list[str] = []
    warnings: list[str] = []

    def add(requirement: str, passed: bool, evidence: dict[str, Any]) -> None:
        checks.append({"requirement": requirement, "status": "passed" if passed else "blocked", "evidence": evidence})
        if not passed:
            blockers.append(requirement)

    if not output or not output.exists():
        add("Final render output exists", False, {"output": str(output) if output else None})
        video_duration = 0.0
    else:
        video_duration = ffprobe_duration(output)
        add("Final render output exists", True, {"output": str(output), "durationSeconds": video_duration})

    add(
        "Subtitle overlay contract passed before final-render visibility audit",
        isinstance(overlay_audit, dict) and overlay_audit.get("status") == "passed",
        {"subtitleOverlayContractStatus": overlay_audit.get("status") if isinstance(overlay_audit, dict) else None},
    )

    clips = subtitle_overlay_clips(blueprint if isinstance(blueprint, dict) else {}, args.track_index)
    samples = choose_samples(clips, args.sample_count, args.min_clip_duration_seconds, video_duration)
    add(
        "Resolve blueprint exposes subtitle overlay cue windows for final-render sampling",
        len(clips) >= args.min_total_overlay_clips and len(samples) >= args.min_sample_count,
        {"overlayClipCount": len(clips), "sampleCount": len(samples), "minimumTotalOverlayClips": args.min_total_overlay_clips},
    )

    sample_reports: list[dict[str, Any]] = []
    if output and output.exists():
        shutil.rmtree(frames_dir, ignore_errors=True)
        frames_dir.mkdir(parents=True, exist_ok=True)
        for idx, sample in enumerate(samples, start=1):
            data, width, height, error = extract_rgb_frame(output, float(sample["sampleSecond"]), args.analysis_width)
            metrics = frame_caption_metrics(data, width, height, args) if not error else {"ok": False, "error": error}
            frame_path = frames_dir / f"subtitle_sample_{idx:03d}_{float(sample['sampleSecond']):09.3f}.jpg".replace(".", "_")
            frame_path = frame_path.with_suffix(".jpg")
            save_jpeg_frame(output, float(sample["sampleSecond"]), frame_path)
            sample_reports.append({**sample, "frame": str(frame_path), "analysisWidth": width, "analysisHeight": height, "metrics": metrics})

    visible_samples = [row for row in sample_reports if isinstance(row.get("metrics"), dict) and row["metrics"].get("ok")]
    min_bright = min((to_float((row.get("metrics") or {}).get("brightPixelRatio")) for row in sample_reports), default=0.0)
    min_dark = min((to_float((row.get("metrics") or {}).get("darkPixelRatio")) for row in sample_reports), default=0.0)
    min_contrast = min((to_float((row.get("metrics") or {}).get("contrastPixelRatio")) for row in sample_reports), default=0.0)
    min_stddev = min((to_float((row.get("metrics") or {}).get("stddevLuma")) for row in sample_reports), default=0.0)
    add(
        "Sampled final-render subtitle cue frames contain visible lower-third caption pixels",
        len(sample_reports) >= args.min_sample_count and len(visible_samples) == len(sample_reports),
        {
            "sampleCount": len(sample_reports),
            "visibleSampleCount": len(visible_samples),
            "minimumObservedBrightPixelRatio": round(min_bright, 6),
            "minimumObservedDarkPixelRatio": round(min_dark, 6),
            "minimumObservedContrastPixelRatio": round(min_contrast, 6),
            "minimumObservedLumaStddev": round(min_stddev, 3),
            "samples": sample_reports,
        },
    )

    summary = {
        "output": str(output) if output else None,
        "outputExists": bool(output and output.exists()),
        "durationSeconds": video_duration,
        "overlayClipCount": len(clips),
        "sampleCount": len(sample_reports),
        "visibleSampleCount": len(visible_samples),
        "minimumObservedBrightPixelRatio": round(min_bright, 6),
        "minimumObservedDarkPixelRatio": round(min_dark, 6),
        "minimumObservedContrastPixelRatio": round(min_contrast, 6),
        "minimumObservedLumaStddev": round(min_stddev, 3),
        "minSampleCount": args.min_sample_count,
        "minTotalOverlayClips": args.min_total_overlay_clips,
        "thresholds": {
            "minBrightRatio": args.min_bright_ratio,
            "minDarkRatio": args.min_dark_ratio,
            "minContrastRatio": args.min_contrast_ratio,
            "minLumaStddev": args.min_luma_stddev,
        },
    }
    return {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": "blocked" if blockers else "passed",
        "packageDir": str(package_dir),
        "summary": summary,
        "checks": checks,
        "blockers": blockers,
        "warnings": warnings,
    }


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    lines = [
        "# Rendered Subtitle Visibility Contract Audit",
        "",
        f"Status: `{report['status']}`",
        f"Package: `{report['packageDir']}`",
        f"Output: `{summary.get('output')}`",
        "",
        "## Summary",
    ]
    for key in (
        "overlayClipCount",
        "sampleCount",
        "visibleSampleCount",
        "minimumObservedBrightPixelRatio",
        "minimumObservedDarkPixelRatio",
        "minimumObservedContrastPixelRatio",
        "minimumObservedLumaStddev",
    ):
        lines.append(f"- {key}: `{summary.get(key)}`")
    lines.extend(["", "## Checks"])
    for row in report.get("checks", []):
        lines.append(f"- `{row['status']}` {row['requirement']}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit that rendered MP4 frames visibly contain subtitle overlay cues.")
    parser.add_argument("--package-dir", required=True)
    parser.add_argument("--output")
    parser.add_argument("--blueprint")
    parser.add_argument("--output-dir")
    parser.add_argument("--track-index", type=int, default=3)
    parser.add_argument("--sample-count", type=int, default=12)
    parser.add_argument("--min-sample-count", type=int, default=6)
    parser.add_argument("--min-total-overlay-clips", type=int, default=80)
    parser.add_argument("--min-clip-duration-seconds", type=float, default=0.75)
    parser.add_argument("--analysis-width", type=int, default=640)
    parser.add_argument("--roi-top-ratio", type=float, default=0.58)
    parser.add_argument("--roi-bottom-ratio", type=float, default=0.96)
    parser.add_argument("--roi-left-ratio", type=float, default=0.08)
    parser.add_argument("--roi-right-ratio", type=float, default=0.92)
    parser.add_argument("--bright-threshold", type=int, default=205)
    parser.add_argument("--bright-min-channel", type=int, default=150)
    parser.add_argument("--dark-threshold", type=int, default=80)
    parser.add_argument("--color-contrast-threshold", type=int, default=90)
    parser.add_argument("--dark-luma-threshold", type=int, default=55)
    parser.add_argument("--bright-luma-threshold", type=int, default=190)
    parser.add_argument("--min-bright-ratio", type=float, default=0.001)
    parser.add_argument("--min-dark-ratio", type=float, default=0.01)
    parser.add_argument("--min-contrast-ratio", type=float, default=0.03)
    parser.add_argument("--min-luma-stddev", type=float, default=18.0)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    package_dir = Path(args.package_dir).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else package_dir / "rendered_subtitle_visibility"
    write_json(package_dir / "rendered_subtitle_visibility_contract_audit.json", report)
    write_markdown(package_dir / "rendered_subtitle_visibility_contract_audit.md", report)
    write_json(output_dir / "rendered_subtitle_visibility_contract_audit.json", report)
    write_markdown(output_dir / "rendered_subtitle_visibility_contract_audit.md", report)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(json.dumps({"status": report["status"], "blockers": report["blockers"]}, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

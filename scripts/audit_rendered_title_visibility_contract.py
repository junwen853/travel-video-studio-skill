#!/usr/bin/env python3
"""Audit that clean title bridge windows survive into the final rendered MP4."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any


TITLE_ROLES = {
    "opening_city_aerial_title",
    "chapter_title_bridge",
    "ending_city_aerial_title",
    "place_card",
    "title_card",
}
INTERNAL_TOKENS = (
    "CODEX",
    "DAVINCI",
    "RESOLVE",
    "SKILL",
    "V14",
    "QA",
    "SRT",
    "TXT",
    "交付",
    "时间线",
    "修复",
    "本次剪辑",
    "已经完成",
)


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


def normalize_text(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or "")).upper()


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


def title_clips(blueprint: dict[str, Any]) -> list[dict[str, Any]]:
    clips = blueprint.get("clips") if isinstance(blueprint.get("clips"), list) else []
    rows: list[dict[str, Any]] = []
    for clip in clips:
        if not isinstance(clip, dict):
            continue
        role = str(clip.get("role") or "")
        if role not in TITLE_ROLES and not any(token in role.lower() for token in ("opening_city", "chapter_title", "ending_city")):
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
        row["_titleText"] = str(clip.get("titleText") or clip.get("cityTitle") or clip.get("title") or clip.get("place") or "")
        rows.append(row)
    return sorted(rows, key=lambda row: (float(row["_start"]), float(row["_end"])))


def choose_title_samples(clips: list[dict[str, Any]], video_duration: float, max_chapters: int) -> list[dict[str, Any]]:
    opening = [clip for clip in clips if "opening" in str(clip.get("role") or "").lower()]
    ending = [clip for clip in clips if "ending" in str(clip.get("role") or "").lower()]
    chapter = [clip for clip in clips if "chapter" in str(clip.get("role") or "").lower()]
    selected = opening[:1] + chapter[:max_chapters] + ending[-1:]
    if not selected:
        selected = clips[: max(1, max_chapters)]
    samples: list[dict[str, Any]] = []
    for clip in selected:
        start = float(clip["_start"])
        end = float(clip["_end"])
        second = start + min(max(0.25, (end - start) * 0.45), max(0.25, (end - start) - 0.15))
        if video_duration > 0:
            second = min(max(0.0, second), max(0.0, video_duration - 0.05))
        samples.append(
            {
                "role": clip.get("role"),
                "titleText": clip.get("_titleText"),
                "timelineStartSeconds": round(start, 3),
                "timelineEndSeconds": round(end, 3),
                "sampleSecond": round(second, 3),
                "sourcePath": clip.get("sourcePath"),
            }
        )
    return samples


def extract_rgb_frame(video: Path, second: float, width: int) -> tuple[bytes, int, int, str | None]:
    binary = shutil.which("ffmpeg")
    if not binary:
        return b"", 0, 0, "ffmpeg not found"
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
            f"scale={width}:-2,format=rgb24",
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
    height = len(data) // (width * 3) if width > 0 else 0
    if not data or height <= 0:
        return b"", 0, 0, "no decoded frame bytes"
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


def roi_metrics(data: bytes, width: int, height: int, args: argparse.Namespace) -> dict[str, Any]:
    if not data or width <= 0 or height <= 0:
        return {"ok": False, "error": "missing frame data"}
    y0 = int(height * args.title_roi_top_ratio)
    y1 = int(height * args.title_roi_bottom_ratio)
    x0 = int(width * args.title_roi_left_ratio)
    x1 = int(width * args.title_roi_right_ratio)
    y0 = max(0, min(height - 1, y0))
    y1 = max(y0 + 1, min(height, y1))
    x0 = max(0, min(width - 1, x0))
    x1 = max(x0 + 1, min(width, x1))
    bright = 0
    dark = 0
    edge = 0
    total = 0
    lumas: list[float] = []
    for y in range(y0, y1):
        row_offset = y * width * 3
        for x in range(x0, x1):
            idx = row_offset + x * 3
            r, g, b = data[idx], data[idx + 1], data[idx + 2]
            hi = max(r, g, b)
            lo = min(r, g, b)
            luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
            if hi >= args.title_bright_threshold:
                bright += 1
            if hi <= args.title_dark_threshold:
                dark += 1
            if hi - lo >= args.title_color_edge_threshold or luma <= args.title_dark_luma_threshold or luma >= args.title_bright_luma_threshold:
                edge += 1
            lumas.append(luma)
            total += 1
    if total <= 0:
        return {"ok": False, "error": "empty title ROI"}
    mean = sum(lumas) / total
    variance = sum((value - mean) ** 2 for value in lumas) / total
    bright_ratio = bright / total
    dark_ratio = dark / total
    edge_ratio = edge / total
    stddev = variance ** 0.5
    ok = (
        bright_ratio >= args.min_title_bright_ratio
        and edge_ratio >= args.min_title_edge_ratio
        and stddev >= args.min_title_luma_stddev
        and mean >= args.min_title_mean_luma
    )
    return {
        "ok": ok,
        "roi": {"x0": x0, "x1": x1, "y0": y0, "y1": y1, "width": x1 - x0, "height": y1 - y0},
        "pixelCount": total,
        "brightPixelRatio": round(bright_ratio, 6),
        "darkPixelRatio": round(dark_ratio, 6),
        "edgePixelRatio": round(edge_ratio, 6),
        "meanLuma": round(mean, 3),
        "stddevLuma": round(stddev, 3),
        "thresholds": {
            "minTitleBrightRatio": args.min_title_bright_ratio,
            "minTitleEdgeRatio": args.min_title_edge_ratio,
            "minTitleLumaStddev": args.min_title_luma_stddev,
            "minTitleMeanLuma": args.min_title_mean_luma,
        },
    }


def luma_at(data: bytes, width: int, x: int, y: int) -> float:
    idx = (y * width + x) * 3
    r, g, b = data[idx], data[idx + 1], data[idx + 2]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def clamp_region(width: int, height: int, left: float, top: float, right: float, bottom: float) -> tuple[int, int, int, int]:
    x0 = max(0, min(width - 1, int(width * left)))
    x1 = max(x0 + 1, min(width, int(width * right)))
    y0 = max(0, min(height - 1, int(height * top)))
    y1 = max(y0 + 1, min(height, int(height * bottom)))
    return x0, x1, y0, y1


def background_metrics(data: bytes, width: int, height: int, args: argparse.Namespace) -> dict[str, Any]:
    if not data or width <= 0 or height <= 0:
        return {"ok": False, "error": "missing frame data"}
    regions = [
        clamp_region(width, height, args.title_roi_left_ratio, args.background_top_band_top_ratio, args.title_roi_right_ratio, args.background_top_band_bottom_ratio),
        clamp_region(width, height, args.title_roi_left_ratio, args.background_bottom_band_top_ratio, args.title_roi_right_ratio, args.background_bottom_band_bottom_ratio),
        clamp_region(width, height, 0.02, args.title_roi_top_ratio, args.title_roi_left_ratio, args.title_roi_bottom_ratio),
        clamp_region(width, height, args.title_roi_right_ratio, args.title_roi_top_ratio, 0.98, args.title_roi_bottom_ratio),
    ]
    lumas: list[float] = []
    spatial_edges = 0
    edge_tests = 0
    for x0, x1, y0, y1 in regions:
        for y in range(y0, y1):
            for x in range(x0, x1):
                luma = luma_at(data, width, x, y)
                lumas.append(luma)
                if x + 1 < x1:
                    edge_tests += 1
                    if abs(luma - luma_at(data, width, x + 1, y)) >= args.background_luma_edge_threshold:
                        spatial_edges += 1
                if y + 1 < y1:
                    edge_tests += 1
                    if abs(luma - luma_at(data, width, x, y + 1)) >= args.background_luma_edge_threshold:
                        spatial_edges += 1
    if not lumas or edge_tests <= 0:
        return {"ok": False, "error": "empty background regions"}
    mean = sum(lumas) / len(lumas)
    variance = sum((value - mean) ** 2 for value in lumas) / len(lumas)
    stddev = variance ** 0.5
    luma_range = max(lumas) - min(lumas)
    spatial_edge_ratio = spatial_edges / edge_tests
    ok = (
        stddev >= args.min_background_luma_stddev
        and luma_range >= args.min_background_luma_range
        and spatial_edge_ratio >= args.min_background_spatial_edge_ratio
    )
    return {
        "ok": ok,
        "regions": [{"x0": x0, "x1": x1, "y0": y0, "y1": y1, "width": x1 - x0, "height": y1 - y0} for x0, x1, y0, y1 in regions],
        "pixelCount": len(lumas),
        "spatialEdgeRatio": round(spatial_edge_ratio, 6),
        "meanLuma": round(mean, 3),
        "stddevLuma": round(stddev, 3),
        "lumaRange": round(luma_range, 3),
        "thresholds": {
            "minBackgroundLumaStddev": args.min_background_luma_stddev,
            "minBackgroundLumaRange": args.min_background_luma_range,
            "minBackgroundSpatialEdgeRatio": args.min_background_spatial_edge_ratio,
            "backgroundLumaEdgeThreshold": args.background_luma_edge_threshold,
        },
    }


def foreground_lift_metrics(title_metrics: dict[str, Any], bg_metrics: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    if not title_metrics.get("ok") or not bg_metrics.get("ok"):
        return {"ok": False, "error": "title or background metrics did not pass"}
    mean_lift = to_float(title_metrics.get("meanLuma")) - to_float(bg_metrics.get("meanLuma"))
    bright_lift = to_float(title_metrics.get("brightPixelRatio")) - to_float(bg_metrics.get("brightPixelRatio"))
    ok = mean_lift >= args.min_title_foreground_mean_luma_lift
    return {
        "ok": ok,
        "meanLumaLift": round(mean_lift, 3),
        "brightPixelRatioLift": round(bright_lift, 6),
        "thresholds": {
            "minTitleForegroundMeanLumaLift": args.min_title_foreground_mean_luma_lift,
        },
    }


def ocr_frame(path: Path, args: argparse.Namespace) -> dict[str, Any]:
    binary = shutil.which("tesseract")
    if not binary or not path.exists():
        return {"available": bool(binary), "text": "", "normalizedText": ""}
    proc = subprocess.run(
        [binary, str(path), "stdout", "-l", args.ocr_lang, "--psm", "6"],
        check=False,
        capture_output=True,
        text=True,
    )
    text = proc.stdout if proc.returncode == 0 else ""
    return {
        "available": True,
        "returnCode": proc.returncode,
        "text": text[:1000],
        "normalizedText": normalize_text(text),
        "stderr": proc.stderr[:500],
    }


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    package_dir = Path(args.package_dir).expanduser().resolve()
    output = infer_output(package_dir, args.output)
    blueprint_path = Path(args.blueprint).expanduser() if args.blueprint else package_dir / "resolve_timeline_blueprint.json"
    blueprint = load_json(blueprint_path) or {}
    title_bridge = load_json(package_dir / "title_bridge_contract_audit.json") or {}
    title_visual = load_json(package_dir / "title_visual_proof_contract_audit.json") or {}
    cover_title = load_json(package_dir / "cover_title_contract_audit.json") or {}
    output_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else package_dir / "rendered_title_visibility"
    frames_dir = output_dir / "frames"
    checks: list[dict[str, Any]] = []
    blockers: list[str] = []
    warnings: list[str] = []
    notes: list[str] = []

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
        "Structural title contracts passed before final-render title visibility audit",
        title_bridge.get("status") == "passed" and title_visual.get("status") == "passed" and cover_title.get("status") == "passed",
        {
            "titleBridgeStatus": title_bridge.get("status"),
            "titleVisualProofStatus": title_visual.get("status"),
            "coverTitleStatus": cover_title.get("status"),
        },
    )

    clips = title_clips(blueprint if isinstance(blueprint, dict) else {})
    samples = choose_title_samples(clips, video_duration, args.max_chapter_samples)
    opening_samples = [row for row in samples if "opening" in str(row.get("role") or "").lower()]
    ending_samples = [row for row in samples if "ending" in str(row.get("role") or "").lower()]
    chapter_samples = [row for row in samples if "chapter" in str(row.get("role") or "").lower()]
    add(
        "Resolve blueprint exposes opening, chapter, and ending title windows for final-render sampling",
        len(opening_samples) == 1 and len(chapter_samples) >= args.min_chapter_samples and len(ending_samples) >= 1,
        {
            "titleClipCount": len(clips),
            "sampleCount": len(samples),
            "openingSampleCount": len(opening_samples),
            "chapterSampleCount": len(chapter_samples),
            "endingSampleCount": len(ending_samples),
        },
    )

    sample_reports: list[dict[str, Any]] = []
    combined_ocr = ""
    if output and output.exists():
        shutil.rmtree(frames_dir, ignore_errors=True)
        frames_dir.mkdir(parents=True, exist_ok=True)
        for index, sample in enumerate(samples, start=1):
            second = float(sample["sampleSecond"])
            data, width, height, error = extract_rgb_frame(output, second, args.analysis_width)
            metrics = roi_metrics(data, width, height, args) if not error else {"ok": False, "error": error}
            bg_metrics = background_metrics(data, width, height, args) if not error else {"ok": False, "error": error}
            foreground_metrics = foreground_lift_metrics(metrics, bg_metrics, args) if not error else {"ok": False, "error": error}
            frame_path = frames_dir / f"title_sample_{index:03d}_{second:09.3f}.jpg".replace(".", "_")
            frame_path = frame_path.with_suffix(".jpg")
            save_jpeg_frame(output, second, frame_path)
            ocr = ocr_frame(frame_path, args)
            combined_ocr += str(ocr.get("normalizedText") or "")
            sample_reports.append(
                {
                    **sample,
                    "frame": str(frame_path),
                    "analysisWidth": width,
                    "analysisHeight": height,
                    "metrics": metrics,
                    "backgroundMetrics": bg_metrics,
                    "foregroundLiftMetrics": foreground_metrics,
                    "ocr": ocr,
                }
            )

    visible_samples = [row for row in sample_reports if isinstance(row.get("metrics"), dict) and row["metrics"].get("ok")]
    scenic_background_samples = [
        row for row in sample_reports if isinstance(row.get("backgroundMetrics"), dict) and row["backgroundMetrics"].get("ok")
    ]
    foreground_lift_samples = [
        row for row in sample_reports if isinstance(row.get("foregroundLiftMetrics"), dict) and row["foregroundLiftMetrics"].get("ok")
    ]
    min_bright = min((to_float((row.get("metrics") or {}).get("brightPixelRatio")) for row in sample_reports), default=0.0)
    min_edge = min((to_float((row.get("metrics") or {}).get("edgePixelRatio")) for row in sample_reports), default=0.0)
    min_stddev = min((to_float((row.get("metrics") or {}).get("stddevLuma")) for row in sample_reports), default=0.0)
    min_mean = min((to_float((row.get("metrics") or {}).get("meanLuma")) for row in sample_reports), default=0.0)
    min_background_edge = min((to_float((row.get("backgroundMetrics") or {}).get("spatialEdgeRatio")) for row in sample_reports), default=0.0)
    min_background_stddev = min((to_float((row.get("backgroundMetrics") or {}).get("stddevLuma")) for row in sample_reports), default=0.0)
    min_background_range = min((to_float((row.get("backgroundMetrics") or {}).get("lumaRange")) for row in sample_reports), default=0.0)
    min_foreground_mean_lift = min((to_float((row.get("foregroundLiftMetrics") or {}).get("meanLumaLift")) for row in sample_reports), default=0.0)
    add(
        "Sampled final-render title windows contain visible central title pixels",
        len(sample_reports) >= args.min_title_samples and len(visible_samples) == len(sample_reports),
        {
            "sampleCount": len(sample_reports),
            "visibleSampleCount": len(visible_samples),
            "minimumObservedBrightPixelRatio": round(min_bright, 6),
            "minimumObservedEdgePixelRatio": round(min_edge, 6),
            "minimumObservedLumaStddev": round(min_stddev, 3),
            "minimumObservedMeanLuma": round(min_mean, 3),
            "samples": sample_reports,
        },
    )
    add(
        "Sampled final-render title windows sit on non-flat scenic/establishing background texture",
        len(sample_reports) >= args.min_title_samples and len(scenic_background_samples) == len(sample_reports),
        {
            "sampleCount": len(sample_reports),
            "scenicBackgroundSampleCount": len(scenic_background_samples),
            "minimumObservedBackgroundSpatialEdgeRatio": round(min_background_edge, 6),
            "minimumObservedBackgroundLumaStddev": round(min_background_stddev, 3),
            "minimumObservedBackgroundLumaRange": round(min_background_range, 3),
            "thresholds": {
                "minBackgroundSpatialEdgeRatio": args.min_background_spatial_edge_ratio,
                "minBackgroundLumaStddev": args.min_background_luma_stddev,
                "minBackgroundLumaRange": args.min_background_luma_range,
            },
        },
    )
    add(
        "Sampled final-render title foreground stands out from surrounding background",
        len(sample_reports) >= args.min_title_samples and len(foreground_lift_samples) == len(sample_reports),
        {
            "sampleCount": len(sample_reports),
            "foregroundLiftSampleCount": len(foreground_lift_samples),
            "minimumObservedForegroundMeanLumaLift": round(min_foreground_mean_lift, 3),
            "thresholds": {"minTitleForegroundMeanLumaLift": args.min_title_foreground_mean_luma_lift},
        },
    )

    forbidden_terms = [normalize_text(item) for item in INTERNAL_TOKENS + tuple(args.forbidden_title_text or []) if normalize_text(item)]
    forbidden_hits = [term for term in forbidden_terms if term and term in combined_ocr]
    expected_opening = normalize_text(args.expected_title or (cover_title.get("summary") or {}).get("mainTitle") or "")
    expected_found = bool(expected_opening and expected_opening in combined_ocr)
    ocr_available = any((row.get("ocr") or {}).get("available") for row in sample_reports)
    if args.require_ocr and not ocr_available:
        add("Rendered title OCR is available when required", False, {"ocrAvailable": False})
    if ocr_available:
        add(
            "Rendered title OCR avoids internal/status text and confirms expected opening title when available",
            not forbidden_hits and (not expected_opening or expected_found or not args.require_expected_title_ocr),
            {"expectedOpeningTitle": expected_opening, "expectedFound": expected_found, "forbiddenHits": forbidden_hits},
        )
    elif args.require_ocr:
        warnings.append("OCR required but unavailable")
    else:
        notes.append("Tesseract OCR unavailable or skipped; pixel proof used as the hard gate")

    summary = {
        "output": str(output) if output else None,
        "outputExists": bool(output and output.exists()),
        "durationSeconds": video_duration,
        "titleClipCount": len(clips),
        "sampleCount": len(sample_reports),
        "visibleSampleCount": len(visible_samples),
        "scenicBackgroundSampleCount": len(scenic_background_samples),
        "foregroundLiftSampleCount": len(foreground_lift_samples),
        "openingSampleCount": len(opening_samples),
        "chapterSampleCount": len(chapter_samples),
        "endingSampleCount": len(ending_samples),
        "minimumObservedBrightPixelRatio": round(min_bright, 6),
        "minimumObservedEdgePixelRatio": round(min_edge, 6),
        "minimumObservedLumaStddev": round(min_stddev, 3),
        "minimumObservedMeanLuma": round(min_mean, 3),
        "minimumObservedBackgroundSpatialEdgeRatio": round(min_background_edge, 6),
        "minimumObservedBackgroundLumaStddev": round(min_background_stddev, 3),
        "minimumObservedBackgroundLumaRange": round(min_background_range, 3),
        "minimumObservedForegroundMeanLumaLift": round(min_foreground_mean_lift, 3),
        "minTitleSamples": args.min_title_samples,
        "minChapterSamples": args.min_chapter_samples,
        "ocrAvailable": ocr_available,
        "ocrExpectedOpeningTitle": expected_opening,
        "ocrExpectedTitleFound": expected_found,
        "ocrForbiddenHitCount": len(forbidden_hits),
        "thresholds": {
            "minTitleBrightRatio": args.min_title_bright_ratio,
            "minTitleEdgeRatio": args.min_title_edge_ratio,
            "minTitleLumaStddev": args.min_title_luma_stddev,
            "minTitleMeanLuma": args.min_title_mean_luma,
            "minBackgroundSpatialEdgeRatio": args.min_background_spatial_edge_ratio,
            "minBackgroundLumaStddev": args.min_background_luma_stddev,
            "minBackgroundLumaRange": args.min_background_luma_range,
            "minTitleForegroundMeanLumaLift": args.min_title_foreground_mean_luma_lift,
        },
    }
    return {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": "blocked" if blockers else ("passed_with_warnings" if warnings else "passed"),
        "packageDir": str(package_dir),
        "summary": summary,
        "checks": checks,
        "blockers": blockers,
        "warnings": warnings,
        "notes": notes,
    }


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    lines = [
        "# Rendered Title Visibility Contract Audit",
        "",
        f"Status: `{report['status']}`",
        f"Package: `{report['packageDir']}`",
        f"Output: `{summary.get('output')}`",
        "",
        "## Summary",
    ]
    for key in (
        "sampleCount",
        "visibleSampleCount",
        "openingSampleCount",
        "chapterSampleCount",
        "endingSampleCount",
        "minimumObservedBrightPixelRatio",
        "minimumObservedEdgePixelRatio",
        "minimumObservedLumaStddev",
        "scenicBackgroundSampleCount",
        "foregroundLiftSampleCount",
        "minimumObservedBackgroundSpatialEdgeRatio",
        "minimumObservedBackgroundLumaStddev",
        "minimumObservedBackgroundLumaRange",
        "minimumObservedForegroundMeanLumaLift",
        "ocrAvailable",
    ):
        lines.append(f"- {key}: `{summary.get(key)}`")
    lines.extend(["", "## Checks"])
    for row in report.get("checks", []):
        lines.append(f"- `{row['status']}` {row['requirement']}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit that final MP4 title windows visibly contain clean title pixels.")
    parser.add_argument("--package-dir", required=True)
    parser.add_argument("--output")
    parser.add_argument("--blueprint")
    parser.add_argument("--output-dir")
    parser.add_argument("--analysis-width", type=int, default=640)
    parser.add_argument("--max-chapter-samples", type=int, default=4)
    parser.add_argument("--min-chapter-samples", type=int, default=1)
    parser.add_argument("--min-title-samples", type=int, default=3)
    parser.add_argument("--title-roi-top-ratio", type=float, default=0.25)
    parser.add_argument("--title-roi-bottom-ratio", type=float, default=0.72)
    parser.add_argument("--title-roi-left-ratio", type=float, default=0.08)
    parser.add_argument("--title-roi-right-ratio", type=float, default=0.92)
    parser.add_argument("--title-bright-threshold", type=int, default=185)
    parser.add_argument("--title-dark-threshold", type=int, default=70)
    parser.add_argument("--title-color-edge-threshold", type=int, default=70)
    parser.add_argument("--title-dark-luma-threshold", type=int, default=55)
    parser.add_argument("--title-bright-luma-threshold", type=int, default=170)
    parser.add_argument("--min-title-bright-ratio", type=float, default=0.01)
    parser.add_argument("--min-title-edge-ratio", type=float, default=0.05)
    parser.add_argument("--min-title-luma-stddev", type=float, default=18.0)
    parser.add_argument("--min-title-mean-luma", type=float, default=20.0)
    parser.add_argument("--background-top-band-top-ratio", type=float, default=0.05)
    parser.add_argument("--background-top-band-bottom-ratio", type=float, default=0.22)
    parser.add_argument("--background-bottom-band-top-ratio", type=float, default=0.74)
    parser.add_argument("--background-bottom-band-bottom-ratio", type=float, default=0.95)
    parser.add_argument("--background-luma-edge-threshold", type=float, default=10.0)
    parser.add_argument("--min-background-spatial-edge-ratio", type=float, default=0.005)
    parser.add_argument("--min-background-luma-stddev", type=float, default=6.0)
    parser.add_argument("--min-background-luma-range", type=float, default=25.0)
    parser.add_argument("--min-title-foreground-mean-luma-lift", type=float, default=8.0)
    parser.add_argument("--expected-title")
    parser.add_argument("--forbidden-title-text", action="append", default=[])
    parser.add_argument("--ocr-lang", default="eng+chi_sim+jpn")
    parser.add_argument("--require-ocr", action="store_true")
    parser.add_argument("--require-expected-title-ocr", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    package_dir = Path(args.package_dir).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else package_dir / "rendered_title_visibility"
    write_json(package_dir / "rendered_title_visibility_contract_audit.json", report)
    write_markdown(package_dir / "rendered_title_visibility_contract_audit.md", report)
    write_json(output_dir / "rendered_title_visibility_contract_audit.json", report)
    write_markdown(output_dir / "rendered_title_visibility_contract_audit.md", report)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(json.dumps({"status": report["status"], "blockers": report["blockers"]}, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

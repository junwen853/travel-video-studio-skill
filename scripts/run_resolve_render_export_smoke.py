#!/usr/bin/env python3
"""Run a no-material DaVinci Resolve render/export smoke test."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import prepare_resolve_render
import run_resolve_delivery_structure_smoke


VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v"}

QUALITY_PROFILES: dict[str, dict[str, Any]] = {
    "quick-720": {
        "timeline_fps": 30.0,
        "timeline_width": 1280,
        "timeline_height": 720,
        "width": 1280,
        "height": 720,
        "fps": 30.0,
        "video_quality": 20000,
        "min_width": 1280,
        "min_height": 720,
        "min_fps": 24.0,
        "min_video_quality": 20000,
        "min_video_bitrate_mbps": 0.0,
    },
    "delivery-4k": {
        "timeline_fps": 59.94,
        "timeline_width": 3840,
        "timeline_height": 2160,
        "width": 3840,
        "height": 2160,
        "fps": 59.94,
        "video_quality": 80000,
        "min_width": 3840,
        "min_height": 2160,
        "min_fps": 59.0,
        "min_video_quality": 80000,
        "min_video_bitrate_mbps": 0.0,
    },
}


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Resolve Render Export Smoke",
        "",
        f"Status: `{report['status']}`",
        "",
        "## Summary",
        "",
        "```json",
        json.dumps(report["summary"], ensure_ascii=False, indent=2),
        "```",
    ]
    if report.get("blockers"):
        lines.extend(["", "## Blockers"])
        lines.extend(f"- {item}" for item in report["blockers"])
    if report.get("warnings"):
        lines.extend(["", "## Warnings"])
        lines.extend(f"- {item}" for item in report["warnings"])
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    lines.extend(["", "## Outputs"])
    for key, value in report["outputs"].items():
        lines.append(f"- {key}: `{value}`")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def render_job_count(project: Any) -> int | None:
    for method_name in ("GetRenderJobList", "GetRenderJobs"):
        method = getattr(project, method_name, None)
        if not callable(method):
            continue
        try:
            jobs = method()
        except Exception:  # noqa: BLE001
            continue
        if isinstance(jobs, dict):
            return len(jobs)
        if isinstance(jobs, list):
            return len(jobs)
    return None


def is_rendering(resolve: Any, project: Any) -> bool | None:
    for owner in (project, resolve):
        method = getattr(owner, "IsRenderingInProgress", None)
        if not callable(method):
            continue
        try:
            return bool(method())
        except Exception:  # noqa: BLE001
            continue
    return None


def render_job_status(project: Any, job_id: str | None) -> dict[str, Any]:
    if not job_id:
        return {}
    method = getattr(project, "GetRenderJobStatus", None)
    if not callable(method):
        return {"error": "GetRenderJobStatus is not callable in this Resolve scripting environment."}
    try:
        status = method(job_id)
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}
    return status if isinstance(status, dict) else {"raw": status}


def render_complete(status: dict[str, Any], rendering: bool | None) -> bool:
    if rendering is False:
        return True
    text = " ".join(str(value).casefold() for value in status.values())
    if any(token in text for token in ("complete", "completed", "success", "finished")):
        return True
    try:
        if float(status.get("CompletionPercentage") or status.get("completionPercentage") or 0) >= 100:
            return True
    except (TypeError, ValueError):
        pass
    return False


def files_snapshot(target_dir: Path) -> set[Path]:
    if not target_dir.exists():
        return set()
    return {path.resolve() for path in target_dir.iterdir() if path.is_file()}


def newest_video(target_dir: Path, before: set[Path]) -> Path | None:
    if not target_dir.exists():
        return None
    candidates = [
        path.resolve()
        for path in target_dir.iterdir()
        if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS and path.resolve() not in before
    ]
    if not candidates:
        candidates = [path.resolve() for path in target_dir.iterdir() if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS]
    return max(candidates, key=lambda item: item.stat().st_mtime, default=None)


def frame_rate(value: str | None) -> float | None:
    if not value or value == "0/0":
        return None
    if "/" in value:
        left, right = value.split("/", 1)
        try:
            denominator = float(right)
            return float(left) / denominator if denominator else None
        except ValueError:
            return None
    try:
        return float(value)
    except ValueError:
        return None


def ffprobe_output(path: Path) -> tuple[dict[str, Any], str | None]:
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return {}, (proc.stderr or proc.stdout).strip()
    try:
        return json.loads(proc.stdout), None
    except json.JSONDecodeError as exc:
        return {}, f"Unable to parse ffprobe JSON: {exc}"


def extract_sample_frame(video: Path, package_dir: Path, seconds: float) -> dict[str, Any]:
    qa_dir = package_dir / "qa"
    qa_dir.mkdir(parents=True, exist_ok=True)
    jpg_path = qa_dir / f"resolve_export_sample_{int(round(seconds * 1000)):06d}ms.jpg"
    jpg_proc = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-ss",
            f"{seconds:.3f}",
            "-i",
            str(video),
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(jpg_path),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    raw_proc = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{seconds:.3f}",
            "-i",
            str(video),
            "-frames:v",
            "1",
            "-vf",
            "scale=160:-1",
            "-pix_fmt",
            "gray",
            "-f",
            "rawvideo",
            "-",
        ],
        check=False,
        capture_output=True,
    )
    row: dict[str, Any] = {
        "seconds": seconds,
        "file": str(jpg_path),
        "extracted": jpg_proc.returncode == 0 and jpg_path.exists(),
        "rawMetricsAvailable": raw_proc.returncode == 0 and bool(raw_proc.stdout),
    }
    if jpg_proc.returncode != 0:
        row["extractError"] = (jpg_proc.stderr or jpg_proc.stdout).strip()
    if raw_proc.returncode != 0 or not raw_proc.stdout:
        row["metricError"] = raw_proc.stderr.decode("utf-8", "replace").strip()
        return row
    values = list(raw_proc.stdout)
    mean = sum(values) / len(values)
    variance = sum((value - mean) ** 2 for value in values) / len(values)
    stddev = variance**0.5
    row.update(
        {
            "meanLuma": round(mean, 3),
            "stddevLuma": round(stddev, 3),
            "minLuma": min(values),
            "maxLuma": max(values),
            "likelyBlank": bool(mean < 3.0 or stddev < 1.0),
        }
    )
    return row


def verify_smoke_output(path: Path | None, package_dir: Path, args: argparse.Namespace) -> tuple[list[str], list[str], dict[str, Any]]:
    blockers: list[str] = []
    warnings: list[str] = []
    evidence: dict[str, Any] = {"output": str(path) if path else None}
    if not path:
        return ["Resolve render export did not produce a video file."], warnings, evidence
    if not path.exists():
        return [f"Resolve render export output does not exist: {path}"], warnings, evidence
    size_bytes = path.stat().st_size
    probe, probe_error = ffprobe_output(path)
    if probe_error:
        blockers.append(f"ffprobe failed for Resolve render export: {probe_error}")
    video_stream = next((item for item in probe.get("streams", []) if item.get("codec_type") == "video"), None)
    audio_stream = next((item for item in probe.get("streams", []) if item.get("codec_type") == "audio"), None)
    duration = float((probe.get("format") or {}).get("duration") or 0)
    fps = frame_rate((video_stream or {}).get("avg_frame_rate") or (video_stream or {}).get("r_frame_rate"))
    if size_bytes < int(args.min_size_mb * 1024 * 1024):
        blockers.append(f"Resolve render export is too small: {size_bytes} bytes.")
    if duration < args.min_duration_seconds:
        blockers.append(f"Resolve render export duration {duration:.3f}s is below {args.min_duration_seconds:.3f}s.")
    if not video_stream:
        blockers.append("Resolve render export has no video stream.")
    if not audio_stream:
        blockers.append("Resolve render export has no audio stream.")
    if video_stream:
        width = int(video_stream.get("width") or 0)
        height = int(video_stream.get("height") or 0)
        bitrate_mbps = round(float(video_stream.get("bit_rate") or 0) / 1_000_000, 3)
        if width < args.min_width:
            blockers.append(f"Resolve render export width {width} is below {args.min_width}.")
        if height < args.min_height:
            blockers.append(f"Resolve render export height {height} is below {args.min_height}.")
        if fps is None or fps < args.min_fps:
            blockers.append(f"Resolve render export fps {fps} is below {args.min_fps}.")
        if bitrate_mbps < args.min_video_bitrate_mbps:
            blockers.append(
                f"Resolve render export video bitrate {bitrate_mbps} Mbps is below {args.min_video_bitrate_mbps} Mbps."
            )
    sample_frames: list[dict[str, Any]] = []
    if path.exists() and duration > 0:
        samples = sorted({0.1, max(0.1, min(duration - 0.1, duration / 2.0))})
        sample_frames = [extract_sample_frame(path, package_dir, seconds) for seconds in samples]
        if any(not row.get("extracted") for row in sample_frames):
            blockers.append("Resolve render export sample frame extraction failed.")
        if any(not row.get("rawMetricsAvailable") for row in sample_frames):
            blockers.append("Resolve render export sample frame luma metrics failed.")
        if any(row.get("likelyBlank") for row in sample_frames):
            blockers.append("Resolve render export sample frames look blank.")
    evidence.update(
        {
            "sizeBytes": size_bytes,
            "durationSeconds": duration,
            "video": {
                "codec": video_stream.get("codec_name") if video_stream else None,
                "width": video_stream.get("width") if video_stream else None,
                "height": video_stream.get("height") if video_stream else None,
                "avgFrameRate": video_stream.get("avg_frame_rate") if video_stream else None,
                "frameRateValue": fps,
                "bitrateMbps": round(float(video_stream.get("bit_rate") or 0) / 1_000_000, 3) if video_stream else None,
            },
            "audio": {
                "codec": audio_stream.get("codec_name") if audio_stream else None,
                "channels": audio_stream.get("channels") if audio_stream else None,
                "sampleRate": audio_stream.get("sample_rate") if audio_stream else None,
            },
            "sampleFrames": sample_frames,
        }
    )
    return blockers, warnings, evidence


def render_settings(args: argparse.Namespace, target_dir: Path, custom_name: str) -> dict[str, Any]:
    return {
        "SelectAllFrames": True,
        "TargetDir": str(target_dir),
        "CustomName": custom_name,
        "UniqueFilenameStyle": 1,
        "ExportVideo": True,
        "ExportAudio": True,
        "FormatWidth": int(args.width),
        "FormatHeight": int(args.height),
        "FrameRate": float(args.fps),
        "PixelAspectRatio": "square",
        "VideoQuality": int(args.video_quality),
        "AudioCodec": "aac",
        "AudioBitDepth": 16,
        "AudioSampleRate": 48000,
        "NetworkOptimization": True,
    }


def apply_render_export(
    *,
    structure_report: dict[str, Any],
    output_dir: Path,
    args: argparse.Namespace,
) -> dict[str, Any]:
    summary = structure_report.get("summary") or {}
    target_dir = output_dir / "resolve_render_export"
    target_dir.mkdir(parents=True, exist_ok=True)
    custom_name = args.custom_name or "no_material_resolve_render_export_smoke"
    settings = render_settings(args, target_dir, custom_name)
    resolve = prepare_resolve_render.get_resolve()
    project_manager = resolve.GetProjectManager()
    project_name = summary.get("projectName")
    timeline_name = summary.get("timelineName")
    project = project_manager.LoadProject(project_name)
    if not project:
        raise RuntimeError(f"Resolve project not found for render-export smoke: {project_name}")
    timeline = prepare_resolve_render.find_timeline(project, timeline_name)
    if not timeline:
        raise RuntimeError(f"Resolve timeline not found for render-export smoke: {timeline_name}")
    project.SetCurrentTimeline(timeline)
    before_files = files_snapshot(target_dir)
    before_job_count = render_job_count(project)
    try:
        resolve.OpenPage("deliver")
    except Exception:
        pass
    resolved_format, resolved_codec, available = prepare_resolve_render.resolve_format_and_codec(
        project,
        args.render_format,
        args.codec,
    )
    if not project.SetCurrentRenderFormatAndCodec(resolved_format, resolved_codec):
        raise RuntimeError(f"Resolve rejected render format/codec: {resolved_format}/{resolved_codec}")
    if not project.SetCurrentRenderMode(1):
        raise RuntimeError("Resolve rejected single-clip render mode for render-export smoke.")
    if not project.SetRenderSettings(settings):
        raise RuntimeError("Resolve rejected render settings for render-export smoke.")
    job_id = project.AddRenderJob()
    if not job_id:
        raise RuntimeError("Resolve did not return a render job id for render-export smoke.")
    started = bool(project.StartRendering([job_id], bool(args.interactive)))
    if not started:
        raise RuntimeError("Resolve did not start rendering the synthetic export smoke job.")

    start = time.time()
    status_rows: list[dict[str, Any]] = []
    while time.time() - start <= args.timeout_seconds:
        status = render_job_status(project, job_id)
        rendering = is_rendering(resolve, project)
        status_rows.append({"elapsedSeconds": round(time.time() - start, 3), "isRendering": rendering, "status": status})
        if render_complete(status, rendering):
            break
        time.sleep(args.poll_seconds)
    elapsed = time.time() - start
    final_status = render_job_status(project, job_id)
    final_rendering_state = is_rendering(resolve, project)
    output_path = newest_video(target_dir, before_files)
    after_job_count = render_job_count(project)
    project_manager.SaveProject()
    return {
        "projectName": project.GetName(),
        "timelineName": timeline.GetName(),
        "targetDir": str(target_dir),
        "customName": custom_name,
        "requestedFormat": args.render_format,
        "requestedCodec": args.codec,
        "resolvedFormat": resolved_format,
        "resolvedCodec": resolved_codec,
        "availableFormats": available["formats"],
        "availableCodecs": available["codecs"],
        "renderSettings": settings,
        "beforeRenderJobCount": before_job_count,
        "afterRenderJobCount": after_job_count,
        "renderJobCountDelta": None
        if before_job_count is None or after_job_count is None
        else after_job_count - before_job_count,
        "jobId": job_id,
        "started": started,
        "elapsedSeconds": round(elapsed, 3),
        "timeoutSeconds": args.timeout_seconds,
        "completed": render_complete(final_status, final_rendering_state),
        "isRenderingAfterPoll": final_rendering_state,
        "jobStatus": final_status,
        "statusPollRows": status_rows[-10:],
        "outputPath": str(output_path) if output_path else None,
    }


def structure_prerequisite_ok(report: dict[str, Any]) -> tuple[bool, list[str]]:
    summary = report.get("summary") or {}
    proof = report.get("readbackIdentityProof") or {}
    blockers: list[str] = []
    if report.get("status") != "passed":
        blockers.extend(f"structure prerequisite: {item}" for item in report.get("blockers", []))
    if not (summary.get("readbackIdentityAccepted") or proof.get("accepted")):
        blockers.append("structure prerequisite did not have accepted readback identity.")
    if not (summary.get("readbackSourcePathsMatch") or proof.get("sourcePathsMatch")):
        blockers.append("structure prerequisite did not prove source paths match.")
    if summary.get("readbackA1ItemCount") not in (0, None):
        blockers.append("structure prerequisite has A1 source-audio items.")
    if summary.get("readbackA2ItemCount") not in (0, None):
        blockers.append("structure prerequisite has A2 voiceover items.")
    return not blockers, blockers


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    structure_args = SimpleNamespace(
        output_dir=str(output_dir / "resolve_delivery_structure_for_export"),
        overwrite=True,
        apply=bool(args.apply),
        allow_current_project_fallback=False,
        fallback_project_name=None,
        project_name=args.resolve_project_name,
        timeline_name=args.resolve_timeline_name,
        duration_seconds=args.duration_seconds,
        clip_seconds=args.clip_seconds,
        clip_count=args.clip_count,
        fps=args.timeline_fps,
        width=args.timeline_width,
        height=args.timeline_height,
        json=True,
    )
    structure_report = run_resolve_delivery_structure_smoke.build_report(structure_args)

    blockers: list[str] = []
    warnings: list[str] = []
    export_report: dict[str, Any] | None = None
    output_evidence: dict[str, Any] = {}
    if args.video_quality < args.min_video_quality:
        blockers.append(
            f"Resolve render export VideoQuality {args.video_quality} is below {args.min_video_quality}."
        )
    if not args.apply:
        warnings.append("render_export_smoke: dry-run only; add --apply to create a throwaway Resolve render and ffprobe it.")
    else:
        ok, structure_blockers = structure_prerequisite_ok(structure_report)
        blockers.extend(structure_blockers)
        if ok:
            try:
                export_report = apply_render_export(structure_report=structure_report, output_dir=output_dir, args=args)
            except Exception as exc:  # noqa: BLE001
                blockers.append(f"Resolve render export apply failed: {exc}")
            if export_report:
                if not export_report.get("completed"):
                    blockers.append("Resolve render export did not report completion before timeout.")
                package_dir = output_dir / "render_export_verification"
                package_dir.mkdir(parents=True, exist_ok=True)
                output_path = Path(export_report["outputPath"]).expanduser().resolve() if export_report.get("outputPath") else None
                output_blockers, output_warnings, output_evidence = verify_smoke_output(output_path, package_dir, args)
                blockers.extend(output_blockers)
                warnings.extend(output_warnings)

    status = "blocked" if blockers else "passed_with_warnings" if warnings else "passed"
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status if args.apply else ("ready_for_apply" if not blockers else "blocked"),
        "summary": {
            "qualityProfile": args.quality_profile,
            "applyRequested": bool(args.apply),
            "structureStatus": structure_report.get("status"),
            "structureReadbackIdentityAccepted": (structure_report.get("summary") or {}).get("readbackIdentityAccepted"),
            "structureSourcePathsMatch": (structure_report.get("summary") or {}).get("readbackSourcePathsMatch"),
            "requestedRenderWidth": int(args.width),
            "requestedRenderHeight": int(args.height),
            "requestedRenderFps": float(args.fps),
            "renderVideoQuality": int(args.video_quality),
            "minRenderWidth": int(args.min_width),
            "minRenderHeight": int(args.min_height),
            "minRenderFps": float(args.min_fps),
            "minRenderVideoQuality": int(args.min_video_quality),
            "minVideoBitrateMbps": float(args.min_video_bitrate_mbps),
            "highQualityDeliveryProfile": args.quality_profile == "delivery-4k",
            "renderStarted": bool(export_report and export_report.get("started")),
            "renderCompleted": bool(export_report and export_report.get("completed")),
            "renderJobCountDelta": export_report.get("renderJobCountDelta") if export_report else None,
            "outputPath": output_evidence.get("output"),
            "outputDurationSeconds": output_evidence.get("durationSeconds"),
            "outputWidth": (output_evidence.get("video") or {}).get("width"),
            "outputHeight": (output_evidence.get("video") or {}).get("height"),
            "outputFps": (output_evidence.get("video") or {}).get("frameRateValue"),
            "outputBitrateMbps": (output_evidence.get("video") or {}).get("bitrateMbps"),
            "outputHasAudio": bool((output_evidence.get("audio") or {}).get("codec")),
            "sampleFrameCount": len(output_evidence.get("sampleFrames") or []),
            "claimsFinalRender": False,
            "blockers": len(blockers),
            "warnings": len(warnings),
        },
        "blockers": blockers,
        "warnings": warnings,
        "resolveDeliveryStructurePrerequisite": {
            "status": structure_report.get("status"),
            "summary": structure_report.get("summary"),
            "readbackIdentityProof": structure_report.get("readbackIdentityProof"),
            "outputs": structure_report.get("outputs"),
            "safety": structure_report.get("safety"),
        },
        "renderExport": export_report,
        "outputEvidence": output_evidence,
        "qualityCaveats": [
            "This smoke proves Resolve can render a synthetic throwaway timeline; it is not real trip, route, style, subtitle-visibility, or BGM-quality proof.",
            "The synthetic project may queue/start exactly one render job only when --apply is supplied.",
            "Synthetic output bitrate can differ from requested VideoQuality because short simple footage compresses differently; final delivery still needs verify_render_delivery.py bitrate checks.",
            "Final travel delivery still requires package gates, approved media/assets, Resolve readback, render verification, and full final QA.",
        ],
        "outputs": {
            "outputDir": str(output_dir),
            "reportJson": str(output_dir / "resolve_render_export_smoke_report.json"),
            "reportMd": str(output_dir / "resolve_render_export_smoke_report.md"),
            "structureDir": str(output_dir / "resolve_delivery_structure_for_export"),
            "renderDir": str(output_dir / "resolve_render_export"),
            "verificationDir": str(output_dir / "render_export_verification"),
        },
        "safety": {
            "writesResolve": bool(args.apply),
            "createsNewResolveProjectOnly": bool(args.apply),
            "setsResolveRenderSettings": bool(args.apply and export_report),
            "queuesRender": bool(args.apply and export_report and export_report.get("jobId")),
            "startsRender": bool(args.apply and export_report and export_report.get("started")),
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
            "claimsFinalRender": False,
            "launchesJianyingOrCapCut": False,
        },
    }
    write_json(output_dir / "resolve_render_export_smoke_report.json", report)
    write_markdown(output_dir / "resolve_render_export_smoke_report.md", report)
    return report


def apply_quality_profile(args: argparse.Namespace) -> None:
    profile = QUALITY_PROFILES[args.quality_profile]
    for field, value in profile.items():
        if getattr(args, field) is None:
            setattr(args, field, value)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a synthetic DaVinci Resolve render/export smoke.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--apply", action="store_true", help="Create a throwaway Resolve project, queue/start one short render, and verify the output.")
    parser.add_argument(
        "--quality-profile",
        choices=sorted(QUALITY_PROFILES),
        default="quick-720",
        help="Render/export preset. Use delivery-4k to prove a short high-quality 4K/59.94/high-VideoQuality export path.",
    )
    parser.add_argument("--resolve-project-name")
    parser.add_argument("--resolve-timeline-name")
    parser.add_argument("--duration-seconds", type=float, default=0.8)
    parser.add_argument("--clip-seconds", type=float, default=0.45)
    parser.add_argument("--clip-count", type=int, default=3)
    parser.add_argument("--timeline-fps", type=float)
    parser.add_argument("--timeline-width", type=int)
    parser.add_argument("--timeline-height", type=int)
    parser.add_argument("--width", type=int)
    parser.add_argument("--height", type=int)
    parser.add_argument("--fps", type=float)
    parser.add_argument("--video-quality", type=int)
    parser.add_argument("--format", dest="render_format", default="mp4")
    parser.add_argument("--codec", default="H.264")
    parser.add_argument("--custom-name")
    parser.add_argument("--timeout-seconds", type=float, default=120.0)
    parser.add_argument("--poll-seconds", type=float, default=2.0)
    parser.add_argument("--interactive", action="store_true")
    parser.add_argument("--min-duration-seconds", type=float, default=0.8)
    parser.add_argument("--min-size-mb", type=float, default=0.02)
    parser.add_argument("--min-width", type=int)
    parser.add_argument("--min-height", type=int)
    parser.add_argument("--min-fps", type=float)
    parser.add_argument("--min-video-quality", type=int)
    parser.add_argument("--min-video-bitrate-mbps", type=float)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    apply_quality_profile(args)

    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"], "warnings": report["warnings"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

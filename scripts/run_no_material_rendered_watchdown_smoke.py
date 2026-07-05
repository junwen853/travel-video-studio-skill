#!/usr/bin/env python3
"""Run a no-material rendered watchdown smoke with real MP4 samples."""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any


FRAME_SAMPLE_SECONDS = (0.25, 1.0, 1.75)
AUDIO_PROBE_FREQUENCIES = (110, 165, 220, 330, 440, 660, 880, 1320, 1760, 2640, 3520)
INTERNAL_TERMS = (
    "qa",
    "v14",
    "codex",
    "resolve",
    "davinci",
    "skill",
    "export",
    "render",
    "fixed",
    "removed",
    "本次剪辑",
    "修复",
    "交付",
)


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def clean(value: Any) -> str:
    return " ".join(str(value or "").split()).strip()


def require_tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"{name} is required for rendered watchdown smoke.")
    return path


def ffmpeg_has_filter(ffmpeg: str, filter_name: str) -> bool:
    proc = run([ffmpeg, "-hide_banner", "-filters"])
    return proc.returncode == 0 and f" {filter_name} " in proc.stdout


def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=False, capture_output=True, text=True)


def ffprobe_json(video: Path) -> tuple[dict[str, Any], str | None]:
    proc = run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(video)])
    if proc.returncode != 0:
        return {}, (proc.stderr or proc.stdout).strip()
    try:
        return json.loads(proc.stdout), None
    except json.JSONDecodeError as exc:
        return {}, f"Unable to parse ffprobe JSON: {exc}"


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


def generate_case_video(ffmpeg: str, output: Path, case: dict[str, Any], overwrite: bool, *, drawtext_available: bool) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        if not overwrite:
            return
        output.unlink()

    title = clean(case.get("visibleTitle")) or "TRAVEL WATCHDOWN"
    drawtext = (
        f"drawtext=text='{title}':x=(w-text_w)/2:y=h*0.40:fontsize=76:"
        "fontcolor=white:box=1:boxcolor=black@0.30:boxborderw=18"
    )
    video_filter = f"format=yuv420p,{drawtext}" if case.get("drawTitle", True) and drawtext_available else "format=yuv420p"

    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y" if overwrite else "-n",
        "-f",
        "lavfi",
        "-i",
        str(case["videoSource"]),
        "-f",
        "lavfi",
        "-i",
        str(case["audioSource"]),
        "-t",
        str(case["durationSeconds"]),
        "-vf",
        video_filter,
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        "-movflags",
        "+faststart",
        str(output),
    ]
    proc = run(cmd)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout).strip())


def extract_frame_metrics(ffmpeg: str, video: Path, output_dir: Path, seconds: float) -> dict[str, Any]:
    qa_dir = output_dir / "frames"
    qa_dir.mkdir(parents=True, exist_ok=True)
    jpg_path = qa_dir / f"{video.stem}_{int(seconds * 1000):04d}ms.jpg"
    jpg_proc = subprocess.run(
        [
            ffmpeg,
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
            ffmpeg,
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


def extract_audio_samples(ffmpeg: str, video: Path, sample_rate: int) -> tuple[list[float], str | None]:
    proc = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(video),
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(sample_rate),
            "-f",
            "s16le",
            "-",
        ],
        check=False,
        capture_output=True,
    )
    if proc.returncode != 0 or not proc.stdout:
        return [], proc.stderr.decode("utf-8", "replace").strip()
    raw = proc.stdout
    samples: list[float] = []
    for index in range(0, len(raw) - 1, 2):
        integer = int.from_bytes(raw[index : index + 2], byteorder="little", signed=True)
        samples.append(integer / 32768.0)
    return samples, None


def goertzel_power(samples: list[float], sample_rate: int, frequency: float) -> float:
    if not samples:
        return 0.0
    omega = 2.0 * math.pi * frequency / sample_rate
    coeff = 2.0 * math.cos(omega)
    q0 = q1 = q2 = 0.0
    for sample in samples:
        q0 = coeff * q1 - q2 + sample
        q2 = q1
        q1 = q0
    return q1 * q1 + q2 * q2 - coeff * q1 * q2


def audio_metrics(ffmpeg: str, video: Path, sample_rate: int) -> dict[str, Any]:
    samples, error = extract_audio_samples(ffmpeg, video, sample_rate)
    row: dict[str, Any] = {
        "sampleRate": sample_rate,
        "sampleCount": len(samples),
        "metricsAvailable": bool(samples),
    }
    if error:
        row["error"] = error
    if not samples:
        return row
    rms = math.sqrt(sum(sample * sample for sample in samples) / len(samples))
    chunk_size = max(1, sample_rate // 10)
    chunk_rms = []
    for index in range(0, len(samples), chunk_size):
        chunk = samples[index : index + chunk_size]
        if chunk:
            chunk_rms.append(math.sqrt(sum(sample * sample for sample in chunk) / len(chunk)))
    powers = {str(freq): goertzel_power(samples, sample_rate, freq) for freq in AUDIO_PROBE_FREQUENCIES}
    total_power = sum(powers.values()) or 1.0
    normalized = {freq: power / total_power for freq, power in powers.items()}
    active_bands = [freq for freq, share in normalized.items() if share >= 0.04]
    row.update(
        {
            "rms": round(rms, 6),
            "chunkRmsMin": round(min(chunk_rms), 6) if chunk_rms else None,
            "chunkRmsMax": round(max(chunk_rms), 6) if chunk_rms else None,
            "activeBandCount": len(active_bands),
            "activeBands": active_bands,
            "dominantBandShare": round(max(normalized.values()), 6),
            "likelyHumTone": bool(len(active_bands) <= 2 and max(normalized.values()) >= 0.70),
        }
    )
    return row


def case_metadata_issues(case: dict[str, Any]) -> list[str]:
    issues: list[str] = []
    text = f"{clean(case.get('visibleTitle'))} {clean(case.get('viewerCaption'))} {clean(case.get('notes'))}".lower()
    if any(term in text for term in INTERNAL_TERMS):
        issues.append("internal_workflow_text_visible_to_viewer")
    if case.get("orientationIntent") != "landscape":
        issues.append("portrait_or_non_landscape_render_intent")
    if not case.get("viewerFacingText"):
        issues.append("missing_viewer_facing_text")
    if not case.get("hasRouteOrSceneBridge"):
        issues.append("missing_route_or_scene_bridge")
    if not case.get("bgmOnlyNoSourceVoice"):
        issues.append("source_voice_or_camera_audio_leaks_into_bgm_only_section")
    if case.get("claimsFinalRender"):
        issues.append("claims_final_render_from_no_material_fixture")
    return issues


def audit_case(case: dict[str, Any], video: Path, output_dir: Path, args: argparse.Namespace) -> dict[str, Any]:
    ffmpeg = require_tool("ffmpeg")
    probe, probe_error = ffprobe_json(video)
    video_stream = next((item for item in probe.get("streams", []) if item.get("codec_type") == "video"), None)
    audio_stream = next((item for item in probe.get("streams", []) if item.get("codec_type") == "audio"), None)
    duration = float((probe.get("format") or {}).get("duration") or 0)
    width = int((video_stream or {}).get("width") or 0)
    height = int((video_stream or {}).get("height") or 0)
    fps = frame_rate((video_stream or {}).get("avg_frame_rate") or (video_stream or {}).get("r_frame_rate"))
    frame_rows = [extract_frame_metrics(ffmpeg, video, output_dir, seconds) for seconds in FRAME_SAMPLE_SECONDS]
    audio = audio_metrics(ffmpeg, video, args.audio_sample_rate)

    issues = case_metadata_issues(case)
    if probe_error:
        issues.append("ffprobe_failed")
    if not video_stream:
        issues.append("missing_video_stream")
    if not audio_stream:
        issues.append("missing_audio_stream")
    if duration < args.min_duration_seconds:
        issues.append("duration_too_short")
    if width < args.min_width or height < args.min_height:
        issues.append("render_resolution_too_low")
    if width <= height:
        issues.append("rendered_video_not_landscape")
    if fps is None or fps < args.min_fps:
        issues.append("render_fps_too_low")
    if not frame_rows or any(not row.get("extracted") for row in frame_rows):
        issues.append("sample_frame_extraction_failed")
    if any(not row.get("rawMetricsAvailable") for row in frame_rows):
        issues.append("sample_frame_metrics_missing")
    if any(row.get("likelyBlank") for row in frame_rows):
        issues.append("blank_or_static_black_sample_frame")
    if not audio.get("metricsAvailable"):
        issues.append("audio_metrics_missing")
    if float(audio.get("rms") or 0.0) < args.min_audio_rms:
        issues.append("audio_too_quiet")
    if int(audio.get("activeBandCount") or 0) < args.min_active_audio_bands:
        issues.append("audio_not_music_like_enough_active_bands")
    if audio.get("likelyHumTone") or float(audio.get("dominantBandShare") or 1.0) > args.max_dominant_band_share:
        issues.append("hum_or_single_tone_audio")

    return {
        "caseId": case["caseId"],
        "status": "blocked" if issues else "passed",
        "issues": issues,
        "metadata": {
            "visibleTitle": case.get("visibleTitle"),
            "viewerCaption": case.get("viewerCaption"),
            "orientationIntent": case.get("orientationIntent"),
            "hasRouteOrSceneBridge": case.get("hasRouteOrSceneBridge"),
            "bgmOnlyNoSourceVoice": case.get("bgmOnlyNoSourceVoice"),
            "claimsFinalRender": case.get("claimsFinalRender"),
        },
        "video": {
            "path": str(video),
            "durationSeconds": round(duration, 3),
            "width": width,
            "height": height,
            "fps": fps,
            "hasAudioStream": bool(audio_stream),
            "sizeBytes": video.stat().st_size if video.exists() else None,
            "probeError": probe_error,
        },
        "sampleFrames": frame_rows,
        "audio": audio,
    }


def fixture_cases() -> list[dict[str, Any]]:
    return [
        {
            "caseId": "good_rendered_watchdown_probe",
            "fileName": "good_rendered_watchdown_probe.mp4",
            "videoSource": "testsrc2=s=1920x1080:r=30:d=2.2",
            "audioSource": (
                "aevalsrc=0.030*sin(2*PI*220*t)+0.035*sin(2*PI*330*t)+"
                "0.025*sin(2*PI*440*t)+0.020*sin(2*PI*660*t)+0.018*sin(2*PI*880*t):s=48000:d=2.2"
            ),
            "durationSeconds": 2.2,
            "visibleTitle": "Morning Harbor",
            "viewerCaption": "The route opens by the water before the city wakes.",
            "orientationIntent": "landscape",
            "viewerFacingText": True,
            "hasRouteOrSceneBridge": True,
            "bgmOnlyNoSourceVoice": True,
            "claimsFinalRender": False,
            "notes": "synthetic MP4 proof only; final still needs real footage and approved BGM",
            "drawTitle": True,
        },
        {
            "caseId": "bad_rendered_watchdown_trap",
            "fileName": "bad_rendered_watchdown_trap.mp4",
            "videoSource": "color=c=black:s=1080x1920:r=30:d=2.2",
            "audioSource": "sine=frequency=440:sample_rate=48000:d=2.2",
            "durationSeconds": 2.2,
            "visibleTitle": "V14 QA fixed export",
            "viewerCaption": "本次剪辑已经修复竖屏和BGM",
            "orientationIntent": "portrait",
            "viewerFacingText": False,
            "hasRouteOrSceneBridge": False,
            "bgmOnlyNoSourceVoice": False,
            "claimsFinalRender": True,
            "notes": "black portrait internal QA slate with sine hum placeholder",
            "drawTitle": False,
        },
    ]


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# No-Material Rendered Watchdown Smoke",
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
        lines.extend(["", "## Blockers"])
        lines.extend(f"- {item}" for item in report["blockers"])
    if report["warnings"]:
        lines.extend(["", "## Warnings"])
        lines.extend(f"- {item}" for item in report["warnings"])
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    blockers: list[str] = []
    warnings: list[str] = []
    try:
        ffmpeg = require_tool("ffmpeg")
        require_tool("ffprobe")
        drawtext_available = ffmpeg_has_filter(ffmpeg, "drawtext")
    except RuntimeError as exc:
        ffmpeg = ""
        drawtext_available = False
        blockers.append(str(exc))

    audited_cases: list[dict[str, Any]] = []
    if not blockers:
        media_dir = output_dir / "synthetic_rendered_media"
        for case in fixture_cases():
            video = media_dir / str(case["fileName"])
            try:
                generate_case_video(ffmpeg, video, case, args.overwrite, drawtext_available=drawtext_available)
                audited_cases.append(audit_case(case, video, output_dir / "qa", args))
            except Exception as exc:  # noqa: BLE001
                audited_cases.append(
                    {
                        "caseId": case["caseId"],
                        "status": "blocked",
                        "issues": [f"fixture_generation_or_audit_failed: {exc}"],
                    }
                )

    good_case = next((case for case in audited_cases if case.get("caseId") == "good_rendered_watchdown_probe"), {})
    bad_case = next((case for case in audited_cases if case.get("caseId") == "bad_rendered_watchdown_trap"), {})
    good_passed = good_case.get("status") == "passed"
    bad_issues = bad_case.get("issues") or []
    bad_trap_blocked = bad_case.get("status") == "blocked" and len(bad_issues) >= args.min_bad_trap_blockers

    if not good_passed:
        blockers.extend(f"good_rendered_watchdown_probe: {item}" for item in good_case.get("issues", ["not audited"]))
    if not bad_trap_blocked:
        blockers.append("bad_rendered_watchdown_trap: black/portrait/internal-text/hum fixture did not block strongly enough")

    good_video = good_case.get("video") or {}
    good_audio = good_case.get("audio") or {}
    good_frames = good_case.get("sampleFrames") or []
    status = "blocked" if blockers else "passed_with_warnings" if warnings else "passed"
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "goodRenderedWatchdownPassed": good_passed,
            "badRenderedWatchdownTrapBlocked": bad_trap_blocked,
            "badRenderedWatchdownTrapBlockerCount": len(bad_issues),
            "ffmpegAvailable": bool(shutil.which("ffmpeg")),
            "ffprobeAvailable": bool(shutil.which("ffprobe")),
            "drawtextAvailable": drawtext_available,
            "goodRenderedWatchdownFile": good_video.get("path"),
            "goodFrameSampleCount": len(good_frames),
            "goodFrameSamplesNonblank": bool(good_frames) and not any(row.get("likelyBlank") for row in good_frames),
            "goodFrameSamplesLandscape": bool(good_video.get("width") and good_video.get("height"))
            and int(good_video.get("width") or 0) > int(good_video.get("height") or 0),
            "goodAudioStreamPresent": bool(good_video.get("hasAudioStream")),
            "goodAudioActiveBandCount": good_audio.get("activeBandCount"),
            "goodAudioDominantBandShare": good_audio.get("dominantBandShare"),
            "goodAudioNotHumLike": bool(
                good_audio.get("metricsAvailable")
                and not good_audio.get("likelyHumTone")
                and float(good_audio.get("dominantBandShare") or 1.0) <= args.max_dominant_band_share
            ),
            "badBlackFrameTrapBlocked": "blank_or_static_black_sample_frame" in bad_issues,
            "badPortraitTrapBlocked": "rendered_video_not_landscape" in bad_issues,
            "badInternalTextTrapBlocked": "internal_workflow_text_visible_to_viewer" in bad_issues,
            "badHumAudioTrapBlocked": "hum_or_single_tone_audio" in bad_issues,
            "badFinalClaimTrapBlocked": "claims_final_render_from_no_material_fixture" in bad_issues,
            "requiresRealRenderWatchdownForFinalQuality": True,
            "claimsFinalRenderedWatchdown": False,
            "blockers": len(blockers),
            "warnings": len(warnings),
        },
        "blockers": blockers,
        "warnings": warnings,
        "cases": audited_cases,
        "outputs": {
            "outputDir": str(output_dir),
            "reportJson": str(output_dir / "no_material_rendered_watchdown_smoke_report.json"),
            "reportMd": str(output_dir / "no_material_rendered_watchdown_smoke_report.md"),
            "syntheticMediaDir": str(output_dir / "synthetic_rendered_media"),
            "qaDir": str(output_dir / "qa"),
        },
        "safety": {
            "writesResolve": False,
            "queuesRender": False,
            "startsRender": False,
            "launchesJianyingOrCapCut": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
            "usesUserFootage": False,
            "claimsFinalRenderedWatchdown": False,
        },
    }
    write_json(output_dir / "no_material_rendered_watchdown_smoke_report.json", report)
    write_markdown(output_dir / "no_material_rendered_watchdown_smoke_report.md", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a no-material rendered watchdown smoke.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--min-duration-seconds", type=float, default=1.8)
    parser.add_argument("--min-width", type=int, default=1280)
    parser.add_argument("--min-height", type=int, default=720)
    parser.add_argument("--min-fps", type=float, default=24.0)
    parser.add_argument("--audio-sample-rate", type=int, default=8000)
    parser.add_argument("--min-audio-rms", type=float, default=0.001)
    parser.add_argument("--min-active-audio-bands", type=int, default=4)
    parser.add_argument("--max-dominant-band-share", type=float, default=0.62)
    parser.add_argument("--min-bad-trap-blockers", type=int, default=8)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

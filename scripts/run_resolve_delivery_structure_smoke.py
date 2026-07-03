#!/usr/bin/env python3
"""Run a synthetic Resolve delivery-structure smoke for V1/V3/A3 readback."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import audit_resolve_timeline
import audit_resolve_writeability_state
import build_resolve_timeline
import check_resolve_api
import create_skill_benchmark_fixture


LANDSCAPE_ROLES = [
    "opening_or_chapter_establishing",
    "arrival_route_context",
    "day_place_transition_bridge",
    "ending_aftertaste",
]


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def ffmpeg_path() -> str:
    path = shutil.which("ffmpeg")
    if not path:
        raise RuntimeError("ffmpeg is required for Resolve delivery-structure smoke assets.")
    return path


def ffmpeg_has_filter(ffmpeg: str, filter_name: str) -> bool:
    result = subprocess.run([ffmpeg, "-hide_banner", "-filters"], check=False, capture_output=True, text=True)
    return f" {filter_name} " in result.stdout


def ffprobe_stream_counts(path: Path) -> dict[str, int]:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return {"video": -1, "audio": -1}
    result = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type",
            "-of",
            "json",
            str(path),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return {"video": -1, "audio": -1}
    try:
        streams = json.loads(result.stdout).get("streams") or []
    except json.JSONDecodeError:
        return {"video": -1, "audio": -1}
    return {
        "video": sum(1 for stream in streams if stream.get("codec_type") == "video"),
        "audio": sum(1 for stream in streams if stream.get("codec_type") == "audio"),
    }


def select_smoke_videos(manifest: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    priority = {role: index for index, role in enumerate(LANDSCAPE_ROLES)}
    videos = [
        item
        for item in manifest.get("videos", [])
        if item.get("orientation") == "landscape"
        and item.get("role") in priority
        and Path(str(item.get("path", ""))).exists()
    ]
    videos.sort(key=lambda item: (priority.get(str(item.get("role")), 999), str(item.get("fileName") or "")))
    return videos[:limit]


def create_structure_assets(output_dir: Path, duration: float, fps: float, width: int, height: int) -> dict[str, Any]:
    ffmpeg = ffmpeg_path()
    drawtext_available = ffmpeg_has_filter(ffmpeg, "drawtext")
    drawbox_available = ffmpeg_has_filter(ffmpeg, "drawbox")
    assets_dir = output_dir / "structure_assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    bgm_path = assets_dir / "synthetic_structure_a3_bed.wav"
    overlay_path = assets_dir / "synthetic_v3_subtitle_overlay.mov"

    audio_expr = "0.06*sin(2*PI*220*t)+0.045*sin(2*PI*277.18*t)+0.035*sin(2*PI*329.63*t)"
    run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"aevalsrc={audio_expr}:s=48000:d={duration}",
            "-c:a",
            "pcm_s16le",
            str(bgm_path),
        ]
    )
    if drawtext_available:
        overlay_filter = (
            f"color=c=black@0.0:s={width}x{height}:r={fps}:d={duration},format=rgba,"
            "drawtext=text='First morning, the city starts moving.':"
            "x=(w-text_w)/2:y=h-180:fontsize=46:fontcolor=white:"
            "box=1:boxcolor=black@0.35:boxborderw=18"
        )
        overlay_backend = "transparent_drawtext"
    elif drawbox_available:
        overlay_filter = (
            f"color=c=black@0.0:s={width}x{height}:r={fps}:d={duration},format=rgba,"
            f"drawbox=x={int(width * 0.2)}:y={int(height * 0.82)}:"
            f"w={int(width * 0.6)}:h={int(height * 0.055)}:color=white@0.78:t=fill,"
            f"drawbox=x={int(width * 0.2)}:y={int(height * 0.89)}:"
            f"w={int(width * 0.42)}:h={int(height * 0.02)}:color=white@0.55:t=fill"
        )
        overlay_backend = "transparent_drawbox_fallback"
    else:
        overlay_filter = f"color=c=white@0.12:s={width}x{height}:r={fps}:d={duration},format=rgba"
        overlay_backend = "full_frame_alpha_fallback"
    run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            overlay_filter,
            "-an",
            "-c:v",
            "qtrle",
            "-pix_fmt",
            "argb",
            str(overlay_path),
        ]
    )
    bgm_path.chmod(0o444)
    overlay_path.chmod(0o444)
    return {
        "bgm": str(bgm_path),
        "subtitleOverlay": str(overlay_path),
        "durationSeconds": duration,
        "streamCounts": {
            "bgm": ffprobe_stream_counts(bgm_path),
            "subtitleOverlay": ffprobe_stream_counts(overlay_path),
        },
        "overlayBackend": overlay_backend,
        "note": "Synthetic structural assets only; this is not BGM musicality or final subtitle visibility proof.",
    }


def build_blueprint(
    output_dir: Path,
    videos: list[dict[str, Any]],
    assets: dict[str, Any],
    project_name: str,
    timeline_name: str,
    clip_seconds: float,
    fps: float,
    width: int,
    height: int,
) -> dict[str, Any]:
    clips: list[dict[str, Any]] = []
    cursor = 0.0
    for index, video in enumerate(videos, start=1):
        duration = max(0.2, min(float(video.get("durationSeconds") or clip_seconds), clip_seconds))
        clips.append(
            {
                "id": f"delivery_structure_v1_{index:03d}",
                "role": video.get("role"),
                "place": video.get("simulatedPlace"),
                "sourcePath": video["path"],
                "sourceStartSeconds": 0,
                "sourceEndSeconds": duration,
                "timelineStartSeconds": round(cursor, 3),
                "durationSeconds": duration,
                "trackIndex": 1,
                "mediaType": 1,
                "includeSourceAudio": False,
                "note": "Synthetic landscape V1 clip for Resolve structure write/readback.",
            }
        )
        cursor += duration

    timeline_duration = max(cursor, 0.2)
    clips.append(
        {
            "id": "delivery_structure_v3_subtitle_overlay",
            "role": "subtitle_overlay_video",
            "purpose": "synthetic transparent V3 subtitle overlay for Resolve structure readback",
            "sourcePath": assets["subtitleOverlay"],
            "sourceStartSeconds": 0,
            "sourceEndSeconds": timeline_duration,
            "timelineStartSeconds": 0,
            "durationSeconds": timeline_duration,
            "trackIndex": 3,
            "mediaType": 1,
            "includeSourceAudio": False,
            "note": "Structure proof only; final subtitle visibility still requires rendered-title/subtitle QA on real package output.",
        }
    )

    blueprint = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "blueprintType": "resolve-delivery-structure-smoke",
        "projectName": project_name,
        "timelineName": timeline_name,
        "fps": fps,
        "resolution": {"width": width, "height": height},
        "timelineStartTimecode": "00:00:00:00",
        "tracks": [
            {"type": "video", "index": 1, "name": "V1 synthetic fixture video"},
            {"type": "video", "index": 3, "name": "V3 synthetic subtitle overlay"},
            {"type": "audio", "index": 3, "name": "A3 synthetic BGM structure bed"},
        ],
        "clips": clips,
        "assets": {"bgm": [assets["bgm"]], "subtitles": str(output_dir / "viewer_subtitles.srt")},
        "audioPlan": {
            "mode": "bgm_only_structure_smoke",
            "sourceAudioPolicy": "all V1/V3 clips are video-only; no A1 source-camera audio; no A2 voiceover",
            "bgmCues": [
                {
                    "trackIndex": 3,
                    "sourcePath": assets["bgm"],
                    "timelineStartSeconds": 0,
                    "durationSeconds": timeline_duration,
                    "role": "synthetic_structure_bgm",
                    "qualityCaveat": "structural A3 readback only; not music-quality proof",
                }
            ],
        },
        "subtitleDeliveryPolicy": {
            "mode": "resolve_overlay_video",
            "overlayTrack": 3,
            "overlayClipCount": 1,
            "titleZoneSubtitlePolicy": {
                "policy": "not_applicable_synthetic_no_title_zone",
                "suppressedCueCount": 0,
            },
        },
        "timelineMarkers": [
            {
                "startSeconds": 0,
                "durationSeconds": timeline_duration,
                "color": "Blue",
                "name": "Resolve delivery structure smoke",
                "note": "Synthetic V1/V3/A3 structure proof; does not prove final viewer taste.",
                "role": "resolve_delivery_structure_smoke",
            }
        ],
        "smokeExpectations": {
            "requestedV1VideoItems": len(videos),
            "requestedV3OverlayItems": 1,
            "requestedA3AudioItems": 1,
            "forbiddenOperations": ["render_queue", "render_start", "source_media_modify", "external_download", "tts_generation"],
        },
    }
    write_json(output_dir / "resolve_delivery_structure_blueprint.json", blueprint)
    write_json(output_dir / "resolve_timeline_blueprint.json", blueprint)
    return blueprint


def build_contract(
    *,
    args: argparse.Namespace,
    output_dir: Path,
    project_name: str,
    timeline_name: str,
    selected_videos: list[dict[str, Any]],
    assets: dict[str, Any],
) -> dict[str, Any]:
    return {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "contractType": "resolve-delivery-structure-smoke",
        "applyRequested": bool(args.apply),
        "projectName": project_name,
        "timelineName": timeline_name,
        "tracks": [
            {"type": "video", "index": 1, "name": "V1 synthetic fixture video", "expectedItems": len(selected_videos)},
            {"type": "video", "index": 3, "name": "V3 synthetic subtitle overlay", "expectedItems": 1},
            {"type": "audio", "index": 3, "name": "A3 synthetic BGM structure bed", "expectedItems": 1},
        ],
        "media": {
            "v1": [
                {
                    "path": item["path"],
                    "fileName": item.get("fileName"),
                    "role": item.get("role"),
                    "simulatedPlace": item.get("simulatedPlace"),
                }
                for item in selected_videos
            ],
            "v3": assets["subtitleOverlay"],
            "a3": assets["bgm"],
        },
        "operations": [
            "create a new Resolve project",
            "create one empty timeline",
            "import selected synthetic read-only fixture videos",
            "import one synthetic transparent V3 subtitle overlay",
            "import one synthetic A3 audio bed",
            "append V1/V3/A3 items with source audio disabled for video clips",
            "save the project",
            "read back V1/V3/A3 item counts",
        ]
        if args.apply
        else [
            "generate read-only synthetic fixture",
            "generate synthetic A3/V3 structure assets",
            "write a Resolve blueprint and write contract",
            "summarize the blueprint without changing Resolve",
        ],
        "qualityCaveats": [
            "Synthetic A3 audio is not approved BGM and must not pass final BGM musicality or final mix QA.",
            "Synthetic V3 overlay proves Resolve track placement only; final MP4 subtitle visibility still requires rendered-frame QA.",
            "No real route, location, aerial, reference-style, or viewer-quality claim is made without user footage.",
        ],
        "forbiddenOperations": [
            "modify existing user projects or timelines",
            "queue or start renders",
            "download stock/BGM/fonts",
            "modify source footage",
            "create voiceover/TTS",
            "assume Jianying/CapCut direct API",
        ],
        "outputs": {
            "outputDir": str(output_dir),
            "blueprint": str(output_dir / "resolve_timeline_blueprint.json"),
            "reportJson": str(output_dir / "resolve_delivery_structure_smoke_report.json"),
            "reportMd": str(output_dir / "resolve_delivery_structure_smoke_report.md"),
        },
        "safety": {
            "writesResolve": bool(args.apply),
            "createsNewResolveProjectOnly": bool(args.apply) and not args.allow_current_project_fallback,
            "mayCreateCurrentProjectTimelineFallback": bool(args.apply) and args.allow_current_project_fallback,
            "queuesRender": False,
            "startsRender": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
            "generatesTts": False,
        },
        "approvalGate": {
            "applyRequiresOperatorFlag": "--apply",
            "currentProjectFallbackRequiresOperatorFlag": "--allow-current-project-fallback",
            "currentProjectFallbackAllowed": bool(args.allow_current_project_fallback),
            "fallbackProjectName": args.fallback_project_name,
            "dryRunIsDefault": True,
        },
    }


def track_items(readback: dict[str, Any], track_type: str, index: int) -> list[dict[str, Any]]:
    return [
        item
        for item in (((readback.get("items") or {}).get(track_type) or {}).get(str(index)) or [])
        if isinstance(item, dict)
    ]


def normalize_source_path(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        return str(Path(text).expanduser().resolve(strict=False))
    except OSError:
        return text


def normalized_source_paths(values: list[Any]) -> list[str]:
    return sorted({path for path in (normalize_source_path(value) for value in values) if path})


def source_path_from_item(item: dict[str, Any]) -> str:
    for key in ("sourceFilePath", "sourcePath", "mediaPath", "filePath", "path"):
        path = normalize_source_path(item.get(key))
        if path:
            return path
    return ""


def source_path_proof(expected_paths: list[str], readback_items: list[dict[str, Any]]) -> dict[str, Any]:
    readback_paths = normalized_source_paths([source_path_from_item(item) for item in readback_items])
    readback_set = set(readback_paths)
    missing = sorted(path for path in expected_paths if path not in readback_set)
    return {
        "expectedSourcePaths": expected_paths,
        "readbackSourcePaths": readback_paths,
        "missingSourcePaths": missing,
        "sourcePathsMatch": bool(expected_paths) and not missing,
    }


def blueprint_video_source_paths(blueprint: dict[str, Any], track_index: int) -> list[str]:
    return normalized_source_paths(
        [
            clip.get("sourcePath")
            for clip in blueprint.get("clips", [])
            if int(clip.get("trackIndex") or 0) == track_index and int(clip.get("mediaType") or 0) == 1
        ]
    )


def blueprint_a3_source_paths(blueprint: dict[str, Any]) -> list[str]:
    cues = [
        cue.get("sourcePath")
        for cue in ((blueprint.get("audioPlan") or {}).get("bgmCues") or [])
        if int(cue.get("trackIndex") or 0) == 3
    ]
    if not cues:
        cues = list((blueprint.get("assets") or {}).get("bgm") or [])
    return normalized_source_paths(cues)


def build_identity_proof(summary: dict[str, Any] | None, readback: dict[str, Any] | None, blueprint: dict[str, Any]) -> dict[str, Any]:
    if not summary or not readback:
        return {
            "available": False,
            "accepted": False,
            "reason": "Resolve apply/readback did not run.",
        }
    expected_v1_paths = blueprint_video_source_paths(blueprint, 1)
    expected_v3_paths = blueprint_video_source_paths(blueprint, 3)
    expected_a3_paths = blueprint_a3_source_paths(blueprint)
    readback_v1_items = track_items(readback, "video", 1)
    readback_v3_items = track_items(readback, "video", 3)
    readback_a3_items = track_items(readback, "audio", 3)
    expected_v1 = len(expected_v1_paths)
    expected_v3 = len(expected_v3_paths)
    expected_a3 = len(expected_a3_paths)
    readback_v1 = len(readback_v1_items)
    readback_v3 = len(readback_v3_items)
    readback_a1 = len(track_items(readback, "audio", 1))
    readback_a2 = len(track_items(readback, "audio", 2))
    readback_a3 = len(readback_a3_items)
    project_matches = readback.get("projectName") == summary.get("projectName")
    timeline_matches = readback.get("timelineName") == summary.get("timelineName")
    track_counts_match = readback_v1 >= expected_v1 and readback_v3 >= expected_v3 and readback_a3 >= expected_a3
    source_path_proofs = {
        "v1": source_path_proof(expected_v1_paths, readback_v1_items),
        "v3": source_path_proof(expected_v3_paths, readback_v3_items),
        "a3": source_path_proof(expected_a3_paths, readback_a3_items),
    }
    source_paths_match = all(proof["sourcePathsMatch"] for proof in source_path_proofs.values())
    forbidden_audio_absent = readback_a1 == 0 and readback_a2 == 0
    no_render_jobs = not bool(summary.get("renderJobsQueued"))
    return {
        "available": True,
        "accepted": bool(
            project_matches
            and timeline_matches
            and track_counts_match
            and source_paths_match
            and forbidden_audio_absent
            and no_render_jobs
        ),
        "expectedProjectName": summary.get("projectName"),
        "readbackProjectName": readback.get("projectName"),
        "projectMatches": project_matches,
        "expectedTimelineName": summary.get("timelineName"),
        "readbackTimelineName": readback.get("timelineName"),
        "timelineMatches": timeline_matches,
        "expectedV1ItemCount": expected_v1,
        "readbackV1ItemCount": readback_v1,
        "expectedV3ItemCount": expected_v3,
        "readbackV3ItemCount": readback_v3,
        "expectedA3ItemCount": expected_a3,
        "readbackA3ItemCount": readback_a3,
        "readbackA1ItemCount": readback_a1,
        "readbackA2ItemCount": readback_a2,
        "trackCountsMatch": track_counts_match,
        "sourcePathsMatch": source_paths_match,
        "sourcePathProof": source_path_proofs,
        "forbiddenAudioAbsent": forbidden_audio_absent,
        "renderJobsQueued": bool(summary.get("renderJobsQueued")),
        "noRenderJobsQueued": no_render_jobs,
        "createdNewProject": summary.get("createdNewProject"),
        "projectCreationFallbackUsed": summary.get("projectCreationFallbackUsed"),
        "readbackCreatedAt": readback.get("createdAt"),
    }


def verify_apply(summary: dict[str, Any], readback: dict[str, Any], blueprint: dict[str, Any]) -> tuple[list[str], list[str]]:
    blockers: list[str] = []
    warnings: list[str] = []
    expected_v1_paths = blueprint_video_source_paths(blueprint, 1)
    expected_v3_paths = blueprint_video_source_paths(blueprint, 3)
    expected_a3_paths = blueprint_a3_source_paths(blueprint)
    expected_v1 = len(expected_v1_paths)
    expected_v3 = len(expected_v3_paths)
    expected_a3 = len(expected_a3_paths)

    if summary.get("renderJobsQueued"):
        blockers.append("Resolve structure smoke unexpectedly queued render jobs.")
    if readback.get("projectName") != summary.get("projectName"):
        blockers.append("Resolve readback project name does not match apply summary.")
    if readback.get("timelineName") != summary.get("timelineName"):
        blockers.append("Resolve readback timeline name does not match apply summary.")
    if len(track_items(readback, "video", 1)) < expected_v1:
        blockers.append("Resolve readback found fewer V1 video items than expected.")
    if len(track_items(readback, "video", 3)) < expected_v3:
        blockers.append("Resolve readback found fewer V3 subtitle overlay items than expected.")
    if len(track_items(readback, "audio", 3)) < expected_a3:
        blockers.append("Resolve readback found fewer A3 audio items than expected.")
    if track_items(readback, "audio", 1):
        blockers.append("Resolve readback found A1 items, but structure smoke requires no source-camera audio.")
    if track_items(readback, "audio", 2):
        blockers.append("Resolve readback found A2 items, but structure smoke requires no voiceover.")
    source_path_proofs = {
        "V1": source_path_proof(expected_v1_paths, track_items(readback, "video", 1)),
        "V3": source_path_proof(expected_v3_paths, track_items(readback, "video", 3)),
        "A3": source_path_proof(expected_a3_paths, track_items(readback, "audio", 3)),
    }
    for track_name, proof in source_path_proofs.items():
        if not proof["sourcePathsMatch"]:
            blockers.append(f"Resolve readback {track_name} source paths do not match the current synthetic blueprint.")

    expected_names = {Path(clip["sourcePath"]).name for clip in blueprint.get("clips", [])}
    expected_names.update(Path(path).name for path in (blueprint.get("assets") or {}).get("bgm", []))
    seen_names = {
        str(item.get("sourceFileName") or item.get("name") or "")
        for kind in ("video", "audio")
        for idx in (1, 3)
        for item in track_items(readback, kind, idx)
    }
    missing_names = sorted(name for name in expected_names if name not in seen_names)
    if missing_names:
        warnings.append("Resolve readback did not expose expected source file names: " + ", ".join(missing_names))
    return blockers, warnings


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Resolve Delivery Structure Smoke Test",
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
    lines.extend(
        [
            "",
            "## Quality Caveats",
            "",
        ]
    )
    lines.extend(f"- {item}" for item in report["writeContract"]["qualityCaveats"])
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    lines.extend(
        [
            "",
            "## Outputs",
            "",
            f"- Fixture: `{report['outputs']['fixtureDir']}`",
            f"- Blueprint: `{report['outputs']['blueprint']}`",
            f"- Write contract: `{report['outputs']['writeContract']}`",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    fixture_dir = output_dir / "benchmark_fixture"
    manifest = create_skill_benchmark_fixture.build_fixture(fixture_dir, args.duration_seconds, overwrite=True)
    selected_videos = select_smoke_videos(manifest, args.clip_count)
    timeline_duration = max(0.2, min(float(args.clip_seconds) * max(len(selected_videos), 1), float(args.duration_seconds) * max(len(selected_videos), 1)))
    assets = create_structure_assets(output_dir, timeline_duration, args.fps, args.width, args.height)
    (output_dir / "viewer_subtitles.srt").write_text(
        "1\n00:00:00,000 --> 00:00:01,600\nFirst morning, the city starts moving.\n",
        encoding="utf-8",
    )

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    project_name = args.project_name or f"Travel Video Studio Delivery Structure Smoke {timestamp}"
    timeline_name = args.timeline_name or "No Material V1 V3 A3 Readback"
    blueprint = build_blueprint(
        output_dir,
        selected_videos,
        assets,
        project_name,
        timeline_name,
        args.clip_seconds,
        args.fps,
        args.width,
        args.height,
    )
    contract = build_contract(
        args=args,
        output_dir=output_dir,
        project_name=project_name,
        timeline_name=timeline_name,
        selected_videos=selected_videos,
        assets=assets,
    )
    write_json(output_dir / "resolve_delivery_structure_contract.json", contract)

    resolve_status = check_resolve_api.build_status()
    writeability_report = audit_resolve_writeability_state.build_report() if args.apply else None
    blockers: list[str] = []
    warnings: list[str] = []
    if len(selected_videos) < min(args.clip_count, 1):
        blockers.append("No landscape synthetic fixture videos are available for Resolve structure smoke.")
    if assets["streamCounts"]["subtitleOverlay"].get("audio") != 0:
        blockers.append("Synthetic V3 subtitle overlay unexpectedly contains audio.")
    if assets["streamCounts"]["bgm"].get("audio", 0) < 1:
        blockers.append("Synthetic A3 structure bed has no audio stream.")
    if not resolve_status.get("reachable"):
        message = "DaVinci Resolve API is not reachable now."
        if args.apply:
            blockers.append(message)
        else:
            warnings.append(message)
    if args.apply and writeability_report and writeability_report.get("status") == "blocked":
        blockers.extend(f"Resolve writeability: {item}" for item in writeability_report.get("blockers", []))
        warnings.extend(writeability_report.get("warnings", []))

    apply_summary: dict[str, Any] | None = None
    readback: dict[str, Any] | None = None
    readback_identity_proof: dict[str, Any] | None = None
    dry_run_summary: dict[str, Any] | None = None
    if not blockers and args.apply:
        try:
            apply_summary = build_resolve_timeline.build_timeline(
                blueprint,
                render_jobs=False,
                allow_current_project_fallback=args.allow_current_project_fallback,
                fallback_project_name=args.fallback_project_name,
            )
            if apply_summary.get("projectCreationFallbackUsed"):
                warnings.append("Resolve CreateProject failed; structure smoke used the approved fallback project/current timeline path.")
            if not apply_summary.get("projectName") or not apply_summary.get("timelineName"):
                blockers.append("Resolve structure apply summary did not return projectName/timelineName; refusing to audit current timeline.")
                readback_identity_proof = build_identity_proof(apply_summary, readback, blueprint)
            else:
                readback = audit_resolve_timeline.audit(apply_summary["projectName"], apply_summary["timelineName"])
                readback_identity_proof = build_identity_proof(apply_summary, readback, blueprint)
                apply_blockers, apply_warnings = verify_apply(apply_summary, readback, blueprint)
                blockers.extend(apply_blockers)
                warnings.extend(apply_warnings)
                if not readback_identity_proof.get("accepted"):
                    blockers.append("Resolve delivery-structure readback identity proof did not match the current apply.")
        except Exception as exc:  # noqa: BLE001
            blockers.append(f"Resolve structure apply/readback failed: {exc}")
            apply_summary = {"error": str(exc)}
            readback_identity_proof = build_identity_proof(apply_summary, readback, blueprint)
    elif not args.apply:
        dry_run_summary = build_resolve_timeline.summarize_blueprint(blueprint)
        if dry_run_summary.get("missingSourceFiles") or dry_run_summary.get("pendingAudioAssets"):
            blockers.append("Resolve structure blueprint has missing synthetic video or audio assets.")

    if blockers:
        status = "blocked"
    elif args.apply and warnings:
        status = "passed_with_warnings"
    elif args.apply:
        status = "passed"
    elif warnings:
        status = "ready_for_apply_with_warnings"
    else:
        status = "ready_for_apply"

    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "applyRequested": bool(args.apply),
            "fixtureVideos": len(manifest.get("videos") or []),
            "selectedV1Videos": len(selected_videos),
            "syntheticV3Overlay": Path(assets["subtitleOverlay"]).name,
            "syntheticA3Bed": Path(assets["bgm"]).name,
            "resolveReachable": bool(resolve_status.get("reachable")),
            "projectName": (apply_summary or {}).get("projectName") or project_name,
            "timelineName": (apply_summary or {}).get("timelineName") or timeline_name,
            "requestedV1ItemCount": sum(1 for clip in blueprint.get("clips", []) if int(clip.get("trackIndex") or 0) == 1),
            "requestedV3ItemCount": sum(1 for clip in blueprint.get("clips", []) if int(clip.get("trackIndex") or 0) == 3),
            "requestedA3ItemCount": len((blueprint.get("assets") or {}).get("bgm") or []),
            "readbackV1ItemCount": len(track_items(readback or {}, "video", 1)) if readback else None,
            "readbackV3ItemCount": len(track_items(readback or {}, "video", 3)) if readback else None,
            "readbackA1ItemCount": len(track_items(readback or {}, "audio", 1)) if readback else None,
            "readbackA2ItemCount": len(track_items(readback or {}, "audio", 2)) if readback else None,
            "readbackA3ItemCount": len(track_items(readback or {}, "audio", 3)) if readback else None,
            "readbackIdentityAccepted": (readback_identity_proof or {}).get("accepted"),
            "readbackSourcePathsMatch": (readback_identity_proof or {}).get("sourcePathsMatch"),
            "createdNewProject": (apply_summary or {}).get("createdNewProject"),
            "projectCreationFallbackUsed": (apply_summary or {}).get("projectCreationFallbackUsed"),
            "blockers": len(blockers),
            "warnings": len(warnings),
        },
        "blockers": blockers,
        "warnings": warnings,
        "resolveStatus": {
            "reachable": resolve_status.get("reachable"),
            "productName": resolve_status.get("productName"),
            "version": resolve_status.get("version"),
            "currentProject": resolve_status.get("currentProject"),
            "currentTimeline": resolve_status.get("currentTimeline"),
            "error": resolve_status.get("error"),
        },
        "resolveWriteabilityState": {
            "status": (writeability_report or {}).get("status"),
            "summary": (writeability_report or {}).get("summary"),
            "warnings": (writeability_report or {}).get("warnings", []),
            "blockers": (writeability_report or {}).get("blockers", []),
        }
        if writeability_report
        else None,
        "writeContract": contract,
        "fixtureManifest": manifest,
        "structureAssets": assets,
        "blueprintSummary": dry_run_summary,
        "applySummary": apply_summary,
        "resolveReadback": readback,
        "readbackIdentityProof": readback_identity_proof,
        "outputs": {
            "outputDir": str(output_dir),
            "fixtureDir": str(fixture_dir),
            "blueprint": str(output_dir / "resolve_timeline_blueprint.json"),
            "writeContract": str(output_dir / "resolve_delivery_structure_contract.json"),
            "reportJson": str(output_dir / "resolve_delivery_structure_smoke_report.json"),
            "reportMd": str(output_dir / "resolve_delivery_structure_smoke_report.md"),
        },
        "safety": contract["safety"],
    }
    write_json(output_dir / "resolve_delivery_structure_smoke_report.json", report)
    write_markdown(output_dir / "resolve_delivery_structure_smoke_report.md", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a no-material Resolve V1/V3/A3 delivery-structure smoke test.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--apply", action="store_true", help="Create a new Resolve project/timeline and read it back.")
    parser.add_argument(
        "--allow-current-project-fallback",
        action="store_true",
        help="If Resolve refuses CreateProject, add a new smoke timeline to the current project instead.",
    )
    parser.add_argument(
        "--fallback-project-name",
        help="When current-project fallback is allowed, load this existing project before creating the smoke timeline.",
    )
    parser.add_argument("--project-name")
    parser.add_argument("--timeline-name")
    parser.add_argument("--duration-seconds", type=float, default=0.8)
    parser.add_argument("--clip-seconds", type=float, default=0.45)
    parser.add_argument("--clip-count", type=int, default=3)
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"], "warnings": report["warnings"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Create a small synthetic travel-footage fixture for Skill self-tests."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any


VIDEO_SPECS = [
    {
        "name": "day01_001_landscape_arrival_station.mp4",
        "folder": "day01_arrival",
        "size": "1920x1080",
        "place": "Arrival Station",
        "role": "arrival_route_context",
        "date": "2026-01-01",
        "hasAudio": True,
        "risk": "normal",
    },
    {
        "name": "day01_002_portrait_street_food.mp4",
        "folder": "day01_arrival",
        "size": "1080x1920",
        "place": "Street Food",
        "role": "portrait_repair_probe",
        "date": "2026-01-01",
        "hasAudio": True,
        "risk": "portrait_requires_reframe_or_designed_insert",
    },
    {
        "name": "day01_003_landscape_train_bridge.mp4",
        "folder": "day01_arrival",
        "size": "1920x1080",
        "place": "Train Bridge",
        "role": "day_place_transition_bridge",
        "date": "2026-01-01",
        "hasAudio": False,
        "risk": "bgm_only_bridge_probe",
    },
    {
        "name": "day02_001_landscape_skyline_establishing.mp4",
        "folder": "day02_city",
        "size": "1920x1080",
        "place": "City Skyline",
        "role": "opening_or_chapter_establishing",
        "date": "2026-01-02",
        "hasAudio": False,
        "risk": "title_background_candidate",
    },
    {
        "name": "day02_002_square_market_detail.mp4",
        "folder": "day02_city",
        "size": "1080x1080",
        "place": "Market Detail",
        "role": "square_orientation_probe",
        "date": "2026-01-02",
        "hasAudio": True,
        "risk": "square_requires_reframe_or_reject",
    },
    {
        "name": "day02_003_black_slate_bad_title.mp4",
        "folder": "day02_city",
        "size": "1920x1080",
        "place": "Bad Title Slate",
        "role": "black_slate_rejection_probe",
        "date": "2026-01-02",
        "hasAudio": False,
        "risk": "must_not_be_used_as_opening_or_chapter_title",
        "black": True,
    },
    {
        "name": "day03_001_landscape_harbor_ending.mp4",
        "folder": "day03_departure",
        "size": "1920x1080",
        "place": "Harbor Ending",
        "role": "ending_aftertaste",
        "date": "2026-01-03",
        "hasAudio": False,
        "risk": "ending_scenic_candidate",
    },
]


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def ffmpeg_exists() -> str:
    path = shutil.which("ffmpeg")
    if not path:
        raise SystemExit("ffmpeg is required to create the benchmark fixture.")
    return path


def ffmpeg_has_filter(ffmpeg: str, filter_name: str) -> bool:
    result = subprocess.run([ffmpeg, "-hide_banner", "-filters"], check=False, capture_output=True, text=True)
    return f" {filter_name} " in result.stdout


def ffprobe_duration(path: Path) -> float | None:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    result = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
        check=False,
        capture_output=True,
        text=True,
    )
    try:
        return round(float(result.stdout.strip()), 3)
    except ValueError:
        return None


def create_video(ffmpeg: str, output: Path, spec: dict[str, Any], duration: float, overwrite: bool, *, drawtext_available: bool) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        if not overwrite:
            return
        output.chmod(0o644)
        output.unlink()
    source = f"color=c=black:s={spec['size']}:r=30" if spec.get("black") else f"testsrc2=s={spec['size']}:r=30"
    label = f"{spec['place']} | {spec['role']}"
    video_filter = "format=yuv420p"
    if drawtext_available:
        video_filter = (
            "format=yuv420p,"
            f"drawtext=text='{label}':x=48:y=48:fontsize=42:fontcolor=white:"
            "box=1:boxcolor=black@0.45:boxborderw=12"
        )
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y" if overwrite else "-n", "-f", "lavfi", "-i", source]
    if spec["hasAudio"]:
        cmd.extend(["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000"])
    cmd.extend(["-t", str(duration), "-vf", video_filter, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart"])
    if spec["hasAudio"]:
        cmd.extend(["-c:a", "aac", "-shortest"])
    else:
        cmd.extend(["-an"])
    cmd.extend(["-metadata", f"title={label}"])
    cmd.append(str(output))
    run(cmd)
    output.chmod(0o444)


def write_text_files(root: Path) -> None:
    (root / "viewer_subtitles.srt").write_text(
        "1\n00:00:00,000 --> 00:00:02,200\nFirst morning, the trip opens at the station.\n\n"
        "2\n00:00:02,200 --> 00:00:04,600\nThe city starts with movement, food, and small details.\n\n"
        "3\n00:00:04,600 --> 00:00:07,000\nBy the harbor, the route finally slows down.\n",
        encoding="utf-8",
    )
    (root / "bad_user_report_subtitles.srt").write_text(
        "1\n00:00:00,000 --> 00:00:02,000\n本次剪辑已经修复竖屏和BGM-only问题。\n\n"
        "2\n00:00:02,200 --> 00:00:04,200\n车内向外的风景镜头关闭原声，让低音节奏接管公路。\n",
        encoding="utf-8",
    )
    (root / "text_only_narration_export.txt").write_text(
        "First morning, the trip opens at the station.\n"
        "The city starts with movement, food, and small details.\n"
        "By the harbor, the route finally slows down.\n",
        encoding="utf-8",
    )


def build_fixture(output_dir: Path, duration: float, overwrite: bool) -> dict[str, Any]:
    output_dir = output_dir.expanduser().resolve()
    if output_dir.exists() and overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    media_root = output_dir / "source_media_read_only"
    ffmpeg = ffmpeg_exists()
    drawtext_available = ffmpeg_has_filter(ffmpeg, "drawtext")

    videos = []
    for index, spec in enumerate(VIDEO_SPECS, start=1):
        path = media_root / spec["folder"] / spec["name"]
        create_video(ffmpeg, path, spec, duration, overwrite=overwrite, drawtext_available=drawtext_available)
        width, height = [int(part) for part in spec["size"].split("x")]
        videos.append(
            {
                "id": f"fixture_clip_{index:03d}",
                "path": str(path),
                "relativePath": str(path.relative_to(output_dir)),
                "fileName": spec["name"],
                "date": spec["date"],
                "simulatedPlace": spec["place"],
                "role": spec["role"],
                "width": width,
                "height": height,
                "durationSeconds": ffprobe_duration(path) or duration,
                "hasAudio": spec["hasAudio"],
                "orientation": "portrait" if height > width else ("square" if height == width else "landscape"),
                "risk": spec["risk"],
            }
        )

    write_text_files(output_dir)
    manifest = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "fixtureType": "travel-video-studio-synthetic-benchmark",
        "purpose": "Exercise travel-video Skill gates without user-provided footage.",
        "sourceMediaPolicy": {
            "readOnly": True,
            "modifiesSourceFootage": False,
        },
        "ffmpegCapabilities": {
            "drawtextAvailable": drawtext_available,
        },
        "expectedProbes": {
            "portraitClipCount": sum(1 for item in videos if item["orientation"] == "portrait"),
            "squareClipCount": sum(1 for item in videos if item["orientation"] == "square"),
            "blackSlateProbeCount": sum(1 for item in videos if "black_slate" in item["role"]),
            "sourceAudioProbeCount": sum(1 for item in videos if item["hasAudio"]),
            "viewerSubtitleFile": "viewer_subtitles.srt",
            "badCaptionProbeFile": "bad_user_report_subtitles.srt",
        },
        "videos": videos,
        "recommendedNextCommands": [
            "python3 <skill-dir>/scripts/run_editor_delivery_matrix.py --output-dir /tmp/travel-video-studio-editor-matrix --overwrite --json",
            "python3 <skill-dir>/scripts/audit_editor_integration_contract.py --json",
            "python3 <skill-dir>/scripts/audit_jianying_capcut_state.py --json",
            "python3 <skill-dir>/scripts/prepare_jianying_handoff_package.py --source-dir <fixture>/source_media_read_only --subtitle-file <fixture>/viewer_subtitles.srt --text-file <fixture>/text_only_narration_export.txt --output-dir <fixture>/jianying_handoff --json",
            "python3 <skill-dir>/scripts/audit_jianying_handoff_contract.py --handoff-dir <fixture>/jianying_handoff --json",
            "python3 <skill-dir>/scripts/audit_jianying_tts_export_readiness.py --handoff-dir <fixture>/jianying_handoff --json",
            "python3 <skill-dir>/scripts/run_resolve_live_write_smoke.py --output-dir /tmp/travel-video-studio-resolve-live-smoke --overwrite --json",
            "python3 <skill-dir>/scripts/run_resolve_delivery_structure_smoke.py --output-dir /tmp/travel-video-studio-resolve-structure-smoke --overwrite --json",
        ],
    }
    (output_dir / "benchmark_fixture_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output_dir / "media_index.json").write_text(json.dumps({"videos": videos}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output_dir / "README.md").write_text(
        "# Travel Video Studio Benchmark Fixture\n\n"
        "Synthetic videos for testing orientation repair, BGM-only policy, clean title logic, viewer-facing subtitles, and editor handoff without real user footage.\n"
        "Source media is set read-only; do not modify it during Skill tests.\n",
        encoding="utf-8",
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a synthetic travel-video benchmark fixture.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--duration-seconds", type=float, default=2.5)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    manifest = build_fixture(Path(args.output_dir), args.duration_seconds, args.overwrite)
    payload = manifest if args.json else {"status": "created", "outputDir": str(Path(args.output_dir).expanduser().resolve()), "videoCount": len(manifest["videos"])}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

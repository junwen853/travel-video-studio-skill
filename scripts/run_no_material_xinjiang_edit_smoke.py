#!/usr/bin/env python3
"""Exercise Xinjiang-style mixed-camera, speech, reframe, and music behavior."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import build_delivery_package
import prepare_dashboard_reframe_plan
import prepare_footage_select_plan
import prepare_multicamera_intake_plan
import prepare_music_library_plan
import prepare_sync_sound_plan


def run(command: list[str]) -> None:
    proc = subprocess.run(command, check=False, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"command failed ({proc.returncode}): {' '.join(command)}\n{proc.stderr}")


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def mean_volume_db(path: Path, start: float, duration: float) -> float | None:
    proc = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-ss",
            str(start),
            "-t",
            str(duration),
            "-i",
            str(path),
            "-af",
            "volumedetect",
            "-f",
            "null",
            "-",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    match = re.search(r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", proc.stderr)
    return float(match.group(1)) if match else None


def generate_video(path: Path, dashboard: bool = False, audio: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    video_filter = "drawbox=x=0:y=270:w=640:h=90:color=black:t=fill" if dashboard else "null"
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=640x360:rate=30:duration=12",
    ]
    if audio:
        command.extend(["-f", "lavfi", "-i", "sine=frequency=230:sample_rate=48000:duration=12"])
    command.extend(["-vf", video_filter, "-c:v", "libx264", "-pix_fmt", "yuv420p"])
    if audio:
        command.extend(["-c:a", "aac", "-b:a", "128k", "-shortest"])
    else:
        command.append("-an")
    command.append(str(path))
    run(command)


def generate_music(path: Path, frequency: int, volume: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency={frequency}:sample_rate=48000:duration=32",
            "-af",
            f"volume={volume}",
            "-c:a",
            "pcm_s16le",
            str(path),
        ]
    )


def sync_args(project_dir: Path, transcript_dir: Path) -> SimpleNamespace:
    return SimpleNamespace(
        project_dir=str(project_dir),
        media_index=None,
        multicamera_plan=None,
        transcript_dir=str(transcript_dir),
        output_dir=None,
        scan_all_video=False,
        absolute_activity_db=-44.0,
        noise_margin_db=9.0,
        min_zcr=0.012,
        max_zcr=0.38,
        min_difference=0.002,
        merge_gap_seconds=0.42,
        min_segment_seconds=0.75,
        max_segment_seconds=28.0,
        max_speech_ratio=0.72,
        pad_seconds=0.35,
    )


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    project_dir = output_dir / "synthetic_project"
    media_dir = output_dir / "read_only_source_fixture"
    music_dir = output_dir / "local_music_fixture"
    transcript_dir = output_dir / "transcripts"

    drone = media_dir / "DJI_20260707120000_0001_D.MP4"
    action = media_dir / "DJI_20260707120500_0002_D.MP4"
    phone = media_dir / "20260707120503_phone_dual.MOV"
    hard_music = music_dir / "REVENGE_PHONK_DJ.wav"
    calm_music = music_dir / "Xinjiang_Afterglow.wav"
    generate_video(drone)
    generate_video(action, dashboard=True, audio=True)
    generate_video(phone, audio=True)
    generate_music(hard_music, 95, 0.88)
    generate_music(calm_music, 440, 0.08)
    source_hashes_before = {str(path): sha256(path) for path in (drone, action, phone)}

    rows = [
        {
            "fileId": "drone-1",
            "path": str(drone),
            "name": drone.name,
            "kind": "video",
            "duration": 12.0,
            "width": 640,
            "height": 360,
            "fps": "30/1",
            "deviceMetadata": {"Encoder": "DJI Mini5Pro", "Category": "model_name:FC9313;", "VideoStreamCount": 1},
        },
        {
            "fileId": "action-1",
            "path": str(action),
            "name": action.name,
            "kind": "video",
            "duration": 12.0,
            "width": 640,
            "height": 360,
            "fps": "30/1",
            "deviceMetadata": {"Encoder": "DJI OsmoAction4", "Category": "model_name:AC003;", "VideoStreamCount": 1},
        },
        {
            "fileId": "phone-dual",
            "path": str(phone),
            "name": phone.name,
            "kind": "video",
            "duration": 12.0,
            "width": 640,
            "height": 360,
            "fps": "30/1",
            "deviceMetadata": {"Model": "iPhone 18 Pro", "Make": "Apple", "VideoStreamCount": 2},
        },
    ]
    write_json(project_dir / "media_index.json", {"files": rows})
    write_json(project_dir / "project.json", {"title": "Synthetic Xinjiang Road Film V196", "mediaRoots": [str(media_dir)]})
    write_json(
        project_dir / "confirmed_route_timeline.json",
        {
            "chapters": [
                {
                    "chapter": "乌鲁木齐",
                    "place": "新疆国际大巴扎",
                    "videos": ["action-1", "phone-dual", "drone-1"],
                    "needsHumanReview": False,
                }
            ]
        },
    )
    multicamera = prepare_multicamera_intake_plan.build_plan_from_rows(rows, tolerance_seconds=6.0)
    write_json(project_dir / "multicamera_intake_plan" / "multicamera_intake_plan.json", multicamera)
    write_json(
        transcript_dir / f"{action.stem}.json",
        {
            "segments": [
                {
                    "start": 2.0,
                    "end": 6.2,
                    "text": "大家好，我们现在在新疆国际大巴扎。",
                    "avg_logprob": -0.25,
                    "no_speech_prob": 0.04,
                }
            ]
        },
    )

    dashboard_args = SimpleNamespace(
        project_dir=str(project_dir),
        media_index=None,
        multicamera_plan=None,
        output_dir=None,
        sample_count=9,
        min_score=0.62,
        min_persistence=0.66,
        scan_all_video=False,
    )
    dashboard_plan = prepare_dashboard_reframe_plan.build_report(dashboard_args)
    write_json(project_dir / "dashboard_reframe_plan" / "dashboard_reframe_plan.json", dashboard_plan)
    sync_plan = prepare_sync_sound_plan.build_report(sync_args(project_dir, transcript_dir))
    write_json(project_dir / "sync_sound_plan" / "sync_sound_plan.json", sync_plan)
    footage_plan = prepare_footage_select_plan.build_plan(project_dir, None, project_dir / "footage_select_plan")
    write_json(project_dir / "footage_select_plan" / "footage_select_plan.json", footage_plan)

    package_dir = output_dir / "delivery_package"
    build_delivery_package.build_package(
        SimpleNamespace(
            project_dir=str(project_dir),
            project_name=None,
            output_dir=str(package_dir),
            target_duration_minutes=1.0,
            fps=30.0,
            strict=False,
            dry_run=False,
        )
    )
    blueprint_path = package_dir / "resolve_timeline_blueprint.json"
    blueprint = json.loads(blueprint_path.read_text(encoding="utf-8"))
    enrichment = json.loads((package_dir / "resolve_timeline_enrichment.json").read_text(encoding="utf-8"))
    music_args = SimpleNamespace(
        project_dir=str(project_dir),
        music_dir=[str(music_dir)],
        blueprint=str(blueprint_path),
        output_dir=str(package_dir / "music_library_plan"),
        target_duration_seconds=60.0,
        max_analysis_seconds=32.0,
        recursive=False,
    )
    music_plan = prepare_music_library_plan.build_report(music_args)
    bgm_output = package_dir / "audio" / "bgm_master.m4a"
    run(
        [
            sys.executable,
            str(Path(__file__).with_name("build_bgm_bed.py")),
            "--placement-plan",
            str(package_dir / "music_library_plan" / "music_library_plan.json"),
            "--ducking-plan",
            str(blueprint_path),
            "--update-blueprint",
            str(blueprint_path),
            "--output",
            str(bgm_output),
            "--duration",
            "60",
        ]
    )
    blueprint = json.loads(blueprint_path.read_text(encoding="utf-8"))
    clips = [row for row in blueprint.get("clips") or [] if isinstance(row, dict)]
    action_main = [row for row in clips if row.get("sourcePath") == str(action) and row.get("role") == "main_footage"]
    non_story = [row for row in clips if row.get("role") in {"opening_visual_bed", "transition_bridge_footage", "ending_visual_bed"}]
    dashboard_rows = [row for row in dashboard_plan.get("clipRows") or [] if row.get("sourcePath") == str(action)]
    opening_music = [row for row in music_plan.get("placements") or [] if row.get("musicRole") == "opening_hook"]
    ending_music = [row for row in music_plan.get("placements") or [] if row.get("musicRole") == "ending_aftertaste"]
    source_hashes_after = {str(path): sha256(path) for path in (drone, action, phone)}
    subtitle_text = (package_dir / "subtitles.srt").read_text(encoding="utf-8")
    ducking_windows = [
        row
        for row in (blueprint.get("audioPlan") or {}).get("bgmDuckingWindows") or []
        if isinstance(row, dict)
        and float(row.get("timelineEndSeconds") or 0.0) > float(row.get("timelineStartSeconds") or 0.0)
    ]
    measured_window = ducking_windows[0] if ducking_windows else {}
    duck_start = float(measured_window.get("timelineStartSeconds") or 0.0)
    duck_end = float(measured_window.get("timelineEndSeconds") or duck_start)
    measurement_duration = min(2.0, max(0.5, duck_end - duck_start - 1.0))
    outside_start = max(0.0, duck_start - measurement_duration - 1.0)
    inside_start = min(duck_end - measurement_duration, duck_start + 1.0)
    bgm_outside_db = mean_volume_db(bgm_output, outside_start, measurement_duration) if ducking_windows else None
    bgm_inside_db = mean_volume_db(bgm_output, inside_start, measurement_duration) if ducking_windows else None
    measured_duck_db = (
        bgm_inside_db - bgm_outside_db
        if bgm_inside_db is not None and bgm_outside_db is not None
        else None
    )
    expectations = {
        "dashboardObstructionDetected": bool(dashboard_rows and dashboard_rows[0].get("dashboardObstructionDetected")),
        "dashboardFractionInExpectedRange": bool(
            dashboard_rows and 0.20 <= float(dashboard_rows[0].get("cropBottomFraction") or 0.0) <= 0.31
        ),
        "resolveTransformCarriedToBlueprint": bool(action_main and action_main[0].get("resolveTransform")),
        "dashboardTiltUsesTimelineHeight": bool(
            action_main
            and -380.0 <= float((action_main[0].get("resolveTransform") or {}).get("Tilt") or 0.0) <= -340.0
            and int(action_main[0].get("resolveTransformReferenceHeight") or 0) == 2160
        ),
        "authenticActionSpeechRetained": bool(action_main and action_main[0].get("includeSourceAudio")),
        "speechCreatesBgmDuckingWindow": bool(action_main and action_main[0].get("bgmDuckingWindows")),
        "audienceCaptionCarried": any(
            cue.get("text") == "大家好，我们现在在新疆国际大巴扎。"
            for cue in blueprint.get("authenticSpeechCaptionCues") or []
        )
        and "大家好，我们现在在新疆国际大巴扎。" in subtitle_text,
        "nonStorySourceVoiceMuted": bool(non_story) and all(row.get("includeSourceAudio") is False for row in non_story),
        "openingUsesHardTrack": bool(opening_music and "PHONK" in Path(opening_music[0]["path"]).name.upper()),
        "endingUsesCalmerTrack": bool(ending_music and "Afterglow" in Path(ending_music[-1]["path"]).name),
        "realA3BgmBedBuilt": bgm_output.exists() and bgm_output.stat().st_size > 10000,
        "bgmDuckingMeasured": measured_duck_db is not None and -12.0 <= measured_duck_db <= -5.0,
        "blueprintPointsToA3Bed": str(bgm_output.resolve()) in (blueprint.get("assets") or {}).get("bgm", []),
        "generatedToneForbidden": (blueprint.get("audioPlan") or {}).get("generatedToneForbidden") is True,
        "generatedVoiceoverDisabledEndToEnd": (
            (blueprint.get("audioPlan") or {}).get("generatedVoiceoverAllowed") is False
            and ((blueprint.get("audioPlan") or {}).get("voiceover") or {}).get("status") == "disabled"
            and (enrichment.get("summary") or {}).get("voiceoverExists") is False
            and ((enrichment.get("audioPlan") or {}).get("voiceover") or {}).get("status") == "disabled"
        ),
        "sourceFilesRemainByteIdentical": source_hashes_before == source_hashes_after,
    }
    blockers = [key for key, passed in expectations.items() if not passed]
    report = {
        "status": "passed" if not blockers else "blocked",
        "summary": expectations,
        "blockers": blockers,
        "evidence": {
            "dashboardPlan": dashboard_plan,
            "syncSoundPlan": sync_plan,
            "musicPlan": music_plan,
            "actionMainClips": action_main,
            "bgmOutput": str(bgm_output),
            "bgmOutsideSpeechMeanDb": bgm_outside_db,
            "bgmInsideSpeechMeanDb": bgm_inside_db,
            "bgmMeasuredDuckDb": measured_duck_db,
            "bgmMeasuredWindow": {
                "outsideStartSeconds": round(outside_start, 3),
                "insideStartSeconds": round(inside_start, 3),
                "durationSeconds": round(measurement_duration, 3),
                "duckingWindow": measured_window,
            },
            "resolveBlueprint": str(blueprint_path),
            "resolveEnrichment": str(package_dir / "resolve_timeline_enrichment.json"),
        },
        "safety": {
            "usesUserFootage": False,
            "modifiesUserSource": False,
            "writesResolve": False,
            "downloadsMusic": False,
            "externalCloudCalls": False,
        },
    }
    write_json(output_dir / "no_material_xinjiang_edit_smoke_report.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Xinjiang mixed-camera no-material edit smoke.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

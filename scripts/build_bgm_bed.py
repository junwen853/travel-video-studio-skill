#!/usr/bin/env python3
"""Build a traceable BGM-only audio bed from approved local music tracks."""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def ffprobe_json(path: Path) -> dict[str, Any]:
    proc = run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,bit_rate",
            "-show_streams",
            "-of",
            "json",
            str(path),
        ]
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", "replace").strip())
    return json.loads(proc.stdout.decode("utf-8"))


def audio_duration(path: Path) -> float:
    probe = ffprobe_json(path)
    return float(probe.get("format", {}).get("duration", 0.0))


def load_track_manifest(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    tracks = data.get("tracks", data if isinstance(data, list) else [])
    if not isinstance(tracks, list) or not tracks:
        raise ValueError("Track manifest must contain a non-empty tracks list.")
    normalized: list[dict[str, Any]] = []
    for idx, track in enumerate(tracks):
        if not isinstance(track, dict):
            raise ValueError(f"Track {idx} must be an object.")
        media_path = Path(str(track.get("path", ""))).expanduser()
        if not media_path.exists():
            raise FileNotFoundError(media_path)
        license_url = str(track.get("license", ""))
        if not license_url.startswith(("http://", "https://")):
            raise ValueError(f"Track {idx} is missing a traceable license URL.")
        normalized.append({**track, "path": str(media_path), "duration": audio_duration(media_path)})
    return normalized


def choose_repeated_tracks(tracks: list[dict[str, Any]], duration: float, crossfade: float) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    effective = 0.0
    idx = 0
    while effective < duration + 2.0:
        item = dict(tracks[idx % len(tracks)])
        selected.append(item)
        effective += float(item["duration"])
        if len(selected) > 1:
            effective -= crossfade
        idx += 1
        if idx > 200:
            raise RuntimeError("Too many repeated tracks needed for the requested duration.")
    return selected


def build_ffmpeg_command(
    selected: list[dict[str, Any]],
    output: Path,
    duration: float,
    crossfade: float,
    volume: float,
    integrated_loudness: float,
) -> list[str]:
    cmd = ["ffmpeg", "-hide_banner", "-y"]
    for track in selected:
        cmd.extend(["-i", str(track["path"])])

    filters: list[str] = []
    for idx, track in enumerate(selected):
        trim = max(0.1, float(track["duration"]))
        filters.append(
            f"[{idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
            f"atrim=0:{trim:.3f},asetpts=N/SR/TB,volume={volume:.4f}[a{idx}]"
        )
    if len(selected) == 1:
        last = "a0"
    else:
        last = "x1"
        filters.append(f"[a0][a1]acrossfade=d={crossfade:.3f}:c1=tri:c2=tri[{last}]")
        for idx in range(2, len(selected)):
            next_label = f"x{idx}"
            filters.append(f"[{last}][a{idx}]acrossfade=d={crossfade:.3f}:c1=tri:c2=tri[{next_label}]")
            last = next_label
    filters.append(
        f"[{last}]apad=whole_dur={duration:.3f},atrim=0:{duration:.3f},"
        f"loudnorm=I={integrated_loudness:.1f}:TP=-1.5:LRA=11,"
        "aresample=48000,asetpts=PTS-STARTPTS[out]"
    )
    cmd.extend(
        [
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[out]",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-vn",
            "-sn",
            "-dn",
            "-c:a",
            "aac",
            "-b:a",
            "320k",
            "-movflags",
            "+faststart",
            str(output),
        ]
    )
    return cmd


def load_placement_plan(path: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    placements = payload.get("placements") if isinstance(payload, dict) else None
    if not isinstance(placements, list) or not placements:
        raise ValueError("Placement plan must contain a non-empty placements list.")
    normalized = []
    for index, placement in enumerate(placements):
        if not isinstance(placement, dict):
            raise ValueError(f"Placement {index} must be an object.")
        source = Path(str(placement.get("path") or "")).expanduser().resolve()
        if not source.exists():
            raise FileNotFoundError(source)
        timeline_start = float(placement.get("timelineStartSeconds") or 0.0)
        duration = float(placement.get("durationSeconds") or 0.0)
        if duration <= 0:
            duration = float(placement.get("timelineEndSeconds") or 0.0) - timeline_start
        if duration <= 0:
            raise ValueError(f"Placement {index} has no positive duration.")
        normalized.append(
            {
                **placement,
                "path": str(source),
                "timelineStartSeconds": max(0.0, timeline_start),
                "durationSeconds": duration,
                "sourceStartSeconds": max(0.0, float(placement.get("sourceStartSeconds") or 0.0)),
                "gainDb": float(placement.get("gainDb") if placement.get("gainDb") is not None else -17.0),
                "fadeInSeconds": max(0.0, float(placement.get("fadeInSeconds") or 0.0)),
                "fadeOutSeconds": max(0.0, float(placement.get("fadeOutSeconds") or 0.0)),
            }
        )
    return normalized, payload


def load_ducking_windows(path: Path | None) -> list[dict[str, float]]:
    if not path or not path.exists():
        return []
    payload = json.loads(path.read_text(encoding="utf-8"))
    candidates = []
    if isinstance(payload, dict):
        candidates = payload.get("timelineDuckingWindows") or payload.get("bgmDuckingWindows") or []
        audio_plan = payload.get("audioPlan") if isinstance(payload.get("audioPlan"), dict) else {}
        candidates = candidates or audio_plan.get("bgmDuckingWindows") or []
    windows = []
    for row in candidates if isinstance(candidates, list) else []:
        if not isinstance(row, dict):
            continue
        start = float(row.get("timelineStartSeconds") if row.get("timelineStartSeconds") is not None else row.get("startSeconds") or 0.0)
        end = float(row.get("timelineEndSeconds") if row.get("timelineEndSeconds") is not None else row.get("endSeconds") or 0.0)
        if end > start:
            windows.append({"timelineStartSeconds": max(0.0, start), "timelineEndSeconds": end})
    return windows


def build_placement_ffmpeg_command(
    placements: list[dict[str, Any]],
    output: Path,
    duration: float,
    integrated_loudness: float,
    ducking_windows: list[dict[str, float]],
    duck_db: float,
) -> list[str]:
    command = ["ffmpeg", "-hide_banner", "-y"]
    for placement in placements:
        command.extend(["-stream_loop", "-1", "-i", str(placement["path"])])
    filters = []
    labels = []
    for index, placement in enumerate(placements):
        source_start = float(placement["sourceStartSeconds"])
        segment_duration = min(duration, float(placement["durationSeconds"]))
        timeline_start = float(placement["timelineStartSeconds"])
        fade_in = min(float(placement["fadeInSeconds"]), segment_duration / 2.0)
        fade_out = min(float(placement["fadeOutSeconds"]), segment_duration / 2.0)
        relative_gain = math.pow(10.0, (float(placement["gainDb"]) + 17.0) / 20.0)
        chain = (
            f"[{index}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
            f"atrim={source_start:.3f}:{source_start + segment_duration:.3f},"
            f"asetpts=PTS-STARTPTS,loudnorm=I=-18:TP=-1.5:LRA=11,"
            f"aresample=48000,volume={relative_gain:.6f}"
        )
        if fade_in > 0:
            chain += f",afade=t=in:st=0:d={fade_in:.3f}"
        if fade_out > 0:
            chain += f",afade=t=out:st={max(0.0, segment_duration - fade_out):.3f}:d={fade_out:.3f}"
        delay_ms = max(0, round(timeline_start * 1000.0))
        label = f"p{index}"
        chain += f",adelay={delay_ms}:all=1[{label}]"
        filters.append(chain)
        labels.append(f"[{label}]")
    filters.append(f"anullsrc=r=48000:cl=stereo:d={duration:.3f}[base]")
    filters.append(
        f"[base]{''.join(labels)}amix=inputs={len(labels) + 1}:duration=longest:normalize=0[mix]"
    )
    current = "mix"
    duck_linear = math.pow(10.0, duck_db / 20.0)
    for index, window in enumerate(ducking_windows):
        next_label = f"duck{index}"
        start = float(window["timelineStartSeconds"])
        end = float(window["timelineEndSeconds"])
        filters.append(f"[{current}]volume={duck_linear:.6f}:enable='between(t,{start:.3f},{end:.3f})'[{next_label}]")
        current = next_label
    filters.append(
        f"[{current}]apad=whole_dur={duration:.3f},atrim=0:{duration:.3f},"
        f"loudnorm=I={integrated_loudness:.1f}:TP=-1.5:LRA=11,"
        "aresample=48000,asetpts=PTS-STARTPTS[out]"
    )
    command.extend(
        [
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[out]",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-vn",
            "-sn",
            "-dn",
            "-t",
            f"{duration:.3f}",
            "-c:a",
            "aac",
            "-b:a",
            "320k",
            "-movflags",
            "+faststart",
            str(output),
        ]
    )
    return command


def update_blueprint(path: Path, output: Path, manifest_output: Path, ducking_windows: list[dict[str, float]]) -> None:
    payload = json.loads(path.read_text(encoding="utf-8"))
    assets = payload.setdefault("assets", {})
    assets["bgm"] = [str(output)]
    audio_plan = payload.setdefault("audioPlan", {})
    audio_plan.update(
        {
            "mode": "authentic_sync_speech_plus_real_local_bgm_no_generated_voiceover",
            "generatedVoiceoverAllowed": False,
            "bgmTrack": "A3",
            "bgmBed": str(output),
            "bgmManifest": str(manifest_output),
            "bgmDuckingWindows": ducking_windows,
            "generatedToneForbidden": True,
        }
    )
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--track-manifest")
    parser.add_argument("--placement-plan")
    parser.add_argument("--ducking-plan")
    parser.add_argument("--update-blueprint")
    parser.add_argument("--output", required=True)
    parser.add_argument("--duration", type=float, required=True)
    parser.add_argument("--manifest-output")
    parser.add_argument("--crossfade", type=float, default=2.0)
    parser.add_argument("--volume", type=float, default=0.82)
    parser.add_argument("--integrated-loudness", type=float, default=-18.0)
    parser.add_argument("--duck-db", type=float, default=-8.0, help="Relative A3 reduction during authentic A1 speech.")
    parser.add_argument("--mode")
    args = parser.parse_args()

    try:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        ducking_plan = Path(args.ducking_plan).expanduser().resolve() if args.ducking_plan else None
        ducking_windows = load_ducking_windows(ducking_plan)
        placement_payload: dict[str, Any] | None = None
        if args.placement_plan:
            placement_plan = Path(args.placement_plan).expanduser().resolve()
            selected, placement_payload = load_placement_plan(placement_plan)
            cmd = build_placement_ffmpeg_command(
                selected,
                output,
                args.duration,
                args.integrated_loudness,
                ducking_windows,
                args.duck_db,
            )
            build_mode = args.mode or "timeline_music_placements_with_authentic_speech_ducking"
        elif args.track_manifest:
            track_manifest = Path(args.track_manifest)
            tracks = load_track_manifest(track_manifest)
            selected = choose_repeated_tracks(tracks, args.duration, args.crossfade)
            cmd = build_ffmpeg_command(
                selected,
                output,
                args.duration,
                args.crossfade,
                args.volume,
                args.integrated_loudness,
            )
            build_mode = args.mode or "bgm_only_no_camera_voice"
        else:
            raise ValueError("Provide --placement-plan or --track-manifest.")
        proc = run(cmd)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.decode("utf-8", "replace").strip())
        probe = ffprobe_json(output)
        actual_duration = float(probe.get("format", {}).get("duration", 0.0) or 0.0)
        streams = [row for row in probe.get("streams") or [] if isinstance(row, dict)]
        audio_streams = [row for row in streams if row.get("codec_type") == "audio"]
        non_audio_streams = [row for row in streams if row.get("codec_type") != "audio"]
        if len(audio_streams) != 1:
            raise RuntimeError(f"built audio must contain exactly one audio stream; found {len(audio_streams)}")
        audio_stream_start = float(audio_streams[0].get("start_time", 0.0) or 0.0)
        audio_stream_duration = float(audio_streams[0].get("duration", 0.0) or 0.0)
        if abs(actual_duration - args.duration) > 0.10:
            raise RuntimeError(
                f"built audio duration {actual_duration:.3f}s does not match target {args.duration:.3f}s"
            )
        if abs(audio_stream_start) > 0.05:
            raise RuntimeError(f"built audio stream starts at {audio_stream_start:.3f}s instead of zero")
        if abs(audio_stream_duration - args.duration) > 0.10:
            raise RuntimeError(
                f"built audio stream duration {audio_stream_duration:.3f}s does not match target {args.duration:.3f}s"
            )
        if non_audio_streams:
            raise RuntimeError(f"built audio contains {len(non_audio_streams)} unexpected non-audio stream(s)")
        manifest = {
            "createdAt": datetime.now(timezone.utc).isoformat(),
            "mode": build_mode,
            "output": str(output),
            "durationTargetSeconds": args.duration,
            "durationActualSeconds": actual_duration,
            "durationMatchesTarget": True,
            "audioStreamStartSeconds": audio_stream_start,
            "audioStreamDurationSeconds": audio_stream_duration,
            "audioStreamStartsAtZero": True,
            "audioStreamMatchesTarget": True,
            "nonAudioStreamCount": 0,
            "crossfadeSeconds": args.crossfade,
            "volume": args.volume,
            "integratedLoudnessTarget": args.integrated_loudness,
            "tracks": selected,
            "duckingWindows": ducking_windows,
            "duckDb": args.duck_db,
            "placementPlan": placement_payload,
            "probe": probe,
        }
        manifest_output = Path(args.manifest_output) if args.manifest_output else output.with_suffix(".manifest.json")
        manifest_output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if args.update_blueprint:
            update_blueprint(Path(args.update_blueprint).expanduser().resolve(), output.resolve(), manifest_output.resolve(), ducking_windows)
        print(json.dumps({"status": "passed", "output": str(output), "manifest": str(manifest_output)}, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(f"build_bgm_bed failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

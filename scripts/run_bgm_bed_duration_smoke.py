#!/usr/bin/env python3
"""Smoke-test that sparse music placements still produce a full-length bed."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


SCRIPT_DIR = Path(__file__).resolve().parent
BUILDER = SCRIPT_DIR / "build_bgm_bed.py"


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, timeout=120, check=False)


def probe_timing(path: Path) -> dict[str, float | int]:
    result = run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=start_time,duration:stream=codec_type,start_time,duration",
            "-of",
            "json",
            str(path),
        ]
    )
    if result.returncode != 0:
        return {
            "formatStartTimeSeconds": 0.0,
            "formatDurationSeconds": 0.0,
            "audioStartTimeSeconds": 0.0,
            "audioDurationSeconds": 0.0,
            "nonAudioStreamCount": 0,
        }
    payload = json.loads(result.stdout)
    fmt = payload.get("format", {})
    streams = [row for row in payload.get("streams") or [] if isinstance(row, dict)]
    audio = next((row for row in streams if row.get("codec_type") == "audio"), {})
    return {
        "formatStartTimeSeconds": float(fmt.get("start_time") or 0.0),
        "formatDurationSeconds": float(fmt.get("duration") or 0.0),
        "audioStartTimeSeconds": float(audio.get("start_time") or 0.0),
        "audioDurationSeconds": float(audio.get("duration") or 0.0),
        "nonAudioStreamCount": sum(row.get("codec_type") != "audio" for row in streams),
    }


def build_report(output_dir: Path) -> dict[str, Any]:
    source = output_dir / "short-musical-noise.m4a"
    chapter_metadata = output_dir / "fixture-chapters.ffmeta"
    chapter_source = output_dir / "short-musical-noise-with-chapter.m4a"
    plan = output_dir / "placements.json"
    output = output_dir / "full-bed.m4a"
    manifest = output_dir / "full-bed.manifest.json"
    fixture = run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "anoisesrc=color=pink:sample_rate=48000:duration=1",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(source),
        ]
    )
    if fixture.returncode != 0:
        raise RuntimeError(fixture.stderr.strip() or "fixture audio generation failed")
    chapter_metadata.write_text(
        ";FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=800\ntitle=fixture chapter\n",
        encoding="utf-8",
    )
    chapter_mux = run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(source),
            "-i",
            str(chapter_metadata),
            "-map",
            "0:a:0",
            "-map_metadata",
            "1",
            "-map_chapters",
            "1",
            "-c",
            "copy",
            str(chapter_source),
        ]
    )
    if chapter_mux.returncode != 0:
        raise RuntimeError(chapter_mux.stderr.strip() or "chapter fixture mux failed")
    write_json(
        plan,
        {
            "placements": [
                {
                    "cueId": "fixture-1",
                    "path": str(chapter_source),
                    "timelineStartSeconds": 1.5,
                    "sourceStartSeconds": 0.0,
                    "durationSeconds": 1.0,
                    "gainDb": -20.0,
                    "fadeInSeconds": 0.1,
                    "fadeOutSeconds": 0.1,
                }
            ]
        },
    )
    result = run(
        [
            sys.executable,
            str(BUILDER),
            "--placement-plan",
            str(plan),
            "--output",
            str(output),
            "--duration",
            "5.0",
            "--manifest-output",
            str(manifest),
            "--integrated-loudness",
            "-20",
            "--mode",
            "natural_ambience_placements_no_generated_voiceover",
        ]
    )
    timing = probe_timing(output) if output.exists() else probe_timing(Path("/missing"))
    manifest_payload = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {}
    summary = {
        "builderPassed": result.returncode == 0,
        "sparseHeadStartsAtZero": abs(float(timing["formatStartTimeSeconds"])) <= 0.05,
        "sparseTailPaddedToTarget": abs(float(timing["formatDurationSeconds"]) - 5.0) <= 0.10,
        "audioStreamStartsAtZero": abs(float(timing["audioStartTimeSeconds"])) <= 0.05,
        "audioStreamCoversTarget": abs(float(timing["audioDurationSeconds"]) - 5.0) <= 0.10,
        "chapterDataStripped": int(timing["nonAudioStreamCount"]) == 0,
        "manifestDurationMatchesTarget": manifest_payload.get("durationMatchesTarget") is True,
        "manifestActualDurationRecorded": abs(float(manifest_payload.get("durationActualSeconds") or 0.0) - 5.0) <= 0.10,
        "explicitPlacementModePreserved": manifest_payload.get("mode") == "natural_ambience_placements_no_generated_voiceover",
        "modifiesUserMedia": False,
        "claimsFinalBgmTaste": False,
    }
    passed = (
        summary["builderPassed"]
        and summary["sparseHeadStartsAtZero"]
        and summary["sparseTailPaddedToTarget"]
        and summary["audioStreamStartsAtZero"]
        and summary["audioStreamCoversTarget"]
        and summary["chapterDataStripped"]
        and summary["manifestDurationMatchesTarget"]
        and summary["manifestActualDurationRecorded"]
        and summary["explicitPlacementModePreserved"]
        and not summary["modifiesUserMedia"]
        and not summary["claimsFinalBgmTaste"]
    )
    report = {
        "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": "passed" if passed else "blocked",
        "summary": summary,
        "outputTiming": timing,
        "blockers": [] if passed else ["BGM bed duration smoke failed"],
    }
    write_json(output_dir / "bgm_bed_duration_smoke.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test BGM bed duration padding.")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    output_dir = args.output_dir.expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    if output_dir.exists() and any(output_dir.iterdir()):
        raise SystemExit(f"output directory is not empty: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    report = build_report(output_dir)
    print(json.dumps(report if args.json else {"status": report["status"], "summary": report["summary"]}, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())

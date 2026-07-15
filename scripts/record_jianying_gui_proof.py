#!/usr/bin/env python3
"""Record file-backed proof after a real Jianying GUI TTS or export action."""

from __future__ import annotations

import argparse
import json
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any


PROOF_NAME = "codex_jianying_gui_proof.json"


def load_json(path: Path) -> Any | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def probe(path: Path) -> dict[str, Any]:
    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration,size,format_name:stream=codec_type,codec_name,sample_rate,channels,width,height,avg_frame_rate",
        "-of",
        "json",
        str(path),
    ]
    result = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)
    try:
        payload = json.loads(result.stdout) if result.stdout.strip() else {}
    except json.JSONDecodeError:
        payload = {}
    duration = float((payload.get("format") or {}).get("duration") or 0.0)
    streams = payload.get("streams") if isinstance(payload.get("streams"), list) else []
    return {
        "path": str(path),
        "exists": path.is_file(),
        "returncode": result.returncode,
        "durationSeconds": duration,
        "sizeBytes": path.stat().st_size if path.is_file() else 0,
        "streams": streams,
        "validMedia": result.returncode == 0 and duration > 0 and bool(streams),
        "stderr": result.stderr.strip()[:1000],
    }


def record(args: argparse.Namespace) -> dict[str, Any]:
    project_dir = Path(args.project_dir).expanduser().resolve()
    if not project_dir.is_dir():
        raise FileNotFoundError(project_dir)
    proof_path = project_dir / PROOF_NAME
    proof = load_json(proof_path)
    if not isinstance(proof, dict):
        proof = {"schemaVersion": 1, "projectDir": str(project_dir), "events": []}
    proof["updatedAt"] = datetime.now().isoformat(timespec="seconds")
    if args.app_version:
        proof["appVersion"] = args.app_version

    if args.record_tts:
        job = load_json(project_dir / "codex_jianying_tts_job.json")
        expected = len(job.get("segments") or []) if isinstance(job, dict) else 0
        audio_paths = sorted(path for path in (project_dir / "textReading").glob("*") if path.is_file())
        audio = [probe(path) for path in audio_paths]
        valid = [row for row in audio if row["validMedia"] and any(s.get("codec_type") == "audio" for s in row["streams"])]
        if expected <= 0:
            raise ValueError("TTS job has no expected subtitle segments")
        if len(valid) < expected:
            raise ValueError(f"Only {len(valid)} valid Jianying TTS files exist; expected at least {expected}")
        event = {
            "type": "jianying_tts",
            "recordedAt": datetime.now().isoformat(timespec="seconds"),
            "voice": args.tts_voice,
            "expectedSegmentCount": expected,
            "generatedAudioCount": len(valid),
            "audioFiles": valid,
            "timelinePlaybackVerified": bool(args.playback_position),
            "playbackPosition": args.playback_position,
            "humanListenApproved": False,
        }
        proof["tts"] = event
        proof["events"].append(event)

    if args.record_export:
        export_path = Path(args.export_path).expanduser().resolve()
        export_probe = probe(export_path)
        stream_types = {str(row.get("codec_type")) for row in export_probe["streams"]}
        if not export_probe["validMedia"] or "video" not in stream_types or "audio" not in stream_types:
            raise ValueError("Export proof must be a readable media file with video and audio streams")
        event = {
            "type": "jianying_local_export",
            "recordedAt": datetime.now().isoformat(timespec="seconds"),
            "exportPath": str(export_path),
            "probe": export_probe,
            "readBackVerified": True,
        }
        proof["export"] = event
        proof["events"].append(event)

    if not args.record_tts and not args.record_export:
        raise ValueError("Select --record-tts and/or --record-export")
    write_json(proof_path, proof)
    return proof


def main() -> int:
    parser = argparse.ArgumentParser(description="Record file-backed proof after Jianying GUI actions.")
    parser.add_argument("--project-dir", required=True)
    parser.add_argument("--app-version")
    parser.add_argument("--record-tts", action="store_true")
    parser.add_argument("--tts-voice")
    parser.add_argument("--playback-position")
    parser.add_argument("--record-export", action="store_true")
    parser.add_argument("--export-path")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.record_export and not args.export_path:
        parser.error("--record-export requires --export-path")
    try:
        proof = record(args)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"status": "blocked_gui_proof", "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    payload = proof if args.json else {
        "status": "recorded_jianying_gui_proof",
        "projectDir": proof["projectDir"],
        "tts": proof.get("tts"),
        "export": proof.get("export"),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

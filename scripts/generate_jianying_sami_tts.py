#!/usr/bin/env python3
"""Generate exact Jianying SAMI TTS audio from a viewer-facing SRT file."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import ssl
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


APP_ID = "3704"
APP_KEY = "IZjhUeAYwP"
DEFAULT_SPEAKER_ID = "ICL_zh_female_manbo_jianying"
DEFAULT_SPEAKER_NAME = "曼波讲故事"
SRT_TIMING_RE = re.compile(
    r"(?P<start>\d{2}:\d{2}:\d{2}[,.]\d{3})\s*-->\s*(?P<end>\d{2}:\d{2}:\d{2}[,.]\d{3})"
)


def create_verified_ssl_context() -> ssl.SSLContext:
    """Use the macOS trust store when available without disabling TLS checks."""
    if sys.platform == "darwin":
        try:
            import truststore  # type: ignore[import-not-found]

            return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        except ImportError:
            pass
    return ssl.create_default_context()


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def timestamp_seconds(value: str) -> float:
    hours, minutes, seconds = value.replace(",", ".").split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def parse_srt(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    text = path.read_text(encoding="utf-8-sig", errors="strict")
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        timing = next((SRT_TIMING_RE.search(line) for line in lines if "-->" in line), None)
        body = [line for line in lines if "-->" not in line and not line.isdigit()]
        caption = " ".join(body).strip()
        if not timing or not caption:
            continue
        start = timestamp_seconds(timing.group("start"))
        end = timestamp_seconds(timing.group("end"))
        if end <= start:
            raise ValueError(f"SRT segment {len(rows) + 1} has an invalid time range")
        rows.append(
            {
                "index": len(rows) + 1,
                "startSeconds": start,
                "endSeconds": end,
                "windowDurationSeconds": end - start,
                "text": caption,
            }
        )
    if not rows:
        raise ValueError(f"No timed captions found in {path}")
    for previous, current in zip(rows, rows[1:]):
        if current["startSeconds"] < previous["endSeconds"] - 0.001:
            raise ValueError(
                f"SRT segments {previous['index']} and {current['index']} overlap; "
                "TTS must be scheduled in non-overlapping picture windows"
            )
    return rows


def user_data_candidates() -> list[Path]:
    home = Path.home()
    return [
        home / "Movies" / "JianyingPro" / "User Data",
        home
        / "Library"
        / "Containers"
        / "com.lemon.lvpro"
        / "Data"
        / "Movies"
        / "JianyingPro"
        / "User Data",
        home
        / "Library"
        / "Containers"
        / "com.lemon.lvpro"
        / "Data"
        / "Library"
        / "Application Support"
        / "JianyingPro"
        / "User Data",
        home / "Library" / "Application Support" / "JianyingPro" / "User Data",
    ]


def discover_user_data(explicit: Path | None = None) -> Path:
    candidates = [explicit] if explicit else user_data_candidates()
    for candidate in candidates:
        if candidate and (candidate / "TTNet" / "tt_net_config.config").is_file():
            return candidate.expanduser().resolve()
    checked = ", ".join(str(path) for path in candidates if path)
    raise FileNotFoundError(f"Jianying User Data with TTNet config was not found; checked: {checked}")


def discover_local_config(user_data: Path) -> dict[str, str]:
    ttnet_path = user_data / "TTNet" / "tt_net_config.config"
    text = ttnet_path.read_text(encoding="utf-8", errors="ignore")
    device_match = re.search(r"device_id(?:\\&#|&#)?\\?\*(\d+)", text)
    if not device_match:
        device_match = re.search(r"device_id[^0-9]{0,24}(\d{8,})", text)
    if not device_match:
        raise ValueError(f"device_id was not found in {ttnet_path}")

    iid: str | None = None
    iid_source = ""
    log_dir = user_data / "Log"
    log_paths = (
        sorted(
            (path for path in log_dir.glob("*.log") if path.is_file()),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        if log_dir.is_dir()
        else []
    )
    patterns = (
        ("iid", re.compile(r"(?:\"iid\"\s*:\s*|iid=)(\d{8,})")),
        ("install_id_as_iid", re.compile(r"(?:\"install_id\"\s*:\s*|install_id=)(\d{8,})")),
    )
    for label, pattern in patterns:
        for path in log_paths[:8]:
            chunk = path.read_text(encoding="utf-8", errors="ignore")[:2_000_000]
            match = pattern.search(chunk)
            if match:
                iid = match.group(1)
                iid_source = f"{label}:{path.name}"
                break
        if iid:
            break
    if not iid:
        raise ValueError(
            f"Neither iid nor install_id was found in recent plaintext Jianying logs under {log_dir}"
        )
    return {
        "deviceId": device_match.group(1),
        "iid": iid,
        "deviceIdSource": str(ttnet_path),
        "iidSource": iid_source,
    }


def media_probe(path: Path) -> dict[str, Any]:
    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration,size,format_name:stream=codec_type,codec_name,sample_rate,channels",
        "-of",
        "json",
        str(path),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return {"validAudio": False, "path": str(path), "error": str(exc)}
    try:
        payload = json.loads(result.stdout) if result.stdout.strip() else {}
    except json.JSONDecodeError:
        payload = {}
    streams = payload.get("streams") if isinstance(payload.get("streams"), list) else []
    duration = float((payload.get("format") or {}).get("duration") or 0.0)
    audio_streams = [row for row in streams if row.get("codec_type") == "audio"]
    return {
        "path": str(path),
        "exists": path.is_file(),
        "returncode": result.returncode,
        "durationSeconds": duration,
        "sizeBytes": path.stat().st_size if path.is_file() else 0,
        "streams": streams,
        "validAudio": result.returncode == 0 and duration > 0 and bool(audio_streams),
        "stderr": result.stderr.strip()[:1000],
    }


def fit_audio_to_window(
    actual_duration: float,
    window_duration: float,
    *,
    max_speed: float,
    end_guard_seconds: float = 0.04,
) -> dict[str, Any]:
    usable_window = max(0.0, window_duration - end_guard_seconds)
    if actual_duration <= 0 or usable_window <= 0:
        raise ValueError("TTS audio and caption window durations must be positive")
    required_speed = max(1.0, actual_duration / usable_window)
    if required_speed > max_speed + 0.0001:
        raise ValueError(
            f"TTS audio requires {required_speed:.3f}x speed to fit a {window_duration:.3f}s window; "
            f"maximum allowed speed is {max_speed:.3f}x"
        )
    playback_speed = min(max_speed, required_speed)
    target_duration = actual_duration / playback_speed
    return {
        "playbackSpeed": round(playback_speed, 6),
        "targetDurationSeconds": round(target_duration, 6),
        "windowSlackSeconds": round(window_duration - target_duration, 6),
        "speedAdjusted": playback_speed > 1.0001,
    }


async def sami_request(
    *,
    text: str,
    speaker_id: str,
    output_path: Path,
    device_id: str,
    iid: str,
    timeout_seconds: float,
) -> None:
    try:
        import websockets
    except ImportError as exc:
        raise RuntimeError(
            "The isolated Jianying runtime needs websockets>=14,<16. "
            "Install it in that runtime before generating SAMI TTS."
        ) from exc

    url = f"wss://sami.bytedance.com/internal/api/v2/ws?device_id={device_id}&iid={iid}"
    headers = {
        "User-Agent": f"JianyingPro/10.9.0 (Mac OS X; app_id:{APP_ID}; device_id:{device_id})"
    }
    task_id = f"travel_video_studio_{os.urandom(5).hex()}"
    payload = {
        "text": text,
        "speaker": speaker_id,
        "audio_config": {
            "format": "ogg_opus",
            "sample_rate": 24000,
            "bit_rate": 64000,
        },
    }
    start_message = {
        "app_id": APP_ID,
        "appkey": APP_KEY,
        "event": "StartTask",
        "namespace": "TTS",
        "task_id": task_id,
        "message_id": task_id + "_0",
        "payload": json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
    }
    async with websockets.connect(
        url,
        additional_headers=headers,
        ssl=create_verified_ssl_context(),
        open_timeout=timeout_seconds,
    ) as websocket:
        await websocket.send(json.dumps(start_message, ensure_ascii=False, separators=(",", ":")))
        await websocket.send(
            json.dumps({"appkey": APP_KEY, "event": "FinishTask", "namespace": "TTS"})
        )
        audio = bytearray()
        while True:
            try:
                message = await asyncio.wait_for(websocket.recv(), timeout=timeout_seconds)
            except asyncio.TimeoutError as exc:
                raise RuntimeError("Jianying SAMI TTS timed out") from exc
            if isinstance(message, bytes):
                audio.extend(message)
                continue
            response = json.loads(message)
            event = str(response.get("event") or "")
            if event == "TaskFailed":
                raise RuntimeError(
                    f"Jianying SAMI TTS failed: {response.get('status_code')} "
                    f"{response.get('status_text')}"
                )
            if event == "TaskFinished":
                break
        if not audio:
            raise RuntimeError("Jianying SAMI TTS returned no audio bytes")
        temporary = output_path.with_suffix(output_path.suffix + ".part")
        temporary.write_bytes(audio)
        temporary.replace(output_path)


async def generate_segment(
    segment: dict[str, Any],
    *,
    output_dir: Path,
    speaker_id: str,
    speaker_name: str,
    device_id: str,
    iid: str,
    max_speed: float,
    retries: int,
    timeout_seconds: float,
    overwrite: bool,
    pause_seconds: float,
    semaphore: asyncio.Semaphore,
) -> dict[str, Any]:
    index = int(segment["index"])
    output_path = output_dir / f"tts_{index:04d}.ogg"
    async with semaphore:
        probe = media_probe(output_path) if output_path.is_file() and not overwrite else {}
        if not probe.get("validAudio"):
            last_error = ""
            for attempt in range(1, retries + 1):
                try:
                    await sami_request(
                        text=str(segment["text"]),
                        speaker_id=speaker_id,
                        output_path=output_path,
                        device_id=device_id,
                        iid=iid,
                        timeout_seconds=timeout_seconds,
                    )
                    probe = media_probe(output_path)
                    if not probe.get("validAudio"):
                        raise RuntimeError(f"ffprobe rejected generated audio: {probe}")
                    last_error = ""
                    break
                except Exception as exc:  # noqa: BLE001
                    last_error = str(exc)
                    if output_path.exists():
                        output_path.unlink()
                    if attempt < retries:
                        await asyncio.sleep(min(2.5, 0.45 * attempt))
            if last_error:
                return {
                    **segment,
                    "status": "blocked_generation_failed",
                    "speakerId": speaker_id,
                    "speakerName": speaker_name,
                    "error": last_error,
                }
        fit = fit_audio_to_window(
            float(probe["durationSeconds"]),
            float(segment["windowDurationSeconds"]),
            max_speed=max_speed,
        )
        await asyncio.sleep(max(0.0, pause_seconds))
        return {
            **segment,
            **fit,
            "status": "prepared",
            "speakerId": speaker_id,
            "speakerName": speaker_name,
            "audioPath": str(output_path),
            "audioSha256": sha256_file(output_path),
            "actualAudioDurationSeconds": round(float(probe["durationSeconds"]), 6),
            "probe": probe,
            "audioRow": {
                "path": str(output_path),
                "timelineStartSeconds": round(float(segment["startSeconds"]), 3),
                "sourceStartSeconds": 0.0,
                "durationSeconds": round(float(fit["targetDurationSeconds"]), 3),
                "playbackSpeed": round(float(fit["playbackSpeed"]), 6),
                "changePitch": False,
                "volume": 1.0,
                "fadeInSeconds": 0.04,
                "fadeOutSeconds": 0.08,
                "track": "mambo_tts",
                "role": "tts",
                "title": f"{speaker_name} {index:03d}",
                "provider": "Jianying SAMI TTS",
                "sceneType": "viewer_narration_on_muted_picture",
                "use": "Viewer-facing narration scheduled only on a muted scenic or outward-view picture window.",
                "ttsSegmentIndex": index,
                "ttsText": str(segment["text"]),
                "voiceName": speaker_name,
                "voiceId": speaker_id,
            },
        }


async def build_manifest(args: argparse.Namespace) -> dict[str, Any]:
    srt_path = Path(args.srt).expanduser().resolve()
    if not srt_path.is_file():
        raise FileNotFoundError(srt_path)
    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    segments = parse_srt(srt_path)

    explicit_user_data = Path(args.user_data).expanduser().resolve() if args.user_data else None
    user_data = discover_user_data(explicit_user_data)
    local_config = discover_local_config(user_data)
    device_id = str(args.device_id or local_config["deviceId"])
    iid = str(args.iid or local_config["iid"])

    base = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "schemaVersion": 1,
        "provider": "Jianying SAMI TTS",
        "speakerId": args.speaker_id,
        "speakerName": args.speaker_name,
        "sourceSrt": str(srt_path),
        "sourceSrtSha256": sha256_file(srt_path),
        "outputDir": str(output_dir),
        "localConfig": {
            "userDataPath": str(user_data),
            "deviceIdSource": local_config["deviceIdSource"],
            "iidSource": local_config["iidSource"],
            "identifiersRedacted": True,
        },
        "policy": {
            "exactVoiceRequired": True,
            "fallbackVoiceAllowed": False,
            "maximumPlaybackSpeed": args.max_speed,
            "changePitch": False,
            "timelineSource": "viewer-facing SRT",
            "humanAuditionRequired": True,
        },
    }
    if args.dry_run:
        return {
            **base,
            "status": "dry_run_ready_no_network_call",
            "summary": {
                "requestedSegmentCount": len(segments),
                "preparedSegmentCount": 0,
                "blockedSegmentCount": 0,
                "networkCallRan": False,
            },
            "segments": segments,
            "audioRows": [],
            "blockers": [],
            "warnings": ["Dry run does not generate or validate audio."],
        }

    semaphore = asyncio.Semaphore(max(1, int(args.concurrency)))
    tasks = [
        generate_segment(
            segment,
            output_dir=output_dir,
            speaker_id=args.speaker_id,
            speaker_name=args.speaker_name,
            device_id=device_id,
            iid=iid,
            max_speed=float(args.max_speed),
            retries=max(1, int(args.retries)),
            timeout_seconds=float(args.timeout_seconds),
            overwrite=bool(args.overwrite),
            pause_seconds=float(args.pause_seconds),
            semaphore=semaphore,
        )
        for segment in segments
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    prepared: list[dict[str, Any]] = []
    blockers: list[str] = []
    for index, result in enumerate(results, start=1):
        if isinstance(result, Exception):
            blockers.append(f"segment {index}: {result}")
            prepared.append(
                {
                    **segments[index - 1],
                    "status": "blocked_generation_failed",
                    "error": str(result),
                }
            )
            continue
        prepared.append(result)
        if result.get("status") != "prepared":
            blockers.append(f"segment {index}: {result.get('error') or result.get('status')}")
    audio_rows = [
        row["audioRow"]
        for row in prepared
        if row.get("status") == "prepared" and isinstance(row.get("audioRow"), dict)
    ]
    speed_adjusted = [row for row in prepared if row.get("speedAdjusted") is True]
    status = "passed" if not blockers and len(audio_rows) == len(segments) else "blocked"
    return {
        **base,
        "status": status,
        "summary": {
            "requestedSegmentCount": len(segments),
            "preparedSegmentCount": len(audio_rows),
            "blockedSegmentCount": len(blockers),
            "speedAdjustedSegmentCount": len(speed_adjusted),
            "maximumAppliedPlaybackSpeed": max(
                (float(row.get("playbackSpeed") or 1.0) for row in prepared),
                default=1.0,
            ),
            "networkCallRan": True,
            "allAudioFfprobeReadable": len(audio_rows) == len(segments),
            "exactVoicePrepared": not blockers and all(
                row.get("speakerId") == args.speaker_id
                and row.get("speakerName") == args.speaker_name
                for row in prepared
            ),
            "fallbackVoiceUsed": False,
        },
        "segments": prepared,
        "audioRows": audio_rows,
        "blockers": blockers,
        "warnings": [
            "Generated audio must still be heard on the Jianying timeline before delivery."
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate exact Jianying SAMI TTS audio from a viewer-facing SRT file."
    )
    parser.add_argument("--srt", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--user-data")
    parser.add_argument("--device-id")
    parser.add_argument("--iid")
    parser.add_argument("--speaker-id", default=DEFAULT_SPEAKER_ID)
    parser.add_argument("--speaker-name", default=DEFAULT_SPEAKER_NAME)
    parser.add_argument("--max-speed", type=float, default=1.12)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--timeout-seconds", type=float, default=20.0)
    parser.add_argument("--pause-seconds", type=float, default=0.15)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.max_speed < 1.0 or args.max_speed > 1.25:
        parser.error("--max-speed must be between 1.0 and 1.25")
    try:
        report = asyncio.run(build_manifest(args))
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"status": "blocked", "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    manifest_path = Path(args.output_dir).expanduser().resolve() / "jianying_sami_tts_manifest.json"
    write_json(manifest_path, report)
    payload = report if args.json else {
        "status": report["status"],
        "summary": report["summary"],
        "manifestPath": str(manifest_path),
        "blockers": report["blockers"],
        "warnings": report["warnings"],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if report["status"] in {"passed", "dry_run_ready_no_network_call"} else 2


if __name__ == "__main__":
    raise SystemExit(main())

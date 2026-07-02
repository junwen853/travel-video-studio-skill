#!/usr/bin/env python3
"""Audit the final MP4 BGM mix after render."""

from __future__ import annotations

import argparse
import json
import math
import struct
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


PASSED_AUDIO_STATUSES = {"passed", "passed_with_warnings"}
FOCUS_ROLE_TOKENS = (
    "opening",
    "title",
    "bridge",
    "transition",
    "aerial",
    "establish",
    "scenic",
    "visual_bed",
    "ending",
    "chapter_title",
)
BAND_CENTERS = (80.0, 160.0, 320.0, 640.0, 1280.0, 2560.0, 4200.0)


def load_json(path: Path | None) -> Any | None:
    if not path or not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Final BGM Mix Contract Audit",
        "",
        f"Status: `{report['status']}`",
        f"Package: `{report['packageDir']}`",
        f"Final output: `{report.get('finalOutput')}`",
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
    lines.extend(
        [
            "",
            "## Contract",
            "- The final MP4, not only the BGM source asset, must contain audible BGM across the timeline.",
            "- Opening, title, bridge, transition, and ending windows must be music-led rather than silent.",
            "- The final mix must not collapse into a hum, single-band tone, or mostly silent bed.",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def db(value: float) -> float:
    return 20.0 * math.log10(max(value, 1e-9))


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = (len(ordered) - 1) * pct
    low = math.floor(index)
    high = math.ceil(index)
    if low == high:
        return ordered[int(index)]
    return ordered[low] * (high - index) + ordered[high] * (index - low)


def resolve_path(value: Any, base: Path | None = None) -> Path | None:
    if not value:
        return None
    path = Path(str(value)).expanduser()
    if not path.is_absolute() and base:
        path = base / path
    try:
        return path.resolve()
    except Exception:
        return path


def ffprobe_json(path: Path) -> dict[str, Any]:
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,size,bit_rate",
            "-show_streams",
            "-of",
            "json",
            str(path),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip())
    return json.loads(proc.stdout)


def duration_from_probe(probe: dict[str, Any]) -> float:
    return as_float((probe.get("format") or {}).get("duration"), 0.0)


def audio_streams(probe: dict[str, Any]) -> list[dict[str, Any]]:
    return [row for row in probe.get("streams", []) if row.get("codec_type") == "audio"]


def infer_output(package_dir: Path, explicit: str | None) -> Path | None:
    if explicit:
        return Path(explicit).expanduser().resolve()
    for report_name in ("render_delivery_verification.json", "FINAL_DELIVERY_REPORT.json"):
        report = load_json(package_dir / report_name) or {}
        candidate = report.get("output") or report.get("finalOutput")
        path = resolve_path(candidate, package_dir)
        if path and path.exists():
            return path
    renders = sorted((package_dir / "renders").glob("*.mp4"), key=lambda item: item.stat().st_mtime, reverse=True)
    return renders[0].resolve() if renders else None


def infer_blueprint(package_dir: Path, explicit: str | None) -> Path:
    return resolve_path(explicit, package_dir) if explicit else (package_dir / "resolve_timeline_blueprint.json").resolve()


def clip_start(clip: dict[str, Any]) -> float:
    for key in ("timelineStartSeconds", "recordStartSeconds", "startSeconds"):
        value = as_float(clip.get(key), None)  # type: ignore[arg-type]
        if value is not None:
            return value
    return 0.0


def clip_end(clip: dict[str, Any]) -> float:
    for key in ("timelineEndSeconds", "recordEndSeconds", "endSeconds"):
        value = as_float(clip.get(key), None)  # type: ignore[arg-type]
        if value is not None:
            return value
    start = clip_start(clip)
    for key in ("durationSeconds", "duration", "sourceDurationSeconds"):
        duration = as_float(clip.get(key), 0.0)
        if duration > 0:
            return start + duration
    return start


def role_text(clip: dict[str, Any]) -> str:
    return " ".join(str(clip.get(key) or "") for key in ("role", "purpose", "name", "type", "clipType")).lower()


def timeline_windows(duration: float, args: argparse.Namespace) -> list[dict[str, Any]]:
    if duration <= 0:
        return []
    window_duration = min(args.window_seconds, max(duration, 0.1))
    usable = max(0.0, duration - window_duration)
    count = max(1, args.timeline_sample_count)
    starts: list[float] = []
    if count == 1 or usable <= 0:
        starts = [0.0]
    else:
        starts = [usable * index / (count - 1) for index in range(count)]
    return [
        {
            "kind": "timeline",
            "label": f"timeline_{index + 1:02d}",
            "start": round(start, 3),
            "duration": round(window_duration, 3),
        }
        for index, start in enumerate(starts)
    ]


def focus_windows(blueprint: dict[str, Any], final_duration: float, args: argparse.Namespace) -> list[dict[str, Any]]:
    windows: list[dict[str, Any]] = []
    for clip in blueprint.get("clips") or []:
        if not isinstance(clip, dict):
            continue
        if str(clip.get("trackType") or "").lower() == "audio":
            continue
        role = role_text(clip)
        if not any(token in role for token in FOCUS_ROLE_TOKENS):
            continue
        start = max(0.0, clip_start(clip))
        end = clip_end(clip)
        duration = max(0.0, end - start)
        if duration <= 0.15:
            continue
        sample_duration = min(args.focus_window_seconds, duration, max(0.1, final_duration - start))
        if sample_duration <= 0:
            continue
        offset = min(0.5, max(0.0, duration - sample_duration) / 2.0)
        windows.append(
            {
                "kind": "focus",
                "label": str(clip.get("role") or clip.get("purpose") or clip.get("name") or "focus"),
                "start": round(start + offset, 3),
                "duration": round(sample_duration, 3),
                "clipStart": round(start, 3),
                "clipEnd": round(end, 3),
                "source": clip.get("sourcePath"),
            }
        )
    windows.sort(key=lambda row: (as_float(row.get("start")), str(row.get("label"))))
    deduped: list[dict[str, Any]] = []
    for row in windows:
        if any(abs(as_float(row.get("start")) - as_float(prev.get("start"))) < args.dedupe_seconds for prev in deduped):
            continue
        deduped.append(row)
        if len(deduped) >= args.max_focus_windows:
            break
    return deduped


def decode_samples(path: Path, *, start: float, duration: float, sample_rate: int) -> list[float]:
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-v",
        "error",
        "-ss",
        f"{max(0.0, start):.3f}",
        "-i",
        str(path),
        "-t",
        f"{max(0.05, duration):.3f}",
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "-f",
        "s16le",
        "-",
    ]
    proc = subprocess.run(cmd, check=False, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", "replace").strip())
    raw = proc.stdout
    if len(raw) < 2:
        return []
    return [value / 32768.0 for (value,) in struct.iter_unpack("<h", raw[: len(raw) - (len(raw) % 2)])]


def chunked(samples: list[float], size: int) -> list[list[float]]:
    return [samples[index : index + size] for index in range(0, len(samples), size) if len(samples[index : index + size]) >= size // 2]


def goertzel_power(samples: list[float], sample_rate: int, frequency: float) -> float:
    if not samples:
        return 0.0
    n = len(samples)
    k = int(0.5 + (n * frequency) / sample_rate)
    omega = (2.0 * math.pi * k) / n
    coeff = 2.0 * math.cos(omega)
    q0 = q1 = q2 = 0.0
    for sample in samples:
        q0 = coeff * q1 - q2 + sample
        q2 = q1
        q1 = q0
    return max(0.0, q1 * q1 + q2 * q2 - coeff * q1 * q2)


def analyze_samples(samples: list[float], args: argparse.Namespace) -> dict[str, Any]:
    if not samples:
        return {"decodeFailed": True, "sampleCount": 0}
    chunk_size = max(1, int(args.sample_rate * args.chunk_seconds))
    chunks = chunked(samples, chunk_size)
    rms_values: list[float] = []
    peak_values: list[float] = []
    clipped_chunks = 0
    silent_chunks = 0
    band_totals = [0.0 for _ in BAND_CENTERS]
    active_counts: list[float] = []
    centroids: list[float] = []
    for chunk in chunks:
        rms = math.sqrt(sum(sample * sample for sample in chunk) / max(len(chunk), 1))
        peak = max(abs(sample) for sample in chunk)
        rms_db = db(rms)
        rms_values.append(rms)
        peak_values.append(peak)
        if peak >= args.clip_peak_threshold:
            clipped_chunks += 1
        if rms_db <= args.silent_chunk_db:
            silent_chunks += 1
        powers = [goertzel_power(chunk, args.sample_rate, frequency) for frequency in BAND_CENTERS]
        total = sum(powers)
        if total <= 0:
            active_counts.append(0.0)
            continue
        max_power = max(powers)
        for index, power in enumerate(powers):
            band_totals[index] += power
        active_counts.append(float(sum(1 for power in powers if power >= max_power * args.min_band_relative_energy)))
        centroids.append(sum(freq * power for freq, power in zip(BAND_CENTERS, powers)) / total)

    rms_db_values = [db(value) for value in rms_values]
    total_band_energy = sum(band_totals)
    max_band = max(band_totals) if band_totals else 0.0
    active_band_count = sum(1 for power in band_totals if max_band and power >= max_band * args.min_band_relative_energy)
    single_band_dominance = max_band / total_band_energy if total_band_energy > 0 else 0.0
    centroid_values = [value for value in centroids if value > 0.0]
    rms_db_p50 = percentile(rms_db_values, 0.50)
    dynamic_range = percentile(rms_db_values, 0.95) - percentile(rms_db_values, 0.10)
    median_active = percentile(active_counts, 0.50)
    centroid_range = percentile(centroid_values, 0.95) - percentile(centroid_values, 0.10) if centroid_values else 0.0
    silent_ratio = silent_chunks / max(len(chunks), 1)
    clipped_ratio = clipped_chunks / max(len(chunks), 1)
    audible = rms_db_p50 >= args.min_window_rms_db and silent_ratio <= args.max_window_silent_chunk_ratio
    music_like = (
        audible
        and active_band_count >= args.min_window_active_bands
        and median_active >= args.min_median_window_active_bands
        and single_band_dominance <= args.max_window_single_band_dominance
    )
    hum_risk = audible and (
        single_band_dominance >= args.hum_single_band_dominance
        or (active_band_count <= args.hum_max_active_bands and dynamic_range <= args.hum_max_dynamic_range_db)
        or (median_active <= args.hum_max_median_active_bands and single_band_dominance >= args.hum_median_single_band_dominance)
    )
    return {
        "decodeFailed": False,
        "sampleCount": len(samples),
        "chunkCount": len(chunks),
        "rmsDbP10": round(percentile(rms_db_values, 0.10), 3),
        "rmsDbP50": round(rms_db_p50, 3),
        "rmsDbP95": round(percentile(rms_db_values, 0.95), 3),
        "peak": round(max(peak_values) if peak_values else 0.0, 5),
        "dynamicRangeDb": round(dynamic_range, 3),
        "silentChunkRatio": round(silent_ratio, 4),
        "clippedChunkRatio": round(clipped_ratio, 4),
        "activeBandCount": active_band_count,
        "medianWindowActiveBandCount": round(median_active, 3),
        "singleBandDominance": round(single_band_dominance, 4),
        "centroidRangeHz": round(centroid_range, 3),
        "audible": audible,
        "musicLike": music_like,
        "humRisk": hum_risk,
    }


def analyze_window(path: Path, window: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    samples = decode_samples(
        path,
        start=as_float(window.get("start")),
        duration=as_float(window.get("duration"), args.window_seconds),
        sample_rate=args.sample_rate,
    )
    metrics = analyze_samples(samples, args)
    return {**window, **metrics}


def summarize_windows(windows: list[dict[str, Any]]) -> dict[str, Any]:
    focus = [row for row in windows if row.get("kind") == "focus"]
    timeline = [row for row in windows if row.get("kind") == "timeline"]
    audible = [row for row in windows if row.get("audible")]
    music_like = [row for row in windows if row.get("musicLike")]
    hum = [row for row in windows if row.get("humRisk")]
    rms_values = [as_float(row.get("rmsDbP50")) for row in windows if row.get("rmsDbP50") is not None]
    single_band_values = [as_float(row.get("singleBandDominance")) for row in windows if row.get("singleBandDominance") is not None]
    return {
        "sampleWindowCount": len(windows),
        "timelineWindowCount": len(timeline),
        "focusWindowCount": len(focus),
        "audibleWindowCount": len(audible),
        "musicLikeWindowCount": len(music_like),
        "humRiskWindowCount": len(hum),
        "audibleWindowRatio": round(len(audible) / max(len(windows), 1), 4),
        "musicLikeWindowRatio": round(len(music_like) / max(len(windows), 1), 4),
        "humRiskWindowRatio": round(len(hum) / max(len(windows), 1), 4),
        "focusAudibleCount": sum(1 for row in focus if row.get("audible")),
        "focusMusicLikeCount": sum(1 for row in focus if row.get("musicLike")),
        "minimumFocusRmsDbP50": round(min([as_float(row.get("rmsDbP50")) for row in focus if row.get("rmsDbP50") is not None] or [0.0]), 3),
        "medianRmsDbP50": round(percentile(rms_values, 0.50), 3) if rms_values else None,
        "medianSingleBandDominance": round(percentile(single_band_values, 0.50), 4) if single_band_values else None,
        "humRiskWindows": [
            {"label": row.get("label"), "kind": row.get("kind"), "start": row.get("start"), "singleBandDominance": row.get("singleBandDominance"), "activeBandCount": row.get("activeBandCount")}
            for row in hum[:12]
        ],
        "nonAudibleFocusWindows": [
            {"label": row.get("label"), "start": row.get("start"), "rmsDbP50": row.get("rmsDbP50"), "silentChunkRatio": row.get("silentChunkRatio")}
            for row in focus
            if not row.get("audible")
        ][:12],
    }


def safety() -> dict[str, bool]:
    return {
        "writesResolve": False,
        "queuesRender": False,
        "downloadsExternalAssets": False,
        "modifiesSourceFootage": False,
        "modifiesSourceDrive": False,
    }


def build_report(package_dir: Path, args: argparse.Namespace) -> dict[str, Any]:
    package_dir = package_dir.expanduser().resolve()
    output = infer_output(package_dir, args.output)
    blueprint_path = infer_blueprint(package_dir, args.blueprint)
    blueprint = load_json(blueprint_path) or {}
    bgm_audio = load_json(package_dir / "bgm_audio_contract_audit.json") or {}
    bgm_musicality = load_json(package_dir / "bgm_musicality_contract_audit.json") or {}
    blockers: list[str] = []
    warnings: list[str] = []
    checks: list[dict[str, Any]] = []

    def add(name: str, passed: bool, evidence: Any, *, warning: bool = False) -> None:
        status = "passed" if passed else ("warning" if warning else "blocked")
        checks.append({"name": name, "status": status, "evidence": evidence})
        if status == "blocked":
            blockers.append(name)
        elif status == "warning":
            warnings.append(name)

    add("Final output exists", bool(output and output.exists()), {"output": str(output) if output else None})
    final_probe: dict[str, Any] = {}
    final_duration = 0.0
    if output and output.exists():
        final_probe = ffprobe_json(output)
        final_duration = duration_from_probe(final_probe)
    add("Final output has audio stream", bool(audio_streams(final_probe)), {"audioStreams": audio_streams(final_probe), "durationSeconds": final_duration})
    add("Resolve blueprint exists for focus-window discovery", bool(isinstance(blueprint, dict) and blueprint), {"blueprint": str(blueprint_path)})
    if not args.skip_upstream_contracts:
        add(
            "Upstream BGM audio contract passed",
            bgm_audio.get("status") in PASSED_AUDIO_STATUSES and not bgm_audio.get("blockers"),
            {"status": bgm_audio.get("status"), "blockers": bgm_audio.get("blockers"), "warnings": bgm_audio.get("warnings")},
        )
        add(
            "Upstream BGM musicality contract passed",
            bgm_musicality.get("status") == "passed" and not bgm_musicality.get("blockers"),
            {"status": bgm_musicality.get("status"), "blockers": bgm_musicality.get("blockers"), "warnings": bgm_musicality.get("warnings")},
        )

    windows: list[dict[str, Any]] = []
    if output and output.exists() and audio_streams(final_probe):
        requested = timeline_windows(final_duration, args) + focus_windows(blueprint if isinstance(blueprint, dict) else {}, final_duration, args)
        for window in requested:
            try:
                windows.append(analyze_window(output, window, args))
            except Exception as exc:
                windows.append({**window, "decodeFailed": True, "error": str(exc)})
    summary = summarize_windows(windows)
    summary.update(
        {
            "finalDurationSeconds": round(final_duration, 3),
            "thresholds": {
                "minTotalWindows": args.min_total_windows,
                "minFocusWindows": args.min_focus_windows,
                "minAudibleWindowRatio": args.min_audible_window_ratio,
                "minMusicLikeWindowRatio": args.min_music_like_window_ratio,
                "maxHumRiskWindowRatio": args.max_hum_risk_window_ratio,
                "minWindowRmsDb": args.min_window_rms_db,
                "maxMedianSingleBandDominance": args.max_median_single_band_dominance,
            },
        }
    )

    add(
        "Final mix has enough sampled windows",
        summary["sampleWindowCount"] >= args.min_total_windows,
        {"sampleWindowCount": summary["sampleWindowCount"], "minTotalWindows": args.min_total_windows},
    )
    add(
        "Final mix includes enough scenic/title/bridge focus windows",
        summary["focusWindowCount"] >= args.min_focus_windows,
        {"focusWindowCount": summary["focusWindowCount"], "minFocusWindows": args.min_focus_windows},
    )
    add(
        "Final mix is audible across the timeline",
        as_float(summary.get("audibleWindowRatio")) >= args.min_audible_window_ratio,
        {"audibleWindowRatio": summary.get("audibleWindowRatio"), "audibleWindowCount": summary.get("audibleWindowCount"), "sampleWindowCount": summary.get("sampleWindowCount")},
    )
    add(
        "Scenic/title/bridge focus windows are BGM-audible",
        summary["focusWindowCount"] >= args.min_focus_windows and summary["focusAudibleCount"] >= summary["focusWindowCount"],
        {"focusWindowCount": summary["focusWindowCount"], "focusAudibleCount": summary["focusAudibleCount"], "nonAudibleFocusWindows": summary["nonAudibleFocusWindows"]},
    )
    add(
        "Final mix keeps multi-band music texture",
        as_float(summary.get("musicLikeWindowRatio")) >= args.min_music_like_window_ratio
        and as_float(summary.get("medianSingleBandDominance"), 1.0) <= args.max_median_single_band_dominance,
        {
            "musicLikeWindowRatio": summary.get("musicLikeWindowRatio"),
            "musicLikeWindowCount": summary.get("musicLikeWindowCount"),
            "medianSingleBandDominance": summary.get("medianSingleBandDominance"),
        },
    )
    add(
        "Final mix is not hum/tone dominated",
        as_float(summary.get("humRiskWindowRatio"), 1.0) <= args.max_hum_risk_window_ratio,
        {"humRiskWindowRatio": summary.get("humRiskWindowRatio"), "humRiskWindows": summary.get("humRiskWindows")},
    )

    status = "blocked" if blockers else ("passed_with_warnings" if warnings else "passed")
    return {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "packageDir": str(package_dir),
        "finalOutput": str(output) if output else None,
        "blueprint": str(blueprint_path),
        "summary": summary,
        "checks": checks,
        "sampleWindows": windows[: args.max_reported_windows],
        "blockers": blockers,
        "warnings": warnings,
        "policy": {
            "requiresFinalMp4BgmAudible": True,
            "requiresFocusWindowsBgmAudible": True,
            "rejectsFinalHumToneCollapse": True,
            "requiresUpstreamBgmAudioAndMusicality": not args.skip_upstream_contracts,
        },
        "safety": safety(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit the final exported MP4 BGM mix for audibility, continuity, and hum/tone collapse.")
    parser.add_argument("--package-dir", required=True)
    parser.add_argument("--output")
    parser.add_argument("--blueprint")
    parser.add_argument("--sample-rate", type=int, default=11025)
    parser.add_argument("--timeline-sample-count", type=int, default=12)
    parser.add_argument("--window-seconds", type=float, default=5.0)
    parser.add_argument("--focus-window-seconds", type=float, default=4.0)
    parser.add_argument("--chunk-seconds", type=float, default=0.5)
    parser.add_argument("--max-focus-windows", type=int, default=18)
    parser.add_argument("--max-reported-windows", type=int, default=40)
    parser.add_argument("--dedupe-seconds", type=float, default=1.0)
    parser.add_argument("--min-total-windows", type=int, default=8)
    parser.add_argument("--min-focus-windows", type=int, default=3)
    parser.add_argument("--min-audible-window-ratio", type=float, default=0.85)
    parser.add_argument("--min-music-like-window-ratio", type=float, default=0.55)
    parser.add_argument("--max-hum-risk-window-ratio", type=float, default=0.20)
    parser.add_argument("--min-window-rms-db", type=float, default=-45.0)
    parser.add_argument("--silent-chunk-db", type=float, default=-52.0)
    parser.add_argument("--max-window-silent-chunk-ratio", type=float, default=0.45)
    parser.add_argument("--clip-peak-threshold", type=float, default=0.985)
    parser.add_argument("--min-band-relative-energy", type=float, default=0.08)
    parser.add_argument("--min-window-active-bands", type=int, default=4)
    parser.add_argument("--min-median-window-active-bands", type=float, default=3.0)
    parser.add_argument("--max-window-single-band-dominance", type=float, default=0.78)
    parser.add_argument("--max-median-single-band-dominance", type=float, default=0.74)
    parser.add_argument("--hum-single-band-dominance", type=float, default=0.86)
    parser.add_argument("--hum-median-single-band-dominance", type=float, default=0.78)
    parser.add_argument("--hum-max-active-bands", type=int, default=2)
    parser.add_argument("--hum-max-median-active-bands", type=float, default=2.0)
    parser.add_argument("--hum-max-dynamic-range-db", type=float, default=1.5)
    parser.add_argument("--skip-upstream-contracts", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        package_dir = Path(args.package_dir)
        report = build_report(package_dir, args)
        resolved_package = package_dir.expanduser().resolve()
        write_json(resolved_package / "final_bgm_mix_contract_audit.json", report)
        write_markdown(resolved_package / "final_bgm_mix_contract_audit.md", report)
    except Exception as exc:
        print(f"audit_final_bgm_mix_contract failed: {exc}", file=sys.stderr)
        return 1
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"], "warnings": report["warnings"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if report["status"] != "blocked" else 2


if __name__ == "__main__":
    raise SystemExit(main())

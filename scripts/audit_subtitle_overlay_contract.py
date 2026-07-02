#!/usr/bin/env python3
"""Audit that dense visible subtitles are materialized as title-safe V3 overlays."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any


TITLE_ZONE_ROLES = {
    "opening_city_aerial_title",
    "ending_city_aerial_title",
    "chapter_title_bridge",
    "place_card",
    "title_card",
}


def load_json(path: Path | None) -> Any | None:
    if not path or not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def to_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def to_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def is_package_local(path: Path, package_dir: Path) -> bool:
    try:
        path.resolve().relative_to(package_dir.resolve())
        return True
    except ValueError:
        return False


def find_manifest(package_dir: Path, explicit: str | None) -> Path | None:
    if explicit:
        path = Path(explicit).expanduser()
        return path.resolve() if path.exists() else path
    candidates = [
        package_dir / "subtitle_overlay_assets" / "segment_overlay_manifest.json",
        package_dir / "subtitle_overlay_assets" / "subtitles_overlay_manifest.json",
        package_dir / "subtitle_overlays_title_safe" / "segment_overlay_manifest.json",
        package_dir / "subtitle_overlays_title_safe" / "subtitles_overlay_manifest.json",
        package_dir / "subtitle_overlays_burned_in" / "segment_overlay_manifest.json",
        package_dir / "subtitle_overlays_burned_in" / "manifest.json",
        package_dir / "overlay_video_burnin" / "manifest.json",
    ]
    candidates.extend(
        path
        for path in sorted(package_dir.glob("*subtitle*overlay*/**/*manifest.json"))
        if "sample" not in path.name.lower()
    )
    seen: set[str] = set()
    for path in candidates:
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        if path.exists():
            return path.resolve()
    return None


def normalize_package_path(value: Any, package_dir: Path) -> Path:
    path = Path(str(value)).expanduser()
    return path if path.is_absolute() else package_dir / path


def overlay_paths_from_manifest(manifest: dict[str, Any], package_dir: Path) -> list[Path]:
    paths: list[Path] = []
    for key in ("overlayVideos", "overlayVideo", "overlayPath"):
        value = manifest.get(key)
        if isinstance(value, list):
            paths.extend(normalize_package_path(item, package_dir) for item in value if item)
        elif value:
            paths.append(normalize_package_path(value, package_dir))
    for key in ("segments", "clips", "items"):
        rows = manifest.get(key)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            for field in ("path", "overlayVideo", "sourcePath"):
                if row.get(field):
                    paths.append(normalize_package_path(row[field], package_dir))
                    break
    unique: dict[str, Path] = {}
    for path in paths:
        unique[str(path)] = path
    return list(unique.values())


def subtitle_overlay_clips(blueprint: dict[str, Any], track_index: int) -> list[dict[str, Any]]:
    clips = blueprint.get("clips") if isinstance(blueprint.get("clips"), list) else []
    out: list[dict[str, Any]] = []
    for clip in clips:
        if not isinstance(clip, dict):
            continue
        role = str(clip.get("role") or "")
        source = str(clip.get("sourcePath") or "")
        if role == "subtitle_overlay_video" or "subtitle" in source.lower() and "overlay" in source.lower():
            if to_int(clip.get("trackIndex"), track_index) == track_index:
                out.append(clip)
    return out


def title_zones(blueprint: dict[str, Any], padding: float) -> list[dict[str, Any]]:
    zones: list[dict[str, Any]] = []
    clips = blueprint.get("clips") if isinstance(blueprint.get("clips"), list) else []
    for clip in clips:
        if not isinstance(clip, dict) or str(clip.get("role") or "") not in TITLE_ZONE_ROLES:
            continue
        start = to_float(clip.get("timelineStartSeconds"), -1.0)
        end = to_float(clip.get("timelineEndSeconds"), -1.0)
        if end <= start:
            end = start + to_float(clip.get("durationSeconds"), 0.0)
        if start < 0 or end <= start:
            continue
        zones.append(
            {
                "role": clip.get("role"),
                "start": round(max(0.0, start - padding), 3),
                "end": round(end + padding, 3),
                "title": clip.get("titleText") or clip.get("cityTitle") or clip.get("place"),
            }
        )
    return sorted(zones, key=lambda item: (float(item["start"]), float(item["end"])))


def interval_overlap(a_start: float, a_end: float, b_start: float, b_end: float) -> float:
    return max(0.0, min(a_end, b_end) - max(a_start, b_start))


def title_overlaps(clips: list[dict[str, Any]], zones: list[dict[str, Any]], tolerance: float) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for clip in clips:
        start = to_float(clip.get("timelineStartSeconds"), -1.0)
        end = to_float(clip.get("timelineEndSeconds"), -1.0)
        if end <= start:
            end = start + to_float(clip.get("durationSeconds"), 0.0)
        if start < 0 or end <= start:
            continue
        for zone in zones:
            overlap = interval_overlap(start, end, float(zone["start"]), float(zone["end"]))
            if overlap > tolerance:
                rows.append(
                    {
                        "cueIndex": clip.get("subtitleCueIndex"),
                        "sourcePath": clip.get("sourcePath"),
                        "clipStart": round(start, 3),
                        "clipEnd": round(end, 3),
                        "zone": zone,
                        "overlapSeconds": round(overlap, 3),
                    }
                )
    return rows


def select_probe_paths(paths: list[Path], limit: int) -> list[Path]:
    existing = [path for path in paths if path.exists()]
    if limit <= 0 or len(existing) <= limit:
        return existing
    indexes = {0, len(existing) - 1}
    step = max(1, len(existing) // max(1, limit - 1))
    indexes.update(range(0, len(existing), step))
    selected = [existing[idx] for idx in sorted(indexes)[:limit]]
    if existing[len(existing) // 2] not in selected and len(selected) < limit:
        selected.append(existing[len(existing) // 2])
    return selected[:limit]


def ffprobe(path: Path) -> dict[str, Any]:
    binary = shutil.which("ffprobe")
    if not binary:
        return {"ok": False, "error": "ffprobe not found"}
    proc = subprocess.run(
        [
            binary,
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(path),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return {"ok": False, "error": (proc.stderr or proc.stdout).strip()[:500]}
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        return {"ok": False, "error": str(exc)}
    streams = data.get("streams") if isinstance(data.get("streams"), list) else []
    video_streams = [row for row in streams if isinstance(row, dict) and row.get("codec_type") == "video"]
    audio_streams = [row for row in streams if isinstance(row, dict) and row.get("codec_type") == "audio"]
    pix_fmts = [str(row.get("pix_fmt") or "") for row in video_streams]
    alpha_pix = any("argb" in fmt or "rgba" in fmt or "bgra" in fmt or "yuva" in fmt for fmt in pix_fmts)
    return {
        "ok": bool(video_streams),
        "path": str(path),
        "videoStreamCount": len(video_streams),
        "audioStreamCount": len(audio_streams),
        "pixFmts": pix_fmts,
        "hasAlphaPixelFormat": alpha_pix,
        "durationSeconds": to_float((data.get("format") or {}).get("duration"), 0.0) if isinstance(data.get("format"), dict) else 0.0,
    }


def visible_pixel_probe(path: Path, min_ratio: float) -> dict[str, Any]:
    binary = shutil.which("ffmpeg")
    if not binary:
        return {"ok": False, "path": str(path), "error": "ffmpeg not found"}
    proc = subprocess.run(
        [
            binary,
            "-v",
            "error",
            "-i",
            str(path),
            "-frames:v",
            "1",
            "-vf",
            "scale=320:-1,format=rgba",
            "-f",
            "rawvideo",
            "pipe:1",
        ],
        check=False,
        capture_output=True,
    )
    if proc.returncode != 0:
        return {"ok": False, "path": str(path), "error": proc.stderr.decode("utf-8", errors="ignore")[:500]}
    data = proc.stdout
    pixel_count = len(data) // 4
    if pixel_count <= 0:
        return {"ok": False, "path": str(path), "error": "no decoded RGBA pixels"}
    nontransparent = 0
    strong_alpha = 0
    for idx in range(3, pixel_count * 4, 4):
        alpha = data[idx]
        if alpha > 8:
            nontransparent += 1
        if alpha > 32:
            strong_alpha += 1
    ratio = nontransparent / pixel_count
    strong_ratio = strong_alpha / pixel_count
    return {
        "ok": ratio >= min_ratio,
        "path": str(path),
        "pixelCount": pixel_count,
        "nontransparentPixelCount": nontransparent,
        "nontransparentPixelRatio": round(ratio, 6),
        "strongAlphaPixelRatio": round(strong_ratio, 6),
        "minimumNontransparentPixelRatio": min_ratio,
    }


def add_check(checks: list[dict[str, Any]], requirement: str, passed: bool, evidence: dict[str, Any]) -> None:
    checks.append(
        {
            "requirement": requirement,
            "status": "passed" if passed else "blocked",
            "evidence": evidence,
        }
    )


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    package_dir = Path(args.package_dir).expanduser().resolve()
    manifest_path = find_manifest(package_dir, args.manifest)
    manifest = load_json(manifest_path) if manifest_path else None
    manifest = manifest if isinstance(manifest, dict) else {}
    blueprint_path = Path(args.blueprint).expanduser() if args.blueprint else package_dir / "resolve_timeline_blueprint.json"
    blueprint = load_json(blueprint_path) or {}
    blueprint = blueprint if isinstance(blueprint, dict) else {}
    subtitle_policy = manifest.get("subtitleTitlePolicy") if isinstance(manifest.get("subtitleTitlePolicy"), dict) else {}
    blueprint_policy = blueprint.get("subtitleDeliveryPolicy") if isinstance(blueprint.get("subtitleDeliveryPolicy"), dict) else {}
    blueprint_title_policy = (
        blueprint_policy.get("titleZoneSubtitlePolicy")
        if isinstance(blueprint_policy.get("titleZoneSubtitlePolicy"), dict)
        else {}
    )

    overlay_paths = overlay_paths_from_manifest(manifest, package_dir)
    existing_paths = [path for path in overlay_paths if path.exists()]
    local_paths = [path for path in existing_paths if is_package_local(path, package_dir)]
    missing_paths = [str(path) for path in overlay_paths if not path.exists()]
    rendered_cues = to_int(manifest.get("renderedCueCount") or manifest.get("selectedCueCount"))
    selected_cues = to_int(manifest.get("selectedCueCount") or rendered_cues)
    original_cues = to_int(manifest.get("cueCount") or subtitle_policy.get("originalCueCount") or rendered_cues)
    target_track = int(args.track_index)
    clips = subtitle_overlay_clips(blueprint, target_track)
    clip_paths = {str(normalize_package_path(clip.get("sourcePath"), package_dir)) for clip in clips if clip.get("sourcePath")}
    manifest_path_keys = {str(path) for path in overlay_paths}
    missing_blueprint_paths = sorted(manifest_path_keys - clip_paths)
    bad_audio_clips = [clip for clip in clips if clip.get("includeSourceAudio") is not False]
    wrong_track_clips = [
        clip
        for clip in (blueprint.get("clips") if isinstance(blueprint.get("clips"), list) else [])
        if isinstance(clip, dict)
        and clip.get("role") == "subtitle_overlay_video"
        and to_int(clip.get("trackIndex"), -1) != target_track
    ]
    zones = title_zones(blueprint, args.title_zone_padding_seconds)
    overlaps = title_overlaps(clips, zones, args.overlap_tolerance_seconds)
    probe_paths = select_probe_paths(existing_paths, args.max_probe_files)
    probes = [ffprobe(path) for path in probe_paths]
    ok_probes = [row for row in probes if row.get("ok")]
    alpha_probes = [row for row in ok_probes if row.get("hasAlphaPixelFormat")]
    audio_probe_count = sum(to_int(row.get("audioStreamCount")) for row in ok_probes)
    pixel_probes = [visible_pixel_probe(path, args.min_nontransparent_pixel_ratio) for path in probe_paths]
    visible_pixel_probes = [row for row in pixel_probes if row.get("ok")]
    min_pixel_ratio = min((to_float(row.get("nontransparentPixelRatio")) for row in pixel_probes), default=0.0)

    checks: list[dict[str, Any]] = []
    add_check(
        checks,
        "Subtitle overlay manifest exists and passed",
        bool(manifest_path and manifest_path.exists()) and manifest.get("status") == "passed",
        {"manifest": str(manifest_path) if manifest_path else None, "status": manifest.get("status")},
    )
    add_check(
        checks,
        "Overlay cue counts meet dense long-form targets",
        original_cues >= args.min_original_cues and selected_cues >= args.min_rendered_cues and rendered_cues >= args.min_rendered_cues,
        {
            "originalCueCount": original_cues,
            "selectedCueCount": selected_cues,
            "renderedCueCount": rendered_cues,
            "minimumOriginalCues": args.min_original_cues,
            "minimumRenderedCues": args.min_rendered_cues,
        },
    )
    add_check(
        checks,
        "Overlay assets exist, stay package-local, and match rendered cue count",
        bool(overlay_paths)
        and len(existing_paths) == len(overlay_paths)
        and len(local_paths) == len(existing_paths)
        and len(overlay_paths) >= rendered_cues >= args.min_rendered_cues
        and not missing_paths,
        {
            "overlayVideoCount": len(overlay_paths),
            "existingOverlayVideoCount": len(existing_paths),
            "packageLocalOverlayVideoCount": len(local_paths),
            "missingPaths": missing_paths[:20],
        },
    )
    add_check(
        checks,
        "Probe sample proves overlay videos are alpha-capable video-only files",
        bool(probe_paths) and len(ok_probes) == len(probe_paths) and len(alpha_probes) == len(probe_paths) and audio_probe_count == 0,
        {
            "probedFileCount": len(probe_paths),
            "okProbeCount": len(ok_probes),
            "alphaProbeCount": len(alpha_probes),
            "audioStreamCount": audio_probe_count,
            "probes": probes,
        },
    )
    add_check(
        checks,
        "Probe sample proves overlay frames contain visible subtitle pixels",
        bool(probe_paths) and len(visible_pixel_probes) == len(probe_paths),
        {
            "probedFileCount": len(probe_paths),
            "visiblePixelProbeCount": len(visible_pixel_probes),
            "minimumObservedNontransparentPixelRatio": round(min_pixel_ratio, 6),
            "requiredNontransparentPixelRatio": args.min_nontransparent_pixel_ratio,
            "pixelProbes": pixel_probes,
        },
    )
    title_policy_mode = str(subtitle_policy.get("mode") or "").lower()
    blueprint_title_policy_mode = str(blueprint_title_policy.get("mode") or "").lower()
    title_policy_ok = args.allow_title_zone_subtitles or (
        title_policy_mode == "avoid_title_zones"
        and blueprint_title_policy_mode == "avoid_title_zones"
        and bool(zones)
        and not overlaps
    )
    add_check(
        checks,
        "Subtitle overlay is intentionally suppressed or trimmed during title zones",
        title_policy_ok,
        {
            "manifestTitlePolicyMode": title_policy_mode,
            "blueprintTitlePolicyMode": blueprint_title_policy_mode,
            "titleZoneCount": len(zones),
            "overlapCount": len(overlaps),
            "overlaps": overlaps[:20],
            "allowTitleZoneSubtitles": args.allow_title_zone_subtitles,
        },
    )
    add_check(
        checks,
        "Resolve blueprint carries subtitle overlays on V3 with source audio disabled",
        blueprint_policy.get("mode") == "resolve_overlay_video"
        and to_int(blueprint_policy.get("overlayTrack")) == target_track
        and to_int(blueprint_policy.get("overlayClipCount")) >= args.min_rendered_cues
        and len(clips) >= args.min_rendered_cues
        and not wrong_track_clips
        and not bad_audio_clips
        and not missing_blueprint_paths,
        {
            "blueprint": str(blueprint_path),
            "blueprintExists": blueprint_path.exists(),
            "subtitleDeliveryPolicy": blueprint_policy,
            "overlayClipCountOnTrack": len(clips),
            "wrongTrackClipCount": len(wrong_track_clips),
            "badAudioClipCount": len(bad_audio_clips),
            "missingBlueprintPathCount": len(missing_blueprint_paths),
            "missingBlueprintPaths": missing_blueprint_paths[:20],
        },
    )

    blocked = [row for row in checks if row["status"] == "blocked"]
    summary = {
        "manifest": str(manifest_path) if manifest_path else None,
        "manifestStatus": manifest.get("status"),
        "originalCueCount": original_cues,
        "selectedCueCount": selected_cues,
        "renderedCueCount": rendered_cues,
        "overlayVideoCount": len(overlay_paths),
        "existingOverlayVideoCount": len(existing_paths),
        "packageLocalOverlayVideoCount": len(local_paths),
        "probedFileCount": len(probe_paths),
        "okProbeCount": len(ok_probes),
        "alphaProbeCount": len(alpha_probes),
        "audioStreamCount": audio_probe_count,
        "visiblePixelProbeCount": len(visible_pixel_probes),
        "minimumObservedNontransparentPixelRatio": round(min_pixel_ratio, 6),
        "requiredNontransparentPixelRatio": args.min_nontransparent_pixel_ratio,
        "titlePolicyMode": title_policy_mode,
        "blueprintTitlePolicyMode": blueprint_title_policy_mode,
        "titleZoneCount": len(zones),
        "subtitleTitleOverlapCount": len(overlaps),
        "blueprintMode": blueprint_policy.get("mode"),
        "blueprintOverlayTrack": blueprint_policy.get("overlayTrack"),
        "blueprintOverlayClipCount": blueprint_policy.get("overlayClipCount"),
        "blueprintOverlayClipCountOnTrack": len(clips),
        "wrongTrackClipCount": len(wrong_track_clips),
        "badAudioClipCount": len(bad_audio_clips),
        "missingBlueprintPathCount": len(missing_blueprint_paths),
        "minimumOriginalCues": args.min_original_cues,
        "minimumRenderedCues": args.min_rendered_cues,
    }
    return {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": "blocked" if blocked else "passed",
        "packageDir": str(package_dir),
        "summary": summary,
        "checks": checks,
        "blockers": [row["requirement"] for row in blocked],
    }


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    lines = [
        "# Subtitle Overlay Contract Audit",
        "",
        f"Status: `{report['status']}`",
        f"Package: `{report['packageDir']}`",
        f"Manifest: `{summary.get('manifest')}`",
        "",
        "## Summary",
    ]
    for key in (
        "originalCueCount",
        "selectedCueCount",
        "renderedCueCount",
        "overlayVideoCount",
        "blueprintOverlayClipCountOnTrack",
        "titleZoneCount",
        "subtitleTitleOverlapCount",
        "probedFileCount",
        "alphaProbeCount",
        "visiblePixelProbeCount",
        "minimumObservedNontransparentPixelRatio",
    ):
        lines.append(f"- {key}: `{summary.get(key)}`")
    lines.extend(["", "## Checks"])
    for row in report.get("checks", []):
        lines.append(f"- `{row['status']}` {row['requirement']}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit visible subtitle overlay materialization and title-zone safety.")
    parser.add_argument("--package-dir", required=True)
    parser.add_argument("--manifest")
    parser.add_argument("--blueprint")
    parser.add_argument("--track-index", type=int, default=3)
    parser.add_argument("--min-rendered-cues", type=int, default=80)
    parser.add_argument("--min-original-cues", type=int, default=90)
    parser.add_argument("--max-probe-files", type=int, default=12)
    parser.add_argument("--min-nontransparent-pixel-ratio", type=float, default=0.0005)
    parser.add_argument("--title-zone-padding-seconds", type=float, default=0.25)
    parser.add_argument("--overlap-tolerance-seconds", type=float, default=0.04)
    parser.add_argument("--allow-title-zone-subtitles", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    package_dir = Path(args.package_dir).expanduser().resolve()
    write_json(package_dir / "subtitle_overlay_contract_audit.json", report)
    write_markdown(package_dir / "subtitle_overlay_contract_audit.md", report)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(json.dumps({"status": report["status"], "blockers": report["blockers"]}, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

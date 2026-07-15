#!/usr/bin/env python3
"""Build a Jianying-native draft from an explicit edit specification."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import plistlib
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


ENGINE_PACKAGE = "pyJianYingDraft"
VERIFIED_ENGINE_VERSION = "0.3.0"
DEFAULT_APP_PATH = Path("/Applications/VideoFusion-macOS.app")
DEFAULT_NEW_VERSION = "139.0.0"
SRT_TIMING_RE = re.compile(
    r"(?P<start>\d{2}:\d{2}:\d{2}[,.]\d{3})\s*-->\s*(?P<end>\d{2}:\d{2}:\d{2}[,.]\d{3})"
)


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def as_float(value: Any, default: float | None = None) -> float | None:
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def seconds_text(value: float) -> str:
    return f"{float(value):.6f}s"


def run_ffprobe(path: Path) -> dict[str, Any]:
    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=index,codec_type,codec_name,width,height,avg_frame_rate",
        "-of",
        "json",
        str(path),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return {"passed": False, "command": command, "error": str(exc)}
    try:
        payload = json.loads(result.stdout) if result.stdout.strip() else {}
    except json.JSONDecodeError:
        payload = {}
    duration = as_float((payload.get("format") or {}).get("duration"), 0.0) or 0.0
    return {
        "passed": result.returncode == 0 and duration > 0,
        "command": command,
        "returncode": result.returncode,
        "durationSeconds": duration,
        "streams": payload.get("streams") or [],
        "stderr": result.stderr.strip()[:2000],
    }


def installed_app_version(app_path: Path) -> str | None:
    info_path = app_path / "Contents" / "Info.plist"
    if not info_path.exists():
        return None
    try:
        payload = plistlib.loads(info_path.read_bytes())
    except Exception:  # noqa: BLE001
        return None
    return str(payload.get("CFBundleShortVersionString") or payload.get("CFBundleVersion") or "") or None


def load_engine(allow_unverified: bool) -> tuple[Any, str]:
    try:
        import pyJianYingDraft as draft  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "pyJianYingDraft is not installed. Run this script with the isolated Jianying runtime prepared by "
            "prepare_capcut_jianying_tooling_bootstrap.py."
        ) from exc
    version = importlib.metadata.version(ENGINE_PACKAGE)
    if version != VERIFIED_ENGINE_VERSION and not allow_unverified:
        raise RuntimeError(
            f"Unverified {ENGINE_PACKAGE} version {version}; expected {VERIFIED_ENGINE_VERSION}. "
            "Pass --allow-unverified-engine only after a fresh native-draft roundtrip test."
        )
    return draft, version


def enum_value(enum_type: Any, name: str, field: str) -> Any:
    text = str(name or "").strip()
    if not text:
        raise ValueError(f"{field} name is empty")
    try:
        return enum_type.from_name(text)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Unknown {field}: {text}") from exc


def native_asset(
    enum_type: Any,
    name: str,
    field: str,
    *,
    allow_vip_assets: bool,
    audit_rows: list[dict[str, Any]],
) -> Any:
    member = enum_value(enum_type, name, field)
    meta = member.value
    resolved_name = str(getattr(meta, "name", None) or getattr(meta, "title", None) or name)
    row = {
        "type": field,
        "requestedName": str(name),
        "resolvedName": resolved_name,
        "isVip": bool(getattr(meta, "is_vip", False)),
        "resourceId": str(getattr(meta, "resource_id", "") or ""),
    }
    audit_rows.append(row)
    if row["isVip"] and not allow_vip_assets:
        raise ValueError(
            f"VIP {field} '{resolved_name}' is blocked by the free-delivery policy. "
            "Choose a free native asset or pass --allow-vip-assets only when the editor account entitlement is known."
        )
    return member


def source_path(row: dict[str, Any], field: str = "path") -> Path:
    value = row.get(field)
    if not value:
        raise ValueError(f"Missing {field}")
    path = Path(str(value)).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def unique_copy(source: Path, target_dir: Path, prefix: str) -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    clean_name = re.sub(r"[^A-Za-z0-9._-]+", "_", source.name).strip("_") or "media"
    target = target_dir / f"{prefix}_{clean_name}"
    suffix = 2
    while target.exists():
        target = target_dir / f"{prefix}_{suffix}_{clean_name}"
        suffix += 1
    shutil.copy2(source, target)
    return target


def parse_srt(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    text = path.read_text(encoding="utf-8", errors="ignore")
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        timing = next((SRT_TIMING_RE.search(line) for line in lines if "-->" in line), None)
        body = [line for line in lines if "-->" not in line and not line.isdigit()]
        caption = " ".join(body).strip()
        if not caption:
            continue
        rows.append(
            {
                "index": len(rows) + 1,
                "start": timing.group("start").replace(",", ".") if timing else None,
                "end": timing.group("end").replace(",", ".") if timing else None,
                "text": caption,
            }
        )
    return rows


def collect_track_names(spec: dict[str, Any]) -> dict[str, list[str]]:
    names: dict[str, list[str]] = {"audio": [], "video": [], "effect": [], "filter": [], "text": []}

    def add(kind: str, name: str) -> None:
        if name not in names[kind]:
            names[kind].append(name)

    for row in spec.get("clips") or []:
        if isinstance(row, dict):
            add("video", str(row.get("track") or "main_video"))
    for row in spec.get("audio") or []:
        if isinstance(row, dict):
            add("audio", str(row.get("track") or "bgm"))
    for row in spec.get("timelineEffects") or []:
        if isinstance(row, dict):
            add("effect", str(row.get("track") or "timeline_effects"))
    subtitle = spec.get("subtitles") if isinstance(spec.get("subtitles"), dict) else {}
    if subtitle.get("path"):
        add("text", str(subtitle.get("track") or "viewer_subtitles"))
    return names


def resolve_media(
    source: Path,
    *,
    media_mode: str,
    media_dir: Path,
    prefix: str,
    copied: list[dict[str, Any]],
) -> Path:
    if media_mode == "reference":
        return source
    target = unique_copy(source, media_dir, prefix)
    copied.append(
        {
            "source": str(source),
            "path": str(target),
            "sizeBytes": target.stat().st_size,
        }
    )
    return target


def add_video_clip(
    draft: Any,
    script: Any,
    row: dict[str, Any],
    index: int,
    target_start: float,
    resolved_path: Path,
    *,
    allow_vip_assets: bool,
    native_asset_audit: list[dict[str, Any]],
) -> dict[str, Any]:
    probe = run_ffprobe(resolved_path)
    if not probe.get("passed"):
        raise ValueError(f"ffprobe rejected video {resolved_path}: {probe.get('stderr') or probe.get('error')}")
    source_start = as_float(row.get("sourceStartSeconds"), 0.0) or 0.0
    available = max(0.0, float(probe["durationSeconds"]) - source_start)
    duration = as_float(row.get("durationSeconds"), available) or 0.0
    if duration <= 0 or duration > available + 0.05:
        raise ValueError(
            f"clip {index} duration {duration:.3f}s is outside available source range {available:.3f}s"
        )
    volume = as_float(row.get("volume"), 1.0)
    segment = draft.VideoSegment(
        str(resolved_path),
        draft.trange(seconds_text(target_start), seconds_text(duration)),
        source_timerange=draft.trange(seconds_text(source_start), seconds_text(duration)),
        volume=float(volume if volume is not None else 1.0),
        clip_settings=draft.ClipSettings(
            alpha=float(as_float(row.get("alpha"), 1.0) or 1.0),
            rotation=float(as_float(row.get("rotation"), 0.0) or 0.0),
            scale_x=float(as_float(row.get("scaleX"), 1.0) or 1.0),
            scale_y=float(as_float(row.get("scaleY"), 1.0) or 1.0),
            transform_x=float(as_float(row.get("transformX"), 0.0) or 0.0),
            transform_y=float(as_float(row.get("transformY"), 0.0) or 0.0),
        ),
    )

    transitions: list[dict[str, Any]] = []
    transition = row.get("transitionAfter") if isinstance(row.get("transitionAfter"), dict) else None
    if transition:
        transition_name = str(transition.get("name") or "").strip()
        transition_duration = as_float(transition.get("durationSeconds"), 0.4) or 0.4
        segment.add_transition(
            native_asset(
                draft.TransitionType,
                transition_name,
                "transition",
                allow_vip_assets=allow_vip_assets,
                audit_rows=native_asset_audit,
            ),
            duration=seconds_text(transition_duration),
        )
        transitions.append({"name": transition_name, "durationSeconds": transition_duration})

    effects: list[dict[str, Any]] = []
    for effect in row.get("effects") or []:
        if not isinstance(effect, dict):
            continue
        name = str(effect.get("name") or "").strip()
        params = effect.get("params") if isinstance(effect.get("params"), list) else None
        segment.add_effect(
            native_asset(
                draft.VideoSceneEffectType,
                name,
                "video effect",
                allow_vip_assets=allow_vip_assets,
                audit_rows=native_asset_audit,
            ),
            params,
        )
        effects.append({"name": name, "params": params})

    filters: list[dict[str, Any]] = []
    for filter_row in row.get("filters") or []:
        if not isinstance(filter_row, dict):
            continue
        name = str(filter_row.get("name") or "").strip()
        intensity = as_float(filter_row.get("intensity"), 100.0) or 100.0
        segment.add_filter(
            native_asset(
                draft.FilterType,
                name,
                "filter",
                allow_vip_assets=allow_vip_assets,
                audit_rows=native_asset_audit,
            ),
            intensity=float(intensity),
        )
        filters.append({"name": name, "intensity": intensity})

    animations: list[dict[str, Any]] = []
    animation_types = {
        "intro": draft.IntroType,
        "outro": draft.OutroType,
        "group": draft.GroupAnimationType,
    }
    for animation in row.get("animations") or []:
        if not isinstance(animation, dict):
            continue
        kind = str(animation.get("kind") or "intro").lower()
        enum_type = animation_types.get(kind)
        if enum_type is None:
            raise ValueError(f"Unknown animation kind: {kind}")
        name = str(animation.get("name") or "").strip()
        duration_value = as_float(animation.get("durationSeconds"))
        segment.add_animation(
            native_asset(
                enum_type,
                name,
                f"{kind} animation",
                allow_vip_assets=allow_vip_assets,
                audit_rows=native_asset_audit,
            ),
            duration=seconds_text(duration_value) if duration_value else None,
        )
        animations.append({"kind": kind, "name": name, "durationSeconds": duration_value})

    script.add_segment(segment, str(row.get("track") or "main_video"))
    return {
        "index": index,
        "source": str(row.get("path")),
        "resolvedPath": str(resolved_path),
        "track": str(row.get("track") or "main_video"),
        "timelineStartSeconds": target_start,
        "sourceStartSeconds": source_start,
        "durationSeconds": duration,
        "timelineEndSeconds": target_start + duration,
        "probe": probe,
        "transitions": transitions,
        "effects": effects,
        "filters": filters,
        "animations": animations,
    }


def apply_macos_compatibility(
    project_dir: Path,
    *,
    app_version: str,
    new_version: str,
    material_size: int,
) -> dict[str, Any]:
    content_path = project_dir / "draft_content.json"
    meta_path = project_dir / "draft_meta_info.json"
    content = load_json(content_path)
    meta = load_json(meta_path)
    draft_id = str(meta.get("draft_id") or content.get("id") or "")
    if not draft_id:
        raise ValueError("Draft metadata has no draft_id")
    platform = {
        "os": "mac",
        "app_id": 3704,
        "app_version": app_version,
        "app_source": "lv",
    }
    content["id"] = draft_id
    content["new_version"] = new_version
    content["platform"] = platform
    content["last_modified_platform"] = platform
    content["render_index_track_mode_on"] = True
    content["path"] = ""
    serialized = json.dumps(content, ensure_ascii=False, separators=(",", ":"))
    wrapper_files = ("draft_info.json", "template-2.tmp", "template.tmp", "draft_info.json.bak")
    for name in wrapper_files:
        (project_dir / name).write_text(serialized, encoding="utf-8")
    meta["draft_new_version"] = new_version
    meta["tm_duration"] = int(content.get("duration") or 0)
    meta["draft_timeline_materials_size_"] = int(material_size)
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return {
        "applied": True,
        "draftIdMatchesMetadata": content.get("id") == meta.get("draft_id"),
        "appVersion": app_version,
        "newVersion": new_version,
        "wrapperFiles": [str(project_dir / name) for name in wrapper_files],
        "durationUs": int(content.get("duration") or 0),
    }


def material_reference_audit(content: dict[str, Any]) -> dict[str, Any]:
    materials = content.get("materials") if isinstance(content.get("materials"), dict) else {}
    material_ids = {
        str(row.get("id"))
        for rows in materials.values()
        if isinstance(rows, list)
        for row in rows
        if isinstance(row, dict) and row.get("id")
    }
    missing_primary: list[dict[str, Any]] = []
    missing_extra: list[dict[str, Any]] = []
    ignored_text_extra: list[dict[str, Any]] = []
    segment_count = 0
    for track in content.get("tracks") or []:
        if not isinstance(track, dict):
            continue
        for segment in track.get("segments") or []:
            if not isinstance(segment, dict):
                continue
            segment_count += 1
            primary = segment.get("material_id")
            if primary and str(primary) not in material_ids:
                missing_primary.append(
                    {"track": track.get("name"), "segment": segment.get("id"), "materialId": primary}
                )
            for ref in segment.get("extra_material_refs") or []:
                if not ref or str(ref) in material_ids:
                    continue
                row = {"track": track.get("name"), "segment": segment.get("id"), "materialId": ref}
                # pyJianYingDraft 0.3.0 emits an unregistered default speed ref for SRT text
                # segments. Jianying 10.9 accepts and normalizes it during the first save.
                if track.get("type") == "text" and primary and str(primary) in material_ids:
                    ignored_text_extra.append(row)
                else:
                    missing_extra.append(row)
    return {
        "segmentCount": segment_count,
        "materialIdCount": len(material_ids),
        "missingPrimaryMaterialReferences": missing_primary,
        "missingExtraMaterialReferences": missing_extra,
        "ignoredPyJianYingTextSpeedReferences": ignored_text_extra,
        "allRequiredMaterialReferencesResolve": not missing_primary and not missing_extra,
    }


def build_tts_job(spec: dict[str, Any], project_dir: Path, subtitle_path: Path | None) -> dict[str, Any]:
    tts_spec = spec.get("tts") if isinstance(spec.get("tts"), dict) else {}
    enabled = bool(tts_spec.get("enabled", False))
    captions = parse_srt(subtitle_path) if enabled and subtitle_path else []
    job = {
        "schemaVersion": 1,
        "status": "pending_jianying_in_app_tts" if enabled else "disabled",
        "provider": "jianying_in_app",
        "sourceType": "srt" if subtitle_path else None,
        "sourcePath": str(subtitle_path) if subtitle_path else None,
        "voicePolicy": str(tts_spec.get("voicePolicy") or "natural_warm_travel_narration"),
        "preferredVoice": tts_spec.get("preferredVoice"),
        "freeVoiceFallbacks": tts_spec.get("freeVoiceFallbacks")
        or ["沉稳男声", "女生", "解说小帅", "男生", "台湾小哥", "广告男声"],
        "allowVipVoice": bool(tts_spec.get("allowVipVoice", False)),
        "entitlementPolicy": "allow_vip" if tts_spec.get("allowVipVoice") else "free_only",
        "segments": captions,
        "ttsGeneratedInApp": False,
        "ttsAudioAuditioned": False,
        "requiresGuiReadback": enabled,
        "forbiddenClaimUntilProof": "Jianying TTS generated",
    }
    write_json(project_dir / "codex_jianying_tts_job.json", job)
    return job


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Jianying Native Draft Build",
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
        lines.extend(["", "## Blockers", *[f"- {item}" for item in report["blockers"]]])
    if report["warnings"]:
        lines.extend(["", "## Warnings", *[f"- {item}" for item in report["warnings"]]])
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_draft(args: argparse.Namespace) -> dict[str, Any]:
    draft, engine_version = load_engine(args.allow_unverified_engine)
    spec_path = Path(args.spec).expanduser().resolve()
    spec = load_json(spec_path)
    if not isinstance(spec, dict):
        raise ValueError("Edit specification must be a JSON object")
    draft_root = Path(args.draft_root).expanduser().resolve()
    draft_root.mkdir(parents=True, exist_ok=True)
    draft_name = str(args.draft_name or spec.get("draftName") or "").strip()
    if not draft_name or draft_name in {".", ".."} or "/" in draft_name:
        raise ValueError("A safe draftName is required")

    canvas = spec.get("canvas") if isinstance(spec.get("canvas"), dict) else {}
    width = int(as_float(canvas.get("width"), 3840) or 3840)
    height = int(as_float(canvas.get("height"), 2160) or 2160)
    fps = int(as_float(canvas.get("fps"), 60) or 60)
    clips = [row for row in (spec.get("clips") or []) if isinstance(row, dict)]
    if not clips:
        raise ValueError("At least one video clip is required")

    folder = draft.DraftFolder(str(draft_root))
    script = folder.create_draft(draft_name, width, height, fps=fps, allow_replace=args.replace)
    project_dir = draft_root / draft_name
    media_dir = project_dir / "Resources" / "CodexMedia"
    copied: list[dict[str, Any]] = []
    track_names = collect_track_names(spec)
    track_types = {
        "audio": draft.TrackType.audio,
        "video": draft.TrackType.video,
        "effect": draft.TrackType.effect,
        "filter": draft.TrackType.filter,
        "text": draft.TrackType.text,
    }
    track_specs = [
        draft.TrackSpec(track_types[kind], name)
        for kind in ("audio", "video", "effect", "filter", "text")
        for name in track_names[kind]
    ]
    script.append_tracks(track_specs)

    clip_reports: list[dict[str, Any]] = []
    native_asset_audit: list[dict[str, Any]] = []
    sequential_cursor = 0.0
    for index, row in enumerate(clips, start=1):
        original = source_path(row)
        resolved = resolve_media(
            original,
            media_mode=args.media_mode,
            media_dir=media_dir,
            prefix=f"video_{index:04d}",
            copied=copied,
        )
        target_start = as_float(row.get("timelineStartSeconds"), sequential_cursor) or 0.0
        report = add_video_clip(
            draft,
            script,
            row,
            index,
            target_start,
            resolved,
            allow_vip_assets=args.allow_vip_assets,
            native_asset_audit=native_asset_audit,
        )
        clip_reports.append(report)
        sequential_cursor = max(sequential_cursor, float(report["timelineEndSeconds"]))

    audio_reports: list[dict[str, Any]] = []
    for index, row in enumerate((spec.get("audio") or []), start=1):
        if not isinstance(row, dict):
            continue
        original = source_path(row)
        resolved = resolve_media(
            original,
            media_mode=args.media_mode,
            media_dir=media_dir,
            prefix=f"audio_{index:04d}",
            copied=copied,
        )
        probe = run_ffprobe(resolved)
        if not probe.get("passed"):
            raise ValueError(f"ffprobe rejected audio {resolved}")
        start = as_float(row.get("timelineStartSeconds"), 0.0) or 0.0
        source_start = as_float(row.get("sourceStartSeconds"), 0.0) or 0.0
        available = max(0.0, float(probe["durationSeconds"]) - source_start)
        duration = as_float(row.get("durationSeconds"), min(available, sequential_cursor - start)) or available
        if duration <= 0 or duration > available + 0.05:
            raise ValueError(f"audio {index} duration is outside its source range")
        segment = draft.AudioSegment(
            str(resolved),
            draft.trange(seconds_text(start), seconds_text(duration)),
            source_timerange=draft.trange(seconds_text(source_start), seconds_text(duration)),
            volume=float(as_float(row.get("volume"), 0.35) or 0.35),
        )
        fade_in = as_float(row.get("fadeInSeconds"), 0.0) or 0.0
        fade_out = as_float(row.get("fadeOutSeconds"), 0.0) or 0.0
        if fade_in or fade_out:
            segment.add_fade(seconds_text(fade_in), seconds_text(fade_out))
        track = str(row.get("track") or "bgm")
        script.add_segment(segment, track)
        audio_reports.append(
            {
                "index": index,
                "source": str(original),
                "resolvedPath": str(resolved),
                "track": track,
                "timelineStartSeconds": start,
                "durationSeconds": duration,
                "role": str(row.get("role") or "bgm"),
                "probe": probe,
            }
        )

    timeline_effect_reports: list[dict[str, Any]] = []
    for index, row in enumerate((spec.get("timelineEffects") or []), start=1):
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        start = as_float(row.get("timelineStartSeconds"), 0.0) or 0.0
        duration = as_float(row.get("durationSeconds"), 0.3) or 0.3
        params = row.get("params") if isinstance(row.get("params"), list) else None
        track = str(row.get("track") or "timeline_effects")
        script.add_effect(
            native_asset(
                draft.VideoSceneEffectType,
                name,
                "timeline video effect",
                allow_vip_assets=args.allow_vip_assets,
                audit_rows=native_asset_audit,
            ),
            draft.trange(seconds_text(start), seconds_text(duration)),
            track,
            params=params,
        )
        timeline_effect_reports.append(
            {"index": index, "name": name, "track": track, "timelineStartSeconds": start, "durationSeconds": duration, "params": params}
        )

    subtitle_path: Path | None = None
    subtitle_report: dict[str, Any] | None = None
    subtitle = spec.get("subtitles") if isinstance(spec.get("subtitles"), dict) else {}
    if subtitle.get("path"):
        original_subtitle = source_path(subtitle)
        subtitle_path = resolve_media(
            original_subtitle,
            media_mode=args.media_mode,
            media_dir=media_dir,
            prefix="subtitles",
            copied=copied,
        )
        style = subtitle.get("style") if isinstance(subtitle.get("style"), dict) else {}
        track = str(subtitle.get("track") or "viewer_subtitles")
        script.import_srt(
            str(subtitle_path),
            track,
            time_offset=seconds_text(as_float(subtitle.get("timeOffsetSeconds"), 0.0) or 0.0),
            text_style=draft.TextStyle(
                size=float(as_float(style.get("size"), 7.5) or 7.5),
                bold=bool(style.get("bold", True)),
                color=tuple(style.get("color") or [1.0, 1.0, 1.0]),
                auto_wrapping=bool(style.get("autoWrapping", True)),
                max_line_width=float(as_float(style.get("maxLineWidth"), 0.76) or 0.76),
            ),
            clip_settings=draft.ClipSettings(
                transform_x=float(as_float(style.get("transformX"), 0.0) or 0.0),
                transform_y=float(as_float(style.get("transformY"), -0.74) or -0.74),
            ),
        )
        subtitle_report = {
            "source": str(original_subtitle),
            "resolvedPath": str(subtitle_path),
            "track": track,
            "captionCount": len(parse_srt(subtitle_path)),
        }

    script.save()
    material_size = sum(int(row.get("sizeBytes") or 0) for row in copied)
    app_version = args.app_version or installed_app_version(Path(args.app_path).expanduser().resolve()) or "10.9.0"
    compatibility = apply_macos_compatibility(
        project_dir,
        app_version=app_version,
        new_version=args.new_version,
        material_size=material_size,
    )
    tts_job = build_tts_job(spec, project_dir, subtitle_path)

    content = load_json(project_dir / "draft_info.json")
    ref_audit = material_reference_audit(content)
    materials = content.get("materials") if isinstance(content.get("materials"), dict) else {}
    transition_count = len(materials.get("transitions") or [])
    effect_count = len(materials.get("video_effects") or [])
    filter_count = sum(1 for row in (materials.get("effects") or []) if isinstance(row, dict) and row.get("type") == "filter")
    expected_transition_count = sum(len(row.get("transitions") or []) for row in clip_reports)
    expected_effect_count = sum(len(row.get("effects") or []) for row in clip_reports) + len(timeline_effect_reports)
    expected_filter_count = sum(len(row.get("filters") or []) for row in clip_reports)
    blockers: list[str] = []
    if not ref_audit["allRequiredMaterialReferencesResolve"]:
        blockers.append("Generated draft contains unresolved material references")
    if transition_count != expected_transition_count:
        blockers.append(f"Transition material count {transition_count} does not match requested {expected_transition_count}")
    if effect_count != expected_effect_count:
        blockers.append(f"Video effect count {effect_count} does not match requested {expected_effect_count}")
    if filter_count != expected_filter_count:
        blockers.append(f"Filter count {filter_count} does not match requested {expected_filter_count}")
    warnings: list[str] = []
    if args.media_mode == "reference":
        warnings.append("Referenced media may require Jianying file-access approval or relinking on macOS")
    if tts_job["status"] == "pending_jianying_in_app_tts":
        warnings.append("Jianying in-app TTS is prepared but not yet generated or auditioned")
    vip_assets = [row for row in native_asset_audit if row["isVip"]]
    if vip_assets:
        warnings.append(
            f"Draft contains {len(vip_assets)} VIP native assets and may require an entitled Jianying account to export"
        )

    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": "ready_for_jianying_gui_roundtrip" if not blockers else "blocked_invalid_native_draft",
        "schemaVersion": 1,
        "specPath": str(spec_path),
        "draftRoot": str(draft_root),
        "projectDir": str(project_dir),
        "draftName": draft_name,
        "engine": {"package": ENGINE_PACKAGE, "version": engine_version, "verifiedVersion": VERIFIED_ENGINE_VERSION},
        "canvas": {"width": width, "height": height, "fps": fps},
        "summary": {
            "videoClipCount": len(clip_reports),
            "audioClipCount": len(audio_reports),
            "subtitleCount": int((subtitle_report or {}).get("captionCount") or 0),
            "nativeTransitionCount": transition_count,
            "nativeVideoEffectCount": effect_count,
            "nativeFilterCount": filter_count,
            "timelineEffectCount": len(timeline_effect_reports),
            "trackCount": len(content.get("tracks") or []),
            "durationUs": int(content.get("duration") or 0),
            "mediaMode": args.media_mode,
            "copiedAssetCount": len(copied),
            "copiedAssetBytes": material_size,
            "allMaterialReferencesResolve": ref_audit["allRequiredMaterialReferencesResolve"],
            "macosCompatibilityWrapperApplied": compatibility["applied"],
            "nativeAssetCount": len(native_asset_audit),
            "nativeVipAssetCount": len(vip_assets),
            "freeDeliveryPolicyEnforced": not args.allow_vip_assets,
            "ttsStatus": tts_job["status"],
            "claimsTtsGenerated": False,
            "claimsFinalExport": False,
        },
        "clips": clip_reports,
        "audio": audio_reports,
        "timelineEffects": timeline_effect_reports,
        "nativeAssetEntitlements": native_asset_audit,
        "subtitles": subtitle_report,
        "ttsJob": tts_job,
        "copiedAssets": copied,
        "compatibility": compatibility,
        "materialReferenceAudit": ref_audit,
        "blockers": blockers,
        "warnings": warnings,
        "safety": {
            "modifiesSourceMedia": False,
            "copiesSourceMedia": args.media_mode == "copy",
            "writesOnlySelectedDraftRoot": True,
            "launchesJianying": False,
            "generatesJianyingTts": False,
            "queuesExport": False,
            "allowsVipNativeAssets": args.allow_vip_assets,
            "claimsJianyingTtsOrExport": False,
        },
    }
    write_json(project_dir / "codex_native_draft_build.json", report)
    write_markdown(project_dir / "codex_native_draft_build.md", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a Jianying-native draft from an explicit JSON edit specification.")
    parser.add_argument("--spec", required=True)
    parser.add_argument("--draft-root", required=True)
    parser.add_argument("--draft-name")
    parser.add_argument("--media-mode", choices=("reference", "copy"), default="reference")
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--app-path", default=str(DEFAULT_APP_PATH))
    parser.add_argument("--app-version")
    parser.add_argument("--new-version", default=DEFAULT_NEW_VERSION)
    parser.add_argument("--allow-unverified-engine", action="store_true")
    parser.add_argument("--allow-vip-assets", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        report = build_draft(args)
    except Exception as exc:  # noqa: BLE001
        payload = {"status": "blocked_native_draft_build_failed", "error": str(exc), "errorType": type(exc).__name__}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 2
    payload = report if args.json else {
        "status": report["status"],
        "summary": report["summary"],
        "projectDir": report["projectDir"],
        "blockers": report["blockers"],
        "warnings": report["warnings"],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["blockers"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

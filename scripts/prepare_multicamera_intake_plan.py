#!/usr/bin/env python3
"""Classify mixed travel cameras and plan synchronized editorial roles."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any


DRONE_TERMS = (
    "dji mini",
    "mini3",
    "mini4",
    "mini5",
    "mavic",
    "avata",
    "phantom",
    "inspire",
    "matrice",
    "dvtm_mini",
    "dvtm_mavic",
    "dvtm_avata",
    "model_name:fc",
)
ACTION_TERMS = (
    "osmoaction",
    "osmo action",
    "dvtm_ac",
    "model_name:ac",
    "action 2",
    "action 3",
    "action 4",
    "action 5",
    "gopro",
    "hero10",
    "hero11",
    "hero12",
    "hero13",
    "insta360",
    "ace pro",
)
PHONE_TERMS = (
    "iphone",
    "apple",
    "pixel",
    "samsung",
    "xiaomi",
    "redmi",
    "huawei",
    "honor",
    "oppo",
    "vivo",
    "oneplus",
    "realme",
)
DUAL_TERMS = ("dual", "multicam", "multi-cam", "front+rear", "front_rear", "pip", "同步双拍", "双拍")
CAMERA_TERMS = ("sony", "canon", "nikon", "fujifilm", "panasonic", "lumix", "leica")
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".mts", ".m2ts", ".avi", ".mkv"}


def load_json(path: Path | None) -> Any | None:
    if not path or not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def clean(value: Any, limit: int = 800) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def media_duration(row: dict[str, Any]) -> float:
    for key in ("durationSeconds", "duration", "sourceDurationSeconds"):
        value = as_float(row.get(key))
        if value > 0:
            return value
    probe = row.get("probe") if isinstance(row.get("probe"), dict) else {}
    fmt = probe.get("format") if isinstance(probe.get("format"), dict) else {}
    return max(0.0, as_float(fmt.get("duration")))


def non_thumbnail_video_stream_count(row: dict[str, Any], metadata: dict[str, Any]) -> int:
    explicit = metadata.get("VideoStreamCount") or metadata.get("videoStreamCount")
    if explicit is not None:
        return max(0, int(as_float(explicit)))
    probe = row.get("probe") if isinstance(row.get("probe"), dict) else {}
    streams = probe.get("streams") if isinstance(probe.get("streams"), list) else []
    count = 0
    for stream in streams:
        if not isinstance(stream, dict) or stream.get("codec_type") != "video":
            continue
        if str(stream.get("codec_name") or "").lower() == "mjpeg":
            continue
        count += 1
    return count or 1


def metadata_blob(row: dict[str, Any], metadata: dict[str, Any]) -> str:
    values = [
        row.get("name"),
        row.get("path"),
        row.get("folder"),
        row.get("mediaType"),
        row.get("cameraModel"),
        row.get("deviceModel"),
    ]
    for key in (
        "Encoder",
        "Category",
        "Model",
        "CameraModelName",
        "DeviceModelName",
        "Make",
        "OriginalFilePath",
        "HandlerDescription",
    ):
        values.append(metadata.get(key))
    return " ".join(clean(value) for value in values if value).lower()


def has_term(blob: str, terms: tuple[str, ...]) -> bool:
    return any(term in blob for term in terms)


def device_identity(row: dict[str, Any], metadata: dict[str, Any]) -> dict[str, Any]:
    blob = metadata_blob(row, metadata)
    encoder = clean(metadata.get("Encoder") or row.get("encoder"))
    category = clean(metadata.get("Category") or row.get("category"))
    model = clean(
        metadata.get("CameraModelName")
        or metadata.get("DeviceModelName")
        or metadata.get("Model")
        or encoder
        or row.get("cameraModel")
    )
    evidence: list[str] = []
    confidence = "low"
    family = "unknown_camera"

    if has_term(blob, ACTION_TERMS):
        family = "action_camera"
        confidence = "high"
        evidence.append("embedded_action_camera_model")
    elif has_term(blob, DRONE_TERMS):
        family = "drone"
        confidence = "high"
        evidence.append("embedded_drone_model")
    elif has_term(blob, PHONE_TERMS):
        family = "phone"
        confidence = "high" if model else "medium"
        evidence.append("phone_make_or_model")
    elif has_term(blob, CAMERA_TERMS):
        family = "interchangeable_lens_camera"
        confidence = "high" if model else "medium"
        evidence.append("camera_make_or_model")
    else:
        declared = clean(row.get("mediaType")).lower()
        if declared == "phone_video":
            family = "phone"
            confidence = "medium"
            evidence.append("media_index_phone_hint")
        elif declared == "drone_video":
            family = "drone"
            confidence = "low"
            evidence.append("media_index_drone_hint_without_model")
        elif "dji_" in blob:
            family = "dji_camera_unresolved"
            confidence = "low"
            evidence.append("dji_filename_is_ambiguous")

    stream_count = non_thumbnail_video_stream_count(row, metadata)
    dual_signal = stream_count >= 2 or has_term(blob, DUAL_TERMS)
    if dual_signal:
        evidence.append("dual_capture_or_multiple_primary_video_streams")

    if family == "drone":
        editorial_role = "aerial_opening_establishing_title_chapter_bridge_and_ending_aftertaste"
        source_audio_policy = "mute_source_audio_under_bgm"
    elif family == "action_camera":
        editorial_role = "embodied_route_motion_pov_and_transition_energy"
        source_audio_policy = "mute_by_default_in_bgm_only_mode; audition_ambience_separately"
    elif family == "phone":
        editorial_role = "human_reaction_detail_dialogue_and_designed_vertical_or_dual_insert"
        source_audio_policy = "mute_by_default_in_bgm_only_mode; retain_only_approved_story_ambience"
    elif family == "interchangeable_lens_camera":
        editorial_role = "hero_detail_portrait_and_destination_payoff"
        source_audio_policy = "mute_by_default_in_bgm_only_mode"
    else:
        editorial_role = "manual_camera_role_review_before_first_assembly"
        source_audio_policy = "mute_until_reviewed"

    return {
        "deviceFamily": family,
        "deviceModel": model or "unknown",
        "deviceEncoder": encoder,
        "deviceCategory": category,
        "deviceConfidence": confidence,
        "deviceEvidence": evidence,
        "primaryVideoStreamCount": stream_count,
        "isDualCapture": bool(dual_signal),
        "cameraEditorialRole": editorial_role,
        "sourceAudioPolicy": source_audio_policy,
    }


def parse_timestamp(value: Any) -> datetime | None:
    text = clean(value, 120)
    if not text:
        return None
    normalized = text.replace("Z", "+00:00")
    for candidate in (normalized, normalized.replace(" ", "T", 1)):
        try:
            parsed = datetime.fromisoformat(candidate)
            return parsed.replace(tzinfo=None)
        except ValueError:
            pass
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y%m%d%H%M%S"):
        try:
            return datetime.strptime(text[:19] if ":" in fmt or "-" in fmt else text[:14], fmt)
        except ValueError:
            pass
    return None


def capture_time(row: dict[str, Any], metadata: dict[str, Any]) -> tuple[datetime | None, str]:
    name = str(row.get("name") or Path(str(row.get("path") or "")).name)
    match = re.search(r"(?:DJI_|VID_|VIDEO_)?(20\d{12})", name, flags=re.IGNORECASE)
    if match:
        parsed = parse_timestamp(match.group(1))
        if parsed:
            return parsed, "filename_local_timestamp"
    for source, value in (
        ("row_metadata_time", row.get("metadataTime")),
        ("row_created", row.get("created")),
        ("embedded_create_date", metadata.get("CreateDate")),
        ("embedded_media_create_date", metadata.get("MediaCreateDate")),
        ("row_modified", row.get("modified")),
    ):
        parsed = parse_timestamp(value)
        if parsed:
            return parsed, source
    return None, "missing"


def exiftool_metadata(paths: list[Path]) -> tuple[dict[str, dict[str, Any]], str | None]:
    executable = shutil.which("exiftool")
    if not executable:
        return {}, "exiftool_not_installed"
    metadata: dict[str, dict[str, Any]] = {}
    error: str | None = None
    keys = [
        "-Encoder",
        "-Category",
        "-Model",
        "-CameraModelName",
        "-DeviceModelName",
        "-Make",
        "-OriginalFilePath",
        "-CreateDate",
        "-MediaCreateDate",
        "-HandlerDescription",
    ]
    for offset in range(0, len(paths), 80):
        chunk = paths[offset : offset + 80]
        proc = subprocess.run(
            [executable, "-j", *keys, *(str(path) for path in chunk)],
            check=False,
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            error = clean(proc.stderr or proc.stdout)
            continue
        try:
            rows = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            error = f"exiftool_json_parse_failed: {exc}"
            continue
        for row in rows if isinstance(rows, list) else []:
            if isinstance(row, dict) and row.get("SourceFile"):
                metadata[str(Path(str(row["SourceFile"])).expanduser().resolve())] = row
    return metadata, error


def build_capture_groups(rows: list[dict[str, Any]], tolerance_seconds: float) -> list[dict[str, Any]]:
    timed = [row for row in rows if row.get("captureDateTime")]
    timed.sort(key=lambda row: str(row.get("captureDateTime")))
    groups: list[list[dict[str, Any]]] = []
    for row in timed:
        start = parse_timestamp(row.get("captureDateTime"))
        if not start:
            continue
        duration = media_duration(row)
        end = start + timedelta(seconds=max(0.1, duration))
        placed = False
        for group in reversed(groups[-12:]):
            group_starts = [parse_timestamp(item.get("captureDateTime")) for item in group]
            group_starts = [item for item in group_starts if item]
            if not group_starts:
                continue
            first = min(group_starts)
            if abs((start - first).total_seconds()) > max(tolerance_seconds, 30.0):
                continue
            overlaps = False
            for existing in group:
                existing_start = parse_timestamp(existing.get("captureDateTime"))
                if not existing_start:
                    continue
                existing_end = existing_start + timedelta(seconds=max(0.1, media_duration(existing)))
                if min(end, existing_end) >= max(start, existing_start) - timedelta(seconds=tolerance_seconds):
                    overlaps = True
                    break
            families = {str(item.get("deviceFamily")) for item in group}
            different_camera = str(row.get("deviceFamily")) not in families
            dual_signal = bool(row.get("isDualCapture") or any(item.get("isDualCapture") for item in group))
            if overlaps and (different_camera or dual_signal):
                group.append(row)
                placed = True
                break
        if not placed:
            groups.append([row])

    output: list[dict[str, Any]] = []
    group_index = 0
    for group in groups:
        families = sorted({str(row.get("deviceFamily")) for row in group})
        if len(group) < 2 and not any(row.get("isDualCapture") for row in group):
            continue
        if len(families) < 2 and not any(row.get("isDualCapture") for row in group):
            continue
        group_index += 1
        group_id = f"sync_group_{group_index:04d}"
        for row in group:
            row["synchronizedGroupId"] = group_id
        output.append(
            {
                "groupId": group_id,
                "captureDateTime": min(str(row.get("captureDateTime")) for row in group),
                "sourceCount": len(group),
                "deviceFamilies": families,
                "containsDualCapture": any(row.get("isDualCapture") for row in group),
                "sourcePaths": [row.get("sourcePath") for row in group],
                "editPolicy": {
                    "synchronizeBy": "embedded_or_filename_capture_time_then_waveform_if_audio_exists",
                    "primaryAngleRule": "choose the clearest story action, not a fixed camera hierarchy",
                    "alternateAngleRule": "use the second angle for reaction, action continuity, or jump-cut repair",
                    "doNotStackRule": "do not show redundant angles simultaneously unless the dual-view composition is intentional",
                    "resolveTracks": {"primary": "V1", "alternate": "V2", "bgm": "A3"},
                },
            }
        )
    return output


def build_plan_from_rows(
    rows: list[dict[str, Any]],
    *,
    metadata_by_path: dict[str, dict[str, Any]] | None = None,
    tolerance_seconds: float = 6.0,
    project_dir: Path | None = None,
    metadata_probe_error: str | None = None,
) -> dict[str, Any]:
    metadata_by_path = metadata_by_path or {}
    classified: list[dict[str, Any]] = []
    for index, row in enumerate(rows, 1):
        path_text = str(row.get("path") or row.get("sourcePath") or "")
        resolved = str(Path(path_text).expanduser().resolve()) if path_text else ""
        metadata = metadata_by_path.get(resolved) or metadata_by_path.get(path_text) or (
            row.get("deviceMetadata") if isinstance(row.get("deviceMetadata"), dict) else {}
        )
        identity = device_identity(row, metadata)
        timestamp, timestamp_source = capture_time(row, metadata)
        classified.append(
            {
                "rowIndex": index,
                "fileId": row.get("fileId") or row.get("id") or "",
                "sourcePath": path_text,
                "sourceName": row.get("name") or (Path(path_text).name if path_text else ""),
                "durationSeconds": round(media_duration(row), 3),
                "captureDateTime": timestamp.isoformat(timespec="seconds") if timestamp else None,
                "captureTimeSource": timestamp_source,
                "synchronizedGroupId": None,
                **identity,
                "sourceReadOnly": True,
            }
        )

    groups = build_capture_groups(classified, tolerance_seconds)
    counts = Counter(str(row.get("deviceFamily")) for row in classified)
    unknown = sum(1 for row in classified if str(row.get("deviceFamily")) in {"unknown_camera", "dji_camera_unresolved"})
    high_confidence = sum(1 for row in classified if row.get("deviceConfidence") == "high")
    dual_count = sum(1 for row in classified if row.get("isDualCapture"))
    status = "ready_with_multicamera_intake_plan" if classified and unknown == 0 else (
        "needs_camera_identity_review" if classified else "blocked_missing_video_rows"
    )
    return {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "projectDir": str(project_dir) if project_dir else None,
        "summary": {
            "sourceVideoCount": len(classified),
            "deviceFamilyCounts": dict(counts),
            "droneClipCount": counts.get("drone", 0),
            "actionCameraClipCount": counts.get("action_camera", 0),
            "phoneClipCount": counts.get("phone", 0),
            "dualCaptureClipCount": dual_count,
            "synchronizedGroupCount": len(groups),
            "highConfidenceDeviceCount": high_confidence,
            "unknownDeviceCount": unknown,
            "allDjiFilesDisambiguatedByEmbeddedModel": bool(
                classified
                and all(
                    row.get("deviceFamily") not in {"dji_camera_unresolved", "unknown_camera"}
                    for row in classified
                    if "dji_" in str(row.get("sourceName") or "").lower()
                )
            ),
        },
        "policy": {
            "embeddedModelBeatsFilename": True,
            "djiFilenameAloneNeverProvesDrone": True,
            "dronePreferredForOpeningChapterBridgeAndEnding": True,
            "actionCameraPreferredForEmbodiedMotion": True,
            "phonePreferredForHumanDetailAndDualView": True,
            "synchronizeAnglesBeforeSelectingPrimary": True,
            "sourceMediaReadOnly": True,
            "resolveDefaultFinish": True,
        },
        "metadataProbe": {
            "exiftoolAvailable": bool(shutil.which("exiftool")),
            "error": metadata_probe_error,
        },
        "captureGroups": groups,
        "sourceRows": classified,
        "blockers": [] if classified else ["No video rows were available for multi-camera classification."],
        "warnings": (["Some camera identities remain unresolved and must not be guessed from a DJI filename."] if unknown else []),
        "safety": {
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
            "writesResolve": False,
            "externalCloudCalls": False,
        },
    }


def write_markdown(path: Path, plan: dict[str, Any]) -> None:
    lines = [
        "# Multi-Camera Intake Plan",
        "",
        f"Status: `{plan['status']}`",
        "",
        "## Summary",
        "",
        "```json",
        json.dumps(plan["summary"], ensure_ascii=False, indent=2),
        "```",
        "",
        "## Camera Roles",
        "",
        "- Drone: opening, clean title background, chapter establishing, route-gap bridge, and ending aftertaste.",
        "- Action camera: embodied movement, POV, transport, walking, and motivated transition energy.",
        "- Phone/dual capture: people, reactions, details, dialogue context, and designed multi-angle inserts.",
        "- DJI filenames are ambiguous; embedded model metadata decides Action versus drone.",
        "",
        "## Synchronized Groups",
        "",
    ]
    if plan.get("captureGroups"):
        for group in plan["captureGroups"]:
            lines.append(
                f"- `{group['groupId']}`: {group['sourceCount']} sources, {', '.join(group['deviceFamilies'])}, "
                f"start `{group['captureDateTime']}`"
            )
    else:
        lines.append("- No cross-camera overlap group was proven from current metadata.")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def media_rows_from_index(path: Path) -> list[dict[str, Any]]:
    payload = load_json(path) or {}
    rows = payload.get("files") if isinstance(payload.get("files"), list) else payload.get("videos")
    rows = rows if isinstance(rows, list) else []
    return [
        row
        for row in rows
        if isinstance(row, dict)
        and (row.get("kind") in {None, "video"})
        and str(row.get("path") or row.get("sourcePath") or "").lower().endswith(tuple(VIDEO_EXTENSIONS))
    ]


def build_plan(args: argparse.Namespace) -> dict[str, Any]:
    project_dir = Path(args.project_dir).expanduser().resolve() if args.project_dir else None
    media_index = Path(args.media_index).expanduser().resolve() if args.media_index else (
        project_dir / "media_index.json" if project_dir else None
    )
    if not media_index:
        raise SystemExit("Provide --project-dir or --media-index.")
    rows = media_rows_from_index(media_index)
    existing_paths = [
        Path(str(row.get("path") or row.get("sourcePath"))).expanduser().resolve()
        for row in rows
        if Path(str(row.get("path") or row.get("sourcePath") or "")).expanduser().exists()
    ]
    metadata, metadata_error = ({}, "metadata_probe_disabled") if args.no_exiftool else exiftool_metadata(existing_paths)
    return build_plan_from_rows(
        rows,
        metadata_by_path=metadata,
        tolerance_seconds=args.sync_tolerance_seconds,
        project_dir=project_dir,
        metadata_probe_error=metadata_error,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Classify phone, Action, drone, dual-capture, and camera footage.")
    parser.add_argument("--project-dir")
    parser.add_argument("--media-index")
    parser.add_argument("--output-dir")
    parser.add_argument("--sync-tolerance-seconds", type=float, default=6.0)
    parser.add_argument("--no-exiftool", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    plan = build_plan(args)
    project_dir = Path(args.project_dir).expanduser().resolve() if args.project_dir else None
    output_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else (
        project_dir / "multicamera_intake_plan" if project_dir else Path.cwd() / "multicamera_intake_plan"
    )
    write_json(output_dir / "multicamera_intake_plan.json", plan)
    write_markdown(output_dir / "multicamera_intake_plan.md", plan)
    payload = plan if args.json else {"status": plan["status"], "summary": plan["summary"], "warnings": plan["warnings"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if str(plan["status"]).startswith("blocked") else 0


if __name__ == "__main__":
    raise SystemExit(main())

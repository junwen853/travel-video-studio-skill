#!/usr/bin/env python3
"""Create a long-form travel-video delivery package from VideoClaw artifacts."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from build_asset_ledger import aerial_items, bgm_items, font_items, write_markdown as write_ledger_markdown
from enrich_resolve_blueprint import apply_enrichment_to_blueprint, build_enrichment
from prepare_asset_sourcing_packet import build_packet as build_asset_sourcing_packet
from prepare_asset_sourcing_packet import write_packet_outputs as write_asset_sourcing_packet_outputs
from audience_text_policy import audience_safe_lines, clean_audience_text, is_audience_safe_text
from project_discovery import default_app_dir, discover_project_path


DEFAULT_APP_DIR = default_app_dir()
DEFAULT_TARGET_MINUTES = 20.0


def load_json(path: Path | None) -> Any:
    if not path:
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"_error": str(exc)}


def latest(paths: list[Path]) -> Path | None:
    existing = [p for p in paths if p.exists()]
    if not existing:
        return None
    return max(existing, key=lambda p: p.stat().st_mtime)


def discover_project(path: Path, project_name: str | None) -> Path:
    return discover_project_path(path, project_name)


def clean_text(text: Any, fallback: str = "unknown") -> str:
    if text is None:
        return fallback
    value = str(text).strip()
    return value or fallback


def artifact_paths(project_dir: Path) -> dict[str, Path | None]:
    return {
        "project": latest(list(project_dir.glob("project.json"))),
        "mediaIndex": latest(list(project_dir.glob("media_index.json"))),
        "videoLocationMap": latest(list(project_dir.glob("video_location_map.json"))),
        "routeTimeline": latest(list(project_dir.glob("route_timeline.json"))),
        "confirmedRoute": latest(list(project_dir.glob("confirmed_route_timeline.json"))),
        "pipeline": latest(list(project_dir.glob("latest_location_route_pipeline.json"))),
    }


def choose_route(paths: dict[str, Path | None]) -> tuple[str, dict[str, Any] | None, list[str]]:
    warnings: list[str] = []
    route_path = paths.get("routeTimeline")
    confirmed_path = paths.get("confirmedRoute")
    route = load_json(route_path)
    confirmed = load_json(confirmed_path)
    if isinstance(confirmed, dict) and confirmed_path and route_path:
        if confirmed_path.stat().st_mtime >= route_path.stat().st_mtime:
            return "confirmed_route_timeline.json", confirmed, warnings
        warnings.append("confirmed_route_timeline.json is older than route_timeline.json; using automatic route for draft package.")
    if isinstance(confirmed, dict) and confirmed_path and not route_path:
        return "confirmed_route_timeline.json", confirmed, warnings
    if isinstance(route, dict):
        return "route_timeline.json", route, warnings
    warnings.append("No route timeline found; creating a placeholder package.")
    return "none", None, warnings


def media_files(media_index: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not isinstance(media_index, dict):
        return []
    files = media_index.get("files", [])
    return [f for f in files if isinstance(f, dict) and f.get("kind") == "video" and f.get("path")]


def apply_source_exclusions(project_dir: Path, media_index: dict[str, Any] | None) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    if not isinstance(media_index, dict):
        return media_index, []
    payload = load_json(project_dir / "source_exclusions.json")
    if not isinstance(payload, dict):
        return media_index, []
    active = [item for item in payload.get("items") or [] if item.get("active", True)]
    excluded_paths = {str(item.get("path")) for item in active if item.get("path")}
    excluded_ids = {str(item.get("fileId")) for item in active if item.get("fileId")}
    excluded = []
    kept = []
    for item in media_index.get("files") or []:
        if str(item.get("path")) in excluded_paths or str(item.get("fileId")) in excluded_ids:
            excluded.append(item)
        else:
            kept.append(item)
    filtered = dict(media_index)
    filtered["files"] = kept
    summary = dict(filtered.get("summary") or {})
    summary["videoCount"] = sum(1 for item in kept if item.get("kind") == "video")
    summary["excludedVideoCount"] = len(excluded)
    filtered["summary"] = summary
    return filtered, excluded


def load_footage_select_plan(project_dir: Path) -> dict[str, Any]:
    path = project_dir / "footage_select_plan" / "footage_select_plan.json"
    if not path.exists():
        return {}
    data = load_json(path)
    return data if isinstance(data, dict) else {}


def load_multicamera_intake_plan(project_dir: Path) -> dict[str, Any]:
    path = project_dir / "multicamera_intake_plan" / "multicamera_intake_plan.json"
    if not path.exists():
        return {}
    data = load_json(path)
    return data if isinstance(data, dict) else {}


def load_capture_plan(project_dir: Path, directory: str, filename: str) -> dict[str, Any]:
    path = project_dir / directory / filename
    if not path.exists():
        return {}
    data = load_json(path)
    return data if isinstance(data, dict) else {}


def footage_selection_lookup(plan: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows = plan.get("selectionRows") if isinstance(plan.get("selectionRows"), list) else []
    lookup: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        for key in ("sourcePath", "sourceName", "fileId"):
            value = str(row.get(key) or "")
            if value:
                lookup[value] = row
    return lookup


def selection_row_for_media(media: dict[str, Any], lookup: dict[str, dict[str, Any]]) -> dict[str, Any]:
    path = str(media.get("path") or "")
    name = str(media.get("name") or (Path(path).name if path else ""))
    file_id = str(media.get("fileId") or "")
    return lookup.get(path) or lookup.get(name) or lookup.get(file_id) or {}


def plan_row_lookup(plan: dict[str, Any], row_key: str = "clipRows") -> dict[str, dict[str, Any]]:
    lookup: dict[str, dict[str, Any]] = {}
    rows = plan.get(row_key) if isinstance(plan.get(row_key), list) else []
    for row in rows:
        if not isinstance(row, dict):
            continue
        for key in ("sourcePath", "sourceName", "fileId"):
            value = str(row.get(key) or "")
            if value:
                lookup[value] = row
    return lookup


def plan_row_for_media(media: dict[str, Any], lookup: dict[str, dict[str, Any]]) -> dict[str, Any]:
    path = str(media.get("path") or "")
    name = str(media.get("name") or (Path(path).name if path else ""))
    file_id = str(media.get("fileId") or "")
    return lookup.get(path) or lookup.get(name) or lookup.get(file_id) or {}


def apply_capture_plans_to_chapters(
    chapters: list[dict[str, Any]],
    dashboard_plan: dict[str, Any],
    sync_sound_plan: dict[str, Any],
) -> dict[str, Any]:
    dashboard_lookup = plan_row_lookup(dashboard_plan)
    sync_lookup = plan_row_lookup(sync_sound_plan)
    annotated_count = 0
    reframe_count = 0
    speech_count = 0
    for chapter in chapters:
        annotated_media = []
        for media in chapter.get("media") or []:
            if not isinstance(media, dict):
                continue
            annotated = dict(media)
            dashboard = plan_row_for_media(annotated, dashboard_lookup)
            sync = plan_row_for_media(annotated, sync_lookup)
            if dashboard.get("dashboardObstructionDetected"):
                annotated.update(
                    {
                        "dashboardObstructionDetected": True,
                        "dashboardCropBottomFraction": dashboard.get("cropBottomFraction"),
                        "dashboardReframeConfidence": dashboard.get("confidence"),
                        "resolveTransform": dashboard.get("resolveTransform") or {},
                        "resolveTransformReferenceHeight": dashboard.get("resolveTransformReferenceHeight") or 2160,
                    }
                )
                reframe_count += 1
            speech_segments = [row for row in sync.get("speechSegments") or [] if isinstance(row, dict)]
            timing_proved = bool(sync.get("transcriptTimingAvailable") or sync.get("transcriptSidecar"))
            if speech_segments:
                annotated.update(
                    {
                        "speechCandidateDetected": bool(sync.get("speechCandidateDetected")),
                        "speechSegments": speech_segments,
                        "authenticSpeechAutoKeep": timing_proved,
                        "authenticSpeechReviewRequired": not timing_proved,
                        "captionReviewRequired": bool(sync.get("captionReviewRequired")),
                    }
                )
                speech_count += 1
            if dashboard or sync:
                annotated_count += 1
            annotated_media.append(annotated)
        chapter["media"] = annotated_media
    return {
        "annotatedMediaCount": annotated_count,
        "dashboardReframeMediaCount": reframe_count,
        "speechCandidateMediaCount": speech_count,
        "generatedVoiceoverAllowed": False,
    }


def annotate_media_from_selection(media: dict[str, Any], selection: dict[str, Any]) -> dict[str, Any]:
    annotated = dict(media)
    for key in (
        "selectionScore",
        "selectionTier",
        "creatorFunction",
        "deviceFamily",
        "deviceModel",
        "deviceConfidence",
        "cameraEditorialRole",
        "isDualCapture",
        "synchronizedGroupId",
        "sourceAudioPolicy",
    ):
        if key in selection:
            annotated[key] = selection.get(key)
    return annotated


def balanced_camera_order(media_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Open with one aerial when available, then alternate grounded camera families."""
    buckets: dict[str, list[dict[str, Any]]] = {"drone": [], "action_camera": [], "phone": [], "other": []}
    for media in media_rows:
        family = str(media.get("deviceFamily") or "other")
        buckets[family if family in buckets else "other"].append(media)
    ordered: list[dict[str, Any]] = []
    if buckets["drone"]:
        ordered.append(buckets["drone"].pop(0))
    pattern = ("action_camera", "phone", "other", "action_camera", "phone", "drone")
    while any(buckets.values()):
        added = False
        for family in pattern:
            if buckets[family]:
                ordered.append(buckets[family].pop(0))
                added = True
        if not added:
            break
    return ordered


def apply_footage_selection_to_chapters(chapters: list[dict[str, Any]], plan: dict[str, Any]) -> dict[str, Any]:
    if not plan:
        return {"status": "not_available", "usedForSorting": False}
    lookup = footage_selection_lookup(plan)
    tier_rank = {
        "hero_candidate": 0,
        "main_story_candidate": 1,
        "texture_bridge_candidate": 2,
        "utility_context": 3,
        "repair_before_use": 4,
        "reject_or_review": 5,
        "reject_excluded": 6,
    }
    sorted_chapters = 0
    dropped_from_first_choice = 0
    candidate_count = 0
    for chapter in chapters:
        media_rows = [row for row in chapter.get("media", []) if isinstance(row, dict)]
        if not media_rows:
            continue
        annotated = [
            (annotate_media_from_selection(media, selection_row_for_media(media, lookup)), selection_row_for_media(media, lookup))
            for media in media_rows
        ]
        preferred = [
            media
            for media, select in annotated
            if str(select.get("selectionTier") or "") not in {"reject_excluded", "reject_or_review", "repair_before_use"}
        ]
        if preferred:
            dropped_from_first_choice += len(media_rows) - len(preferred)
            media_rows = preferred
        review_holds = [
            {
                "sourceName": select.get("sourceName") or media.get("name"),
                "sourcePath": select.get("sourcePath") or media.get("path"),
                "selectionTier": select.get("selectionTier"),
                "selectionScore": select.get("selectionScore"),
                "reason": "Full-duration highlight review is required before final rejection.",
            }
            for media, select in annotated
            if str(select.get("selectionTier") or "") == "reject_or_review"
        ]
        def key(media: dict[str, Any]) -> tuple[int, int, str]:
            select = selection_row_for_media(media, lookup)
            tier = str(select.get("selectionTier") or "utility_context")
            score = int(select.get("selectionScore") or 0)
            name = str(media.get("name") or media.get("path") or "")
            return (tier_rank.get(tier, 9), -score, name)
        media_rows = balanced_camera_order(sorted(media_rows, key=key))
        candidate_count += sum(
            1
            for media in media_rows
            if selection_row_for_media(media, lookup).get("selectionTier")
            in {"hero_candidate", "main_story_candidate", "texture_bridge_candidate"}
        )
        chapter["media"] = media_rows
        chapter["footageSelection"] = {
            "usedForSorting": True,
            "sourceRows": len(annotated),
            "firstChoiceRows": len(media_rows),
            "droppedFromFirstChoice": len(annotated) - len(media_rows),
            "reviewHoldRows": review_holds,
            "reviewHoldRowsRemainRecoverable": True,
            "provisionalSelectionOnly": bool(review_holds),
            "topSelectionRows": [
                {
                    "sourceName": selection_row_for_media(media, lookup).get("sourceName") or media.get("name"),
                    "selectionTier": selection_row_for_media(media, lookup).get("selectionTier"),
                    "selectionScore": selection_row_for_media(media, lookup).get("selectionScore"),
                    "deviceFamily": media.get("deviceFamily"),
                    "cameraEditorialRole": media.get("cameraEditorialRole"),
                }
                for media in media_rows[:5]
            ],
        }
        sorted_chapters += 1
    return {
        "status": "used_for_first_assembly_sort",
        "usedForSorting": bool(sorted_chapters),
        "planStatus": plan.get("status"),
        "sortedChapterCount": sorted_chapters,
        "candidateRowsUsed": candidate_count,
        "droppedFromFirstChoice": dropped_from_first_choice,
        "summary": plan.get("summary") if isinstance(plan.get("summary"), dict) else {},
    }


def route_chapters(route: dict[str, Any] | None, media_index: dict[str, Any] | None) -> list[dict[str, Any]]:
    id_to_media = {f.get("fileId"): f for f in media_files(media_index)}
    path_to_media = {f.get("path"): f for f in media_files(media_index)}
    chapters = route.get("chapters") if isinstance(route, dict) else []
    out = []
    for idx, ch in enumerate(chapters or [], 1):
        if not isinstance(ch, dict):
            continue
        place = clean_text(ch.get("place") or ch.get("chapter"), f"Chapter {idx}")
        chapter_media = []
        for vid in ch.get("videos", []) or []:
            media = id_to_media.get(vid)
            if media:
                chapter_media.append(media)
        for path in ch.get("videoPaths", []) or []:
            media = path_to_media.get(path)
            if media and media not in chapter_media:
                chapter_media.append(media)
        out.append(
            {
                "index": idx,
                "chapter": clean_text(ch.get("chapter"), place),
                "place": place,
                "city": clean_text(ch.get("city"), ""),
                "country": clean_text(ch.get("country"), ""),
                "confidence": ch.get("confidence"),
                "confidenceLevel": clean_text(ch.get("confidenceLevel"), ""),
                "videoCount": len(ch.get("videos", []) or chapter_media),
                "isTransit": bool(ch.get("isTransit")),
                "needsHumanReview": bool(ch.get("needsHumanReview")) or clean_text(place).lower().startswith("unknown"),
                "markedDoNotCut": bool(ch.get("markedDoNotCut")),
                "media": chapter_media,
            }
        )
    if not out and media_index:
        videos = media_files(media_index)
        if videos:
            out.append(
                {
                    "index": 1,
                    "chapter": "旅程开始",
                    "place": "待确认的第一站",
                    "city": "",
                    "country": "",
                    "confidence": None,
                    "confidenceLevel": "",
                    "videoCount": len(videos),
                    "isTransit": False,
                    "needsHumanReview": True,
                    "markedDoNotCut": False,
                    "media": videos,
                }
            )
    return out


def enrich_chapter_media(chapters: list[dict[str, Any]], media_index: dict[str, Any] | None) -> None:
    all_media = media_files(media_index)
    if not chapters or not all_media:
        return
    assigned = {m.get("path") for ch in chapters for m in ch.get("media", []) if m.get("path")}
    remaining = [m for m in all_media if m.get("path") not in assigned]
    if not remaining:
        return
    chapter_count = len(chapters)
    for idx, media in enumerate(remaining):
        chapters[idx % chapter_count].setdefault("media", []).append(media)
    for chapter in chapters:
        chapter["videoCount"] = max(chapter.get("videoCount") or 0, len(chapter.get("media", [])))


def region_for_text(text: str) -> str:
    lower = text.lower()
    if any(k in lower for k in ["tokyo", "东京", "東京", "japan", "日本"]):
        return "tokyo"
    if any(k in lower for k in ["osaka", "大阪"]):
        return "osaka"
    if any(k in lower for k in ["hong kong", "香港", "维港", "維港"]):
        return "hong-kong"
    if any(k in lower for k in ["macao", "macau", "澳门", "澳門"]):
        return "macao"
    return "generic"


def aerial_targets(place: str) -> list[str]:
    targets = {
        "tokyo": ["Tokyo Tower", "Shibuya crossing", "Shinjuku skyline", "Tokyo Skytree", "Sumida River"],
        "osaka": ["Dotonbori", "Osaka Castle", "Umeda skyline", "Namba street", "Tsutenkaku"],
        "hong-kong": ["Victoria Harbour", "Central skyline", "Star Ferry", "Tsim Sha Tsui", "Peak skyline"],
        "macao": ["Ruins of St. Paul's", "Macau Tower", "Cotai skyline", "Senado Square", "Taipa streets"],
        "generic": [place, f"{place} skyline", f"{place} street establishing shot"],
    }
    return targets.get(region_for_text(place), targets["generic"])


def bgm_mood(place: str, idx: int) -> str:
    region = region_for_text(place)
    if region in {"tokyo", "osaka"}:
        return "calm long-form Japan travel documentary: piano, soft synth, light strings, restrained city pulse"
    if region in {"hong-kong", "macao"}:
        return "harbor travel documentary: warm piano, airy pads, restrained percussion"
    if idx == 1:
        return "opening long-form travel documentary: warm piano and ambient texture"
    return "gentle long-form travel transition: light pulse, soft pads, restrained melody"


def allocate_chapter_durations(chapters: list[dict[str, Any]], target_seconds: float) -> list[dict[str, Any]]:
    if not chapters:
        return []
    opening = min(60.0, max(35.0, target_seconds * 0.05))
    ending = min(75.0, max(45.0, target_seconds * 0.055))
    transition_total = min(180.0, max(45.0, target_seconds * 0.08))
    available = max(60.0, target_seconds - opening - ending - transition_total)
    weights = [max(1.0, float(ch.get("videoCount") or len(ch.get("media") or []) or 1)) for ch in chapters]
    total_weight = sum(weights)
    cursor = opening
    sections = []
    for chapter, weight in zip(chapters, weights, strict=False):
        duration = available * weight / total_weight
        duration = max(90.0 if target_seconds >= 900 else 35.0, duration)
        sections.append(
            {
                "chapterIndex": chapter["index"],
                "place": chapter["place"],
                "startSeconds": round(cursor, 2),
                "durationSeconds": round(duration, 2),
                "targetRole": "main_chapter",
                "voiceoverPolicy": "sparse observational narration; leave room for natural sound and music",
            }
        )
        cursor += duration + transition_total / max(1, len(chapters))
    return [
        {
            "chapterIndex": 0,
            "place": "Opening",
            "startSeconds": 0,
            "durationSeconds": round(opening, 2),
            "targetRole": "opening_hook_and_route_setup",
            "voiceoverPolicy": "one concise setup, then visual breathing room",
        },
        *sections,
        {
            "chapterIndex": 999,
            "place": "Ending",
            "startSeconds": round(max(0.0, target_seconds - ending), 2),
            "durationSeconds": round(ending, 2),
            "targetRole": "emotional_close",
            "voiceoverPolicy": "short callback and aftertaste, not a slogan",
        },
    ]


def narration_lines(project: dict[str, Any] | None, chapters: list[dict[str, Any]], target_minutes: float) -> list[str]:
    title = clean_text((project or {}).get("title"), "这趟旅行")
    if chapters:
        first = chapters[0]["place"]
        last = chapters[-1]["place"]
        lines = [
            f"{title}，从{first}慢慢展开。",
            f"车站、街角和路上的停顿，会把这条路线一点点带向{last}。",
        ]
    else:
        lines = [f"{title}，先从眼前的街景、声音和移动方向开始。"]
    for idx, chapter in enumerate(chapters, 1):
        place = chapter["place"]
        if chapter.get("needsHumanReview"):
            lines.append(f"来到{place}，只说画面里能确认的线索，把不确定留在路上。")
        elif chapter.get("isTransit"):
            lines.append(f"去往{place}的路上，交通和等待也在记录时间。")
        else:
            lines.append(f"来到{place}，节奏可以慢下来，看看街角、声音、光线和人的方向。")
        if idx < len(chapters):
            next_place = chapters[idx]["place"]
            lines.append(f"去往{next_place}之前，让车窗、站台或者一段街景先换一口气。")
    if chapters:
        lines.append(f"最后回到{last}，这趟路留下来的不只是地点，还有一路慢慢变化的心情。")
    return audience_safe_lines(lines)


def split_subtitle_text(line: str, max_len: int = 24) -> list[str]:
    line = clean_audience_text(line)
    if not line or not is_audience_safe_text(line):
        return []
    parts = re.split(r"([，。！？；、])", line)
    merged: list[str] = []
    current = ""
    for part in parts:
        if not part:
            continue
        if len(current) + len(part) <= max_len:
            current += part
        else:
            if current:
                merged.append(current)
            current = part
    if current:
        merged.append(current)
    final: list[str] = []
    for item in merged:
        while len(item) > max_len:
            final.append(item[:max_len])
            item = item[max_len:]
        if item:
            final.append(item)
    return final


def srt_time(seconds: float) -> str:
    total_ms = max(0, int(round(seconds * 1000.0)))
    total, ms = divmod(total_ms, 1000)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def subtitle_seconds(value: Any, default: float = -1.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def narration_subtitle_cues(lines: list[str]) -> list[dict[str, Any]]:
    cues: list[dict[str, Any]] = []
    cursor = 0.0
    for line in lines:
        for part in split_subtitle_text(line):
            duration = max(2.2, min(6.5, len(part) / 5.2 + 0.8))
            cues.append({"startSeconds": cursor, "endSeconds": cursor + duration, "text": part})
            cursor += duration + 0.15
    return cues


def make_srt(lines: list[str], authentic_cues: list[dict[str, Any]] | None = None) -> str:
    timed_authentic: list[dict[str, Any]] = []
    for cue in authentic_cues or []:
        if not isinstance(cue, dict):
            continue
        start = subtitle_seconds(cue.get("timelineStartSeconds"))
        end = subtitle_seconds(cue.get("timelineEndSeconds"))
        parts = split_subtitle_text(str(cue.get("text") or ""))
        if start < 0 or end <= start or not parts:
            continue
        part_duration = (end - start) / len(parts)
        for index, part in enumerate(parts):
            part_start = start + index * part_duration
            part_end = end if index == len(parts) - 1 else part_start + part_duration
            timed_authentic.append({"startSeconds": part_start, "endSeconds": part_end, "text": part})

    narration = narration_subtitle_cues(lines)
    if timed_authentic:
        narration = [
            cue
            for cue in narration
            if not any(
                float(cue["endSeconds"]) > float(authentic["startSeconds"])
                and float(cue["startSeconds"]) < float(authentic["endSeconds"])
                for authentic in timed_authentic
            )
        ]
    cues = sorted(
        narration + timed_authentic,
        key=lambda cue: (float(cue["startSeconds"]), float(cue["endSeconds"]), str(cue["text"])),
    )
    entries = []
    for idx, cue in enumerate(cues, 1):
        entries.append(
            f"{idx}\n{srt_time(float(cue['startSeconds']))} --> {srt_time(float(cue['endSeconds']))}\n{cue['text']}\n"
        )
    return "\n".join(entries).strip() + "\n"


def build_asset_queries(chapters: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items = []
    for chapter in chapters or [{"index": 1, "place": "Travel"}]:
        place = chapter["place"]
        targets = aerial_targets(place)
        items.append(
            {
                "chapterIndex": chapter["index"],
                "place": place,
                "aerialTargets": targets,
                "queries": [f"licensed {target} aerial 4K stock footage" for target in targets[:3]]
                + [
                    f"royalty free {place} long-form travel documentary establishing shot",
                    f"licensed {place} street ambience stock video",
                ],
                "licenseStatus": "needs web search and approval",
            }
        )
    return items


def build_bgm_cues(chapters: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cues = []
    for chapter in chapters or [{"index": 1, "place": "Travel"}]:
        place = chapter["place"]
        cues.append(
            {
                "chapterIndex": chapter["index"],
                "place": place,
                "mood": bgm_mood(place, chapter["index"]),
                "queries": [
                    f"licensed {place} calm long-form travel documentary BGM",
                    f"royalty free {place} cinematic piano ambient music",
                    "licensed travel documentary ambient piano soft strings 20 minute edit",
                ],
                "licenseStatus": "needs web search and approval",
            }
        )
    return cues


def typography_plan(chapters: list[dict[str, Any]]) -> dict[str, Any]:
    combined = " ".join(ch["place"] for ch in chapters)
    if region_for_text(combined) in {"tokyo", "osaka"}:
        title_fonts = ["Hiragino Mincho ProN", "Yu Mincho", "Noto Serif CJK JP", "Shippori Mincho"]
    else:
        title_fonts = ["Hiragino Sans", "Noto Sans CJK", "Source Han Sans", "system sans-serif"]
    return {
        "titleCards": title_fonts,
        "subtitles": ["Hiragino Sans", "Noto Sans CJK", "Source Han Sans"],
        "mapLabels": ["Noto Sans CJK", "Hiragino Sans"],
        "licenseStatus": "use installed system fonts or verify font license before bundling",
    }


def transition_plan(chapters: list[dict[str, Any]]) -> list[dict[str, Any]]:
    plan = []
    for i, chapter in enumerate(chapters):
        next_chapter = chapters[i + 1] if i + 1 < len(chapters) else None
        if next_chapter:
            bridge = f"{chapter['place']} -> {next_chapter['place']}"
            suggestion = "street ambience, station/vehicle detail, hotel window, food prep, or route map line animation"
        else:
            bridge = f"{chapter['place']} -> ending"
            suggestion = "hold on ambient detail, fade music tail, then closing title"
        plan.append(
            {
                "afterChapter": chapter["index"],
                "bridge": bridge,
                "suggestion": suggestion,
                "fallbackAssetNeed": "search local footage first; use licensed stock only if missing",
            }
        )
    return plan


def media_duration(media: dict[str, Any]) -> float:
    probe = media.get("probe") if isinstance(media.get("probe"), dict) else {}
    duration = media.get("duration") or probe.get("duration")
    if not duration and isinstance(probe.get("format"), dict):
        duration = probe["format"].get("duration")
    try:
        return float(duration)
    except Exception:  # noqa: BLE001
        return 8.0


def pick_clip_duration(media: dict[str, Any]) -> float:
    duration = max(0.1, media_duration(media))
    speech_rows = speech_segments_for_media(media)
    if media.get("authenticSpeechAutoKeep") and speech_rows:
        first = speech_rows[0]
        speech_span = max(0.0, first["endSeconds"] - first["startSeconds"])
        return min(duration - 0.1, max(5.0, min(24.0, speech_span + 1.6)))
    family = str(media.get("deviceFamily") or "")
    if family == "drone":
        return min(duration - 0.1, max(4.5, min(11.0, duration * 0.32)))
    if family == "action_camera":
        return min(duration - 0.1, max(2.5, min(7.5, duration * 0.22)))
    if family == "phone" and media.get("isDualCapture"):
        return min(duration - 0.1, max(2.0, min(5.0, duration * 0.20)))
    if family == "phone":
        return min(duration - 0.1, max(2.5, min(7.0, duration * 0.25)))
    if duration <= 4.0:
        return max(1.5, duration * 0.9)
    target = duration * 0.78
    return max(4.0, min(28.0, target, duration - 0.25))


def speech_segments_for_media(media: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for segment in media.get("speechSegments") or []:
        if not isinstance(segment, dict):
            continue
        try:
            start = float(segment.get("startSeconds") or 0.0)
            end = float(segment.get("endSeconds") or 0.0)
        except (TypeError, ValueError):
            continue
        if end <= start:
            continue
        rows.append({**segment, "startSeconds": start, "endSeconds": end})
    return sorted(rows, key=lambda row: (row["startSeconds"], row["endSeconds"]))


def preferred_source_start(media: dict[str, Any], role: str) -> float:
    if role != "main_footage" or not media.get("authenticSpeechAutoKeep"):
        return 0.0
    rows = speech_segments_for_media(media)
    return max(0.0, rows[0]["startSeconds"] - 0.8) if rows else 0.0


def make_blueprint_clip(
    role: str,
    chapter: dict[str, Any],
    media: dict[str, Any],
    source_start: float,
    duration: float,
    timeline_start: float,
    purpose: str,
) -> dict[str, Any] | None:
    source_path = media.get("path")
    if not source_path:
        return None
    source_duration = media_duration(media)
    source_start = max(0.0, min(source_start, max(0.0, source_duration - 1.0)))
    source_end = min(source_duration, source_start + max(0.1, duration))
    actual_duration = source_end - source_start
    if actual_duration < 1.0:
        return None
    source_audio_policy = str(media.get("sourceAudioPolicy") or "")
    speech_rows = []
    for segment in speech_segments_for_media(media):
        overlap_start = max(source_start, segment["startSeconds"])
        overlap_end = min(source_end, segment["endSeconds"])
        if overlap_end <= overlap_start:
            continue
        timeline_speech_start = timeline_start + (overlap_start - source_start)
        timeline_speech_end = timeline_start + (overlap_end - source_start)
        speech_rows.append(
            {
                **segment,
                "sourceStartSeconds": round(overlap_start, 3),
                "sourceEndSeconds": round(overlap_end, 3),
                "timelineStartSeconds": round(timeline_speech_start, 3),
                "timelineEndSeconds": round(timeline_speech_end, 3),
            }
        )
    authentic_sync_audio = bool(role == "main_footage" and media.get("authenticSpeechAutoKeep") and speech_rows)
    include_source_audio = authentic_sync_audio or not (
        "mute" in source_audio_policy.lower()
        or role in {"opening_visual_bed", "transition_bridge_footage", "ending_visual_bed"}
        or str(media.get("deviceFamily") or "") in {"drone", "action_camera", "phone"}
    )
    clip = {
        "role": role,
        "chapterIndex": chapter.get("index"),
        "place": chapter.get("place"),
        "sourcePath": source_path,
        "sourceStartSeconds": round(source_start, 2),
        "sourceEndSeconds": round(source_end, 2),
        "timelineStartSeconds": round(timeline_start, 2),
        "timelineEndSeconds": round(timeline_start + actual_duration, 2),
        "trackType": "video",
        "trackIndex": 1,
        "mediaType": 1,
        "includeSourceAudio": include_source_audio,
        "sourceAudioTrackIndex": 1,
        "purpose": purpose,
        "selectionScore": media.get("selectionScore"),
        "selectionTier": media.get("selectionTier"),
        "creatorFunction": media.get("creatorFunction"),
        "deviceFamily": media.get("deviceFamily"),
        "deviceModel": media.get("deviceModel"),
        "cameraEditorialRole": media.get("cameraEditorialRole"),
        "isDualCapture": bool(media.get("isDualCapture")),
        "synchronizedGroupId": media.get("synchronizedGroupId"),
        "sourceAudioPolicy": source_audio_policy or "review_before_mix",
        "syncSoundMode": "authentic_sync_speech" if authentic_sync_audio else "source_audio_muted_or_review_only",
        "authenticSpeechSegments": speech_rows if authentic_sync_audio else [],
        "bgmDuckingWindows": [
            {
                "timelineStartSeconds": row["timelineStartSeconds"],
                "timelineEndSeconds": row["timelineEndSeconds"],
                "targetDb": -25.0,
                "attackSeconds": 0.35,
                "releaseSeconds": 0.7,
            }
            for row in speech_rows
        ]
        if authentic_sync_audio
        else [],
        "authenticSpeechCaptionCues": [
            {
                "timelineStartSeconds": row["timelineStartSeconds"],
                "timelineEndSeconds": row["timelineEndSeconds"],
                "text": row.get("transcript") or "",
            }
            for row in speech_rows
            if row.get("captionTextApproved") and row.get("transcript")
        ]
        if authentic_sync_audio
        else [],
        "dashboardObstructionDetected": bool(media.get("dashboardObstructionDetected")),
        "dashboardCropBottomFraction": media.get("dashboardCropBottomFraction"),
    }
    transform = media.get("resolveTransform") if isinstance(media.get("resolveTransform"), dict) else {}
    if transform:
        clip["resolveTransform"] = transform
        clip["resolveTransformReferenceHeight"] = media.get("resolveTransformReferenceHeight") or 2160
    return clip


def media_pool(chapters: list[dict[str, Any]]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    pool = []
    seen = set()
    for chapter in chapters:
        for media in chapter.get("media", []):
            path = media.get("path")
            if not path or path in seen:
                continue
            seen.add(path)
            if media_duration(media) >= 1.5:
                pool.append((chapter, media))
    return pool


def clip_coverage(clips: list[dict[str, Any]]) -> float:
    return sum(max(0.0, float(c["timelineEndSeconds"]) - float(c["timelineStartSeconds"])) for c in clips if c.get("trackIndex") == 1)


def coverage_gaps(clips: list[dict[str, Any]], target_seconds: float) -> list[tuple[float, float]]:
    intervals = sorted(
        (
            (max(0.0, float(c["timelineStartSeconds"])), min(target_seconds, float(c["timelineEndSeconds"])))
            for c in clips
            if c.get("trackIndex") == 1 and float(c.get("timelineEndSeconds") or 0) > 0
        ),
        key=lambda item: item[0],
    )
    gaps: list[tuple[float, float]] = []
    cursor = 0.0
    for start, end in intervals:
        if start > cursor + 1.0:
            gaps.append((cursor, start))
        cursor = max(cursor, end)
    if cursor < target_seconds - 1.0:
        gaps.append((cursor, target_seconds))
    return gaps


def fill_long_form_gaps(
    clips: list[dict[str, Any]],
    chapters: list[dict[str, Any]],
    sections: list[dict[str, Any]],
    target_seconds: float,
) -> dict[str, Any]:
    pool = media_pool(chapters)
    if not pool:
        return {"addedClipCount": 0, "addedSeconds": 0.0, "gapsFilled": [], "reason": "no media pool"}
    usage: dict[str, float] = {}
    for clip in clips:
        path = clip.get("sourcePath")
        if path:
            usage[path] = max(usage.get(path, 0.0), float(clip.get("sourceEndSeconds") or 0))
    section_roles = {section.get("chapterIndex"): section for section in sections}
    ending_start = float(section_roles.get(999, {}).get("startSeconds") or max(0.0, target_seconds - 75.0))
    added = []
    usage_count: dict[str, int] = {}
    previous_path = ""
    for gap_start, gap_end in coverage_gaps(clips, target_seconds):
        cursor = gap_start
        while cursor < gap_end - 1.0 and pool:
            if cursor < 60.0:
                role = "opening_visual_bed"
                purpose = "opening route promise with verified aerial or strongest local establishing footage"
            elif cursor >= ending_start:
                role = "ending_visual_bed"
                purpose = "closing aerial callback and emotional aftertaste"
            else:
                role = "transition_bridge_footage"
                purpose = "chapter-gap bridge using aerial scale, embodied movement, or grounded route texture"

            def candidate_key(item: tuple[dict[str, Any], dict[str, Any]]) -> tuple[float, str]:
                _chapter, candidate = item
                path_value = str(candidate.get("path") or "")
                family = str(candidate.get("deviceFamily") or "other")
                camera_role = str(candidate.get("cameraEditorialRole") or "").lower()
                creator = str(candidate.get("creatorFunction") or "").lower()
                score = float(candidate.get("selectionScore") or 0)
                if role in {"opening_visual_bed", "ending_visual_bed"}:
                    score += 80 if family == "drone" else 0
                    score += 20 if any(term in camera_role for term in ("opening", "ending", "establishing")) else 0
                else:
                    score += 45 if family == "drone" else 0
                    score += 38 if family == "action_camera" else 0
                    score += 18 if family == "phone" else 0
                    score += 20 if any(term in creator for term in ("route_movement", "lived_in_texture")) else 0
                score -= usage_count.get(path_value, 0) * 24
                if path_value and path_value == previous_path:
                    score -= 120
                return (-score, path_value)

            chapter, media = sorted(pool, key=candidate_key)[0]
            path = media.get("path")
            if not path:
                continue
            source_duration = media_duration(media)
            source_start = usage.get(path, 0.0) + 0.25
            if source_start > source_duration - 1.25:
                source_start = 0.0
            remaining_source = max(0.0, source_duration - source_start)
            remaining_gap = gap_end - cursor
            wanted = min(remaining_gap, remaining_source, 16.0)
            if remaining_gap > 20.0:
                wanted = min(remaining_gap, remaining_source, max(6.0, wanted))
            if wanted < 1.0:
                continue
            clip = make_blueprint_clip(role, chapter, media, source_start, wanted, cursor, purpose)
            if not clip:
                continue
            clips.append(clip)
            added.append(
                {
                    "role": role,
                    "timelineStartSeconds": clip["timelineStartSeconds"],
                    "timelineEndSeconds": clip["timelineEndSeconds"],
                    "sourcePath": clip["sourcePath"],
                    "deviceFamily": clip.get("deviceFamily"),
                    "cameraEditorialRole": clip.get("cameraEditorialRole"),
                }
            )
            usage[path] = max(usage.get(path, 0.0), float(clip["sourceEndSeconds"]))
            usage_count[path] = usage_count.get(path, 0) + 1
            previous_path = str(path)
            cursor = float(clip["timelineEndSeconds"])
    return {
        "addedClipCount": len(added),
        "addedSeconds": round(sum(float(item["timelineEndSeconds"]) - float(item["timelineStartSeconds"]) for item in added), 2),
        "gapsFilled": added,
        "droneGapClipCount": sum(1 for item in added if item.get("deviceFamily") == "drone"),
        "actionCameraGapClipCount": sum(1 for item in added if item.get("deviceFamily") == "action_camera"),
        "phoneGapClipCount": sum(1 for item in added if item.get("deviceFamily") == "phone"),
    }


def make_resolve_blueprint(
    project: dict[str, Any] | None,
    chapters: list[dict[str, Any]],
    sections: list[dict[str, Any]],
    output_dir: Path,
    fps: float,
    target_seconds: float,
) -> dict[str, Any]:
    title = clean_text((project or {}).get("title"), "Travel Video")
    clips = []
    for section in sections:
        if section["chapterIndex"] in {0, 999}:
            continue
        chapter = next((ch for ch in chapters if ch["index"] == section["chapterIndex"]), None)
        if not chapter:
            continue
        chapter_start = section["startSeconds"]
        chapter_end = chapter_start + section["durationSeconds"]
        cursor = chapter_start
        for media in chapter.get("media", []):
            duration = pick_clip_duration(media)
            source_start = preferred_source_start(media, "main_footage")
            remaining = chapter_end - cursor
            if remaining < 2.0:
                break
            if duration > remaining:
                duration = remaining
            clip = make_blueprint_clip(
                "main_footage",
                chapter,
                media,
                source_start,
                duration,
                cursor,
                "route-grounded long-form footage with approved authentic sync speech when proved",
            )
            if not clip:
                continue
            clips.append(clip)
            cursor = float(clip["timelineEndSeconds"])
            if cursor >= chapter_end - 3:
                break
    initial_coverage = clip_coverage(clips)
    fill_summary = fill_long_form_gaps(clips, chapters, sections, target_seconds)
    clips = sorted(clips, key=lambda c: (float(c.get("timelineStartSeconds") or 0), int(c.get("trackIndex") or 1), str(c.get("role") or "")))
    coverage = clip_coverage(clips)
    bgm_ducking_windows = [window for clip in clips for window in clip.get("bgmDuckingWindows") or []]
    authentic_caption_cues = [cue for clip in clips for cue in clip.get("authenticSpeechCaptionCues") or []]
    return {
        "version": 1,
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "projectName": f"{title} Resolve Longform",
        "timelineName": f"{title} 20min Master",
        "fps": fps,
        "resolution": {"width": 3840, "height": 2160},
        "targetDurationSeconds": round(target_seconds, 2),
        "actualVideoCoverageSeconds": round(coverage, 2),
        "coverageRatio": round(coverage / target_seconds, 4) if target_seconds else 0,
        "longFormCoverage": {
            "initialVideoCoverageSeconds": round(initial_coverage, 2),
            "coverageFillAddedSeconds": fill_summary.get("addedSeconds", 0.0),
            "coverageFillAddedClipCount": fill_summary.get("addedClipCount", 0),
            "finalVideoCoverageSeconds": round(coverage, 2),
            "targetDurationSeconds": round(target_seconds, 2),
            "droneGapClipCount": fill_summary.get("droneGapClipCount", 0),
            "actionCameraGapClipCount": fill_summary.get("actionCameraGapClipCount", 0),
            "phoneGapClipCount": fill_summary.get("phoneGapClipCount", 0),
        },
        "outputDir": str(output_dir),
        "tracks": [
            {"type": "video", "index": 1, "name": "V1 Main travel footage"},
            {"type": "video", "index": 2, "name": "V2 Titles maps aerial inserts"},
            {"type": "subtitle", "index": 1, "name": "S1 Chinese subtitles"},
            {"type": "audio", "index": 1, "name": "A1 Source audio"},
            {"type": "audio", "index": 2, "name": "A2 Generated voiceover disabled"},
            {"type": "audio", "index": 3, "name": "A3 BGM"},
            {"type": "audio", "index": 4, "name": "A4 Ambience"},
        ],
        "clips": clips,
        "audioPlan": {
            "mode": "authentic_sync_speech_plus_real_local_bgm_no_generated_voiceover",
            "generatedVoiceoverAllowed": False,
            "sourceSpeechTrack": "A1",
            "generatedVoiceoverTrack": "A2_disabled",
            "bgmTrack": "A3",
            "bgmDuckingWindows": bgm_ducking_windows,
            "bgmTargetDbOutsideSpeech": -17.0,
            "bgmTargetDbUnderSpeech": -25.0,
            "generatedToneForbidden": True,
        },
        "authenticSpeechCaptionCues": authentic_caption_cues,
        "assets": {
            "voiceover": None,
            "subtitles": str(output_dir / "subtitles.srt"),
            "bgm": [],
            "aerials": [],
        },
        "notes": [
            "This blueprint is a first assembly skeleton, not the final creative pass.",
            "Resolve write script creates a new project/timeline and imports only referenced source files.",
            "Only approved authentic camera speech may reach A1; generated voiceover remains disabled.",
            "BGM, stock aerials, typography, subtitles, and titles require approved assets before final render.",
        ],
    }


def markdown_asset_plan(asset_queries: list[dict[str, Any]], typography: dict[str, Any]) -> str:
    lines = ["# Asset Search Plan", ""]
    for item in asset_queries:
        lines.append(f"## Chapter {item['chapterIndex']}: {item['place']}")
        lines.append("")
        lines.append("Aerial/establishing targets:")
        for target in item["aerialTargets"]:
            lines.append(f"- {target}")
        lines.append("")
        lines.append("Search queries:")
        for query in item["queries"]:
            lines.append(f"- {query}")
        lines.append(f"- License status: {item['licenseStatus']}")
        lines.append("")
    lines.append("## Typography")
    for key, fonts in typography.items():
        if isinstance(fonts, list):
            lines.append(f"- {key}: {', '.join(fonts)}")
    lines.append(f"- License status: {typography['licenseStatus']}")
    return "\n".join(lines) + "\n"


def markdown_bgm(cues: list[dict[str, Any]]) -> str:
    lines = ["# BGM Cues", ""]
    for cue in cues:
        lines.append(f"## Chapter {cue['chapterIndex']}: {cue['place']}")
        lines.append(f"- Mood: {cue['mood']}")
        lines.append("- Search queries:")
        for query in cue["queries"]:
            lines.append(f"  - {query}")
        lines.append(f"- License status: {cue['licenseStatus']}")
        lines.append("")
    return "\n".join(lines)


def markdown_long_form(sections: list[dict[str, Any]], target_minutes: float) -> str:
    lines = [
        "# Long-Form Structure",
        "",
        f"Target duration: {target_minutes:.1f} minutes",
        "Reference: local Malta final is about 39m54s, so this workflow must scale beyond short clips.",
        "",
        "This is a long-form travel film structure. It must breathe, carry geography, preserve observed details, and avoid short-video compression.",
        "",
        "## Sections",
    ]
    for section in sections:
        lines.append(
            f"- {section['place']}: start {srt_time(section['startSeconds']).replace(',', ':')}, "
            f"duration {section['durationSeconds']:.1f}s, role `{section['targetRole']}`"
        )
    lines.extend(
        [
            "",
            "## Style Guardrails",
            "- Treat Bilibili long travel vlogs as a reference for patience and chapter breathing, not as a copy target.",
            "- Use narration sparingly; let street sound, BGM, and visual continuity carry long sections.",
            "- Keep day-to-day transitions understandable with maps, transport, street inserts, or hotel/window details.",
            "- A 20-minute film needs story progression, callbacks, and downtime; do not cut it like a one-minute recap.",
        ]
    )
    return "\n".join(lines) + "\n"


def markdown_edit_plan(chapters: list[dict[str, Any]], transitions: list[dict[str, Any]], route_source: str) -> str:
    lines = ["# Edit Decision Plan", "", f"Route source: `{route_source}`", ""]
    lines.append("## Chapters")
    for chapter in chapters:
        flags = []
        if chapter["needsHumanReview"]:
            flags.append("needs review")
        if chapter["isTransit"]:
            flags.append("transit")
        if chapter["markedDoNotCut"]:
            flags.append("do not cut")
        flag_text = f" ({', '.join(flags)})" if flags else ""
        lines.append(f"- {chapter['index']:02d}. {chapter['place']}: {chapter['videoCount']} videos{flag_text}")
    lines.append("")
    lines.append("## Transitions")
    for item in transitions:
        lines.append(f"- After chapter {item['afterChapter']}: {item['bridge']} - {item['suggestion']}")
    lines.append("")
    lines.append("## Editor Handoff")
    lines.append("- Preferred: DaVinci Resolve Python API for the actual 20-minute timeline.")
    lines.append("- Use `check_resolve_api.py` before writing.")
    lines.append("- Use `build_resolve_timeline.py --blueprint resolve_timeline_blueprint.json --apply` only after approval.")
    lines.append("- FCPXML/EDL remains a backup; Computer Use remains a GUI-only fallback.")
    return "\n".join(lines) + "\n"


def davinci_notes() -> str:
    return """# DaVinci Build Notes

Preferred delivery route:

1. Open DaVinci Resolve Studio.
2. Confirm scripting access is enabled for Local scripts.
3. Run `check_resolve_api.py`.
4. Generate or review `resolve_timeline_blueprint.json`.
5. Run `prepare_delivery_assets.py --package-dir <package>` to generate title/place cards and refresh Resolve enrichment.
6. Add `--generate-local-voiceover` only after approving local macOS TTS for the draft narration.
7. Run `build_resolve_timeline.py --blueprint resolve_timeline_blueprint.json` for dry-run.
8. After approval, run the same command with `--apply`.

The script creates a new project and timeline. It does not modify existing timelines.

Manual/next automated passes still required for final polish:

- licensed BGM import and mix
- voiceover import and exact subtitle retiming
- title cards, map graphics, and typography
- aerial/stock inserts after license approval
- color correction and final render settings
"""


def qa_checklist() -> str:
    return """# QA Checklist

- [ ] Target is a long-form film, not a 1-2 minute short.
- [ ] Route matches the intended trip.
- [ ] No stale confirmed route is used.
- [ ] Voiceover script approved.
- [ ] Voiceover audio created and checked for clipping.
- [ ] Subtitles generated and retimed after final audio.
- [ ] BGM source URL, license, and attribution recorded.
- [ ] Aerial/stock source URL, license, and attribution recorded.
- [ ] Font license or system-font status recorded.
- [ ] Day/chapter transitions checked for flow.
- [ ] DaVinci API connection verified.
- [ ] Resolve timeline readback/audit completed.
- [ ] Black frames, shaky clips, and accidental private info reviewed.
- [ ] Final timeline export/render settings confirmed.
"""


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_asset_ledger(output_dir: Path, delivery: dict[str, Any]) -> None:
    ledger_dir = output_dir / "asset_ledger"
    ledger_dir.mkdir(parents=True, exist_ok=True)
    ledger = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "sourceDeliveryPlan": str(output_dir / "delivery_plan.json"),
        "status": "draft",
        "items": bgm_items(delivery) + aerial_items(delivery) + font_items(delivery),
        "finalReady": False,
        "readyRule": "All BGM and aerial/stock rows must have selectedAssetUrl/localPath plus verified licenseStatus before final render.",
    }
    write_text(ledger_dir / "asset_license_ledger.json", json.dumps(ledger, ensure_ascii=False, indent=2) + "\n")
    write_ledger_markdown(ledger_dir / "asset_license_ledger.md", ledger)
    packet = build_asset_sourcing_packet(output_dir, delivery, ledger, ledger_dir / "asset_license_ledger.json")
    write_asset_sourcing_packet_outputs(output_dir / "asset_sourcing", packet)


def build_package(args: argparse.Namespace) -> dict[str, Any]:
    project_dir = discover_project(Path(args.project_dir), args.project_name)
    paths = artifact_paths(project_dir)
    project = load_json(paths["project"]) if paths["project"] else {}
    media_index = load_json(paths["mediaIndex"]) if paths["mediaIndex"] else {}
    media_index, excluded_media = apply_source_exclusions(project_dir, media_index if isinstance(media_index, dict) else None)
    pipeline = load_json(paths["pipeline"]) if paths["pipeline"] else {}
    route_source, route, warnings = choose_route(paths)
    chapters = route_chapters(route, media_index if isinstance(media_index, dict) else None)
    enrich_chapter_media(chapters, media_index if isinstance(media_index, dict) else None)
    footage_select_plan = load_footage_select_plan(project_dir)
    multicamera_intake_plan = load_multicamera_intake_plan(project_dir)
    dashboard_reframe_plan = load_capture_plan(
        project_dir,
        "dashboard_reframe_plan",
        "dashboard_reframe_plan.json",
    )
    sync_sound_plan = load_capture_plan(project_dir, "sync_sound_plan", "sync_sound_plan.json")
    footage_selection_summary = apply_footage_selection_to_chapters(chapters, footage_select_plan)
    capture_plan_summary = apply_capture_plans_to_chapters(chapters, dashboard_reframe_plan, sync_sound_plan)
    target_seconds = args.target_duration_minutes * 60.0
    sections = allocate_chapter_durations(chapters, target_seconds)

    lines = narration_lines(project if isinstance(project, dict) else {}, chapters, args.target_duration_minutes)
    asset_queries = build_asset_queries(chapters)
    bgm_cues = build_bgm_cues(chapters)
    typography = typography_plan(chapters)
    transitions = transition_plan(chapters)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else project_dir / "delivery_packages" / timestamp
    resolve_blueprint = make_resolve_blueprint(
        project if isinstance(project, dict) else {},
        chapters,
        sections,
        output_dir,
        args.fps,
        target_seconds,
    )
    subtitles = make_srt(lines, resolve_blueprint.get("authenticSpeechCaptionCues") or [])
    resolve_blueprint["footageSelection"] = {
        "status": footage_selection_summary.get("status"),
        "usedForSorting": footage_selection_summary.get("usedForSorting"),
        "planStatus": footage_selection_summary.get("planStatus"),
        "candidateRowsUsed": footage_selection_summary.get("candidateRowsUsed"),
        "droppedFromFirstChoice": footage_selection_summary.get("droppedFromFirstChoice"),
    }
    resolve_blueprint["multicameraIntake"] = {
        "status": multicamera_intake_plan.get("status"),
        "summary": multicamera_intake_plan.get("summary") or {},
        "embeddedModelBeatsFilename": True,
        "droneOpeningBridgeEndingPolicy": True,
        "resolveDefaultFinish": True,
    }
    resolve_blueprint["dashboardReframePlan"] = {
        "status": dashboard_reframe_plan.get("status"),
        "summary": dashboard_reframe_plan.get("summary") or {},
        "transformAppliedInBlueprint": True,
    }
    resolve_blueprint["authenticSyncSoundPlan"] = {
        "status": sync_sound_plan.get("status"),
        "summary": sync_sound_plan.get("summary") or {},
        "capturePlanSummary": capture_plan_summary,
        "generatedVoiceoverAllowed": False,
    }
    status = "draft"
    if warnings or any(ch["needsHumanReview"] for ch in chapters):
        status = "blocked" if args.strict else "draft"
    if not chapters:
        status = "blocked"
    if resolve_blueprint["coverageRatio"] < 0.65:
        warnings.append(
            f"Resolve blueprint currently covers only {resolve_blueprint['actualVideoCoverageSeconds']:.1f}s "
            f"of {target_seconds:.1f}s target; more source selection, repeats, stock, or slower pacing is required."
        )
        if args.strict:
            status = "blocked"

    public_chapters = [{k: v for k, v in ch.items() if k != "media"} for ch in chapters]
    delivery = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "projectDir": str(project_dir),
        "outputDir": str(output_dir),
        "routeSource": route_source,
        "warnings": warnings,
        "sourceExclusions": {
            "excludedVideoCount": len(excluded_media),
            "excludedVideos": [{"fileId": item.get("fileId"), "name": item.get("name"), "path": item.get("path")} for item in excluded_media],
        },
        "footageSelection": footage_selection_summary,
        "multicameraIntake": {
            "status": multicamera_intake_plan.get("status"),
            "summary": multicamera_intake_plan.get("summary") or {},
            "source": "multicamera_intake_plan/multicamera_intake_plan.json",
        },
        "dashboardReframe": {
            "status": dashboard_reframe_plan.get("status"),
            "summary": dashboard_reframe_plan.get("summary") or {},
            "source": "dashboard_reframe_plan/dashboard_reframe_plan.json",
        },
        "authenticSyncSound": {
            "status": sync_sound_plan.get("status"),
            "summary": sync_sound_plan.get("summary") or {},
            "capturePlanSummary": capture_plan_summary,
            "source": "sync_sound_plan/sync_sound_plan.json",
        },
        "target": {
            "durationMinutes": args.target_duration_minutes,
            "format": "long-form travel film, scalable to 20-40 minutes",
            "referenceStyle": "Bilibili long-form travel documentary/vlog pacing, not a short recap",
            "localReference": "optional local long-form reference via --reference or TRAVEL_VIDEO_REFERENCE",
            "fps": args.fps,
        },
        "pipeline": {
            "dryRun": pipeline.get("dryRun") if isinstance(pipeline, dict) else None,
            "allowCloudCall": pipeline.get("allowCloudCall") if isinstance(pipeline, dict) else None,
            "cloudProviderUsed": pipeline.get("cloudProviderUsed") if isinstance(pipeline, dict) else None,
            "localModelUsed": pipeline.get("localModelUsed") if isinstance(pipeline, dict) else None,
        },
        "chapters": public_chapters,
        "longFormSections": sections,
        "voiceover": {
            "scriptFile": str(output_dir / "voiceover_script.txt"),
            "lineCount": len(lines),
            "policy": "text-only audience narration handoff; no generated voiceover audio",
            "ttsNextStep": None,
            "generatedVoiceoverAllowed": False,
        },
        "subtitles": {"srtFile": str(output_dir / "subtitles.srt"), "timing": "estimated"},
        "bgmCues": bgm_cues,
        "assetSearch": asset_queries,
        "typography": typography,
        "transitions": transitions,
        "editorHandoff": {
            "preferred": "DaVinci Resolve Python API",
            "resolveBlueprint": str(output_dir / "resolve_timeline_blueprint.json"),
            "blueprintCoverageRatio": resolve_blueprint["coverageRatio"],
            "dryRunCommand": "python3 <skill-dir>/scripts/build_resolve_timeline.py --blueprint resolve_timeline_blueprint.json",
            "applyCommand": "python3 <skill-dir>/scripts/build_resolve_timeline.py --blueprint resolve_timeline_blueprint.json --apply",
            "computerUse": "Fallback only for GUI-only flows.",
        },
        "requiredFiles": [
            "delivery_plan.json",
            "long_form_structure.md",
            "voiceover_script.txt",
            "subtitles.srt",
            "delivery_assets_report.json",
            "asset_search_plan.md",
            "asset_ledger/asset_license_ledger.json",
            "asset_sourcing/asset_sourcing_packet.json",
            "footage_select_plan/footage_select_plan.json",
            "multicamera_intake_plan/multicamera_intake_plan.json",
            "dashboard_reframe_plan/dashboard_reframe_plan.json",
            "sync_sound_plan/sync_sound_plan.json",
            "bgm_cues.md",
            "edit_decision_plan.md",
            "resolve_timeline_enrichment.json",
            "resolve_timeline_blueprint.json",
            "davinci_build_notes.md",
            "qa_checklist.md",
            "delivery_audit.json",
        ],
    }
    if not args.dry_run:
        output_dir.mkdir(parents=True, exist_ok=True)
        write_text(output_dir / "voiceover_script.txt", "\n\n".join(lines) + "\n")
        write_text(output_dir / "subtitles.srt", subtitles)
        write_text(output_dir / "asset_search_plan.md", markdown_asset_plan(asset_queries, typography))
        write_text(output_dir / "bgm_cues.md", markdown_bgm(bgm_cues))
        write_text(output_dir / "long_form_structure.md", markdown_long_form(sections, args.target_duration_minutes))
        write_text(output_dir / "edit_decision_plan.md", markdown_edit_plan(chapters, transitions, route_source))
        write_text(output_dir / "davinci_build_notes.md", davinci_notes())
        write_text(output_dir / "qa_checklist.md", qa_checklist())
        write_text(output_dir / "delivery_plan.json", json.dumps(delivery, ensure_ascii=False, indent=2) + "\n")
        if footage_select_plan:
            footage_dir = output_dir / "footage_select_plan"
            write_text(footage_dir / "footage_select_plan.json", json.dumps(footage_select_plan, ensure_ascii=False, indent=2) + "\n")
            source_md = project_dir / "footage_select_plan" / "footage_select_plan.md"
            if source_md.exists():
                write_text(footage_dir / "footage_select_plan.md", source_md.read_text(encoding="utf-8"))
        if multicamera_intake_plan:
            camera_dir = output_dir / "multicamera_intake_plan"
            write_text(
                camera_dir / "multicamera_intake_plan.json",
                json.dumps(multicamera_intake_plan, ensure_ascii=False, indent=2) + "\n",
            )
            source_md = project_dir / "multicamera_intake_plan" / "multicamera_intake_plan.md"
            if source_md.exists():
                write_text(camera_dir / "multicamera_intake_plan.md", source_md.read_text(encoding="utf-8"))
        for plan, directory, filename in (
            (dashboard_reframe_plan, "dashboard_reframe_plan", "dashboard_reframe_plan.json"),
            (sync_sound_plan, "sync_sound_plan", "sync_sound_plan.json"),
        ):
            if not plan:
                continue
            destination = output_dir / directory
            write_text(destination / filename, json.dumps(plan, ensure_ascii=False, indent=2) + "\n")
            source_md = project_dir / directory / filename.replace(".json", ".md")
            if source_md.exists():
                write_text(destination / source_md.name, source_md.read_text(encoding="utf-8"))
        enrichment = build_enrichment(delivery, resolve_blueprint, output_dir)
        resolve_blueprint = apply_enrichment_to_blueprint(resolve_blueprint, enrichment)
        audio_plan = resolve_blueprint.setdefault("audioPlan", {})
        audio_plan["voiceover"] = {
            "status": "disabled",
            "generatedVoiceoverAllowed": False,
            "trackIndex": 2,
            "reason": "retain approved authentic camera speech on A1; deliver TXT/SRT instead of generated narration audio",
        }
        audio_plan["mode"] = "authentic_sync_speech_plus_real_local_bgm_no_generated_voiceover"
        audio_plan["generatedVoiceoverAllowed"] = False
        audio_plan["sourceAudioPolicy"] = "retain only approved authentic speech; mute drone, dashcam, wind, handling noise, and non-story voice"
        audio_plan["bgmDuckingWindows"] = [
            window
            for clip in resolve_blueprint.get("clips") or []
            for window in clip.get("bgmDuckingWindows") or []
        ]
        audio_plan["generatedToneForbidden"] = True
        write_text(output_dir / "resolve_timeline_enrichment.json", json.dumps(enrichment, ensure_ascii=False, indent=2) + "\n")
        write_text(output_dir / "resolve_timeline_blueprint.json", json.dumps(resolve_blueprint, ensure_ascii=False, indent=2) + "\n")
        write_asset_ledger(output_dir, delivery)
    return delivery


def print_human(delivery: dict[str, Any], dry_run: bool) -> None:
    mode = "DRY RUN" if dry_run else "WROTE"
    print(f"{mode} long-form travel video delivery package")
    print(f"Status: {delivery['status']}")
    print(f"Project: {delivery['projectDir']}")
    print(f"Output: {delivery['outputDir']}")
    print(f"Target: {delivery['target']['durationMinutes']} minutes")
    print(f"Route source: {delivery['routeSource']}")
    print(f"Chapters: {len(delivery['chapters'])}")
    if delivery["warnings"]:
        print("Warnings:")
        for warning in delivery["warnings"]:
            print(f"  - {warning}")
    print("Required files:")
    for name in delivery["requiredFiles"]:
        print(f"  - {name}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a long-form travel-video delivery package.")
    parser.add_argument("--project-dir", default=str(DEFAULT_APP_DIR), help="VideoClaw app root or project directory.")
    parser.add_argument("--project-name", help="Project folder name under app_root/projects.")
    parser.add_argument("--output-dir", help="Override output directory.")
    parser.add_argument("--target-duration-minutes", type=float, default=DEFAULT_TARGET_MINUTES)
    parser.add_argument("--fps", type=float, default=25.0)
    parser.add_argument("--strict", action="store_true", help="Mark package blocked when any chapter needs review.")
    parser.add_argument("--dry-run", action="store_true", help="Print package plan without writing files.")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON.")
    args = parser.parse_args()

    delivery = build_package(args)
    if args.json:
        print(json.dumps(delivery, ensure_ascii=False, indent=2))
    else:
        print_human(delivery, args.dry_run)
    return 2 if delivery["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

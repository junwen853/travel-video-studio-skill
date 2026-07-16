#!/usr/bin/env python3
"""Place approved Jianying catalog music cues across a long-form edit."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any


def load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def cue_fractions(count: int) -> list[float]:
    presets = {
        1: [0.02],
        2: [0.01, 0.58],
        3: [0.0, 0.37, 0.71],
        4: [0.0, 0.27, 0.52, 0.77],
    }
    if count in presets:
        return presets[count]
    return [index / max(1, count) for index in range(count)]


def recommended_gain(cue: dict[str, Any], asset: dict[str, Any]) -> float:
    text = " ".join(
        str(value or "")
        for value in (
            cue.get("storyBeat"),
            cue.get("use"),
            cue.get("fallbackMood"),
            asset.get("catalogResultTitle"),
        )
    ).lower()
    if "piano" in text or "钢琴" in text or "minimal" in text:
        return -20.5
    if "energetic" in text or "electronic pulse" in text or "rock" in text:
        return -19.0
    if "vocal" in text or "lyrics" in text or "女声" in text:
        return -21.0
    return -20.0


def approval_ducking_windows(path: Path | None) -> list[dict[str, Any]]:
    if not path or not path.exists():
        return []
    payload = load(path)
    candidates = payload.get("approvedSpeech") or payload.get("speech") or payload.get("selectedSpeechCandidates") or []
    windows = []
    for row in candidates if isinstance(candidates, list) else []:
        if not isinstance(row, dict) or row.get("approvedForFilm") is not True:
            continue
        start = as_float(row.get("timelineStartSeconds"))
        end = as_float(row.get("timelineEndSeconds"))
        if end <= start:
            duration = as_float(row.get("durationSeconds"))
            end = start + duration
        if end > start:
            windows.append(
                {
                    "timelineStartSeconds": round(max(0.0, start - 0.25), 3),
                    "timelineEndSeconds": round(end + 0.25, 3),
                    "reason": "duck_real_approved_camera_speech",
                }
            )
    return sorted(windows, key=lambda row: row["timelineStartSeconds"])


def union_duration(rows: list[dict[str, Any]]) -> float:
    intervals = sorted(
        (
            as_float(row.get("timelineStartSeconds")),
            as_float(row.get("timelineStartSeconds")) + as_float(row.get("durationSeconds")),
        )
        for row in rows
    )
    total = 0.0
    current_start = current_end = None
    for start, end in intervals:
        if end <= start:
            continue
        if current_start is None:
            current_start, current_end = start, end
        elif start <= current_end:
            current_end = max(current_end, end)
        else:
            total += current_end - current_start
            current_start, current_end = start, end
    if current_start is not None:
        total += current_end - current_start
    return total


def open_gaps(rows: list[dict[str, Any]], duration: float) -> list[tuple[float, float]]:
    intervals = sorted(
        (
            max(0.0, as_float(row.get("timelineStartSeconds"))),
            min(
                duration,
                as_float(row.get("timelineStartSeconds")) + as_float(row.get("durationSeconds")),
            ),
        )
        for row in rows
    )
    gaps = []
    cursor = 0.0
    for start, end in intervals:
        if end <= start:
            continue
        if start > cursor:
            gaps.append((cursor, start))
        cursor = max(cursor, end)
    if cursor < duration:
        gaps.append((cursor, duration))
    return gaps


def chapter_for_time(timestamp: float, ranges: dict[str, dict[str, float]]) -> str:
    for name, row in ranges.items():
        if row["start"] - row.get("routeLeadSeconds", 0.0) <= timestamp < row["end"]:
            return name
    return "opening"


def add_curated_reprises(
    placements: list[dict[str, Any]],
    *,
    assets: dict[str, dict[str, Any]],
    audit_rows: dict[str, dict[str, Any]],
    cue_ids: list[str],
    ranges: dict[str, dict[str, float]],
    target_duration: float,
    target_coverage_ratio: float,
    maximum_reprises_per_cue: int,
    maximum_reprise_seconds: float,
    natural_lead_seconds: float,
    warnings: list[str],
) -> int:
    target_coverage_ratio = min(0.95, max(0.0, target_coverage_ratio))
    if target_coverage_ratio <= 0.0 or maximum_reprises_per_cue <= 0 or not cue_ids:
        return 0

    eligible = []
    for cue_id in cue_ids:
        asset = assets.get(cue_id)
        audit = audit_rows.get(cue_id) or {}
        if not asset or asset.get("selectedForFilm") is not True:
            warnings.append(f"{cue_id}: requested reprise asset is not selected; omitted")
            continue
        if audit.get("status") != "passed_machine_musicality":
            warnings.append(f"{cue_id}: requested reprise asset failed machine musicality; omitted")
            continue
        eligible.append((cue_id, asset))
    if not eligible:
        return 0

    reprise_counts = defaultdict(int)
    added = 0
    while union_duration(placements) < target_duration * target_coverage_ratio:
        gaps = sorted(open_gaps(placements, target_duration), key=lambda row: row[1] - row[0], reverse=True)
        if not gaps:
            break
        available_assets = [
            row for row in eligible if reprise_counts[row[0]] < maximum_reprises_per_cue
        ]
        if not available_assets:
            warnings.append("Curated reprise limit reached before the requested music coverage ratio")
            break
        cue_id, asset = min(
            available_assets,
            key=lambda row: (reprise_counts[row[0]], cue_ids.index(row[0])),
        )
        gap_start, gap_end = gaps[0]
        usable_gap = gap_end - gap_start - 2.0 * natural_lead_seconds
        asset_duration = as_float(asset.get("durationSeconds"))
        reprise_duration = min(maximum_reprise_seconds, asset_duration - 0.01, usable_gap)
        if reprise_duration < 18.0:
            warnings.append("No remaining music gap is large enough for a clean curated reprise")
            break
        count = reprise_counts[cue_id] + 1
        timeline_start = gap_start + natural_lead_seconds
        source_headroom = max(0.0, asset_duration - reprise_duration - 0.01)
        source_start = 0.0 if source_headroom <= 0 else ((count * 43.0) % source_headroom)
        chapter = chapter_for_time(timeline_start, ranges)
        placements.append(
            {
                "cueId": f"{cue_id}-R{count}",
                "baseCueId": cue_id,
                "chapter": chapter,
                "storyBeat": "Curated recurring travel motif in a previously silent long-form passage",
                "title": asset.get("title"),
                "artist": asset.get("artist"),
                "path": str(Path(str(asset.get("path"))).expanduser().resolve()),
                "timelineStartSeconds": round(timeline_start, 3),
                "durationSeconds": round(reprise_duration, 3),
                "sourceStartSeconds": round(source_start, 3),
                "gainDb": -20.5,
                "fadeInSeconds": 3.0,
                "fadeOutSeconds": 3.5,
                "catalogTitleVerified": asset.get("catalogTitleVerified") is True,
                "humanAuditionApproved": asset.get("humanAuditionApproved") is True,
                "use": "Reprise a separated excerpt as a recurring motif; never place adjacent to the same song.",
                "curatedReprise": True,
            }
        )
        reprise_counts[cue_id] = count
        added += 1
    return added


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prepare chapter-aware Jianying music placements.")
    parser.add_argument("--assembly-manifest", type=Path, required=True)
    parser.add_argument("--cue-plan", type=Path, required=True)
    parser.add_argument("--asset-manifest", type=Path, required=True)
    parser.add_argument("--asset-audit", type=Path, required=True)
    parser.add_argument("--approved-audio-plan", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--minimum-gap-seconds", type=float, default=24.0)
    parser.add_argument("--maximum-cue-seconds", type=float, default=240.0)
    parser.add_argument("--target-coverage-ratio", type=float, default=0.0)
    parser.add_argument("--reprise-cue-ids", default="")
    parser.add_argument("--maximum-reprises-per-cue", type=int, default=0)
    parser.add_argument("--reprise-maximum-seconds", type=float, default=90.0)
    parser.add_argument("--reprise-natural-lead-seconds", type=float, default=24.0)
    parser.add_argument("--json", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    assembly = load(args.assembly_manifest.expanduser().resolve())
    cue_plan = load(args.cue_plan.expanduser().resolve())
    asset_manifest = load(args.asset_manifest.expanduser().resolve())
    asset_audit = load(args.asset_audit.expanduser().resolve())
    target_duration = as_float(assembly.get("timelineDurationSeconds"))
    chapters = [row for row in assembly.get("chapterRanges") or [] if isinstance(row, dict)]
    if target_duration <= 0 or not chapters:
        raise SystemExit("Assembly manifest has no usable timeline or chapter ranges")

    assets = {
        str(row.get("cueId") or ""): row
        for row in asset_manifest.get("tracks") or []
        if isinstance(row, dict) and row.get("cueId")
    }
    audit_rows = {
        str(row.get("cueId") or ""): row
        for row in asset_audit.get("tracks") or []
        if isinstance(row, dict) and row.get("cueId")
    }
    cues_by_chapter: dict[str, list[dict[str, Any]]] = defaultdict(list)
    blockers: list[str] = []
    warnings: list[str] = []
    for cue in cue_plan.get("cues") or []:
        if not isinstance(cue, dict):
            continue
        cue_id = str(cue.get("id") or "")
        asset = assets.get(cue_id)
        if not asset or asset.get("selectedForFilm") is not True:
            warnings.append(f"{cue_id}: no selected matching catalog asset; cue omitted")
            continue
        audit = audit_rows.get(cue_id) or {}
        if audit.get("status") != "passed_machine_musicality":
            blockers.append(f"{cue_id}: selected asset did not pass machine musicality")
            continue
        if not Path(str(asset.get("path") or "")).expanduser().is_file():
            blockers.append(f"{cue_id}: selected local music asset is missing")
            continue
        cues_by_chapter[str(cue.get("chapter") or "")].append({"cue": cue, "asset": asset})

    ranges = {
        "opening": {
            "start": 0.0,
            "end": as_float(chapters[0].get("contentStartSeconds")),
            "routeLeadSeconds": 0.0,
        }
    }
    for index, chapter in enumerate(chapters):
        ranges[str(chapter.get("date") or "")] = {
            "start": as_float(chapter.get("contentStartSeconds")),
            "end": as_float(chapter.get("contentEndSeconds")),
            "routeLeadSeconds": 0.0 if index == 0 else 4.0,
        }

    placements = []
    for chapter_name in ["opening", *[str(row.get("date") or "") for row in chapters]]:
        rows = cues_by_chapter.get(chapter_name) or []
        chapter_range = ranges.get(chapter_name)
        if not rows or not chapter_range:
            continue
        start = chapter_range["start"] - chapter_range["routeLeadSeconds"]
        end = chapter_range["end"]
        span = max(0.0, end - start)
        fractions = cue_fractions(len(rows))
        anchors = [start + span * fraction for fraction in fractions]
        for index, row in enumerate(rows):
            cue = row["cue"]
            asset = row["asset"]
            asset_duration = as_float(asset.get("durationSeconds"))
            anchor = max(0.0, anchors[index])
            next_anchor = anchors[index + 1] if index + 1 < len(anchors) else end
            available = max(0.0, next_anchor - anchor - (args.minimum_gap_seconds if index + 1 < len(anchors) else 8.0))
            cue_maximum = as_float(cue.get("maximumUseSeconds"), args.maximum_cue_seconds)
            duration = min(asset_duration - 0.01, available, args.maximum_cue_seconds, cue_maximum)
            if chapter_name == "opening":
                duration = min(asset_duration - 0.01, max(0.0, end - anchor))
            if duration < 18.0:
                warnings.append(f"{cue.get('id')}: placement window is too short; cue omitted")
                continue
            placements.append(
                {
                    "cueId": cue.get("id"),
                    "chapter": chapter_name,
                    "storyBeat": cue.get("storyBeat"),
                    "title": asset.get("title"),
                    "artist": asset.get("artist"),
                    "path": str(Path(str(asset.get("path"))).expanduser().resolve()),
                    "timelineStartSeconds": round(anchor, 3),
                    "durationSeconds": round(duration, 3),
                    "sourceStartSeconds": 0.0,
                    "gainDb": recommended_gain(cue, asset),
                    "fadeInSeconds": round(min(2.5, duration / 4.0), 3),
                    "fadeOutSeconds": round(min(3.0, duration / 4.0), 3),
                    "catalogTitleVerified": asset.get("catalogTitleVerified") is True,
                    "humanAuditionApproved": asset.get("humanAuditionApproved") is True,
                    "use": cue.get("use"),
                }
            )

    placements.sort(key=lambda row: row["timelineStartSeconds"])
    reprise_count = add_curated_reprises(
        placements,
        assets=assets,
        audit_rows=audit_rows,
        cue_ids=[value.strip() for value in args.reprise_cue_ids.split(",") if value.strip()],
        ranges=ranges,
        target_duration=target_duration,
        target_coverage_ratio=args.target_coverage_ratio,
        maximum_reprises_per_cue=max(0, args.maximum_reprises_per_cue),
        maximum_reprise_seconds=max(18.0, args.reprise_maximum_seconds),
        natural_lead_seconds=max(8.0, args.reprise_natural_lead_seconds),
        warnings=warnings,
    )
    placements.sort(key=lambda row: row["timelineStartSeconds"])
    provider = str(asset_manifest.get("provider") or "").strip()
    license_evidence = (
        asset_manifest.get("licenseEvidence")
        if isinstance(asset_manifest.get("licenseEvidence"), dict)
        else {}
    )
    for placement in placements:
        placement.setdefault("provider", provider)
        placement.setdefault("license", "jianying-in-app-catalog-entitlement" if license_evidence else "")
        placement.setdefault("licenseEvidence", license_evidence)
    covered = union_duration(placements)
    ducking = approval_ducking_windows(
        args.approved_audio_plan.expanduser().resolve() if args.approved_audio_plan else None
    )
    human_pending = [row for row in placements if row.get("humanAuditionApproved") is not True]
    status = (
        "blocked_music_placement_plan"
        if blockers
        else "ready_music_placement_plan_human_audition_pending"
        if human_pending
        else "ready_music_placement_plan"
    )
    report = {
        "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "schemaVersion": 1,
        "status": status,
        "durationTargetSeconds": round(target_duration, 3),
        "provider": provider,
        "licenseEvidence": license_evidence,
        "assetManifest": str(args.asset_manifest.expanduser().resolve()),
        "assetAudit": str(args.asset_audit.expanduser().resolve()),
        "placements": placements,
        "timelineDuckingWindows": ducking,
        "summary": {
            "placementCount": len(placements),
            "curatedReprisePlacementCount": reprise_count,
            "chapterCountWithMusic": len({row["chapter"] for row in placements}),
            "musicCoverageSeconds": round(covered, 3),
            "musicCoverageRatio": round(covered / target_duration, 4),
            "naturalSoundOrSilenceSeconds": round(max(0.0, target_duration - covered), 3),
            "duckingWindowCount": len(ducking),
            "humanAuditionPendingCount": len(human_pending),
            "blockerCount": len(blockers),
            "warningCount": len(warnings),
        },
        "blockers": blockers,
        "warnings": warnings,
        "policy": {
            "singleTrackLoopForbidden": True,
            "chapterAwareCuePlacement": True,
            "routeStingLeadInSeconds": 4.0,
            "minimumNaturalSoundGapSeconds": args.minimum_gap_seconds,
            "abruptMusicCutForbidden": True,
            "approvedSpeechDuckingRequired": True,
            "humanAuditionClaimRequiresExplicitEvidence": True,
            "curatedRepriseRequiresExplicitCueAllowlist": True,
            "curatedRepriseTargetCoverageRatio": min(0.95, max(0.0, args.target_coverage_ratio)),
        },
    }
    write_json(args.output.expanduser().resolve(), report)
    if args.json:
        print(json.dumps({"status": status, "summary": report["summary"], "output": str(args.output.expanduser().resolve())}, ensure_ascii=False))
    return 2 if blockers else 0


if __name__ == "__main__":
    raise SystemExit(main())

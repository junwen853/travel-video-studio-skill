#!/usr/bin/env python3
"""Run a synthetic DaVinci Resolve write/readback smoke test."""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

import audit_resolve_timeline
import audit_resolve_writeability_state
import build_resolve_timeline
import check_resolve_api
import create_skill_benchmark_fixture


LANDSCAPE_ROLES = [
    "arrival_route_context",
    "day_place_transition_bridge",
    "opening_or_chapter_establishing",
    "ending_aftertaste",
]


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def select_smoke_videos(manifest: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    videos = [
        item
        for item in manifest.get("videos", [])
        if item.get("orientation") == "landscape"
        and item.get("role") in LANDSCAPE_ROLES
        and Path(str(item.get("path", ""))).exists()
    ]
    priority = {role: index for index, role in enumerate(LANDSCAPE_ROLES)}
    videos.sort(key=lambda item: (priority.get(str(item.get("role")), 999), str(item.get("fileName") or "")))
    return videos[:limit]


def build_blueprint(
    output_dir: Path,
    videos: list[dict[str, Any]],
    project_name: str,
    timeline_name: str,
    clip_seconds: float,
    fps: float,
) -> dict[str, Any]:
    clips = []
    timeline_cursor = 0.0
    for index, video in enumerate(videos, start=1):
        duration = max(0.2, min(float(video.get("durationSeconds") or clip_seconds), clip_seconds))
        clips.append(
            {
                "id": f"resolve_smoke_clip_{index:03d}",
                "role": video.get("role"),
                "place": video.get("simulatedPlace"),
                "sourcePath": video["path"],
                "sourceStartSeconds": 0,
                "sourceEndSeconds": duration,
                "timelineStartSeconds": round(timeline_cursor, 3),
                "durationSeconds": duration,
                "trackIndex": 1,
                "mediaType": 1,
                "includeSourceAudio": False,
                "note": "Synthetic fixture clip for Resolve API write/readback smoke only.",
            }
        )
        timeline_cursor += duration

    blueprint = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "blueprintType": "resolve-live-write-smoke",
        "projectName": project_name,
        "timelineName": timeline_name,
        "fps": fps,
        "resolution": {"width": 1920, "height": 1080},
        "timelineStartTimecode": "00:00:00:00",
        "tracks": [
            {"type": "video", "index": 1, "name": "V1 synthetic fixture video"},
        ],
        "clips": clips,
        "assets": {},
        "audioPlan": {
            "mode": "silent_video_only_smoke",
            "sourceAudioPolicy": "video-only import; no A1 source-camera audio; no BGM; no voiceover",
        },
        "timelineMarkers": [
            {
                "startSeconds": 0,
                "durationSeconds": max(0.2, timeline_cursor),
                "color": "Blue",
                "name": "Resolve live write smoke",
                "note": "Synthetic timeline proves Resolve API project/timeline write and readback.",
                "role": "resolve_api_smoke",
            }
        ],
        "smokeExpectations": {
            "requestedVideoItems": len(clips),
            "expectedTrack": "video:1",
            "requiresReadback": True,
            "forbiddenOperations": ["render_queue", "render_start", "source_media_modify", "external_download"],
        },
    }
    write_json(output_dir / "resolve_timeline_blueprint.json", blueprint)
    return blueprint


def build_contract(
    *,
    apply: bool,
    allow_current_project_fallback: bool,
    fallback_project_name: str | None,
    output_dir: Path,
    project_name: str,
    timeline_name: str,
    selected_videos: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "contractType": "resolve-live-write-smoke",
        "applyRequested": apply,
        "projectName": project_name,
        "timelineName": timeline_name,
        "tracks": [{"type": "video", "index": 1, "name": "V1 synthetic fixture video"}],
        "media": [
            {
                "path": item["path"],
                "fileName": item.get("fileName"),
                "role": item.get("role"),
                "simulatedPlace": item.get("simulatedPlace"),
            }
            for item in selected_videos
        ],
        "operations": [
            "create a new Resolve project",
            "create one empty timeline",
            "import selected synthetic read-only fixture videos",
            "append video-only clips on V1",
            "add one timeline marker",
            "save the project",
            "read back project/timeline/item counts/source paths",
        ]
        if apply
        else [
            "generate read-only synthetic fixture",
            "write a Resolve blueprint and write contract",
            "summarize the blueprint without changing Resolve",
        ],
        "forbiddenOperations": [
            "modify existing user projects or timelines",
            "queue or start renders",
            "download stock/BGM/fonts",
            "modify source footage",
            "create voiceover/TTS",
            "assume Jianying/CapCut direct API",
        ],
        "outputs": {
            "outputDir": str(output_dir),
            "blueprint": str(output_dir / "resolve_timeline_blueprint.json"),
            "reportJson": str(output_dir / "resolve_live_write_smoke_report.json"),
            "reportMd": str(output_dir / "resolve_live_write_smoke_report.md"),
        },
        "safety": {
            "writesResolve": apply,
            "createsNewResolveProjectOnly": apply and not allow_current_project_fallback,
            "mayCreateCurrentProjectTimelineFallback": apply and allow_current_project_fallback,
            "queuesRender": False,
            "startsRender": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
        },
        "approvalGate": {
            "applyRequiresOperatorFlag": "--apply",
            "currentProjectFallbackRequiresOperatorFlag": "--allow-current-project-fallback",
            "currentProjectFallbackAllowed": allow_current_project_fallback,
            "fallbackProjectName": fallback_project_name,
            "dryRunIsDefault": True,
        },
    }


def readback_video_items(readback: dict[str, Any]) -> list[dict[str, Any]]:
    items = ((readback.get("items") or {}).get("video") or {}).get("1") or []
    return [item for item in items if isinstance(item, dict)]


def normalize_source_path(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        return str(Path(text).expanduser().resolve(strict=False))
    except OSError:
        return text


def source_path_from_item(item: dict[str, Any]) -> str:
    for key in ("sourceFilePath", "sourcePath", "mediaPath", "filePath", "path"):
        path = normalize_source_path(item.get(key))
        if path:
            return path
    return ""


def normalized_source_paths(values: list[Any]) -> list[str]:
    paths = sorted({path for path in (normalize_source_path(value) for value in values) if path})
    return paths


def source_path_proof(expected_paths: list[str], readback_items: list[dict[str, Any]]) -> dict[str, Any]:
    readback_paths = normalized_source_paths([source_path_from_item(item) for item in readback_items])
    readback_set = set(readback_paths)
    missing = sorted(path for path in expected_paths if path not in readback_set)
    return {
        "expectedSourcePaths": expected_paths,
        "readbackSourcePaths": readback_paths,
        "missingSourcePaths": missing,
        "sourcePathsMatch": bool(expected_paths) and not missing,
    }


def build_identity_proof(summary: dict[str, Any] | None, readback: dict[str, Any] | None, blueprint: dict[str, Any]) -> dict[str, Any]:
    if not summary or not readback:
        return {
            "available": False,
            "accepted": False,
            "reason": "Resolve apply/readback did not run.",
        }
    expected_count = len(blueprint.get("clips") or [])
    video_items = readback_video_items(readback)
    project_matches = readback.get("projectName") == summary.get("projectName")
    timeline_matches = readback.get("timelineName") == summary.get("timelineName")
    clip_count_matches = len(video_items) >= expected_count
    source_paths = source_path_proof(normalized_source_paths([clip.get("sourcePath") for clip in blueprint.get("clips", [])]), video_items)
    no_render_jobs = not bool(summary.get("renderJobsQueued"))
    return {
        "available": True,
        "accepted": bool(
            project_matches
            and timeline_matches
            and clip_count_matches
            and source_paths["sourcePathsMatch"]
            and no_render_jobs
        ),
        "expectedProjectName": summary.get("projectName"),
        "readbackProjectName": readback.get("projectName"),
        "projectMatches": project_matches,
        "expectedTimelineName": summary.get("timelineName"),
        "readbackTimelineName": readback.get("timelineName"),
        "timelineMatches": timeline_matches,
        "expectedV1ItemCount": expected_count,
        "readbackV1ItemCount": len(video_items),
        "clipCountMatches": clip_count_matches,
        "sourcePathsMatch": source_paths["sourcePathsMatch"],
        "expectedSourcePaths": source_paths["expectedSourcePaths"],
        "readbackSourcePaths": source_paths["readbackSourcePaths"],
        "missingSourcePaths": source_paths["missingSourcePaths"],
        "renderJobsQueued": bool(summary.get("renderJobsQueued")),
        "noRenderJobsQueued": no_render_jobs,
        "createdNewProject": summary.get("createdNewProject"),
        "projectCreationFallbackUsed": summary.get("projectCreationFallbackUsed"),
        "readbackCreatedAt": readback.get("createdAt"),
    }


def verify_apply(summary: dict[str, Any], readback: dict[str, Any], blueprint: dict[str, Any]) -> tuple[list[str], list[str]]:
    blockers: list[str] = []
    warnings: list[str] = []
    expected = len(blueprint.get("clips") or [])
    if int(summary.get("requestedClipCount") or 0) != expected:
        blockers.append("Resolve apply summary requested clip count does not match blueprint.")
    if int(summary.get("appendedClipCount") or 0) < expected:
        blockers.append("Resolve appended fewer V1 video clips than requested.")
    if summary.get("renderJobsQueued"):
        blockers.append("Resolve smoke unexpectedly queued render jobs.")
    if readback.get("projectName") != summary.get("projectName"):
        blockers.append("Resolve readback project name does not match apply summary.")
    if readback.get("timelineName") != summary.get("timelineName"):
        blockers.append("Resolve readback timeline name does not match apply summary.")
    video_items = readback_video_items(readback)
    if len(video_items) < expected:
        blockers.append("Resolve readback found fewer V1 video items than expected.")
    expected_paths = normalized_source_paths([clip.get("sourcePath") for clip in blueprint.get("clips", [])])
    source_paths = source_path_proof(expected_paths, video_items)
    if not source_paths["sourcePathsMatch"]:
        blockers.append("Resolve readback V1 source paths do not match the current synthetic blueprint.")
    expected_names = {Path(clip["sourcePath"]).name for clip in blueprint.get("clips", [])}
    readback_names = {str(item.get("sourceFileName") or item.get("name") or "") for item in video_items}
    missing_names = sorted(name for name in expected_names if name not in readback_names)
    if missing_names:
        warnings.append("Resolve readback did not expose expected source file names: " + ", ".join(missing_names))
    return blockers, warnings


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Resolve Live Write Smoke Test",
        "",
        f"Status: `{report['status']}`",
        "",
        "## Summary",
        "",
        "```json",
        json.dumps(report["summary"], ensure_ascii=False, indent=2),
        "```",
        "",
        "## Safety",
        "",
        "```json",
        json.dumps(report["safety"], ensure_ascii=False, indent=2),
        "```",
    ]
    if report["blockers"]:
        lines.extend(["", "## Blockers"])
        lines.extend(f"- {item}" for item in report["blockers"])
    if report["warnings"]:
        lines.extend(["", "## Warnings"])
        lines.extend(f"- {item}" for item in report["warnings"])
    lines.extend(
        [
            "",
            "## Outputs",
            "",
            f"- Fixture: `{report['outputs']['fixtureDir']}`",
            f"- Blueprint: `{report['outputs']['blueprint']}`",
            f"- Write contract: `{report['outputs']['writeContract']}`",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    fixture_dir = output_dir / "benchmark_fixture"
    manifest = create_skill_benchmark_fixture.build_fixture(fixture_dir, args.duration_seconds, overwrite=True)
    selected_videos = select_smoke_videos(manifest, args.clip_count)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    project_name = args.project_name or f"Travel Video Studio Resolve Smoke {timestamp}"
    timeline_name = args.timeline_name or "No Material API Write Readback"
    blueprint = build_blueprint(output_dir, selected_videos, project_name, timeline_name, args.clip_seconds, args.fps)
    contract = build_contract(
        apply=args.apply,
        allow_current_project_fallback=args.allow_current_project_fallback,
        fallback_project_name=args.fallback_project_name,
        output_dir=output_dir,
        project_name=project_name,
        timeline_name=timeline_name,
        selected_videos=selected_videos,
    )
    write_json(output_dir / "resolve_live_write_contract.json", contract)

    resolve_status = check_resolve_api.build_status()
    writeability_report = audit_resolve_writeability_state.build_report() if args.apply else None
    blockers: list[str] = []
    warnings: list[str] = []
    if len(selected_videos) < min(args.clip_count, 1):
        blockers.append("No landscape synthetic fixture videos are available for Resolve smoke.")
    if not resolve_status.get("reachable"):
        message = "DaVinci Resolve API is not reachable now."
        if args.apply:
            blockers.append(message)
        else:
            warnings.append(message)
    if args.apply and writeability_report and writeability_report.get("status") == "blocked":
        blockers.extend(f"Resolve writeability: {item}" for item in writeability_report.get("blockers", []))
        warnings.extend(writeability_report.get("warnings", []))

    apply_summary: dict[str, Any] | None = None
    readback: dict[str, Any] | None = None
    readback_identity_proof: dict[str, Any] | None = None
    dry_run_summary: dict[str, Any] | None = None
    if not blockers and args.apply:
        try:
            apply_summary = build_resolve_timeline.build_timeline(
                blueprint,
                render_jobs=False,
                allow_current_project_fallback=args.allow_current_project_fallback,
                fallback_project_name=args.fallback_project_name,
            )
            if apply_summary.get("projectCreationFallbackUsed"):
                if args.fallback_project_name:
                    warnings.append(
                        "Resolve CreateProject failed; smoke loaded fallback project "
                        f"{args.fallback_project_name!r} and created a new timeline there."
                    )
                else:
                    warnings.append("Resolve CreateProject failed; smoke used a new timeline in the current project.")
            if not apply_summary.get("projectName") or not apply_summary.get("timelineName"):
                blockers.append("Resolve apply summary did not return projectName/timelineName; refusing to audit current timeline.")
                readback_identity_proof = build_identity_proof(apply_summary, readback, blueprint)
            else:
                readback = audit_resolve_timeline.audit(apply_summary["projectName"], apply_summary["timelineName"])
                readback_identity_proof = build_identity_proof(apply_summary, readback, blueprint)
                apply_blockers, apply_warnings = verify_apply(apply_summary, readback, blueprint)
                blockers.extend(apply_blockers)
                warnings.extend(apply_warnings)
                if not readback_identity_proof.get("accepted"):
                    blockers.append("Resolve live-write readback identity proof did not match the current apply.")
        except Exception as exc:  # noqa: BLE001
            blockers.append(f"Resolve apply/readback failed: {exc}")
            apply_summary = {"error": str(exc)}
            readback_identity_proof = build_identity_proof(apply_summary, readback, blueprint)
    elif not args.apply:
        dry_run_summary = build_resolve_timeline.summarize_blueprint(blueprint)
        if dry_run_summary.get("missingSourceFiles"):
            blockers.append("Resolve smoke blueprint has missing synthetic source files.")

    if blockers:
        status = "blocked"
    elif args.apply and warnings:
        status = "passed_with_warnings"
    elif args.apply:
        status = "passed"
    elif warnings:
        status = "ready_for_apply_with_warnings"
    else:
        status = "ready_for_apply"

    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "applyRequested": args.apply,
            "fixtureVideos": len(manifest.get("videos") or []),
            "selectedSmokeVideos": len(selected_videos),
            "resolveReachable": bool(resolve_status.get("reachable")),
            "projectName": (apply_summary or {}).get("projectName") or project_name,
            "timelineName": (apply_summary or {}).get("timelineName") or timeline_name,
            "requestedClipCount": len(blueprint.get("clips") or []),
            "appendedClipCount": (apply_summary or {}).get("appendedClipCount"),
            "readbackV1ItemCount": len(readback_video_items(readback or {})) if readback else None,
            "readbackIdentityAccepted": (readback_identity_proof or {}).get("accepted"),
            "readbackSourcePathsMatch": (readback_identity_proof or {}).get("sourcePathsMatch"),
            "createdNewProject": (apply_summary or {}).get("createdNewProject"),
            "projectCreationFallbackUsed": (apply_summary or {}).get("projectCreationFallbackUsed"),
            "fallbackProjectNameRequested": args.fallback_project_name,
            "blockers": len(blockers),
            "warnings": len(warnings),
        },
        "blockers": blockers,
        "warnings": warnings,
        "resolveStatus": {
            "reachable": resolve_status.get("reachable"),
            "productName": resolve_status.get("productName"),
            "version": resolve_status.get("version"),
            "currentProject": resolve_status.get("currentProject"),
            "currentTimeline": resolve_status.get("currentTimeline"),
            "error": resolve_status.get("error"),
        },
        "resolveWriteabilityState": {
            "status": (writeability_report or {}).get("status"),
            "summary": (writeability_report or {}).get("summary"),
            "warnings": (writeability_report or {}).get("warnings", []),
            "blockers": (writeability_report or {}).get("blockers", []),
        }
        if writeability_report
        else None,
        "writeContract": contract,
        "fixtureManifest": manifest,
        "blueprintSummary": dry_run_summary,
        "applySummary": apply_summary,
        "resolveReadback": readback,
        "readbackIdentityProof": readback_identity_proof,
        "outputs": {
            "outputDir": str(output_dir),
            "fixtureDir": str(fixture_dir),
            "blueprint": str(output_dir / "resolve_timeline_blueprint.json"),
            "writeContract": str(output_dir / "resolve_live_write_contract.json"),
            "reportJson": str(output_dir / "resolve_live_write_smoke_report.json"),
            "reportMd": str(output_dir / "resolve_live_write_smoke_report.md"),
        },
        "safety": contract["safety"],
    }
    write_json(output_dir / "resolve_live_write_smoke_report.json", report)
    write_markdown(output_dir / "resolve_live_write_smoke_report.md", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a no-material Resolve live write/readback smoke test.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--apply", action="store_true", help="Create a new Resolve project/timeline and read it back.")
    parser.add_argument(
        "--allow-current-project-fallback",
        action="store_true",
        help="If Resolve refuses CreateProject, add a new smoke timeline to the current project instead.",
    )
    parser.add_argument(
        "--fallback-project-name",
        help="When current-project fallback is allowed, load this existing project before creating the smoke timeline.",
    )
    parser.add_argument("--project-name")
    parser.add_argument("--timeline-name")
    parser.add_argument("--duration-seconds", type=float, default=0.8)
    parser.add_argument("--clip-seconds", type=float, default=0.45)
    parser.add_argument("--clip-count", type=int, default=3)
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"], "warnings": report["warnings"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

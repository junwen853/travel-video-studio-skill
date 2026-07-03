#!/usr/bin/env python3
"""Audit no-material Resolve render-plan readiness without queueing renders."""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import prepare_resolve_render
import run_resolve_delivery_structure_smoke


EXPECTED_SYNTHETIC_GATE_BLOCKER_TOKENS = (
    "delivery_audit.json is missing",
    "resolve_audit.json is missing",
)


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_synthetic_blueprint(package_dir: Path, fps: float, width: int, height: int) -> Path:
    blueprint = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "blueprintType": "resolve-render-readiness-smoke",
        "projectName": "Travel Video Studio Render Readiness Smoke",
        "timelineName": "No Material Render Settings Contract",
        "fps": fps,
        "resolution": {"width": width, "height": height},
        "timelineStartTimecode": "00:00:00:00",
        "tracks": [
            {"type": "video", "index": 1, "name": "V1 synthetic placeholder"},
            {"type": "video", "index": 3, "name": "V3 subtitle overlay placeholder"},
            {"type": "audio", "index": 3, "name": "A3 BGM placeholder"},
        ],
        "clips": [],
        "assets": {"subtitles": str(package_dir / "viewer_subtitles.srt"), "bgm": []},
        "smokeExpectations": {
            "purpose": "Validate render settings contract only; no real footage, Resolve timeline, render job, or final MP4 is claimed.",
            "forbiddenOperations": ["render_queue", "render_start", "resolve_write", "external_download", "source_media_modify"],
        },
    }
    path = package_dir / "resolve_timeline_blueprint.json"
    write_json(path, blueprint)
    (package_dir / "viewer_subtitles.srt").write_text(
        "1\n00:00:00,000 --> 00:00:01,200\nThe journey starts here.\n",
        encoding="utf-8",
    )
    return path


def numeric_quality(value: Any) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def expected_synthetic_blockers(blockers: list[Any]) -> tuple[list[str], list[str]]:
    normalized = [str(item) for item in blockers]
    expected: list[str] = []
    unexpected: list[str] = []
    for blocker in normalized:
        if any(token in blocker for token in EXPECTED_SYNTHETIC_GATE_BLOCKER_TOKENS):
            expected.append(blocker)
        else:
            unexpected.append(blocker)
    return expected, unexpected


def audit_plan(plan: dict[str, Any], args: argparse.Namespace) -> tuple[list[str], list[str], dict[str, Any]]:
    blockers: list[str] = []
    warnings: list[str] = []
    settings = plan.get("renderSettings") or {}
    gate = plan.get("gate") or {}
    expected_gate_blockers, unexpected_gate_blockers = expected_synthetic_blockers(gate.get("blockers") or [])

    width = int(settings.get("FormatWidth") or 0)
    height = int(settings.get("FormatHeight") or 0)
    fps = float(settings.get("FrameRate") or 0)
    quality = numeric_quality(settings.get("VideoQuality"))

    if width < args.min_width:
        blockers.append(f"Render FormatWidth {width} is below the no-material target {args.min_width}.")
    if height < args.min_height:
        blockers.append(f"Render FormatHeight {height} is below the no-material target {args.min_height}.")
    if fps < args.min_fps:
        blockers.append(f"Render FrameRate {fps:g} is below the no-material target {args.min_fps:g}.")
    if quality is None:
        blockers.append("Render VideoQuality must be numeric for this high-bitrate readiness smoke.")
    elif quality < args.min_video_quality:
        blockers.append(f"Render VideoQuality {quality} is below the no-material target {args.min_video_quality}.")
    if not settings.get("ExportVideo"):
        blockers.append("Render settings must export video.")
    if not settings.get("ExportAudio"):
        blockers.append("Render settings must export audio.")
    if plan.get("dryRun") is not True:
        blockers.append("Render readiness smoke must be dry-run only.")
    if plan.get("queued"):
        blockers.append("Render readiness smoke unexpectedly queued a render job.")
    if plan.get("started"):
        blockers.append("Render readiness smoke unexpectedly started rendering.")
    if plan.get("jobId"):
        blockers.append("Render readiness smoke unexpectedly produced a render job id.")
    if plan.get("error"):
        blockers.append(f"prepare_resolve_render reported an error: {plan['error']}")
    if unexpected_gate_blockers:
        blockers.extend(f"Unexpected render gate blocker: {item}" for item in unexpected_gate_blockers)
    if not expected_gate_blockers:
        warnings.append("Synthetic package did not expose the expected real-package gate blockers; check fixture realism.")

    evidence = {
        "width": width,
        "height": height,
        "fps": fps,
        "videoQuality": quality,
        "exportVideo": bool(settings.get("ExportVideo")),
        "exportAudio": bool(settings.get("ExportAudio")),
        "expectedSyntheticGateBlockers": expected_gate_blockers,
        "unexpectedGateBlockers": unexpected_gate_blockers,
    }
    return blockers, warnings, evidence


def render_job_count(project: Any) -> int | None:
    for method_name in ("GetRenderJobList", "GetRenderJobs"):
        method = getattr(project, method_name, None)
        if not method:
            continue
        try:
            jobs = method()
        except Exception:  # noqa: BLE001
            continue
        if isinstance(jobs, dict):
            return len(jobs)
        if isinstance(jobs, list):
            return len(jobs)
    return None


def current_format_codec(project: Any) -> dict[str, Any]:
    try:
        value = project.GetCurrentRenderFormatAndCodec()
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}
    if isinstance(value, dict):
        return value
    if isinstance(value, (list, tuple)) and len(value) >= 2:
        return {"format": value[0], "codec": value[1]}
    return {"raw": value}


def read_render_settings(project: Any) -> dict[str, Any]:
    method = getattr(project, "GetRenderSettings", None)
    if not callable(method):
        return {"error": "GetRenderSettings is not callable in this Resolve scripting environment."}
    try:
        value = method()
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}
    return value if isinstance(value, dict) else {"raw": value}


def apply_resolve_render_settings(
    plan: dict[str, Any],
    *,
    structure_report: dict[str, Any],
    render_format: str,
    codec: str,
) -> dict[str, Any]:
    resolve = prepare_resolve_render.get_resolve()
    project_manager = resolve.GetProjectManager()
    project_name = ((structure_report.get("summary") or {}).get("projectName")) or plan["projectName"]
    timeline_name = ((structure_report.get("summary") or {}).get("timelineName")) or plan["timelineName"]
    project = project_manager.LoadProject(project_name)
    if not project:
        raise RuntimeError(f"Resolve project not found for render-settings smoke: {project_name}")
    timeline = prepare_resolve_render.find_timeline(project, timeline_name)
    if not timeline:
        raise RuntimeError(f"Resolve timeline not found for render-settings smoke: {timeline_name}")
    project.SetCurrentTimeline(timeline)

    before_job_count = render_job_count(project)
    try:
        resolve.OpenPage("deliver")
    except Exception as exc:  # noqa: BLE001
        plan.setdefault("resolveWarnings", []).append(f"Unable to switch to Deliver page: {exc}")

    resolved_format, resolved_codec, available = prepare_resolve_render.resolve_format_and_codec(project, render_format, codec)
    if not project.SetCurrentRenderFormatAndCodec(resolved_format, resolved_codec):
        raise RuntimeError(f"Resolve rejected render format/codec: {resolved_format}/{resolved_codec}")
    if not project.SetCurrentRenderMode(1):
        plan.setdefault("resolveWarnings", []).append("Resolve rejected single-clip render mode.")
    if not project.SetRenderSettings(plan["renderSettings"]):
        raise RuntimeError("Resolve rejected render settings.")
    after_job_count = render_job_count(project)
    readback_settings = read_render_settings(project)
    readback_format_codec = current_format_codec(project)
    try:
        current_render_mode = project.GetCurrentRenderMode()
    except Exception as exc:  # noqa: BLE001
        current_render_mode = {"error": str(exc)}
    project_manager.SaveProject()
    return {
        "projectName": project.GetName(),
        "timelineName": timeline.GetName(),
        "resolvedFormat": resolved_format,
        "resolvedCodec": resolved_codec,
        "availableFormats": available["formats"],
        "availableCodecs": available["codecs"],
        "beforeRenderJobCount": before_job_count,
        "afterRenderJobCount": after_job_count,
        "renderJobCountDelta": None
        if before_job_count is None or after_job_count is None
        else after_job_count - before_job_count,
        "currentRenderFormatAndCodec": readback_format_codec,
        "currentRenderMode": current_render_mode,
        "setRenderSettingsAccepted": True,
        "renderSettingsReadback": readback_settings,
    }


def audit_resolve_readback(
    plan: dict[str, Any],
    readback: dict[str, Any] | None,
    args: argparse.Namespace,
) -> tuple[list[str], list[str], dict[str, Any]]:
    blockers: list[str] = []
    warnings: list[str] = []
    if not readback:
        if args.apply_resolve_settings:
            blockers.append("Resolve render-settings apply was requested but no readback exists.")
        return blockers, warnings, {}
    settings = readback.get("renderSettingsReadback") or {}
    requested = plan.get("renderSettings") or {}
    format_codec = readback.get("currentRenderFormatAndCodec") or {}
    settings_error = settings.get("error")
    has_settings_readback = not settings_error
    width = int(settings.get("FormatWidth") or 0) if has_settings_readback else None
    height = int(settings.get("FormatHeight") or 0) if has_settings_readback else None
    fps = float(settings.get("FrameRate") or 0) if has_settings_readback else None
    quality = numeric_quality(settings.get("VideoQuality")) if has_settings_readback else None
    job_delta = readback.get("renderJobCountDelta")

    if not readback.get("setRenderSettingsAccepted"):
        blockers.append("Resolve did not accept SetRenderSettings.")
    if format_codec.get("error"):
        blockers.append(f"Resolve current render format/codec readback failed: {format_codec['error']}")
    elif format_codec.get("format") != readback.get("resolvedFormat") or format_codec.get("codec") != readback.get("resolvedCodec"):
        blockers.append(
            "Resolve current render format/codec readback mismatch: "
            f"{format_codec} != {readback.get('resolvedFormat')}/{readback.get('resolvedCodec')}"
        )
    if settings_error:
        warnings.append(f"Resolve full render settings readback unavailable: {settings_error}")
    else:
        if width != int(requested.get("FormatWidth") or 0):
            blockers.append(f"Resolve render settings readback width mismatch: {width} != {requested.get('FormatWidth')}.")
        if height != int(requested.get("FormatHeight") or 0):
            blockers.append(f"Resolve render settings readback height mismatch: {height} != {requested.get('FormatHeight')}.")
        if abs(float(fps or 0) - float(requested.get("FrameRate") or 0)) > 0.01:
            blockers.append(f"Resolve render settings readback fps mismatch: {fps:g} != {requested.get('FrameRate')}.")
        if quality != numeric_quality(requested.get("VideoQuality")):
            blockers.append(
                f"Resolve render settings readback VideoQuality mismatch: {quality} != {requested.get('VideoQuality')}."
            )
        if not settings.get("ExportVideo"):
            blockers.append("Resolve render settings readback did not keep ExportVideo enabled.")
        if not settings.get("ExportAudio"):
            blockers.append("Resolve render settings readback did not keep ExportAudio enabled.")
    if job_delta not in (0, None):
        blockers.append(f"Resolve render-settings smoke changed render job count by {job_delta}.")
    if job_delta is None:
        warnings.append("Resolve render job count could not be read; no render job id was created by this script.")

    evidence = {
        "readbackWidth": width,
        "readbackHeight": height,
        "readbackFps": fps,
        "readbackVideoQuality": quality,
        "renderJobCountDelta": job_delta,
        "resolvedFormat": readback.get("resolvedFormat"),
        "resolvedCodec": readback.get("resolvedCodec"),
        "currentFormat": format_codec.get("format"),
        "currentCodec": format_codec.get("codec"),
        "currentRenderMode": readback.get("currentRenderMode"),
        "setRenderSettingsAccepted": bool(readback.get("setRenderSettingsAccepted")),
        "fullRenderSettingsReadbackAvailable": has_settings_readback,
    }
    return blockers, warnings, evidence


def audit_structure_prerequisite(structure_report: dict[str, Any] | None, args: argparse.Namespace) -> tuple[list[str], dict[str, Any]]:
    if not args.apply_resolve_settings:
        return [], {}
    if not structure_report:
        return ["Resolve render-settings apply requires a structure prerequisite report."], {}
    summary = structure_report.get("summary") or {}
    proof = structure_report.get("readbackIdentityProof") or {}
    identity_accepted = bool(summary.get("readbackIdentityAccepted") or proof.get("accepted"))
    source_paths_match = bool(summary.get("readbackSourcePathsMatch") or proof.get("sourcePathsMatch"))
    blockers: list[str] = []
    if not identity_accepted:
        blockers.append("Resolve render-settings prerequisite did not have accepted V1/V3/A3 readback identity proof.")
    if not source_paths_match:
        blockers.append("Resolve render-settings prerequisite did not prove V1/V3/A3 source path matches.")
    evidence = {
        "status": structure_report.get("status"),
        "readbackIdentityAccepted": identity_accepted,
        "sourcePathsMatch": source_paths_match,
        "projectName": summary.get("projectName"),
        "timelineName": summary.get("timelineName"),
        "readbackV1ItemCount": summary.get("readbackV1ItemCount"),
        "readbackV3ItemCount": summary.get("readbackV3ItemCount"),
        "readbackA3ItemCount": summary.get("readbackA3ItemCount"),
        "readbackA1ItemCount": summary.get("readbackA1ItemCount"),
        "readbackA2ItemCount": summary.get("readbackA2ItemCount"),
    }
    return blockers, evidence


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Resolve Render Readiness Smoke",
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
        lines.extend(["", "## Blockers"])
        lines.extend(f"- {item}" for item in report["blockers"])
    if report["warnings"]:
        lines.extend(["", "## Warnings"])
        lines.extend(f"- {item}" for item in report["warnings"])
    lines.extend(["", "## Caveats"])
    lines.extend(f"- {item}" for item in report["qualityCaveats"])
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    lines.extend(["", "## Outputs"])
    for key, value in report["outputs"].items():
        lines.append(f"- {key}: `{value}`")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    package_dir = output_dir / "synthetic_render_package"
    package_dir.mkdir(parents=True, exist_ok=True)
    blueprint_path = write_synthetic_blueprint(package_dir, args.fps, args.width, args.height)

    render_args = SimpleNamespace(
        package_dir=str(package_dir),
        project_name=None,
        timeline_name=None,
        target_dir=str(package_dir / "renders"),
        custom_name="no_material_render_settings_contract",
        render_format=args.render_format,
        codec=args.codec,
        video_quality=str(args.video_quality),
        width=args.width,
        height=args.height,
        fps=args.fps,
        export_subtitle=False,
        subtitle_format="BurnIn",
        queue=False,
    )
    plan = prepare_resolve_render.build_plan(render_args)
    plan["dryRun"] = True
    render_plan_path = package_dir / "render_plan.json"
    write_json(render_plan_path, plan)

    blockers, warnings, evidence = audit_plan(plan, args)
    structure_report: dict[str, Any] | None = None
    resolve_settings_readback: dict[str, Any] | None = None
    resolve_readback_evidence: dict[str, Any] = {}
    structure_prerequisite_evidence: dict[str, Any] = {}
    if args.apply_resolve_settings:
        structure_args = SimpleNamespace(
            output_dir=str(output_dir / "resolve_delivery_structure_for_render_settings"),
            overwrite=True,
            apply=True,
            allow_current_project_fallback=False,
            fallback_project_name=None,
            project_name=args.resolve_project_name,
            timeline_name=args.resolve_timeline_name,
            duration_seconds=args.duration_seconds,
            clip_seconds=args.clip_seconds,
            clip_count=args.clip_count,
            fps=args.timeline_fps,
            width=args.timeline_width,
            height=args.timeline_height,
            json=True,
        )
        structure_report = run_resolve_delivery_structure_smoke.build_report(structure_args)
        if str(structure_report.get("status")).startswith("blocked"):
            blockers.extend(f"Resolve structure prerequisite: {item}" for item in structure_report.get("blockers", []))
        else:
            structure_blockers, structure_prerequisite_evidence = audit_structure_prerequisite(structure_report, args)
            blockers.extend(structure_blockers)
            try:
                if not structure_blockers:
                    resolve_settings_readback = apply_resolve_render_settings(
                        plan,
                        structure_report=structure_report,
                        render_format=args.render_format,
                        codec=args.codec,
                    )
            except Exception as exc:  # noqa: BLE001
                blockers.append(f"Resolve render settings apply/readback failed: {exc}")
            readback_blockers, readback_warnings, resolve_readback_evidence = audit_resolve_readback(
                plan,
                resolve_settings_readback,
                args,
            )
            blockers.extend(readback_blockers)
            warnings.extend(readback_warnings)
    status = "blocked" if blockers else "passed_with_warnings" if warnings else "passed"
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "renderSettingsStatus": "blocked" if blockers else "ready",
            "applyResolveSettings": bool(args.apply_resolve_settings),
            "width": evidence["width"],
            "height": evidence["height"],
            "fps": evidence["fps"],
            "videoQuality": evidence["videoQuality"],
            "resolveReadbackWidth": resolve_readback_evidence.get("readbackWidth"),
            "resolveReadbackHeight": resolve_readback_evidence.get("readbackHeight"),
            "resolveReadbackFps": resolve_readback_evidence.get("readbackFps"),
            "resolveReadbackVideoQuality": resolve_readback_evidence.get("readbackVideoQuality"),
            "resolveRenderJobCountDelta": resolve_readback_evidence.get("renderJobCountDelta"),
            "resolveCurrentFormat": resolve_readback_evidence.get("currentFormat"),
            "resolveCurrentCodec": resolve_readback_evidence.get("currentCodec"),
            "resolveSetRenderSettingsAccepted": resolve_readback_evidence.get("setRenderSettingsAccepted"),
            "resolveStructurePrerequisiteReadbackIdentityAccepted": structure_prerequisite_evidence.get(
                "readbackIdentityAccepted"
            ),
            "resolveStructurePrerequisiteSourcePathsMatch": structure_prerequisite_evidence.get("sourcePathsMatch"),
            "resolveFullRenderSettingsReadbackAvailable": resolve_readback_evidence.get(
                "fullRenderSettingsReadbackAvailable"
            ),
            "expectedRealPackageGateBlockers": len(evidence["expectedSyntheticGateBlockers"]),
            "unexpectedGateBlockers": len(evidence["unexpectedGateBlockers"]),
            "blockers": len(blockers),
            "warnings": len(warnings),
        },
        "blockers": blockers,
        "warnings": warnings,
        "renderPlan": {
            "projectName": plan.get("projectName"),
            "timelineName": plan.get("timelineName"),
            "targetDir": plan.get("targetDir"),
            "customName": plan.get("customName"),
            "renderSettings": plan.get("renderSettings"),
            "gate": plan.get("gate"),
            "dryRun": plan.get("dryRun"),
            "queued": plan.get("queued"),
            "started": plan.get("started"),
            "jobId": plan.get("jobId"),
        },
        "resolveStructurePrerequisite": {
            "status": structure_report.get("status") if structure_report else None,
            "summary": structure_report.get("summary") if structure_report else None,
            "readbackIdentityProof": structure_report.get("readbackIdentityProof") if structure_report else None,
            "outputs": structure_report.get("outputs") if structure_report else None,
            "safety": structure_report.get("safety") if structure_report else None,
        },
        "resolveSettingsReadback": resolve_settings_readback,
        "evidence": evidence,
        "structurePrerequisiteEvidence": structure_prerequisite_evidence,
        "resolveReadbackEvidence": resolve_readback_evidence,
        "qualityCaveats": [
            "This smoke validates render-plan settings only; it does not prove a real Resolve timeline or exported MP4.",
            "The missing delivery_audit.json and resolve_audit.json blockers are expected for the synthetic no-material package.",
            "With --apply-resolve-settings it writes only a throwaway Resolve project/timeline and applies/read backs render settings; it still must not queue or start a render.",
            "Real delivery still requires Resolve timeline readback, explicit render approval, render verification, and final MP4 QA.",
        ],
        "outputs": {
            "outputDir": str(output_dir),
            "syntheticPackageDir": str(package_dir),
            "blueprint": str(blueprint_path),
            "renderPlan": str(render_plan_path),
            "reportJson": str(output_dir / "resolve_render_readiness_smoke_report.json"),
            "reportMd": str(output_dir / "resolve_render_readiness_smoke_report.md"),
            "resolveStructurePrerequisiteDir": str(output_dir / "resolve_delivery_structure_for_render_settings")
            if structure_report
            else None,
        },
        "safety": {
            "writesResolve": bool(args.apply_resolve_settings),
            "createsNewResolveProjectOnly": bool(args.apply_resolve_settings),
            "setsResolveRenderSettings": bool(args.apply_resolve_settings and resolve_settings_readback),
            "queuesRender": False,
            "startsRender": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
            "claimsFinalRender": False,
        },
    }
    write_json(output_dir / "resolve_render_readiness_smoke_report.json", report)
    write_markdown(output_dir / "resolve_render_readiness_smoke_report.md", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run no-material Resolve render-plan readiness smoke.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--width", type=int, default=3840)
    parser.add_argument("--height", type=int, default=2160)
    parser.add_argument("--fps", type=float, default=59.94)
    parser.add_argument("--video-quality", type=int, default=80000)
    parser.add_argument("--min-width", type=int, default=3840)
    parser.add_argument("--min-height", type=int, default=2160)
    parser.add_argument("--min-fps", type=float, default=50.0)
    parser.add_argument("--min-video-quality", type=int, default=80000)
    parser.add_argument("--format", dest="render_format", default="mp4")
    parser.add_argument("--codec", default="H.264")
    parser.add_argument("--apply-resolve-settings", action="store_true")
    parser.add_argument("--resolve-project-name")
    parser.add_argument("--resolve-timeline-name")
    parser.add_argument("--duration-seconds", type=float, default=0.8)
    parser.add_argument("--clip-seconds", type=float, default=0.45)
    parser.add_argument("--clip-count", type=int, default=3)
    parser.add_argument("--timeline-fps", type=float, default=59.94)
    parser.add_argument("--timeline-width", type=int, default=3840)
    parser.add_argument("--timeline-height", type=int, default=2160)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"], "warnings": report["warnings"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

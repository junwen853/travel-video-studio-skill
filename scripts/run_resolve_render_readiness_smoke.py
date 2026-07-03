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
    status = "blocked" if blockers else "passed_with_warnings" if warnings else "passed"
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "renderSettingsStatus": "blocked" if blockers else "ready",
            "width": evidence["width"],
            "height": evidence["height"],
            "fps": evidence["fps"],
            "videoQuality": evidence["videoQuality"],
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
        "evidence": evidence,
        "qualityCaveats": [
            "This smoke validates render-plan settings only; it does not prove a real Resolve timeline or exported MP4.",
            "The missing delivery_audit.json and resolve_audit.json blockers are expected for the synthetic no-material package.",
            "Real delivery still requires Resolve timeline readback, explicit render approval, render verification, and final MP4 QA.",
        ],
        "outputs": {
            "outputDir": str(output_dir),
            "syntheticPackageDir": str(package_dir),
            "blueprint": str(blueprint_path),
            "renderPlan": str(render_plan_path),
            "reportJson": str(output_dir / "resolve_render_readiness_smoke_report.json"),
            "reportMd": str(output_dir / "resolve_render_readiness_smoke_report.md"),
        },
        "safety": {
            "writesResolve": False,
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
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"], "warnings": report["warnings"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Run a no-material smoke for the final-render quality bundle audit."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import audit_final_render_quality_bundle


GOOD_REPORT_STATUSES = {
    "render_delivery_verification.json": "passed",
    "visual_audio_style_audit/visual_audio_style_audit.json": "passed",
    "bgm_audio_contract_audit.json": "passed",
    "final_bgm_mix_contract_audit.json": "passed",
    "rendered_subtitle_visibility_contract_audit.json": "passed",
    "rendered_title_visibility_contract_audit.json": "passed",
    "rendered_transition_proof_contract_audit.json": "passed",
    "editorial_watchdown_repair_plan/editorial_watchdown_repair_plan.json": "ready_no_editorial_watchdown_repairs_needed",
    "final_viewer_friction_contract_audit.json": "passed",
    "whole_film_satisfaction_contract_audit.json": "passed",
    "package_integrity_audit.json": "passed",
}


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=False, capture_output=True, text=True)


def require_tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"{name} is required for final-render quality bundle smoke.")
    return path


def generate_video(ffmpeg: str, output: Path, *, good: bool, overwrite: bool) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        if not overwrite:
            return
        output.unlink()
    if good:
        video_source = "testsrc2=s=1920x1080:r=30:d=2.2"
        audio_source = (
            "aevalsrc=0.030*sin(2*PI*220*t)+0.035*sin(2*PI*330*t)+"
            "0.025*sin(2*PI*440*t)+0.020*sin(2*PI*660*t):s=48000:d=2.2"
        )
    else:
        video_source = "color=c=black:s=1080x1920:r=15:d=2.2"
        audio_source = "sine=frequency=440:sample_rate=48000:d=2.2"
    proc = run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y" if overwrite else "-n",
            "-f",
            "lavfi",
            "-i",
            video_source,
            "-f",
            "lavfi",
            "-i",
            audio_source,
            "-t",
            "2.2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            "-movflags",
            "+faststart",
            str(output),
        ]
    )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout).strip())


def write_good_reports(package_dir: Path, output: Path) -> None:
    for rel, status in GOOD_REPORT_STATUSES.items():
        payload: dict[str, Any] = {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "status": status,
            "summary": {
                "syntheticFixtureOnly": True,
                "claimsFinalRender": False,
            },
            "blockers": [],
            "warnings": [],
        }
        if rel == "render_delivery_verification.json":
            payload.update(
                {
                    "output": str(output),
                    "durationSeconds": 2.2,
                    "video": {
                        "width": 1920,
                        "height": 1080,
                        "frameRateValue": 30,
                        "bitrateMbps": 0,
                    },
                    "audio": {"codec": "aac"},
                }
            )
        write_json(package_dir / rel, payload)


def audit_package(package_dir: Path, output: Path | None) -> dict[str, Any]:
    args = SimpleNamespace(
        package_dir=str(package_dir),
        output=str(output) if output else None,
        min_duration_seconds=1.8,
        min_width=1280,
        min_height=720,
        min_fps=24.0,
        min_video_bitrate_mbps=0.0,
        allow_no_audio=False,
        json=True,
    )
    report = audit_final_render_quality_bundle.build_report(args)
    write_json(package_dir / "final_render_quality_bundle_audit.json", report)
    return report


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# No-Material Final Render Quality Bundle Smoke",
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
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    blockers: list[str] = []
    warnings: list[str] = []
    try:
        ffmpeg = require_tool("ffmpeg")
        require_tool("ffprobe")
    except RuntimeError as exc:
        ffmpeg = ""
        blockers.append(str(exc))

    good_report: dict[str, Any] = {}
    bad_report: dict[str, Any] = {}
    if not blockers:
        good_package = output_dir / "good_final_render_package"
        good_output = good_package / "renders" / "good_final_render_fixture.mp4"
        bad_package = output_dir / "bad_final_render_package"
        bad_output = bad_package / "renders" / "bad_final_render_fixture.mp4"
        generate_video(ffmpeg, good_output, good=True, overwrite=args.overwrite)
        generate_video(ffmpeg, bad_output, good=False, overwrite=args.overwrite)
        write_good_reports(good_package, good_output)
        good_report = audit_package(good_package, good_output)
        bad_report = audit_package(bad_package, bad_output)

    good_summary = good_report.get("summary") if isinstance(good_report.get("summary"), dict) else {}
    bad_summary = bad_report.get("summary") if isinstance(bad_report.get("summary"), dict) else {}
    good_passed = good_report.get("status") == "passed"
    bad_trap_blocked = str(bad_report.get("status") or "").startswith("blocked") and len(bad_report.get("blockers") or []) >= 3
    if not good_passed:
        blockers.extend(f"good_final_render_quality_bundle: {item}" for item in good_report.get("blockers", ["not audited"]))
    if not bad_trap_blocked:
        blockers.append("bad_final_render_quality_bundle: missing reports/weak output trap did not block strongly enough")

    status = "blocked" if blockers else "passed_with_warnings" if warnings else "passed"
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "goodFinalRenderQualityBundlePassed": good_passed,
            "badFinalRenderQualityBundleTrapBlocked": bad_trap_blocked,
            "badFinalRenderQualityBundleTrapBlockerCount": len(bad_report.get("blockers") or []),
            "goodFinalRenderQualityBundleReady": good_summary.get("finalRenderQualityBundleReady"),
            "goodAllRequiredReportsPassed": good_summary.get("allRequiredReportsPassed"),
            "goodOutputMatchesRenderVerification": good_summary.get("outputMatchesRenderVerification"),
            "badOutputMatchesRenderVerification": bad_summary.get("outputMatchesRenderVerification"),
            "requiresActualFinalMp4": True,
            "requiresRenderReportBundle": True,
            "claimsDaVinciLevelWithoutBundle": False,
            "claimsFinalRenderQualityFromNoMaterial": False,
            "blockers": len(blockers),
            "warnings": len(warnings),
        },
        "blockers": blockers,
        "warnings": warnings,
        "goodAudit": {
            "status": good_report.get("status"),
            "summary": good_summary,
            "blockers": good_report.get("blockers") or [],
        },
        "badAudit": {
            "status": bad_report.get("status"),
            "summary": bad_summary,
            "blockers": bad_report.get("blockers") or [],
        },
        "outputs": {
            "outputDir": str(output_dir),
            "reportJson": str(output_dir / "no_material_final_render_quality_bundle_smoke_report.json"),
            "reportMd": str(output_dir / "no_material_final_render_quality_bundle_smoke_report.md"),
        },
        "safety": {
            "writesResolve": False,
            "queuesRender": False,
            "startsRender": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
            "usesUserFootage": False,
            "claimsFinalRenderQualityFromNoMaterial": False,
        },
    }
    write_json(output_dir / "no_material_final_render_quality_bundle_smoke_report.json", report)
    write_markdown(output_dir / "no_material_final_render_quality_bundle_smoke_report.md", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run no-material final render quality bundle smoke.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"No-material final render quality bundle smoke: {report['status']}")
        for blocker in report.get("blockers") or []:
            print(f"BLOCKER: {blocker}")
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

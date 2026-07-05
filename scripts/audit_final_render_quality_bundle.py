#!/usr/bin/env python3
"""Aggregate final-render proof before claiming a DaVinci-level delivery."""

from __future__ import annotations

import argparse
import json
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any


REPORTS = {
    "render_delivery_verification": {
        "path": "render_delivery_verification.json",
        "accepted": {"passed"},
        "required": True,
    },
    "visual_audio_style_audit": {
        "path": "visual_audio_style_audit/visual_audio_style_audit.json",
        "accepted": {"passed"},
        "required": True,
    },
    "bgm_audio_contract_audit": {
        "path": "bgm_audio_contract_audit.json",
        "accepted": {"passed", "passed_with_warnings"},
        "required": True,
    },
    "final_bgm_mix_contract_audit": {
        "path": "final_bgm_mix_contract_audit.json",
        "accepted": {"passed"},
        "required": True,
    },
    "rendered_subtitle_visibility_contract_audit": {
        "path": "rendered_subtitle_visibility_contract_audit.json",
        "accepted": {"passed"},
        "required": True,
    },
    "rendered_title_visibility_contract_audit": {
        "path": "rendered_title_visibility_contract_audit.json",
        "accepted": {"passed"},
        "required": True,
    },
    "rendered_transition_proof_contract_audit": {
        "path": "rendered_transition_proof_contract_audit.json",
        "accepted": {"passed"},
        "required": True,
    },
    "editorial_watchdown_repair_plan": {
        "path": "editorial_watchdown_repair_plan/editorial_watchdown_repair_plan.json",
        "accepted": {"ready_no_editorial_watchdown_repairs_needed"},
        "required": True,
    },
    "final_viewer_friction_contract_audit": {
        "path": "final_viewer_friction_contract_audit.json",
        "accepted": {"passed"},
        "required": True,
    },
    "whole_film_satisfaction_contract_audit": {
        "path": "whole_film_satisfaction_contract_audit.json",
        "accepted": {"passed"},
        "required": True,
    },
    "package_integrity_audit": {
        "path": "package_integrity_audit.json",
        "accepted": {"passed"},
        "required": True,
    },
}


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    return data if isinstance(data, dict) else {}


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_capture(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=False, capture_output=True, text=True)


def ffprobe(path: Path) -> tuple[dict[str, Any], str | None]:
    result = run_capture(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)])
    if result.returncode != 0:
        return {}, (result.stderr or result.stdout).strip()
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        return {}, f"Unable to parse ffprobe JSON: {exc}"
    return data if isinstance(data, dict) else {}, None


def frame_rate_value(value: str | None) -> float | None:
    if not value or value == "0/0":
        return None
    if "/" in value:
        num, den = value.split("/", 1)
        try:
            denominator = float(den)
            return float(num) / denominator if denominator else None
        except ValueError:
            return None
    try:
        return float(value)
    except ValueError:
        return None


def infer_output(package_dir: Path, explicit: str | None) -> Path | None:
    if explicit:
        return Path(explicit).expanduser().resolve()
    for report_name in ("render_delivery_verification.json", "FINAL_DELIVERY_REPORT.json"):
        report = load_json(package_dir / report_name)
        candidate = report.get("output") or report.get("finalOutput")
        if candidate:
            path = Path(str(candidate)).expanduser()
            if path.exists():
                return path.resolve()
    renders = sorted((package_dir / "renders").glob("*.mp4"), key=lambda path: path.stat().st_mtime, reverse=True)
    return renders[0].resolve() if renders else None


def status_of(report: dict[str, Any]) -> str | None:
    status = report.get("status")
    return str(status) if status is not None else None


def report_output_path(report: dict[str, Any]) -> Path | None:
    value = report.get("output") or report.get("finalOutput")
    if not value:
        return None
    return Path(str(value)).expanduser().resolve()


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    package_dir = Path(args.package_dir).expanduser().resolve()
    output = infer_output(package_dir, args.output)
    blockers: list[str] = []
    warnings: list[str] = []

    if not output:
        blockers.append("No final output MP4 could be inferred. Pass --output.")
    elif not output.exists():
        blockers.append(f"Final output MP4 does not exist: {output}")

    probe: dict[str, Any] = {}
    video_stream: dict[str, Any] = {}
    audio_stream: dict[str, Any] = {}
    duration = 0.0
    fps = None
    video_bitrate_mbps = 0.0
    if output and output.exists():
        probe, probe_error = ffprobe(output)
        if probe_error:
            blockers.append(f"ffprobe failed for final output: {probe_error}")
        else:
            duration = float((probe.get("format") or {}).get("duration") or 0.0)
            video_stream = next((row for row in probe.get("streams", []) if row.get("codec_type") == "video"), {})
            audio_stream = next((row for row in probe.get("streams", []) if row.get("codec_type") == "audio"), {})
            fps = frame_rate_value(video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate"))
            video_bitrate_mbps = round(float(video_stream.get("bit_rate") or 0.0) / 1_000_000, 3)
            if not video_stream:
                blockers.append("Final output has no video stream.")
            if not audio_stream and not args.allow_no_audio:
                blockers.append("Final output has no audio stream.")
            if duration < args.min_duration_seconds:
                blockers.append(
                    f"Final output duration {duration:.3f}s is below required {args.min_duration_seconds:.3f}s."
                )
            if int(video_stream.get("width") or 0) < args.min_width:
                blockers.append(f"Final output width {video_stream.get('width')} is below {args.min_width}.")
            if int(video_stream.get("height") or 0) < args.min_height:
                blockers.append(f"Final output height {video_stream.get('height')} is below {args.min_height}.")
            if args.min_fps and (fps is None or fps < args.min_fps):
                blockers.append(f"Final output FPS {fps} is below {args.min_fps}.")
            if args.min_video_bitrate_mbps and video_bitrate_mbps < args.min_video_bitrate_mbps:
                blockers.append(
                    f"Final output video bitrate {video_bitrate_mbps:.3f} Mbps is below "
                    f"{args.min_video_bitrate_mbps:.3f} Mbps."
                )

    report_rows: dict[str, dict[str, Any]] = {}
    passed_required_reports = 0
    total_required_reports = 0
    for name, spec in REPORTS.items():
        path = package_dir / str(spec["path"])
        report = load_json(path)
        status = status_of(report)
        accepted = set(spec["accepted"])
        required = bool(spec["required"])
        if required:
            total_required_reports += 1
        output_path = report_output_path(report)
        output_matches = (
            output_path is None
            or output is None
            or output_path == output.resolve()
        )
        passed = bool(path.exists() and status in accepted and output_matches)
        if required and passed:
            passed_required_reports += 1
        if required and not passed:
            if not path.exists():
                blockers.append(f"{name} is missing: {path}")
            elif status not in accepted:
                blockers.append(f"{name} status `{status}` is not accepted; expected {sorted(accepted)}.")
            elif not output_matches:
                blockers.append(f"{name} points at a different output: {output_path} != {output}")
        report_rows[name] = {
            "path": str(path),
            "exists": path.exists(),
            "status": status,
            "acceptedStatuses": sorted(accepted),
            "required": required,
            "output": str(output_path) if output_path else None,
            "outputMatchesFinal": output_matches,
            "passed": passed,
            "summary": report.get("summary") if isinstance(report.get("summary"), dict) else {},
            "blockers": report.get("blockers") if isinstance(report.get("blockers"), list) else [],
            "warnings": report.get("warnings") if isinstance(report.get("warnings"), list) else [],
        }

    render_verification = load_json(package_dir / "render_delivery_verification.json")
    render_output = report_output_path(render_verification)
    output_matches_render_verification = bool(
        output
        and render_output
        and output.exists()
        and render_output == output.resolve()
    )
    if not output_matches_render_verification:
        blockers.append("render_delivery_verification.json is not bound to the inferred final output MP4.")

    status = "blocked" if blockers else "passed_with_warnings" if warnings else "passed"
    summary = {
        "finalRenderQualityBundleReady": status == "passed",
        "requiresActualFinalMp4": True,
        "output": str(output) if output else None,
        "outputExists": bool(output and output.exists()),
        "outputMatchesRenderVerification": output_matches_render_verification,
        "durationSeconds": round(duration, 3),
        "width": int(video_stream.get("width") or 0),
        "height": int(video_stream.get("height") or 0),
        "fps": fps,
        "videoBitrateMbps": video_bitrate_mbps,
        "audioStreamPresent": bool(audio_stream),
        "passedRequiredReports": passed_required_reports,
        "totalRequiredReports": total_required_reports,
        "allRequiredReportsPassed": passed_required_reports == total_required_reports,
        "renderDeliveryPassed": report_rows["render_delivery_verification"]["passed"],
        "visualAudioStylePassed": report_rows["visual_audio_style_audit"]["passed"],
        "bgmAudioContractPassed": report_rows["bgm_audio_contract_audit"]["passed"],
        "finalBgmMixPassed": report_rows["final_bgm_mix_contract_audit"]["passed"],
        "renderedSubtitleVisibilityPassed": report_rows["rendered_subtitle_visibility_contract_audit"]["passed"],
        "renderedTitleVisibilityPassed": report_rows["rendered_title_visibility_contract_audit"]["passed"],
        "renderedTransitionProofPassed": report_rows["rendered_transition_proof_contract_audit"]["passed"],
        "editorialWatchdownClosed": report_rows["editorial_watchdown_repair_plan"]["passed"],
        "finalViewerFrictionPassed": report_rows["final_viewer_friction_contract_audit"]["passed"],
        "wholeFilmSatisfactionPassed": report_rows["whole_film_satisfaction_contract_audit"]["passed"],
        "packageIntegrityPassed": report_rows["package_integrity_audit"]["passed"],
        "claimsDaVinciLevelWithoutBundle": False,
        "blockers": len(blockers),
        "warnings": len(warnings),
    }
    return {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "packageDir": str(package_dir),
        "summary": summary,
        "reports": report_rows,
        "blockers": blockers,
        "warnings": warnings,
        "safety": {
            "writesResolve": False,
            "queuesRender": False,
            "startsRender": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
        },
    }


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Final Render Quality Bundle Audit",
        "",
        f"Status: `{report['status']}`",
        f"Package: `{report['packageDir']}`",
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
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit final-render proof as one delivery-quality bundle.")
    parser.add_argument("--package-dir", required=True)
    parser.add_argument("--output")
    parser.add_argument("--min-duration-seconds", type=float, default=1190.0)
    parser.add_argument("--min-width", type=int, default=3840)
    parser.add_argument("--min-height", type=int, default=2160)
    parser.add_argument("--min-fps", type=float, default=50.0)
    parser.add_argument("--min-video-bitrate-mbps", type=float, default=60.0)
    parser.add_argument("--allow-no-audio", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    package_dir = Path(args.package_dir).expanduser().resolve()
    report = build_report(args)
    write_json(package_dir / "final_render_quality_bundle_audit.json", report)
    write_markdown(package_dir / "final_render_quality_bundle_audit.md", report)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"Final render quality bundle audit: {report['status']}")
        for blocker in report.get("blockers") or []:
            print(f"BLOCKER: {blocker}")
    return 0 if report["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())

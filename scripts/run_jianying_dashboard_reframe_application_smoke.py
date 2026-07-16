#!/usr/bin/env python3
"""Smoke-test Jianying dashboard-reframe application without user media."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


SCRIPT_DIR = Path(__file__).resolve().parent
APPLIER = SCRIPT_DIR / "apply_jianying_dashboard_reframe_plan.py"
DASHBOARD_RENDER_AUDIT = SCRIPT_DIR / "audit_dashboard_reframe_render.py"


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)


def build_report(output_dir: Path) -> dict[str, Any]:
    source = str(output_dir / "dashboard.mp4")
    repaired_render = output_dir / "dashboard-repaired.mp4"
    source_result = run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=0x77aadd:s=640x360:r=30:d=2",
            "-vf",
            "drawbox=x=0:y=270:w=640:h=90:color=black:t=fill",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            source,
        ]
    )
    if source_result.returncode != 0:
        raise RuntimeError(source_result.stderr.strip() or "failed to build dashboard source fixture")
    repair_result = run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            source,
            "-vf",
            "crop=640:270:0:0,scale=640:360",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(repaired_render),
        ]
    )
    if repair_result.returncode != 0:
        raise RuntimeError(repair_result.stderr.strip() or "failed to build repaired render fixture")
    visual = output_dir / "visual.json"
    plan = output_dir / "dashboard-plan.json"
    approved = output_dir / "approved.json"
    output = output_dir / "reframed.json"
    report_path = output_dir / "application.json"
    write_json(
        visual,
        {
            "canvas": {"width": 3840, "height": 2160, "fps": 60},
            "clips": [
                {
                    "path": source,
                    "sourceStartSeconds": 0.0,
                    "timelineStartSeconds": 0.0,
                    "durationSeconds": 2.0,
                    "volume": 0.0,
                }
            ],
        },
    )
    write_json(
        plan,
        {
            "clipRows": [
                {
                    "sourcePath": source,
                    "dashboardObstructionDetected": True,
                    "confidence": "high",
                    "cropBottomFraction": 0.25,
                    "resolveTransformReferenceHeight": 2160,
                    "resolveTransform": {"ZoomX": 1.33333, "ZoomY": 1.33333, "Pan": 0, "Tilt": -360},
                }
            ]
        },
    )
    write_json(approved, {"approvedSourcePaths": [source]})
    good = run(
        [
            sys.executable,
            str(APPLIER),
            "--visual-spec",
            str(visual),
            "--dashboard-plan",
            str(plan),
            "--approved-sources",
            str(approved),
            "--output",
            str(output),
            "--report",
            str(report_path),
            "--json",
        ]
    )
    payload = json.loads(output.read_text(encoding="utf-8")) if output.exists() else {}
    clip = (payload.get("clips") or [{}])[0]
    rendered_pixel_audit = run(
        [
            sys.executable,
            str(DASHBOARD_RENDER_AUDIT),
            "--spec",
            str(output),
            "--render",
            str(repaired_render),
            "--output",
            str(output_dir / "dashboard-render-audit.json"),
            "--json",
        ]
    )
    unrepaired_pixel_audit = run(
        [
            sys.executable,
            str(DASHBOARD_RENDER_AUDIT),
            "--spec",
            str(output),
            "--render",
            source,
            "--json",
        ]
    )
    write_json(output_dir / "bad-approved.json", {"approvedSourcePaths": [str(output_dir / "unknown.mp4")]})
    bad = run(
        [
            sys.executable,
            str(APPLIER),
            "--visual-spec",
            str(visual),
            "--dashboard-plan",
            str(plan),
            "--approved-sources",
            str(output_dir / "bad-approved.json"),
            "--output",
            str(output_dir / "must-not-exist.json"),
            "--report",
            str(output_dir / "blocked-report.json"),
            "--json",
        ]
    )
    summary = {
        "reviewedDashboardSourceApplied": good.returncode == 0 and clip.get("dashboardReframeApplied") is True,
        "jianyingScaleConverted": abs(float(clip.get("scaleX") or 0.0) - 1.33333) < 0.00001,
        "jianyingVerticalShiftConverted": abs(float(clip.get("transformY") or 0.0) + 1.0 / 3.0) < 0.00001,
        "finalRenderPixelReviewRequired": bool(
            (clip.get("dashboardReframe") or {}).get("finalRenderPixelReviewRequired")
        ),
        "jianyingRenderedPixelProofPassed": rendered_pixel_audit.returncode == 0,
        "unrepairedRenderTrapBlocked": unrepaired_pixel_audit.returncode == 2,
        "unknownApprovalTrapBlocked": bad.returncode == 2,
        "modifiesSourceMedia": False,
        "claimsFinalTravelFilm": False,
    }
    passed = (
        summary["reviewedDashboardSourceApplied"]
        and summary["jianyingScaleConverted"]
        and summary["jianyingVerticalShiftConverted"]
        and summary["finalRenderPixelReviewRequired"]
        and summary["jianyingRenderedPixelProofPassed"]
        and summary["unrepairedRenderTrapBlocked"]
        and summary["unknownApprovalTrapBlocked"]
        and not summary["modifiesSourceMedia"]
        and not summary["claimsFinalTravelFilm"]
    )
    report = {
        "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": "passed" if passed else "blocked",
        "summary": summary,
        "blockers": [] if passed else ["Jianying dashboard-reframe application smoke failed"],
    }
    write_json(output_dir / "jianying_dashboard_reframe_application_smoke.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test Jianying dashboard reframe application.")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    output_dir = args.output_dir.expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    if output_dir.exists() and any(output_dir.iterdir()):
        raise SystemExit(f"output directory is not empty: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    report = build_report(output_dir)
    print(json.dumps(report if args.json else {"status": report["status"], "summary": report["summary"]}, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())

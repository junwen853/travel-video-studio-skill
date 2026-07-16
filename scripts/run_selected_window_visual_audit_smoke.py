#!/usr/bin/env python3
"""Smoke-test exact selected-window visual QA without user media."""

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
AUDITOR = SCRIPT_DIR / "audit_jianying_selected_windows.py"


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run(command: list[str], *, allow_failure: bool = False) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(command, capture_output=True, text=True, timeout=120, check=False)
    if result.returncode != 0 and not allow_failure:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "command failed")
    return result


def make_fixture_media(output_dir: Path) -> dict[str, Path]:
    media = output_dir / "media"
    media.mkdir(parents=True, exist_ok=True)
    good = media / "good.mp4"
    obstructed = media / "tail-obstructed.mp4"
    black = media / "black.mp4"
    repetitive = media / "repetitive-static.mp4"
    dashboard = media / "dashboard-obstructed.mp4"

    run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=640x360:r=30:d=3",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(good),
        ]
    )
    run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=640x360:r=30:d=2.25",
            "-f",
            "lavfi",
            "-i",
            "color=c=0x3a2d25:s=640x360:r=30:d=0.75",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0[out]",
            "-map",
            "[out]",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(obstructed),
        ]
    )
    run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=640x360:r=30:d=3",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(black),
        ]
    )
    run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "smptebars=size=640x360:rate=30",
            "-t",
            "12",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(repetitive),
        ]
    )
    run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=640x220:r=30:d=3",
            "-f",
            "lavfi",
            "-i",
            "color=c=0x302c29:s=640x140:r=30:d=3",
            "-filter_complex",
            "[0:v][1:v]vstack=inputs=2[out]",
            "-map",
            "[out]",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(dashboard),
        ]
    )
    return {
        "good": good,
        "obstructed": obstructed,
        "black": black,
        "repetitive": repetitive,
        "dashboard": dashboard,
    }


def build_report(output_dir: Path) -> dict[str, Any]:
    media = make_fixture_media(output_dir)
    spec = output_dir / "fixture-spec.json"
    write_json(
        spec,
        {
            "clips": [
                {
                    "path": str(media["good"]),
                    "sourceStartSeconds": 0.0,
                    "durationSeconds": 3.0,
                    "timelineStartSeconds": 0.0,
                    "phase": "fixture",
                    "role": "good",
                },
                {
                    "path": str(media["obstructed"]),
                    "sourceStartSeconds": 0.0,
                    "durationSeconds": 3.0,
                    "timelineStartSeconds": 3.0,
                    "phase": "fixture",
                    "role": "tail_obstruction_trap",
                },
                {
                    "path": str(media["black"]),
                    "sourceStartSeconds": 0.0,
                    "durationSeconds": 3.0,
                    "timelineStartSeconds": 6.0,
                    "phase": "fixture",
                    "role": "black_frame_trap",
                },
                *[
                    {
                        "path": str(media["repetitive"]),
                        "sourceStartSeconds": float(index * 3),
                        "durationSeconds": 2.5,
                        "timelineStartSeconds": float(9 + index * 2.5),
                        "phase": "fixture",
                        "role": "same_source_repetition_trap",
                    }
                    for index in range(4)
                ],
                {
                    "path": str(media["dashboard"]),
                    "sourceStartSeconds": 0.0,
                    "durationSeconds": 3.0,
                    "timelineStartSeconds": 19.0,
                    "phase": "fixture",
                    "role": "dashboard_obstruction_trap",
                },
            ]
        },
    )
    audit_dir = output_dir / "audit"
    result = run(
        [
            sys.executable,
            str(AUDITOR),
            "--spec",
            str(spec),
            "--output-dir",
            str(audit_dir),
            "--workers",
            "2",
            "--extract-flagged",
            "--json",
        ],
        allow_failure=True,
    )
    audit = json.loads((audit_dir / "selected_window_visual_audit.json").read_text(encoding="utf-8"))
    by_role = {str(row.get("role")): row for row in audit.get("rows") or []}
    obstruction_flags = set((by_role.get("tail_obstruction_trap") or {}).get("reviewFlags") or [])
    black_blockers = set((by_role.get("black_frame_trap") or {}).get("blockers") or [])
    duplicate_clusters = audit.get("sameSourceNearDuplicateClusters") or []
    repetitive_cluster = next(
        (row for row in duplicate_clusters if row.get("sourcePath") == str(media["repetitive"])),
        {},
    )
    dashboard_blockers = set((by_role.get("dashboard_obstruction_trap") or {}).get("blockers") or [])
    dashboard_review = set((by_role.get("dashboard_obstruction_trap") or {}).get("reviewFlags") or [])
    summary = {
        "goodWindowPassed": (by_role.get("good") or {}).get("status") == "passed",
        "tailObstructionTrapFlagged": bool(
            {
                "tail_low_detail_or_possible_obstruction",
                "tail_luma_collapse_or_obstruction",
            }
            & obstruction_flags
        ),
        "blackFrameTrapBlocked": bool(black_blockers),
        "sameSourceNearDuplicateTrapBlocked": int(repetitive_cluster.get("windowCount") or 0) == 4,
        "sameSourceNearDuplicateClusterCount": int(
            (audit.get("summary") or {}).get("sameSourceNearDuplicateClusterCount") or 0
        ),
        "maxSimilarWindowsInSourceCluster": int(
            (audit.get("summary") or {}).get("maxSimilarWindowsInSourceCluster") or 0
        ),
        "dashboardObstructionTrapFlagged": (
            "persistent_lower_frame_dashboard_or_vehicle_obstruction" in dashboard_review
        ),
        "dashboardObstructionTrapRoutedToSourcePersistenceReview": (
            "persistent_lower_frame_dashboard_or_vehicle_obstruction" in dashboard_review
            and "persistent_lower_frame_dashboard_without_reframe" not in dashboard_blockers
        ),
        "auditorReturnedBlockingExit": result.returncode == 1,
        "flaggedContactRendered": (audit_dir / "flagged-contacts" / "clip-0002.jpg").exists(),
        "usesUserMedia": False,
        "claimsFinalTravelFilm": False,
    }
    passed = (
        summary["goodWindowPassed"]
        and summary["tailObstructionTrapFlagged"]
        and summary["blackFrameTrapBlocked"]
        and summary["sameSourceNearDuplicateTrapBlocked"]
        and summary["sameSourceNearDuplicateClusterCount"] >= 1
        and summary["maxSimilarWindowsInSourceCluster"] >= 4
        and summary["dashboardObstructionTrapFlagged"]
        and summary["dashboardObstructionTrapRoutedToSourcePersistenceReview"]
        and summary["auditorReturnedBlockingExit"]
        and summary["flaggedContactRendered"]
        and not summary["usesUserMedia"]
        and not summary["claimsFinalTravelFilm"]
    )
    report = {
        "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": "passed" if passed else "blocked",
        "summary": summary,
        "audit": str(audit_dir / "selected_window_visual_audit.json"),
        "blockers": [] if passed else ["selected-window visual audit smoke failed"],
        "safety": {
            "usesUserMedia": False,
            "launchesJianying": False,
            "writesRealDraftRoot": False,
            "modifiesSourceMedia": False,
        },
    }
    write_json(output_dir / "selected_window_visual_audit_smoke.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test selected-window pixel QA.")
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
    try:
        report = build_report(output_dir)
    except Exception as error:  # noqa: BLE001
        print(json.dumps({"status": "blocked", "error": str(error)}, ensure_ascii=False))
        return 2
    print(json.dumps(report if args.json else {"status": report["status"], "summary": report["summary"]}, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())

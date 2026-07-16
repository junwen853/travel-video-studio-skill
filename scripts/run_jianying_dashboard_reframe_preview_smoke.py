#!/usr/bin/env python3
"""Regression-test exact source mapping in dashboard preview generation."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


SCRIPT_DIR = Path(__file__).resolve().parent
PREVIEWER = SCRIPT_DIR / "prepare_jianying_dashboard_reframe_preview.py"


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, check=False, timeout=180)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def make_fixture(path: Path, color: str) -> None:
    result = run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s=640x360:r=30:d=3",
            "-vf",
            "drawbox=x=0:y=270:w=640:h=90:color=black:t=fill",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ]
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "fixture generation failed")


def mean_rgb(path: Path) -> tuple[int, int, int]:
    result = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(path),
            "-vf",
            "crop=iw:ih*0.5:0:0,scale=1:1,format=rgb24",
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-",
        ],
        capture_output=True,
        check=False,
        timeout=60,
    )
    if result.returncode != 0 or len(result.stdout) < 3:
        raise RuntimeError(result.stderr.decode("utf-8", "replace").strip() or "RGB probe failed")
    return tuple(result.stdout[:3])


def build_report(output_dir: Path) -> dict[str, Any]:
    source_red = output_dir / "source-red.mp4"
    source_blue = output_dir / "source-blue.mp4"
    make_fixture(source_red, "red")
    make_fixture(source_blue, "blue")
    hashes_before = {str(path): sha256(path) for path in (source_red, source_blue)}
    plan = output_dir / "dashboard-plan.json"
    rows = []
    for path in (source_red, source_blue):
        rows.append(
            {
                "sourcePath": str(path),
                "sourceName": path.name,
                "durationSeconds": 3.0,
                "sampleTimesSeconds": [0.5, 1.5, 2.5],
                "dashboardObstructionDetected": True,
                "confidence": "high",
                "cropBottomFraction": 0.25,
                "resolveTransform": {"ZoomX": 1.333333, "ZoomY": 1.333333, "Tilt": -240.0},
            }
        )
    write_json(plan, {"status": "passed", "clipRows": rows})
    preview_dir = output_dir / "preview"
    result = run(
        [
            sys.executable,
            str(PREVIEWER),
            "--plan",
            str(plan),
            "--output-dir",
            str(preview_dir),
            "--rows-per-page",
            "2",
            "--json",
        ]
    )
    manifest_path = preview_dir / "dashboard_reframe_preview_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    manifest_rows = manifest.get("rows") or []
    first_rgb = mean_rgb(Path(manifest_rows[0]["originalFramePaths"][0])) if len(manifest_rows) > 0 else (0, 0, 0)
    second_rgb = mean_rgb(Path(manifest_rows[1]["originalFramePaths"][0])) if len(manifest_rows) > 1 else (0, 0, 0)
    hashes_after = {str(path): sha256(path) for path in (source_red, source_blue)}
    summary = {
        "previewerPassed": result.returncode == 0 and manifest.get("status") == "passed",
        "candidateOrderMatchesPlan": [row.get("sourceName") for row in manifest_rows] == ["source-red.mp4", "source-blue.mp4"],
        "allSampleTimesRendered": len(manifest_rows) == 2
        and all(len(row.get("originalFramePaths") or []) == 3 for row in manifest_rows)
        and all(len(row.get("reframedFramePaths") or []) == 3 for row in manifest_rows),
        "redCandidateRemainsRed": first_rgb[0] > first_rgb[2] + 80,
        "blueCandidateRemainsBlue": second_rgb[2] > second_rgb[0] + 80,
        "sourceMediaByteIdentical": hashes_before == hashes_after,
        "reviewPagesCreated": len(manifest.get("pagePaths") or []) == 1,
        "appliesDraftTransforms": False,
        "claimsHumanVisualApproval": False,
    }
    passed = all(value is True for key, value in summary.items() if key not in {"appliesDraftTransforms", "claimsHumanVisualApproval"})
    passed = passed and summary["appliesDraftTransforms"] is False and summary["claimsHumanVisualApproval"] is False
    report = {
        "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": "passed" if passed else "blocked",
        "summary": summary,
        "meanRgb": {"redCandidate": first_rgb, "blueCandidate": second_rgb},
        "blockers": [] if passed else ["dashboard reframe preview mapping smoke failed"],
    }
    write_json(output_dir / "dashboard_reframe_preview_smoke.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test dashboard preview source mapping.")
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

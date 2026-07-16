#!/usr/bin/env python3
"""Build deterministic before/after review sheets for dashboard reframes."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, check=False)


def run_checked(command: list[str], context: str) -> None:
    result = run(command)
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or "unknown ffmpeg error"
        raise RuntimeError(f"{context}: {detail}")


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def source_snapshot(path: Path) -> dict[str, int]:
    stat = path.stat()
    return {"size": stat.st_size, "mtimeNs": stat.st_mtime_ns}


def extract_frame(source: Path, second: float, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    run_checked(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-ss",
            f"{second:.6f}",
            "-i",
            str(source),
            "-map",
            "0:v:0",
            "-frames:v",
            "1",
            "-vf",
            "scale=960:540:force_original_aspect_ratio=decrease,"
            "pad=960:540:(ow-iw)/2:(oh-ih)/2:black,setsar=1",
            "-q:v",
            "2",
            str(output),
        ],
        f"extract {source.name} at {second:.3f}s",
    )


def render_reframed(source_frame: Path, crop_fraction: float, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    keep = max(0.50, min(1.0, 1.0 - crop_fraction))
    video_filter = (
        f"crop=trunc(iw*{keep:.6f}/2)*2:trunc(ih*{keep:.6f}/2)*2:"
        "(iw-ow)/2:0,scale=320:180:flags=lanczos,setsar=1"
    )
    run_checked(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source_frame),
            "-frames:v",
            "1",
            "-vf",
            video_filter,
            "-q:v",
            "3",
            str(output),
        ],
        f"render reframe {source_frame.name}",
    )


def stack_images(
    inputs: list[Path],
    output: Path,
    direction: str,
    labels: list[str] | None = None,
    scale: str | None = None,
) -> None:
    if not inputs:
        raise ValueError("cannot stack an empty image list")
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    for path in inputs:
        command.extend(["-i", str(path)])
    filters = []
    streams = []
    for index in range(len(inputs)):
        chain = f"[{index}:v]setsar=1"
        if scale:
            chain += f",scale={scale}:flags=lanczos"
        if labels and index < len(labels):
            escaped = labels[index].replace("\\", "\\\\").replace("'", "\\'").replace(":", "\\:")
            chain += (
                f",drawtext=text='{escaped}':x=8:y=8:fontsize=18:fontcolor=white:"
                "box=1:boxcolor=black@0.60:boxborderw=4"
            )
        label = f"s{index}"
        filters.append(f"{chain}[{label}]")
        streams.append(f"[{label}]")
    stack_filter = "hstack" if direction == "horizontal" else "vstack"
    filters.append(f"{''.join(streams)}{stack_filter}=inputs={len(inputs)}[out]")
    command.extend(
        [
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[out]",
            "-frames:v",
            "1",
            "-q:v",
            "3",
            str(output),
        ]
    )
    result = run(command)
    if result.returncode == 0:
        return
    if labels:
        stack_images(inputs, output, direction, labels=None, scale=scale)
        return
    detail = result.stderr.strip() or result.stdout.strip() or "unknown ffmpeg error"
    raise RuntimeError(f"stack images into {output.name}: {detail}")


def candidate_rows(plan: dict[str, Any]) -> list[dict[str, Any]]:
    rows = plan.get("clipRows")
    if not isinstance(rows, list):
        raise ValueError("dashboard plan must contain clipRows")
    return [row for row in rows if isinstance(row, dict) and row.get("dashboardObstructionDetected") is True]


def build_preview(plan_path: Path, output_dir: Path, rows_per_page: int) -> dict[str, Any]:
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    rows = candidate_rows(plan)
    if not rows:
        raise ValueError("dashboard plan has no detected candidates")

    snapshots: dict[str, dict[str, int]] = {}
    manifest_rows: list[dict[str, Any]] = []
    pair_paths: list[Path] = []
    for candidate_index, row in enumerate(rows, start=1):
        source = Path(str(row.get("sourcePath") or "")).expanduser().resolve()
        if not source.is_file():
            raise FileNotFoundError(source)
        snapshots.setdefault(str(source), source_snapshot(source))
        sample_times = [float(value) for value in row.get("sampleTimesSeconds") or []]
        if not sample_times:
            sample_times = [max(0.0, float(row.get("durationSeconds") or 0.0) / 2.0)]
        crop_fraction = float(row.get("cropBottomFraction") or 0.0)
        original_frames: list[Path] = []
        reframed_frames: list[Path] = []
        labels_original: list[str] = []
        labels_reframed: list[str] = []
        for sample_index, second in enumerate(sample_times, start=1):
            original = output_dir / "original-frames" / f"c{candidate_index:03d}-s{sample_index:02d}.jpg"
            reframed = output_dir / "reframed-frames" / f"c{candidate_index:03d}-s{sample_index:02d}.jpg"
            extract_frame(source, second, original)
            render_reframed(original, crop_fraction, reframed)
            original_frames.append(original)
            reframed_frames.append(reframed)
            labels_original.append(f"C{candidate_index:03d} O {second:.3f}s")
            labels_reframed.append(f"C{candidate_index:03d} R {second:.3f}s")

        original_strip = output_dir / "candidate-strips" / f"c{candidate_index:03d}-original.jpg"
        reframed_strip = output_dir / "candidate-strips" / f"c{candidate_index:03d}-reframed.jpg"
        pair = output_dir / "candidate-pairs" / f"c{candidate_index:03d}-before-after.jpg"
        original_strip.parent.mkdir(parents=True, exist_ok=True)
        pair.parent.mkdir(parents=True, exist_ok=True)
        stack_images(original_frames, original_strip, "horizontal", labels_original, scale="320:180")
        stack_images(reframed_frames, reframed_strip, "horizontal", labels_reframed)
        stack_images([original_strip, reframed_strip], pair, "vertical")
        pair_paths.append(pair)
        manifest_rows.append(
            {
                "candidateIndex": candidate_index,
                "sourcePath": str(source),
                "sourceName": source.name,
                "confidence": row.get("confidence"),
                "cropBottomFraction": crop_fraction,
                "sampleTimesSeconds": sample_times,
                "originalFramePaths": [str(path) for path in original_frames],
                "reframedFramePaths": [str(path) for path in reframed_frames],
                "beforeAfterPath": str(pair),
                "resolveTransform": row.get("resolveTransform"),
            }
        )

    page_paths = []
    for page_index, start in enumerate(range(0, len(pair_paths), rows_per_page), start=1):
        page_inputs = pair_paths[start : start + rows_per_page]
        page = output_dir / f"dashboard-reframe-page-{page_index:02d}.jpg"
        stack_images(page_inputs, page, "vertical")
        page_paths.append(page)
        for offset, manifest_row in enumerate(manifest_rows[start : start + rows_per_page], start=1):
            manifest_row["pageIndex"] = page_index
            manifest_row["pageRow"] = offset
            manifest_row["pagePath"] = str(page)

    changed_sources = []
    for source_text, before in snapshots.items():
        after = source_snapshot(Path(source_text))
        if after != before:
            changed_sources.append({"path": source_text, "before": before, "after": after})
    status = "passed" if not changed_sources else "blocked"
    report = {
        "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": status,
        "planPath": str(plan_path),
        "summary": {
            "candidateCount": len(manifest_rows),
            "sampleFrameCount": sum(len(row["sampleTimesSeconds"]) for row in manifest_rows),
            "pageCount": len(page_paths),
            "rowsPerPage": rows_per_page,
            "sourceMediaUnchanged": not changed_sources,
            "deterministicPathMapping": True,
        },
        "rows": manifest_rows,
        "pagePaths": [str(path) for path in page_paths],
        "changedSources": changed_sources,
        "blockers": [] if status == "passed" else ["source media metadata changed during preview generation"],
        "safety": {
            "sourceMediaReadOnly": True,
            "writesOnlyOutputDirectory": True,
            "appliesDraftTransforms": False,
            "claimsHumanVisualApproval": False,
        },
    }
    write_json(output_dir / "dashboard_reframe_preview_manifest.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare deterministic dashboard-reframe review sheets.")
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--rows-per-page", type=int, default=5)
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
        report = build_preview(args.plan.expanduser().resolve(), output_dir, max(1, args.rows_per_page))
    except Exception as exc:
        print(f"prepare_jianying_dashboard_reframe_preview failed: {exc}", file=sys.stderr)
        return 1
    payload = report if args.json else {"status": report["status"], "summary": report["summary"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())

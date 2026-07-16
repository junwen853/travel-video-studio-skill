#!/usr/bin/env python3
"""Audit the exact source windows selected for a Jianying timeline."""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any


WIDTH = 160
HEIGHT = 90
FRAME_BYTES = WIDTH * HEIGHT
SAMPLE_LABELS = ("head", "middle", "tail")


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def source_path(row: dict[str, Any]) -> str:
    return str(row.get("path") or row.get("source") or row.get("sourcePath") or "")


def sample_offsets(duration: float) -> list[float]:
    if duration <= 0:
        return [0.0, 0.0, 0.0]
    margin = min(0.25, max(0.02, duration * 0.08))
    return [
        min(duration - 0.001, margin),
        max(0.0, min(duration - 0.001, duration / 2.0)),
        max(0.0, duration - margin),
    ]


def ffmpeg_command(ffmpeg: str, path: str, times: list[float], *, hardware: bool) -> list[str]:
    command = [ffmpeg, "-hide_banner", "-loglevel", "error"]
    if hardware:
        command.extend(["-hwaccel", "videotoolbox"])
    for value in times:
        command.extend(["-ss", f"{max(0.0, value):.6f}", "-i", path])
    branches = []
    labels = []
    for index in range(len(times)):
        label = chr(ord("a") + index)
        labels.append(f"[{label}]")
        branches.append(
            f"[{index}:v]trim=end_frame=1,setpts=PTS-STARTPTS,"
            f"scale={WIDTH}:{HEIGHT}:flags=bilinear,format=gray[{label}]"
        )
    branches.append(
        "".join(labels) + f"concat=n={len(times)}:v=1:a=0[out]"
    )
    command.extend(
        [
            "-filter_complex",
            ";".join(branches),
            "-map",
            "[out]",
            "-frames:v",
            str(len(times)),
            "-f",
            "rawvideo",
            "-pix_fmt",
            "gray",
            "pipe:1",
        ]
    )
    return command


def extract_frames(ffmpeg: str, path: str, times: list[float]) -> tuple[list[bytes], str]:
    last_error = ""
    for hardware in (True, False):
        result = subprocess.run(
            ffmpeg_command(ffmpeg, path, times, hardware=hardware),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        expected = FRAME_BYTES * len(times)
        if result.returncode == 0 and len(result.stdout) == expected:
            return [
                result.stdout[index * FRAME_BYTES : (index + 1) * FRAME_BYTES]
                for index in range(len(times))
            ], ""
        last_error = result.stderr.decode("utf-8", errors="replace").strip()[-2000:]
    return [], last_error or "ffmpeg did not return the expected sampled frames"


def clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, value))


def region_fraction(frame: bytes, *, x0: int, x1: int, y0: int, y1: int, upper: int) -> float:
    total = max(1, (x1 - x0) * (y1 - y0))
    count = 0
    for y in range(y0, y1):
        row = y * WIDTH
        count += sum(1 for value in frame[row + x0 : row + x1] if value <= upper)
    return count / total


def region_mean(frame: bytes, *, x0: int, x1: int, y0: int, y1: int) -> float:
    values = []
    for y in range(y0, y1):
        row = y * WIDTH
        values.extend(frame[row + x0 : row + x1])
    return sum(values) / max(1, len(values))


def dhash(frame: bytes) -> str:
    bits = 0
    bit_index = 0
    for y in range(8):
        py = min(HEIGHT - 1, int((y + 0.5) * HEIGHT / 8.0))
        row = py * WIDTH
        values = [
            frame[row + min(WIDTH - 1, int((x + 0.5) * WIDTH / 9.0))]
            for x in range(9)
        ]
        for x in range(8):
            if values[x] > values[x + 1]:
                bits |= 1 << bit_index
            bit_index += 1
    return f"{bits:016x}"


def frame_metrics(frame: bytes) -> dict[str, Any]:
    count = len(frame)
    mean = sum(frame) / max(1, count)
    variance = sum((value - mean) ** 2 for value in frame) / max(1, count)
    contrast = math.sqrt(variance)
    black_fraction = sum(1 for value in frame if value <= 12) / max(1, count)
    white_fraction = sum(1 for value in frame if value >= 245) / max(1, count)

    horizontal = 0
    horizontal_count = 0
    for y in range(HEIGHT):
        row = y * WIDTH
        for x in range(1, WIDTH):
            horizontal += abs(frame[row + x] - frame[row + x - 1])
            horizontal_count += 1
    vertical = 0
    vertical_count = 0
    for y in range(1, HEIGHT):
        row = y * WIDTH
        previous = (y - 1) * WIDTH
        for x in range(WIDTH):
            vertical += abs(frame[row + x] - frame[previous + x])
            vertical_count += 1
    detail = horizontal / max(1, horizontal_count) + vertical / max(1, vertical_count)

    exposure = 1.0 if 28 <= mean <= 228 else (
        clamp((mean - 4.0) / 24.0, 0.0, 1.0)
        if mean < 28
        else clamp((252.0 - mean) / 24.0, 0.0, 1.0)
    )
    detail_score = clamp((detail - 2.0) / 18.0, 0.0, 1.0)
    contrast_score = clamp((contrast - 4.0) / 42.0, 0.0, 1.0)
    obstruction_score = clamp(1.0 - max(black_fraction, white_fraction) / 0.75, 0.0, 1.0)
    quality = 0.30 * exposure + 0.25 * detail_score + 0.20 * contrast_score + 0.25 * obstruction_score

    center_black = region_fraction(
        frame,
        x0=WIDTH // 4,
        x1=WIDTH * 3 // 4,
        y0=HEIGHT // 4,
        y1=HEIGHT * 3 // 4,
        upper=12,
    )
    bottom_black = region_fraction(
        frame,
        x0=0,
        x1=WIDTH,
        y0=HEIGHT * 2 // 3,
        y1=HEIGHT,
        upper=12,
    )
    top_two_thirds_mean = region_mean(
        frame,
        x0=0,
        x1=WIDTH,
        y0=0,
        y1=HEIGHT * 2 // 3,
    )
    bottom_third_mean = region_mean(
        frame,
        x0=0,
        x1=WIDTH,
        y0=HEIGHT * 2 // 3,
        y1=HEIGHT,
    )
    bottom_third_dark = region_fraction(
        frame,
        x0=0,
        x1=WIDTH,
        y0=HEIGHT * 2 // 3,
        y1=HEIGHT,
        upper=56,
    )
    return {
        "meanLuma": round(mean, 3),
        "contrast": round(contrast, 3),
        "detail": round(detail, 3),
        "blackFraction": round(black_fraction, 5),
        "whiteFraction": round(white_fraction, 5),
        "centerBlackFraction": round(center_black, 5),
        "bottomBlackFraction": round(bottom_black, 5),
        "topTwoThirdsMeanLuma": round(top_two_thirds_mean, 3),
        "bottomThirdMeanLuma": round(bottom_third_mean, 3),
        "bottomThirdDarkFraction56": round(bottom_third_dark, 5),
        "topBottomMeanLumaDelta": round(top_two_thirds_mean - bottom_third_mean, 3),
        "quality": round(quality, 4),
        "dHash": dhash(frame),
    }


def classify_samples(samples: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    blockers: list[str] = []
    review: list[str] = []
    dashboard_like_count = 0
    for sample in samples:
        label = str(sample["label"])
        if sample["blackFraction"] >= 0.88 or sample["meanLuma"] <= 3.0:
            blockers.append(f"{label}_near_blank_black")
        elif sample["blackFraction"] >= 0.65 or sample["centerBlackFraction"] >= 0.80:
            review.append(f"{label}_dark_or_obstructed")
        if sample["whiteFraction"] >= 0.90:
            blockers.append(f"{label}_near_blank_white")
        elif sample["whiteFraction"] >= 0.70:
            review.append(f"{label}_mostly_overexposed")
        if sample["quality"] < 0.18:
            review.append(f"{label}_very_low_visual_quality")
        elif sample["quality"] < 0.30:
            review.append(f"{label}_low_visual_quality")
        if sample["detail"] < 3.4:
            review.append(f"{label}_low_detail_or_possible_obstruction")
        elif sample["detail"] < 5.0 and sample["contrast"] < 14.0:
            review.append(f"{label}_low_detail_or_blur")
        if sample["bottomBlackFraction"] >= 0.82 and sample["blackFraction"] < 0.65:
            review.append(f"{label}_lower_frame_obstruction")
        dashboard_like = (
            sample["bottomThirdMeanLuma"] <= 78.0
            and sample["bottomThirdDarkFraction56"] >= 0.48
            and sample["topBottomMeanLumaDelta"] >= 14.0
        )
        if dashboard_like:
            dashboard_like_count += 1
            review.append(f"{label}_lower_frame_dashboard_or_vehicle_obstruction")
    if len(samples) >= 3:
        middle = samples[1]
        tail = samples[-1]
        if (
            tail["meanLuma"] < max(18.0, middle["meanLuma"] * 0.72)
            and tail["detail"] < 4.5
        ):
            review.append("tail_luma_collapse_or_obstruction")
    if dashboard_like_count >= 2:
        review.append("persistent_lower_frame_dashboard_or_vehicle_obstruction")
    return sorted(set(blockers)), sorted(set(review))


def audit_clip(index: int, row: dict[str, Any], ffmpeg: str) -> dict[str, Any]:
    path = source_path(row)
    source_start = as_float(row.get("sourceStartSeconds"), 0.0)
    duration = as_float(row.get("durationSeconds"), 0.0)
    offsets = sample_offsets(duration)
    absolute_times = [source_start + value for value in offsets]
    base = {
        "index": index,
        "sourcePath": path,
        "sourceStartSeconds": round(source_start, 6),
        "durationSeconds": round(duration, 6),
        "timelineStartSeconds": round(as_float(row.get("timelineStartSeconds"), 0.0), 6),
        "phase": row.get("phase"),
        "role": row.get("role"),
        "dashboardReframeApplied": row.get("dashboardReframeApplied") is True,
        "dashboardObstructionReviewedFalsePositive": row.get("dashboardObstructionReviewedFalsePositive") is True,
        "sampleTimesSeconds": [round(value, 6) for value in absolute_times],
    }
    if not path:
        return {**base, "status": "blocked_missing_source_path", "blockers": ["missing_source_path"], "reviewFlags": []}
    if not Path(path).exists():
        return {**base, "status": "blocked_missing_source_file", "blockers": ["missing_source_file"], "reviewFlags": []}
    if duration <= 0:
        return {**base, "status": "blocked_invalid_duration", "blockers": ["invalid_duration"], "reviewFlags": []}

    frames, error = extract_frames(ffmpeg, path, absolute_times)
    if error:
        return {
            **base,
            "status": "blocked_decoder_failure",
            "blockers": ["decoder_failure"],
            "reviewFlags": [],
            "error": error,
        }
    samples = [
        {"label": label, "timeSeconds": round(time_value, 6), **frame_metrics(frame)}
        for label, time_value, frame in zip(SAMPLE_LABELS, absolute_times, frames)
    ]
    blockers, review = classify_samples(samples)
    status = "blocked_visual_risk" if blockers else "ready_with_review_flags" if review else "passed"
    return {**base, "status": status, "blockers": blockers, "reviewFlags": review, "samples": samples}


def hamming(left: str, right: str) -> int:
    return (int(left, 16) ^ int(right, 16)).bit_count()


def adjacent_duplicate_candidates(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    candidates = []
    for previous, current in zip(rows, rows[1:]):
        if not previous.get("samples") or not current.get("samples"):
            continue
        left = previous["samples"][1]
        right = current["samples"][1]
        distance = hamming(left["dHash"], right["dHash"])
        luma_delta = abs(float(left["meanLuma"]) - float(right["meanLuma"]))
        if distance <= 3 and luma_delta <= 5.0:
            candidates.append(
                {
                    "previousIndex": previous["index"],
                    "currentIndex": current["index"],
                    "previousSourcePath": previous["sourcePath"],
                    "currentSourcePath": current["sourcePath"],
                    "dHashDistance": distance,
                    "meanLumaDelta": round(luma_delta, 3),
                    "humanReviewRequired": True,
                }
            )
    return candidates


def same_source_near_duplicate_clusters(
    rows: list[dict[str, Any]],
    *,
    max_similar_windows: int,
) -> list[dict[str, Any]]:
    by_source: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if row.get("samples") and row.get("sourcePath"):
            by_source.setdefault(str(row["sourcePath"]), []).append(row)

    clusters: list[dict[str, Any]] = []
    for path, source_rows in by_source.items():
        if len(source_rows) <= max_similar_windows:
            continue

        parents = list(range(len(source_rows)))

        def find(value: int) -> int:
            while parents[value] != value:
                parents[value] = parents[parents[value]]
                value = parents[value]
            return value

        def union(left: int, right: int) -> None:
            left_root = find(left)
            right_root = find(right)
            if left_root != right_root:
                parents[right_root] = left_root

        for left_index, left_row in enumerate(source_rows):
            left_sample = left_row["samples"][1]
            for right_index in range(left_index + 1, len(source_rows)):
                right_sample = source_rows[right_index]["samples"][1]
                distance = hamming(left_sample["dHash"], right_sample["dHash"])
                luma_delta = abs(float(left_sample["meanLuma"]) - float(right_sample["meanLuma"]))
                if distance <= 3 and luma_delta <= 5.0:
                    union(left_index, right_index)

        components: dict[int, list[dict[str, Any]]] = {}
        for index, row in enumerate(source_rows):
            components.setdefault(find(index), []).append(row)
        for component in components.values():
            if len(component) <= max_similar_windows:
                continue
            ordered = sorted(component, key=lambda row: int(row["index"]))
            clusters.append(
                {
                    "sourcePath": path,
                    "windowCount": len(ordered),
                    "maxAllowedSimilarWindowCount": max_similar_windows,
                    "indices": [int(row["index"]) for row in ordered],
                    "sourceWindows": [
                        {
                            "index": int(row["index"]),
                            "sourceStartSeconds": row["sourceStartSeconds"],
                            "durationSeconds": row["durationSeconds"],
                            "timelineStartSeconds": row["timelineStartSeconds"],
                        }
                        for row in ordered
                    ],
                    "reason": "same_source_near_duplicate_visual_cluster",
                    "humanReviewRequired": True,
                }
            )
    return sorted(clusters, key=lambda row: (-int(row["windowCount"]), str(row["sourcePath"])))


def render_contact(ffmpeg: str, row: dict[str, Any], output: Path) -> bool:
    path = row["sourcePath"]
    times = row["sampleTimesSeconds"]
    command = [ffmpeg, "-hide_banner", "-loglevel", "error"]
    for value in times:
        command.extend(["-ss", f"{value:.6f}", "-i", path])
    command.extend(
        [
            "-filter_complex",
            "[0:v]trim=end_frame=1,setpts=PTS-STARTPTS,scale=640:360[a];"
            "[1:v]trim=end_frame=1,setpts=PTS-STARTPTS,scale=640:360[b];"
            "[2:v]trim=end_frame=1,setpts=PTS-STARTPTS,scale=640:360[c];"
            "[a][b][c]hstack=inputs=3[out]",
            "-map",
            "[out]",
            "-frames:v",
            "1",
            "-q:v",
            "3",
            "-y",
            str(output),
        ]
    )
    result = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=False)
    return result.returncode == 0 and output.exists() and output.stat().st_size > 0


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    summary = report["summary"]
    lines = [
        "# Selected Window Visual Audit",
        "",
        f"- Status: `{report['status']}`",
        f"- Clips sampled: {summary['sampledClipCount']}/{summary['clipCount']}",
        f"- Blocking clips: {summary['blockingClipCount']}",
        f"- Review-flagged clips: {summary['reviewFlaggedClipCount']}",
        f"- Adjacent duplicate candidates: {summary['adjacentDuplicateCandidateCount']}",
        f"- Blocking same-source near-duplicate clusters: {summary['sameSourceNearDuplicateClusterCount']}",
        f"- Largest same-source near-duplicate cluster: {summary['maxSimilarWindowsInSourceCluster']}",
        "",
    ]
    flagged = [row for row in report["rows"] if row.get("blockers") or row.get("reviewFlags")]
    if flagged:
        lines.extend(["## Flagged Windows", ""])
        for row in flagged[:120]:
            flags = [*row.get("blockers", []), *row.get("reviewFlags", [])]
            lines.append(
                f"- Clip {row['index']}: `{Path(row['sourcePath']).name}` "
                f"start={row['sourceStartSeconds']:.3f}s duration={row['durationSeconds']:.3f}s "
                f"flags={', '.join(flags)}"
            )
    clusters = report.get("sameSourceNearDuplicateClusters") or []
    if clusters:
        lines.extend(["", "## Blocking Same-Source Near-Duplicate Clusters", ""])
        for cluster in clusters[:80]:
            lines.append(
                f"- `{Path(cluster['sourcePath']).name}` windows={cluster['windowCount']} "
                f"indices={','.join(str(value) for value in cluster['indices'])}"
            )
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit exact selected Jianying source windows.")
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--start-index", type=int, default=1)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--extract-flagged", action="store_true")
    parser.add_argument("--max-similar-windows-per-source", type=int, default=3)
    parser.add_argument("--json", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    spec_path = args.spec.expanduser().resolve()
    spec = load_json(spec_path)
    clips = [row for row in spec.get("clips") or [] if isinstance(row, dict)]
    first_index = max(1, args.start_index)
    clips = clips[first_index - 1 :]
    if args.limit > 0:
        clips = clips[: args.limit]
    output_dir = (args.output_dir or (spec_path.parent / "selected-window-visual-audit")).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise SystemExit("ffmpeg is required")

    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as executor:
        futures = {
            executor.submit(audit_clip, index, row, ffmpeg): index
            for index, row in enumerate(clips, start=first_index)
        }
        for completed, future in enumerate(as_completed(futures), start=1):
            row = future.result()
            results.append(row)
            print(f"[{completed}/{len(clips)}] {row['status']} clip {row['index']}", flush=True)
    results.sort(key=lambda row: row["index"])

    duplicates = adjacent_duplicate_candidates(results)
    max_similar_windows = max(1, int(args.max_similar_windows_per_source))
    duplicate_clusters = same_source_near_duplicate_clusters(
        results,
        max_similar_windows=max_similar_windows,
    )
    blockers = [row for row in results if row.get("blockers")]
    review_rows = [row for row in results if row.get("reviewFlags")]
    if args.extract_flagged:
        contact_dir = output_dir / "flagged-contacts"
        contact_dir.mkdir(parents=True, exist_ok=True)
        cluster_indices = {
            int(index)
            for cluster in duplicate_clusters
            for index in cluster.get("indices") or []
        }
        rows_by_index = {int(row["index"]): row for row in results}
        contact_rows = [*blockers, *review_rows]
        contact_rows.extend(rows_by_index[index] for index in sorted(cluster_indices) if index in rows_by_index)
        seen_contact_indices: set[int] = set()
        for row in contact_rows:
            if int(row["index"]) in seen_contact_indices:
                continue
            seen_contact_indices.add(int(row["index"]))
            target = contact_dir / f"clip-{int(row['index']):04d}.jpg"
            if not target.exists():
                render_contact(ffmpeg, row, target)

    status = "blocked_selected_window_visual_risks" if blockers or duplicate_clusters else (
        "ready_with_selected_window_review_flags" if review_rows or duplicates else "passed"
    )
    report = {
        "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "schemaVersion": 2,
        "status": status,
        "specPath": str(spec_path),
        "method": {
            "samplePositions": list(SAMPLE_LABELS),
            "frameSize": [WIDTH, HEIGHT],
            "pixelMetrics": [
                "luma",
                "contrast",
                "detail",
                "black_fraction",
                "white_fraction",
                "center_black_fraction",
            "bottom_black_fraction",
                "bottom_third_dashboard_contrast",
                "dhash",
            ],
            "sourceMediaReadOnly": True,
            "humanReviewRequiredForFlags": True,
            "sameSourceNearDuplicateDHashThreshold": 3,
            "sameSourceNearDuplicateLumaDeltaThreshold": 5.0,
            "maxSimilarWindowsPerSource": max_similar_windows,
            "dashboardSourcePersistenceReviewRequired": True,
        },
        "summary": {
            "clipCount": len(clips),
            "sampledClipCount": sum(bool(row.get("samples")) for row in results),
            "blockingClipCount": len(blockers),
            "reviewFlaggedClipCount": len(review_rows),
            "adjacentDuplicateCandidateCount": len(duplicates),
            "sameSourceNearDuplicateClusterCount": len(duplicate_clusters),
            "sameSourceNearDuplicateWindowCount": sum(int(row["windowCount"]) for row in duplicate_clusters),
            "maxSimilarWindowsInSourceCluster": max(
                (int(row["windowCount"]) for row in duplicate_clusters),
                default=0,
            ),
            "maxSimilarWindowsPerSource": max_similar_windows,
            "persistentDashboardReviewClipCount": sum(
                "persistent_lower_frame_dashboard_or_vehicle_obstruction" in (row.get("reviewFlags") or [])
                for row in results
            ),
        },
        "rows": results,
        "adjacentDuplicateCandidates": duplicates,
        "sameSourceNearDuplicateClusters": duplicate_clusters,
    }
    write_json(output_dir / "selected_window_visual_audit.json", report)
    write_markdown(output_dir / "selected_window_visual_audit.md", report)
    if args.json:
        print(json.dumps({"status": status, "summary": report["summary"], "outputDir": str(output_dir)}, ensure_ascii=False))
    return 1 if blockers or duplicate_clusters else 0


if __name__ == "__main__":
    raise SystemExit(main())

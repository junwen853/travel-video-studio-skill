#!/usr/bin/env python3
"""Verify that dashboard-obstruction reframes survive a final Resolve or Jianying render."""

from __future__ import annotations

import argparse
import json
import statistics
from datetime import datetime
from pathlib import Path
from typing import Any

from prepare_dashboard_reframe_plan import ANALYSIS_HEIGHT, ANALYSIS_WIDTH, extract_gray_frame


def load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}


def band_metrics(frame: bytes, bottom_fraction: float) -> dict[str, float | bool]:
    boundary = max(1, min(ANALYSIS_HEIGHT - 1, round(ANALYSIS_HEIGHT * (1.0 - bottom_fraction))))
    top = frame[: boundary * ANALYSIS_WIDTH]
    bottom = frame[boundary * ANALYSIS_WIDTH :]
    top_mean = sum(top) / max(1, len(top))
    bottom_mean = sum(bottom) / max(1, len(bottom))
    dark_ratio = sum(1 for value in bottom if value <= 24) / max(1, len(bottom))
    contrast = top_mean - bottom_mean
    solid_black = bottom_mean <= 18.0 and dark_ratio >= 0.88 and contrast >= 18.0
    return {
        "topMean": round(top_mean, 3),
        "bottomMean": round(bottom_mean, 3),
        "bottomDarkRatio": round(dark_ratio, 4),
        "topBottomContrast": round(contrast, 3),
        "solidBlackBottom": solid_black,
    }


def normalized_dashboard_row(row: dict[str, Any]) -> dict[str, Any] | None:
    nested = row.get("dashboardReframe") if isinstance(row.get("dashboardReframe"), dict) else {}
    detected = bool(row.get("dashboardObstructionDetected") or row.get("dashboardReframeApplied"))
    resolve_transform = (
        row.get("resolveTransform")
        if isinstance(row.get("resolveTransform"), dict)
        else nested.get("resolveTransform")
        if isinstance(nested.get("resolveTransform"), dict)
        else {}
    )
    jianying_transform = (
        nested.get("jianyingTransform")
        if isinstance(nested.get("jianyingTransform"), dict)
        else {
            "scaleX": row.get("scaleX"),
            "scaleY": row.get("scaleY"),
            "transformX": row.get("transformX"),
            "transformY": row.get("transformY"),
        }
    )
    if not detected or (not resolve_transform and not jianying_transform):
        return None
    timeline_start = float(row.get("timelineStartSeconds") or 0.0)
    duration = float(row.get("durationSeconds") or 0.0)
    source_start = float(row.get("sourceStartSeconds") or 0.0)
    source_path = row.get("sourcePath") or row.get("path")
    if not source_path:
        return None
    return {
        **row,
        "sourcePath": source_path,
        "timelineStartSeconds": timeline_start,
        "timelineEndSeconds": float(row.get("timelineEndSeconds") or timeline_start + duration),
        "sourceStartSeconds": source_start,
        "sourceEndSeconds": float(row.get("sourceEndSeconds") or source_start + duration),
        "dashboardCropBottomFraction": float(
            row.get("dashboardCropBottomFraction") or nested.get("cropBottomFraction") or 0.25
        ),
        "resolveTransform": resolve_transform,
        "jianyingTransform": jianying_transform,
        "reframeEngine": "jianying" if row.get("dashboardReframeApplied") else "resolve",
    }


def build_report(blueprint_path: Path, render_path: Path, sample_count: int) -> dict[str, Any]:
    blueprint = load_json(blueprint_path)
    rows = [
        normalized
        for row in blueprint.get("clips") or []
        if isinstance(row, dict)
        for normalized in [normalized_dashboard_row(row)]
        if normalized is not None
    ]
    evidence = []
    for row in rows:
        timeline_start = float(row.get("timelineStartSeconds") or 0.0)
        timeline_end = float(row.get("timelineEndSeconds") or timeline_start)
        source_start = float(row.get("sourceStartSeconds") or 0.0)
        source_end = float(row.get("sourceEndSeconds") or source_start)
        count = max(1, sample_count)
        fractions = [(index + 1) / (count + 1) for index in range(count)]
        sample_rows = []
        for fraction in fractions:
            timeline_second = timeline_start + max(0.0, timeline_end - timeline_start) * fraction
            source_second = source_start + max(0.0, source_end - source_start) * fraction
            rendered = extract_gray_frame(render_path, timeline_second)
            source = extract_gray_frame(Path(str(row.get("sourcePath"))), source_second)
            sample_rows.append(
                {
                    "timelineSecond": round(timeline_second, 3),
                    "sourceSecond": round(source_second, 3),
                    "renderMetrics": band_metrics(rendered, 0.08) if rendered else None,
                    "sourceMetrics": band_metrics(
                        source,
                        max(0.08, min(0.35, float(row.get("dashboardCropBottomFraction") or 0.25))),
                    )
                    if source
                    else None,
                }
            )
        render_metrics = [sample["renderMetrics"] for sample in sample_rows if sample.get("renderMetrics")]
        source_metrics = [sample["sourceMetrics"] for sample in sample_rows if sample.get("sourceMetrics")]
        rendered_black_ratio = (
            statistics.mean(float(metric["bottomDarkRatio"]) for metric in render_metrics) if render_metrics else 1.0
        )
        source_obstruction_proved = bool(source_metrics) and any(
            metric.get("solidBlackBottom") for metric in source_metrics
        )
        passed = (
            source_obstruction_proved
            and bool(render_metrics)
            and not any(metric.get("solidBlackBottom") for metric in render_metrics)
        )
        tilt = float((row.get("resolveTransform") or {}).get("Tilt") or 0.0)
        transform_y = float((row.get("jianyingTransform") or {}).get("transformY") or 0.0)
        upward_reframe = tilt < 0 or transform_y < 0
        passed = passed and upward_reframe
        evidence.append(
            {
                "sourcePath": row.get("sourcePath"),
                "timelineStartSeconds": timeline_start,
                "timelineEndSeconds": timeline_end,
                "cropBottomFraction": row.get("dashboardCropBottomFraction"),
                "resolveTransform": row.get("resolveTransform"),
                "jianyingTransform": row.get("jianyingTransform"),
                "reframeEngine": row.get("reframeEngine"),
                "resolveTransformReferenceHeight": row.get("resolveTransformReferenceHeight"),
                "sampleRows": sample_rows,
                "sourceObstructionProved": source_obstruction_proved,
                "meanRenderedBottomDarkRatio": round(rendered_black_ratio, 4),
                "upwardReframeApplied": upward_reframe,
                "passed": passed,
            }
        )
    blockers = []
    if not rows:
        blockers.append("blueprint has no dashboard-obstruction clips to verify")
    for row in evidence:
        if not row.get("sourceObstructionProved"):
            blockers.append(f"source dashboard obstruction was not proved in sampled pixels: {row.get('sourcePath')}")
        elif not row.get("passed"):
            blockers.append(f"rendered dashboard reframe still exposes a solid black lower edge: {row.get('sourcePath')}")
    return {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": "passed" if not blockers else "blocked",
        "summary": {
            "dashboardClipCount": len(rows),
            "auditedClipCount": len(evidence),
            "passedClipCount": sum(1 for row in evidence if row.get("passed")),
            "allReframeDirectionsUpward": bool(evidence) and all(row.get("upwardReframeApplied") for row in evidence),
            "renderedSolidBlackBottomCount": sum(
                1
                for row in evidence
                if any((sample.get("renderMetrics") or {}).get("solidBlackBottom") for sample in row.get("sampleRows") or [])
            ),
            "requiresFinalRenderPixelProof": True,
        },
        "inputs": {"timelineSpec": str(blueprint_path), "render": str(render_path)},
        "clipRows": evidence,
        "blockers": blockers,
        "safety": {"modifiesRender": False, "modifiesSourceFootage": False, "writesResolve": False},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit rendered dashboard-obstruction repair pixels.")
    timeline_group = parser.add_mutually_exclusive_group(required=True)
    timeline_group.add_argument("--blueprint")
    timeline_group.add_argument("--spec")
    parser.add_argument("--render", required=True)
    parser.add_argument("--output")
    parser.add_argument("--sample-count", type=int, default=3)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    blueprint = Path(args.blueprint or args.spec).expanduser().resolve()
    render = Path(args.render).expanduser().resolve()
    report = build_report(blueprint, render, args.sample_count)
    if args.output:
        output = Path(args.output).expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

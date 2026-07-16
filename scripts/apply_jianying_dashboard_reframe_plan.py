#!/usr/bin/env python3
"""Apply reviewed dashboard reframes to a Jianying visual specification."""

from __future__ import annotations

import argparse
import copy
import json
from datetime import datetime
from pathlib import Path
from typing import Any


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def approved_paths(payload: Any) -> list[str]:
    if isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict):
        rows = payload.get("approvedSourcePaths") or []
    else:
        rows = []
    return sorted({str(value) for value in rows if str(value)})


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Apply approved dashboard reframes to Jianying clips.")
    parser.add_argument("--visual-spec", type=Path, required=True)
    parser.add_argument("--dashboard-plan", type=Path, required=True)
    parser.add_argument("--approved-sources", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--json", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    visual_path = args.visual_spec.expanduser().resolve()
    plan_path = args.dashboard_plan.expanduser().resolve()
    approval_path = args.approved_sources.expanduser().resolve()
    output_path = args.output.expanduser().resolve()
    report_path = args.report.expanduser().resolve()
    spec = copy.deepcopy(load(visual_path))
    plan = load(plan_path)
    approved = approved_paths(load(approval_path))
    plan_by_path = {
        str(row.get("sourcePath") or ""): row
        for row in plan.get("clipRows") or []
        if isinstance(row, dict) and row.get("sourcePath")
    }
    blockers = []
    for path in approved:
        row = plan_by_path.get(path)
        if not row or row.get("dashboardObstructionDetected") is not True:
            blockers.append(f"approved source has no detected dashboard obstruction: {path}")
        elif not isinstance(row.get("resolveTransform"), dict):
            blockers.append(f"approved source has no transform: {path}")
    if blockers:
        report = {
            "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
            "status": "blocked_jianying_dashboard_reframe_application",
            "blockers": blockers,
        }
        write_json(report_path, report)
        if args.json:
            print(json.dumps(report, ensure_ascii=False))
        return 2

    clips = [row for row in spec.get("clips") or [] if isinstance(row, dict)]
    applied_rows = []
    selected_approved_paths = set()
    for index, clip in enumerate(clips, start=1):
        path = str(clip.get("path") or "")
        if path not in approved:
            continue
        detected = plan_by_path[path]
        transform = detected["resolveTransform"]
        reference_height = as_float(detected.get("resolveTransformReferenceHeight"), 2160.0)
        zoom_x = as_float(transform.get("ZoomX"), 1.0)
        zoom_y = as_float(transform.get("ZoomY"), zoom_x)
        transform_y = as_float(transform.get("Tilt"), 0.0) / max(1.0, reference_height / 2.0)
        clip.update(
            {
                "scaleX": round(zoom_x, 6),
                "scaleY": round(zoom_y, 6),
                "transformX": 0.0,
                "transformY": round(transform_y, 6),
                "dashboardReframeApplied": True,
                "dashboardReframe": {
                    "sourcePlan": str(plan_path),
                    "cropBottomFraction": detected.get("cropBottomFraction"),
                    "confidence": detected.get("confidence"),
                    "resolveTransform": transform,
                    "jianyingTransform": {
                        "scaleX": round(zoom_x, 6),
                        "scaleY": round(zoom_y, 6),
                        "transformX": 0.0,
                        "transformY": round(transform_y, 6),
                    },
                    "finalRenderPixelReviewRequired": True,
                },
            }
        )
        selected_approved_paths.add(path)
        applied_rows.append(
            {
                "clipIndex": index,
                "sourcePath": path,
                "timelineStartSeconds": clip.get("timelineStartSeconds"),
                "durationSeconds": clip.get("durationSeconds"),
                "scaleX": round(zoom_x, 6),
                "scaleY": round(zoom_y, 6),
                "transformY": round(transform_y, 6),
            }
        )

    missing_from_timeline = sorted(set(approved) - selected_approved_paths)
    if missing_from_timeline:
        blockers.extend(f"approved source is not selected in the visual spec: {path}" for path in missing_from_timeline)
    status = "blocked_jianying_dashboard_reframe_application" if blockers else "passed"
    if not blockers:
        policy = dict(spec.get("editorialPolicy") or {})
        policy.update(
            {
                "dashboardReframeAppliedClipCount": len(applied_rows),
                "dashboardReframeFinalRenderPixelReviewRequired": True,
            }
        )
        spec["editorialPolicy"] = policy
        write_json(output_path, spec)
    report = {
        "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": status,
        "visualSpec": str(visual_path),
        "outputSpec": str(output_path),
        "dashboardPlan": str(plan_path),
        "approvedSources": str(approval_path),
        "summary": {
            "approvedSourceCount": len(approved),
            "selectedApprovedSourceCount": len(selected_approved_paths),
            "appliedClipCount": len(applied_rows),
            "sourceMediaModified": False,
            "finalRenderPixelReviewRequired": True,
        },
        "appliedRows": applied_rows,
        "blockers": blockers,
    }
    write_json(report_path, report)
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    return 2 if blockers else 0


if __name__ == "__main__":
    raise SystemExit(main())

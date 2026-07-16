#!/usr/bin/env python3
"""Validate dashboard review lineage and emit approved reframe rows."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def detected_rows(plan: dict[str, Any]) -> list[dict[str, Any]]:
    rows = plan.get("clipRows")
    if not isinstance(rows, list):
        raise ValueError("dashboard plan must contain clipRows")
    return [row for row in rows if isinstance(row, dict) and row.get("dashboardObstructionDetected") is True]


def finalize(plan_path: Path, preview_path: Path, review_path: Path, output_path: Path) -> dict[str, Any]:
    plan = load_json(plan_path)
    preview = load_json(preview_path)
    review = load_json(review_path)
    rows = detected_rows(plan)
    preview_rows = preview.get("rows") if isinstance(preview.get("rows"), list) else []
    expected_indices = set(range(1, len(rows) + 1))
    approved = {int(value) for value in review.get("approvedCandidateIndices") or []}
    rejected = {int(value) for value in review.get("rejectedCandidateIndices") or []}
    blockers: list[str] = []
    if preview.get("status") != "passed":
        blockers.append("preview manifest is not passed")
    summary = preview.get("summary") if isinstance(preview.get("summary"), dict) else {}
    if summary.get("deterministicPathMapping") is not True:
        blockers.append("preview manifest lacks deterministic path mapping proof")
    if summary.get("sourceMediaUnchanged") is not True:
        blockers.append("preview manifest lacks source immutability proof")
    if Path(str(review.get("previewManifest") or "")).expanduser().resolve() != preview_path:
        blockers.append("review points at a different preview manifest")
    if review.get("postTransformPreviewReviewed") is not True:
        blockers.append("post-transform preview review is not recorded")
    if approved & rejected:
        blockers.append("approved and rejected candidate indices overlap")
    if approved | rejected != expected_indices:
        blockers.append("review decisions do not cover every candidate exactly once")
    if int(review.get("reviewedCandidateCount") or 0) != len(rows):
        blockers.append("reviewed candidate count does not match plan")
    if len(preview_rows) != len(rows):
        blockers.append("preview candidate count does not match plan")

    approved_rows = []
    for offset, row in enumerate(rows, start=1):
        preview_row = preview_rows[offset - 1] if offset - 1 < len(preview_rows) else {}
        source = str(Path(str(row.get("sourcePath") or "")).expanduser().resolve())
        preview_source = str(Path(str(preview_row.get("sourcePath") or "")).expanduser().resolve())
        if int(preview_row.get("candidateIndex") or 0) != offset or preview_source != source:
            blockers.append(f"preview mapping mismatch at candidate {offset}")
            continue
        if offset in approved:
            approved_rows.append(
                {
                    "candidateIndex": offset,
                    "sourcePath": source,
                    "sourceName": Path(source).name,
                    "confidence": row.get("confidence"),
                    "cropBottomFraction": row.get("cropBottomFraction"),
                    "resolveTransform": row.get("resolveTransform"),
                    "sampleTimesSeconds": row.get("sampleTimesSeconds"),
                    "beforeAfterPath": preview_row.get("beforeAfterPath"),
                }
            )

    status = "passed" if not blockers else "blocked"
    report = {
        "schemaVersion": 2,
        "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": status,
        "sourceDashboardPlan": str(plan_path),
        "previewManifest": str(preview_path),
        "visualReview": str(review_path),
        "humanReviewClaimed": review.get("humanReviewClaimed") is True,
        "approvedRows": approved_rows,
        "approvedSourcePaths": [row["sourcePath"] for row in approved_rows],
        "summary": {
            "candidateCount": len(rows),
            "approvedCount": len(approved_rows),
            "rejectedCount": len(rejected),
            "allCandidatesDecided": approved | rejected == expected_indices and not approved & rejected,
            "previewMappingVerified": not any("mapping mismatch" in item for item in blockers),
            "sourceMediaReadOnly": True,
            "finalRenderPixelReviewRequired": True,
        },
        "blockers": blockers,
        "finalRenderPixelReviewRequired": True,
        "sourceMediaReadOnly": True,
    }
    write_json(output_path, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Finalize a dashboard-reframe visual review.")
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--preview-manifest", type=Path, required=True)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        report = finalize(
            args.plan.expanduser().resolve(),
            args.preview_manifest.expanduser().resolve(),
            args.review.expanduser().resolve(),
            args.output.expanduser().resolve(),
        )
    except Exception as exc:
        print(f"finalize_jianying_dashboard_reframe_review failed: {exc}", file=sys.stderr)
        return 1
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())

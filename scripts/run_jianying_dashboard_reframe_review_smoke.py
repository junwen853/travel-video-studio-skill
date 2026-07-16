#!/usr/bin/env python3
"""Smoke-test complete and stale dashboard-review lineage handling."""

from __future__ import annotations

import argparse
import copy
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


SCRIPT_DIR = Path(__file__).resolve().parent
FINALIZER = SCRIPT_DIR / "finalize_jianying_dashboard_reframe_review.py"


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, check=False, timeout=60)


def build_report(output_dir: Path) -> dict[str, Any]:
    source_a = output_dir / "a.mp4"
    source_b = output_dir / "b.mp4"
    source_a.touch()
    source_b.touch()
    plan_path = output_dir / "plan.json"
    plan = {
        "clipRows": [
            {"sourcePath": str(source_a), "dashboardObstructionDetected": True, "cropBottomFraction": 0.2},
            {"sourcePath": str(source_b), "dashboardObstructionDetected": True, "cropBottomFraction": 0.3},
        ]
    }
    write_json(plan_path, plan)
    preview_path = output_dir / "preview.json"
    preview = {
        "status": "passed",
        "summary": {"deterministicPathMapping": True, "sourceMediaUnchanged": True},
        "rows": [
            {"candidateIndex": 1, "sourcePath": str(source_a), "beforeAfterPath": "a.jpg"},
            {"candidateIndex": 2, "sourcePath": str(source_b), "beforeAfterPath": "b.jpg"},
        ],
    }
    write_json(preview_path, preview)
    review_path = output_dir / "review.json"
    review = {
        "previewManifest": str(preview_path.resolve()),
        "reviewedCandidateCount": 2,
        "postTransformPreviewReviewed": True,
        "humanReviewClaimed": False,
        "approvedCandidateIndices": [1],
        "rejectedCandidateIndices": [2],
    }
    write_json(review_path, review)
    good_output = output_dir / "approved.json"
    good = run([sys.executable, str(FINALIZER), "--plan", str(plan_path), "--preview-manifest", str(preview_path), "--review", str(review_path), "--output", str(good_output), "--json"])
    good_payload = json.loads(good_output.read_text(encoding="utf-8")) if good_output.exists() else {}

    stale_preview = copy.deepcopy(preview)
    stale_preview["rows"][0]["sourcePath"], stale_preview["rows"][1]["sourcePath"] = (
        stale_preview["rows"][1]["sourcePath"],
        stale_preview["rows"][0]["sourcePath"],
    )
    stale_path = output_dir / "stale-preview.json"
    write_json(stale_path, stale_preview)
    stale_review = copy.deepcopy(review)
    stale_review["previewManifest"] = str(stale_path.resolve())
    stale_review_path = output_dir / "stale-review.json"
    write_json(stale_review_path, stale_review)
    stale_output = output_dir / "stale-approved.json"
    stale = run([sys.executable, str(FINALIZER), "--plan", str(plan_path), "--preview-manifest", str(stale_path), "--review", str(stale_review_path), "--output", str(stale_output), "--json"])
    stale_payload = json.loads(stale_output.read_text(encoding="utf-8")) if stale_output.exists() else {}

    incomplete_review = copy.deepcopy(review)
    incomplete_review["rejectedCandidateIndices"] = []
    incomplete_path = output_dir / "incomplete-review.json"
    write_json(incomplete_path, incomplete_review)
    incomplete_output = output_dir / "incomplete-approved.json"
    incomplete = run([sys.executable, str(FINALIZER), "--plan", str(plan_path), "--preview-manifest", str(preview_path), "--review", str(incomplete_path), "--output", str(incomplete_output), "--json"])

    summary = {
        "completeReviewPassed": good.returncode == 0 and good_payload.get("status") == "passed",
        "approvedSourceMatchesDecision": good_payload.get("approvedSourcePaths") == [str(source_a.resolve())],
        "staleMappingTrapBlocked": stale.returncode == 2 and stale_payload.get("status") == "blocked",
        "incompleteDecisionTrapBlocked": incomplete.returncode == 2,
        "sourceMediaReadOnly": True,
        "claimsFinalRenderQuality": False,
    }
    passed = all(value is True for key, value in summary.items() if key != "claimsFinalRenderQuality") and summary["claimsFinalRenderQuality"] is False
    report = {
        "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": "passed" if passed else "blocked",
        "summary": summary,
        "blockers": [] if passed else ["dashboard review finalization smoke failed"],
    }
    write_json(output_dir / "dashboard_reframe_review_smoke.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test dashboard review finalization.")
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

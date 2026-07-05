#!/usr/bin/env python3
"""Run a no-material smoke for the whole-film satisfaction gate."""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import audit_whole_film_satisfaction_contract


GOOD_REPORT_STATUSES = {
    "render_delivery_verification.json": "passed",
    "opening_story_plan/opening_story_plan.json": "ready_with_opening_story_plan",
    "title_visual_proof_contract_audit.json": "passed",
    "chapter_story_spine_contract_audit.json": "passed",
    "shot_flow_continuity_contract_audit.json": "passed",
    "timeline_variety_contract_audit.json": "passed",
    "pacing_watchability_contract_audit.json": "passed",
    "bgm_audio_contract_audit.json": "passed",
    "bgm_musicality_contract_audit.json": "passed",
    "audience_caption_contract_audit.json": "passed",
    "transition_sequence_satisfaction_contract_audit.json": "passed",
    "rendered_transition_proof_contract_audit.json": "passed",
    "reference_profile_application_contract_audit.json": "passed",
    "reference_style_alignment_audit.json": "passed",
    "director_intent_contract_audit.json": "passed",
    "route_texture_contract_audit.json": "passed",
    "director_polish_contract_audit.json": "passed",
    "editorial_watchdown_repair_plan/editorial_watchdown_repair_plan.json": "ready_no_editorial_watchdown_repairs_needed",
    "final_viewer_friction_contract_audit.json": "passed",
    "first_draft_satisfaction_contract_audit.json": "passed",
    "unattended_repair_queue/unattended_repair_queue.json": "ready_no_unattended_repairs_needed",
}


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def good_summary_for(rel_path: str) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "syntheticFixtureOnly": True,
        "usesUserFootage": False,
        "claimsWholeFilmSatisfactionFromNoMaterial": False,
    }
    if rel_path == "transition_sequence_satisfaction_contract_audit.json":
        summary.update(
            {
                "transitionSequenceRowCount": 0,
                "p0TransitionSequenceRowCount": 0,
                "p1TransitionSequenceRowCount": 0,
                "metricIssueCount": 0,
                "requiredSequenceReportCount": 30,
                "passedSequenceReportCount": 30,
            }
        )
    elif rel_path == "editorial_watchdown_repair_plan/editorial_watchdown_repair_plan.json":
        summary.update(
            {
                "repairRowCount": 0,
                "supportingReportIssueCount": 0,
                "finalOutputExists": True,
                "watchRowCount": 6,
                "closedWatchRowCount": 6,
            }
        )
    elif rel_path == "final_viewer_friction_contract_audit.json":
        summary.update(
            {
                "viewerFrictionRowCount": 0,
                "p0ViewerFrictionRowCount": 0,
                "p1ViewerFrictionRowCount": 0,
                "evidenceReportCount": 20,
                "passedEvidenceReportCount": 20,
            }
        )
    elif rel_path == "first_draft_satisfaction_contract_audit.json":
        summary.update(
            {
                "satisfactionRowCount": 0,
                "p0SatisfactionRowCount": 0,
                "p1SatisfactionRowCount": 0,
                "requiredReportCount": 40,
                "passedReportCount": 40,
            }
        )
    elif rel_path == "unattended_repair_queue/unattended_repair_queue.json":
        summary.update({"repairRowCount": 0, "unactionableRepairRowCount": 0})
    return summary


def write_good_package(package_dir: Path) -> None:
    for rel_path, status in GOOD_REPORT_STATUSES.items():
        write_json(
            package_dir / rel_path,
            {
                "createdAt": datetime.now().isoformat(timespec="seconds"),
                "status": status,
                "summary": good_summary_for(rel_path),
                "blockers": [],
                "warnings": [],
            },
        )


def write_bad_package(package_dir: Path) -> None:
    write_json(
        package_dir / "render_delivery_verification.json",
        {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "status": "passed",
            "summary": {"syntheticFixtureOnly": True},
            "blockers": [],
            "warnings": [],
        },
    )
    write_json(
        package_dir / "editorial_watchdown_repair_plan" / "editorial_watchdown_repair_plan.json",
        {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "status": "ready_with_editorial_watchdown_repairs",
            "summary": {
                "repairRowCount": 2,
                "supportingReportIssueCount": 1,
                "finalOutputExists": False,
                "watchRowCount": 3,
                "closedWatchRowCount": 1,
            },
            "blockers": ["watchdown rows remain open"],
            "warnings": [],
        },
    )
    write_json(
        package_dir / "final_viewer_friction_contract_audit.json",
        {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "status": "blocked_final_viewer_friction",
            "summary": {
                "viewerFrictionRowCount": 4,
                "p0ViewerFrictionRowCount": 2,
                "p1ViewerFrictionRowCount": 2,
                "evidenceReportCount": 20,
                "passedEvidenceReportCount": 16,
            },
            "blockers": ["viewer friction rows remain open"],
            "warnings": [],
        },
    )


def audit_package(package_dir: Path) -> dict[str, Any]:
    args = SimpleNamespace(package_dir=str(package_dir), max_rows=0, json=True)
    report = audit_whole_film_satisfaction_contract.build_report(package_dir, args)
    audit_whole_film_satisfaction_contract.write_json(
        package_dir / "whole_film_satisfaction_contract_audit.json", report
    )
    audit_whole_film_satisfaction_contract.write_markdown(
        package_dir / "whole_film_satisfaction_contract_audit.md", report
    )
    return report


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# No-Material Whole Film Satisfaction Smoke",
        "",
        f"Status: `{report['status']}`",
        "",
        "## Summary",
        "",
        "```json",
        json.dumps(report["summary"], ensure_ascii=False, indent=2),
        "```",
    ]
    if report.get("blockers"):
        lines.extend(["", "## Blockers"])
        lines.extend(f"- {item}" for item in report["blockers"])
    if report.get("warnings"):
        lines.extend(["", "## Warnings"])
        lines.extend(f"- {item}" for item in report["warnings"])
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    good_package = output_dir / "good_whole_film_package"
    bad_package = output_dir / "bad_whole_film_package"
    write_good_package(good_package)
    write_bad_package(bad_package)
    good_report = audit_package(good_package)
    bad_report = audit_package(bad_package)

    good_summary = good_report.get("summary") if isinstance(good_report.get("summary"), dict) else {}
    bad_summary = bad_report.get("summary") if isinstance(bad_report.get("summary"), dict) else {}
    good_passed = good_report.get("status") == "passed"
    bad_trap_blocked = (
        bad_report.get("status") == "blocked_whole_film_satisfaction"
        and int(bad_summary.get("wholeFilmSatisfactionRowCount") or 0) >= 3
        and int(bad_summary.get("missingReportCount") or 0) >= 3
        and int(bad_summary.get("metricIssueCount") or 0) >= 1
    )

    blockers: list[str] = []
    warnings: list[str] = []
    if not good_passed:
        blockers.extend(f"good_whole_film_satisfaction: {item}" for item in good_report.get("blockers", ["not audited"]))
    if not bad_trap_blocked:
        blockers.append("bad_whole_film_satisfaction: missing/report-metric trap did not block strongly enough")

    status = "blocked" if blockers else "passed_with_warnings" if warnings else "passed"
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "goodWholeFilmSatisfactionPassed": good_passed,
            "badWholeFilmSatisfactionTrapBlocked": bad_trap_blocked,
            "goodRequiredWholeFilmReportCount": good_summary.get("requiredWholeFilmReportCount"),
            "goodPassedWholeFilmReportCount": good_summary.get("passedWholeFilmReportCount"),
            "goodWholeFilmSatisfactionRowCount": good_summary.get("wholeFilmSatisfactionRowCount"),
            "badWholeFilmSatisfactionRowCount": bad_summary.get("wholeFilmSatisfactionRowCount"),
            "badMissingReportCount": bad_summary.get("missingReportCount"),
            "badMetricIssueCount": bad_summary.get("metricIssueCount"),
            "requiresCurrentFinalOutputWatchdown": True,
            "requiresOpeningChapterRhythmAudioTransitionReferenceDirectorWatchdown": True,
            "requiresNoOpenUnattendedRepairRows": True,
            "claimsReferenceLevelWithoutWholeFilmGate": False,
            "claimsWholeFilmSatisfactionFromNoMaterial": False,
            "blockers": len(blockers),
            "warnings": len(warnings),
        },
        "blockers": blockers,
        "warnings": warnings,
        "outputs": {
            "goodPackageDir": str(good_package),
            "goodAuditJson": str(good_package / "whole_film_satisfaction_contract_audit.json"),
            "badPackageDir": str(bad_package),
            "badAuditJson": str(bad_package / "whole_film_satisfaction_contract_audit.json"),
            "reportJson": str(output_dir / "no_material_whole_film_satisfaction_smoke.json"),
            "reportMarkdown": str(output_dir / "no_material_whole_film_satisfaction_smoke.md"),
        },
        "safety": {
            "usesUserFootage": False,
            "writesResolve": False,
            "queuesRender": False,
            "launchesJianyingOrCapCut": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
            "writesSyntheticFixtureReportsOnly": True,
        },
    }
    write_json(output_dir / "no_material_whole_film_satisfaction_smoke.json", report)
    write_markdown(output_dir / "no_material_whole_film_satisfaction_smoke.md", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a no-material whole-film satisfaction smoke.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())

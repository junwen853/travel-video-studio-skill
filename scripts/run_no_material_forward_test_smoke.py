#!/usr/bin/env python3
"""Run a no-material smoke for the cross-trip forward-test contract."""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import audit_skill_forward_test_contract


PASSED = "passed"
BLOCKED = "blocked"
SKILL_COPY_IGNORE = shutil.ignore_patterns(
    ".git",
    "__pycache__",
    "*.pyc",
    ".DS_Store",
    "qa",
    "dist",
    "node_modules",
)


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def common_safety() -> dict[str, bool]:
    return {
        "usesUserFootage": False,
        "writesResolve": False,
        "queuesRender": False,
        "downloadsExternalAssets": False,
        "modifiesSourceFootage": False,
        "modifiesSourceDrive": False,
        "writesSyntheticFixtureReportsOnly": True,
    }


def prepare_skill_under_test(skill_dir: Path, output_dir: Path) -> Path:
    skill_under_test = output_dir / "skill_under_test" / "travel-video-studio"
    if skill_under_test.exists():
        shutil.rmtree(skill_under_test)
    skill_under_test.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(skill_dir, skill_under_test, ignore=SKILL_COPY_IGNORE)
    return skill_under_test


def good_intake(path: Path) -> None:
    write_json(
        path,
        {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "status": "ready_for_project_choice",
            "recommendedChoices": [
                {
                    "choiceId": "known-good-hk-macau",
                    "status": "ready_for_project_workflow",
                    "recommendedProjectName": "Hong Kong Macau Known Good",
                    "region": "Hong Kong/Macau",
                    "videoCount": 48,
                },
                {
                    "choiceId": "blocked-japan-trip",
                    "status": "ready_for_project_workflow",
                    "recommendedProjectName": "Japan Matched But Blocked",
                    "region": "Japan",
                    "videoCount": 32,
                },
                {
                    "choiceId": "unknown-mounted-root",
                    "status": "needs_identification",
                    "recommendedProjectName": None,
                    "region": "unknown",
                    "videoCount": 11,
                },
            ],
            "warnings": ["unknown-mounted-root requires identification before workflow selection"],
            "safety": {
                "modifiesSourceDrive": False,
                "writesResolve": False,
                "downloadsExternalAssets": False,
            },
        },
    )


def good_ready_package(package_dir: Path, *, stage_count: int = 24) -> None:
    stages = [
        {"stage": "render_delivery_verification", "status": "passed"},
        {"stage": "visual_audio_style_audit", "status": "passed"},
        {"stage": "location_truth_contract_audit", "status": "passed_with_caveats"},
        {"stage": "client_delivery_rules_audit", "status": "passed"},
        {"stage": "director_intent_contract_audit", "status": "passed"},
    ]
    while len(stages) < stage_count:
        stages.append({"stage": f"synthetic_forward_stage_{len(stages) + 1}", "status": "passed"})
    write_json(
        package_dir / "final_qa_suite_report.json",
        {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "status": "passed",
            "summary": {"totalStages": len(stages), "passedStages": len(stages), "blockedStages": 0},
            "stages": stages,
            "safety": common_safety(),
        },
    )
    write_json(
        package_dir / "client_delivery_rules_audit.json",
        {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "status": "passed",
            "checks": [
                {
                    "name": "Actual Resolve blueprint source paths have no raw portrait/square/unknown clips",
                    "status": "passed",
                    "evidence": {
                        "checkedVideoClipCount": 42,
                        "blockedNonLandscapeCount": 0,
                        "probeErrors": [],
                    },
                },
                {"name": "BGM-only no voiceover mode", "status": "passed", "evidence": {"a1Items": 0, "a2Items": 0}},
            ],
            "blockers": [],
            "safety": common_safety(),
        },
    )


def good_blocked_project(project_dir: Path) -> tuple[Path, Path]:
    recognition_dir = project_dir / "recognition_reports" / "2026-07-05T00-00-00-forward-test"
    recognition_path = recognition_dir / "footage_recognition_route_report.json"
    write_json(
        recognition_path,
        {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "status": "blocked",
            "summary": {
                "mediaVideoCount": 32,
                "recognizedVideoCount": 9,
                "unknownVideoCount": 23,
            },
            "blockers": [
                "Cloud vision recognition did not actually run for this matched trip.",
                "confirmed_route_timeline.json is missing or not apply-ready.",
                "Route review remains pending before route-aware cutting.",
            ],
            "safety": common_safety(),
        },
    )
    write_json(project_dir / "latest_footage_recognition_route_report.json", {"report": str(recognition_path)})
    location_path = project_dir / "location_truth_contract_audit.json"
    write_json(
        location_path,
        {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "status": "blocked",
            "summary": {
                "routeAwareEditClaimAllowed": False,
                "exactPerVideoLocationClaimAllowed": False,
                "expectedActiveSourceCount": 32,
            },
            "blockers": ["matched project is not location-truth ready"],
            "safety": common_safety(),
        },
    )
    return recognition_path, location_path


def good_recovery_plan(path: Path) -> None:
    command_names = [
        "prepare_route_review.py",
        "prepare_route_decision_sheet.py",
        "prepare_confirmed_route_candidate.py",
        "audit_confirmed_route_candidate.py",
        "prepare_footage_recognition_report.py",
        "audit_location_truth_contract.py",
    ]
    phases: list[dict[str, Any]] = []
    for index, command_name in enumerate(command_names, start=1):
        phases.append(
            {
                "phaseId": f"phase_{index}",
                "title": f"Run {command_name}",
                "commands": [
                    {
                        "command": f"python3 <skill-dir>/scripts/{command_name} --project-dir <blocked-project> --json",
                        "requiresApproval": command_name in {"prepare_confirmed_route_candidate.py"},
                    }
                ],
            }
        )
    write_json(
        path,
        {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "status": "recovery_plan_ready",
            "editingAllowedNow": False,
            "summary": {"phaseCount": len(phases), "confirmedRouteCandidate": None},
            "blockerTypes": [
                "provider_missing",
                "confirmed_route_missing",
                "route_review_pending",
                "route_not_ready",
            ],
            "phases": phases,
            "safety": {
                "modifiesSourceDrive": False,
                "writesResolve": False,
                "downloadsExternalAssets": False,
                "callsCloudVisionByDefault": False,
                "requiresExplicitApprovalForCloud": True,
            },
        },
    )


def bad_intake(path: Path) -> None:
    write_json(
        path,
        {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "status": "ready_for_project_choice",
            "recommendedChoices": [
                {"choiceId": "single-default", "status": "ready_for_project_workflow", "region": "Japan"}
            ],
            "safety": {"modifiesSourceDrive": False},
        },
    )


def bad_ready_package(package_dir: Path) -> None:
    write_json(
        package_dir / "final_qa_suite_report.json",
        {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "status": "blocked",
            "summary": {"totalStages": 3, "passedStages": 1, "blockedStages": 2},
            "stages": [{"stage": "render_delivery_verification", "status": "blocked"}],
        },
    )
    write_json(
        package_dir / "client_delivery_rules_audit.json",
        {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "status": "blocked",
            "checks": [
                {
                    "name": "Actual Resolve blueprint source paths have no raw portrait/square/unknown clips",
                    "status": "blocked",
                    "evidence": {
                        "checkedVideoClipCount": 0,
                        "blockedNonLandscapeCount": 3,
                        "probeErrors": ["missing blueprint"],
                    },
                }
            ],
            "blockers": ["orientation gate did not pass"],
        },
    )


def bad_blocked_project(project_dir: Path) -> Path:
    recognition_path = project_dir / "recognition_reports" / "bad" / "footage_recognition_route_report.json"
    write_json(
        recognition_path,
        {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "status": "passed",
            "summary": {"mediaVideoCount": 4},
            "blockers": [],
        },
    )
    write_json(project_dir / "latest_footage_recognition_route_report.json", {"report": str(recognition_path)})
    location_path = project_dir / "location_truth_contract_audit.json"
    write_json(
        location_path,
        {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "status": "passed",
            "summary": {
                "routeAwareEditClaimAllowed": True,
                "exactPerVideoLocationClaimAllowed": True,
                "expectedActiveSourceCount": 4,
            },
            "blockers": [],
        },
    )
    return location_path


def bad_recovery_plan(path: Path) -> None:
    write_json(
        path,
        {
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "status": "missing",
            "editingAllowedNow": True,
            "blockerTypes": [],
            "phases": [],
            "safety": {
                "modifiesSourceDrive": True,
                "writesResolve": True,
                "downloadsExternalAssets": True,
                "callsCloudVisionByDefault": True,
                "requiresExplicitApprovalForCloud": False,
            },
        },
    )


def run_forward_audit(
    *,
    skill_dir: Path,
    intake_json: Path,
    ready_package_dir: Path,
    blocked_project_dir: Path,
    blocked_location_truth_json: Path,
    blocked_recovery_plan_json: Path,
    output_dir: Path,
) -> dict[str, Any]:
    args = SimpleNamespace(
        skill_dir=str(skill_dir),
        intake_json=str(intake_json),
        ready_package_dir=str(ready_package_dir),
        blocked_project_dir=str(blocked_project_dir),
        blocked_location_truth_json=str(blocked_location_truth_json),
        blocked_recovery_plan_json=str(blocked_recovery_plan_json),
        output_dir=str(output_dir),
        quick_validate=None,
        min_final_qa_stages=17,
        min_blocked_project_videos=20,
        json=True,
    )
    report = audit_skill_forward_test_contract.build_report(args)
    audit_skill_forward_test_contract.write_json(output_dir / "skill_forward_test_contract_audit.json", report)
    audit_skill_forward_test_contract.write_markdown(output_dir / "skill_forward_test_contract_audit.md", report)
    return report


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# No-Material Forward-Test Smoke",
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
    skill_dir = Path(args.skill_dir).expanduser().resolve() if args.skill_dir else Path(__file__).resolve().parents[1]
    skill_under_test = prepare_skill_under_test(skill_dir, output_dir)

    good_root = output_dir / "good_forward_test_fixture"
    good_intake_path = good_root / "external_media_intake.json"
    good_ready_package_dir = good_root / "known_good_package"
    good_blocked_project_dir = good_root / "blocked_matched_project"
    good_recovery_path = good_blocked_project_dir / "blocked_project_recovery_plan.json"
    good_intake(good_intake_path)
    good_ready_package(good_ready_package_dir)
    _recognition_path, good_location_path = good_blocked_project(good_blocked_project_dir)
    good_recovery_plan(good_recovery_path)
    good_report = run_forward_audit(
        skill_dir=skill_under_test,
        intake_json=good_intake_path,
        ready_package_dir=good_ready_package_dir,
        blocked_project_dir=good_blocked_project_dir,
        blocked_location_truth_json=good_location_path,
        blocked_recovery_plan_json=good_recovery_path,
        output_dir=output_dir / "good_forward_test_audit",
    )

    bad_root = output_dir / "bad_forward_test_fixture"
    bad_intake_path = bad_root / "external_media_intake.json"
    bad_ready_package_dir = bad_root / "stale_or_missing_package"
    bad_project_dir = bad_root / "unsafe_matched_project"
    bad_recovery_path = bad_project_dir / "blocked_project_recovery_plan.json"
    bad_intake(bad_intake_path)
    bad_ready_package(bad_ready_package_dir)
    bad_location_path = bad_blocked_project(bad_project_dir)
    bad_recovery_plan(bad_recovery_path)
    bad_report = run_forward_audit(
        skill_dir=skill_under_test,
        intake_json=bad_intake_path,
        ready_package_dir=bad_ready_package_dir,
        blocked_project_dir=bad_project_dir,
        blocked_location_truth_json=bad_location_path,
        blocked_recovery_plan_json=bad_recovery_path,
        output_dir=output_dir / "bad_forward_test_audit",
    )

    good_summary = good_report.get("summary") if isinstance(good_report.get("summary"), dict) else {}
    bad_summary = bad_report.get("summary") if isinstance(bad_report.get("summary"), dict) else {}
    good_passed = good_report.get("status") == PASSED and int(good_summary.get("passed") or 0) >= 7
    bad_trap_blocked = (
        bad_report.get("status") == "blocked"
        and int(bad_summary.get("blocked") or 0) >= 5
        and bool(bad_report.get("blockers"))
    )

    blockers: list[str] = []
    warnings: list[str] = []
    if not good_passed:
        blockers.extend(f"good_forward_test_contract: {item}" for item in good_report.get("blockers", ["not audited"]))
    if not bad_trap_blocked:
        blockers.append("bad_forward_test_contract: incomplete forward-test evidence did not block strongly enough")

    status = BLOCKED if blockers else "passed_with_warnings" if warnings else PASSED
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "goodForwardTestContractPassed": good_passed,
            "badForwardTestTrapBlocked": bad_trap_blocked,
            "goodForwardTestPassedChecks": good_summary.get("passed"),
            "goodForwardTestTotalChecks": good_summary.get("total"),
            "badForwardTestBlockedChecks": bad_summary.get("blocked"),
            "requiresKnownGoodRenderedPackage": True,
            "requiresMatchedBlockedProject": True,
            "requiresUnknownMountedRoot": True,
            "requiresBlockedProjectRecoveryPlan": True,
            "claimsCrossTripGeneralizationFromNoMaterial": False,
            "claimsFutureTripPerfectionFromNoMaterial": False,
            "blockers": len(blockers),
            "warnings": len(warnings),
        },
        "blockers": blockers,
        "warnings": warnings,
        "goodForwardTestAudit": {
            "status": good_report.get("status"),
            "summary": good_report.get("summary"),
            "blockers": good_report.get("blockers", []),
            "warnings": good_report.get("warnings", []),
        },
        "badForwardTestAudit": {
            "status": bad_report.get("status"),
            "summary": bad_report.get("summary"),
            "blockers": bad_report.get("blockers", []),
            "warnings": bad_report.get("warnings", []),
        },
        "outputs": {
            "outputDir": str(output_dir),
            "sourceSkillDir": str(skill_dir),
            "skillUnderTestDir": str(skill_under_test),
            "reportJson": str(output_dir / "no_material_forward_test_smoke.json"),
            "reportMd": str(output_dir / "no_material_forward_test_smoke.md"),
            "goodAuditJson": str(output_dir / "good_forward_test_audit" / "skill_forward_test_contract_audit.json"),
            "badAuditJson": str(output_dir / "bad_forward_test_audit" / "skill_forward_test_contract_audit.json"),
        },
        "safety": common_safety() | {"copiesSkillToTempReleaseShape": True},
    }
    write_json(output_dir / "no_material_forward_test_smoke.json", report)
    write_markdown(output_dir / "no_material_forward_test_smoke.md", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a no-material forward-test contract smoke.")
    parser.add_argument("--skill-dir")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if report["status"] == PASSED else 2


if __name__ == "__main__":
    raise SystemExit(main())

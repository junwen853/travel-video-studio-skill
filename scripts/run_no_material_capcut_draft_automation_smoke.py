#!/usr/bin/env python3
"""Run a no-material CapCut/Jianying local draft automation smoke."""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import audit_jianying_capcut_draft_automation


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_plaintext_draft(project_dir: Path) -> None:
    project_dir.mkdir(parents=True, exist_ok=True)
    draft_content = {
        "platform": {"app_source": "capcut", "os": "darwin", "version": "fixture"},
        "materials": {"videos": [], "audios": [], "texts": []},
        "tracks": [
            {"type": "video", "segments": []},
            {"type": "audio", "segments": []},
            {"type": "text", "segments": []},
        ],
        "fixturePolicy": {
            "synthetic": True,
            "safeForNoMaterialSmoke": True,
            "claimsFinalExport": False,
        },
    }
    (project_dir / "draft_content.json").write_text(json.dumps(draft_content, ensure_ascii=False, indent=2), encoding="utf-8")
    (project_dir / "draft_info.json").write_text(
        json.dumps({"name": "plaintext_fixture", "duration": 0, "draft_fold_path": str(project_dir)}, indent=2),
        encoding="utf-8",
    )


def write_opaque_draft(project_dir: Path) -> None:
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "draft_content.json").write_bytes(b"\x89JY6OPAQUE\x00\x01not-json-encrypted-fixture")
    (project_dir / "template-2.tmp").write_bytes(b"\x00\x01opaque-template-fixture")


def fixture_tool_state() -> dict[str, Any]:
    return {
        "capcutCli": {
            "available": True,
            "binary": "/fixture/bin/capcut",
            "versionProbe": {"available": True, "returncode": 0, "stdout": "capcut-cli fixture"},
            "doctorProbe": {"available": True, "returncode": 0, "stdout": "fixture ready"},
        },
        "cutcli": {
            "available": True,
            "binary": "/fixture/bin/cutcli",
            "versionProbe": {"available": True, "returncode": 0, "stdout": "cutcli fixture"},
            "cloudAuthProbe": {"available": True, "returncode": 0, "stdout": "not authenticated fixture"},
            "cloudRenderVerified": False,
        },
        "pyCapCut": {"module": "pycapcut", "available": False, "origin": None},
        "pyJianYingDraft": {"module": "pyJianYingDraft", "available": False, "origin": None},
    }


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# No-Material CapCut/Jianying Draft Automation Smoke",
        "",
        f"Status: `{report['status']}`",
        "",
        "## Summary",
        "",
        "```json",
        json.dumps(report["summary"], ensure_ascii=False, indent=2),
        "```",
    ]
    if report["blockers"]:
        lines.extend(["", "## Blockers"])
        lines.extend(f"- {item}" for item in report["blockers"])
    if report["warnings"]:
        lines.extend(["", "## Warnings"])
        lines.extend(f"- {item}" for item in report["warnings"])
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    fixture_root = output_dir / "fixture_draft_roots"
    good_root = fixture_root / "good_plaintext_root"
    opaque_root = fixture_root / "opaque_only_root"
    write_plaintext_draft(good_root / "Plaintext Fixture Draft")
    write_opaque_draft(opaque_root / "Opaque Jianying 6 Fixture Draft")

    tool_state = fixture_tool_state()
    good_report = audit_jianying_capcut_draft_automation.build_report(
        [str(good_root)],
        require_ready=True,
        require_plaintext_template=True,
        tool_state_override=tool_state,
        include_common_roots=False,
    )
    opaque_report = audit_jianying_capcut_draft_automation.build_report(
        [str(opaque_root)],
        require_ready=True,
        require_plaintext_template=True,
        tool_state_override=tool_state,
        include_common_roots=False,
    )
    local_report = audit_jianying_capcut_draft_automation.build_report(
        args.draft_root,
        require_ready=False,
        require_plaintext_template=False,
    )

    good_summary = good_report.get("summary") or {}
    opaque_summary = opaque_report.get("summary") or {}
    local_summary = local_report.get("summary") or {}
    opaque_blockers = opaque_report.get("blockers") or []

    good_ready = bool(
        good_report.get("status") == "passed"
        and good_summary.get("directDraftAutomationReady")
        and good_summary.get("plaintextTemplateReady")
        and good_summary.get("directDraftExportVerified") is False
        and good_summary.get("requiresGuiForFinalCapCutExport") is True
        and good_summary.get("claimsJianyingTtsOrExport") is False
    )
    opaque_trap_blocked = bool(
        str(opaque_report.get("status")).startswith("blocked")
        and opaque_summary.get("encryptedOrOpaqueDraftProjectCount", 0) > 0
        and opaque_summary.get("plaintextTemplateReady") is False
        and opaque_summary.get("decryptsJianyingDrafts") is False
    )

    blockers: list[str] = []
    warnings: list[str] = []
    if not good_ready:
        blockers.append("good_plaintext_fixture: plaintext draft experiment readiness did not pass safely")
    if not opaque_trap_blocked:
        blockers.append("opaque_draft_trap: encrypted/opaque draft fixture was not blocked for plaintext-template work")
    if not good_summary.get("toolCandidateCount") or good_summary.get("draftAutomationCandidateCount", 0) < 3:
        blockers.append("tool_registry: local draft/API candidate registry is missing or too shallow")
    if good_summary.get("macosNoGuiFinalExportStillUnverified") is not True:
        blockers.append("tool_registry: macOS no-GUI final export must remain unverified without export proof")
    if good_summary.get("cloudRenderVerified") is not False:
        blockers.append("tool_registry: cloud render must remain unverified without a credentialed MP4 proof")
    if good_summary.get("claimsCutcliCloudRender") is not False:
        blockers.append("tool_registry: cutcli cloud render must not be claimed from registry or auth evidence alone")
    if good_summary.get("claimsFinalCapcutBackendAutomation") is not False:
        blockers.append("tool_registry: must not claim final CapCut backend automation from registry evidence")
    if local_report.get("status") != "passed":
        warnings.extend(f"local_capcut_draft_automation: {item}" for item in local_report.get("warnings", []))

    status = "blocked" if blockers else "passed_with_warnings" if warnings else "passed"
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "goodPlaintextDraftExperimentReady": good_ready,
            "opaqueDraftTrapBlocked": opaque_trap_blocked,
            "opaqueDraftTrapBlockerCount": len(opaque_blockers),
            "plaintextDraftDetected": bool(good_summary.get("plaintextTemplateReady")),
            "encryptedDraftDetectedNotModified": bool(
                opaque_summary.get("encryptedOrOpaqueDraftProjectCount", 0) > 0
                and opaque_summary.get("decryptsJianyingDrafts") is False
            ),
            "directDraftExportStillUnverified": good_summary.get("directDraftExportVerified") is False,
            "requiresGuiForFinalCapCutExport": good_summary.get("requiresGuiForFinalCapCutExport") is True,
            "toolCandidateCount": good_summary.get("toolCandidateCount"),
            "draftAutomationCandidateCount": good_summary.get("draftAutomationCandidateCount"),
            "cloudRenderCandidateCount": good_summary.get("cloudRenderCandidateCount"),
            "cloudRenderVerified": good_summary.get("cloudRenderVerified"),
            "cutcliAvailableInFixture": good_summary.get("cutcliAvailable"),
            "cutcliCloudRenderVerified": good_summary.get("cutcliCloudRenderVerified"),
            "claimsCutcliCloudRender": good_summary.get("claimsCutcliCloudRender"),
            "macosNoGuiFinalExportStillUnverified": good_summary.get("macosNoGuiFinalExportStillUnverified"),
            "requiresSeparateCloudRenderExperiment": good_summary.get("requiresSeparateCloudRenderExperiment"),
            "claimsJianyingTtsOrExport": False,
            "claimsFinalCapcutBackendAutomation": False,
            "claimsFinalCapcutDraftAutomation": False,
            "localCapcutDraftAutomationStatus": local_report.get("status"),
            "localDraftAutomationToolAvailable": local_summary.get("localDraftAutomationToolAvailable"),
            "localDraftRootCount": local_summary.get("draftRootCount"),
            "localReadableDraftProjectCount": local_summary.get("readableDraftProjectCount"),
            "blockers": len(blockers),
            "warnings": len(warnings),
        },
        "blockers": blockers,
        "warnings": warnings,
        "goodPlaintextFixtureAudit": {
            "status": good_report.get("status"),
            "summary": good_report.get("summary"),
            "blockers": good_report.get("blockers", []),
            "warnings": good_report.get("warnings", []),
            "draftProjects": good_report.get("draftProjects", []),
        },
        "opaqueDraftTrapAudit": {
            "status": opaque_report.get("status"),
            "summary": opaque_report.get("summary"),
            "blockers": opaque_report.get("blockers", []),
            "warnings": opaque_report.get("warnings", []),
            "draftProjects": opaque_report.get("draftProjects", []),
        },
        "localAudit": {
            "status": local_report.get("status"),
            "summary": local_report.get("summary"),
            "blockers": local_report.get("blockers", []),
            "warnings": local_report.get("warnings", []),
        },
        "outputs": {
            "outputDir": str(output_dir),
            "reportJson": str(output_dir / "no_material_capcut_draft_automation_smoke_report.json"),
            "reportMd": str(output_dir / "no_material_capcut_draft_automation_smoke_report.md"),
            "fixtureDraftRoots": str(fixture_root),
        },
        "safety": {
            "launchesJianyingOrCapCut": False,
            "writesRealDraftProject": False,
            "writesSyntheticFixtureDraftsOnly": True,
            "decryptsDrafts": False,
            "queuesRender": False,
            "startsRender": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
            "claimsJianyingTtsOrExport": False,
            "claimsFinalCapcutDraftAutomation": False,
        },
    }
    write_json(output_dir / "no_material_capcut_draft_automation_smoke_report.json", report)
    write_markdown(output_dir / "no_material_capcut_draft_automation_smoke_report.md", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a no-material CapCut/Jianying draft automation smoke.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--draft-root", action="append", default=[])
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"], "warnings": report["warnings"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

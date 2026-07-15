#!/usr/bin/env python3
"""Run a no-material CapCut/Jianying tooling bootstrap regression smoke."""

from __future__ import annotations

import argparse
import json
import os
import shutil
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import prepare_capcut_jianying_tooling_bootstrap


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_fake_command(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\nset -eu\n" + body.rstrip() + "\n", encoding="utf-8")
    path.chmod(0o755)


def write_core_tools(bin_dir: Path) -> None:
    write_fake_command(
        bin_dir / "python3",
        """
if [ "${1:-}" = "--version" ]; then
  echo "Python 3.12.8"
elif [ "${1:-}" = "-m" ] && [ "${2:-}" = "pip" ]; then
  echo "pip 25.1 fixture"
else
  echo "fixture python3"
fi
""",
    )
    write_fake_command(bin_dir / "node", 'echo "v20.18.0"')
    write_fake_command(bin_dir / "npm", 'echo "10.8.2"')
    write_fake_command(bin_dir / "npx", 'echo "10.8.2"')
    write_fake_command(bin_dir / "git", 'echo "git version 2.46.0"')


def write_optional_draft_tools(bin_dir: Path) -> None:
    write_fake_command(bin_dir / "capcut", 'echo "capcut-cli 0.13.2 fixture"')
    write_fake_command(bin_dir / "capcut-cli", 'echo "capcut-cli 0.13.2 fixture"')
    write_fake_command(bin_dir / "cutcli", 'echo "cutcli 1.3.9 fixture"')


def build_bootstrap_report(
    output_dir: Path,
    fake_bin: Path,
    *,
    require_installed_tool: bool,
) -> dict[str, Any]:
    old_path = os.environ.get("PATH")
    os.environ["PATH"] = str(fake_bin)
    try:
        args = SimpleNamespace(
            output_dir=str(output_dir),
            draft_root=[],
            include_common_draft_roots=False,
            require_installed_tool=require_installed_tool,
            require_tooling_ready=True,
            overwrite=True,
            json=True,
        )
        return prepare_capcut_jianying_tooling_bootstrap.build_report(args)
    finally:
        if old_path is None:
            os.environ.pop("PATH", None)
        else:
            os.environ["PATH"] = old_path


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# No-Material CapCut/Jianying Tooling Bootstrap Smoke",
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

    fixture_root = output_dir / "fixtures"
    good_bin = fixture_root / "tooling_ready" / "bin"
    missing_bin = fixture_root / "tooling_missing" / "bin"
    write_core_tools(good_bin)
    write_optional_draft_tools(good_bin)
    write_core_tools(missing_bin)

    good_report = build_bootstrap_report(
        output_dir / "good_bootstrap",
        good_bin,
        require_installed_tool=True,
    )
    missing_report = build_bootstrap_report(
        output_dir / "missing_tool_trap",
        missing_bin,
        require_installed_tool=True,
    )
    good_summary = good_report.get("summary") or {}
    missing_summary = missing_report.get("summary") or {}

    good_bootstrap_ready = bool(
        good_report.get("status") == "passed"
        and good_summary.get("toolingBootstrapReady") is True
        and good_summary.get("safeThrowawayExperimentReady") is True
        and good_summary.get("temporaryInstallPlanPrepared") is True
        and good_summary.get("postInstallProofCommandsPrepared") is True
        and good_summary.get("nativeDraftRoundtripCommandsPrepared") is True
        and good_summary.get("localToolingInstalledNow") is True
        and good_summary.get("localDraftAutomationReadyNow") is True
    )
    missing_tool_trap_blocked = bool(
        str(missing_report.get("status")).startswith("blocked")
        and missing_summary.get("toolingBootstrapReady") is True
        and missing_summary.get("localToolingInstalledNow") is False
        and missing_summary.get("safeThrowawayExperimentReady") is False
    )
    plans = good_report.get("commandPlans") or {}
    install_rows = plans.get("temporaryInstallCommands") or []
    all_install_commands_sandbox_scoped = bool(
        install_rows and all(row.get("writesOutsideSandbox") is False for row in install_rows)
    )

    blockers: list[str] = []
    warnings: list[str] = []
    if not good_bootstrap_ready:
        blockers.append("good_bootstrap_fixture: isolated tooling-ready fixture did not pass")
    if not missing_tool_trap_blocked:
        blockers.append("missing_tool_trap: missing optional draft tools were not blocked when required")
    if not all_install_commands_sandbox_scoped:
        blockers.append("install_plan: one or more planned install commands may write outside the sandbox")
    for field, expected in {
        "downloadOrInstallRan": False,
        "networkCallRan": False,
        "realDraftModificationAllowed": False,
        "nativeDraftRoundtripCommandsPrepared": True,
        "requiresDaVinciDefaultFinish": True,
        "requiresGuiForFinalCapCutExport": True,
        "cloudRenderVerified": False,
        "cutcliCloudRenderVerified": False,
        "claimsCutcliCloudRender": False,
        "claimsJianyingTtsOrExport": False,
        "claimsFinalCapcutBackendAutomation": False,
        "claimsFinalCapcutDraftAutomation": False,
        "macosNoGuiFinalExportStillUnverified": True,
        "requiresSeparateCloudRenderExperiment": True,
    }.items():
        if good_summary.get(field) is not expected:
            blockers.append(f"good_bootstrap_fixture: {field} must be {expected!r}")

    status = "blocked" if blockers else ("passed_with_warnings" if warnings else "passed")
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "toolingBootstrapReady": good_summary.get("toolingBootstrapReady"),
            "safeThrowawayExperimentReady": good_summary.get("safeThrowawayExperimentReady"),
            "missingToolTrapBlocked": missing_tool_trap_blocked,
            "temporaryInstallPlanPrepared": good_summary.get("temporaryInstallPlanPrepared"),
            "postInstallProofCommandsPrepared": good_summary.get("postInstallProofCommandsPrepared"),
            "nativeDraftRoundtripCommandsPrepared": good_summary.get("nativeDraftRoundtripCommandsPrepared"),
            "allInstallCommandsSandboxScoped": all_install_commands_sandbox_scoped,
            "downloadOrInstallRan": False,
            "networkCallRan": False,
            "realDraftModificationAllowed": False,
            "tempOnlyDraftRootPrepared": good_summary.get("tempOnlyDraftRootPrepared"),
            "localToolingInstalledInFixture": good_summary.get("localToolingInstalledNow"),
            "localDraftAutomationReadyInFixture": good_summary.get("localDraftAutomationReadyNow"),
            "directDraftExportVerified": False,
            "requiresGuiForFinalCapCutExport": True,
            "requiresDaVinciDefaultFinish": True,
            "cloudRenderVerified": False,
            "cutcliCloudRenderVerified": False,
            "claimsCutcliCloudRender": False,
            "claimsJianyingTtsOrExport": False,
            "claimsFinalCapcutBackendAutomation": False,
            "claimsFinalCapcutDraftAutomation": False,
            "macosNoGuiFinalExportStillUnverified": True,
            "requiresSeparateCloudRenderExperiment": True,
            "blockers": len(blockers),
            "warnings": len(warnings),
        },
        "blockers": blockers,
        "warnings": warnings,
        "goodBootstrap": {
            "status": good_report.get("status"),
            "summary": good_summary,
            "blockers": good_report.get("blockers", []),
            "warnings": good_report.get("warnings", []),
        },
        "missingToolTrap": {
            "status": missing_report.get("status"),
            "summary": missing_summary,
            "blockers": missing_report.get("blockers", []),
            "warnings": missing_report.get("warnings", []),
        },
        "outputs": {
            "outputDir": str(output_dir),
            "reportJson": str(output_dir / "no_material_capcut_tooling_bootstrap_smoke_report.json"),
            "reportMd": str(output_dir / "no_material_capcut_tooling_bootstrap_smoke_report.md"),
            "fixtureRoot": str(fixture_root),
        },
        "safety": {
            "usesUserFootage": False,
            "launchesJianyingOrCapCut": False,
            "runsPackageInstall": False,
            "downloadsPackagesOrInstallers": False,
            "networkCallRan": False,
            "writesSyntheticFixtureToolsOnly": True,
            "writesRealDraftProject": False,
            "realDraftModificationAllowed": False,
            "decryptsDrafts": False,
            "writesResolve": False,
            "queuesRender": False,
            "startsRender": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
            "requiresDaVinciDefaultFinish": True,
        },
    }
    write_json(output_dir / "no_material_capcut_tooling_bootstrap_smoke_report.json", report)
    write_markdown(output_dir / "no_material_capcut_tooling_bootstrap_smoke_report.md", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a no-material CapCut/Jianying tooling bootstrap smoke.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {
        "status": report["status"],
        "summary": report["summary"],
        "blockers": report["blockers"],
        "warnings": report["warnings"],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

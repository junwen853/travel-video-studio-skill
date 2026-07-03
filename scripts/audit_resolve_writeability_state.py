#!/usr/bin/env python3
"""Audit Resolve state that commonly blocks project/timeline writes without writing Resolve."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import check_resolve_api
from resolve_common import get_resolve


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def project_manager_probe() -> dict[str, Any]:
    probe: dict[str, Any] = {
        "currentDatabase": None,
        "databaseList": None,
        "currentFolder": None,
        "projectListInCurrentFolder": None,
        "projectsInCurrentFolder": None,
        "currentProject": None,
        "currentTimeline": None,
        "timelineCount": None,
        "errors": {},
    }
    try:
        resolve = get_resolve()
        project_manager = resolve.GetProjectManager()
    except Exception as exc:  # noqa: BLE001
        probe["errors"]["connect"] = str(exc)
        return probe

    for key, func in {
        "currentDatabase": project_manager.GetCurrentDatabase,
        "databaseList": project_manager.GetDatabaseList,
        "currentFolder": project_manager.GetCurrentFolder,
        "projectListInCurrentFolder": project_manager.GetProjectListInCurrentFolder,
        "projectsInCurrentFolder": project_manager.GetProjectsInCurrentFolder,
    }.items():
        try:
            probe[key] = func()
        except Exception as exc:  # noqa: BLE001
            probe["errors"][key] = str(exc)
    try:
        current_project = project_manager.GetCurrentProject()
        if current_project:
            probe["currentProject"] = current_project.GetName()
            probe["timelineCount"] = current_project.GetTimelineCount()
            timeline = current_project.GetCurrentTimeline()
            if timeline:
                probe["currentTimeline"] = timeline.GetName()
    except Exception as exc:  # noqa: BLE001
        probe["errors"]["currentProject"] = str(exc)
    return probe


def build_report() -> dict[str, Any]:
    resolve_status = check_resolve_api.build_status()
    probe = project_manager_probe()
    checks: list[dict[str, Any]] = []

    def add(name: str, passed: bool, evidence: Any, remediation: str = "") -> None:
        checks.append(
            {
                "name": name,
                "status": "passed" if passed else "blocked",
                "evidence": evidence,
                "remediation": remediation,
            }
        )

    install = resolve_status.get("install") or {}
    add(
        "Resolve app and scripting files are installed",
        bool(install.get("appExists") and install.get("scriptApiExists") and install.get("scriptModuleExists") and install.get("scriptLibExists")),
        install,
        "Install DaVinci Resolve Studio and enable local external scripting.",
    )
    add(
        "Resolve scripting API is reachable",
        bool(resolve_status.get("reachable")),
        {
            "reachable": resolve_status.get("reachable"),
            "productName": resolve_status.get("productName"),
            "version": resolve_status.get("version"),
            "error": resolve_status.get("error"),
        },
        "Open Resolve and set Preferences > System > General > External scripting to Local.",
    )
    add(
        "Project library database is exposed to scripting",
        bool(probe.get("currentDatabase")),
        {
            "currentDatabase": probe.get("currentDatabase"),
            "databaseList": probe.get("databaseList"),
            "currentPage": resolve_status.get("currentPage"),
            "currentProject": probe.get("currentProject"),
        },
        "Dismiss foreground Resolve modals such as Software Update, then reopen or select the local project library.",
    )
    project_list_available = probe.get("projectListInCurrentFolder") is not None or probe.get("projectsInCurrentFolder") is not None
    add(
        "Project manager can list projects",
        project_list_available,
        {
            "projectListInCurrentFolder": probe.get("projectListInCurrentFolder"),
            "projectsInCurrentFolder": probe.get("projectsInCurrentFolder"),
        },
        "Open Resolve Project Manager and select the local project library.",
    )

    blockers = [check["name"] for check in checks if check["status"] == "blocked"]
    modal_risk = bool(resolve_status.get("reachable") and not probe.get("currentDatabase"))
    warnings = []
    if modal_risk:
        warnings.append("Resolve API is reachable but the project database is not exposed; a foreground modal such as Software Update may be blocking writes.")

    return {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": "blocked" if blockers else "passed",
        "checks": checks,
        "blockers": blockers,
        "warnings": warnings,
        "summary": {
            "passed": sum(1 for check in checks if check["status"] == "passed"),
            "blocked": len(blockers),
            "warnings": len(warnings),
            "total": len(checks),
            "modalBlockerSuspected": modal_risk,
        },
        "resolveStatus": resolve_status,
        "projectManagerProbe": probe,
        "safety": {
            "writesResolve": False,
            "queuesRender": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
        },
    }


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Resolve Writeability State Audit",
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
    lines.extend(["", "## Checks"])
    for check in report["checks"]:
        lines.append(f"- `{check['status']}` {check['name']}")
        if check.get("remediation") and check["status"] != "passed":
            lines.append(f"  - Next: {check['remediation']}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit Resolve writeability state without writing Resolve.")
    parser.add_argument("--output-dir")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report()
    if args.output_dir:
        output_dir = Path(args.output_dir).expanduser().resolve()
        write_json(output_dir / "resolve_writeability_state_audit.json", report)
        write_markdown(output_dir / "resolve_writeability_state_audit.md", report)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"], "warnings": report["warnings"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

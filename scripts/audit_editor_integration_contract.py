#!/usr/bin/env python3
"""Audit local editor integration readiness for Resolve and Jianying/CapCut."""

from __future__ import annotations

import argparse
import json
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

import audit_jianying_capcut_state
import check_resolve_api


APP_DIRS = [Path("/Applications"), Path.home() / "Applications"]
JIANYING_NAMES = ("剪映", "Jianying", "CapCut")


def app_matches(names: tuple[str, ...]) -> list[str]:
    matches: list[str] = []
    for app_dir in APP_DIRS:
        if not app_dir.exists():
            continue
        for path in sorted(app_dir.glob("*.app")):
            if any(name.lower() in path.name.lower() for name in names):
                matches.append(str(path))
    try:
        result = subprocess.run(
            [
                "mdfind",
                "kMDItemKind == 'Application' && (kMDItemFSName == '*剪映*' || kMDItemFSName == '*CapCut*' || kMDItemFSName == '*Jianying*')",
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        for line in result.stdout.splitlines():
            if line and line not in matches:
                matches.append(line)
    except FileNotFoundError:
        pass
    return matches


def add_check(checks: list[dict[str, Any]], name: str, status: str, evidence: Any, detail: str = "") -> None:
    checks.append({"name": name, "status": status, "detail": detail, "evidence": evidence})


def build_report(require_resolve_reachable: bool = False, require_jianying: bool = False) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    resolve_status = check_resolve_api.build_status()
    resolve_install = resolve_status.get("install") or {}
    resolve_installed = bool(resolve_install.get("appExists"))
    resolve_scripts = all(
        bool(resolve_install.get(key))
        for key in ("scriptApiExists", "scriptModuleExists", "scriptLibExists")
    )
    add_check(
        checks,
        "DaVinci Resolve app and scripting files are installed",
        "passed" if resolve_installed and resolve_scripts else "blocked",
        resolve_status,
        "Resolve is the required primary finishing path for this Skill.",
    )
    if resolve_status.get("reachable"):
        add_check(checks, "DaVinci Resolve API is reachable now", "passed", resolve_status)
    else:
        add_check(
            checks,
            "DaVinci Resolve API is not reachable now",
            "blocked" if require_resolve_reachable else "warning",
            resolve_status,
            "Open Resolve and enable Local external scripting before actual timeline writes.",
        )

    jianying_state = audit_jianying_capcut_state.build_report(require_installed=require_jianying)
    jianying_apps = [app["path"] for app in jianying_state.get("applications", []) if isinstance(app, dict) and app.get("path")]
    jianying_check_name = "Jianying/CapCut app is installed" if jianying_apps else "Jianying/CapCut app is not installed"
    add_check(
        checks,
        jianying_check_name,
        "blocked" if jianying_state["status"] == "blocked" else ("warning" if jianying_state["warnings"] else "passed"),
        {
            "stateStatus": jianying_state["status"],
            "summary": jianying_state["summary"],
            "applications": jianying_apps,
            "warnings": jianying_state["warnings"],
            "blockers": jianying_state["blockers"],
        },
        "No stable local public scripting API is assumed; use handoff or Computer Use if the app is present.",
    )
    add_check(
        checks,
        "Jianying/CapCut direct API route is not assumed",
        "passed",
        {
            "directApiAvailable": False,
            "supportedFallbacks": [
                "prepare_jianying_handoff_package.py for media/SRT/TXT/BGM handoff",
                "Computer Use for GUI import, TTS, and export only when explicitly needed",
            ],
        },
    )

    blockers = [check["name"] for check in checks if check["status"] == "blocked"]
    warnings = [check["name"] for check in checks if check["status"] == "warning"]
    status = "blocked" if blockers else ("passed_with_warnings" if warnings else "passed")
    return {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "checks": checks,
        "blockers": blockers,
        "warnings": warnings,
        "summary": {
            "passed": sum(1 for check in checks if check["status"] == "passed"),
            "blocked": len(blockers),
            "warnings": len(warnings),
            "total": len(checks),
        },
        "jianyingState": {
            "status": jianying_state["status"],
            "summary": jianying_state["summary"],
            "warnings": jianying_state["warnings"],
            "blockers": jianying_state["blockers"],
            "capabilities": jianying_state["capabilities"],
        },
        "recommendation": {
            "resolve": "Use Resolve API for finished timelines once reachable; do not use Computer Use for normal Resolve editing.",
            "jianying": "Use Jianying/CapCut as optional TTS/GUI fallback only after app detection or explicit user approval.",
        },
        "safety": {
            "writesResolve": False,
            "queuesRender": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
        },
    }


def write_report(output_dir: Path, report: dict[str, Any]) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "editor_integration_contract_audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = [
        "# Editor Integration Contract Audit",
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
    (output_dir / "editor_integration_contract_audit.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit Resolve and Jianying/CapCut editor integration readiness.")
    parser.add_argument("--output-dir")
    parser.add_argument("--require-resolve-reachable", action="store_true")
    parser.add_argument("--require-jianying", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args.require_resolve_reachable, args.require_jianying)
    output_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else Path.cwd() / "qa" / "editor_integration"
    write_report(output_dir, report)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"], "warnings": report["warnings"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

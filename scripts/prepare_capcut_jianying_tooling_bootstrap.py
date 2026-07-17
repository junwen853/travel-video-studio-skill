#!/usr/bin/env python3
"""Prepare an isolated CapCut/Jianying tooling bootstrap and proof pack."""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shlex
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

import audit_jianying_capcut_draft_automation


CAPCUT_CLI_VERSION = "0.13.2"
PYCAPCUT_VERSION = "0.0.3"
PYJY_VERSION = "0.3.0"
WEBSOCKETS_VERSION = "15.0.1"
TRUSTSTORE_VERSION = "0.10.4"


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_probe(command: list[str], timeout: float = 8.0) -> dict[str, Any]:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except FileNotFoundError:
        return {"available": False, "command": command, "error": "not found"}
    except subprocess.TimeoutExpired:
        return {"available": True, "command": command, "error": "timeout"}
    return {
        "available": result.returncode == 0,
        "command": command,
        "returncode": result.returncode,
        "stdout": result.stdout.strip()[:2000],
        "stderr": result.stderr.strip()[:2000],
    }


def command_state(name: str, version_args: list[str] | None = None) -> dict[str, Any]:
    binary = shutil.which(name)
    probe = run_probe([binary, *(version_args or ["--version"])]) if binary else None
    return {
        "name": name,
        "available": bool(binary and probe and probe.get("available")),
        "binary": binary,
        "versionProbe": probe,
    }


def first_command_state(names: list[str]) -> dict[str, Any]:
    for name in names:
        state = command_state(name)
        if state.get("binary"):
            state["aliasesChecked"] = names
            return state
    return {
        "name": names[0],
        "available": False,
        "binary": None,
        "versionProbe": None,
        "aliasesChecked": names,
    }


def python_module_state(module: str) -> dict[str, Any]:
    spec = importlib.util.find_spec(module)
    return {
        "module": module,
        "available": spec is not None,
        "origin": getattr(spec, "origin", None) if spec else None,
    }


def major_version(state: dict[str, Any]) -> int | None:
    probe = state.get("versionProbe") or {}
    text = " ".join(str(probe.get(key) or "") for key in ("stdout", "stderr"))
    match = re.search(r"(?:^|\s)v?(\d+)(?:\.\d+)", text)
    return int(match.group(1)) if match else None


def command_text(parts: list[str]) -> str:
    return shlex.join([str(part) for part in parts])


def build_command_plans(output_dir: Path, sandbox_root: Path, draft_root: Path) -> dict[str, Any]:
    script_dir = Path(__file__).resolve().parent
    npm_prefix = sandbox_root / "npm_prefix"
    npm_bin = npm_prefix / "node_modules" / ".bin"
    python_venv = sandbox_root / "python_venv"
    python_bin = python_venv / "bin" / "python"
    cutcli_installer = sandbox_root / "cutcli-installer.sh"

    install_commands = [
        {
            "purpose": "Install the pinned open-source capcut-cli into the isolated sandbox",
            "command": command_text(
                ["npm", "install", "--prefix", str(npm_prefix), "--ignore-scripts", f"capcut-cli@{CAPCUT_CLI_VERSION}"]
            ),
            "networkRequired": True,
            "writesOutsideSandbox": False,
        },
        {
            "purpose": "Verify the sandboxed capcut-cli",
            "command": command_text([str(npm_bin / "capcut"), "--version"]),
            "networkRequired": False,
            "writesOutsideSandbox": False,
        },
        {
            "purpose": "Create an isolated Python environment",
            "command": command_text(["python3", "-m", "venv", str(python_venv)]),
            "networkRequired": False,
            "writesOutsideSandbox": False,
        },
        {
            "purpose": "Install pinned Python draft generators into the isolated environment",
            "command": command_text(
                [
                    str(python_bin),
                    "-m",
                    "pip",
                    "install",
                    f"pyCapCut=={PYCAPCUT_VERSION}",
                    f"pyJianYingDraft=={PYJY_VERSION}",
                    f"websockets=={WEBSOCKETS_VERSION}",
                    f"truststore=={TRUSTSTORE_VERSION}",
                ]
            ),
            "networkRequired": True,
            "writesOutsideSandbox": False,
        },
    ]
    optional_cutcli_commands = [
        {
            "purpose": "Download the cutcli installer for inspection only",
            "command": command_text(["curl", "-fsSL", "https://cutcli.com/cli", "-o", str(cutcli_installer)]),
            "networkRequired": True,
            "runsInstaller": False,
        },
        {
            "purpose": "Inspect the installer before any manual execution",
            "command": command_text(["sed", "-n", "1,260p", str(cutcli_installer)]),
            "networkRequired": False,
            "runsInstaller": False,
        },
    ]
    draft_audit_command = command_text(
        [
            "python3",
            str(script_dir / "audit_jianying_capcut_draft_automation.py"),
            "--output-dir",
            str(output_dir / "post_install_draft_audit"),
            "--draft-root",
            str(draft_root),
            "--require-ready",
            "--json",
        ]
    )
    proof_commands = [
        f"PATH={shlex.quote(str(npm_bin))}:$PATH {draft_audit_command}",
        command_text(
            [
                "python3",
                str(script_dir / "run_no_material_capcut_draft_automation_smoke.py"),
                "--output-dir",
                str(output_dir / "post_install_draft_smoke"),
                "--overwrite",
                "--json",
            ]
        ),
        command_text(
            [
                "python3",
                str(script_dir / "run_no_material_capcut_tooling_bootstrap_smoke.py"),
                "--output-dir",
                str(output_dir / "post_install_bootstrap_smoke"),
                "--overwrite",
                "--json",
            ]
        ),
        command_text(
            [
                "python3",
                str(script_dir / "run_no_material_jianying_native_roundtrip_smoke.py"),
                "--output-dir",
                str(output_dir / "post_install_native_roundtrip_smoke"),
                "--overwrite",
                "--json",
            ]
        ),
    ]
    native_roundtrip_commands = [
        command_text(
            [
                str(python_bin),
                str(script_dir / "audit_jianying_resource_entitlements.py"),
                "--spec",
                "<edit-spec.json>",
                "--require-free-delivery",
                "--json",
            ]
        ),
        command_text(
            [
                str(python_bin),
                str(script_dir / "build_jianying_native_draft.py"),
                "--spec",
                "<edit-spec.json>",
                "--draft-root",
                str(draft_root),
                "--draft-name",
                "<throwaway-draft-name>",
                "--media-mode",
                "copy",
                "--json",
            ]
        ),
        command_text(
            [
                "python3",
                str(script_dir / "record_jianying_gui_proof.py"),
                "--project-dir",
                str(draft_root / "<throwaway-draft-name>"),
                "--record-tts",
                "--tts-voice",
                "<free-voice-name>",
                "--playback-position",
                "<observed-timecode>",
                "--json",
            ]
        ),
        command_text(
            [
                "python3",
                str(script_dir / "record_jianying_gui_proof.py"),
                "--project-dir",
                str(draft_root / "<throwaway-draft-name>"),
                "--record-export",
                "--export-path",
                "<jianying-export.mp4>",
                "--json",
            ]
        ),
        command_text(
            [
                "python3",
                str(script_dir / "audit_jianying_native_draft.py"),
                "--project-dir",
                str(draft_root / "<throwaway-draft-name>"),
                "--require-app-roundtrip",
                "--require-export",
                "--json",
            ]
        ),
        command_text(
            [
                "python3",
                str(script_dir / "audit_jianying_native_draft.py"),
                "--project-dir",
                str(draft_root / "<throwaway-draft-name>"),
                "--require-app-roundtrip",
                "--require-tts-generated",
                "--require-export",
                "--json",
            ]
        ),
    ]
    cloud_proof_commands = [
        "cutcli auth status",
        "cutcli cloud render <throwaway-draft-id> --pretty",
        "cutcli cloud jobs --status queued --pretty",
        "cutcli cloud job <render-job-id> --pretty",
        "cutcli cloud result <render-job-id> --pretty",
        command_text(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_streams",
                "-show_format",
                "<downloaded-cloud-render.mp4>",
            ]
        ),
    ]
    return {
        "pinnedVersions": {
            "capcutCli": CAPCUT_CLI_VERSION,
            "pyCapCut": PYCAPCUT_VERSION,
            "pyJianYingDraft": PYJY_VERSION,
            "websockets": WEBSOCKETS_VERSION,
        },
        "temporaryInstallCommands": install_commands,
        "optionalCutcliInstallReviewCommands": optional_cutcli_commands,
        "postInstallProofCommands": proof_commands,
        "nativeDraftRoundtripCommands": native_roundtrip_commands,
        "cloudRenderProofCommands": cloud_proof_commands,
        "temporaryEnvironment": {
            "npmPrefix": str(npm_prefix),
            "npmBin": str(npm_bin),
            "pythonVenv": str(python_venv),
            "draftRoot": str(draft_root),
        },
    }


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    plans = report["commandPlans"]
    lines = [
        "# CapCut/Jianying Tooling Bootstrap",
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
    lines.extend(["", "## Isolated Install Plan", ""])
    for row in plans["temporaryInstallCommands"]:
        lines.extend([f"- {row['purpose']}", "", "```bash", row["command"], "```"])
    lines.extend(["", "## Optional cutcli Review", ""])
    for row in plans["optionalCutcliInstallReviewCommands"]:
        lines.extend([f"- {row['purpose']}", "", "```bash", row["command"], "```"])
    lines.extend(["", "## Post-Install Proof", ""])
    for command in plans["postInstallProofCommands"]:
        lines.extend(["```bash", command, "```"])
    lines.extend(
        [
            "",
            "## Native Draft Roundtrip",
            "",
            "Run the TTS record command and the audit containing --require-tts-generated only when tts.enabled=true.",
        ]
    )
    for command in plans["nativeDraftRoundtripCommands"]:
        lines.extend(["```bash", command, "```"])
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    sandbox_root = output_dir / "capcut_jianying_tooling_sandbox"
    draft_root = sandbox_root / "throwaway_draft_root"
    npm_prefix = sandbox_root / "npm_prefix"
    draft_root.mkdir(parents=True, exist_ok=True)
    npm_prefix.mkdir(parents=True, exist_ok=True)

    python_state = command_state("python3")
    node_state = command_state("node")
    npm_state = command_state("npm")
    npx_state = command_state("npx")
    git_state = command_state("git")
    pip_probe = (
        run_probe([str(python_state["binary"]), "-m", "pip", "--version"])
        if python_state.get("binary")
        else None
    )
    capcut_state = first_command_state(["capcut", "capcut-cli"])
    cutcli_state = command_state("cutcli")
    pycapcut_state = python_module_state("pycapcut")
    pyjianying_state = python_module_state("pyJianYingDraft")
    websockets_state = python_module_state("websockets")

    python_major = major_version(python_state)
    node_major = major_version(node_state)
    runtime_ready = bool(
        python_state.get("available")
        and pip_probe
        and pip_probe.get("available")
        and node_state.get("available")
        and npm_state.get("available")
        and (node_major is None or node_major >= 18)
    )
    local_tooling_installed = bool(
        capcut_state.get("available")
        or cutcli_state.get("available")
        or pycapcut_state.get("available")
        or pyjianying_state.get("available")
    )

    plans = build_command_plans(output_dir, sandbox_root, draft_root)
    draft_audit = audit_jianying_capcut_draft_automation.build_report(
        [str(draft_root), *list(args.draft_root)],
        require_ready=False,
        require_plaintext_template=False,
        tool_state_override={
            "capcutCli": {
                "available": capcut_state.get("available"),
                "binary": capcut_state.get("binary"),
                "versionProbe": capcut_state.get("versionProbe"),
                "doctorProbe": None,
            },
            "cutcli": {
                "available": cutcli_state.get("available"),
                "binary": cutcli_state.get("binary"),
                "versionProbe": cutcli_state.get("versionProbe"),
                "cloudAuthProbe": None,
                "cloudRenderVerified": False,
            },
            "pyCapCut": pycapcut_state,
            "pyJianYingDraft": pyjianying_state,
        },
        include_common_roots=bool(args.include_common_draft_roots),
    )
    draft_summary = draft_audit.get("summary") or {}

    temporary_install_plan_prepared = len(plans["temporaryInstallCommands"]) >= 4
    proof_commands_prepared = len(plans["postInstallProofCommands"]) >= 3
    native_roundtrip_commands_prepared = len(plans["nativeDraftRoundtripCommands"]) >= 6
    tooling_bootstrap_ready = bool(
        runtime_ready
        and temporary_install_plan_prepared
        and proof_commands_prepared
        and native_roundtrip_commands_prepared
    )
    local_draft_ready = bool(draft_summary.get("directDraftAutomationReady"))
    safe_throwaway_ready = bool(tooling_bootstrap_ready and local_tooling_installed and local_draft_ready)

    checks: list[dict[str, Any]] = []

    def add_check(name: str, status: str, evidence: Any, detail: str = "") -> None:
        checks.append({"name": name, "status": status, "evidence": evidence, "detail": detail})

    add_check(
        "Isolated tooling and throwaway draft paths are prepared",
        "passed",
        {"sandboxRoot": str(sandbox_root), "throwawayDraftRoot": str(draft_root)},
    )
    add_check(
        "Python, pip, Node 18+, and npm prerequisites are available",
        "passed" if runtime_ready else ("blocked" if args.require_tooling_ready else "warning"),
        {
            "pythonAvailable": python_state.get("available"),
            "pythonMajor": python_major,
            "pipAvailable": bool(pip_probe and pip_probe.get("available")),
            "nodeAvailable": node_state.get("available"),
            "nodeMajor": node_major,
            "npmAvailable": npm_state.get("available"),
        },
    )
    add_check(
        "At least one local CapCut/Jianying draft tool is installed",
        "passed" if local_tooling_installed else ("blocked" if args.require_installed_tool else "warning"),
        {
            "capcutCliAvailable": capcut_state.get("available"),
            "cutcliAvailable": cutcli_state.get("available"),
            "pyCapCutAvailable": pycapcut_state.get("available"),
            "pyJianYingDraftAvailable": pyjianying_state.get("available"),
            "websocketsAvailable": websockets_state.get("available"),
        },
        "The bootstrap plan is prepared even when optional draft tooling is not installed yet.",
    )
    add_check(
        "Install and post-install proof commands are complete",
        "passed"
        if temporary_install_plan_prepared and proof_commands_prepared and native_roundtrip_commands_prepared
        else "blocked",
        {
            "temporaryInstallCommandCount": len(plans["temporaryInstallCommands"]),
            "postInstallProofCommandCount": len(plans["postInstallProofCommands"]),
            "nativeDraftRoundtripCommandCount": len(plans["nativeDraftRoundtripCommands"]),
        },
    )
    add_check(
        "Draft tooling evidence cannot claim final CapCut/Jianying export",
        "passed"
        if draft_summary.get("directDraftExportVerified") is False
        and draft_summary.get("claimsJianyingTtsOrExport") is False
        and draft_summary.get("claimsFinalCapcutBackendAutomation") is False
        else "blocked",
        draft_summary,
    )
    add_check(
        "DaVinci remains the default finishing path until export proof exists",
        "passed",
        {
            "requiresDaVinciDefaultFinish": True,
            "requiresGuiForFinalCapCutExport": True,
            "cloudRenderVerified": False,
        },
    )

    blockers = [check["name"] for check in checks if check["status"] == "blocked"]
    warnings = [check["name"] for check in checks if check["status"] == "warning"]
    status = "blocked" if blockers else ("passed_with_warnings" if warnings else "passed")
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "checks": checks,
        "blockers": blockers,
        "warnings": warnings,
        "summary": {
            "toolingBootstrapReady": tooling_bootstrap_ready,
            "safeThrowawayExperimentReady": safe_throwaway_ready,
            "temporaryInstallPlanPrepared": temporary_install_plan_prepared,
            "postInstallProofCommandsPrepared": proof_commands_prepared,
            "nativeDraftRoundtripCommandsPrepared": native_roundtrip_commands_prepared,
            "downloadOrInstallRan": False,
            "networkCallRan": False,
            "realDraftModificationAllowed": False,
            "tempOnlyDraftRootPrepared": draft_root.exists(),
            "isolatedSandboxPrepared": sandbox_root.exists(),
            "localToolingInstalledNow": local_tooling_installed,
            "localDraftAutomationReadyNow": local_draft_ready,
            "npmTempInstallPathReady": npm_prefix.exists(),
            "pythonTempInstallPathReady": (sandbox_root / "python_venv").parent.exists(),
            "pythonMajor": python_major,
            "nodeMajor": node_major,
            "directDraftAutomationReady": draft_summary.get("directDraftAutomationReady"),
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
        "toolStates": {
            "python3": python_state,
            "pip": pip_probe,
            "node": node_state,
            "npm": npm_state,
            "npx": npx_state,
            "git": git_state,
            "capcutCli": capcut_state,
            "cutcli": cutcli_state,
            "pyCapCut": pycapcut_state,
            "pyJianYingDraft": pyjianying_state,
            "websockets": websockets_state,
        },
        "commandPlans": plans,
        "draftAutomationAudit": {
            "status": draft_audit.get("status"),
            "summary": draft_summary,
            "blockers": draft_audit.get("blockers", []),
            "warnings": draft_audit.get("warnings", []),
        },
        "outputs": {
            "outputDir": str(output_dir),
            "reportJson": str(output_dir / "capcut_jianying_tooling_bootstrap.json"),
            "reportMd": str(output_dir / "capcut_jianying_tooling_bootstrap.md"),
            "sandboxRoot": str(sandbox_root),
            "throwawayDraftRoot": str(draft_root),
        },
        "safety": {
            "launchesJianyingOrCapCut": False,
            "runsPackageInstall": False,
            "downloadsPackagesOrInstallers": False,
            "networkCallRan": False,
            "writesRealDraftProject": False,
            "writesThrowawayDraftRootOnly": True,
            "realDraftModificationAllowed": False,
            "decryptsDrafts": False,
            "queuesRender": False,
            "startsRender": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
            "requiresDaVinciDefaultFinish": True,
        },
    }
    write_json(output_dir / "capcut_jianying_tooling_bootstrap.json", report)
    write_markdown(output_dir / "capcut_jianying_tooling_bootstrap.md", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare an isolated CapCut/Jianying tooling bootstrap and proof pack.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--draft-root", action="append", default=[])
    parser.add_argument("--include-common-draft-roots", action="store_true")
    parser.add_argument("--require-installed-tool", action="store_true")
    parser.add_argument("--require-tooling-ready", action="store_true")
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

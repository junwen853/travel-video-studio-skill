#!/usr/bin/env python3
"""Audit non-GUI Jianying/CapCut local draft automation readiness."""

from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any


TIMELINE_FILES = ("draft_content.json", "draft_info.json", "draft_meta_info.json", "template-2.tmp")
TOOL_SOURCES = [
    {
        "name": "capcut-cli",
        "url": "https://github.com/renezander030/capcut-cli",
        "evidence": "Unofficial CLI/library that reads and writes local CapCut/JianYing draft JSON; package bin exposes capcut and capcut-cli.",
        "kind": "node-cli",
        "capabilities": ["local_draft_read", "local_draft_write", "media_import", "srt_import", "draft_lint"],
        "finalExportPath": "unverified_local_app_export",
        "macosFinalExportStatus": "not_proven_without_gui",
        "requiresCloudCredentials": False,
    },
    {
        "name": "cutcli",
        "url": "https://github.com/xuliang2024/cutcli-cookbook",
        "evidence": "CapCut/Jianying draft CLI cookbook with Claude Code/MCP prompts; local draft creation is a draft experiment, cloud rendering requires API-key proof and exported MP4 QA.",
        "kind": "draft-cli-cloud-candidate",
        "capabilities": [
            "local_draft_generate",
            "media_import",
            "captions",
            "transitions",
            "keyframes",
            "cloud_render_candidate",
            "agent_handoff_candidate",
        ],
        "finalExportPath": "cloud_render_candidate_needs_credentials_and_mp4_proof",
        "macosFinalExportStatus": "draft_generation_or_cloud_render_experiment",
        "requiresCloudCredentials": True,
    },
    {
        "name": "pyCapCut",
        "url": "https://github.com/GuanYixuan/pyCapCut",
        "evidence": "Python CapCut draft generator derived from pyJianYingDraft; creates local drafts, imports SRT, adds media/text/transitions.",
        "kind": "python-package",
        "capabilities": ["local_draft_generate", "media_import", "srt_import", "text", "transitions"],
        "finalExportPath": "windows_capcut_export_claim_needs_local_proof",
        "macosFinalExportStatus": "draft_generation_only",
        "requiresCloudCredentials": False,
    },
    {
        "name": "pyJianYingDraft",
        "url": "https://github.com/GuanYixuan/pyJianYingDraft",
        "evidence": "Python JianYing draft generator; README warns JianYing 6+ draft_content.json is usually not plaintext JSON.",
        "kind": "python-package",
        "capabilities": ["local_draft_generate", "template_edit_when_plaintext", "media_import", "srt_import"],
        "finalExportPath": "windows_old_version_export_claim_needs_local_proof",
        "macosFinalExportStatus": "draft_generation_only",
        "requiresCloudCredentials": False,
    },
    {
        "name": "JianyingDraft.PY",
        "url": "https://github.com/notinmood/JianyingDraft.PY",
        "evidence": "Python implementation for generating Jianying drafts from media/resource files; useful as a local draft-generation candidate, not final export proof.",
        "kind": "python-package",
        "capabilities": ["local_draft_generate", "media_import", "text"],
        "finalExportPath": "unverified_local_app_export",
        "macosFinalExportStatus": "draft_generation_only",
        "requiresCloudCredentials": False,
    },
    {
        "name": "CapCutAPI",
        "url": "https://github.com/tamedpanda/CapCutAPI",
        "evidence": "Unofficial HTTP/API style CapCut draft generation project; useful as a draft/back-end integration candidate, not local app export proof.",
        "kind": "api-server-candidate",
        "capabilities": ["draft_generate_candidate", "http_api_candidate"],
        "finalExportPath": "unverified",
        "macosFinalExportStatus": "not_proven_without_gui",
        "requiresCloudCredentials": False,
    },
    {
        "name": "capcut-mcp-back",
        "url": "https://github.com/MigueDuque/capcut-mcp-back",
        "evidence": "REST backend candidate for CapCut draft creation, media tracks, text overlays, effects, and keyframes; requires local proof before delivery use.",
        "kind": "api-server-candidate",
        "capabilities": ["draft_generate_candidate", "http_api_candidate", "effects_candidate", "keyframe_candidate"],
        "finalExportPath": "unverified",
        "macosFinalExportStatus": "not_proven_without_gui",
        "requiresCloudCredentials": False,
    },
    {
        "name": "capcut-mcp",
        "url": "https://github.com/fancyboi999/capcut-mcp",
        "evidence": "MCP server candidate for LLM-driven CapCut draft operations; useful for local draft/tooling experiments, not proof of final app export.",
        "kind": "mcp-server-candidate",
        "capabilities": ["draft_generate_candidate", "mcp_candidate", "agent_handoff_candidate"],
        "finalExportPath": "unverified_local_app_export",
        "macosFinalExportStatus": "not_proven_without_gui",
        "requiresCloudCredentials": False,
    },
    {
        "name": "cli-anything-capcut",
        "url": "https://github.com/juliang8507/cli-anything-capcut",
        "evidence": "Claude Code skill/CLI wrapper around pyCapCut-style draft scripting; useful as agent integration evidence, not export proof.",
        "kind": "agent-skill-candidate",
        "capabilities": ["draft_generate_candidate", "agent_handoff_candidate", "srt_import_candidate"],
        "finalExportPath": "unverified_local_app_export",
        "macosFinalExportStatus": "not_proven_without_gui",
        "requiresCloudCredentials": False,
    },
    {
        "name": "capcut-ai-editor",
        "url": "https://github.com/mrbuslov/capcut-ai-editor",
        "evidence": "MCP-oriented CapCut project exporter for talking-head workflows; useful as project-file automation evidence, not a travel-film final export proof.",
        "kind": "mcp-server-candidate",
        "capabilities": ["draft_generate_candidate", "subtitle_candidate", "mcp_candidate"],
        "finalExportPath": "unverified_local_app_export",
        "macosFinalExportStatus": "not_proven_without_gui",
        "requiresCloudCredentials": False,
    },
    {
        "name": "capcut-mcp-server-extended",
        "url": "https://github.com/MigueDuque/capcut-mcp-server-extended",
        "evidence": "Extended MCP server candidate for CapCut draft editing tools, presets, and parameterized workflows; requires local draft/export proof before delivery use.",
        "kind": "mcp-server-candidate",
        "capabilities": ["draft_generate_candidate", "mcp_candidate", "effects_candidate", "agent_handoff_candidate"],
        "finalExportPath": "unverified_local_app_export",
        "macosFinalExportStatus": "not_proven_without_gui",
        "requiresCloudCredentials": False,
    },
    {
        "name": "capcut-mcp-api",
        "url": "https://github.com/Capsnow467/capcut-mcp-api",
        "evidence": "FastAPI/n8n oriented CapCut MCP API candidate; treat as backend draft/tool experiment until an exported MP4 is audited.",
        "kind": "api-server-candidate",
        "capabilities": ["draft_generate_candidate", "http_api_candidate", "agent_handoff_candidate"],
        "finalExportPath": "unverified",
        "macosFinalExportStatus": "not_proven_without_gui",
        "requiresCloudCredentials": False,
    },
    {
        "name": "capcut-draft-info-mcp",
        "url": "https://github.com/Morfeu333/capcut-mcp",
        "evidence": "MCP server candidate for editing CapCut draft_info.json with typed tools and backups; useful only for plaintext/compatible draft experiments.",
        "kind": "mcp-server-candidate",
        "capabilities": ["local_draft_write", "draft_lint", "mcp_candidate"],
        "finalExportPath": "not_final_render_export",
        "macosFinalExportStatus": "not_final_render_export",
        "requiresCloudCredentials": False,
    },
    {
        "name": "Jianying-CapCut2XML",
        "url": "https://github.com/Ersiter/Jianying-CapCut2XML",
        "evidence": "Draft-to-FCP7-XML converter candidate for moving Jianying/CapCut drafts toward Resolve; useful as a handoff bridge, not CapCut final export.",
        "kind": "xml-handoff-candidate",
        "capabilities": ["draft_media_extract_candidate", "fcpxml_or_xml_handoff_candidate"],
        "finalExportPath": "handoff_to_resolve_candidate",
        "macosFinalExportStatus": "not_final_render_export",
        "requiresCloudCredentials": False,
    },
    {
        "name": "capcut-project-exporter",
        "url": "https://github.com/yanghoxom/capcut-project-exporter",
        "evidence": "Windows GUI batch-export helper for CapCut draft segments; not a macOS no-GUI local export path.",
        "kind": "windows-gui-export-helper",
        "capabilities": ["gui_export_helper_candidate"],
        "finalExportPath": "windows_gui_helper_candidate",
        "macosFinalExportStatus": "not_proven_without_gui",
        "requiresCloudCredentials": False,
    },
    {
        "name": "CapCutAPI-YYZC",
        "url": "https://github.com/luhailiang98/CapCutAPI-YYZC",
        "evidence": "FastAPI cloud/API editing candidate with async export claims; must be treated as a separate credentialed cloud experiment with MP4 proof.",
        "kind": "cloud-api-candidate",
        "capabilities": ["cloud_render_candidate", "api_integration_candidate", "async_export_candidate"],
        "finalExportPath": "cloud_render_candidate",
        "macosFinalExportStatus": "external_service_not_local_app_export",
        "requiresCloudCredentials": True,
    },
    {
        "name": "CapCut-Mate-API",
        "url": "https://github.com/SamuraiAIOSS/CapCut-Mate-API",
        "evidence": "Community project oriented around CapCut automation/cloud rendering workflows; treat as a separate cloud/API experiment requiring credentials and proof.",
        "kind": "cloud-api-candidate",
        "capabilities": ["cloud_render_candidate", "api_integration_candidate"],
        "finalExportPath": "cloud_render_candidate",
        "macosFinalExportStatus": "external_service_not_local_app_export",
        "requiresCloudCredentials": True,
    },
    {
        "name": "jianying-editor-skill",
        "url": "https://github.com/JGP-Tech/jianying-editor-skill",
        "evidence": "Agent skill for Jianying draft automation; useful as compatibility evidence, but GUI/export support varies by platform and app version.",
        "kind": "agent-skill-candidate",
        "capabilities": ["draft_generate_candidate", "agent_handoff_candidate"],
        "finalExportPath": "platform_dependent_needs_gui_or_version_proof",
        "macosFinalExportStatus": "not_proven_without_gui",
        "requiresCloudCredentials": False,
    },
    {
        "name": "capcut-export",
        "url": "https://github.com/cooperka/capcut-export",
        "evidence": "Utility-style project for extracting or packaging CapCut draft media; useful for inspection/handoff, not a final-render backend.",
        "kind": "export-helper-candidate",
        "capabilities": ["draft_media_extract_candidate", "handoff_candidate"],
        "finalExportPath": "not_final_render_export",
        "macosFinalExportStatus": "not_final_render_export",
        "requiresCloudCredentials": False,
    },
]


def registry_summary() -> dict[str, Any]:
    draft_candidates = [
        item
        for item in TOOL_SOURCES
        if any("draft" in capability for capability in item.get("capabilities", []))
        or item.get("kind") in {"node-cli", "python-package", "api-server-candidate", "agent-skill-candidate"}
    ]
    cloud_candidates = [item for item in TOOL_SOURCES if item.get("requiresCloudCredentials")]
    local_final_export_candidates = [
        item
        for item in TOOL_SOURCES
        if item.get("macosFinalExportStatus")
        not in {
            "draft_generation_only",
            "draft_generation_or_cloud_render_experiment",
            "not_proven_without_gui",
            "external_service_not_local_app_export",
            "not_final_render_export",
        }
    ]
    return {
        "toolCandidateCount": len(TOOL_SOURCES),
        "draftAutomationCandidateCount": len(draft_candidates),
        "cloudRenderCandidateCount": len(cloud_candidates),
        "localFinalExportCandidateCount": len(local_final_export_candidates),
        "macosNoGuiFinalExportStillUnverified": True,
        "requiresSeparateCloudRenderExperiment": bool(cloud_candidates),
        "cloudRenderVerified": False,
        "claimsCutcliCloudRender": False,
        "claimsFinalCapcutBackendAutomation": False,
    }


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def common_draft_roots() -> list[Path]:
    home = Path.home()
    candidates = [
        home / "Movies" / "CapCut Drafts",
        home / "Movies" / "CapCut" / "User Data" / "Projects" / "com.lveditor.draft",
        home / "Movies" / "JianyingPro Drafts",
        home / "Movies" / "JianYingPro Drafts",
        home / "Movies" / "JianyingPro" / "User Data" / "Projects" / "com.lveditor.draft",
        home / "Movies" / "JianYingPro" / "User Data" / "Projects" / "com.lveditor.draft",
        home / "Movies" / "剪映草稿",
        home / "Documents" / "CapCut Drafts",
        home / "Documents" / "JianyingPro Drafts",
        home / "Documents" / "JianYingPro Drafts",
        home / "Documents" / "剪映草稿",
        home / "Library" / "Application Support" / "CapCut",
        home / "Library" / "Application Support" / "JianyingPro",
        home / "Library" / "Application Support" / "JianYingPro",
        home / "Library" / "Containers" / "com.lemon.lv",
        home / "Library" / "Containers" / "com.lemon.lv" / "Data" / "Movies" / "JianyingPro" / "User Data" / "Projects" / "com.lveditor.draft",
        home / "Library" / "Containers" / "com.lemon.lvoverseas",
        home / "Library" / "Containers" / "com.lemon.lvoverseas" / "Data" / "Movies" / "CapCut" / "User Data" / "Projects" / "com.lveditor.draft",
        home / "Library" / "Containers" / "com.bytedance.capcut",
        home / "Library" / "Containers" / "com.bytedance.capcut" / "Data" / "Movies" / "CapCut" / "User Data" / "Projects" / "com.lveditor.draft",
    ]
    seen: set[str] = set()
    roots: list[Path] = []
    for root in candidates:
        key = str(root.expanduser())
        if key not in seen:
            seen.add(key)
            roots.append(root.expanduser())
    return roots


def run_command(cmd: list[str], timeout: float = 8.0) -> dict[str, Any]:
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except FileNotFoundError:
        return {"available": False, "command": cmd, "error": "not found"}
    except subprocess.TimeoutExpired:
        return {"available": True, "command": cmd, "error": "timeout"}
    return {
        "available": result.returncode == 0,
        "command": cmd,
        "returncode": result.returncode,
        "stdout": result.stdout.strip()[:2000],
        "stderr": result.stderr.strip()[:2000],
    }


def command_available(name: str) -> bool:
    return shutil.which(name) is not None


def python_module_available(module_name: str) -> dict[str, Any]:
    spec = importlib.util.find_spec(module_name)
    return {
        "module": module_name,
        "available": spec is not None,
        "origin": getattr(spec, "origin", None) if spec else None,
    }


def capcut_cli_state() -> dict[str, Any]:
    binary = shutil.which("capcut") or shutil.which("capcut-cli")
    if not binary:
        return {"available": False, "binary": None, "versionProbe": None, "doctorProbe": None}
    version_probe = run_command([binary, "--version"])
    doctor_probe = run_command([binary, "doctor"], timeout=12.0)
    return {
        "available": True,
        "binary": binary,
        "versionProbe": version_probe,
        "doctorProbe": doctor_probe,
    }


def cutcli_state() -> dict[str, Any]:
    binary = shutil.which("cutcli")
    if not binary:
        return {
            "available": False,
            "binary": None,
            "versionProbe": None,
            "cloudAuthProbe": None,
            "cloudRenderVerified": False,
        }
    version_probe = run_command([binary, "--version"])
    cloud_auth_probe = run_command([binary, "auth", "status"], timeout=12.0)
    return {
        "available": True,
        "binary": binary,
        "versionProbe": version_probe,
        "cloudAuthProbe": cloud_auth_probe,
        "cloudRenderVerified": False,
    }


def sniff_json_file(path: Path) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "path": str(path),
        "exists": path.exists(),
        "sizeBytes": path.stat().st_size if path.exists() else 0,
        "classification": "missing",
        "parseableJson": False,
        "startsWithJson": False,
    }
    if not path.exists() or not path.is_file():
        return payload
    try:
        data = path.read_bytes()
    except OSError as exc:
        payload.update({"classification": "unreadable", "error": str(exc)})
        return payload
    stripped = data.lstrip()
    payload["leadingBytesHex"] = data[:16].hex()
    payload["startsWithJson"] = bool(stripped.startswith(b"{") or stripped.startswith(b"["))
    if not payload["startsWithJson"]:
        payload["classification"] = "encrypted_or_opaque"
        return payload
    try:
        text = data.decode("utf-8")
        parsed = json.loads(text)
    except Exception as exc:  # noqa: BLE001
        payload.update({"classification": "corrupt_or_nonstandard_json", "error": str(exc)})
        return payload
    payload["parseableJson"] = True
    payload["classification"] = "plaintext_json"
    if isinstance(parsed, dict):
        payload["topLevelKeys"] = sorted(str(key) for key in parsed.keys())[:40]
        payload["hasMaterials"] = "materials" in parsed
        payload["hasTracks"] = "tracks" in parsed
        platform = parsed.get("platform")
        if isinstance(platform, dict):
            payload["platform"] = {key: platform.get(key) for key in ("app_source", "os", "version") if key in platform}
    return payload


def find_project_dirs(roots: list[Path], max_projects: int = 60) -> list[Path]:
    projects: list[Path] = []
    seen: set[str] = set()

    def add_project(path: Path) -> None:
        if len(projects) >= max_projects:
            return
        try:
            resolved = path.expanduser().resolve()
        except OSError:
            return
        key = str(resolved)
        if key in seen:
            return
        if any((resolved / filename).exists() for filename in TIMELINE_FILES):
            seen.add(key)
            projects.append(resolved)

    for root in roots:
        root = root.expanduser()
        if not root.exists() or not root.is_dir():
            continue
        add_project(root)
        try:
            for child in sorted(root.iterdir()):
                if child.name.startswith("."):
                    continue
                if child.is_dir():
                    add_project(child)
                    try:
                        for grandchild in sorted(child.iterdir()):
                            if grandchild.is_dir() and not grandchild.name.startswith("."):
                                add_project(grandchild)
                    except OSError:
                        continue
        except OSError:
            continue
    return projects


def inspect_project(path: Path) -> dict[str, Any]:
    files = {filename: sniff_json_file(path / filename) for filename in TIMELINE_FILES}
    readable = [name for name, item in files.items() if item.get("classification") == "plaintext_json"]
    opaque = [name for name, item in files.items() if item.get("classification") == "encrypted_or_opaque"]
    corrupt = [name for name, item in files.items() if item.get("classification") == "corrupt_or_nonstandard_json"]
    return {
        "path": str(path),
        "timelineFiles": files,
        "readableTimelineFiles": readable,
        "encryptedOrOpaqueTimelineFiles": opaque,
        "corruptTimelineFiles": corrupt,
        "hasReadableDraftJson": bool(readable),
        "hasEncryptedOrOpaqueDraft": bool(opaque),
    }


def build_report(
    draft_roots: list[str] | None = None,
    require_ready: bool = False,
    require_plaintext_template: bool = False,
    tool_state_override: dict[str, Any] | None = None,
    include_common_roots: bool = True,
) -> dict[str, Any]:
    supplied_roots = [Path(item).expanduser() for item in (draft_roots or [])]
    roots = supplied_roots
    if include_common_roots:
        roots = supplied_roots + [root for root in common_draft_roots() if root not in supplied_roots]
    existing_roots = [root for root in roots if root.exists() and root.is_dir()]
    projects = [inspect_project(path) for path in find_project_dirs(existing_roots)]

    tool_registry = registry_summary()
    if tool_state_override:
        tool_state_source = "fixture"
        capcut_cli = tool_state_override.get(
            "capcutCli",
            {"available": False, "binary": None, "versionProbe": None, "doctorProbe": None},
        )
        cutcli = tool_state_override.get(
            "cutcli",
            {
                "available": False,
                "binary": None,
                "versionProbe": None,
                "cloudAuthProbe": None,
                "cloudRenderVerified": False,
            },
        )
        pycapcut = tool_state_override.get(
            "pyCapCut",
            {"module": "pycapcut", "available": False, "origin": None},
        )
        pyjianying = tool_state_override.get(
            "pyJianYingDraft",
            {"module": "pyJianYingDraft", "available": False, "origin": None},
        )
    else:
        tool_state_source = "local"
        capcut_cli = capcut_cli_state()
        cutcli = cutcli_state()
        pycapcut = python_module_available("pycapcut")
        pyjianying = python_module_available("pyJianYingDraft")
    tool_available = bool(
        capcut_cli.get("available")
        or cutcli.get("available")
        or pycapcut.get("available")
        or pyjianying.get("available")
    )

    readable_project_count = sum(1 for project in projects if project.get("hasReadableDraftJson"))
    opaque_project_count = sum(1 for project in projects if project.get("hasEncryptedOrOpaqueDraft"))
    direct_create_possible = bool(tool_available and existing_roots)
    direct_modify_possible = bool(tool_available and readable_project_count)
    direct_draft_automation_ready = bool(direct_create_possible or direct_modify_possible)
    direct_export_verified = False

    checks: list[dict[str, Any]] = []

    def add_check(name: str, status: str, evidence: Any, detail: str = "") -> None:
        checks.append({"name": name, "status": status, "detail": detail, "evidence": evidence})

    add_check(
        "Unofficial local draft automation tooling is available",
        "passed" if tool_available else ("blocked" if require_ready else "warning"),
        {
            "capcutCliAvailable": capcut_cli.get("available"),
            "cutcliAvailable": cutcli.get("available"),
            "pyCapCutAvailable": pycapcut.get("available"),
            "pyJianYingDraftAvailable": pyjianying.get("available"),
        },
        "Install capcut-cli, cutcli, pycapcut, or pyJianYingDraft before attempting non-GUI draft generation.",
    )
    add_check(
        "Local draft root exists",
        "passed" if existing_roots else ("blocked" if require_ready else "warning"),
        {"existingDraftRoots": [str(root) for root in existing_roots], "searchedDraftRoots": [str(root) for root in roots]},
        "A draft root is needed before writing a project the desktop app can see.",
    )
    add_check(
        "At least one readable plaintext draft timeline is available",
        "passed"
        if readable_project_count
        else ("blocked" if (require_ready and projects) or require_plaintext_template else "warning"),
        {
            "readableDraftProjectCount": readable_project_count,
            "draftProjectCount": len(projects),
            "encryptedOrOpaqueDraftProjectCount": opaque_project_count,
            "plaintextTemplateRequired": require_plaintext_template,
        },
        "Plaintext JSON is required for safe template modification. Encrypted/opaque JianYing drafts must not be edited blindly.",
    )
    add_check(
        "Encrypted or opaque JianYing drafts are detected instead of modified",
        "passed",
        {
            "encryptedOrOpaqueDraftProjectCount": opaque_project_count,
            "policy": "detect_only_do_not_decrypt",
        },
    )
    add_check(
        "Direct draft automation does not claim in-app TTS or final export",
        "passed",
        {
            "directDraftAutomationReady": direct_draft_automation_ready,
            "directCreateDraftPossible": direct_create_possible,
            "directModifyDraftPossible": direct_modify_possible,
            "directDraftExportVerified": direct_export_verified,
            "requiresGuiForFinalCapCutExport": True,
            "cutcliCloudRenderVerified": cutcli.get("cloudRenderVerified") is True,
            "claimsCutcliCloudRender": False,
        },
        "Draft JSON tooling can prepare/edit a local project, but final CapCut/JianYing render and in-app TTS still need app proof.",
    )
    add_check(
        "Community tooling registry separates draft generation, cloud candidates, and final export proof",
        "passed",
        tool_registry,
        "GitHub/community tools can justify draft experiments or cloud/API experiments, but macOS no-GUI final export is still unverified.",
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
            "capcutCliAvailable": capcut_cli.get("available"),
            "capcutCliBinary": capcut_cli.get("binary"),
            "cutcliAvailable": cutcli.get("available"),
            "cutcliBinary": cutcli.get("binary"),
            "cutcliCloudRenderVerified": cutcli.get("cloudRenderVerified") is True,
            "claimsCutcliCloudRender": False,
            "pyCapCutAvailable": pycapcut.get("available"),
            "pyJianYingDraftAvailable": pyjianying.get("available"),
            "localDraftAutomationToolAvailable": tool_available,
            "toolStateSource": tool_state_source,
            "draftRootCount": len(existing_roots),
            "includeCommonDraftRoots": include_common_roots,
            "draftProjectCount": len(projects),
            "readableDraftProjectCount": readable_project_count,
            "encryptedOrOpaqueDraftProjectCount": opaque_project_count,
            "plaintextTemplateRequired": require_plaintext_template,
            "plaintextTemplateReady": bool(readable_project_count),
            "directCreateDraftPossible": direct_create_possible,
            "directModifyDraftPossible": direct_modify_possible,
            "directDraftAutomationReady": direct_draft_automation_ready,
            "directDraftExportVerified": direct_export_verified,
            "requiresGuiForFinalCapCutExport": True,
            "toolCandidateCount": tool_registry["toolCandidateCount"],
            "draftAutomationCandidateCount": tool_registry["draftAutomationCandidateCount"],
            "cloudRenderCandidateCount": tool_registry["cloudRenderCandidateCount"],
            "cloudRenderVerified": tool_registry["cloudRenderVerified"],
            "macosNoGuiFinalExportStillUnverified": tool_registry["macosNoGuiFinalExportStillUnverified"],
            "requiresSeparateCloudRenderExperiment": tool_registry["requiresSeparateCloudRenderExperiment"],
            "detectsJianyingEncryptedDrafts": True,
            "decryptsJianyingDrafts": False,
            "claimsJianyingTtsOrExport": False,
            "claimsFinalCapcutBackendAutomation": False,
            "passed": sum(1 for check in checks if check["status"] == "passed"),
            "blocked": len(blockers),
            "warnings": len(warnings),
            "total": len(checks),
        },
        "tools": {
            "capcutCli": capcut_cli,
            "cutcli": cutcli,
            "pyCapCut": pycapcut,
            "pyJianYingDraft": pyjianying,
        },
        "toolRegistry": tool_registry,
        "draftRoots": {
            "searched": [str(root) for root in roots],
            "existing": [str(root) for root in existing_roots],
            "includeCommonDraftRoots": include_common_roots,
        },
        "draftProjects": projects,
        "researchSources": TOOL_SOURCES,
        "nextActions": [
            "Prefer DaVinci Resolve for the current fully automated finishing path.",
            "If CapCut International or plaintext draft roots exist, run a throwaway draft-generation experiment before using real media.",
            "If cloud/API render tooling is selected, run a separate credentials-safe experiment and audit the exported MP4 before treating it as a backend path.",
            "If only encrypted JianYing 6+ drafts are found, do not decrypt or modify them; use GUI proof or switch to CapCut/plaintext draft workflow.",
            "Never claim Jianying/CapCut TTS or final export from draft JSON evidence alone.",
        ],
        "safety": {
            "launchesJianyingOrCapCut": False,
            "writesDraftProject": False,
            "decryptsDrafts": False,
            "queuesRender": False,
            "startsRender": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
        },
    }


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Jianying/CapCut Draft Automation Audit",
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
    lines.extend(["", "## Research Sources"])
    for source in report["researchSources"]:
        lines.append(f"- {source['name']}: {source['url']}")
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit non-GUI Jianying/CapCut local draft automation readiness.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--draft-root", action="append", default=[])
    parser.add_argument("--require-ready", action="store_true")
    parser.add_argument(
        "--require-plaintext-template",
        action="store_true",
        help="Block unless at least one supplied or discovered draft project has plaintext timeline JSON.",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(
        args.draft_root,
        require_ready=args.require_ready,
        require_plaintext_template=args.require_plaintext_template,
    )
    output_dir = Path(args.output_dir).expanduser().resolve()
    write_json(output_dir / "jianying_capcut_draft_automation_audit.json", report)
    write_markdown(output_dir / "jianying_capcut_draft_automation_audit.md", report)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"], "warnings": report["warnings"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

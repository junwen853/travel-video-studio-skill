#!/usr/bin/env python3
"""Audit local Jianying/CapCut availability without launching GUI apps."""

from __future__ import annotations

import argparse
import json
import plistlib
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any


APP_DIRS = [
    Path("/Applications"),
    Path.home() / "Applications",
    Path("/System/Applications"),
    Path("/System/Volumes/Data/Applications"),
]

NAME_TOKENS = ("剪映", "Jianying", "CapCut", "Cap Cut")
BUNDLE_ID_TOKENS = ("jianying", "capcut", "lemon.lv", "bytedance")
KNOWN_APP_NAMES = (
    "CapCut.app",
    "Cap Cut.app",
    "Jianying.app",
    "JianyingPro.app",
    "VideoFusion-macOS.app",
    "剪映.app",
    "剪映专业版.app",
)


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def search_roots() -> list[Path]:
    roots: list[Path] = []
    for root in APP_DIRS:
        if root.exists():
            roots.append(root)
    users_root = Path("/Users")
    if users_root.exists():
        for user_dir in sorted(users_root.iterdir()):
            if user_dir.name.startswith("."):
                continue
            app_dir = user_dir / "Applications"
            if app_dir.exists() and app_dir not in roots:
                roots.append(app_dir)
    seen: set[str] = set()
    unique_roots: list[Path] = []
    for root in roots:
        key = str(root)
        if key not in seen:
            seen.add(key)
            unique_roots.append(root)
    return unique_roots


def add_candidate(path: Path, candidates: list[Path], seen: set[str]) -> None:
    if not path.exists() or not path.is_dir():
        return
    resolved = path.resolve()
    try:
        stat = resolved.stat()
        identity = f"{stat.st_dev}:{stat.st_ino}"
    except OSError:
        identity = str(resolved)
    if identity not in seen:
        seen.add(identity)
        candidates.append(path.resolve())


def candidate_app_paths() -> list[Path]:
    seen: set[str] = set()
    candidates: list[Path] = []
    for app_dir in search_roots():
        if not app_dir.exists():
            continue
        for app_name in KNOWN_APP_NAMES:
            add_candidate(app_dir / app_name, candidates, seen)
        for path in sorted(app_dir.glob("*.app")):
            if any(token.lower() in path.name.lower() for token in NAME_TOKENS):
                add_candidate(path, candidates, seen)
    try:
        result = subprocess.run(
            [
                "mdfind",
                "kMDItemKind == 'Application' && (kMDItemFSName == '*剪映*' || kMDItemFSName == '*CapCut*' || kMDItemFSName == '*Jianying*' || kMDItemFSName == 'VideoFusion-macOS.app' || kMDItemCFBundleIdentifier == 'com.lemon.lvpro')",
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        for line in result.stdout.splitlines():
            path = Path(line.strip())
            add_candidate(path, candidates, seen)
    except FileNotFoundError:
        pass
    return candidates


def plist_payload(path: Path) -> dict[str, Any]:
    info_plist = path / "Contents" / "Info.plist"
    if not info_plist.exists():
        return {"exists": False, "path": str(info_plist)}
    try:
        data = plistlib.loads(info_plist.read_bytes())
    except Exception as exc:  # noqa: BLE001
        return {"exists": True, "path": str(info_plist), "error": str(exc)}
    keys = [
        "CFBundleName",
        "CFBundleDisplayName",
        "CFBundleIdentifier",
        "CFBundleShortVersionString",
        "CFBundleVersion",
        "CFBundleExecutable",
        "LSMinimumSystemVersion",
    ]
    return {"exists": True, "path": str(info_plist), **{key: data.get(key) for key in keys}}


def app_record(path: Path) -> dict[str, Any]:
    info = plist_payload(path)
    executable = info.get("CFBundleExecutable")
    executable_path = path / "Contents" / "MacOS" / str(executable) if executable else None
    searchable_text = " ".join(
        str(value or "")
        for value in [
            path.name,
            info.get("CFBundleName"),
            info.get("CFBundleDisplayName"),
            info.get("CFBundleIdentifier"),
        ]
    )
    matched_tokens = [token for token in NAME_TOKENS if token.lower() in searchable_text.lower()]
    matched_bundle_tokens = [token for token in BUNDLE_ID_TOKENS if token.lower() in str(info.get("CFBundleIdentifier") or "").lower()]
    return {
        "path": str(path),
        "name": path.name,
        "info": info,
        "matchedNameTokens": matched_tokens,
        "matchedBundleTokens": matched_bundle_tokens,
        "executablePath": str(executable_path) if executable_path else None,
        "executableExists": bool(executable_path and executable_path.exists()),
        "executableIsFile": bool(executable_path and executable_path.is_file()),
    }


def add_check(checks: list[dict[str, Any]], name: str, status: str, evidence: Any, detail: str = "") -> None:
    checks.append({"name": name, "status": status, "detail": detail, "evidence": evidence})


def build_report(require_installed: bool = False) -> dict[str, Any]:
    apps = [app_record(path) for path in candidate_app_paths()]
    app_count = len(apps)
    metadata_readable = [app for app in apps if app.get("info", {}).get("exists") and not app.get("info", {}).get("error")]
    executable_apps = [app for app in apps if app.get("executableExists") and app.get("executableIsFile")]
    checks: list[dict[str, Any]] = []

    add_check(
        checks,
        "Jianying/CapCut app bundle is installed" if app_count else "Jianying/CapCut app bundle is not installed",
        "passed" if app_count else ("blocked" if require_installed else "warning"),
        {"appCount": app_count, "applications": apps},
        "Install Jianying/CapCut before GUI import, in-app TTS, or GUI export can be verified.",
    )
    if app_count:
        add_check(
            checks,
            "Jianying/CapCut bundle metadata is readable",
            "passed" if len(metadata_readable) == app_count else "warning",
            {"readableMetadataCount": len(metadata_readable), "appCount": app_count},
        )
        add_check(
            checks,
            "Jianying/CapCut executable is present",
            "passed" if executable_apps else "blocked",
            {"executableAppCount": len(executable_apps), "applications": apps},
            "Reinstall the app if the app bundle exists but Contents/MacOS executable is missing.",
        )
    add_check(
        checks,
        "Direct Jianying/CapCut scripting API is not assumed",
        "passed",
        {
            "directApiAssumed": False,
            "stableLocalPublicApiKnown": False,
            "supportedPath": "prepare_jianying_handoff_package.py plus GUI/Computer Use only after app detection and approval",
        },
    )
    add_check(
        checks,
        "Jianying/CapCut TTS and export require GUI readback before claims",
        "passed",
        {
            "ttsClaimAllowedNow": False,
            "exportClaimAllowedNow": False,
            "requiredProof": [
                "app launched or controlled through GUI",
                "media imported",
                "TXT/SRT or text pasted into in-app TTS",
                "test export completed",
                "exported file read back by ffprobe/QA",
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
            "installed": app_count > 0,
            "appCount": app_count,
            "searchRoots": [str(root) for root in search_roots()],
            "knownAppNames": list(KNOWN_APP_NAMES),
            "readableMetadataCount": len(metadata_readable),
            "executableAppCount": len(executable_apps),
            "passed": sum(1 for check in checks if check["status"] == "passed"),
            "blocked": len(blockers),
            "warnings": len(warnings),
            "total": len(checks),
        },
        "applications": apps,
        "capabilities": {
            "directApiAssumed": False,
            "guiAutomationPossible": bool(executable_apps),
            "handoffPackageSupported": True,
            "ttsRecommendedInApp": bool(executable_apps),
            "ttsVerified": False,
            "exportVerified": False,
        },
        "nextActions": [
            "Use prepare_jianying_handoff_package.py to create media/SRT/TXT/BGM handoff.",
            "If an app bundle is installed and the user wants Jianying TTS/export, use GUI/Computer Use to import the handoff package.",
            "After GUI export, run ffprobe and normal travel-video QA before claiming Jianying output.",
        ],
        "safety": {
            "launchesGui": False,
            "writesEditorProject": False,
            "queuesRender": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
        },
    }


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Jianying/CapCut State Audit",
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
        if check.get("detail") and check["status"] != "passed":
            lines.append(f"  - Next: {check['detail']}")
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit Jianying/CapCut app readiness without launching GUI apps.")
    parser.add_argument("--output-dir")
    parser.add_argument("--require-installed", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(require_installed=args.require_installed)
    if args.output_dir:
        output_dir = Path(args.output_dir).expanduser().resolve()
        write_json(output_dir / "jianying_capcut_state_audit.json", report)
        write_markdown(output_dir / "jianying_capcut_state_audit.md", report)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"], "warnings": report["warnings"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

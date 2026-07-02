#!/usr/bin/env python3
"""Audit that the Skill has not regressed below the v0.1.2 baseline."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any


REQUIRED_FILES = {
    "parallel_world_reference": "references/parallel-world-vlog-style.md",
    "title_typography_plan": "scripts/prepare_title_typography_plan.py",
    "cover_title_contract": "scripts/audit_cover_title_contract.py",
    "reference_batch_profile": "scripts/prepare_reference_batch_profile.py",
    "reference_review_repair": "scripts/prepare_reference_review_repair_plan.py",
    "skill_maturity_contract": "scripts/audit_skill_maturity_contract.py",
}

TOKEN_CHECKS = [
    {
        "id": "parallel_world_full_review_profile",
        "name": "Parallel World reference profile is based on full-video review, not random frames",
        "file": "references/parallel-world-vlog-style.md",
        "tokens": [
            "Do not rely on a few random extracted frames",
            "full-film timeline strips",
            "opening strips",
            "ending strips",
            "scene-cut pacing",
            "audio loudness",
            "whole beginning-to-end timeline",
            "ready_no_reference_review_repairs_needed",
            "non-copying",
        ],
    },
    {
        "id": "cover_hero_title_formula",
        "name": "Cover and hero-title formula preserves the v0.1.2 title lessons",
        "file": "references/parallel-world-vlog-style.md",
        "tokens": [
            "high-recognition establishing image",
            "aerial",
            "skyline",
            "coast",
            "bridge",
            "oversized 1-5 word Chinese destination title",
            "small English romanization/place name",
            "yellow/orange/white",
            "project slugs",
            "route arrows",
            "black slates",
            "stacked city names",
        ],
    },
    {
        "id": "skill_loads_parallel_world_reference",
        "name": "Main Skill workflow still points agents to the Parallel World reference",
        "file": "SKILL.md",
        "tokens": [
            "references/parallel-world-vlog-style.md",
            "叽叽歪歪的平行世界",
            "videos/screenshots",
            "cover/title",
            "Do not rely on memory or conversation context",
            "For cover, thumbnail, and hero title design",
        ],
    },
    {
        "id": "title_typography_and_cover_gates",
        "name": "Title typography and cover gates still enforce clean hero titles",
        "file": "SKILL.md",
        "tokens": [
            "prepare_title_typography_plan.py",
            "audit_cover_title_contract.py",
            "audit_title_visual_proof_contract.py",
            "audit_rendered_title_visibility_contract.py",
            "oversized destination title",
            "short designed English/place subtitle",
            "no route/date/project labels",
        ],
    },
    {
        "id": "title_script_carries_decision_fields",
        "name": "Title typography script still carries approval fields and title-zone checks",
        "file": "scripts/prepare_title_typography_plan.py",
        "tokens": [
            "approvedTitleText",
            "approvedSubtitleText",
            "approvedFontFamily",
            "approvedBackgroundSource",
            "titleZoneSubtitleSuppressionChecked",
            "noStackedTextChecked",
            "Cover/hero title candidate uses a high-recognition establishing background",
        ],
    },
    {
        "id": "cover_contract_checks_real_media",
        "name": "Cover contract still checks real media, title wording, and screenshot-free output",
        "file": "scripts/audit_cover_title_contract.py",
        "tokens": [
            "Opening cover/hero title segment exists",
            "Main title is oversized destination text only",
            "Secondary title is a short designed English/place line",
            "Background is high-recognition scenic video",
            "clean 16:9 deliverable style",
            "Title plan and title bridge contract support the hero title",
        ],
    },
    {
        "id": "maturity_preserves_v012_lessons",
        "name": "Skill maturity still preserves full-reference, cover, opening, transition, and ending lessons",
        "file": "scripts/audit_skill_maturity_contract.py",
        "tokens": [
            "Parallel World full-review, cover, opening, transition, and ending lessons are reusable",
            "Cover title contract enforces Parallel World-style hero title without route/date clutter",
            "reference_review_repair_plan_ready",
            "cover_title_contract_ready",
            "reference_profile_application_contract_ready",
        ],
    },
]

PRIVATE_ARTIFACT_PATTERNS = [
    re.compile(r"/Users/pengyang(?:/|$)"),
    re.compile(r"/Volumes/My Passport(?:/|$)"),
    re.compile(r"/private/tmp/(?:travel|final|codex|video)", re.IGNORECASE),
    re.compile(r"/tmp/final-bgm-mix-audit-smoke(?:/|$)"),
    re.compile(r"Desktop/截屏"),
    re.compile(r"Downloads/.+\.(?:mp4|mov|m4v|jpg|png|json|srt|txt)", re.IGNORECASE),
]

SCAN_SUFFIXES = {".md", ".py", ".yaml", ".yml", ".json", ".toml", ".txt"}


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore") if path.exists() else ""


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# v0.1.2 Baseline Regression Audit",
        "",
        f"Status: `{report['status']}`",
        f"Skill: `{report['skillDir']}`",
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
    lines.extend(["", "## Checks"])
    for check in report["checks"]:
        lines.append(f"- `{check['status']}` {check['name']}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def add_check(checks: list[dict[str, Any]], name: str, passed: bool, evidence: Any, *, warning: bool = False) -> None:
    checks.append(
        {
            "name": name,
            "status": "passed" if passed else ("warning" if warning else "blocked"),
            "evidence": evidence,
        }
    )


def token_check(skill_dir: Path, spec: dict[str, Any]) -> dict[str, Any]:
    path = skill_dir / str(spec["file"])
    text = read_text(path)
    tokens = [str(token) for token in spec["tokens"]]
    hits = {token: token in text for token in tokens}
    return {
        "file": str(path),
        "exists": path.exists(),
        "tokens": hits,
        "missing": [token for token, present in hits.items() if not present],
    }


def scan_private_artifacts(skill_dir: Path) -> dict[str, Any]:
    matches: list[dict[str, Any]] = []
    scanned = 0
    for path in sorted(skill_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SCAN_SUFFIXES:
            continue
        if any(part in {".git", "__pycache__", "qa"} for part in path.parts):
            continue
        scanned += 1
        text = read_text(path)
        for line_no, line in enumerate(text.splitlines(), start=1):
            if path.name == Path(__file__).name and "re.compile" in line:
                continue
            for pattern in PRIVATE_ARTIFACT_PATTERNS:
                if pattern.search(line):
                    matches.append(
                        {
                            "file": str(path.relative_to(skill_dir)),
                            "line": line_no,
                            "pattern": pattern.pattern,
                            "text": line.strip()[:240],
                        }
                    )
    return {"filesScanned": scanned, "matchCount": len(matches), "matches": matches[:80]}


def build_report(skill_dir: Path, output_dir: Path) -> dict[str, Any]:
    skill_dir = skill_dir.expanduser().resolve()
    checks: list[dict[str, Any]] = []

    file_evidence = {}
    missing_files: list[str] = []
    for key, rel in REQUIRED_FILES.items():
        path = skill_dir / rel
        exists = path.exists() and path.stat().st_size > 0
        file_evidence[key] = {"path": str(path), "exists": exists}
        if not exists:
            missing_files.append(rel)
    add_check(
        checks,
        "v0.1.2 baseline files still exist",
        not missing_files,
        {"files": file_evidence, "missing": missing_files},
    )

    token_results = {}
    for spec in TOKEN_CHECKS:
        result = token_check(skill_dir, spec)
        token_results[spec["id"]] = result
        add_check(checks, spec["name"], not result["missing"], result)

    private_scan = scan_private_artifacts(skill_dir)
    add_check(
        checks,
        "Skill contains no private local download, desktop, drive, or temp-frame paths from the v0.1.2 learning run",
        private_scan["matchCount"] == 0,
        private_scan,
    )

    blockers = [check["name"] for check in checks if check["status"] == "blocked"]
    warnings = [check["name"] for check in checks if check["status"] == "warning"]
    status = "blocked" if blockers else ("passed_with_warnings" if warnings else "passed")
    return {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "skillDir": str(skill_dir),
        "outputDir": str(output_dir),
        "summary": {
            "baseline": "v0.1.2",
            "passed": sum(1 for check in checks if check["status"] == "passed"),
            "blocked": len(blockers),
            "warnings": len(warnings),
            "total": len(checks),
            "privateArtifactMatchCount": private_scan["matchCount"],
        },
        "checks": checks,
        "blockers": blockers,
        "warnings": warnings,
        "safety": {
            "writesResolve": False,
            "queuesRender": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit that the Skill still preserves the v0.1.2 Parallel World cover/title/reference baseline.")
    parser.add_argument("--skill-dir", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--output-dir")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    skill_dir = Path(args.skill_dir)
    output_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else (skill_dir.expanduser().resolve() / "qa" / "v012_baseline_regression")
    report = build_report(skill_dir, output_dir)
    write_json(output_dir / "v012_baseline_regression_audit.json", report)
    write_markdown(output_dir / "v012_baseline_regression_audit.md", report)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"], "warnings": report["warnings"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if report["status"] != "blocked" else 2


if __name__ == "__main__":
    raise SystemExit(main())

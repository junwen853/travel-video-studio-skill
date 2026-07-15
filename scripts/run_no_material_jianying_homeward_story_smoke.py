#!/usr/bin/env python3
"""Guard the Jianying homeward POV story policy without user media or app writes."""

from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_builder(skill_dir: Path) -> Any:
    path = skill_dir / "scripts" / "build_jianying_native_draft.py"
    spec = importlib.util.spec_from_file_location("jianying_native_builder", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to import {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build_bad_trap(good: dict[str, Any]) -> dict[str, Any]:
    bad = copy.deepcopy(good)
    bad["clips"][0]["volume"] = 1.0
    bad["clips"][1]["role"] = "clean_title_establishing"
    bad["clips"][2]["transitionAfter"] = {
        "name": "横向分割",
        "durationSeconds": 0.9,
        "family": "horizontal_split_accent",
        "motionAccent": True,
        "motionEvidence": "",
        "bgmHitAligned": False,
        "titleSafe": False,
        "minimumLandingHoldSeconds": 0.2,
    }
    bad["subtitles"] = {}
    bad["tts"]["enabled"] = True
    return bad


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    skill_dir = Path(args.skill_dir).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    example_path = skill_dir / "examples" / "jianying-homeward-pov-edit-spec.example.json"
    example = json.loads(example_path.read_text(encoding="utf-8"))
    builder = load_builder(skill_dir)
    good = builder.jianying_story_contract(example, example.get("clips") or [])
    bad_spec = build_bad_trap(example)
    bad = builder.jianying_story_contract(bad_spec, bad_spec.get("clips") or [])

    good_summary = good.get("summary") if isinstance(good.get("summary"), dict) else {}
    summary = {
        "goodHomewardStoryPolicyPassed": good.get("status") == "passed" and not good.get("blockers"),
        "badHomewardStoryTrapBlocked": bad.get("status") == "blocked" and len(bad.get("blockers") or []) >= 7,
        "badTrapBlockerCount": len(bad.get("blockers") or []),
        "bgmOnlySourceAudioMuted": good_summary.get("bgmOnly") is True and good_summary.get("sourceAudioMuted") is True,
        "viewerFacingCaptionsRequired": good_summary.get("viewerFacingCaptionsRequired") is True,
        "cleanTitleRequired": good_summary.get("cleanTitleRequired") is True,
        "ttsForbidden": good_summary.get("ttsForbidden") is True,
        "horizontalSplitMotionAccentRare": int(good_summary.get("motionAccentCount") or 0) == 1
        and float(good_summary.get("motionAccentShare") or 1.0) <= 0.18,
        "minimumFiveStableBoundariesPolicy": int(good_summary.get("minimumStableBoundariesBetweenMotionAccents") or 0) >= 5,
        "homewardTaskChainRequired": good_summary.get("homewardTaskChainRequired") is True,
        "bgmCoversVisualTimeline": abs(float(good_summary.get("visualTimelineDurationSeconds") or 0.0) - 39.6) <= 0.01,
        "humanBgmListenRequired": good_summary.get("humanBgmListenRequired") is True,
        "fullExportWatchdownRequired": good_summary.get("fullExportWatchdownRequired") is True,
        "usesFreeNativeHorizontalSplitName": any(
            isinstance(clip.get("transitionAfter"), dict)
            and clip["transitionAfter"].get("name") == "横向分割"
            for clip in (example.get("clips") or [])
            if isinstance(clip, dict)
        ),
        "requiresRealJianyingRoundtripAndExport": True,
        "claimsFinalJianyingFilmFromStaticSmoke": False,
    }
    non_boolean = {"badTrapBlockerCount"}
    blockers = [key for key, value in summary.items() if key not in non_boolean and key != "claimsFinalJianyingFilmFromStaticSmoke" and value is not True]
    if summary["claimsFinalJianyingFilmFromStaticSmoke"] is not False:
        blockers.append("claimsFinalJianyingFilmFromStaticSmoke")
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": "passed" if not blockers else "blocked",
        "summary": {**summary, "blockers": len(blockers)},
        "blockers": blockers,
        "goodFixture": good,
        "badTrapFixture": bad,
        "examplePath": str(example_path),
        "safety": {
            "usesUserFootage": False,
            "writesJianyingDraft": False,
            "launchesJianying": False,
            "queuesExport": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "claimsFinalFilmQuality": False,
        },
    }
    write_json(output_dir / "no_material_jianying_homeward_story_smoke_report.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Jianying homeward story-policy smoke.")
    parser.add_argument("--skill-dir", default=str(Path(__file__).resolve().parent.parent))
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())

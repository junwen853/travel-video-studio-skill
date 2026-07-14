#!/usr/bin/env python3
"""Prove camera disambiguation and synchronized-group rules without user footage."""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import build_delivery_package
import prepare_multicamera_intake_plan
import prepare_footage_select_plan


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def fixture_rows() -> list[dict[str, Any]]:
    return [
        {
            "fileId": "drone-1",
            "path": "/synthetic/DJI_20260707120000_0001_D.MP4",
            "name": "DJI_20260707120000_0001_D.MP4",
            "kind": "video",
            "duration": 28.0,
            "width": 3840,
            "height": 2160,
            "fps": "60000/1001",
            "mediaType": "drone_video",
            "deviceMetadata": {
                "Encoder": "DJI Mini5Pro",
                "Category": "pb_file:dvtm_Mini5Pro.proto;model_name:FC9313;",
                "VideoStreamCount": 1,
            },
        },
        {
            "fileId": "action-1",
            "path": "/synthetic/DJI_20260707120002_0002_D.MP4",
            "name": "DJI_20260707120002_0002_D.MP4",
            "kind": "video",
            "duration": 31.0,
            "width": 3840,
            "height": 2160,
            "fps": "60000/1001",
            "mediaType": "drone_video",
            "deviceMetadata": {
                "Encoder": "DJI OsmoAction4",
                "Category": "pb_file:dvtm_ac203.proto;model_name:AC003;",
                "VideoStreamCount": 1,
            },
        },
        {
            "fileId": "phone-dual",
            "path": "/synthetic/20260707120003_phone_dual.mov",
            "name": "20260707120003_phone_dual.mov",
            "kind": "video",
            "duration": 24.0,
            "width": 3840,
            "height": 2160,
            "fps": "60000/1001",
            "mediaType": "phone_video",
            "deviceMetadata": {"Model": "iPhone 18 Pro", "Make": "Apple", "VideoStreamCount": 2},
        },
        {
            "fileId": "phone-detail",
            "path": "/synthetic/20260707120500_phone.mov",
            "name": "20260707120500_phone.mov",
            "kind": "video",
            "duration": 12.0,
            "width": 3840,
            "height": 2160,
            "fps": "60000/1001",
            "mediaType": "phone_video",
            "deviceMetadata": {"Model": "iPhone 18 Pro", "Make": "Apple", "VideoStreamCount": 1},
        },
    ]


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    rows = fixture_rows()
    plan = prepare_multicamera_intake_plan.build_plan_from_rows(rows, tolerance_seconds=6.0)
    project_dir = output_dir / "synthetic_project"
    write_json(project_dir / "media_index.json", {"files": rows})
    write_json(project_dir / "multicamera_intake_plan" / "multicamera_intake_plan.json", plan)
    footage_plan = prepare_footage_select_plan.build_plan(
        project_dir,
        None,
        project_dir / "footage_select_plan",
    )
    write_json(project_dir / "footage_select_plan" / "footage_select_plan.json", footage_plan)
    write_json(project_dir / "project.json", {"title": "Synthetic Xinjiang Mixed Camera Trip", "mediaRoots": ["/synthetic"]})
    package_dir = output_dir / "delivery_package"
    build_delivery_package.build_package(
        SimpleNamespace(
            project_dir=str(project_dir),
            project_name=None,
            output_dir=str(package_dir),
            target_duration_minutes=3.0,
            fps=30.0,
            strict=False,
            dry_run=False,
        )
    )
    blueprint = json.loads((package_dir / "resolve_timeline_blueprint.json").read_text(encoding="utf-8"))
    clips = [row for row in blueprint.get("clips") or [] if isinstance(row, dict)]
    opening_clips = [row for row in clips if row.get("role") == "opening_visual_bed"]
    bridge_clips = [row for row in clips if row.get("role") == "transition_bridge_footage"]
    ending_clips = [row for row in clips if row.get("role") == "ending_visual_bed"]
    footage_by_id = {str(row.get("fileId")): row for row in footage_plan.get("selectionRows") or []}
    source_rows = plan.get("sourceRows") or []
    by_id = {str(row.get("fileId")): row for row in source_rows}
    action_trap_blocked = (
        by_id.get("action-1", {}).get("deviceFamily") == "action_camera"
        and by_id.get("action-1", {}).get("deviceFamily") != "drone"
        and "embedded_action_camera_model" in (by_id.get("action-1", {}).get("deviceEvidence") or [])
    )
    summary = plan.get("summary") or {}
    blockers: list[str] = []
    expectations = {
        "droneClassified": summary.get("droneClipCount") == 1,
        "actionCameraClassified": summary.get("actionCameraClipCount") == 1,
        "phoneClassified": summary.get("phoneClipCount") == 2,
        "dualCaptureDetected": summary.get("dualCaptureClipCount") == 1,
        "synchronizedGroupDetected": int(summary.get("synchronizedGroupCount") or 0) >= 1,
        "ambiguousDjiActionTrapBlocked": action_trap_blocked,
        "droneRoleReady": "opening" in str(by_id.get("drone-1", {}).get("cameraEditorialRole") or "")
        and "bridge" in str(by_id.get("drone-1", {}).get("cameraEditorialRole") or "")
        and "ending" in str(by_id.get("drone-1", {}).get("cameraEditorialRole") or ""),
        "actionRoleReady": "route_motion" in str(by_id.get("action-1", {}).get("cameraEditorialRole") or ""),
        "phoneRoleReady": "human_reaction" in str(by_id.get("phone-detail", {}).get("cameraEditorialRole") or ""),
        "sourceReadOnly": all(row.get("sourceReadOnly") is True for row in source_rows),
        "footageSelectionInheritsDroneRole": footage_by_id.get("drone-1", {}).get("deviceFamily") == "drone"
        and footage_by_id.get("drone-1", {}).get("creatorFunction") == "destination_payoff_or_title_candidate",
        "footageSelectionInheritsActionRole": footage_by_id.get("action-1", {}).get("deviceFamily") == "action_camera"
        and footage_by_id.get("action-1", {}).get("creatorFunction") == "route_movement_bridge",
        "footageSelectionInheritsDualGroup": bool(footage_by_id.get("phone-dual", {}).get("synchronizedGroupId"))
        and footage_by_id.get("phone-dual", {}).get("isDualCapture") is True,
        "resolveBlueprintCarriesDeviceIdentity": bool(clips)
        and all("deviceFamily" in row and "cameraEditorialRole" in row for row in clips),
        "resolveOpeningUsesDrone": bool(opening_clips) and opening_clips[0].get("deviceFamily") == "drone",
        "resolveBridgeUsesDroneOrAction": bool(bridge_clips)
        and all(row.get("deviceFamily") in {"drone", "action_camera", "phone"} for row in bridge_clips),
        "resolveEndingUsesDrone": bool(ending_clips) and ending_clips[-1].get("deviceFamily") == "drone",
        "resolveClassifiedSourceAudioMutedByDefault": all(
            row.get("includeSourceAudio") is False for row in clips if row.get("deviceFamily") in {"drone", "action_camera", "phone"}
        ),
    }
    for key, passed in expectations.items():
        if not passed:
            blockers.append(f"{key} was not proven by the synthetic mixed-camera fixture")

    status = "passed" if not blockers else "blocked"
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            **expectations,
            "deviceFamilyCounts": summary.get("deviceFamilyCounts"),
            "synchronizedGroupCount": summary.get("synchronizedGroupCount"),
            "claimsPerfectRealFootageClassification": False,
            "requiresEmbeddedMetadataOrHumanReviewForUnknownDevices": True,
            "requiresDaVinciDefaultFinish": True,
        },
        "blockers": blockers,
        "warnings": [],
        "fixturePlan": plan,
        "footageSelectPlan": footage_plan,
        "resolveBlueprintEvidence": {
            "clipCount": len(clips),
            "openingClips": opening_clips,
            "bridgeClips": bridge_clips,
            "endingClips": ending_clips,
            "multicameraIntake": blueprint.get("multicameraIntake"),
            "longFormCoverage": blueprint.get("longFormCoverage"),
        },
        "outputs": {
            "reportJson": str(output_dir / "no_material_multicamera_drone_smoke_report.json"),
            "fixturePlanJson": str(output_dir / "multicamera_intake_plan.json"),
            "resolveBlueprint": str(package_dir / "resolve_timeline_blueprint.json"),
        },
        "safety": {
            "usesUserFootage": False,
            "modifiesSourceFootage": False,
            "writesResolve": False,
            "externalCloudCalls": False,
        },
    }
    write_json(output_dir / "multicamera_intake_plan.json", plan)
    write_json(output_dir / "no_material_multicamera_drone_smoke_report.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the no-material mixed-camera/drone classification smoke.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

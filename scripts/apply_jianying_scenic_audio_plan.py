#!/usr/bin/env python3
"""Apply an audited scenic-music plan to a Jianying native edit spec."""

from __future__ import annotations

import argparse
import copy
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import build_jianying_native_draft


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Replace or extend Jianying BGM rows from a named scenic-audio plan."
    )
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output-spec", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--json", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    source_spec = args.spec.expanduser().resolve()
    plan_path = args.plan.expanduser().resolve()
    output_spec = args.output_spec.expanduser().resolve()
    report_path = args.report.expanduser().resolve()
    spec = copy.deepcopy(load_json(source_spec))
    plan = load_json(plan_path)
    tracks = {
        str(row.get("id") or "").strip(): row
        for row in (plan.get("tracks") or [])
        if isinstance(row, dict) and str(row.get("id") or "").strip()
    }
    blockers: list[str] = []
    placements: list[dict[str, Any]] = []
    for index, row in enumerate(plan.get("placements") or [], start=1):
        if not isinstance(row, dict):
            blockers.append(f"placement {index} is not an object")
            continue
        track_id = str(row.get("trackId") or "").strip()
        track = tracks.get(track_id)
        if not track:
            blockers.append(f"placement {index} references unknown trackId {track_id!r}")
            continue
        path = Path(str(track.get("path") or "")).expanduser().resolve()
        start = as_float(row.get("timelineStartSeconds"), -1.0)
        duration = as_float(row.get("durationSeconds"), 0.0)
        source_start = as_float(row.get("sourceStartSeconds"), 0.0)
        speed = as_float(row.get("playbackSpeed"), as_float(track.get("playbackSpeed"), 1.0))
        if not path.is_file():
            blockers.append(f"placement {index} music file is missing: {path}")
        if start < 0.0 or duration <= 0.0 or source_start < 0.0 or speed <= 0.0:
            blockers.append(f"placement {index} has an invalid timeline/source range")
        placements.append(
            {
                "path": str(path),
                "timelineStartSeconds": round(start, 3),
                "sourceStartSeconds": round(source_start, 3),
                "durationSeconds": round(duration, 3),
                "playbackSpeed": round(speed, 6),
                "changePitch": bool(row.get("changePitch", track.get("changePitch", True))),
                "volume": round(as_float(row.get("volume"), as_float(track.get("volume"), 0.16)), 4),
                "fadeInSeconds": round(as_float(row.get("fadeInSeconds"), 1.0), 3),
                "fadeOutSeconds": round(as_float(row.get("fadeOutSeconds"), 1.5), 3),
                "track": str(row.get("track") or "bgm"),
                "role": "bgm",
                "title": str(track.get("title") or track_id),
                "provider": str(track.get("provider") or "approved local music asset"),
                "requestedReference": str(
                    row.get("requestedReference") or track.get("requestedReference") or ""
                ),
                "matchType": str(row.get("matchType") or track.get("matchType") or "approved_scene_match"),
                "sceneType": str(row.get("sceneType") or track.get("sceneType") or "drone_scenic"),
                "use": str(row.get("use") or track.get("use") or "Selected muted scenic picture only."),
                "coveragePlanId": str(plan.get("id") or plan_path.stem),
            }
        )

    if placements:
        ordered = sorted(placements, key=lambda row: (row["timelineStartSeconds"], row["durationSeconds"]))
        for left, right in zip(ordered, ordered[1:]):
            left_end = left["timelineStartSeconds"] + left["durationSeconds"]
            if right["timelineStartSeconds"] < left_end - 0.05:
                blockers.append(
                    "planned BGM rows overlap on one track at "
                    f"{right['timelineStartSeconds']:.3f}s"
                )

    retained_audio = [
        row
        for row in (spec.get("audio") or [])
        if isinstance(row, dict)
        and not (
            plan.get("replaceAllBgm") is True
            and str(row.get("role") or "bgm").strip().lower() == "bgm"
        )
    ]
    spec["audio"] = sorted(
        [*retained_audio, *placements],
        key=lambda row: (
            as_float(row.get("timelineStartSeconds"), 0.0),
            0 if str(row.get("role") or "").lower() == "bgm" else 1,
        ),
    )
    policy = spec.setdefault("editorialPolicy", {})
    policy.update(plan.get("editorialPolicy") or {})
    policy["scenicAudioCoveragePlan"] = str(plan_path)
    policy["scenicAudioCoveragePlacementCount"] = len(placements)

    contract = build_jianying_native_draft.jianying_story_contract(
        spec,
        [row for row in (spec.get("clips") or []) if isinstance(row, dict)],
    )
    blockers.extend(contract.get("blockers") or [])
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": "passed" if not blockers else "blocked",
        "sourceSpec": str(source_spec),
        "plan": str(plan_path),
        "outputSpec": str(output_spec),
        "summary": {
            "replaceAllBgm": plan.get("replaceAllBgm") is True,
            "plannedBgmCount": len(placements),
            "retainedNonBgmAudioCount": len(retained_audio),
            "storyContractStatus": contract.get("status"),
            **(contract.get("summary") or {}),
        },
        "blockers": blockers,
        "warnings": contract.get("warnings") or [],
    }
    if not blockers:
        write_json(output_spec, spec)
    write_json(report_path, report)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not blockers else 2


if __name__ == "__main__":
    raise SystemExit(main())

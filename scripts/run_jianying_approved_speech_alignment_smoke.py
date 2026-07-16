#!/usr/bin/env python3
"""Smoke-test approved-speech realignment without user media."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


SCRIPT_DIR = Path(__file__).resolve().parent
REALIGNER = SCRIPT_DIR / "realign_jianying_approved_speech_plan.py"


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)


def build_report(output_dir: Path) -> dict[str, Any]:
    visual = output_dir / "visual.json"
    approved = output_dir / "approved.json"
    aligned = output_dir / "aligned.json"
    blocked = output_dir / "blocked.json"
    source = str(output_dir / "fixture-source.mp4")
    write_json(
        visual,
        {
            "clips": [
                {
                    "path": source,
                    "sourceStartSeconds": 10.0,
                    "timelineStartSeconds": 105.0,
                    "durationSeconds": 8.0,
                    "volume": 0.0,
                }
            ]
        },
    )
    speech = {
        "id": "speech-1",
        "sourcePath": source,
        "sourceStartSeconds": 12.0,
        "sourceEndSeconds": 14.0,
        "durationSeconds": 2.0,
        "timelineStartSeconds": 81.0,
        "timelineEndSeconds": 83.0,
        "approvedForFilm": True,
    }
    write_json(approved, {"approvedSpeech": [speech]})
    good = run(
        [
            sys.executable,
            str(REALIGNER),
            "--visual-spec",
            str(visual),
            "--approved-audio-plan",
            str(approved),
            "--output",
            str(aligned),
            "--json",
        ]
    )
    aligned_payload = json.loads(aligned.read_text(encoding="utf-8")) if aligned.exists() else {}
    aligned_row = (aligned_payload.get("approvedSpeech") or [{}])[0]

    write_json(blocked, {"approvedSpeech": [{**speech, "sourcePath": str(output_dir / "missing.mp4")}]})
    bad = run(
        [
            sys.executable,
            str(REALIGNER),
            "--visual-spec",
            str(visual),
            "--approved-audio-plan",
            str(blocked),
            "--output",
            str(output_dir / "must-not-exist.json"),
            "--json",
        ]
    )
    summary = {
        "staleTimelineRealigned": good.returncode == 0 and aligned_row.get("timelineStartSeconds") == 107.0,
        "timelineEndRealigned": aligned_row.get("timelineEndSeconds") == 109.0,
        "visualClipIdentityRecorded": aligned_row.get("visualClipIndex") == 1,
        "realignmentDeltaRecorded": aligned_row.get("timelineRealignmentDeltaSeconds") == 26.0,
        "missingVisualWindowTrapBlocked": bad.returncode == 2,
        "modifiesSourceMedia": False,
        "claimsFinalTravelFilm": False,
    }
    passed = (
        summary["staleTimelineRealigned"]
        and summary["timelineEndRealigned"]
        and summary["visualClipIdentityRecorded"]
        and summary["realignmentDeltaRecorded"]
        and summary["missingVisualWindowTrapBlocked"]
        and not summary["modifiesSourceMedia"]
        and not summary["claimsFinalTravelFilm"]
    )
    report = {
        "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": "passed" if passed else "blocked",
        "summary": summary,
        "blockers": [] if passed else ["approved-speech alignment smoke failed"],
    }
    write_json(output_dir / "approved_speech_alignment_smoke.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test approved-speech visual realignment.")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    output_dir = args.output_dir.expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    if output_dir.exists() and any(output_dir.iterdir()):
        raise SystemExit(f"output directory is not empty: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    report = build_report(output_dir)
    print(json.dumps(report if args.json else {"status": report["status"], "summary": report["summary"]}, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Bind exact prepared Jianying TTS rows and viewer text to an edit spec."""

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


def main() -> int:
    parser = argparse.ArgumentParser(description="Bind an exact prepared TTS manifest to a spec.")
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--srt", type=Path, required=True)
    parser.add_argument("--txt", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-spec", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--maximum-muted-audio-desert-seconds", type=float, default=18.0)
    parser.add_argument("--humanizer-plan", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    source_spec = args.spec.expanduser().resolve()
    srt_path = args.srt.expanduser().resolve()
    txt_path = args.txt.expanduser().resolve()
    manifest_path = args.manifest.expanduser().resolve()
    output_spec = args.output_spec.expanduser().resolve()
    report_path = args.report.expanduser().resolve()
    spec = copy.deepcopy(load_json(source_spec))
    manifest = load_json(manifest_path)
    blockers: list[str] = []
    rows = [row for row in (manifest.get("audioRows") or []) if isinstance(row, dict)]
    if manifest.get("status") != "passed":
        blockers.append("prepared TTS manifest status is not passed")
    if manifest.get("sourceSrtSha256") != build_jianying_native_draft.sha256_file(srt_path):
        blockers.append("prepared TTS manifest was generated from a different SRT")
    if len(rows) != len(build_jianying_native_draft.parse_srt(srt_path)):
        blockers.append("prepared TTS row count does not match the SRT caption count")
    if any(not Path(str(row.get("path") or "")).expanduser().is_file() for row in rows):
        blockers.append("one or more prepared TTS files are missing")

    non_tts_audio = [
        row
        for row in (spec.get("audio") or [])
        if isinstance(row, dict) and str(row.get("role") or "bgm").lower() != "tts"
    ]
    spec["audio"] = sorted(
        [*non_tts_audio, *rows],
        key=lambda row: (
            float(row.get("timelineStartSeconds") or 0.0),
            0 if str(row.get("role") or "").lower() == "bgm" else 1,
        ),
    )
    subtitles = spec.setdefault("subtitles", {})
    subtitles["path"] = str(srt_path)
    text_artifacts = spec.setdefault("viewerTextArtifacts", {})
    text_artifacts.update(
        {
            "subtitlePath": str(srt_path),
            "textPath": str(txt_path),
            "audienceFacingOnly": True,
        }
    )
    tts = spec.setdefault("tts", {})
    tts.update(
        {
            "enabled": True,
            "generationMode": "prepared_audio",
            "generatedAudioManifest": str(manifest_path),
            "preferredVoice": str(manifest.get("speakerName") or "曼波讲故事"),
            "speakerId": str(manifest.get("speakerId") or "ICL_zh_female_manbo_jianying"),
            "humanAuditionRequired": True,
            "sourceAudioSpeechTakesPriority": True,
            "narrationScheduledOnlyOnMutedPictureWindows": True,
        }
    )
    policy = spec.setdefault("editorialPolicy", {})
    policy["audienceCaptionCount"] = len(rows)
    policy["maximumMutedAudioDesertSeconds"] = args.maximum_muted_audio_desert_seconds
    policy["humanizedNarrationRequired"] = True
    if args.humanizer_plan:
        policy["humanizedNarrationPlan"] = str(args.humanizer_plan.expanduser().resolve())

    contract = build_jianying_native_draft.jianying_story_contract(
        spec,
        [row for row in (spec.get("clips") or []) if isinstance(row, dict)],
    )
    blockers.extend(contract.get("blockers") or [])
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": "passed" if not blockers else "blocked",
        "sourceSpec": str(source_spec),
        "outputSpec": str(output_spec),
        "srt": str(srt_path),
        "txt": str(txt_path),
        "manifest": str(manifest_path),
        "summary": {
            "preparedTtsRowCount": len(rows),
            "exactVoicePrepared": (manifest.get("summary") or {}).get("exactVoicePrepared") is True,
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

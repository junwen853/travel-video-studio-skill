#!/usr/bin/env python3
"""Exercise Jianying native-draft entitlement, TTS, and export proof traps without user media."""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import subprocess
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import audit_jianying_native_draft
import audit_jianying_resource_entitlements
import build_jianying_native_draft
import record_jianying_gui_proof


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run(command: list[str]) -> None:
    result = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "command failed")


class FakeMeta:
    def __init__(self, name: str, is_vip: bool) -> None:
        self.name = name
        self.is_vip = is_vip
        self.resource_id = f"fixture-{name}"


class FakeMember:
    def __init__(self, value: FakeMeta) -> None:
        self.value = value


class FakeEnum:
    members = {"free": FakeMember(FakeMeta("Free Native Effect", False)), "vip": FakeMember(FakeMeta("VIP Native Effect", True))}

    @classmethod
    def from_name(cls, name: str) -> FakeMember:
        return cls.members[name]


def make_voice_cache(user_data: Path) -> None:
    database = user_data / "Cache" / "ressdk_db" / "fixture" / "rp.db"
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database)
    connection.execute("CREATE TABLE http_cache (id INTEGER, url TEXT, response_body TEXT, version TEXT, timestamp TEXT)")
    items = []
    for index, (name, is_vip) in enumerate((("解说小帅", False), ("真人播客女", True)), start=1):
        items.append(
            {
                "common_attr": {
                    "id": str(index),
                    "effect_type": 26,
                    "title": name,
                    "business_info": {
                        "json_str": json.dumps(
                            {"is_vip": is_vip, "paid_type": "subscribe" if is_vip else "free"}
                        )
                    },
                }
            }
        )
    body = json.dumps({"data": {"effect_item_list": items}})
    connection.execute("INSERT INTO http_cache VALUES (?, ?, ?, ?, ?)", (1, "fixture", body, "1", "now"))
    connection.commit()
    connection.close()


def make_project(project_dir: Path) -> None:
    project_dir.mkdir(parents=True, exist_ok=True)
    write_json(
        project_dir / "codex_native_draft_build.json",
        {
            "summary": {
                "nativeTransitionCount": 1,
                "nativeVideoEffectCount": 1,
                "nativeFilterCount": 1,
                "subtitleCount": 2,
                "audioClipCount": 1,
                "mediaMode": "copy",
            },
            "copiedAssets": [],
        },
    )
    write_json(
        project_dir / "draft_info.json",
        {
            "materials": {"videos": [{"id": "fixture-material"}]},
            "tracks": [
                {
                    "type": "video",
                    "name": "main_video",
                    "segments": [
                        {"id": "fixture-segment", "material_id": "fixture-material", "extra_material_refs": []}
                    ],
                }
            ],
        },
    )
    write_json(
        project_dir / "codex_jianying_tts_job.json",
        {
            "status": "pending_jianying_in_app_tts",
            "segments": [{"index": 1, "text": "第一句"}, {"index": 2, "text": "第二句"}],
        },
    )
    text_reading = project_dir / "textReading"
    text_reading.mkdir()
    for index in (1, 2):
        run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency={360 + index * 60}:sample_rate=24000",
                "-t",
                "0.4",
                str(text_reading / f"tts_{index}.wav"),
            ]
        )


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"Output directory is not empty: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)

    free_rows: list[dict[str, Any]] = []
    build_jianying_native_draft.native_asset(
        FakeEnum,
        "free",
        "fixture effect",
        allow_vip_assets=False,
        audit_rows=free_rows,
    )
    vip_trap_blocked = False
    try:
        build_jianying_native_draft.native_asset(
            FakeEnum,
            "vip",
            "fixture effect",
            allow_vip_assets=False,
            audit_rows=[],
        )
    except ValueError:
        vip_trap_blocked = True

    user_data = output_dir / "jianying_user_data"
    make_voice_cache(user_data)
    voices = audit_jianying_resource_entitlements.scan_local_tts_voices(user_data)
    voice_map = {row["name"]: row for row in voices["voices"]}
    free_voice_detected = bool(
        voice_map.get("解说小帅")
        and not voice_map["解说小帅"]["isVip"]
        and voice_map.get("真人播客女")
        and voice_map["真人播客女"]["isVip"]
    )

    tts_policy_dir = output_dir / "tts_policy"
    tts_policy_dir.mkdir(parents=True, exist_ok=True)
    tts_policy_srt = tts_policy_dir / "viewer_subtitles.srt"
    tts_policy_srt.write_text(
        "1\n00:00:00,000 --> 00:00:01,000\n给观众看的字幕\n",
        encoding="utf-8",
    )
    default_tts_job = build_jianying_native_draft.build_tts_job({}, tts_policy_dir, tts_policy_srt)
    explicit_tts_job = build_jianying_native_draft.build_tts_job(
        {"tts": {"enabled": True, "preferredVoice": "解说小帅"}},
        tts_policy_dir,
        tts_policy_srt,
    )
    subtitle_does_not_auto_enable_tts = bool(
        default_tts_job["status"] == "disabled"
        and not default_tts_job["segments"]
        and explicit_tts_job["status"] == "pending_jianying_in_app_tts"
        and len(explicit_tts_job["segments"]) == 1
    )

    project_dir = output_dir / "draft" / "NativeRoundtripSmoke"
    make_project(project_dir)
    before_proof = audit_jianying_native_draft.build_report(project_dir)
    record_jianying_gui_proof.record(
        SimpleNamespace(
            project_dir=str(project_dir),
            app_version="fixture",
            record_tts=True,
            tts_voice="解说小帅",
            playback_position="00:00:00:10",
            record_export=False,
            export_path=None,
        )
    )
    after_tts = audit_jianying_native_draft.build_report(project_dir)

    good_export = output_dir / "good_jianying_export.mp4"
    run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=0x336699:s=640x360:r=30:d=1",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=44100:duration=1",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(good_export),
        ]
    )
    record_jianying_gui_proof.record(
        SimpleNamespace(
            project_dir=str(project_dir),
            app_version="fixture",
            record_tts=False,
            tts_voice=None,
            playback_position=None,
            record_export=True,
            export_path=str(good_export),
        )
    )
    after_export = audit_jianying_native_draft.build_report(project_dir)

    video_only_export = output_dir / "bad_video_only.mp4"
    run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=640x360:r=30:d=1",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(video_only_export),
        ]
    )
    bad_export_trap_blocked = False
    try:
        record_jianying_gui_proof.record(
            SimpleNamespace(
                project_dir=str(project_dir),
                app_version="fixture",
                record_tts=False,
                tts_voice=None,
                playback_position=None,
                record_export=True,
                export_path=str(video_only_export),
            )
        )
    except ValueError:
        bad_export_trap_blocked = True

    summary = {
        "freeNativeAssetAccepted": bool(free_rows and not free_rows[0]["isVip"]),
        "vipNativeAssetTrapBlocked": vip_trap_blocked,
        "freeTtsVoiceDetectedFromLocalCache": free_voice_detected,
        "subtitleDoesNotAutoEnableTts": subtitle_does_not_auto_enable_tts,
        "ttsFilesAloneDoNotClaimPlayback": not before_proof["summary"]["claimsJianyingTts"],
        "ttsGeneratedAndPlaybackVerified": after_tts["summary"]["claimsJianyingTts"],
        "exportReadBackVerified": after_export["summary"]["claimsJianyingExport"],
        "videoOnlyExportTrapBlocked": bad_export_trap_blocked,
        "claimsFinalTravelFilm": False,
    }
    passed = all(value for key, value in summary.items() if key != "claimsFinalTravelFilm") and not summary["claimsFinalTravelFilm"]
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": "passed" if passed else "blocked",
        "summary": summary,
        "outputs": {
            "projectDir": str(project_dir),
            "goodExport": str(good_export),
            "badVideoOnlyExport": str(video_only_export),
        },
        "blockers": [] if passed else ["One or more native Jianying proof traps failed"],
        "warnings": ["Synthetic proof validates contracts only; it does not approve TTS taste or final travel-film quality"],
        "safety": {
            "usesUserMedia": False,
            "launchesJianying": False,
            "writesRealDraftRoot": False,
            "queuesEditorExport": False,
        },
    }
    write_json(output_dir / "jianying_native_roundtrip_smoke.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run no-material Jianying native roundtrip proof traps.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        report = build_report(args)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"status": "blocked", "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    print(json.dumps(report if args.json else {"status": report["status"], "summary": report["summary"]}, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())

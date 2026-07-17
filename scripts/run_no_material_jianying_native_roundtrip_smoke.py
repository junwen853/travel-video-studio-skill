#!/usr/bin/env python3
"""Exercise Jianying native-draft entitlement, TTS, and export proof traps without user media."""

from __future__ import annotations

import argparse
import copy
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
import generate_jianying_sami_tts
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
                "nativeVideoEffectCount": 0,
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

    prepared_tts_dir = output_dir / "prepared_sami_tts"
    prepared_tts_dir.mkdir(parents=True, exist_ok=True)
    prepared_tts_srt = prepared_tts_dir / "viewer_narration.srt"
    prepared_tts_srt.write_text(
        "1\n00:00:00,100 --> 00:00:01,100\n第一句曼波旁白\n\n"
        "2\n00:00:01,300 --> 00:00:02,300\n第二句曼波旁白\n",
        encoding="utf-8",
    )
    prepared_audio_paths: list[Path] = []
    for index in (1, 2):
        path = prepared_tts_dir / f"tts_{index:04d}.ogg"
        run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency={480 + index * 70}:sample_rate=48000",
                "-t",
                "0.72",
                "-c:a",
                "libopus",
                str(path),
            ]
        )
        prepared_audio_paths.append(path)
    prepared_audio_rows = [
        {
            "path": str(path),
            "timelineStartSeconds": start,
            "sourceStartSeconds": 0.0,
            "durationSeconds": 0.70,
            "playbackSpeed": 1.0,
            "changePitch": False,
            "volume": 1.0,
            "track": "mambo_tts",
            "role": "tts",
            "title": f"曼波讲故事 {index:03d}",
            "provider": "Jianying SAMI TTS",
            "sceneType": "viewer_narration_on_muted_picture",
            "voiceName": "曼波讲故事",
            "voiceId": generate_jianying_sami_tts.DEFAULT_SPEAKER_ID,
        }
        for index, (path, start) in enumerate(
            zip(prepared_audio_paths, (0.1, 1.3)),
            start=1,
        )
    ]
    prepared_manifest_path = prepared_tts_dir / "jianying_sami_tts_manifest.json"
    prepared_manifest = {
        "status": "passed",
        "speakerId": generate_jianying_sami_tts.DEFAULT_SPEAKER_ID,
        "speakerName": generate_jianying_sami_tts.DEFAULT_SPEAKER_NAME,
        "sourceSrtSha256": generate_jianying_sami_tts.sha256_file(prepared_tts_srt),
        "audioRows": prepared_audio_rows,
        "segments": [
            {"index": 1, "status": "prepared", "text": "第一句曼波旁白"},
            {"index": 2, "status": "prepared", "text": "第二句曼波旁白"},
        ],
        "summary": {
            "requestedSegmentCount": 2,
            "preparedSegmentCount": 2,
            "exactVoicePrepared": True,
            "fallbackVoiceUsed": False,
        },
    }
    write_json(prepared_manifest_path, prepared_manifest)
    prepared_tts_spec = {
        "clips": [
            {
                "timelineStartSeconds": 0.0,
                "durationSeconds": 3.0,
                "volume": 0.0,
                "sourceAudioClassification": "drone_pure_scenic",
                "sourceSpeechEvidence": False,
            }
        ],
        "audio": prepared_audio_rows,
        "subtitles": {"path": str(prepared_tts_srt)},
        "tts": {
            "enabled": True,
            "generationMode": "prepared_audio",
            "generatedAudioManifest": str(prepared_manifest_path),
            "preferredVoice": generate_jianying_sami_tts.DEFAULT_SPEAKER_NAME,
            "speakerId": generate_jianying_sami_tts.DEFAULT_SPEAKER_ID,
            "narrationScheduledOnlyOnMutedPictureWindows": True,
        },
        "editorialPolicy": {
            "preserveOriginalSourceAudioByDefault": True,
            "droneOriginalAudioMuted": True,
        },
    }
    prepared_tts_contract = build_jianying_native_draft.jianying_story_contract(
        prepared_tts_spec,
        prepared_tts_spec["clips"],
    )
    prepared_audio_reports = [
        {
            "role": "tts",
            "source": str(path),
            "probe": {"passed": True},
        }
        for path in prepared_audio_paths
    ]
    prepared_tts_job = build_jianying_native_draft.build_tts_job(
        prepared_tts_spec,
        prepared_tts_dir,
        prepared_tts_srt,
        prepared_audio_reports,
    )

    stale_manifest_path = prepared_tts_dir / "stale_manifest.json"
    stale_manifest = copy.deepcopy(prepared_manifest)
    stale_manifest["sourceSrtSha256"] = "0" * 64
    write_json(stale_manifest_path, stale_manifest)
    stale_spec = copy.deepcopy(prepared_tts_spec)
    stale_spec["tts"]["generatedAudioManifest"] = str(stale_manifest_path)
    stale_contract = build_jianying_native_draft.jianying_story_contract(
        stale_spec,
        stale_spec["clips"],
    )

    wrong_voice_manifest_path = prepared_tts_dir / "wrong_voice_manifest.json"
    wrong_voice_manifest = copy.deepcopy(prepared_manifest)
    wrong_voice_manifest["speakerId"] = "wrong_voice"
    wrong_voice_manifest["speakerName"] = "错误音色"
    write_json(wrong_voice_manifest_path, wrong_voice_manifest)
    wrong_voice_spec = copy.deepcopy(prepared_tts_spec)
    wrong_voice_spec["tts"]["generatedAudioManifest"] = str(wrong_voice_manifest_path)
    wrong_voice_contract = build_jianying_native_draft.jianying_story_contract(
        wrong_voice_spec,
        wrong_voice_spec["clips"],
    )

    source_audio_policy_dir = output_dir / "source_audio_policy"
    source_audio_policy_dir.mkdir(parents=True, exist_ok=True)
    muted_picture_srt = source_audio_policy_dir / "muted_picture.srt"
    muted_picture_srt.write_text(
        "1\n00:00:01,000 --> 00:00:03,000\n清晨的湖面刚刚醒来\n",
        encoding="utf-8",
    )
    audible_picture_srt = source_audio_policy_dir / "audible_picture.srt"
    audible_picture_srt.write_text(
        "1\n00:00:06,000 --> 00:00:08,000\n这句旁白不该压住真人原声\n",
        encoding="utf-8",
    )
    good_source_audio_spec = {
        "clips": [
            {
                "timelineStartSeconds": 0.0,
                "durationSeconds": 5.0,
                "volume": 0.0,
                "sourceAudioClassification": "drone_pure_scenic",
                "sourceSpeechEvidence": False,
            },
            {
                "timelineStartSeconds": 5.0,
                "durationSeconds": 5.0,
                "volume": 1.0,
                "sourceAudioClassification": "authentic_source_speech",
                "sourceSpeechEvidence": True,
            },
        ],
        "audio": [
            {
                "timelineStartSeconds": 0.0,
                "durationSeconds": 5.0,
                "volume": 0.16,
                "role": "bgm",
                "sceneType": "drone_scenic",
            },
            {
                "timelineStartSeconds": 5.0,
                "durationSeconds": 4.5,
                "volume": 0.05,
                "role": "bgm",
                "sceneType": "people_walking_low_bed",
            },
        ],
        "subtitles": {"path": str(muted_picture_srt)},
        "tts": {
            "enabled": True,
            "narrationScheduledOnlyOnMutedPictureWindows": True,
        },
        "editorialPolicy": {
            "preserveOriginalSourceAudioByDefault": True,
            "faceToCameraOriginalAudioRequired": True,
            "droneOriginalAudioMuted": True,
            "pureScenicAction4OriginalAudioMuted": True,
            "inCarOutwardOriginalAudioMuted": True,
            "highVolumeBgmOverAudibleSourceForbidden": True,
            "peopleAndWalkingLowBedMaximumVolume": 0.06,
            "droneScenicBgmCoverageRequired": True,
            "pureScenicAction4BgmCoverageRequired": True,
            "requiredScenicBgmMinimumCoverageRatio": 0.995,
            "maximumMutedAudioDesertSeconds": 1.0,
        },
    }
    good_source_audio_contract = build_jianying_native_draft.jianying_story_contract(
        good_source_audio_spec,
        good_source_audio_spec["clips"],
    )
    muted_speech_spec = copy.deepcopy(good_source_audio_spec)
    muted_speech_spec["clips"][1]["volume"] = 0.0
    muted_speech_contract = build_jianying_native_draft.jianying_story_contract(
        muted_speech_spec,
        muted_speech_spec["clips"],
    )
    audible_drone_spec = copy.deepcopy(good_source_audio_spec)
    audible_drone_spec["clips"][0]["volume"] = 1.0
    audible_drone_contract = build_jianying_native_draft.jianying_story_contract(
        audible_drone_spec,
        audible_drone_spec["clips"],
    )
    high_bgm_overlap_spec = copy.deepcopy(good_source_audio_spec)
    high_bgm_overlap_spec["audio"][0]["timelineStartSeconds"] = 5.25
    high_bgm_overlap_contract = build_jianying_native_draft.jianying_story_contract(
        high_bgm_overlap_spec,
        high_bgm_overlap_spec["clips"],
    )
    tts_overlap_spec = copy.deepcopy(good_source_audio_spec)
    tts_overlap_spec["subtitles"]["path"] = str(audible_picture_srt)
    tts_overlap_contract = build_jianying_native_draft.jianying_story_contract(
        tts_overlap_spec,
        tts_overlap_spec["clips"],
    )
    missing_drone_bgm_spec = copy.deepcopy(good_source_audio_spec)
    missing_drone_bgm_spec["audio"][0]["durationSeconds"] = 2.0
    missing_drone_bgm_contract = build_jianying_native_draft.jianying_story_contract(
        missing_drone_bgm_spec,
        missing_drone_bgm_spec["clips"],
    )
    missing_action4_bgm_spec = copy.deepcopy(missing_drone_bgm_spec)
    missing_action4_bgm_spec["clips"][0]["sourceAudioClassification"] = "action4_pure_scenic"
    missing_action4_bgm_contract = build_jianying_native_draft.jianying_story_contract(
        missing_action4_bgm_spec,
        missing_action4_bgm_spec["clips"],
    )
    audio_desert_spec = copy.deepcopy(good_source_audio_spec)
    audio_desert_spec["editorialPolicy"]["droneScenicBgmCoverageRequired"] = False
    audio_desert_spec["editorialPolicy"]["pureScenicAction4BgmCoverageRequired"] = False
    audio_desert_spec["audio"][0]["durationSeconds"] = 2.0
    audio_desert_contract = build_jianying_native_draft.jianying_story_contract(
        audio_desert_spec,
        audio_desert_spec["clips"],
    )

    snapped_start, snapped, preserved = build_jianying_native_draft.resolve_timeline_start(
        {},
        index=2,
        requested_start=10.117,
        sequential_cursor=10.0,
        snap_tolerance=0.25,
    )
    explicit_gap_start, explicit_gap_snapped, explicit_gap_preserved = (
        build_jianying_native_draft.resolve_timeline_start(
            {"preserveTimelineGap": True},
            index=2,
            requested_start=10.117,
            sequential_cursor=10.0,
            snap_tolerance=0.25,
        )
    )
    outside_start, outside_snapped, _ = build_jianying_native_draft.resolve_timeline_start(
        {},
        index=2,
        requested_start=10.30,
        sequential_cursor=10.0,
        snap_tolerance=0.25,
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

    prepared_project_dir = output_dir / "draft" / "PreparedSamiTtsSmoke"
    make_project(prepared_project_dir)
    shutil.rmtree(prepared_project_dir / "textReading")
    prepared_build_path = prepared_project_dir / "codex_native_draft_build.json"
    prepared_build = json.loads(prepared_build_path.read_text(encoding="utf-8"))
    prepared_build["summary"]["audioClipCount"] = 2
    prepared_build["audio"] = [
        {
            "role": "tts",
            "source": str(path),
            "track": "mambo_tts",
            "probe": {"passed": True},
        }
        for path in prepared_audio_paths
    ]
    write_json(prepared_build_path, prepared_build)
    prepared_draft_info_path = prepared_project_dir / "draft_info.json"
    prepared_draft_info = json.loads(prepared_draft_info_path.read_text(encoding="utf-8"))
    prepared_draft_info["materials"]["audios"] = [
        {"id": f"prepared-audio-{index}"}
        for index in (1, 2)
    ]
    prepared_draft_info["tracks"].append(
        {
            "type": "audio",
            "name": "mambo_tts",
            "segments": [
                {
                    "id": f"prepared-audio-segment-{index}",
                    "material_id": f"prepared-audio-{index}",
                    "extra_material_refs": [],
                }
                for index in (1, 2)
            ],
        }
    )
    write_json(prepared_draft_info_path, prepared_draft_info)
    write_json(
        prepared_project_dir / "codex_jianying_tts_job.json",
        prepared_tts_job,
    )
    before_prepared_tts_proof = audit_jianying_native_draft.build_report(prepared_project_dir)
    record_jianying_gui_proof.record(
        SimpleNamespace(
            project_dir=str(prepared_project_dir),
            app_version="fixture",
            record_tts=True,
            tts_voice=generate_jianying_sami_tts.DEFAULT_SPEAKER_NAME,
            playback_position="00:00:00:15",
            human_listen_approved=True,
            record_export=False,
            export_path=None,
        )
    )
    after_prepared_tts_proof = audit_jianying_native_draft.build_report(prepared_project_dir)
    prepared_draft_info_path.write_bytes(b"jianying-opaque-roundtrip-fixture")
    write_json(
        prepared_project_dir / "Timelines" / "project.json",
        {"status": "saved_by_jianying_fixture"},
    )
    opaque_backup = prepared_project_dir / ".backup" / "fixture.load.bak"
    opaque_backup.parent.mkdir(parents=True, exist_ok=True)
    opaque_backup.write_bytes(b"opaque-backup-fixture")
    after_opaque_roundtrip = audit_jianying_native_draft.build_report(prepared_project_dir)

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

    reference_project_dir = output_dir / "draft" / "ReferenceMediaProofSmoke"
    make_project(reference_project_dir)
    reference_root = output_dir / "external_reference_root"
    reference_root.mkdir(parents=True, exist_ok=True)
    reference_build_path = reference_project_dir / "codex_native_draft_build.json"
    reference_build = json.loads(reference_build_path.read_text(encoding="utf-8"))
    reference_build["summary"]["mediaMode"] = "reference"
    reference_build["referenceMediaAuthorization"] = {
        "requiredOnThisMac": True,
        "roots": [str(reference_root)],
        "portableAcrossMachines": False,
        "requiresGuiProof": True,
    }
    write_json(reference_build_path, reference_build)
    record_jianying_gui_proof.record(
        SimpleNamespace(
            project_dir=str(reference_project_dir),
            app_version="fixture",
            record_tts=False,
            tts_voice=None,
            playback_position=None,
            record_export=False,
            export_path=None,
            record_reference_media=True,
            reference_media_root=[str(reference_root)],
            reference_media_sample=["00:00:01:00", "00:00:10:00", "00:00:20:00"],
            no_relink_dialog_observed=True,
        )
    )
    reference_report = audit_jianying_native_draft.build_report(reference_project_dir)
    incomplete_reference_proof_trap_blocked = False
    try:
        record_jianying_gui_proof.record(
            SimpleNamespace(
                project_dir=str(reference_project_dir),
                app_version="fixture",
                record_tts=False,
                tts_voice=None,
                playback_position=None,
                record_export=False,
                export_path=None,
                record_reference_media=True,
                reference_media_root=[str(reference_root)],
                reference_media_sample=["00:00:01:00"],
                no_relink_dialog_observed=True,
            )
        )
    except ValueError:
        incomplete_reference_proof_trap_blocked = True

    summary = {
        "freeNativeAssetAccepted": bool(free_rows and not free_rows[0]["isVip"]),
        "vipNativeAssetTrapBlocked": vip_trap_blocked,
        "freeTtsVoiceDetectedFromLocalCache": free_voice_detected,
        "subtitleDoesNotAutoEnableTts": subtitle_does_not_auto_enable_tts,
        "preparedJianyingSamiTtsAccepted": (
            prepared_tts_contract["status"] == "passed"
            and prepared_tts_contract["summary"]["preparedTtsManifestValid"] is True
            and prepared_tts_contract["summary"]["preparedTtsAudioRowCount"] == 2
            and prepared_tts_job["status"] == "prepared_jianying_sami_tts_audio"
            and prepared_tts_job["exactVoicePrepared"] is True
        ),
        "preparedTtsStaleSrtTrapBlocked": bool(stale_contract["blockers"]),
        "preparedTtsWrongVoiceTrapBlocked": bool(wrong_voice_contract["blockers"]),
        "preparedTtsFallbackVoiceForbidden": (
            prepared_manifest["summary"]["fallbackVoiceUsed"] is False
        ),
        "preparedTtsDoesNotClaimPlaybackBeforeProof": (
            before_prepared_tts_proof["summary"]["ttsPreparedByJianyingService"] is True
            and before_prepared_tts_proof["summary"]["claimsJianyingTts"] is False
        ),
        "preparedTtsPlaybackAndListenVerified": (
            after_prepared_tts_proof["summary"]["claimsJianyingTts"] is True
            and after_prepared_tts_proof["summary"]["claimsTtsVoiceQualityApproved"] is True
        ),
        "opaqueJianying11RoundtripAccepted": (
            after_opaque_roundtrip["status"] == "passed_jianying_app_roundtrip"
            and after_opaque_roundtrip["summary"]["appGeneratedSignalCount"] >= 3
            and after_opaque_roundtrip["summary"]["ttsPreparedByJianyingService"] is True
            and after_opaque_roundtrip["summary"]["claimsJianyingTts"] is True
            and after_opaque_roundtrip["ttsOutput"]["embeddedTtsTrackCountSource"]
            == "build_report_after_opaque_gui_playback"
        ),
        "preservedSourceAudioPolicyAccepted": (
            good_source_audio_contract["status"] == "passed"
            and good_source_audio_contract["summary"]["audibleOriginalSourceClipCount"] == 1
            and good_source_audio_contract["summary"]["mutedOriginalSourceClipCount"] == 1
            and good_source_audio_contract["summary"]["highVolumeBgmSourceOverlapCount"] == 0
            and good_source_audio_contract["summary"]["ttsSourceAudioOverlapCount"] == 0
            and good_source_audio_contract["summary"]["requiredScenicBgmViolationCount"] == 0
            and good_source_audio_contract["summary"]["mutedAudioDesertViolationCount"] == 0
        ),
        "mutedSpeechTrapBlocked": bool(muted_speech_contract["blockers"]),
        "audiblePureScenicDroneTrapBlocked": bool(audible_drone_contract["blockers"]),
        "highVolumeBgmOverSourceAudioTrapBlocked": bool(high_bgm_overlap_contract["blockers"]),
        "ttsOverSourceAudioTrapBlocked": bool(tts_overlap_contract["blockers"]),
        "missingDroneScenicBgmTrapBlocked": bool(missing_drone_bgm_contract["blockers"]),
        "missingAction4ScenicBgmTrapBlocked": bool(missing_action4_bgm_contract["blockers"]),
        "mutedAudioDesertTrapBlocked": bool(audio_desert_contract["blockers"]),
        "subframeContainerDriftSnapped": snapped and not preserved and abs(snapped_start - 10.0) < 1e-9,
        "explicitTimelineGapPreserved": (
            explicit_gap_preserved
            and not explicit_gap_snapped
            and abs(explicit_gap_start - 10.117) < 1e-9
        ),
        "outOfToleranceGapNotSnapped": not outside_snapped and abs(outside_start - 10.30) < 1e-9,
        "zeroNativeVideoEffectsAccepted": (
            before_proof["summary"]["nativeVideoEffectCount"] == 0
            and not before_proof["blockers"]
        ),
        "referenceMediaAuthorizationProofAccepted": reference_report["summary"][
            "referenceMediaAuthorizationVerified"
        ],
        "incompleteReferenceMediaProofTrapBlocked": incomplete_reference_proof_trap_blocked,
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
            "preparedTtsProjectDir": str(prepared_project_dir),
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

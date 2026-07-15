#!/usr/bin/env python3
"""Audit a generated Jianying draft before or after a real app roundtrip."""

from __future__ import annotations

import argparse
import json
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any


KNOWN_TIMELINE_FILES = ("draft_info.json", "template-2.tmp", "draft_content.json")


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_json(path: Path) -> Any | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def classify(path: Path) -> dict[str, Any]:
    result: dict[str, Any] = {
        "path": str(path),
        "exists": path.exists(),
        "sizeBytes": path.stat().st_size if path.exists() else 0,
        "classification": "missing",
        "parseableJson": False,
    }
    if not path.exists():
        return result
    data = path.read_bytes()
    try:
        payload = json.loads(data.decode("utf-8"))
    except Exception:  # noqa: BLE001
        result["classification"] = "opaque_or_encrypted"
        result["leadingBytesHex"] = data[:24].hex()
        return result
    result["classification"] = "plaintext_json"
    result["parseableJson"] = True
    result["topLevelKeys"] = sorted(payload.keys()) if isinstance(payload, dict) else []
    return result


def material_reference_audit(content: dict[str, Any]) -> dict[str, Any]:
    materials = content.get("materials") if isinstance(content.get("materials"), dict) else {}
    material_ids = {
        str(row.get("id"))
        for rows in materials.values()
        if isinstance(rows, list)
        for row in rows
        if isinstance(row, dict) and row.get("id")
    }
    missing_primary: list[dict[str, Any]] = []
    missing_extra: list[dict[str, Any]] = []
    ignored_text_extra: list[dict[str, Any]] = []
    track_counts: list[dict[str, Any]] = []
    for track in content.get("tracks") or []:
        if not isinstance(track, dict):
            continue
        segments = [row for row in (track.get("segments") or []) if isinstance(row, dict)]
        track_counts.append({"type": track.get("type"), "name": track.get("name"), "segmentCount": len(segments)})
        for segment in segments:
            primary = segment.get("material_id")
            if primary and str(primary) not in material_ids:
                missing_primary.append(
                    {"track": track.get("name"), "segment": segment.get("id"), "materialId": primary}
                )
            for ref in segment.get("extra_material_refs") or []:
                if not ref or str(ref) in material_ids:
                    continue
                row = {"track": track.get("name"), "segment": segment.get("id"), "materialId": ref}
                if track.get("type") == "text" and primary and str(primary) in material_ids:
                    ignored_text_extra.append(row)
                else:
                    missing_extra.append(row)
    return {
        "materialIdCount": len(material_ids),
        "trackCounts": track_counts,
        "missingPrimaryMaterialReferences": missing_primary,
        "missingExtraMaterialReferences": missing_extra,
        "ignoredPyJianYingTextSpeedReferences": ignored_text_extra,
        "allRequiredMaterialReferencesResolve": not missing_primary and not missing_extra,
    }


def app_roundtrip_signals(project_dir: Path, build_report: dict[str, Any]) -> dict[str, Any]:
    build_path = project_dir / "codex_native_draft_build.json"
    build_mtime = build_path.stat().st_mtime if build_path.exists() else 0.0
    candidates = [
        project_dir / "draft_cover.jpg",
        project_dir / "Timelines" / "project.json",
        project_dir / "performance_opt_info.json",
        project_dir / "common_attachment" / "attachment_pc_timeline.json",
    ]
    backup_candidates = list((project_dir / ".backup").glob("*.load.bak")) if (project_dir / ".backup").exists() else []
    rows = []
    for path in [*candidates, *backup_candidates]:
        rows.append(
            {
                "path": str(path),
                "exists": path.exists(),
                "sizeBytes": path.stat().st_size if path.exists() else 0,
                "writtenAfterBuildReport": bool(path.exists() and path.stat().st_mtime >= build_mtime),
            }
        )
    generated = [row for row in rows if row["exists"] and row["writtenAfterBuildReport"]]
    summary = build_report.get("summary") if isinstance(build_report.get("summary"), dict) else {}
    return {
        "signals": rows,
        "appGeneratedSignalCount": len(generated),
        "appGeneratedFilesPresent": len(generated) >= 3,
        "nativePlanCounts": {
            "transitions": int(summary.get("nativeTransitionCount") or 0),
            "videoEffects": int(summary.get("nativeVideoEffectCount") or 0),
            "filters": int(summary.get("nativeFilterCount") or 0),
            "subtitles": int(summary.get("subtitleCount") or 0),
            "audio": int(summary.get("audioClipCount") or 0),
        },
    }


def source_asset_audit(build_report: dict[str, Any]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for row in build_report.get("copiedAssets") or []:
        if not isinstance(row, dict):
            continue
        path = Path(str(row.get("path") or ""))
        expected_size = int(row.get("sizeBytes") or 0)
        actual_size = path.stat().st_size if path.exists() and path.is_file() else 0
        rows.append(
            {
                "path": str(path),
                "exists": path.is_file(),
                "expectedSizeBytes": expected_size,
                "actualSizeBytes": actual_size,
                "sizeMatches": expected_size == actual_size,
            }
        )
    return {
        "assetCount": len(rows),
        "allAssetsExist": all(row["exists"] for row in rows),
        "allAssetSizesMatch": all(row["sizeMatches"] for row in rows),
        "assets": rows,
    }


def media_probe(path: Path) -> dict[str, Any]:
    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration,size,format_name:stream=codec_type,codec_name,sample_rate,channels,width,height,avg_frame_rate",
        "-of",
        "json",
        str(path),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return {"path": str(path), "validMedia": False, "error": str(exc), "streams": []}
    try:
        payload = json.loads(result.stdout) if result.stdout.strip() else {}
    except json.JSONDecodeError:
        payload = {}
    duration = float((payload.get("format") or {}).get("duration") or 0.0)
    streams = payload.get("streams") if isinstance(payload.get("streams"), list) else []
    return {
        "path": str(path),
        "exists": path.is_file(),
        "returncode": result.returncode,
        "durationSeconds": duration,
        "sizeBytes": path.stat().st_size if path.is_file() else 0,
        "streams": streams,
        "validMedia": result.returncode == 0 and duration > 0 and bool(streams),
        "stderr": result.stderr.strip()[:1000],
    }


def selected_voice_audit(project_dir: Path) -> list[dict[str, Any]]:
    payload = load_json(project_dir / "key_value.json")
    if not isinstance(payload, dict):
        return []
    rows: list[dict[str, Any]] = []
    for value in payload.values():
        if not isinstance(value, dict) or value.get("materialCategory") != "tone":
            continue
        rows.append(
            {
                "name": value.get("materialName"),
                "resourceId": value.get("materialId"),
                "isVip": str(value.get("is_vip") or "0").lower() in {"1", "true"},
                "isPurchased": str(value.get("material_is_purchased") or "0").lower() in {"1", "true"},
            }
        )
    return rows


def tts_output_audit(
    project_dir: Path,
    tts_job: dict[str, Any] | None,
    gui_proof: dict[str, Any] | None,
) -> dict[str, Any]:
    expected = len(tts_job.get("segments") or []) if isinstance(tts_job, dict) else 0
    paths = sorted(path for path in (project_dir / "textReading").glob("*") if path.is_file())
    probes = [media_probe(path) for path in paths]
    valid_audio = [
        row
        for row in probes
        if row["validMedia"] and any(stream.get("codec_type") == "audio" for stream in row["streams"])
    ]
    proof_tts = gui_proof.get("tts") if isinstance(gui_proof, dict) and isinstance(gui_proof.get("tts"), dict) else {}
    generated = expected > 0 and len(valid_audio) >= expected
    return {
        "expectedSegmentCount": expected,
        "generatedAudioCount": len(valid_audio),
        "generatedInApp": generated,
        "timelinePlaybackVerified": bool(proof_tts.get("timelinePlaybackVerified")) and generated,
        "playbackPosition": proof_tts.get("playbackPosition"),
        "humanListenApproved": bool(proof_tts.get("humanListenApproved")) and generated,
        "recordedVoice": proof_tts.get("voice"),
        "selectedVoices": selected_voice_audit(project_dir),
        "audioFiles": probes,
    }


def export_output_audit(gui_proof: dict[str, Any] | None) -> dict[str, Any]:
    proof_export = (
        gui_proof.get("export")
        if isinstance(gui_proof, dict) and isinstance(gui_proof.get("export"), dict)
        else {}
    )
    path_text = str(proof_export.get("exportPath") or "")
    if not path_text:
        return {"exportPath": None, "readBackVerified": False, "probe": None}
    probe = media_probe(Path(path_text).expanduser().resolve())
    stream_types = {str(row.get("codec_type")) for row in probe.get("streams") or []}
    verified = bool(probe.get("validMedia") and {"video", "audio"}.issubset(stream_types))
    return {"exportPath": path_text, "readBackVerified": verified, "probe": probe}


def build_report(project_dir: Path) -> dict[str, Any]:
    build_path = project_dir / "codex_native_draft_build.json"
    build = load_json(build_path)
    blockers: list[str] = []
    warnings: list[str] = []
    if not isinstance(build, dict):
        build = {}
        blockers.append("Missing or unreadable codex_native_draft_build.json")

    classifications = {name: classify(project_dir / name) for name in KNOWN_TIMELINE_FILES}
    draft_info = load_json(project_dir / "draft_info.json")
    plaintext_ready = isinstance(draft_info, dict)
    structural: dict[str, Any] | None = material_reference_audit(draft_info) if plaintext_ready else None
    roundtrip = app_roundtrip_signals(project_dir, build)
    asset_audit = source_asset_audit(build)
    opaque_after_roundtrip = classifications["draft_info.json"]["classification"] == "opaque_or_encrypted"
    app_roundtrip_present = bool(opaque_after_roundtrip and roundtrip["appGeneratedFilesPresent"])

    build_summary = build.get("summary") if isinstance(build.get("summary"), dict) else {}
    required_counts = {
        "nativeTransitionCount": int(build_summary.get("nativeTransitionCount") or 0),
        "nativeVideoEffectCount": int(build_summary.get("nativeVideoEffectCount") or 0),
        "subtitleCount": int(build_summary.get("subtitleCount") or 0),
        "audioClipCount": int(build_summary.get("audioClipCount") or 0),
    }
    if any(value <= 0 for value in required_counts.values()):
        blockers.append(f"Native build report is missing required transition/effect/subtitle/audio counts: {required_counts}")
    if plaintext_ready and structural and not structural["allRequiredMaterialReferencesResolve"]:
        blockers.append("Plaintext draft has unresolved material references")
    if not plaintext_ready and not app_roundtrip_present:
        blockers.append("Draft is opaque but current app-roundtrip signals are insufficient")
    if build_summary.get("mediaMode") == "copy" and not asset_audit["allAssetsExist"]:
        blockers.append("One or more copied draft media assets are missing")
    if build_summary.get("mediaMode") == "reference":
        warnings.append("Referenced media may still need a Jianying file-access grant or relink")

    tts_job = load_json(project_dir / "codex_jianying_tts_job.json")
    gui_proof = load_json(project_dir / "codex_jianying_gui_proof.json")
    tts_output = tts_output_audit(
        project_dir,
        tts_job if isinstance(tts_job, dict) else None,
        gui_proof if isinstance(gui_proof, dict) else None,
    )
    tts_requested = bool(
        isinstance(tts_job, dict)
        and (
            tts_job.get("status") == "pending_jianying_in_app_tts"
            or len(tts_job.get("segments") or []) > 0
        )
    )
    export_output = export_output_audit(gui_proof if isinstance(gui_proof, dict) else None)
    tts_generated = bool(tts_output["generatedInApp"])
    tts_playback = bool(tts_output["timelinePlaybackVerified"])
    tts_auditioned = bool(tts_output["humanListenApproved"])
    if tts_requested and not tts_generated:
        warnings.append("Jianying in-app TTS files have not been generated for every subtitle segment")
    elif tts_requested and not tts_playback:
        warnings.append("Jianying TTS files exist but timeline playback has not been recorded")
    if tts_requested and tts_generated and not tts_auditioned:
        warnings.append("A human listen-and-approve gate is still required for TTS voice quality")

    if blockers:
        status = "blocked_native_draft_roundtrip"
    elif app_roundtrip_present:
        status = "passed_jianying_app_roundtrip"
    else:
        status = "ready_for_jianying_app_roundtrip"
    return {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "projectDir": str(project_dir),
        "buildReportPath": str(build_path),
        "summary": {
            "plaintextDraftReady": plaintext_ready,
            "opaqueAfterJianyingSave": opaque_after_roundtrip,
            "appRoundtripEvidencePresent": app_roundtrip_present,
            "appGeneratedSignalCount": roundtrip["appGeneratedSignalCount"],
            "allCopiedAssetsExist": asset_audit["allAssetsExist"],
            "nativeTransitionCount": required_counts["nativeTransitionCount"],
            "nativeVideoEffectCount": required_counts["nativeVideoEffectCount"],
            "subtitleCount": required_counts["subtitleCount"],
            "audioClipCount": required_counts["audioClipCount"],
            "ttsRequested": tts_requested,
            "ttsGeneratedInApp": tts_generated,
            "ttsTimelinePlaybackVerified": tts_playback,
            "ttsAudioAuditioned": tts_auditioned,
            "claimsJianyingTtsGenerated": tts_generated,
            "claimsJianyingTts": tts_generated and tts_playback,
            "claimsTtsVoiceQualityApproved": tts_auditioned,
            "claimsJianyingExport": export_output["readBackVerified"],
        },
        "timelineFiles": classifications,
        "plaintextStructuralAudit": structural,
        "appRoundtrip": roundtrip,
        "sourceAssets": asset_audit,
        "ttsJob": tts_job,
        "ttsOutput": tts_output,
        "exportOutput": export_output,
        "guiProof": gui_proof,
        "blockers": blockers,
        "warnings": warnings,
        "safety": {
            "modifiesDraft": False,
            "decryptsOpaqueDraft": False,
            "launchesJianying": False,
            "generatesTts": False,
            "queuesExport": False,
            "claimsFinalExport": False,
        },
    }


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Jianying Native Draft Audit",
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
        lines.extend(["", "## Blockers", *[f"- {item}" for item in report["blockers"]]])
    if report["warnings"]:
        lines.extend(["", "## Warnings", *[f"- {item}" for item in report["warnings"]]])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit a Jianying-native draft before or after a real app roundtrip.")
    parser.add_argument("--project-dir", required=True)
    parser.add_argument("--output-dir")
    parser.add_argument("--require-app-roundtrip", action="store_true")
    parser.add_argument("--require-tts-generated", action="store_true")
    parser.add_argument("--require-export", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    project_dir = Path(args.project_dir).expanduser().resolve()
    report = build_report(project_dir)
    if args.require_app_roundtrip and not report["summary"]["appRoundtripEvidencePresent"]:
        report["blockers"].append("A current Jianying app roundtrip is required")
        report["status"] = "blocked_native_draft_roundtrip"
    if args.require_tts_generated and not report["summary"]["claimsJianyingTts"]:
        report["blockers"].append("Generated Jianying TTS with recorded timeline playback is required")
        report["status"] = "blocked_native_draft_roundtrip"
    if args.require_export and not report["summary"]["claimsJianyingExport"]:
        report["blockers"].append("A ffprobe-verified Jianying local export is required")
        report["status"] = "blocked_native_draft_roundtrip"
    if args.output_dir:
        output_dir = Path(args.output_dir).expanduser().resolve()
        write_json(output_dir / "jianying_native_draft_audit.json", report)
        write_markdown(output_dir / "jianying_native_draft_audit.md", report)
    payload = report if args.json else {
        "status": report["status"],
        "summary": report["summary"],
        "blockers": report["blockers"],
        "warnings": report["warnings"],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["blockers"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

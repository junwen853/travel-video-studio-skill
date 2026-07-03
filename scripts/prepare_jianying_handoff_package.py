#!/usr/bin/env python3
"""Prepare a safe Jianying/CapCut handoff package from media, SRT, TXT, and BGM assets."""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any


VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v"}
SRT_SUFFIXES = {".srt"}
TEXT_SUFFIXES = {".txt", ".md"}
AUDIO_SUFFIXES = {".wav", ".mp3", ".m4a", ".aac", ".flac"}
SRT_TIMING_RE = re.compile(r"(?P<start>\d{2}:\d{2}:\d{2}[,.]\d{3})\s*-->\s*(?P<end>\d{2}:\d{2}:\d{2}[,.]\d{3})")
GUI_REQUIRED_PROOF_FIELDS = [
    "appPath",
    "stateAuditJson",
    "importOrigin",
    "importedFromHandoffDir",
    "importedMediaCount",
    "ttsScriptSource",
    "ttsVoicePreset",
    "ttsGeneratedInApp",
    "ttsAudioAuditioned",
    "bgmImported",
    "sourceMediaUntouched",
    "exportFile",
    "exportOrigin",
    "ffprobeVideoAccepted",
    "ffprobeAudioAccepted",
    "subtitleVisibilityChecked",
    "postExportAuditJson",
]


def collect_files(root: Path, suffixes: set[str]) -> list[Path]:
    if not root.exists():
        return []
    return sorted(path for path in root.rglob("*") if path.is_file() and path.suffix.lower() in suffixes)


def copy_files(files: list[Path], target_dir: Path, *, base: Path | None = None) -> list[dict[str, Any]]:
    copied = []
    target_dir.mkdir(parents=True, exist_ok=True)
    for path in files:
        rel = path.relative_to(base) if base and path.is_relative_to(base) else Path(path.name)
        dest = target_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dest)
        copied.append({"source": str(path), "path": str(dest), "relativePath": str(dest.relative_to(target_dir.parents[0]))})
    return copied


def parse_srt_segments(path: Path) -> list[dict[str, Any]]:
    segments: list[dict[str, Any]] = []
    raw_text = path.read_text(encoding="utf-8", errors="ignore")
    for raw in re.split(r"\n\s*\n", raw_text.strip()):
        lines = [line.strip() for line in raw.splitlines() if line.strip()]
        if not lines:
            continue
        timing = next((SRT_TIMING_RE.search(line) for line in lines if "-->" in line), None)
        body = [line for line in lines if "-->" not in line and not line.isdigit()]
        text = " ".join(body).strip()
        if not text:
            continue
        segments.append(
            {
                "source": str(path),
                "sourceType": "srt",
                "start": timing.group("start").replace(",", ".") if timing else None,
                "end": timing.group("end").replace(",", ".") if timing else None,
                "text": text,
            }
        )
    return segments


def parse_text_segments(path: Path) -> list[dict[str, Any]]:
    segments: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1):
        text = line.strip()
        if text:
            segments.append(
                {
                    "source": str(path),
                    "sourceType": "text",
                    "line": line_number,
                    "start": None,
                    "end": None,
                    "text": text,
                }
            )
    return segments


def build_tts_segments(text_sources: list[Path], subtitle_sources: list[Path]) -> list[dict[str, Any]]:
    raw_segments: list[dict[str, Any]] = []
    for path in text_sources:
        raw_segments.extend(parse_text_segments(path))
    if not raw_segments:
        for path in subtitle_sources:
            raw_segments.extend(parse_srt_segments(path))

    segments: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in raw_segments:
        text = str(row.get("text") or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        row = dict(row)
        row["index"] = len(segments) + 1
        segments.append(row)
    return segments


def write_tts_import(output_dir: Path, text_sources: list[Path], subtitle_sources: list[Path]) -> dict[str, Any]:
    tts_dir = output_dir / "tts_import"
    tts_dir.mkdir(parents=True, exist_ok=True)
    segments = build_tts_segments(text_sources, subtitle_sources)

    segments_json = tts_dir / "tts_segments.json"
    script_txt = tts_dir / "tts_script.txt"
    timing_csv = tts_dir / "tts_timing_reference.csv"
    readme_md = tts_dir / "README.md"

    segments_json.write_text(json.dumps({"segments": segments}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    script_txt.write_text("\n".join(str(row["text"]) for row in segments) + ("\n" if segments else ""), encoding="utf-8")
    with timing_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["index", "start", "end", "text", "source", "sourceType"])
        writer.writeheader()
        for row in segments:
            writer.writerow({field: row.get(field) for field in writer.fieldnames})
    readme_md.write_text(
        "# Jianying TTS Import\n\n"
        "Use `tts_script.txt` as the paste source for Jianying/CapCut text-to-speech.\n"
        "`tts_segments.json` and `tts_timing_reference.csv` preserve source evidence for QA.\n"
        "This package does not claim in-app TTS was generated; it only prepares input text.\n",
        encoding="utf-8",
    )
    return {
        "dir": str(tts_dir),
        "segments": len(segments),
        "segmentsJson": str(segments_json),
        "scriptTxt": str(script_txt),
        "timingCsv": str(timing_csv),
        "readme": str(readme_md),
    }


def write_gui_smoke_checklist(
    output_dir: Path,
    *,
    media_count: int,
    subtitle_count: int,
    text_count: int,
    audio_count: int,
    tts_import: dict[str, Any],
) -> dict[str, Any]:
    checklist_path = output_dir / "gui_smoke_checklist.json"
    markdown_path = output_dir / "Jianying_GUI_SMOKE_CHECKLIST.md"
    proof_fields = {
        "appPath": None,
        "stateAuditJson": None,
        "importOrigin": "gui",
        "importedFromHandoffDir": str(output_dir),
        "importedMediaCount": None,
        "ttsScriptSource": tts_import.get("scriptTxt"),
        "ttsVoicePreset": None,
        "ttsGeneratedInApp": None,
        "ttsAudioAuditioned": None,
        "bgmImported": None,
        "sourceMediaUntouched": None,
        "exportFile": None,
        "exportOrigin": "gui",
        "ffprobeVideoAccepted": None,
        "ffprobeAudioAccepted": None,
        "subtitleVisibilityChecked": None,
        "postExportAuditJson": None,
    }
    pending_proof_fields = [
        field
        for field in GUI_REQUIRED_PROOF_FIELDS
        if proof_fields.get(field) in (None, "", [], {})
    ]
    checklist = {
        "contractType": "jianying-capcut-gui-smoke-checklist",
        "status": "pending_gui_smoke",
        "proofStatus": "pending_gui_proof",
        "createdFor": "Jianying/CapCut GUI import, in-app TTS, and export proof",
        "handoffDir": str(output_dir),
        "preparedInputs": {
            "mediaFiles": media_count,
            "subtitleFiles": subtitle_count,
            "textForTtsFiles": text_count,
            "audioFiles": audio_count,
            "ttsImportSegments": int(tts_import.get("segments") or 0),
            "ttsScriptTxt": tts_import.get("scriptTxt"),
            "ttsSegmentsJson": tts_import.get("segmentsJson"),
            "timingCsv": tts_import.get("timingCsv"),
        },
        "requiredSteps": [
            {
                "id": "state_audit",
                "label": "Run no-GUI app state audit",
                "command": "python3 <skill-dir>/scripts/audit_jianying_capcut_state.py --json",
                "requiredEvidence": ["state audit JSON showing installed app before GUI claims"],
            },
            {
                "id": "import_media",
                "label": "Import handoff media",
                "inputDir": str(output_dir / "media"),
                "requiredEvidence": ["media imported from this audited handoff folder"],
            },
            {
                "id": "import_text_or_subtitles",
                "label": "Use SRT or paste TTS text",
                "inputDir": str(output_dir / "subtitles"),
                "ttsScriptTxt": tts_import.get("scriptTxt"),
                "requiredEvidence": ["SRT imported or tts_import/tts_script.txt pasted into in-app TTS"],
            },
            {
                "id": "generate_in_app_tts",
                "label": "Generate in-app TTS only inside Jianying/CapCut",
                "requiredEvidence": ["selected voice name", "generated audio visible in the project", "no local/fake TTS substituted"],
            },
            {
                "id": "import_bgm_if_approved",
                "label": "Import BGM/audio only when approved and licensed",
                "inputDir": str(output_dir / "audio"),
                "requiredEvidence": ["approved local BGM/audio asset path", "license/provenance notes"],
            },
            {
                "id": "export_test_render",
                "label": "Export a short GUI-origin proof render",
                "requiredEvidence": ["exported MP4 path", "exportOrigin=gui", "ffprobe-readable video and audio streams"],
            },
            {
                "id": "post_export_audit",
                "label": "Run TTS/export readiness audit on the GUI export",
                "command": "python3 <skill-dir>/scripts/audit_jianying_tts_export_readiness.py --handoff-dir <handoff-dir> --export-file <mp4> --export-origin gui --json",
                "requiredEvidence": ["guiExportVideoProofAccepted=true", "guiExportAudioProofAccepted=true"],
            },
        ],
        "requiredProofFieldsForGuiClaim": GUI_REQUIRED_PROOF_FIELDS,
        "proofFieldsToFillAfterGui": proof_fields,
        "guiProofPendingFields": pending_proof_fields,
        "forbiddenClaimsUntilPostExportAuditPasses": [
            "Jianying generated TTS",
            "Jianying effects were applied",
            "Jianying export is deliverable",
            "Jianying is better than Resolve for the current package",
        ],
    }
    checklist_path.write_text(json.dumps(checklist, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    markdown_path.write_text(
        "# Jianying/CapCut GUI Smoke Checklist\n\n"
        "This checklist is a proof contract for GUI-only Jianying/CapCut import, in-app TTS, and export testing.\n"
        "Do not claim in-app TTS or Jianying export until the exported file is audited with `--export-origin gui`.\n\n"
        "## Required Steps\n\n"
        + "\n".join(f"- `{row['id']}` {row['label']}" for row in checklist["requiredSteps"])
        + "\n\n## Pending Proof Fields\n\n"
        + "\n".join(f"- `{field}`" for field in pending_proof_fields)
        + "\n\n## Proof Fields To Fill After GUI\n\n```json\n"
        + json.dumps(checklist["proofFieldsToFillAfterGui"], ensure_ascii=False, indent=2)
        + "\n```\n",
        encoding="utf-8",
    )
    return {
        "path": str(checklist_path),
        "markdown": str(markdown_path),
        "status": checklist["status"],
        "proofStatus": checklist["proofStatus"],
        "requiredSteps": len(checklist["requiredSteps"]),
        "requiredProofFields": len(GUI_REQUIRED_PROOF_FIELDS),
        "guiProofPendingFields": pending_proof_fields,
    }


def optional_file(path_value: str | None, field: str, missing: list[dict[str, str]]) -> Path | None:
    if not path_value:
        return None
    path = Path(path_value).expanduser().resolve()
    if path.exists():
        return path
    missing.append({"field": field, "path": str(path)})
    return None


def build_handoff(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    source_dir = Path(args.source_dir).expanduser().resolve() if args.source_dir else None
    package_dir = Path(args.package_dir).expanduser().resolve() if args.package_dir else None

    media_sources: list[Path] = []
    subtitle_sources: list[Path] = []
    text_sources: list[Path] = []
    audio_sources: list[Path] = []
    missing_explicit_files: list[dict[str, str]] = []

    for root in [source_dir, package_dir]:
        if root:
            media_sources.extend(collect_files(root, VIDEO_SUFFIXES))
            subtitle_sources.extend(collect_files(root, SRT_SUFFIXES))
            text_sources.extend(path for path in collect_files(root, TEXT_SUFFIXES) if "narration" in path.name.lower() or "subtitle" in path.name.lower() or "caption" in path.name.lower())
            audio_sources.extend(collect_files(root, AUDIO_SUFFIXES))

    for explicit, bucket in [
        (optional_file(args.subtitle_file, "subtitle_file", missing_explicit_files), subtitle_sources),
        (optional_file(args.text_file, "text_file", missing_explicit_files), text_sources),
        (optional_file(args.bgm_file, "bgm_file", missing_explicit_files), audio_sources),
    ]:
        if explicit and explicit not in bucket:
            bucket.append(explicit)

    media_sources = sorted(dict.fromkeys(media_sources))
    subtitle_sources = sorted(dict.fromkeys(subtitle_sources))
    text_sources = sorted(dict.fromkeys(text_sources))
    audio_sources = sorted(dict.fromkeys(audio_sources))

    copied_media = copy_files(media_sources, output_dir / "media", base=source_dir)
    copied_subtitles = copy_files(subtitle_sources, output_dir / "subtitles")
    copied_text = copy_files(text_sources, output_dir / "text_for_tts")
    copied_audio = copy_files(audio_sources, output_dir / "audio")
    tts_import = write_tts_import(output_dir, text_sources, subtitle_sources)
    gui_smoke_checklist = write_gui_smoke_checklist(
        output_dir,
        media_count=len(copied_media),
        subtitle_count=len(copied_subtitles),
        text_count=len(copied_text),
        audio_count=len(copied_audio),
        tts_import=tts_import,
    )

    manifest = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "handoffType": "jianying-capcut",
        "status": "blocked_missing_explicit_files" if missing_explicit_files else ("ready_with_jianying_handoff" if copied_media else "blocked_no_media"),
        "sourceDir": str(source_dir) if source_dir else None,
        "packageDir": str(package_dir) if package_dir else None,
        "blockers": [f"{item['field']}: {item['path']}" for item in missing_explicit_files] + ([] if copied_media else ["No media files were copied."]),
        "summary": {
            "mediaFiles": len(copied_media),
            "subtitleFiles": len(copied_subtitles),
            "textForTtsFiles": len(copied_text),
            "audioFiles": len(copied_audio),
            "ttsImportSegments": tts_import["segments"],
            "guiSmokeChecklistPrepared": bool(gui_smoke_checklist.get("path")),
            "guiProofPendingFields": gui_smoke_checklist.get("guiProofPendingFields", []),
            "missingExplicitFiles": len(missing_explicit_files),
        },
        "files": {
            "media": copied_media,
            "subtitles": copied_subtitles,
            "textForTts": copied_text,
            "audio": copied_audio,
            "ttsImport": tts_import,
            "guiSmokeChecklist": gui_smoke_checklist,
        },
        "capabilities": {
            "directApiAssumed": False,
            "stateAuditRecommended": True,
            "ttsRecommendedInJianying": bool(copied_text),
            "ttsImportPackagePrepared": bool(tts_import["segments"]),
            "guiSmokeChecklistPrepared": bool(gui_smoke_checklist.get("path")),
            "ttsGeneratedInApp": False,
            "exportVerified": False,
            "computerUseNeededForGuiImportOrTts": True,
            "sourceMediaCopied": True,
            "modifiesSourceFootage": False,
        },
        "importChecklist": [
            "Run audit_jianying_capcut_state.py before GUI import, in-app TTS, or export work.",
            "Open Jianying/CapCut only after the user approves GUI use.",
            "Import media/ as source clips.",
            "Import subtitles/ if using external SRT, or paste text_for_tts/ into Jianying text-to-speech.",
            "Import audio/ only when licensing and BGM selection are approved.",
            "Fill gui_smoke_checklist.json after real GUI import/TTS/export evidence exists.",
            "Export a test render, read it back with ffprobe, and run the normal travel-video QA gates before claiming delivery.",
        ],
    }
    (output_dir / "jianying_handoff_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output_dir / "Jianying_HANDOFF.md").write_text(
        "# Jianying/CapCut Handoff\n\n"
        f"Status: `{manifest['status']}`\n\n"
        "This package is a safe handoff folder. It does not claim direct Jianying API control.\n"
        "Run audit_jianying_capcut_state.py before GUI import, in-app TTS, or export work.\n"
        "Use GUI import or Computer Use only after approval, then read back the exported file before claiming delivery.\n\n"
        "## Summary\n\n"
        "```json\n"
        + json.dumps(manifest["summary"], ensure_ascii=False, indent=2)
        + "\n```\n",
        encoding="utf-8",
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare a Jianying/CapCut handoff package.")
    parser.add_argument("--package-dir")
    parser.add_argument("--source-dir")
    parser.add_argument("--subtitle-file")
    parser.add_argument("--text-file")
    parser.add_argument("--bgm-file")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    manifest = build_handoff(args)
    payload = manifest if args.json else {"status": manifest["status"], "summary": manifest["summary"], "outputDir": str(Path(args.output_dir).expanduser().resolve())}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if manifest["status"].startswith("blocked") else 0


if __name__ == "__main__":
    raise SystemExit(main())

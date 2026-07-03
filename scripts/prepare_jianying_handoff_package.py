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
            "missingExplicitFiles": len(missing_explicit_files),
        },
        "files": {
            "media": copied_media,
            "subtitles": copied_subtitles,
            "textForTts": copied_text,
            "audio": copied_audio,
            "ttsImport": tts_import,
        },
        "capabilities": {
            "directApiAssumed": False,
            "stateAuditRecommended": True,
            "ttsRecommendedInJianying": bool(copied_text),
            "ttsImportPackagePrepared": bool(tts_import["segments"]),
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

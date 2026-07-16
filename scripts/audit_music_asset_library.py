#!/usr/bin/env python3
"""Audit a named local music library before tracks enter an edit timeline."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from audit_bgm_musicality_contract import analyze_audio


BAD_IDENTITY = re.compile(r"(?:^|[^a-z0-9])(sine|tone|hum|buzz|beep|placeholder|silence)(?:[^a-z0-9]|$)", re.I)


def load(path: Path) -> dict[str, Any]:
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


def analyze_track(row: dict[str, Any], settings: SimpleNamespace) -> dict[str, Any]:
    path = Path(str(row.get("path") or "")).expanduser().resolve()
    title = str(row.get("title") or row.get("name") or path.stem).strip()
    blockers: list[str] = []
    warnings: list[str] = []
    if not path.is_file():
        blockers.append("local music file is missing")
        metrics: dict[str, Any] = {"path": str(path), "decodeFailed": True}
    else:
        try:
            metrics = analyze_audio(path, settings)
        except Exception as exc:  # noqa: BLE001
            metrics = {"path": str(path), "decodeFailed": True, "error": str(exc)}
            blockers.append("audio analysis failed")

    if BAD_IDENTITY.search(f"{title} {row.get('artist') or ''} {path.name}"):
        blockers.append("track identity contains a tone, hum, silence, or placeholder term")
    if metrics.get("decodeFailed"):
        blockers.append("music asset did not decode")
    else:
        if as_float(metrics.get("durationSeconds")) < settings.min_duration_seconds:
            blockers.append("music asset is too short for an editorial cue")
        if as_float(metrics.get("analyzedSeconds")) < settings.min_analyzed_seconds:
            blockers.append("too little audio was decoded for musicality analysis")
        if as_float(metrics.get("dynamicRangeDb")) < settings.min_dynamic_range_db:
            blockers.append("decoded audio lacks enough dynamic movement")
        if as_float(metrics.get("silentWindowRatio")) > settings.max_silent_window_ratio:
            blockers.append("decoded audio contains too much near-silence")
        clipped_ratio = as_float(metrics.get("clippedWindowRatio"))
        if clipped_ratio > settings.max_clipped_window_ratio:
            blockers.append("decoded audio contains excessive hard-peak windows")
        active_bands = int(metrics.get("activeBandCount") or 0)
        median_active_bands = as_float(metrics.get("medianWindowActiveBandCount"))
        band_dominance = as_float(metrics.get("singleBandDominance"))
        centroid_range = as_float(metrics.get("centroidRangeHz"))
        narrow_static_tone = (
            active_bands <= 1
            and median_active_bands <= 1.0
            and band_dominance >= 0.94
            and centroid_range < settings.min_centroid_range_hz
        )
        if narrow_static_tone:
            blockers.append("decoded audio matches a narrow static hum or tone")
        elif active_bands < settings.min_active_bands or median_active_bands < settings.min_median_window_active_bands:
            warnings.append("sparse spectral profile; retain only after title/version and listening review")
        if band_dominance > settings.max_single_band_dominance:
            warnings.append("one analysis band is dominant, but dynamic and spectral movement prevent a tone classification")
        if as_float(metrics.get("centroidRangeHz")) < settings.min_centroid_range_hz:
            blockers.append("spectral movement is too small for a useful music cue")

    if row.get("catalogTitleVerified") is not True:
        warnings.append("catalog title has not been verified in the editor UI")
    if row.get("humanAuditionApproved") is not True:
        warnings.append("human audition remains pending")
    return {
        **row,
        "path": str(path),
        "status": "passed_machine_musicality" if not blockers else "blocked_music_asset",
        "metrics": metrics,
        "blockers": blockers,
        "warnings": warnings,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit named local music assets before timeline use.")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--sample-rate", type=int, default=11025)
    parser.add_argument("--sample-seconds", type=float, default=90.0)
    parser.add_argument("--window-seconds", type=float, default=0.5)
    parser.add_argument("--band-window-seconds", type=float, default=1.0)
    parser.add_argument("--silent-window-db", type=float, default=-52.0)
    parser.add_argument("--clip-peak-threshold", type=float, default=0.9995)
    parser.add_argument("--min-band-relative-energy", type=float, default=0.08)
    parser.add_argument("--min-duration-seconds", type=float, default=20.0)
    parser.add_argument("--min-analyzed-seconds", type=float, default=15.0)
    parser.add_argument("--min-dynamic-range-db", type=float, default=2.0)
    parser.add_argument("--max-silent-window-ratio", type=float, default=0.25)
    parser.add_argument("--max-clipped-window-ratio", type=float, default=0.65)
    parser.add_argument("--min-active-bands", type=int, default=2)
    parser.add_argument("--min-median-window-active-bands", type=float, default=1.5)
    parser.add_argument("--max-single-band-dominance", type=float, default=0.93)
    parser.add_argument("--min-centroid-range-hz", type=float, default=60.0)
    parser.add_argument("--json", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    manifest_path = args.manifest.expanduser().resolve()
    manifest = load(manifest_path)
    tracks = [row for row in manifest.get("tracks") or [] if isinstance(row, dict)]
    if not tracks:
        raise SystemExit("Music manifest contains no tracks")
    settings = SimpleNamespace(**vars(args))
    rows = [analyze_track(row, settings) for row in tracks]
    blocked = [row for row in rows if row["blockers"] and row.get("selectedForFilm") is not False]
    rejected_blocked = [row for row in rows if row["blockers"] and row.get("selectedForFilm") is False]
    human_pending = [row for row in rows if row.get("humanAuditionApproved") is not True]
    report = {
        "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "schemaVersion": 1,
        "status": (
            "blocked_music_asset_library"
            if blocked
            else "passed_machine_musicality_human_audition_pending"
            if human_pending
            else "passed_music_asset_library"
        ),
        "manifestPath": str(manifest_path),
        "summary": {
            "trackCount": len(rows),
            "machinePassedCount": sum(1 for row in rows if not row["blockers"]),
            "blockedCount": len(blocked),
            "rejectedAssetBlockedCount": len(rejected_blocked),
            "humanAuditionApprovedCount": len(rows) - len(human_pending),
            "humanAuditionPendingCount": len(human_pending),
        },
        "tracks": rows,
        "policy": {
            "realNamedMusicRequired": True,
            "toneHumBeepPlaceholderForbidden": True,
            "multiBandEnergyRequired": True,
            "dynamicMovementRequired": True,
            "humanAuditionClaimRequiresExplicitEvidence": True,
        },
    }
    output_dir = args.output_dir.expanduser().resolve()
    write_json(output_dir / "music_asset_library_audit.json", report)
    if args.json:
        print(json.dumps({"status": report["status"], "summary": report["summary"], "outputDir": str(output_dir)}, ensure_ascii=False))
    return 2 if blocked else 0


if __name__ == "__main__":
    raise SystemExit(main())

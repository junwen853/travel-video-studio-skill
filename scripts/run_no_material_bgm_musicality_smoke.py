#!/usr/bin/env python3
"""Run a no-material BGM musicality smoke with real audio probes."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import audit_bgm_musicality_contract


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def require_tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"{name} is required for no-material BGM musicality smoke.")
    return path


def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=False, capture_output=True, text=True)


def generate_audio(ffmpeg: str, output: Path, *, kind: str, duration: float, overwrite: bool) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        if not overwrite:
            return
        output.unlink()
    if kind == "good":
        source = (
            "aevalsrc="
            "(0.014+0.007*sin(2*PI*0.21*t))*sin(2*PI*80*t)"
            "+(0.016+0.008*sin(2*PI*0.17*t))*sin(2*PI*160*t)"
            "+(0.016+0.009*sin(2*PI*0.13*t))*sin(2*PI*320*t)"
            "+(0.014+0.007*sin(2*PI*0.11*t))*sin(2*PI*640*t)"
            "+(0.012+0.006*sin(2*PI*0.09*t))*sin(2*PI*1280*t)"
            "+(0.010+0.005*sin(2*PI*0.07*t))*sin(2*PI*2560*t)"
            "+(0.008+0.004*sin(2*PI*0.05*t))*sin(2*PI*4200*t)"
            f":s=48000:d={duration:.3f}"
        )
    else:
        source = f"sine=frequency=220:sample_rate=48000:duration={duration:.3f}"
    proc = run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y" if overwrite else "-n",
            "-f",
            "lavfi",
            "-i",
            source,
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(output),
        ]
    )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout).strip())


def write_package(package_dir: Path, *, audio_path: Path, kind: str, duration: float) -> None:
    bgm_dir = package_dir / "bgm"
    bgm_dir.mkdir(parents=True, exist_ok=True)
    relative_audio = str(audio_path.relative_to(package_dir))
    track = {
        "name": "Warm Travel Bed" if kind == "good" else "procedural_sine_hum_placeholder",
        "artist": "Local Licensed Fixture" if kind == "good" else "Generated Tone",
        "genre": "warm acoustic travel" if kind == "good" else "tone",
        "mood": "open, calm, scenic, melodic" if kind == "good" else "hum placeholder",
        "path": relative_audio,
        "license": "local-original-audio://fixture/warm-travel-bed" if kind == "good" else "placeholder",
    }
    manifest = {
        "status": "ready_with_materialized_bgm_manifest",
        "output": relative_audio,
        "tracks": [track],
    }
    write_json(bgm_dir / "bgm_manifest.json", manifest)
    selection = {
        "status": "ready_with_materialized_bgm_selection_package",
        "selectedMaterializedBeds": [
            {
                "name": track["name"],
                "artist": track["artist"],
                "genre": track["genre"],
                "role": "opening_body_transition_ending",
                "localPath": relative_audio,
                "licenseUrl": track["license"],
                "provider": "local_fixture",
                "musicIdentityType": "named_local_music" if kind == "good" else "procedural_tone",
                "auditionResult": "approved" if kind == "good" else "rejected",
                "auditionNotes": "melodic movement, section fit, usable travel bed" if kind == "good" else "single-frequency hum",
                "isProceduralGenerated": False if kind == "good" else True,
                "isPlaceholderTone": False if kind == "good" else True,
                "contentIdRiskChecked": True if kind == "good" else False,
            }
        ],
    }
    write_json(package_dir / "bgm_selection_package" / "bgm_selection_package.json", selection)
    phrase_rows = [
        {"section": "opening", "startSeconds": 0.0, "endSeconds": 4.0, "phraseCue": "soft downbeat"},
        {"section": "body", "startSeconds": 4.0, "endSeconds": 8.0, "phraseCue": "melody turn"},
        {"section": "transition", "startSeconds": 8.0, "endSeconds": 10.0, "phraseCue": "light accent"},
        {"section": "ending", "startSeconds": 10.0, "endSeconds": duration, "phraseCue": "tail resolve"},
    ]
    phrase = {
        "status": "ready_with_bgm_phrase_blueprint",
        "summary": {
            "phraseRowCount": len(phrase_rows),
            "sectionRowCount": len({row["section"] for row in phrase_rows}),
            "candidateTransitionCount": 1,
            "transitionsWithPhraseCue": 1 if kind == "good" else 0,
        },
        "phraseRows": phrase_rows,
    }
    write_json(package_dir / "bgm_phrase_blueprint" / "bgm_phrase_blueprint_report.json", phrase)
    blueprint = {
        "timeline": {"durationSeconds": duration, "fps": 59.94},
        "assets": {"bgmManifest": "bgm/bgm_manifest.json", "bgm": [relative_audio]},
        "audioPlan": {"bgmCues": [{"manifest": "bgm/bgm_manifest.json", "startSeconds": 0.0, "endSeconds": duration}]},
    }
    write_json(package_dir / "resolve_timeline_blueprint.json", blueprint)


def audit_package(package_dir: Path, args: argparse.Namespace) -> dict[str, Any]:
    audit_args = SimpleNamespace(
        blueprint=None,
        bgm_manifest=None,
        bgm_output=None,
        sample_rate=args.sample_rate,
        sample_seconds=args.sample_seconds,
        window_seconds=0.5,
        band_window_seconds=1.0,
        silent_window_db=-52.0,
        clip_peak_threshold=0.985,
        min_band_relative_energy=0.08,
        min_duration_seconds=args.min_duration_seconds,
        min_analyzed_seconds=args.min_analyzed_seconds,
        min_dynamic_range_db=args.min_dynamic_range_db,
        max_silent_window_ratio=0.2,
        max_clipped_window_ratio=0.05,
        min_active_bands=args.min_active_bands,
        min_median_window_active_bands=args.min_median_window_active_bands,
        max_single_band_dominance=args.max_single_band_dominance,
        min_centroid_range_hz=args.min_centroid_range_hz,
        min_manifest_tracks=1,
        min_named_tracks=1,
        min_license_tracks=1,
        min_descriptive_tracks=1,
        min_phrase_rows=3,
        min_section_rows=3,
        json=True,
    )
    report = audit_bgm_musicality_contract.build_report(package_dir, audit_args)
    audit_bgm_musicality_contract.write_json(package_dir / "bgm_musicality_contract_audit.json", report)
    audit_bgm_musicality_contract.write_markdown(package_dir / "bgm_musicality_contract_audit.md", report)
    return report


def build_fixture_package(output_dir: Path, *, kind: str, args: argparse.Namespace) -> Path:
    package_dir = output_dir / f"{kind}_bgm_package"
    audio_path = package_dir / "bgm" / f"{kind}_bgm_fixture.m4a"
    generate_audio(require_tool("ffmpeg"), audio_path, kind=kind, duration=args.duration_seconds, overwrite=args.overwrite)
    write_package(package_dir, audio_path=audio_path, kind=kind, duration=args.duration_seconds)
    return package_dir


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# No-Material BGM Musicality Smoke",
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
        lines.extend(["", "## Blockers"])
        lines.extend(f"- {item}" for item in report["blockers"])
    if report["warnings"]:
        lines.extend(["", "## Warnings"])
        lines.extend(f"- {item}" for item in report["warnings"])
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    blockers: list[str] = []
    warnings: list[str] = []
    try:
        require_tool("ffmpeg")
        require_tool("ffprobe")
    except RuntimeError as exc:
        blockers.append(str(exc))

    good_report: dict[str, Any] = {}
    bad_report: dict[str, Any] = {}
    if not blockers:
        try:
            good_package = build_fixture_package(output_dir, kind="good", args=args)
            bad_package = build_fixture_package(output_dir, kind="bad", args=args)
            good_report = audit_package(good_package, args)
            bad_report = audit_package(bad_package, args)
        except Exception as exc:  # noqa: BLE001
            blockers.append(f"BGM musicality fixture generation or audit failed: {exc}")

    good_summary = good_report.get("summary") or {}
    good_audio = good_summary.get("audio") or {}
    bad_summary = bad_report.get("summary") or {}
    bad_audio = bad_summary.get("audio") or {}
    bad_blocker_text = " ".join(str(item).lower() for item in bad_report.get("blockers", []))
    good_passed = good_report.get("status") == "passed"
    bad_trap_blocked = str(bad_report.get("status")).startswith("blocked") and len(bad_report.get("blockers", [])) >= args.min_bad_trap_blockers
    bad_hum_rejected = bool(
        set(bad_summary.get("badIdentityTerms") or []).intersection({"sine", "tone", "hum", "procedural", "placeholder"})
        and ("hum" in bad_blocker_text or "tone" in bad_blocker_text or "frequency band" in bad_blocker_text or "single-band" in bad_blocker_text)
    )

    if not good_passed:
        blockers.extend(f"good_bgm_fixture: {item}" for item in good_report.get("blockers", ["not audited"]))
    if not bad_trap_blocked:
        blockers.append("bad_bgm_musicality_trap: hum/tone fixture did not block strongly enough")
    if not bad_hum_rejected:
        blockers.append("bad_bgm_musicality_trap: hum/tone fixture was not rejected as hum/tone audio")

    status = "blocked" if blockers else "passed_with_warnings" if warnings else "passed"
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "summary": {
            "goodBgmMusicalityPassed": good_passed,
            "badBgmMusicalityTrapBlocked": bad_trap_blocked,
            "badBgmMusicalityTrapBlockerCount": len(bad_report.get("blockers", [])),
            "badBgmMusicalityRejectedAsHumTone": bad_hum_rejected,
            "goodBgmDynamicRangeDb": good_audio.get("dynamicRangeDb"),
            "goodBgmActiveBandCount": good_audio.get("activeBandCount"),
            "goodBgmMedianWindowActiveBandCount": good_audio.get("medianWindowActiveBandCount"),
            "goodBgmSingleBandDominance": good_audio.get("singleBandDominance"),
            "goodBgmCentroidRangeHz": good_audio.get("centroidRangeHz"),
            "badBgmBadIdentityTerms": bad_summary.get("badIdentityTerms", []),
            "badBgmDynamicRangeDb": bad_audio.get("dynamicRangeDb"),
            "badBgmActiveBandCount": bad_audio.get("activeBandCount"),
            "badBgmSingleBandDominance": bad_audio.get("singleBandDominance"),
            "requiresRealBgmForFinalMusicality": True,
            "humanListenStillRequiredForFinalBgm": True,
            "claimsFinalBgmMusicality": False,
            "blockers": len(blockers),
            "warnings": len(warnings),
        },
        "blockers": blockers,
        "warnings": warnings,
        "goodFixtureAudit": {
            "status": good_report.get("status"),
            "summary": good_summary,
            "warnings": good_report.get("warnings", []),
            "blockers": good_report.get("blockers", []),
        },
        "badTrapAudit": {
            "status": bad_report.get("status"),
            "summary": bad_summary,
            "warnings": bad_report.get("warnings", []),
            "blockers": bad_report.get("blockers", []),
        },
        "outputs": {
            "outputDir": str(output_dir),
            "reportJson": str(output_dir / "no_material_bgm_musicality_smoke_report.json"),
            "reportMd": str(output_dir / "no_material_bgm_musicality_smoke_report.md"),
            "goodPackageDir": str(output_dir / "good_bgm_package"),
            "badPackageDir": str(output_dir / "bad_bgm_package"),
        },
        "safety": {
            "writesResolve": False,
            "queuesRender": False,
            "startsRender": False,
            "launchesJianyingOrCapCut": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
            "usesUserFootage": False,
            "claimsFinalBgmMusicality": False,
        },
    }
    write_json(output_dir / "no_material_bgm_musicality_smoke_report.json", report)
    write_markdown(output_dir / "no_material_bgm_musicality_smoke_report.md", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a no-material BGM musicality smoke.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--duration-seconds", type=float, default=12.0)
    parser.add_argument("--sample-rate", type=int, default=11025)
    parser.add_argument("--sample-seconds", type=float, default=12.0)
    parser.add_argument("--min-duration-seconds", type=float, default=10.0)
    parser.add_argument("--min-analyzed-seconds", type=float, default=8.0)
    parser.add_argument("--min-dynamic-range-db", type=float, default=3.0)
    parser.add_argument("--min-active-bands", type=int, default=4)
    parser.add_argument("--min-median-window-active-bands", type=float, default=3.0)
    parser.add_argument("--max-single-band-dominance", type=float, default=0.7)
    parser.add_argument("--min-centroid-range-hz", type=float, default=120.0)
    parser.add_argument("--min-bad-trap-blockers", type=int, default=4)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"], "warnings": report["warnings"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())

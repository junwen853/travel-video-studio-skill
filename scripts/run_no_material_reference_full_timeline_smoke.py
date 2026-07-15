#!/usr/bin/env python3
"""Prove full-reference evidence and fast-motion suppression without user footage."""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_module(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to import {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_fixture(path: Path) -> dict[str, Any]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required")
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=0x1f5a8a:s=640x360:r=30:d=3",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=640x360:r=30:d=3,noise=alls=100:allf=t+u",
        "-f",
        "lavfi",
        "-i",
        "color=c=0xd5a021:s=640x360:r=30:d=3",
        "-f",
        "lavfi",
        "-i",
        "testsrc=s=640x360:r=30:d=3",
        "-f",
        "lavfi",
        "-i",
        "aevalsrc=0.10*sin(2*PI*220*t)+0.07*sin(2*PI*330*t)+0.04*sin(2*PI*550*t):s=48000:d=12",
        "-filter_complex",
        "[0:v][1:v][2:v][3:v]concat=n=4:v=1:a=0,format=yuv420p[v]",
        "-map",
        "[v]",
        "-map",
        "4:a",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        str(path),
    ]
    result = subprocess.run(command, check=False, capture_output=True, text=True)
    if result.returncode != 0 or not path.exists():
        raise RuntimeError(result.stderr.strip()[-1600:] or "fixture generation failed")
    return {"path": str(path), "command": command, "sizeBytes": path.stat().st_size}


def run_analyzer(skill_dir: Path, fixture: Path, output_dir: Path) -> dict[str, Any]:
    command = [
        sys.executable,
        str(skill_dir / "scripts" / "analyze_reference_video.py"),
        "--reference",
        str(fixture),
        "--output-dir",
        str(output_dir),
        "--scene-threshold",
        "0.12",
        "--frames",
        "12",
        "--timeline-strip-seconds",
        "1",
        "--json",
    ]
    result = subprocess.run(command, check=False, capture_output=True, text=True)
    report_path = output_dir / "reference_analysis.json"
    if result.returncode != 0 or not report_path.exists():
        raise RuntimeError((result.stderr or result.stdout).strip()[-1800:] or "reference analyzer failed")
    return json.loads(report_path.read_text(encoding="utf-8"))


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    skill_dir = Path(args.skill_dir).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    fixture = make_fixture(output_dir / "synthetic_fast_motion_reference.mp4")
    analysis_dir = output_dir / "analysis"
    analysis = run_analyzer(skill_dir, Path(fixture["path"]), analysis_dir)
    pacing = analysis.get("pacingProfile") if isinstance(analysis.get("pacingProfile"), dict) else {}
    full = analysis.get("fullTimelineReview") if isinstance(analysis.get("fullTimelineReview"), dict) else {}
    timeline = full.get("timelineStrip") if isinstance(full.get("timelineStrip"), dict) else {}
    boundaries = full.get("boundaryEvidence") if isinstance(full.get("boundaryEvidence"), dict) else {}
    audio = full.get("wholeFilmAudioEvidence") if isinstance(full.get("wholeFilmAudioEvidence"), dict) else {}
    targets = analysis.get("styleTargets") if isinstance(analysis.get("styleTargets"), dict) else {}
    shot_range = targets.get("averageShotLengthTargetSeconds") or []

    gate = load_module(skill_dir / "scripts" / "prepare_reference_review_repair_plan.py", "reference_review_gate")
    evidence = gate.reference_row_evidence(
        {"analysisPath": str(analysis_dir / "reference_analysis.json"), "referencePath": fixture["path"]},
        output_dir,
    )
    good_evidence_issues = gate.evidence_issues(evidence)

    shallow_dir = output_dir / "shallow_trap"
    shallow_dir.mkdir(parents=True, exist_ok=True)
    shallow = dict(analysis)
    shallow.pop("fullTimelineReview", None)
    write_json(shallow_dir / "reference_analysis.json", shallow)
    (shallow_dir / "reference_analysis.md").write_text("# Shallow trap\n", encoding="utf-8")
    shallow_evidence = gate.reference_row_evidence(
        {"analysisPath": str(shallow_dir / "reference_analysis.json"), "referencePath": fixture["path"]},
        output_dir,
    )
    shallow_issues = gate.evidence_issues(shallow_evidence)

    decoded = int(pacing.get("sceneScoreFrameCount") or 0)
    expected = int(pacing.get("expectedFrameCount") or 0)
    raw_threshold_frames = int(pacing.get("rawThresholdFrameCount") or 0)
    candidates = int(pacing.get("boundaryCandidateCount") or 0)
    duration = float(analysis.get("durationSeconds") or 0.0)
    max_nms_candidates = math.ceil(duration / float(pacing.get("minimumCandidateSeparationSeconds") or 1.0)) + 1
    summary = {
        "fullDecodeCoveragePassed": bool(pacing.get("fullDecodeCoveragePassed")),
        "decodedSceneScoreFrameCount": decoded,
        "expectedFrameCount": expected,
        "fullDecodeFrameCoverage": pacing.get("fullDecodeFrameCoverage"),
        "rawThresholdFrameCount": raw_threshold_frames,
        "boundaryCandidateCount": candidates,
        "fastMotionPerFrameOvercountPrevented": candidates <= max_nms_candidates and candidates < decoded,
        "candidateSuppressionApplied": int(pacing.get("suppressedCandidateFrameCount") or 0) > 0,
        "timelineStripCoveragePassed": float(timeline.get("timelineCoverage") or 0.0) >= 0.95,
        "timelineStripFrameCount": int(timeline.get("frameCount") or 0),
        "timelineStripSheetCount": int(timeline.get("sheetCount") or 0),
        "timelineStripSheetsExist": bool(timeline.get("allSheetsExist")),
        "boundaryEvidenceComplete": boundaries.get("status") in {"extracted", "no_candidates"}
        and (candidates == 0 or int(boundaries.get("frameCount") or 0) >= candidates * 4),
        "allBoundaryCandidatesIncluded": full.get("allBoundaryCandidatesIncluded") is True,
        "boundarySheetCount": int(boundaries.get("sheetCount") or 0),
        "wholeFilmWaveformExists": bool(audio.get("waveform") and Path(str(audio["waveform"])).exists()),
        "wholeFilmSpectrogramExists": bool(audio.get("spectrogram") and Path(str(audio["spectrogram"])).exists()),
        "orderedShotTargetRange": len(shot_range) == 2 and float(shot_range[0]) <= float(shot_range[1]),
        "fullTimelineEvidenceGatePassed": not good_evidence_issues and bool(evidence.get("fullTimelineEvidenceReady")),
        "shallowReferenceTrapBlocked": any("full" in issue or "timeline" in issue for issue in shallow_issues),
        "humanReviewStillRequired": full.get("humanReviewRequired") is True,
        "automatedEvidenceDoesNotApproveLearning": full.get("automatedEvidenceDoesNotApproveLearning") is True,
        "requiresRealReferenceWatchdownForStyleLearning": True,
        "claimsReferenceStyleLearnedFromSyntheticFixture": False,
    }
    blockers = [key for key, value in summary.items() if key not in {
        "decodedSceneScoreFrameCount",
        "expectedFrameCount",
        "fullDecodeFrameCoverage",
        "rawThresholdFrameCount",
        "boundaryCandidateCount",
        "timelineStripFrameCount",
        "timelineStripSheetCount",
        "boundarySheetCount",
        "claimsReferenceStyleLearnedFromSyntheticFixture",
    } and value is not True]
    if summary["claimsReferenceStyleLearnedFromSyntheticFixture"] is not False:
        blockers.append("claimsReferenceStyleLearnedFromSyntheticFixture")
    report = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": "passed" if not blockers else "blocked",
        "summary": {**summary, "blockers": len(blockers)},
        "blockers": blockers,
        "fixture": fixture,
        "analysisPath": str(analysis_dir / "reference_analysis.json"),
        "goodEvidenceIssues": good_evidence_issues,
        "shallowTrapIssues": shallow_issues,
        "safety": {
            "usesUserFootage": False,
            "writesResolve": False,
            "launchesJianying": False,
            "queuesRender": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "claimsFinalFilmQuality": False,
        },
    }
    write_json(output_dir / "no_material_reference_full_timeline_smoke_report.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run full-reference timeline and motion-overcount smoke.")
    parser.add_argument("--skill-dir", default=str(Path(__file__).resolve().parent.parent))
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report(args)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Prepare conservative authentic speech and ambience candidates for a Jianying spec."""

from __future__ import annotations

import argparse
import difflib
import json
import re
import shutil
import subprocess
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any


HARD_BLOCK = re.compile(
    r"微信|手机号|电话号码|电话|密码|身份证|付款码|收款码|房间号|住址|车牌|"
    r"傻逼|他妈|妈的|操|滚|尿|厕所|马桶|拉屎",
    re.IGNORECASE,
)
NAVIGATION = re.compile(r"左侧|右侧|前方|\d+米|车道|行驶|出口|收费站|导航")
STORY = re.compile(
    r"新疆|乌鲁木齐|伊宁|赛里木湖|霍尔果斯|国门|特克斯|喀拉峻|阔克苏|那拉提|"
    r"巴音布鲁克|九曲|独库|达坂|湖|草原|峡谷|雪山|公路|马|船|云|光|"
    r"抓饭|手抓饭|好吃|出发|到了|来到|终于|看见|好看|漂亮|风景|日出|黄昏|公里|累"
)
REACTION = re.compile(r"哇|呀|好美|太美|真漂亮|终于|看见没|挺好看|特别(?:特别)?好看|太好了|我天哪")
SCENIC = re.compile(r"云|光|湖|草原|峡谷|雪山|公路|风景|日出|黄昏|好看|漂亮")
CAMERA_OPERATIONS = re.compile(
    r"无人机|怎么拍|这样拍|拍到|拍车|跟车|色彩|鲜艳|0[.]7倍|手机这么|"
    r"不让飞|要飞|飞这个|一起飞|能跟住|把这个打开"
)
NEGATIVE_BANTER = re.compile(r"不好看|有啥好看|没什么好拍|我错了|不搞笑吗")
INCOMPLETE_END = re.compile(r"(?:一个|然后|就是|这个|那个|因为|所以|旁边)$")
CONTINUATION = re.compile(r"^(?:它|也|还|而且|但是|所以|然后|你知道吗|特别|挺|太)")
FORCED_SCENES = {
    "DJI_20260710205241_0085_D.MP4",
    "DJI_20260710210014_0086_D.MP4",
    "DJI_20260710211121_0087_D.MP4",
}


def load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def normalize(text: str) -> str:
    return re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", text).lower()


def source_path(row: dict[str, Any]) -> str:
    return str(row.get("path") or row.get("source") or row.get("sourcePath") or "")


def as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def load_clip_payloads(directory: Path | None) -> list[dict[str, Any]]:
    if not directory or not directory.exists():
        return []
    payloads = []
    for path in sorted(directory.glob("*.json")):
        try:
            payload = load(path)
        except Exception:
            continue
        if isinstance(payload, dict) and payload.get("sourcePath"):
            payloads.append(payload)
    return payloads


def merge_segments(payload: dict[str, Any]) -> list[dict[str, Any]]:
    source_name = str(payload.get("sourceName") or Path(str(payload.get("sourcePath") or "")).name)
    rows = []
    for segment in payload.get("segments") or []:
        text = str(segment.get("rawText") or "").strip()
        start = as_float(segment.get("startSeconds"))
        end = as_float(segment.get("endSeconds"))
        if not text or end <= start:
            continue
        rows.append(
            {
                "startSeconds": start,
                "endSeconds": end,
                "rawText": text,
                "avgLogprob": as_float(segment.get("avgLogprob"), -10.0),
                "noSpeechProbability": as_float(segment.get("noSpeechProbability"), 1.0),
                "_wordProbabilities": [
                    as_float(word.get("probability"))
                    for word in segment.get("words") or []
                    if isinstance(word, dict) and word.get("probability") is not None
                ],
            }
        )
    ordered = sorted(rows, key=lambda item: item["startSeconds"])
    candidates = [dict(row) for row in ordered]
    for index, row in enumerate(ordered):
        if not (STORY.search(row["rawText"]) or REACTION.search(row["rawText"]) or SCENIC.search(row["rawText"])):
            continue
        compound = dict(row)
        for following in ordered[index + 1 : index + 3]:
            gap = following["startSeconds"] - compound["endSeconds"]
            span = following["endSeconds"] - compound["startSeconds"]
            following_has_value = bool(
                STORY.search(following["rawText"])
                or REACTION.search(following["rawText"])
                or SCENIC.search(following["rawText"])
                or CONTINUATION.search(normalize(following["rawText"]))
            )
            if gap > 0.80 or span > 8.5 or not following_has_value:
                break
            previous_duration = compound["endSeconds"] - compound["startSeconds"]
            following_duration = following["endSeconds"] - following["startSeconds"]
            total = max(0.001, previous_duration + following_duration)
            compound["endSeconds"] = following["endSeconds"]
            compound["rawText"] = compound["rawText"].rstrip("，。,.!?！？") + "，" + following["rawText"]
            compound["avgLogprob"] = (
                compound["avgLogprob"] * previous_duration + following["avgLogprob"] * following_duration
            ) / total
            compound["noSpeechProbability"] = max(
                compound["noSpeechProbability"], following["noSpeechProbability"]
            )
            compound["_wordProbabilities"] = (
                compound.get("_wordProbabilities", []) + following.get("_wordProbabilities", [])
            )
            candidates.append(dict(compound))

    deduplicated: dict[tuple[float, float, str], dict[str, Any]] = {}
    for row in candidates:
        deduplicated[(row["startSeconds"], row["endSeconds"], row["rawText"])] = row
    prepared = sorted(deduplicated.values(), key=lambda item: (item["startSeconds"], item["endSeconds"]))
    for row in prepared:
        probabilities = row.pop("_wordProbabilities", [])
        row["wordCount"] = len(probabilities)
        row["meanWordProbability"] = round(
            sum(probabilities) / len(probabilities), 4
        ) if probabilities else 0.0
        row["lowConfidenceWordRatio"] = round(
            sum(probability < 0.45 for probability in probabilities) / len(probabilities), 4
        ) if probabilities else 1.0
        row["sourcePath"] = str(payload.get("sourcePath") or "")
        row["sourceName"] = source_name
        row["date"] = str(payload.get("date") or "")
        row["forcedScene"] = source_name in FORCED_SCENES
    return prepared


def best_small_match(
    utterance: dict[str, Any],
    small_by_source: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    matches = []
    for row in small_by_source.get(utterance["sourcePath"], []):
        overlap = max(
            0.0,
            min(utterance["endSeconds"], row["endSeconds"])
            - max(utterance["startSeconds"], row["startSeconds"]),
        )
        if overlap <= 0:
            continue
        left = normalize(utterance["rawText"])
        right = normalize(row["rawText"])
        ratio = difflib.SequenceMatcher(a=left, b=right).ratio() if left and right else 0.0
        matches.append((ratio, overlap, row))
    if not matches:
        return {"found": False, "text": "", "similarity": 0.0, "overlapSeconds": 0.0}
    ratio, overlap, row = max(matches, key=lambda item: (item[0], item[1]))
    return {
        "found": True,
        "text": row["rawText"],
        "similarity": round(ratio, 4),
        "overlapSeconds": round(overlap, 3),
    }


def timeline_matches(utterance: dict[str, Any], clips_by_source: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    matches = []
    for index, clip in clips_by_source.get(utterance["sourcePath"], []):
        clip_start = as_float(clip.get("sourceStartSeconds"))
        clip_end = clip_start + as_float(clip.get("durationSeconds"))
        overlap_start = max(clip_start, utterance["startSeconds"])
        overlap_end = min(clip_end, utterance["endSeconds"])
        if overlap_end - overlap_start < 0.45:
            continue
        timeline_start = as_float(clip.get("timelineStartSeconds")) + overlap_start - clip_start
        matches.append(
            {
                "clipIndex": index,
                "sourceStartSeconds": round(overlap_start, 3),
                "sourceEndSeconds": round(overlap_end, 3),
                "durationSeconds": round(overlap_end - overlap_start, 3),
                "timelineStartSeconds": round(timeline_start, 3),
                "timelineEndSeconds": round(timeline_start + overlap_end - overlap_start, 3),
                "phase": clip.get("phase"),
                "role": clip.get("role"),
            }
        )
    return matches


def classify_utterance(utterance: dict[str, Any], small_match: dict[str, Any], timeline: list[dict[str, Any]]) -> dict[str, Any]:
    text = str(utterance["rawText"]).strip()
    normalized = normalize(text)
    hard_block = bool(HARD_BLOCK.search(text))
    navigation = bool(NAVIGATION.search(text))
    story = bool(STORY.search(text))
    reaction = bool(REACTION.search(text))
    scenic = bool(SCENIC.search(text))
    camera_operations = bool(CAMERA_OPERATIONS.search(text)) and not (reaction and scenic)
    negative_banter = bool(NEGATIVE_BANTER.search(text))
    incomplete = bool(INCOMPLETE_END.search(normalized))
    mean_word_probability = as_float(utterance.get("meanWordProbability"))
    low_confidence_word_ratio = as_float(utterance.get("lowConfidenceWordRatio"), 1.0)
    word_reliability = (
        mean_word_probability >= 0.70
        and low_confidence_word_ratio <= 0.35
        and (
            as_float(small_match.get("similarity")) >= 0.45
            or (mean_word_probability >= 0.74 and low_confidence_word_ratio <= 0.30)
        )
    )
    confidence = (
        utterance["avgLogprob"] >= -0.80
        and utterance["noSpeechProbability"] <= 0.45
        and word_reliability
    )
    duration = utterance["endSeconds"] - utterance["startSeconds"]
    usable_length = 3 <= len(normalized) <= 48 and 0.7 <= duration <= 10.0
    score = 0
    reasons = []
    if confidence:
        score += 3
        reasons.append("turbo_acoustic_confidence")
    if word_reliability:
        score += 1
        reasons.append("word_level_reliability")
    if story:
        score += 2
        reasons.append("travel_or_scene_semantics")
    if reaction:
        score += 1
        reasons.append("authentic_reaction")
    if usable_length:
        score += 1
        reasons.append("usable_spoken_length")
    if utterance.get("forcedScene"):
        score += 1
        reasons.append("forced_meal_story_review")
    if small_match.get("similarity", 0.0) >= 0.28:
        score += 1
        reasons.append("small_turbo_cross_model_agreement")
    if timeline:
        score += 1
        reasons.append("already_present_in_selected_visual_window")
    if navigation:
        score -= 4
        reasons.append("navigation_or_instruction_risk")
    if camera_operations:
        score -= 7
        reasons.append("camera_operation_or_filming_chatter")
    if negative_banter:
        score -= 7
        reasons.append("negative_or_self_critical_banter")
    if incomplete:
        score -= 5
        reasons.append("unfinished_spoken_fragment")
    if hard_block:
        score -= 20
        reasons.append("privacy_or_explicit_language_block")
    if not usable_length:
        score -= 4
        reasons.append("unusable_length")
    if not confidence:
        score -= 3
        reasons.append("weak_acoustic_confidence")

    if hard_block:
        decision = "blocked_privacy_or_explicit"
    elif navigation:
        decision = "reject_navigation_or_instruction"
    elif camera_operations:
        decision = "reject_camera_operation_or_filming_chatter"
    elif negative_banter:
        decision = "reject_negative_or_self_critical_banter"
    elif incomplete:
        decision = "reject_unfinished_spoken_fragment"
    elif not (story or reaction):
        decision = "reject_no_viewer_story_value"
    elif not confidence:
        decision = "reject_low_transcript_or_acoustic_confidence"
    elif score >= 8 and timeline:
        decision = "priority_authentic_speech_review"
    elif score >= 7:
        decision = "possible_story_anchor_insert_review"
    else:
        decision = "reject_from_publish_path"
    return {
        **utterance,
        "durationSeconds": round(duration, 3),
        "smallModelMatch": small_match,
        "timelineMatches": timeline,
        "score": score,
        "decision": decision,
        "reasons": reasons,
        "captionPublishApproved": False,
        "sourceAudioApproved": False,
        "approvalPolicy": "Editor semantic review and actual listening are required before inclusion.",
    }


def select_speech(rows: list[dict[str, Any]], maximum_per_day: int) -> list[dict[str, Any]]:
    by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row["decision"] != "priority_authentic_speech_review":
            continue
        by_day[str(row.get("date") or "unknown")].append(row)
    selected = []
    seen_text = set()
    occupied_by_source: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for date in sorted(by_day):
        ranked = sorted(
            by_day[date],
            key=lambda row: (
                row["decision"] == "priority_authentic_speech_review",
                row["score"],
                row["durationSeconds"],
            ),
            reverse=True,
        )
        count = 0
        for row in ranked:
            text_key = normalize(row["rawText"])
            if not text_key or text_key in seen_text:
                continue
            source = row["sourcePath"]
            start = as_float(row.get("startSeconds"))
            end = as_float(row.get("endSeconds"))
            if any(start < prior_end + 1.5 and end > prior_start - 1.5 for prior_start, prior_end in occupied_by_source[source]):
                continue
            seen_text.add(text_key)
            occupied_by_source[source].append((start, end))
            selected.append(row)
            count += 1
            if count >= maximum_per_day:
                break
    return selected


def speech_overlap(clip_start: float, clip_end: float, speech_rows: list[dict[str, Any]]) -> bool:
    return any(
        clip_start < as_float(row.get("endSeconds"))
        and clip_end > as_float(row.get("startSeconds"))
        for row in speech_rows
    )


def build_ambience_candidates(
    clips: list[dict[str, Any]],
    sync_sound: dict[str, Any],
    maximum_per_day: int,
    minimum_spacing_seconds: float,
    minimum_noise_floor_db: float,
    maximum_noise_floor_db: float,
) -> list[dict[str, Any]]:
    sync_by_path = {
        str(row.get("sourcePath") or ""): row
        for row in sync_sound.get("clipRows") or []
        if isinstance(row, dict) and row.get("sourcePath")
    }
    by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    last_timeline_by_day: dict[str, float] = {}
    for index, clip in enumerate(clips, start=1):
        path = source_path(clip)
        sync = sync_by_path.get(path)
        if not sync:
            continue
        source_start = as_float(clip.get("sourceStartSeconds"))
        source_end = source_start + as_float(clip.get("durationSeconds"))
        if speech_overlap(source_start, source_end, sync.get("speechSegments") or []):
            continue
        noise_floor = as_float(sync.get("noiseFloorDb"), -99.0)
        if noise_floor < minimum_noise_floor_db or noise_floor > maximum_noise_floor_db:
            continue
        phase = str(clip.get("phase") or "")
        if not re.match(r"20\d\d-\d\d-\d\d", phase):
            continue
        timeline_start = as_float(clip.get("timelineStartSeconds"))
        if timeline_start - last_timeline_by_day.get(phase, -999.0) < minimum_spacing_seconds:
            continue
        last_timeline_by_day[phase] = timeline_start
        by_day[phase].append(
            {
                "clipIndex": index,
                "sourcePath": path,
                "sourceName": Path(path).name,
                "date": phase,
                "sourceStartSeconds": round(source_start, 3),
                "durationSeconds": round(source_end - source_start, 3),
                "timelineStartSeconds": round(timeline_start, 3),
                "recommendedVolume": 0.18,
                "noiseFloorDb": noise_floor,
                "decision": "possible_clean_ambience_review",
                "sourceAudioApproved": False,
                "reason": "No VAD speech overlaps this selected visual window; retain only after listening for wind, music leakage, and private off-camera speech.",
            }
        )
    return [row for date in sorted(by_day) for row in by_day[date][:maximum_per_day]]


def extract_candidate(
    ffmpeg: str,
    row: dict[str, Any],
    target: Path,
    *,
    start_field: str = "startSeconds",
    lead_padding: float = 0.25,
    tail_padding: float = 0.25,
) -> bool:
    requested_start = max(0.0, as_float(row.get(start_field)))
    applied_lead = min(requested_start, max(0.0, lead_padding))
    start = requested_start - applied_lead
    duration = min(10.5, as_float(row.get("durationSeconds")) + applied_lead + max(0.0, tail_padding))
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{start:.3f}",
        "-i",
        str(row["sourcePath"]),
        "-t",
        f"{duration:.3f}",
        "-vn",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-y",
        str(target),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    passed = result.returncode == 0 and target.exists() and target.stat().st_size > 0
    if passed:
        row["candidateSnippetSourceStartSeconds"] = round(start, 3)
        row["candidateSnippetLeadSeconds"] = round(applied_lead, 3)
        row["candidateSnippetDurationSeconds"] = round(duration, 3)
    return passed


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prepare authentic source-audio candidates for Jianying.")
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--turbo-dir", type=Path, required=True)
    parser.add_argument("--small-dir", type=Path)
    parser.add_argument("--sync-sound-plan", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--max-speech-per-day", type=int, default=2)
    parser.add_argument("--max-ambience-per-day", type=int, default=5)
    parser.add_argument("--ambience-spacing-seconds", type=float, default=120.0)
    parser.add_argument("--ambience-minimum-noise-floor-db", type=float, default=-80.0)
    parser.add_argument("--ambience-maximum-noise-floor-db", type=float, default=-18.0)
    parser.add_argument("--extract-candidates", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    spec_path = args.spec.expanduser().resolve()
    spec = load(spec_path)
    clips = [row for row in spec.get("clips") or [] if isinstance(row, dict)]
    clips_by_source: dict[str, list[tuple[int, dict[str, Any]]]] = defaultdict(list)
    for index, clip in enumerate(clips, start=1):
        clips_by_source[source_path(clip)].append((index, clip))

    small_by_source: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for payload in load_clip_payloads(args.small_dir.expanduser().resolve() if args.small_dir else None):
        for segment in payload.get("segments") or []:
            text = str(segment.get("rawText") or "").strip()
            if not text:
                continue
            small_by_source[str(payload.get("sourcePath") or "")].append(
                {
                    "startSeconds": as_float(segment.get("startSeconds")),
                    "endSeconds": as_float(segment.get("endSeconds")),
                    "rawText": text,
                }
            )

    audited = []
    for payload in load_clip_payloads(args.turbo_dir.expanduser().resolve()):
        for utterance in merge_segments(payload):
            small_match = best_small_match(utterance, small_by_source)
            timeline = timeline_matches(utterance, clips_by_source)
            audited.append(classify_utterance(utterance, small_match, timeline))
    audited.sort(key=lambda row: (row.get("date") or "", row["sourceName"], row["startSeconds"]))
    selected_speech = select_speech(audited, max(1, args.max_speech_per_day))

    sync_sound = load(args.sync_sound_plan.expanduser().resolve()) if args.sync_sound_plan else {}
    ambience = build_ambience_candidates(
        clips,
        sync_sound,
        max(0, args.max_ambience_per_day),
        max(0.0, args.ambience_spacing_seconds),
        min(args.ambience_minimum_noise_floor_db, args.ambience_maximum_noise_floor_db),
        max(args.ambience_minimum_noise_floor_db, args.ambience_maximum_noise_floor_db),
    )

    output_dir = args.output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    if args.extract_candidates:
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise SystemExit("ffmpeg is required for --extract-candidates")
        snippets = output_dir / "speech-candidate-snippets"
        snippets.mkdir(parents=True, exist_ok=True)
        for index, row in enumerate(selected_speech, start=1):
            target = snippets / f"{index:02d}-{row['date']}-{Path(row['sourcePath']).stem}.m4a"
            row["candidateSnippet"] = str(target) if extract_candidate(ffmpeg, row, target) else None
        ambience_snippets = output_dir / "ambience-candidate-snippets"
        ambience_snippets.mkdir(parents=True, exist_ok=True)
        for index, row in enumerate(ambience, start=1):
            target = ambience_snippets / f"{index:02d}-{row['date']}-{Path(row['sourcePath']).stem}.m4a"
            row["candidateSnippet"] = str(target) if extract_candidate(
                ffmpeg,
                row,
                target,
                start_field="sourceStartSeconds",
                lead_padding=0.0,
                tail_padding=0.0,
            ) else None

    counts = defaultdict(int)
    for row in audited:
        counts[row["decision"]] += 1
    report = {
        "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "schemaVersion": 1,
        "status": "authentic_audio_candidates_ready_semantic_and_listening_review_required",
        "specPath": str(spec_path),
        "summary": {
            "turboUtteranceCount": len(audited),
            "selectedSpeechCandidateCount": len(selected_speech),
            "ambienceCandidateCount": len(ambience),
            "decisionCounts": dict(sorted(counts.items())),
            "captionPublishApprovedCount": 0,
            "sourceAudioApprovedCount": 0,
        },
        "policy": {
            "generatedVoiceoverAllowed": False,
            "rawTranscriptPublishAllowed": False,
            "privacyAndExplicitLanguageBlocked": True,
            "navigationDefault": "mute",
            "selectedSpeechRequiresSemanticReview": True,
            "selectedSpeechRequiresActualListening": True,
            "ambienceRequiresWindAndPrivacyListening": True,
            "ambienceMinimumTimelineSpacingSeconds": max(0.0, args.ambience_spacing_seconds),
            "ambienceNoiseFloorDbRange": [
                min(args.ambience_minimum_noise_floor_db, args.ambience_maximum_noise_floor_db),
                max(args.ambience_minimum_noise_floor_db, args.ambience_maximum_noise_floor_db),
            ],
        },
        "selectedSpeechCandidates": selected_speech,
        "ambienceCandidates": ambience,
        "auditedUtterances": audited,
    }
    write_json(output_dir / "authentic_source_audio_candidates.json", report)
    if args.json:
        print(json.dumps({"status": report["status"], "summary": report["summary"], "outputDir": str(output_dir)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

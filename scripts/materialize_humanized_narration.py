#!/usr/bin/env python3
"""Materialize reviewed humanized narration edits into SRT and plain TXT."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


TIMING_RE = re.compile(
    r"(?P<start>\d{2}:\d{2}:\d{2}[,.]\d{3})\s*-->\s*"
    r"(?P<end>\d{2}:\d{2}:\d{2}[,.]\d{3})"
)
INTERNAL_TEXT_RE = re.compile(
    r"本次(?:剪辑|处理)|已经(?:剪好|完成)|导出(?:完成|失败)|回归检查|"
    r"素材扫描|时间线构建|字幕生成|BGM\s*配置|AI\s*生成|交付状态",
    re.IGNORECASE,
)


def seconds(value: str) -> float:
    hours, minutes, rest = value.replace(",", ".").split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(rest)


def timestamp(value: float) -> str:
    milliseconds = max(0, round(value * 1000))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def parse_srt(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for block in re.split(r"\n\s*\n", path.read_text(encoding="utf-8-sig").strip()):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if len(lines) < 3:
            continue
        match = TIMING_RE.search(lines[1])
        if not match:
            continue
        rows.append(
            {
                "sourceIndex": int(lines[0]),
                "startSeconds": seconds(match.group("start")),
                "endSeconds": seconds(match.group("end")),
                "text": " ".join(lines[2:]).strip(),
            }
        )
    return rows


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply reviewed Humanizer narration edits.")
    parser.add_argument("--source-srt", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output-srt", type=Path, required=True)
    parser.add_argument("--output-txt", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    source_srt = args.source_srt.expanduser().resolve()
    plan_path = args.plan.expanduser().resolve()
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    rows = parse_srt(source_srt)
    replacements = {
        int(index): str(text).strip()
        for index, text in (plan.get("replacements") or {}).items()
    }
    source_indexes = {int(row["sourceIndex"]) for row in rows}
    blockers: list[str] = []
    missing_replacements = sorted(set(replacements) - source_indexes)
    if missing_replacements:
        blockers.append(f"replacement indexes do not exist: {missing_replacements}")
    for row in rows:
        if row["sourceIndex"] in replacements:
            row["text"] = replacements[row["sourceIndex"]]
        row["origin"] = "source_rewritten" if row["sourceIndex"] in replacements else "source_retained"
    for index, addition in enumerate(plan.get("additions") or [], start=1):
        if not isinstance(addition, dict):
            blockers.append(f"addition {index} is not an object")
            continue
        row = {
            "sourceIndex": None,
            "startSeconds": float(addition.get("startSeconds") or 0.0),
            "endSeconds": float(addition.get("endSeconds") or 0.0),
            "text": str(addition.get("text") or "").strip(),
            "origin": "humanized_addition",
        }
        if row["endSeconds"] <= row["startSeconds"] or not row["text"]:
            blockers.append(f"addition {index} has invalid timing or empty text")
        rows.append(row)

    rows.sort(key=lambda row: (row["startSeconds"], row["endSeconds"]))
    for index, row in enumerate(rows, start=1):
        if INTERNAL_TEXT_RE.search(row["text"]):
            blockers.append(f"caption {index} contains editor-facing workflow text")
        if len(row["text"]) > int(plan.get("maximumCharactersPerCaption") or 38):
            blockers.append(f"caption {index} exceeds the configured character limit")
        if index > 1 and row["startSeconds"] < rows[index - 2]["endSeconds"] - 0.02:
            blockers.append(f"caption {index} overlaps caption {index - 1}")

    report = {
        "status": "passed" if not blockers else "blocked",
        "sourceSrt": str(source_srt),
        "plan": str(plan_path),
        "outputSrt": str(args.output_srt.expanduser().resolve()),
        "outputTxt": str(args.output_txt.expanduser().resolve()),
        "summary": {
            "sourceCaptionCount": len(source_indexes),
            "rewrittenCaptionCount": sum(row["origin"] == "source_rewritten" for row in rows),
            "addedCaptionCount": sum(row["origin"] == "humanized_addition" for row in rows),
            "finalCaptionCount": len(rows),
        },
        "blockers": blockers,
    }
    if not blockers:
        srt_blocks = [
            f"{index}\n{timestamp(row['startSeconds'])} --> {timestamp(row['endSeconds'])}\n{row['text']}"
            for index, row in enumerate(rows, start=1)
        ]
        write_text(args.output_srt.expanduser().resolve(), "\n\n".join(srt_blocks) + "\n")
        write_text(
            args.output_txt.expanduser().resolve(),
            "\n".join(row["text"] for row in rows) + "\n",
        )
    write_text(
        args.report.expanduser().resolve(),
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
    )
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not blockers else 2


if __name__ == "__main__":
    raise SystemExit(main())

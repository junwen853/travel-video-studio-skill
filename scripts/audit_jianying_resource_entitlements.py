#!/usr/bin/env python3
"""Audit Jianying native assets and local TTS voices for paid-export blockers."""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator


DEFAULT_USER_DATA = Path.home() / "Movies" / "JianyingPro" / "User Data"
DEFAULT_FREE_VOICE_FALLBACKS = ["沉稳男声", "女生", "解说小帅", "男生", "台湾小哥", "广告男声"]


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def walk(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


def as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes"}


def scan_local_tts_voices(user_data: Path) -> dict[str, Any]:
    variants: dict[str, list[dict[str, Any]]] = {}
    databases = sorted((user_data / "Cache" / "ressdk_db").glob("*/rp.db"))
    errors: list[dict[str, str]] = []
    for database in databases:
        try:
            connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
            columns = [row[1] for row in connection.execute("PRAGMA table_info(http_cache)")]
            if "response_body" not in columns:
                connection.close()
                continue
            for (body,) in connection.execute("SELECT response_body FROM http_cache"):
                if not isinstance(body, str) or "effect_item_list" not in body:
                    continue
                try:
                    payload = json.loads(body)
                except json.JSONDecodeError:
                    continue
                for row in walk(payload):
                    common = row.get("common_attr")
                    if not isinstance(common, dict) or int(common.get("effect_type") or 0) != 26:
                        continue
                    title = str(common.get("title") or "").strip()
                    if not title:
                        continue
                    business_info = common.get("business_info") if isinstance(common.get("business_info"), dict) else {}
                    try:
                        business = json.loads(str(business_info.get("json_str") or "{}"))
                    except json.JSONDecodeError:
                        business = {}
                    try:
                        extra = json.loads(str(common.get("extra") or "{}"))
                    except json.JSONDecodeError:
                        extra = {}
                    is_vip = as_bool(business.get("is_vip", extra.get("is_vip", False)))
                    variants.setdefault(title, []).append(
                        {
                            "resourceId": str(common.get("id") or ""),
                            "isVip": is_vip,
                            "paidType": str(business.get("paid_type") or "unknown"),
                            "database": str(database),
                        }
                    )
            connection.close()
        except (OSError, sqlite3.Error) as exc:
            errors.append({"database": str(database), "error": str(exc)})

    voices: list[dict[str, Any]] = []
    for title, rows in sorted(variants.items()):
        free_rows = [row for row in rows if not row["isVip"]]
        selected = free_rows[0] if free_rows else rows[0]
        voices.append(
            {
                "name": title,
                "isVip": not bool(free_rows),
                "resourceId": selected["resourceId"],
                "paidType": selected["paidType"],
                "variantCount": len(rows),
            }
        )
    return {
        "databaseCount": len(databases),
        "databases": [str(path) for path in databases],
        "voiceCount": len(voices),
        "freeVoiceCount": sum(1 for row in voices if not row["isVip"]),
        "vipVoiceCount": sum(1 for row in voices if row["isVip"]),
        "voices": voices,
        "errors": errors,
    }


def resolve_native_assets(spec: dict[str, Any]) -> dict[str, Any]:
    try:
        import pyJianYingDraft as draft  # type: ignore
    except ImportError as exc:
        return {"available": False, "assets": [], "errors": [str(exc)]}

    requested: list[tuple[str, Any, str]] = []
    animation_types = {
        "intro": draft.IntroType,
        "outro": draft.OutroType,
        "group": draft.GroupAnimationType,
    }
    for clip in spec.get("clips") or []:
        if not isinstance(clip, dict):
            continue
        transition = clip.get("transitionAfter")
        if isinstance(transition, dict) and transition.get("name"):
            requested.append(("transition", draft.TransitionType, str(transition["name"])))
        for effect in clip.get("effects") or []:
            if isinstance(effect, dict) and effect.get("name"):
                requested.append(("video_effect", draft.VideoSceneEffectType, str(effect["name"])))
        for filter_row in clip.get("filters") or []:
            if isinstance(filter_row, dict) and filter_row.get("name"):
                requested.append(("filter", draft.FilterType, str(filter_row["name"])))
        for animation in clip.get("animations") or []:
            if not isinstance(animation, dict) or not animation.get("name"):
                continue
            kind = str(animation.get("kind") or "intro").lower()
            if kind in animation_types:
                requested.append((f"{kind}_animation", animation_types[kind], str(animation["name"])))
    for effect in spec.get("timelineEffects") or []:
        if isinstance(effect, dict) and effect.get("name"):
            requested.append(("timeline_effect", draft.VideoSceneEffectType, str(effect["name"])))

    assets: list[dict[str, Any]] = []
    errors: list[str] = []
    for kind, enum_type, name in requested:
        try:
            member = enum_type.from_name(name)
            meta = member.value
            assets.append(
                {
                    "type": kind,
                    "requestedName": name,
                    "resolvedName": str(getattr(meta, "name", None) or getattr(meta, "title", None) or name),
                    "isVip": bool(getattr(meta, "is_vip", False)),
                    "resourceId": str(getattr(meta, "resource_id", "") or ""),
                }
            )
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{kind} {name}: {exc}")
    return {
        "available": True,
        "assetCount": len(assets),
        "vipAssetCount": sum(1 for row in assets if row["isVip"]),
        "assets": assets,
        "errors": errors,
    }


def audit(spec_path: Path, user_data: Path, require_free_delivery: bool) -> dict[str, Any]:
    spec = load_json(spec_path)
    if not isinstance(spec, dict):
        raise ValueError("Edit specification must be a JSON object")
    native = resolve_native_assets(spec)
    tts = scan_local_tts_voices(user_data)
    voice_map = {row["name"]: row for row in tts["voices"]}
    tts_spec = spec.get("tts") if isinstance(spec.get("tts"), dict) else {}
    fallbacks = [str(item) for item in (tts_spec.get("freeVoiceFallbacks") or DEFAULT_FREE_VOICE_FALLBACKS)]
    preferred = str(tts_spec.get("preferredVoice") or "").strip() or None
    recommended = next((name for name in fallbacks if name in voice_map and not voice_map[name]["isVip"]), None)
    if recommended is None:
        recommended = next((row["name"] for row in tts["voices"] if not row["isVip"]), None)

    blockers = list(native.get("errors") or [])
    warnings: list[str] = []
    if require_free_delivery and int(native.get("vipAssetCount") or 0) > 0:
        blockers.append("Native edit specification contains VIP assets")
    preferred_row = voice_map.get(preferred) if preferred else None
    if preferred and preferred_row is None:
        warnings.append(f"Preferred TTS voice '{preferred}' is not present in the current local resource cache")
    if require_free_delivery and preferred_row and preferred_row["isVip"]:
        blockers.append(f"Preferred TTS voice '{preferred}' is VIP")
    if bool(tts_spec.get("enabled")) and not recommended and not bool(tts_spec.get("allowVipVoice", False)):
        blockers.append("No locally cached free Jianying TTS voice matches the delivery policy")
    if not tts["databases"]:
        warnings.append("No Jianying resource cache database was found; in-app voice entitlement must be checked visually")

    return {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": "passed_free_delivery_entitlements" if not blockers else "blocked_paid_export_risk",
        "specPath": str(spec_path),
        "userData": str(user_data),
        "summary": {
            "nativeAssetCount": int(native.get("assetCount") or 0),
            "nativeVipAssetCount": int(native.get("vipAssetCount") or 0),
            "cachedTtsVoiceCount": int(tts.get("voiceCount") or 0),
            "cachedFreeTtsVoiceCount": int(tts.get("freeVoiceCount") or 0),
            "preferredVoice": preferred,
            "preferredVoiceIsVip": preferred_row["isVip"] if preferred_row else None,
            "recommendedFreeVoice": recommended,
            "freeDeliveryRequired": require_free_delivery,
        },
        "nativeAssets": native,
        "ttsVoices": {**tts, "voices": tts["voices"] if len(tts["voices"]) <= 100 else []},
        "blockers": blockers,
        "warnings": warnings,
        "safety": {
            "readsLocalJianyingCache": True,
            "modifiesDraft": False,
            "modifiesCacheDatabase": False,
            "launchesJianying": False,
            "queuesExport": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit Jianying native assets and TTS voice entitlements.")
    parser.add_argument("--spec", required=True)
    parser.add_argument("--user-data", default=str(DEFAULT_USER_DATA))
    parser.add_argument("--require-free-delivery", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = audit(
        Path(args.spec).expanduser().resolve(),
        Path(args.user_data).expanduser().resolve(),
        args.require_free_delivery,
    )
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

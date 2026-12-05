"""Resolve the coffee audio catalog against original files and local synthesis."""

import json
from pathlib import Path
from typing import Any
from urllib.parse import quote

DATA_ROOT = Path(__file__).resolve().parents[2] / "server" / "data"
CATALOG_FILES = {"bgm": "bgm_catalog.json", "sfx": "sfx_catalog.json"}
PLACEHOLDERS = "_placeholders"
FREE_TO_USE_NOTICE = "Free To Use 免费许可仅覆盖非商业用途。商家宣传需要单曲商用授权或有效的 Commercial Plan。"
ORIGINAL_SOURCE_DETAILS = {
    "warm_bossa_antigua": {"source_bpm": 70},
    "promo_acid_trumpet": {"source_bpm": 110},
    "warm_late_night_decaf": {
        "source_bpm": 67,
        "source_beats_per_bar": 3,
        "display_artist": "FSM Team & < e s c p >",
        "attribution": "Late-Night Decaf by | e s c p | · https://www.escp.space · https://escp-music.bandcamp.com · CC BY 4.0",
        "license_notice": "曲目页列出的署名同时涉及 FSM Team 与 < e s c p >，投放广告前请核对该页的广告授权栏。",
    },
}


def _read_catalog(kind: str) -> list[dict[str, Any]]:
    return json.loads((DATA_ROOT / CATALOG_FILES[kind]).read_text(encoding="utf-8"))


def _existing_file(root: Path, path: Path) -> Path | None:
    try:
        resolved = (root / path).resolve()
        if resolved.is_relative_to(root) and resolved.is_file() and resolved.stat().st_size > 0:
            return resolved
    except (OSError, RuntimeError):
        pass
    return None


def _asset(file_path: str, root: Path | None) -> tuple[Path | None, str]:
    base = (root or DATA_ROOT).resolve()
    relative = Path(file_path)
    if len(relative.parts) != 2 or relative.parts[0] not in {"bgm_catalog", "sfx_catalog"}:
        return None, "missing"
    original = _existing_file(base, relative)
    if original is not None:
        return original, "original"
    placeholder = _existing_file(base, Path(PLACEHOLDERS) / relative)
    return (placeholder, "placeholder") if placeholder is not None else (None, "missing")


def resolve_audio(file_path: str, root: Path | None = None) -> Path | None:
    """Resolve only cataloged filenames. The public URL stays stable after replacement."""
    if not any(record["file_path"] == file_path for kind in CATALOG_FILES for record in _read_catalog(kind)):
        return None
    return _asset(file_path, root)[0]


def _describe(record: dict[str, Any], root: Path | None) -> dict[str, Any]:
    path, availability = _asset(record["file_path"], root)
    placeholder = availability == "placeholder"
    original = availability == "original"
    title = record.get("title", record.get("name"))
    artist = record.get("artist")
    url = f"/static/audio/{quote(record['file_path'], safe='/')}" if path else None
    if original and artist:
        attribution = f"{title} by {artist} · {record['license']}"
    elif placeholder:
        attribution = "小店导演本地合成占位音轨" if artist else "小店导演本地合成占位音效"
    else:
        attribution = None
    result = {
        **record,
        "file_exists": path is not None,
        "original_file_exists": original,
        "is_placeholder": placeholder,
        "availability": availability,
        "preview_url": url,
        "url": url,
        "display_title": attribution if placeholder else title,
        "display_artist": artist if original else None,
        "attribution": attribution,
    }
    if artist:
        result["beat_anchor_sec"] = record["hook_start_sec"]
        if record["source_platform"].startswith("Free To Use"):
            result["license_notice"] = FREE_TO_USE_NOTICE
        if original:
            result.update(ORIGINAL_SOURCE_DETAILS.get(record["id"], {}))
    return result


def _record(kind: str, identifier: str | None, root: Path | None) -> dict[str, Any] | None:
    record = next((entry for entry in _read_catalog(kind) if entry["id"] == identifier), None)
    return _describe(record, root) if record is not None else None


def bgm_record(track_id: str | None, root: Path | None = None) -> dict[str, Any] | None:
    return _record("bgm", track_id, root)


def sfx_record(sfx_id: str | None, root: Path | None = None) -> dict[str, Any] | None:
    return _record("sfx", sfx_id, root)


def sfx_file_record(file: str | None, root: Path | None = None) -> dict[str, Any] | None:
    if not file:
        return None
    for item in _read_catalog("sfx"):
        if file in {item["file_path"], Path(item["file_path"]).name}:
            return _describe(item, root)
    return None


def audio_catalog(root: Path | None = None) -> dict[str, list[dict[str, Any]]]:
    return {f"{kind}_catalog": [_describe(record, root) for record in _read_catalog(kind)] for kind in CATALOG_FILES}

"""Asynchronous local media processing and explicit URL-to-file resolution."""

import asyncio
import json
import logging
import math
import re
from contextlib import suppress
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .config import Settings

logger = logging.getLogger(__name__)
PUBLIC_FOLDERS = {
    "raw": {".jpg"}, "normalized": {".jpg", ".png"}, "shots": {".mp4"},
    "audio": {".mp3", ".wav"}, "exports": {".mp4"},
}
ASSET_FILES = {"original.jpg", "cutout.png", "mask.png", "portrait.png", "detail.png"}
DEMO_FOLDERS = {"clips": {".mp4"}, "bgm": {".mp3"}}
LEGACY_FOLDERS = {"raw": {".jpg"}, "norm": {".png"}, "shots": {".mp4"}, "export": {".mp4"}}


class MediaError(ValueError):
    pass


def public_url(folder: str, filename: str) -> str:
    return f"/storage/{folder}/{filename}"


def _safe_file(root: Path, relative: list[str], suffixes: set[str]) -> Path:
    if not relative or any(
        not name or name.startswith(".") or "/" in name or "\\" in name for name in relative
    ):
        raise MediaError("媒体文件地址无效。")
    path = root.joinpath(*relative)
    if path.suffix.lower() not in suffixes or not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
        raise MediaError("媒体文件不存在或格式不受支持。")
    return path


def resolve_media(settings: Settings, url: str) -> Path:
    uri = urlsplit(url)
    if uri.scheme not in {"", "http", "https"}:
        raise MediaError("请先上传本机媒体。")
    parts = unquote(uri.path).strip("/").split("/")
    if len(parts) == 3 and parts[0] == "storage" and parts[1] in PUBLIC_FOLDERS:
        return _safe_file(settings.coffee_storage_root, parts[1:], PUBLIC_FOLDERS[parts[1]])
    if (
        len(parts) == 4 and parts[:2] == ["storage", "assets"]
        and re.fullmatch(r"asset_[a-f0-9]{32}", parts[2]) and parts[3] in ASSET_FILES
    ):
        return _safe_file(settings.coffee_storage_root, parts[1:], {".jpg", ".png"})
    if len(parts) == 2 and parts[0] == "demo":
        return _safe_file(settings.coffee_demo_root, parts[1:], {".jpg", ".png"})
    if len(parts) == 3 and parts[0] == "demo" and parts[1] in DEMO_FOLDERS:
        return _safe_file(settings.coffee_demo_root, parts[1:], DEMO_FOLDERS[parts[1]])
    if len(parts) == 5 and parts[:2] == ["storage", "projects"] and parts[3] in LEGACY_FOLDERS:
        return _safe_file(settings.coffee_legacy_root, parts[1:], LEGACY_FOLDERS[parts[3]])
    if len(parts) == 4 and parts[:2] == ["api", "media"]:
        old = {"frames": {".jpg", ".png"}, "clips": {".mp4"}, "audio": {".mp3"}, "exports": {".mp4"}}
        if parts[2] in old:
            return _safe_file(settings.coffee_legacy_root, ["studio", *parts[2:]], old[parts[2]])
    raise MediaError("请选择已入库的工作室素材。")


async def run_command(
    binary: str, *arguments: str, timeout: float = 120, cwd: Path | None = None,
) -> bytes:
    try:
        process = await asyncio.create_subprocess_exec(
            binary, *arguments, cwd=cwd, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
    except OSError as exc:
        raise MediaError(f"无法启动媒体工具 {Path(binary).name}。") from exc
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout)
    except (TimeoutError, asyncio.CancelledError) as exc:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
        await process.communicate()
        if isinstance(exc, asyncio.CancelledError):
            raise
        raise MediaError(f"{Path(binary).name} 处理超时。") from exc
    if process.returncode:
        diagnostic = "\n".join(stderr.decode(errors="replace").splitlines()[-12:])
        logger.warning("%s media failure: %s", Path(binary).name, diagnostic)
        raise MediaError(f"{Path(binary).name} 无法处理媒体，请核对文件和媒体工具配置。")
    return stdout


async def probe(settings: Settings, path: Path) -> dict:
    data = await run_command(
        settings.ffprobe_bin, "-v", "error", "-show_format", "-show_streams",
        "-of", "json", str(path), timeout=20,
    )
    try:
        return json.loads(data)
    except ValueError as exc:
        raise MediaError("无法读取媒体信息。") from exc


def stream_info(probe_data: dict, kind: str) -> tuple[dict, float]:
    for stream in probe_data.get("streams", []):
        if stream.get("codec_type") != kind or stream.get("disposition", {}).get("attached_pic"):
            continue
        for value in (stream.get("duration"), probe_data.get("format", {}).get("duration")):
            try:
                duration = float(value)
            except (ValueError, TypeError):
                continue
            if math.isfinite(duration) and duration > 0:
                return stream, duration
    raise MediaError("媒体缺少有效轨道或时长。")

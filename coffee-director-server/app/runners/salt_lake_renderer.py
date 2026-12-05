"""Animate the current studio frames for the local salt-lake shoot."""

import asyncio
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

import cv2
import numpy as np

from app.config import Settings
from app.media import MediaError, resolve_media
from app.pipeline.s1_dual_track_keyframe import FRAME_SIZE
from app.schemas import Project, ShootPackage, Shot

FPS = 30
FrameAt = Callable[[float], np.ndarray]


def _ease(value, start=0.0, end=1.0):
    unit = np.clip((value - start) / (end - start), 0, 1)
    return unit * unit * (3 - 2 * unit)


def _load(settings: Settings, url: str | None) -> np.ndarray:
    if not url:
        raise MediaError("请先完成杯中盐湖的关键帧准备。")
    image = cv2.imread(str(resolve_media(settings, url)), cv2.IMREAD_COLOR)
    if image is None or image.shape[1::-1] != FRAME_SIZE:
        raise MediaError("杯中盐湖需要工作室已校验的竖屏关键帧。")
    return image


def _push(image, center, zoom):
    height, width = image.shape[:2]
    transform = cv2.getRotationMatrix2D((center[0] * width, center[1] * height), 0, zoom)
    return cv2.warpAffine(image, transform, (width, height), borderMode=cv2.BORDER_REPLICATE)


def _defocus(image, amount):
    if amount < .07:
        return image
    size = image.shape[1::-1]
    small = cv2.resize(image, (size[0] // 2, size[1] // 2), interpolation=cv2.INTER_AREA)
    return cv2.resize(cv2.GaussianBlur(small, (0, 0), 5 * amount), size, interpolation=cv2.INTER_LINEAR)


def _grid(image):
    height, width = image.shape[:2]
    return np.meshgrid(np.linspace(0, 1, max(2, width // 6), dtype=np.float32),
                       np.linspace(0, 1, max(2, height // 6), dtype=np.float32))


def _warp(image, x, y):
    height, width = image.shape[:2]
    source_x = cv2.resize(x * (width - 1), (width, height), interpolation=cv2.INTER_LINEAR)
    source_y = cv2.resize(y * (height - 1), (width, height), interpolation=cv2.INTER_LINEAR)
    return cv2.remap(image, source_x.astype(np.float32, copy=False), source_y.astype(np.float32, copy=False),
                     cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)


def _shoreline(image, x, y):
    # Follow the bright ridge in each supplied frame, guided by the S-curve
    # called for in the keyframe brief. The prior bridges low-detail regions.
    prior = .48 + .35 * np.sin((y - .22) * 9.0)
    sample = cv2.resize(image, x.shape[::-1], interpolation=cv2.INTER_AREA)
    light = cv2.cvtColor(sample, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255
    local = light - cv2.GaussianBlur(light, (0, 0), 4)
    weight = np.exp(-((x - prior) / .18) ** 2) * (.02 + np.maximum(local, 0) + .13 * light**4)
    ridge = (weight * x).sum(axis=1, keepdims=True) / weight.sum(axis=1, keepdims=True)
    return cv2.GaussianBlur(ridge, (1, 0), 3)


def _liquid_to_lake(liquid, lake, strength, gentle) -> FrameAt:
    x, y = _grid(liquid)
    origin, shore = _shoreline(liquid, x, y), _shoreline(lake, x, y)
    width, height = liquid.shape[1::-1]
    dx, dy = x - .5, (y - .49) * height / width
    spin = np.exp(-3.5 * (dx * dx + dy * dy))
    texture = .024 * np.sin(17 * y + 9 * x) + .014 * np.sin(23 * x - 13 * y)

    def frame(t):
        if t == 0:
            return liquid
        if t == 1:
            return lake
        progress = _ease(t, .12, .87)
        ridge = origin + progress * (shore - origin)
        local = np.exp(-((x - ridge) / .30) ** 2)
        amplitude = np.sin(np.pi * t)
        angle = .28 * strength * amplitude * spin
        cosine, sine = np.cos(angle), np.sin(angle)
        zoom = 1 + .10 * amplitude
        liquid_x = .5 + (dx * cosine - dy * sine) / zoom + (origin - ridge) * local
        liquid_y = .49 + (dy * cosine + dx * sine) * (width / height) / zoom
        lake_x = .5 + dx / (1 + .06 * (1 - progress)) + (shore - ridge) * local
        lake_y = .49 + (y - .49) / (1 + .06 * (1 - progress))
        # Reveal starts on the liquid highlight that becomes the pale shore.
        arrival = .25 + .38 * np.minimum(np.abs(x - ridge) / .6, 1) + .10 * y + texture
        half_width = .25 if gentle else .18
        weight = _ease(t - arrival, -half_width, half_width)
        alpha = cv2.resize(weight.astype(np.float32), (width, height))
        return cv2.blendLinear(_warp(liquid, liquid_x, liquid_y), _warp(lake, lake_x, lake_y), 1 - alpha, alpha)

    return frame


def _lake_glide(lake, strength) -> FrameAt:
    x, y = _grid(lake)
    # Only refract the pink water; distant sky and vegetation keep their shape.
    sample = cv2.resize(lake, x.shape[::-1], interpolation=cv2.INTER_AREA).astype(np.float32)
    water = _ease(sample[:, :, 2] - sample[:, :, 1], 18, 85) * _ease(y, .08, .38)
    water = cv2.GaussianBlur(water, (0, 0), 1.5)
    depth = .12 + .88 * y**1.35

    def frame(t):
        if t == 0:
            return lake
        progress = .75 * t + .25 * _ease(t)
        drift = strength * progress * depth
        source_x = x - .12 * (x - .62) * drift
        source_y = y - .12 * (y - .19) * drift
        wave = np.sin(83 * y + 11 * x + 10 * t) - np.sin(83 * y + 11 * x)
        source_y += .00085 * wave * water
        return _defocus(_warp(lake, source_x, source_y), _ease(t, .88, 1))

    return frame


def _make_animation(settings: Settings, shot: Shot, package: ShootPackage) -> FrameAt:
    first = _load(settings, package.first_frame_url)
    center = shot.keyframe_centroid or shot.eye_trace_entry
    strength = 1 + .08 * ((package.revision - 1) % 3)
    if package.diagnosis == "too_static":
        strength += .30
    if package.diagnosis == "cup_distorted":
        strength = .55
    if shot.role == "detail_morph":
        return _liquid_to_lake(first, _load(settings, package.last_frame_url), strength, package.diagnosis == "morph_abrupt")
    if shot.role == "scene":
        return _lake_glide(first, strength)
    if shot.role == "cta":
        return lambda t: _defocus(_push(first, center, 1 + .074 * strength * _ease(t, .08, .88)),
                                  1 - _ease(t, 0, .13))
    liquid = _load(settings, package.last_frame_url)

    def dive(t):
        progress = _ease(t, .48, 1)
        zoom = 1 + strength * (.10 * t + 1.60 * progress * progress)
        cup = _push(first, center, zoom)
        mix = _ease(t, .77, 1)
        if mix == 0:
            return cup
        macro = _push(liquid, (.50, .49), 1 + .12 * (1 - mix))
        return cv2.addWeighted(cup, 1 - mix, macro, mix, 0)

    return dive


async def render_salt_lake(settings: Settings, project: Project, package: ShootPackage, output: Path) -> None:
    shot = project.shot(package.shot_id)
    before = sum(item.duration_sec for item in project.shots if item.order < shot.order)
    count = round((before + shot.duration_sec) * FPS) - round(before * FPS)
    if count < 1:
        raise MediaError("镜头太短，至少需要一帧。")
    try:
        frame_at = await asyncio.to_thread(_make_animation, settings, shot, package)
    except cv2.error as error:
        raise MediaError("无法读取或分析杯中盐湖的关键帧。") from error
    width, height = FRAME_SIZE
    try:
        process = await asyncio.create_subprocess_exec(
            settings.ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
            "-s", f"{width}x{height}", "-r", str(FPS), "-i", "pipe:0", "-an", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "17", "-threads", "3", "-vf", "scale=out_color_matrix=bt709,format=yuv420p",
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-movflags", "+faststart",
            str(output), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError as error:
        raise MediaError("无法启动 FFmpeg 渲染本地镜头。") from error
    assert process.stdin is not None
    try:
        async with asyncio.timeout(60 + 12 * shot.duration_sec):
            for index in range(count):
                frame = await asyncio.to_thread(frame_at, index / max(1, count - 1))
                process.stdin.write(memoryview(frame).cast("B"))
                await process.stdin.drain()
            process.stdin.close()
            if await process.wait():
                raise MediaError("FFmpeg 未能编码杯中盐湖镜头。")
    except (BrokenPipeError, ConnectionResetError, TimeoutError, cv2.error) as error:
        raise MediaError("杯中盐湖镜头渲染失败，请检查关键帧和 FFmpeg 配置。") from error
    finally:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()

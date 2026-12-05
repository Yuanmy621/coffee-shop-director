"""Local photo inspection, background removal, and subject-only color analysis."""

import asyncio
import json
import logging
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass
from importlib.util import find_spec
from io import BytesIO
from math import ceil, sqrt
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import BoundedSemaphore, Lock, Thread
from time import monotonic
from typing import Any
from uuid import uuid4

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps, UnidentifiedImageError

from app.schemas import Asset, AssetAngle, DrinkState, ImageQualityReport

NORMALIZED_SIZE = (1080, 1920)
MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
IMAGE_FORMATS = ("JPEG", "PNG", "WEBP")
SKILLS_ROOT = Path(__file__).resolve().parents[2] / "skills"
REMBG_MODELS = frozenset({"u2net", "birefnet-general", "isnet-general-use"})
NO_SUBJECT_WARNING = "未能可靠识别杯体，请换一张主体清楚且与背景有明显区别的照片"
LOW_RESOLUTION_WARNING = "图片分辨率偏低，可能影响杯身细节清晰度"
BLUR_WARNING = "图片存在轻微虚焦或手抖，建议换一张更清晰的实拍图"
DARK_WARNING = "图片偏暗，建议在光线更充足的地方拍摄"
BRIGHT_WARNING = "图片过曝，建议避开强光并保留杯体高光细节"
PREVIEW_LIGHT = (246, 236, 219)
PREVIEW_DARK = (223, 202, 178)

logger = logging.getLogger(__name__)
_processing_slots = BoundedSemaphore(2)
_grabcut_lock = Lock()
_model_lock = Lock()
RemBgRuntime = tuple[Callable[..., Image.Image], Any]
_model_jobs: dict[str, tuple[float, Future[RemBgRuntime | None]]] = {}


class ImageNormalizationError(ValueError):
    """The uploaded file cannot be used as a single reference photograph."""


@dataclass(frozen=True)
class SubjectMetrics:
    bbox: tuple[float, float, float, float] | None
    centroid: tuple[float, float] | None
    cup_aspect_ratio: float | None
    dominant_palette: list[str]
    dominant_lab: list[list[float]]


def open_reference_image(content: bytes) -> Image.Image:
    """Read an upright single photo and retain its usable transparency."""
    if not content or len(content) > MAX_UPLOAD_BYTES:
        raise ImageNormalizationError("请上传不超过 15 MB 的 JPG、PNG 或 WebP 照片。")
    try:
        with Image.open(BytesIO(content), formats=IMAGE_FORMATS) as source:
            if source.width * source.height > MAX_IMAGE_PIXELS:
                raise ImageNormalizationError("照片分辨率不能超过 4000 万像素。")
            if getattr(source, "n_frames", 1) != 1:
                raise ImageNormalizationError("请上传单帧商品照片。")
            if min(source.size) < 64:
                raise ImageNormalizationError("照片短边至少需要 64 像素。")
            upright = ImageOps.exif_transpose(source)
            has_alpha = "A" in upright.getbands() or "transparency" in upright.info
            image = upright.convert("RGBA" if has_alpha else "RGB")
            image.info.clear()
            return image
    except ImageNormalizationError:
        raise
    except (Image.DecompressionBombError, UnidentifiedImageError, OSError, SyntaxError, ValueError) as error:
        raise ImageNormalizationError("无法读取商品照片，请使用有效的 JPG、PNG 或 WebP。") from error


def _laplacian_variance(gray: np.ndarray) -> float:
    # A one-row halo keeps tile boundary samples identical to a full OpenCV Laplacian.
    height = gray.shape[0]
    total = total_squares = 0.0
    for start in range(0, height, 512):
        end = min(start + 512, height)
        top = max(start - 1, 0)
        bottom = min(end + 1, height)
        laplacian = cv2.Laplacian(gray[top:bottom], cv2.CV_64F)[start - top:end - top]
        total += float(laplacian.sum())
        total_squares += float(np.square(laplacian).sum())
    return max(0.0, total_squares / gray.size - (total / gray.size) ** 2)


def quality_report(image: Image.Image) -> ImageQualityReport:
    gray = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2GRAY)
    variance = _laplacian_variance(gray)
    brightness = float(gray.mean())
    warnings: list[str] = []
    if min(image.size) < 720:
        warnings.append(LOW_RESOLUTION_WARNING)
    if variance < 80:
        warnings.append(BLUR_WARNING)
    if brightness < 45:
        warnings.append(DARK_WARNING)
    elif brightness > 225:
        warnings.append(BRIGHT_WARNING)
    return ImageQualityReport(
        width=image.width, height=image.height, short_edge=min(image.size),
        laplacian_variance=round(variance, 4), mean_brightness=round(brightness, 4), warnings=warnings,
    )


def gray_world_balance(image: Image.Image) -> Image.Image:
    rgb = np.asarray(image.convert("RGB"))
    step = max(1, int(sqrt(image.width * image.height / 100_000)))
    samples = rgb[::step, ::step]
    if image.mode == "RGBA":
        opaque = np.asarray(image.getchannel("A"))[::step, ::step] > 200
        if opaque.any():
            samples = samples[opaque]
    averages = samples.reshape(-1, 3).mean(axis=0)
    balanced_gains = np.divide(
        averages.mean(), averages, out=np.ones(3), where=averages > 0,
    ).clip(0.65, 1.35)
    levels = np.arange(256, dtype=np.float32)
    corrected = np.empty_like(rgb)
    for channel, gain in enumerate(balanced_gains):
        table = np.rint(0.7 * levels + 0.3 * (levels * gain).clip(0, 255)).astype(np.uint8)
        corrected[:, :, channel] = table[rgb[:, :, channel]]
    result = Image.fromarray(corrected)
    if image.mode == "RGBA":
        result.putalpha(image.getchannel("A"))
    return result


def _load_model(model: str, result: Future[RemBgRuntime | None]) -> None:
    try:
        from rembg import new_session, remove

        result.set_result((remove, new_session(model, providers=["CPUExecutionProvider"])))
    except Exception as error:  # Optional import, cache download and ONNX initialization all have a local fallback.
        logger.info("Optional rembg model %s unavailable (%s)", model, type(error).__name__)
        result.set_result(None)


def _model_for(model: str | None) -> RemBgRuntime | None:
    if model is None or model not in REMBG_MODELS or find_spec("rembg") is None:
        return None
    with _model_lock:
        started, result = _model_jobs.get(model, (0.0, None))
        if result is None or (result.done() and result.result() is None and monotonic() - started >= 90):
            result = Future()
            _model_jobs[model] = (monotonic(), result)
            Thread(target=_load_model, args=(model, result), name="coffee-cutout-model", daemon=True).start()
    try:
        # Slow first downloads finish in the background. They never delay an upload indefinitely.
        return result.result(timeout=4)
    except TimeoutError:
        return None


def _useful_alpha(alpha: np.ndarray) -> bool:
    fraction = np.count_nonzero(alpha > 200) / alpha.size
    return 0.003 <= fraction <= 0.96


def _largest_components(binary: np.ndarray) -> np.ndarray:
    count, labels, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
    if count == 1:
        return binary
    largest = int(stats[1:, cv2.CC_STAT_AREA].max())
    minimum = max(24, round(binary.size * 0.0025), round(largest * 0.15))
    keep = stats[:, cv2.CC_STAT_AREA] >= minimum
    keep[0] = False
    return keep[labels].astype(np.uint8)


def _smooth_backdrop_seeds(pixels: np.ndarray, inset_x: int, inset_y: int) -> np.ndarray | None:
    """Seed GrabCut with measured backdrop pixels when the visible border supports a smooth studio backdrop."""
    height, width = pixels.shape[:2]
    inside = np.zeros((height, width), dtype=bool)
    inside[inset_y:height - inset_y, inset_x:width - inset_x] = True
    rows, columns = np.nonzero(~inside)
    step = max(1, len(rows) // 2400)
    rows, columns = rows[::step], columns[::step]
    x, y = np.linspace(-0.5, 0.5, width), np.linspace(-0.5, 0.5, height)
    bx, by = x[columns], y[rows]
    design = np.column_stack((np.ones(len(rows)), bx, by, bx * by))
    observed = pixels[rows, columns].astype(np.float32)
    fit = np.linalg.lstsq(design, observed, rcond=None)[0]
    error = np.linalg.norm(design @ fit - observed, axis=1)
    keep = error <= np.percentile(error, 80) + 2
    fit = np.linalg.lstsq(design[keep], observed[keep], rcond=None)[0]
    error = np.linalg.norm(design @ fit - observed, axis=1)
    if np.percentile(error, 90) > 12:
        return None
    horizontal, vertical = x[None, :, None], y[:, None, None]
    expected = fit[0] + horizontal * fit[1] + vertical * (fit[2] + horizontal * fit[3])
    difference = np.linalg.norm(pixels - expected, axis=2)
    threshold = max(7.0, float(np.percentile(error, 90)) + 4)
    near = difference <= threshold
    if near.mean() < 0.35:
        return None
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    foreground = cv2.erode(((difference > max(24, 2.5 * threshold)) & inside).astype(np.uint8), kernel)
    if foreground.mean() < 0.003:
        # A uniformly explained field contains no separately observable subject.
        return np.zeros((height, width), dtype=np.uint8) if near.mean() >= 0.96 else None
    _, regions = cv2.connectedComponents(near.astype(np.uint8))
    borders = np.unique(np.concatenate((regions[0], regions[-1], regions[:, 0], regions[:, -1])))
    known_backdrop = np.isin(regions, borders[borders != 0])
    if known_backdrop.mean() < 0.28:
        return None
    labels = np.full((height, width), cv2.GC_PR_BGD, dtype=np.uint8)
    labels[(~near) & inside] = cv2.GC_PR_FGD
    labels[foreground != 0] = cv2.GC_FGD
    labels[known_backdrop] = cv2.GC_BGD
    return labels


def _grabcut_mask(image: Image.Image) -> Image.Image:
    preview = ImageOps.contain(image.convert("RGB"), (720, 720), Image.Resampling.LANCZOS)
    pixels = np.asarray(preview)
    height, width = pixels.shape[:2]
    if min(width, height) < 8 or np.ptp(pixels, axis=(0, 1)).max() <= 3:
        return Image.new("L", image.size)
    inset_x, inset_y = max(1, round(width * 0.02)), max(1, round(height * 0.02))
    bounds = (1, 1, width - 2, height - 2)
    try:
        labels = _smooth_backdrop_seeds(pixels, inset_x, inset_y)
    except np.linalg.LinAlgError:
        labels = None
    if labels is not None and not np.any(labels):
        return Image.new("L", image.size)
    method = cv2.GC_INIT_WITH_MASK if labels is not None else cv2.GC_INIT_WITH_RECT
    if labels is None:
        labels = np.zeros((height, width), dtype=np.uint8)
    background = np.zeros((1, 65), dtype=np.float64)
    foreground = np.zeros((1, 65), dtype=np.float64)
    try:
        with _grabcut_lock:
            cv2.setRNGSeed(0)
            cv2.grabCut(pixels, labels, bounds, background, foreground, 3, method)
    except cv2.error:
        return Image.new("L", image.size)
    binary = ((labels == cv2.GC_FGD) | (labels == cv2.GC_PR_FGD)).astype(np.uint8)
    if method == cv2.GC_INIT_WITH_RECT:
        # GrabCut needs a definite background border. Recover its outermost pixels where the
        # adjacent foreground reaches the edge and has the same color as the edge pixels.
        rgb = pixels.astype(np.int16)
        similar_rows = np.abs(rgb[[0, -1]] - rgb[[1, -2]]).max(axis=2) <= 12
        similar_columns = np.abs(rgb[:, [0, -1]] - rgb[:, [1, -2]]).max(axis=2) <= 12
        binary[[0, -1]] = binary[[1, -2]] & similar_rows
        binary[:, [0, -1]] = binary[:, [1, -2]] & similar_columns
    alpha = _largest_components(binary) * 255
    if not _useful_alpha(alpha):
        return Image.new("L", image.size)
    return Image.fromarray(alpha).resize(image.size, Image.Resampling.LANCZOS)


def separate_subject(image: Image.Image, *, model: str | None = None) -> tuple[Image.Image, str]:
    """Return a source-size alpha mask from source alpha, optional rembg, or deterministic GrabCut."""
    engine = "grabcut_fallback"
    alpha: Image.Image | None = None
    if image.mode == "RGBA":
        embedded = image.getchannel("A")
        if _useful_alpha(np.asarray(embedded)):
            alpha, engine = embedded, "source_alpha"
    if alpha is None and (active := _model_for(model)):
        remove, session = active
        try:
            preview = ImageOps.contain(image.convert("RGB"), (1024, 1024), Image.Resampling.LANCZOS)
            predicted = remove(preview, session=session, only_mask=True).convert("L")
            if _useful_alpha(np.asarray(predicted)):
                alpha, engine = predicted.resize(image.size, Image.Resampling.LANCZOS), "rembg"
        except Exception as error:  # A broken local model still permits deterministic photo processing.
            logger.info("Optional rembg inference failed (%s)", type(error).__name__)
    if alpha is None:
        alpha = _grabcut_mask(image)
    pixels = np.asarray(alpha)
    if pixels.max() <= 200:
        return alpha, engine
    closed = cv2.morphologyEx(pixels, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    feathered = cv2.GaussianBlur(closed, (0, 0), sigmaX=1.5)
    # Feather the silhouette while retaining a solid core for color and pixel-lock measurements.
    return Image.fromarray(np.where(closed >= 250, np.maximum(closed, feathered), feathered)), engine


def _cluster_colors(samples: np.ndarray) -> tuple[list[str], list[list[float]]]:
    if not len(samples):
        return [], []
    if len(samples) > 4096:
        samples = samples[np.linspace(0, len(samples) - 1, 4096, dtype=int)]
    colors = samples.astype(np.float32)
    centers = [colors.mean(axis=0)]
    while len(centers) < min(3, len(colors)):
        distances = np.square(colors[:, None, :] - np.asarray(centers)[None, :, :]).sum(axis=2).min(axis=1)
        farthest = int(distances.argmax())
        if distances[farthest] < 0.25:
            break
        centers.append(colors[farthest])
    centers_array = np.asarray(centers)
    counts = np.zeros(len(centers_array), dtype=int)
    for _ in range(24):
        labels = np.square(colors[:, None, :] - centers_array[None, :, :]).sum(axis=2).argmin(axis=1)
        counts = np.bincount(labels, minlength=len(centers_array))
        updated = np.array([
            colors[labels == index].mean(axis=0) if count else centers_array[index]
            for index, count in enumerate(counts)
        ])
        if np.allclose(updated, centers_array, atol=0.01):
            break
        centers_array = updated
    order = np.argsort(-counts, kind="stable")
    substantial = order[counts[order] >= max(1, ceil(len(colors) * 0.005))]
    dominant = np.rint(centers_array[substantial]).clip(0, 255).astype(np.uint8)
    palette = ["#{:02X}{:02X}{:02X}".format(*color) for color in dominant]
    lab = cv2.cvtColor(dominant.reshape(1, -1, 3).astype(np.float32) / 255, cv2.COLOR_RGB2LAB)[0]
    return palette, [[round(float(channel), 4) for channel in color] for color in lab]


def measure_subject(image: Image.Image, mask: Image.Image) -> SubjectMetrics:
    if mask.size != image.size:
        raise ValueError("主体掩码与照片尺寸不一致。")
    binary = cv2.compare(np.asarray(mask.convert("L")), 200, cv2.CMP_GT)
    x, y, width, height = cv2.boundingRect(binary)
    moments = cv2.moments(binary, binaryImage=True)
    if not moments["m00"] or not width or not height:
        return SubjectMetrics(None, None, None, [], [])
    # Keep color samples away from mixed background pixels at the inferred silhouette.
    # Scale the margin with the source resolution used by the coarse segmentation.
    radius = min(12, max(6, ceil(max(image.size) * 3 / 720)))
    inset = cv2.erode(
        binary, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1, 2 * radius + 1)),
    )
    sample_mask = inset if np.any(inset) else binary
    step = max(1, int(sqrt(image.width * image.height / 120_000)))
    sampled = np.asarray(image.convert("RGB"))[::step, ::step]
    pixels = sampled[sample_mask[::step, ::step] != 0]
    if not len(pixels):
        pixels = np.asarray(image.convert("RGB"))[sample_mask != 0]
    if len(pixels):
        brightness = pixels.astype(np.float32) @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
        pixels = pixels[(brightness > 22) & (brightness < 240)]
    palette, lab = _cluster_colors(pixels)
    bbox = (x / image.width, y / image.height, width / image.width, height / image.height)
    centroid = ((moments["m10"] / moments["m00"] + 0.5) / image.width,
                (moments["m01"] / moments["m00"] + 0.5) / image.height)
    return SubjectMetrics(bbox, centroid, width / height, palette, lab)


def save_image(image: Image.Image, path: Path) -> None:
    """Atomically publish normalized media without carrying metadata from the input."""
    path.parent.mkdir(parents=True, exist_ok=True)
    extension = path.suffix.lower()
    with NamedTemporaryFile(dir=path.parent, prefix=".photo-", suffix=extension, delete=False) as temporary:
        draft = Path(temporary.name)
    try:
        if extension == ".png":
            image.save(draft, format="PNG")
        else:
            image.convert("RGB").save(draft, format="JPEG", quality=95, optimize=True)
        draft.replace(path)
    finally:
        draft.unlink(missing_ok=True)


def _cutout(image: Image.Image, mask: Image.Image) -> tuple[Image.Image, tuple[float, float]]:
    bounds = mask.point(lambda value: 255 if value > 8 else 0).getbbox()
    if bounds is None:
        return Image.new("RGBA", (1, 1)), (0.5, 0.5)
    left, top, right, bottom = bounds
    pad_x, pad_y = ceil((right - left) * 0.04), ceil((bottom - top) * 0.04)
    core = image.crop(bounds).convert("RGBA")
    core.putalpha(mask.crop(bounds))
    subject = Image.new("RGBA", (core.width + 2 * pad_x, core.height + 2 * pad_y))
    subject.paste(core, (pad_x, pad_y))
    return subject, (left - pad_x, top - pad_y)


def _opaque(image: Image.Image) -> Image.Image:
    if image.mode == "RGBA":
        back = Image.new("RGBA", image.size, (*PREVIEW_LIGHT, 255))
        back.alpha_composite(image)
        return back.convert("RGB")
    return image


def _portrait_preview(
    image: Image.Image, subject: Image.Image, metrics: SubjectMetrics, origin: tuple[float, float],
    *, height_ratio: float = 0.53,
) -> Image.Image:
    width, height = NORMALIZED_SIZE
    frame = Image.new("RGB", NORMALIZED_SIZE)
    draw = ImageDraw.Draw(frame)
    for y in range(height):
        shade = tuple(round(light + (dark - light) * y / (height - 1)) for light, dark in zip(PREVIEW_LIGHT, PREVIEW_DARK, strict=True))
        draw.line((0, y, width, y), fill=shade)
    if metrics.bbox is None or metrics.centroid is None:
        # This preview keeps the entire photo available for inspection when segmentation fails.
        whole = ImageOps.contain(_opaque(image), (width - 120, height - 120), Image.Resampling.LANCZOS)
        frame.paste(whole, ((width - whole.width) // 2, (height - whole.height) // 2))
        return frame
    factor = min(height * height_ratio / (metrics.bbox[3] * image.height), (width - 136) / subject.width)
    size = max(1, round(subject.width * factor)), max(1, round(subject.height * factor))
    cutout = subject.resize(size, Image.Resampling.LANCZOS)
    cx = (metrics.centroid[0] * image.width - origin[0]) * factor
    cy = (metrics.centroid[1] * image.height - origin[1]) * factor
    x = max(0, min(width - cutout.width, round(width * 0.5 - cx)))
    y = max(0, min(height - cutout.height, round(height * 0.46 - cy)))
    frame.paste(cutout, (x, y), cutout.getchannel("A"))
    return frame


def _lighting(image: Image.Image) -> str:
    preview = ImageOps.contain(image, (96, 96), Image.Resampling.LANCZOS).convert("L")
    gray = np.asarray(preview)
    height, width = gray.shape
    mean = gray.mean()
    if mean < 75:
        return "low-key light"
    if min(height, width) > 1:
        left_right = gray[:, :width // 2].mean() - gray[:, width // 2:].mean()
        top_bottom = gray[:height // 2].mean() - gray[height // 2:].mean()
        if abs(left_right) > max(20, abs(top_bottom)):
            return "left side brighter" if left_right > 0 else "right side brighter"
        if top_bottom > 20:
            return "upper part brighter"
    return "bright diffuse light" if mean > 160 else "soft balanced light"


def _normalize(
    storage_root: Path,
    content: bytes,
    filename: str,
    cup_geometry: str | None,
    liquid_visual: str | None,
    skills_root: Path,
    rembg_model: str | None,
    camera_angle: AssetAngle | None,
    drink_state: DrinkState | None,
    has_visible_logo: bool | None,
) -> Asset:
    from .s1_asset_router import profile_asset

    with _processing_slots:
        original = open_reference_image(content)
        report = quality_report(original)
        corrected = gray_world_balance(original)
        mask, engine = separate_subject(corrected, model=rembg_model)
        metrics = measure_subject(corrected, mask)
        cutout, origin = _cutout(corrected, mask)
        warnings = [*report.warnings]
        if metrics.bbox is None:
            warnings.append(NO_SUBJECT_WARNING)
        elif not metrics.dominant_palette:
            warnings.append("杯体颜色过暗或过亮，暂时无法提取可信主色")
        asset_id = f"asset_{uuid4().hex}"
        public = f"/storage/assets/{asset_id}"
        library = skills_root / "coffee-cinematography" / "templates.json"
        defaults = json.loads(library.read_text(encoding="utf-8"))["defaults"]
        cup, liquor = (cup_geometry or "").strip(), (liquid_visual or "").strip()
        asset = Asset(
            asset_id=asset_id, filename=Path(filename.replace("\\", "/")).name[:255] or "商品照片",
            raw_url=f"{public}/original.jpg", original_url=f"{public}/original.jpg",
            normalized_url=f"{public}/portrait.png",
            alternate_normalized_url=f"{public}/detail.png" if metrics.bbox is not None else None,
            cutout_url=f"{public}/cutout.png", mask_url=f"{public}/mask.png",
            dominant_palette=metrics.dominant_palette, dominant_lab=metrics.dominant_lab,
            bbox=metrics.bbox, cup_aspect_ratio=metrics.cup_aspect_ratio, centroid=metrics.centroid,
            cup_geometry=cup or defaults["cup_geometry"], liquid_visual=liquor or defaults["liquid_visual"],
            cup_geometry_confirmed=bool(cup), liquid_visual_confirmed=bool(liquor),
            lighting=_lighting(corrected), eye_trace=(0.5, 0.46),
            quality_report=report, quality_warnings=warnings, cutout_engine=engine,
        )
        profile = profile_asset(asset, mask=mask)
        if any(item is not None for item in (camera_angle, drink_state, has_visible_logo)):
            overrides = {
                key: value for key, value in {
                    "camera_angle": camera_angle, "drink_state": drink_state, "has_visible_logo": has_visible_logo,
                }.items() if value is not None
            }
            profile = profile.model_copy(update={"classification_source": "manual", **overrides})
        asset.asset_profile = profile
        destination = storage_root / "assets" / asset_id
        files = {
            "original.jpg": _opaque(original), "cutout.png": cutout, "mask.png": mask,
            "portrait.png": _portrait_preview(corrected, cutout, metrics, origin),
        }
        if metrics.bbox is not None:
            files["detail.png"] = _portrait_preview(corrected, cutout, metrics, origin, height_ratio=0.58)
        try:
            for name, image in files.items():
                save_image(image, destination / name)
        except OSError:
            for name in files:
                (destination / name).unlink(missing_ok=True)
            if destination.exists():
                destination.rmdir()
            raise
        return asset


async def normalize_asset(
    storage_root: Path,
    content: bytes,
    filename: str,
    *,
    cup_geometry: str | None = None,
    liquid_visual: str | None = None,
    skills_root: Path = SKILLS_ROOT,
    rembg_model: str | None = "u2net",
    camera_angle: AssetAngle | None = None,
    drink_state: DrinkState | None = None,
    has_visible_logo: bool | None = None,
) -> Asset:
    return await asyncio.to_thread(
        _normalize, storage_root, content, filename, cup_geometry, liquid_visual, skills_root, rembg_model,
        camera_angle, drink_state, has_visible_logo,
    )

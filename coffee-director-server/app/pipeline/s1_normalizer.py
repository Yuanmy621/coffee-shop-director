"""Create a portrait keyframe from a merchant photograph with Pillow."""

import asyncio
import json
import math
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat, UnidentifiedImageError

from app.schemas import Asset

NORMALIZED_SIZE = (1080, 1920)
MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
IMAGE_FORMATS = ("JPEG", "PNG", "WEBP")
SKILLS_ROOT = Path(__file__).resolve().parents[2] / "skills"


class ImageNormalizationError(ValueError):
    """The uploaded file cannot be used as a single reference photograph."""


@dataclass(frozen=True)
class Subject:
    left: float
    top: float
    right: float
    bottom: float

    @property
    def center(self) -> tuple[float, float]:
        return (self.left + self.right) / 2, (self.top + self.bottom) / 2


def _open_image(content: bytes) -> Image.Image:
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
            upright.thumbnail((2560, 2560), Image.Resampling.LANCZOS)
            if "A" in upright.getbands() or "transparency" in upright.info:
                rgba = upright.convert("RGBA")
                matte = Image.new("RGBA", rgba.size, (244, 239, 230, 255))
                matte.alpha_composite(rgba)
                upright = matte
            image = upright.convert("RGB")
            image.info.clear()
            return image
    except ImageNormalizationError:
        raise
    except (Image.DecompressionBombError, UnidentifiedImageError, OSError, SyntaxError, ValueError) as error:
        raise ImageNormalizationError("无法读取商品照片，请使用有效的 JPG、PNG 或 WebP。") from error


def _weighted_position(histogram: list[float], position: float) -> float:
    cutoff = sum(histogram) * position
    cumulative = 0.0
    for index, weight in enumerate(histogram):
        cumulative += weight
        if cumulative >= cutoff:
            return (index + 0.5) / len(histogram)
    return 1 - 0.5 / len(histogram)


def _contain(image: Image.Image, bounds: tuple[int, int]) -> Image.Image:
    scale = min(bounds[0] / image.width, bounds[1] / image.height)
    dimensions = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    return image.resize(dimensions, Image.Resampling.LANCZOS)


def _subject(image: Image.Image) -> Subject | None:
    preview = _contain(image, (96, 96))
    width, height = preview.size
    grayscale = ImageOps.grayscale(preview)
    contrast = ImageChops.difference(
        grayscale, grayscale.filter(ImageFilter.GaussianBlur(max(2, min(width, height) / 11))),
    )
    saturation = preview.convert("HSV").getchannel("S")
    weights: list[tuple[float, int, int]] = []
    for index, (edge, chroma) in enumerate(zip(contrast.getdata(), saturation.getdata(), strict=True)):
        x, y = index % width, index // width
        xf, yf = (x + 0.5) / width, (y + 0.5) / height
        if not (0.05 < xf < 0.95 and 0.08 < yf < 0.94):
            continue
        centrality = math.exp(-2 * ((xf - 0.5) ** 2 + (yf - 0.48) ** 2))
        weights.append(((1.75 * edge + 0.14 * chroma) * centrality, x, y))

    if not weights:
        return None
    values = sorted(score for score, _, _ in weights)
    threshold = max(22, values[int(len(values) * 0.84)])
    horizontal = [0.0] * width
    vertical = [0.0] * height
    for score, x, y in weights:
        weight = max(0.0, score - threshold) ** 1.5
        horizontal[x] += weight
        vertical[y] += weight
    if sum(horizontal) < 40:
        return None

    return Subject(
        _weighted_position(horizontal, 0.1), _weighted_position(vertical, 0.1),
        _weighted_position(horizontal, 0.9), _weighted_position(vertical, 0.9),
    )


def _clamp(value: float, lower: float, upper: float) -> float:
    return min(max(value, lower), upper)


def _crop(
    image: Image.Image, subject: Subject | None,
) -> tuple[Image.Image, tuple[float, float]] | None:
    width, height = image.size
    aspect = NORMALIZED_SIZE[0] / NORMALIZED_SIZE[1]
    crop_width, crop_height = min(width, height * aspect), min(height, width / aspect)
    if subject is None:
        if abs(width / height - aspect) <= 0.02:
            return ImageOps.fit(image, NORMALIZED_SIZE, Image.Resampling.LANCZOS), (0.5, 0.46)
        return None
    if (subject.right - subject.left) * width > 0.83 * crop_width:
        return None
    if (subject.bottom - subject.top) * height > 0.84 * crop_height:
        return None

    center_x, center_y = subject.center
    left = _clamp(center_x * width - 0.5 * crop_width, 0, width - crop_width)
    top = _clamp(center_y * height - 0.46 * crop_height, 0, height - crop_height)
    if not (
        left <= subject.left * width <= subject.right * width <= left + crop_width
        and top <= subject.top * height <= subject.bottom * height <= top + crop_height
    ):
        return None

    frame = image.resize(
        NORMALIZED_SIZE, Image.Resampling.LANCZOS,
        box=(left, top, left + crop_width, top + crop_height),
    )
    return frame, ((center_x * width - left) / crop_width, (center_y * height - top) / crop_height)


def _extend(image: Image.Image, subject: Subject | None) -> tuple[Image.Image, tuple[float, float]]:
    frame_width, frame_height = NORMALIZED_SIZE
    center_x, center_y = subject.center if subject else (0.5, 0.46)
    background = ImageOps.fit(
        image, NORMALIZED_SIZE, Image.Resampling.LANCZOS,
        centering=(_clamp(center_x, 0.15, 0.85), 0.48),
    ).filter(ImageFilter.GaussianBlur(42))
    product = _contain(image, NORMALIZED_SIZE)
    x = round(_clamp(frame_width * 0.5 - product.width * center_x, 0, frame_width - product.width))
    y = round(_clamp(frame_height * 0.46 - product.height * center_y, 0, frame_height - product.height))
    extra_x = min(18, (frame_width - product.width) // 2, product.width // 8)
    extra_y = min(18, (frame_height - product.height) // 2, product.height // 8)
    mask = Image.new("L", product.size)
    mask.paste(255, (extra_x, extra_y, product.width - extra_x, product.height - extra_y))
    background.paste(product, (x, y), mask.filter(ImageFilter.GaussianBlur(5)))
    return background, ((x + product.width * center_x) / frame_width, (y + product.height * center_y) / frame_height)


def _alternate(
    frame: Image.Image, eye_trace: tuple[float, float],
) -> Image.Image | None:
    subject = _subject(frame)
    if subject is None:
        return None
    horizontal, vertical = (_clamp(point, 0.03, 0.97) for point in eye_trace)
    inset = min(
        0.08,
        (subject.left - 0.02) / horizontal,
        (1 - subject.right - 0.02) / (1 - horizontal),
        (subject.top - 0.02) / vertical,
        (1 - subject.bottom - 0.02) / (1 - vertical),
    )
    if inset < 0.02:
        return None
    # Keep the point of interest at the same screen coordinate through the push-in.
    return frame.resize(
        NORMALIZED_SIZE, Image.Resampling.LANCZOS,
        box=(
            inset * horizontal * frame.width,
            inset * vertical * frame.height,
            (1 - inset * (1 - horizontal)) * frame.width,
            (1 - inset * (1 - vertical)) * frame.height,
        ),
    )


def _palette(image: Image.Image) -> list[str]:
    preview = _contain(image, (112, 112))
    quantized = preview.quantize(colors=12).convert("RGB")
    colors = sorted(quantized.getcolors(112 * 112) or [], reverse=True)
    palette: list[tuple[int, int, int]] = []
    for minimum_distance in (30, 0):
        for _, candidate in colors:
            if all(math.dist(candidate, kept) > minimum_distance for kept in palette):
                palette.append(candidate)
            if len(palette) == 3:
                break
        if len(palette) == 3:
            break
    return ["#{:02X}{:02X}{:02X}".format(*color) for color in palette]


def _lighting(image: Image.Image) -> str:
    preview = ImageOps.grayscale(_contain(image, (96, 96)))
    width, height = preview.size
    if min(width, height) < 2:
        return "reference light"
    mean = ImageStat.Stat(preview).mean[0]
    left = ImageStat.Stat(preview.crop((0, 0, width // 2, height))).mean[0]
    right = ImageStat.Stat(preview.crop((width // 2, 0, width, height))).mean[0]
    top = ImageStat.Stat(preview.crop((0, 0, width, height // 2))).mean[0]
    bottom = ImageStat.Stat(preview.crop((0, height // 2, width, height))).mean[0]
    if mean < 75:
        return "low-key light"
    if abs(left - right) > 20 and abs(left - right) > abs(top - bottom):
        return "left side brighter" if left > right else "right side brighter"
    if top - bottom > 20:
        return "upper part brighter"
    return "bright diffuse light" if mean > 160 else "soft balanced light"


def _save_jpeg(image: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, prefix=".asset-", suffix=".jpg", delete=False) as temporary:
        draft = Path(temporary.name)
    try:
        image.save(draft, format="JPEG", quality=92, optimize=True)
        draft.replace(path)
    finally:
        draft.unlink(missing_ok=True)


def _normalize(
    storage_root: Path,
    content: bytes,
    filename: str,
    cup_geometry: str | None,
    liquid_visual: str | None,
    skills_root: Path,
) -> Asset:
    image = _open_image(content)
    subject = _subject(image)
    frame, eye_trace = _crop(image, subject) or _extend(image, subject)
    alternate = _alternate(frame, eye_trace)
    cup = (cup_geometry or "").strip()
    drink = (liquid_visual or "").strip()
    library = skills_root / "coffee-cinematography" / "templates.json"
    defaults = json.loads(library.read_text(encoding="utf-8"))["defaults"]
    asset_id = f"asset_{uuid4().hex}"
    media_name = f"{asset_id}.jpg"
    alternate_name = f"{asset_id}-detail.jpg"
    asset = Asset(
        asset_id=asset_id,
        filename=Path(filename.replace("\\", "/")).name[:255] or "商品照片",
        raw_url=f"/storage/raw/{media_name}",
        normalized_url=f"/storage/normalized/{media_name}",
        alternate_normalized_url=f"/storage/normalized/{alternate_name}" if alternate else None,
        width=frame.width,
        height=frame.height,
        dominant_palette=_palette(image),
        cup_geometry=cup or defaults["cup_geometry"],
        liquid_visual=drink or defaults["liquid_visual"],
        lighting=_lighting(image),
        eye_trace=tuple(round(point, 4) for point in eye_trace),
        cup_geometry_confirmed=bool(cup),
        liquid_visual_confirmed=bool(drink),
    )
    raw = storage_root / "raw" / media_name
    normalized = storage_root / "normalized" / media_name
    detail = storage_root / "normalized" / alternate_name
    try:
        _save_jpeg(image, raw)
        _save_jpeg(frame, normalized)
        if alternate:
            _save_jpeg(alternate, detail)
    except OSError:
        raw.unlink(missing_ok=True)
        normalized.unlink(missing_ok=True)
        detail.unlink(missing_ok=True)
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
) -> Asset:
    return await asyncio.to_thread(
        _normalize, storage_root, content, filename, cup_geometry, liquid_visual, skills_root,
    )

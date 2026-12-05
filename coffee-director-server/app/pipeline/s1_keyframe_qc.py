"""Inspect the delivered pixels before a Veo clip can be reserved."""

from dataclasses import dataclass
from math import dist
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageOps, UnidentifiedImageError

from app.config import Settings
from app.media import MediaError, public_url, resolve_media
from app.pipeline.s1_asset_processor import measure_subject, open_reference_image, separate_subject
from app.pipeline.s1_asset_router import select_subject_reference
from app.pipeline.s1_dual_track_keyframe import FRAME_SIZE
from app.schemas import (
    KeyframePairQC,
    KeyframeQCReport,
    KeyframeShotQC,
    LabColor,
    MorphPairQC,
    Position,
    Project,
    Shot,
)

ALIGNED_CUTS = frozenset({"match_on_action", "first_last_frame", "eye_trace_hard_cut", "beat_hard_cut"})
MAX_DRIFT = 0.08
ALIGNMENT_TARGET = 0.05
MAX_DELTA_E = 18.0
MORPH_MAX_DELTA_E = 15.0
MORPH_COLOR_WARNING = (
    "旋转液浪帧(K2)与自然景观帧(K3)主色偏差较大，可能导致化境过渡突兀，建议以 K2 为参考重抽 K3"
)
EDGE_WIDTH = 16


@dataclass(frozen=True)
class ImportedFrame:
    url: str
    mask_url: str | None = None
    centroid: Position | None = None
    outpaint_mask_url: str | None = None


def _read(path: Path, mode: str = "RGB") -> Image.Image:
    try:
        with Image.open(path) as source:
            return source.convert(mode)
    except (OSError, UnidentifiedImageError) as error:
        raise MediaError("无法读取这张首帧，请重新上传 JPG 或 PNG。") from error


def _band_is_artificial(gray: np.ndarray) -> bool:
    neighborhood = gray[:max(6 * EDGE_WIDTH, gray.shape[0] // 4)].astype(np.float32)
    edge = neighborhood[:EDGE_WIDTH]
    steps = np.abs(np.diff(neighborhood, axis=0)).mean(axis=1)
    for darkest in (True, False):
        pure_lines = np.mean(neighborhood <= 12 if darkest else neighborhood >= 247, axis=1) >= 0.98
        deviations = np.flatnonzero(~pure_lines)
        if len(deviations):
            index = int(deviations[0])
            if index >= 4 and steps[index - 1] >= 7:
                return True
    edge_detail = cv2.Laplacian(edge, cv2.CV_32F).var()
    for index in np.flatnonzero(steps[EDGE_WIDTH - 1:6 * EDGE_WIDTH - 1] >= 7) + EDGE_WIDTH:
        if index + EDGE_WIDTH > len(neighborhood):
            break
        outer = neighborhood[index - EDGE_WIDTH:index]
        inner = neighborhood[index:index + EDGE_WIDTH]
        outer_detail = max(edge_detail, cv2.Laplacian(outer, cv2.CV_32F).var())
        inner_detail = cv2.Laplacian(inner, cv2.CV_32F).var()
        if inner_detail >= 35 and outer_detail <= 0.18 * inner_detail:
            return True
    return False


def has_border_artifact(frame: Image.Image) -> bool:
    gray = np.asarray(frame.convert("L"))
    if min(gray.shape) < 2 * EDGE_WIDTH:
        return False
    height, width = gray.shape
    vertical = gray[:, width // 16:width - width // 16]
    horizontal = gray[height // 16:height - height // 16, :].T
    return any(_band_is_artificial(band) for band in (vertical, vertical[::-1], horizontal, horizontal[::-1]))


def _mask_for(settings: Settings, shot: Shot, image: Image.Image) -> Image.Image:
    if shot.keyframe_mask_url:
        mask = _read(resolve_media(settings, shot.keyframe_mask_url), "L")
        if mask.size == image.size:
            return mask
    if shot.keyframe_source == "studio" and shot.outpaint_mask_url:
        mask = _read(resolve_media(settings, shot.outpaint_mask_url), "L")
        if mask.size == image.size:
            return ImageOps.invert(mask)
    return separate_subject(image, model=None)[0]


def _dominant_frame_lab(path: Path) -> np.ndarray:
    sample = _read(path).resize((96, 170), Image.Resampling.BOX).quantize(colors=8)
    index = max(sample.getcolors() or [], key=lambda entry: entry[0])[1]
    rgb = np.asarray(sample.getpalette()[index * 3:index * 3 + 3], dtype=np.float32)
    return cv2.cvtColor(rgb.reshape(1, 1, 3) / 255, cv2.COLOR_RGB2LAB)[0, 0]


def check_morph_pair_color_harmony(k2_path: Path, k3_path: Path) -> MorphPairQC:
    """Measure whole-frame CIE76 color distance between the dominant K2 and K3 colors."""
    delta_e = dist(_dominant_frame_lab(k2_path), _dominant_frame_lab(k3_path))
    warned = delta_e > MORPH_MAX_DELTA_E
    return MorphPairQC(
        status="warning" if warned else "pass", delta_e=round(delta_e, 2),
        warnings=[MORPH_COLOR_WARNING] if warned else [],
    )


def _inspect_morph_frame(
    settings: Settings, row: KeyframeShotQC, url: str | None, label: str, *, last: bool = False,
) -> Path | None:
    if not url:
        row.warnings.append(f"等待回传{label}。")
        row.blocking = True
        return None
    try:
        path = resolve_media(settings, url)
        image = _read(path)
        if not last:
            row.width, row.height = image.size
        if image.size != FRAME_SIZE:
            row.warnings.append(f"{label}尺寸必须为 1080 × 1920。")
        elif has_border_artifact(image):
            row.border_artifact_warning = True
            row.warnings.append(f"{label}疑似有黑白边或模糊补边。")
        else:
            return path
    except (MediaError, OSError, ValueError, cv2.error):
        row.warnings.append(f"无法体检{label}，请重新上传。")
    row.blocking = True
    return None


def _inspect_frame(settings: Settings, shot: Shot, reference_lab: LabColor | None) -> KeyframeShotQC:
    row = KeyframeShotQC(shot_id=shot.shot_id, keyframe_url=shot.keyframe_url)
    if not shot.keyframe_url:
        row.blocking = True
        row.warnings.append("等待回传跨视角首帧。" if shot.keyframe_bridge else "请先为本镜准备首帧。")
        return row
    try:
        image = _read(resolve_media(settings, shot.keyframe_url))
        row.width, row.height = image.size
        if image.size != FRAME_SIZE:
            row.blocking = True
            row.warnings.append("首帧尺寸必须为 1080 × 1920，请重新上传。")
            return row
        row.border_artifact_warning = has_border_artifact(image)
        if row.border_artifact_warning:
            row.blocking = True
            row.warnings.append("首帧边缘疑似有黑白边或模糊补边，请换用无边框画面。")
        mask = _mask_for(settings, shot, image)
        subject = measure_subject(image, mask)
        row.centroid = subject.centroid
        if row.centroid is None:
            row.blocking = True
            row.warnings.append("未能定位可校验的饮品主体，请换用主体清楚的首帧。")
            return row
        if shot.keyframe_id == "K4" and subject.bbox and subject.bbox[3] < .46:
            row.warnings.append("杯型较宽，已优先保留完整杯身。杯高不足画面 46%，可更换更适合左侧构图的参考图。")
        if not subject.dominant_lab:
            row.warnings.append("主体曝光过高或过低，暂时无法计算跨镜色差。")
            return row
        if reference_lab is not None:
            # Restrict the color sample to the drink's inner region, keeping the full mask for geometry.
            colors = subject.dominant_lab
            if subject.bbox is not None:
                x, y, w, h = subject.bbox
                inner = Image.new("L", image.size)
                box = (round((x + 0.12 * w) * image.width), round((y + 0.15 * h) * image.height),
                       round((x + 0.88 * w) * image.width), round((y + 0.87 * h) * image.height))
                if box[2] > box[0] and box[3] > box[1]:
                    inner.paste(mask.crop(box), box)
                    colors = measure_subject(image, inner).dominant_lab or colors
            delta_e = dist(colors[0], reference_lab)
            row.delta_e = round(delta_e, 2)
            if delta_e > MAX_DELTA_E:
                row.warnings.append("该首帧饮品色相或色温与主参考图偏差较大，建议在 Flow 重新生成或微调色温")
    except (MediaError, OSError, ValueError, cv2.error):
        row.blocking = True
        row.warnings.append("这张首帧无法体检，请重新上传清晰的首帧。")
    return row


def inspect_keyframes(settings: Settings, project: Project) -> KeyframeQCReport:
    shots = sorted(project.shots, key=lambda item: item.order)
    reference = select_subject_reference(project.assets)
    reference_lab = reference.dominant_lab[0] if reference and reference.dominant_lab else None
    rows = []
    morph_qc = None
    for shot in shots:
        if project.style == "nature_morph" and shot.role in {"detail_morph", "scene"}:
            row = KeyframeShotQC(shot_id=shot.shot_id, keyframe_url=shot.keyframe_url)
            if shot.role == "detail_morph":
                k2 = _inspect_morph_frame(settings, row, shot.first_frame_url, "旋转液浪首帧 K2")
                k3 = _inspect_morph_frame(settings, row, shot.last_frame_url, "同构景观尾帧 K3", last=True)
                if k2 and k3:
                    morph_qc = check_morph_pair_color_harmony(k2, k3)
            else:
                _inspect_morph_frame(settings, row, shot.first_frame_url, "复用的同构景观首帧 K3")
            rows.append(row)
        else:
            rows.append(_inspect_frame(settings, shot, reference_lab))
    by_id = {row.shot_id: row for row in rows}
    orders = {shot.shot_id: shot.order for shot in shots}
    pairs = []
    for cut in project.transitions:
        if cut.preset not in ALIGNED_CUTS:
            continue
        before, after = by_id.get(cut.from_shot_id), by_id.get(cut.to_shot_id)
        if before is None or after is None:
            continue
        gap = dist(before.centroid, after.centroid) if before.centroid and after.centroid else None
        warning = None
        if gap is not None and gap > MAX_DRIFT:
            warning = (
                f"镜头 {orders[before.shot_id]} 与镜头 {orders[after.shot_id]} "
                f"杯体位置偏移较大（{gap:.0%}），切镜可能跳动"
            )
        pairs.append(KeyframePairQC(
            from_shot_id=before.shot_id, to_shot_id=after.shot_id,
            distance=None if gap is None else round(gap, 4), warning=warning,
        ))
    return KeyframeQCReport(
        shots=rows, pairs=pairs, morph_pair_qc=morph_qc,
        ready=len(rows) == 4 and not any(row.blocking for row in rows),
    )


def _resize(
    image: Image.Image, mask: Image.Image, box: tuple[float, float, float, float],
) -> tuple[Image.Image, Image.Image]:
    return (
        image.resize(FRAME_SIZE, Image.Resampling.LANCZOS, box=box),
        mask.resize(FRAME_SIZE, Image.Resampling.BILINEAR, box=box),
    )


def _preserves_subject(
    box: tuple[float, float, float, float], bounds: tuple[int, int, int, int],
) -> bool:
    return box[0] <= bounds[0] and box[1] <= bounds[1] and box[2] >= bounds[2] and box[3] >= bounds[3]


def _normalize_portrait(settings: Settings, content: bytes) -> tuple[Image.Image, Image.Image]:
    source = open_reference_image(content)
    if source.mode == "RGBA" and source.getchannel("A").getextrema()[0] < 240:
        raise MediaError("回传首帧需要完整背景，请从 Flow 下载不透明的画面。")
    source = source.convert("RGB")
    mask, _ = separate_subject(source, model=settings.rembg_model)
    subject = measure_subject(source, mask)
    bounds = mask.point(lambda value: 255 if value > 8 else 0).getbbox()
    if bounds is None or subject.centroid is None:
        raise MediaError("未识别到可保留的杯体，请上传饮品主体清楚的 9:16 首帧。")
    width, height = source.size
    ratio = FRAME_SIZE[0] / FRAME_SIZE[1]
    crop_w, crop_h = min(width, height * ratio), min(height, width / ratio)
    cx, cy = subject.centroid
    x0, y0, x1, y1 = bounds
    low_x, high_x = max(0.0, x1 - crop_w), min(x0, width - crop_w)
    low_y, high_y = max(0.0, y1 - crop_h), min(y0, height - crop_h)
    if low_x > high_x + 0.01 or low_y > high_y + 0.01:
        raise MediaError("这张图无法在保留完整杯体的情况下适配 9:16，请从 Flow 导出竖屏首帧。")
    left = min(max(cx * width - crop_w / 2, low_x), max(0.0, high_x))
    top = min(max(cy * height - crop_h / 2, low_y), max(0.0, high_y))
    return _resize(source, mask, (left, top, left + crop_w, top + crop_h))


def _write_png(image: Image.Image, path: Path) -> None:
    with NamedTemporaryFile(dir=path.parent, prefix=".keyframe-", suffix=".png", delete=False) as draft:
        temporary = Path(draft.name)
    try:
        image.save(temporary, "PNG")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _save_frame(
    settings: Settings, image: Image.Image, mask: Image.Image, suffix: str, *, with_outpaint: bool = False,
) -> ImportedFrame:
    measured = measure_subject(image, mask)
    if measured.centroid is None:
        raise MediaError("无法在首帧中定位杯体。")
    root = settings.coffee_storage_root / "normalized"
    root.mkdir(parents=True, exist_ok=True)
    stem = f"keyframe_{uuid4().hex}-{suffix}"
    frame_path = root / f"{stem}.png"
    mask_path = root / f"{stem}-mask.png"
    outpaint = root / f"{stem}-outpaint-mask.png"
    try:
        _write_png(image, frame_path)
        _write_png(mask, mask_path)
        if with_outpaint:
            _write_png(ImageOps.invert(mask), outpaint)
    except BaseException:
        frame_path.unlink(missing_ok=True)
        mask_path.unlink(missing_ok=True)
        outpaint.unlink(missing_ok=True)
        raise
    return ImportedFrame(
        public_url("normalized", frame_path.name), public_url("normalized", mask_path.name), measured.centroid,
        public_url("normalized", outpaint.name) if with_outpaint else None,
    )


def normalize_returned_keyframe(settings: Settings, content: bytes) -> ImportedFrame:
    return _save_frame(settings, *_normalize_portrait(settings, content), suffix="flow")


def normalize_morph_keyframe(
    settings: Settings, content: bytes, *, keyframe_id: str, product_urls: set[str],
    existing_url: str | None = None, k2_url: str | None = None,
) -> ImportedFrame:
    """Normalize scenery or a full-frame liquid without running cup segmentation."""
    source = open_reference_image(content)
    if source.mode == "RGBA" and source.getchannel("A").getextrema()[0] < 240:
        raise MediaError(f"{keyframe_id} 需要完整的不透明画面。")
    source = source.convert("RGB")
    if keyframe_id == "K2":
        sample_size = (54, 96)
        incoming = np.asarray(ImageOps.fit(source, sample_size), dtype=np.float32)
        for url in product_urls:
            try:
                reference = _read(resolve_media(settings, url))
            except MediaError:
                continue
            sample = np.asarray(ImageOps.fit(reference, sample_size), dtype=np.float32)
            if np.mean(np.abs(incoming - sample)) <= 4:
                raise MediaError("K2 需要无杯身的全画幅旋转液浪，不能使用商品参考图。")
    normalized = ImageOps.fit(source, FRAME_SIZE, method=Image.Resampling.LANCZOS)
    for url in (k2_url, existing_url):
        if not url:
            continue
        try:
            stored = _read(resolve_media(settings, url))
        except MediaError:
            continue
        if stored.size == normalized.size and ImageChops.difference(stored, normalized).getbbox() is None:
            if url == k2_url:
                raise MediaError("请以 K2 为构图参考生成同构自然景观，再上传为 K3。")
            return ImportedFrame(url)
    path = settings.coffee_storage_root / "normalized" / f"keyframe_{uuid4().hex}-{keyframe_id.lower()}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_png(normalized, path)
    return ImportedFrame(public_url("normalized", path.name))


def auto_align_keyframe_eyetrace(settings: Settings, shot: Shot, target: Position) -> ImportedFrame:
    """Reframe with source pixels and leave the entire drink inside the crop."""
    if not shot.keyframe_url:
        raise MediaError("需要先为本镜上传有效的首帧。")
    image = _read(resolve_media(settings, shot.keyframe_url))
    if image.size != FRAME_SIZE or has_border_artifact(image):
        raise MediaError("请先换用 1080 × 1920 且没有异常边缘的首帧。")
    mask = _mask_for(settings, shot, image)
    subject = measure_subject(image, mask)
    bounds = mask.point(lambda value: 255 if value > 8 else 0).getbbox()
    if subject.centroid is None or bounds is None:
        raise MediaError("未能定位杯体，无法安全自动对齐。")
    width, height = image.size
    sx, sy = subject.centroid
    for percent in range(100, 161, 2):
        zoom = percent / 100
        w, h = width / zoom, height / zoom
        left = min(max(sx * width - target[0] * w, 0.0), width - w)
        top = min(max(sy * height - target[1] * h, 0.0), height - h)
        box = (left, top, left + w, top + h)
        if not _preserves_subject(box, bounds):
            continue
        if shot.role == "cta" and (bounds[3] - top) / h > .80:
            continue
        expected = ((sx * width - left) / w, (sy * height - top) / h)
        if dist(expected, target) > ALIGNMENT_TARGET - 0.002:
            continue
        aligned, aligned_mask = _resize(image, mask, box)
        actual = measure_subject(aligned, aligned_mask).centroid
        if actual is not None and dist(actual, target) <= ALIGNMENT_TARGET:
            return _save_frame(
                settings, aligned, aligned_mask, suffix="aligned", with_outpaint=shot.keyframe_track == "track_a_pixel_lock",
            )
    raise MediaError("自动对齐会裁到杯沿或杯底。请回到 Flow 调整商品位置后重新回传。")

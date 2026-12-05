"""Build pixel-locked studio frames or an explicit cross-angle reference package."""

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from app.config import Settings
from app.media import MediaError, public_url, resolve_media
from app.pipeline.s1_asset_processor import save_image
from app.pipeline.s1_salt_lake import SALT_LAKE_SHORE
from app.pipeline.s3_prompt_compiler import compile_shot, is_salt_lake, sanitize_veo_prompt
from app.schemas import Asset, KeyframeBridgePackage, Position, Project, Role, Shot, Style

FRAME_WIDTH = 1080
FRAME_HEIGHT = 1920
FRAME_SIZE = (FRAME_WIDTH, FRAME_HEIGHT)

_BACKDROPS = {
    "fresh_healing": ((196, 186, 166), (219, 198, 163), (240, 223, 182)),
    "warm_film": ((112, 74, 54), (150, 103, 73), (226, 161, 102)),
    "flash_promo": ((126, 61, 57), (153, 92, 67), (246, 192, 121)),
    "nature_morph": ((96, 127, 106), (192, 176, 144), (235, 211, 166)),
}
_OUTPAINT_STYLE = {
    "fresh_healing": "Use oat-toned pale wood, a softly lit neutral cafe wall, and cool morning window light.",
    "warm_film": "Use warm walnut, an amber side key, and a softly receding specialty-cafe backdrop.",
    "flash_promo": "Use a deep roasted-red wall, cream-gold tabletop light, and crisp commercial separation.",
    "nature_morph": "Use directional morning window light and a quiet natural stone café surface.",
}


@dataclass(frozen=True)
class PixelLockedKeyframe:
    keyframe_url: str
    outpaint_mask_url: str
    outpaint_prompt: str
    centroid: Position


def track_a_anchor(role: Role) -> Position:
    return (0.5, 0.43) if role == "cta" else (0.5, 0.5)


def _asset_path(settings: Settings, stem: str, label: str) -> tuple[Path, str]:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,166}", stem):
        raise ValueError("首帧输出名称无效。")
    filename = f"{stem}_{label}.png"
    return settings.coffee_storage_root / "normalized" / filename, public_url("normalized", filename)


def _studio_plate(style: Style, landscape: Image.Image | None = None, *, nature_hero: bool = False) -> Image.Image:
    wall, tabletop, window = (np.asarray(color, np.float32) for color in _BACKDROPS[style])
    x = np.linspace(0, 1, FRAME_WIDTH, dtype=np.float32)[None, :]
    y = np.linspace(0, 1, FRAME_HEIGHT, dtype=np.float32)[:, None]
    horizon = (.690 if nature_hero else .604) + .007 * (x - .5)
    table_weight = np.clip((y - horizon) / (.048 if nature_hero else .026) + .5, 0, 1)
    table_weight = table_weight**2 * (3 - 2 * table_weight)
    plate = wall + table_weight[..., None] * (tabletop - wall)
    softbox = np.exp(-((x - .24) / .72)**2 - ((y - .30) / .54)**2)
    table_light = np.exp(-((x - .31) / .68)**2 - ((y - .71) / .29)**2)
    illumination = .36 * softbox * (1 - table_weight) + .43 * table_light * table_weight
    plate += illumination[..., None] * (window - plate)
    if landscape is not None:
        backdrop = ImageOps.fit(landscape, FRAME_SIZE).filter(ImageFilter.GaussianBlur(28))
        plate += (.84 * (1 - table_weight))[..., None] * (np.asarray(backdrop, dtype=np.float32) - plate)
    vignette = 9 * (x - .42)**2 + 6 * (y - .40)**2
    grain = np.random.default_rng(23).standard_normal((FRAME_HEIGHT, FRAME_WIDTH), dtype=np.float32)
    grain *= .8
    tabletop_depth = np.clip((y - horizon) / .25, 0, 1)
    grain += .8 * np.sin(140 * y + 2 * np.sin(16 * x)) * table_weight * (1 - tabletop_depth)
    return Image.fromarray(np.rint(np.clip(plate + (grain - vignette)[..., None], 0, 255)).astype(np.uint8))


def _centroid(alpha: Image.Image) -> tuple[float, float]:
    values = np.asarray(alpha, dtype=np.float32)
    weight = np.where(values > 200, values, 0)
    if not weight.any():
        weight = values
    total = float(weight.sum(dtype=np.float64))
    if not total:
        raise MediaError("这张参考图没有可用的杯身抠图，请更换主体清晰的照片。")
    x = np.dot(np.arange(alpha.width) + .5, weight.sum(axis=0)) / total
    y = np.dot(np.arange(alpha.height) + .5, weight.sum(axis=1)) / total
    return float(x), float(y)


def _position_subject(cutout: Image.Image, role: Role, *, nature_hero: bool = False) -> tuple[
    Image.Image, tuple[int, int], Position,
]:
    bounds = cutout.getchannel("A").getbbox()
    if bounds is None:
        raise MediaError("这张参考图没有可用的杯身抠图，请更换主体清晰的照片。")
    cutout = cutout.crop(bounds)
    cx, cy = _centroid(cutout.getchannel("A"))
    ax, ay = (.36, .45) if nature_hero else track_a_anchor(role)
    margin = .012 if nature_hero else .025
    height_fraction = .49 if nature_hero else .47 if role == "cta" else .53
    lower_limit = .80 if role == "cta" else .90
    scale = min(
        FRAME_HEIGHT * height_fraction / cutout.height,
        FRAME_WIDTH * .88 / cutout.width,
        FRAME_WIDTH * (ax - margin) / cx,
        FRAME_WIDTH * (1 - margin - ax) / (cutout.width - cx),
        FRAME_HEIGHT * (ay - .04) / cy,
        (FRAME_HEIGHT * (lower_limit - ay) - 1) / (cutout.height - cy),
    )
    subject = cutout.resize(
        (max(1, round(cutout.width * scale)), max(1, round(cutout.height * scale))), Image.Resampling.LANCZOS,
    )
    x, y = _centroid(subject.getchannel("A"))
    left = round(ax * FRAME_WIDTH - x)
    top = round(ay * FRAME_HEIGHT - y)
    return subject, (left, top), ((left + x) / FRAME_WIDTH, (top + y) / FRAME_HEIGHT)


def _light_wrap(subject: Image.Image, plate: Image.Image, corner: tuple[int, int]) -> Image.Image:
    """Blend the ambient plate into a two-pixel strip along the silhouette."""
    left, top = corner
    source = np.asarray(subject, dtype=np.float32).copy()
    surrounding = np.asarray(plate.crop((left, top, left + subject.width, top + subject.height)), dtype=np.float32)
    padded = Image.new("L", (subject.width + 4, subject.height + 4))
    padded.paste(subject.getchannel("A"), (2, 2))
    core = padded.filter(ImageFilter.MinFilter(5)).crop((2, 2, subject.width + 2, subject.height + 2))
    interior = np.asarray(core, dtype=np.float32)
    boundary = np.clip((source[..., 3] - interior) / 255, 0, 1)[..., None] * .12
    source[..., :3] += boundary * (surrounding - source[..., :3])
    return Image.fromarray(np.rint(source).astype(np.uint8))


def _cast_shadows(
    plate: Image.Image, subject: Image.Image, corner: tuple[int, int], *, lower_limit: float = 1,
) -> None:
    left, top = corner
    alpha = subject.getchannel("A")
    x0, _, x1, y1 = alpha.point(lambda value: 255 if value > 200 else 0).getbbox() or (0, 0, *alpha.size)
    cup_width = x1 - x0
    center_x = left + (x0 + x1) / 2
    bottom = top + y1 - 2
    bounds = (
        max(0, round(center_x - cup_width)), max(0, bottom - 44),
        min(FRAME_WIDTH, round(center_x + 1.45 * cup_width)), min(round(FRAME_HEIGHT * lower_limit), bottom + 100),
    )
    bx, by, br, bb = bounds
    x = np.arange(bx, br, dtype=np.float32)[None, :] - center_x
    y = np.arange(by, bb, dtype=np.float32)[:, None] - bottom
    contact = .43 * np.exp(-(x / max(5, cup_width * .33))**2 - (y / 10)**2)
    ambient = .25 * np.exp(-((x - cup_width * .21) / max(6, cup_width * .55))**2 - ((y - 22) / 27)**2)
    amount = (1 - (1 - contact) * (1 - ambient))[..., None]
    pixels = np.asarray(plate.crop(bounds), dtype=np.float32)
    shadow = np.array((43, 26, 18), np.float32)
    plate.paste(Image.fromarray(np.rint(pixels + amount * (shadow - pixels)).astype(np.uint8)), (bx, by))


def build_track_a_keyframe(
    settings: Settings, project: Project, shot: Shot, asset: Asset, *, stem: str, landscape_url: str | None = None,
) -> PixelLockedKeyframe:
    """Compose the original cup on a styled plate and export a protected-cup mask."""
    if not asset.cutout_url:
        raise MediaError("这张参考图尚未完成抠图，请先重新处理素材。")
    nature_hero = project.style == "nature_morph" and shot.role == "cta"
    with Image.open(resolve_media(settings, asset.cutout_url)) as source:
        subject, corner, centroid = _position_subject(source.convert("RGBA"), shot.role, nature_hero=nature_hero)
    salt_lake = is_salt_lake(project, settings.coffee_skills_root)
    if salt_lake and (shot.role == "hook" or (nature_hero and landscape_url == SALT_LAKE_SHORE)):
        location = "ledge" if nature_hero else "shop"
        with Image.open(resolve_media(settings, f"/demo/salt-lake-{location}.jpg")) as background:
            plate = background.convert("RGB")
        # Place the foot on the photographed counter even for unusually wide or short cups.
        top = round(FRAME_HEIGHT * .78) - subject.height
        centroid = (centroid[0], centroid[1] + (top - corner[1]) / FRAME_HEIGHT)
        corner = (corner[0], top)
    else:
        landscape = None
        if nature_hero and landscape_url:
            with Image.open(resolve_media(settings, landscape_url)) as background:
                landscape = background.convert("RGB")
        plate = _studio_plate(project.style, landscape, nature_hero=nature_hero)
    _cast_shadows(plate, subject, corner, lower_limit=.80 if nature_hero else 1)
    rendered = plate.convert("RGBA")
    rendered.alpha_composite(_light_wrap(subject, plate, corner), corner)
    protected = Image.new("L", FRAME_SIZE)
    protected.paste(subject.getchannel("A"), corner)
    # Keep every confidently detected cup pixel locked and preserve a soft boundary.
    mask = protected.point(lambda opacity: 255 - min(255, round(opacity * 255 / 224)))
    frame_file, frame_url = _asset_path(settings, stem, "track_a_studio")
    mask_file, mask_url = _asset_path(settings, stem, "track_a_outpaint_mask")
    old_frame = frame_file.exists()
    save_image(rendered.convert("RGB"), frame_file)
    try:
        save_image(mask, mask_file)
    except BaseException:
        if not old_frame:
            frame_file.unlink(missing_ok=True)
        raise
    prompt = (
        "Finish the surrounding vertical commercial studio set around the locked beverage. "
        "Retain the exact original cup, rim, material, markings and drink in the protected region. "
        f"{_OUTPAINT_STYLE[project.style]} Carry consistent lighting into the table contact and cast shadow."
    )
    if shot.role == "cta":
        prompt += " Keep the lower fifth as a quiet tabletop."
    if nature_hero:
        prompt = compile_shot(project, shot, settings.coffee_skills_root).compiled_keyframe_prompt + (
            "\n\nOutpaint the unprotected surroundings only. Preserve the original pixels throughout the protected cup."
        )
    return PixelLockedKeyframe(frame_url, mask_url, sanitize_veo_prompt(project, prompt, shot), centroid)


def _placeholder(settings: Settings, style: Style, shot: Shot) -> Image.Image:
    plate = _studio_plate(style)
    overlay = Image.new("RGBA", FRAME_SIZE)
    draw = ImageDraw.Draw(overlay)
    x, y = shot.eye_trace_entry
    center_x, center_y = round(x * FRAME_WIDTH), round(y * FRAME_HEIGHT)
    center_x = max(250, min(FRAME_WIDTH - 250, center_x))
    center_y = max(295, min(FRAME_HEIGHT - 295, center_y))
    radius = 200
    reticle = (250, 240, 212, 172)
    draw.ellipse((center_x-radius, center_y-radius, center_x+radius, center_y+radius), outline=reticle, width=3)
    for offset_x, offset_y in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        px, py = center_x + offset_x * 232, center_y + offset_y * 232
        draw.line(((px, py-offset_y*60), (px, py), (px-offset_x*60, py)), fill=reticle, width=5)
    draw.line((center_x - 30, center_y, center_x + 30, center_y), fill=reticle, width=3)
    draw.line((center_x, center_y - 30, center_x, center_y + 30), fill=reticle, width=3)
    try:
        font = ImageFont.truetype(str(settings.coffee_fonts_root / "NotoSerifSC.ttf"), 32)
        label = "跨视角首帧 · 等待回传"
    except OSError:
        font = ImageFont.load_default(size=30)
        label = "TRACK B / KEYFRAME PENDING"
    text_width = round(draw.textlength(label, font=font))
    draw.rounded_rectangle((45, 50, 91 + text_width, 118), radius=28, fill=(34, 25, 20, 208))
    draw.text((68, 84), label, fill=(250, 247, 242), font=font, anchor="lm")
    return Image.alpha_composite(plate.convert("RGBA"), overlay).convert("RGB")


def build_track_b_keyframe_package(
    settings: Settings, project: Project, shot: Shot, asset: Asset, *, stem: str,
) -> KeyframeBridgePackage:
    """Provide real subject references and a still prompt; the preview is only a composition guide."""
    draft = shot.model_copy(update={"reference_asset_id": asset.asset_id, "first_frame_ref": None})
    compiled = compile_shot(project, draft, settings.coffee_skills_root)
    path, preview_url = _asset_path(settings, stem, "track_b_preview")
    save_image(_placeholder(settings, project.style, draft), path)
    references = [asset.original_url or asset.raw_url]
    if asset.cutout_url and (asset.cutout_engine is None or asset.bbox is not None):
        references.append(asset.cutout_url)
    return KeyframeBridgePackage(
        reference_images=references, compiled_keyframe_prompt=compiled.compiled_keyframe_prompt,
        preview_fallback_url=preview_url,
    )

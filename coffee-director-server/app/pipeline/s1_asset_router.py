"""Describe the available views and bind each shot to a compatible reference."""

import base64
import json
import logging
import re
from dataclasses import dataclass
from io import BytesIO
from typing import Any
from urllib.request import HTTPRedirectHandler, Request, build_opener

import numpy as np
from PIL import Image
from pydantic import BaseModel, ConfigDict

from app.config import Settings
from app.media import MediaError, resolve_media
from app.schemas import Asset, AssetAngle, AssetProfile, DrinkState, KeyframeTrack, Shot, Style

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AssetRoute:
    asset_id: str
    track: KeyframeTrack
    required_angle: AssetAngle
    required_state: DrinkState
    camera_angle_override: str | None = None


class _VisionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    camera_angle: AssetAngle
    drink_state: DrinkState
    has_visible_logo: bool
    cup_geometry: str
    liquid_visual: str


class _NoRedirect(HTTPRedirectHandler):
    # Keep the configured Gemini credential on Google's API origin.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _mask_shape(asset: Asset, settings: Settings | None, mask: Image.Image | None) -> tuple[float, float]:
    """Return the aspect of the upper extension and how fully the silhouette fills its box."""
    if mask is None and settings is not None and asset.mask_url:
        try:
            with Image.open(resolve_media(settings, asset.mask_url)) as image:
                mask = image.convert("L")
        except (MediaError, OSError, ValueError):
            return 1.0, 1.0
    if mask is None:
        return 1.0, 1.0
    alpha = mask.point(lambda value: 255 if value > 200 else 0)
    bounds = alpha.getbbox()
    if bounds is None:
        return 1.0, 1.0
    core = np.asarray(alpha.crop(bounds).resize((96, 96), Image.Resampling.NEAREST)) > 0
    width_by_row = core.mean(axis=1)
    body_width = float(np.percentile(width_by_row[32:80], 65))
    upper_width = float(np.mean(width_by_row[2:26]))
    return upper_width / max(0.01, body_width), float(core.mean())


def _local_classification(asset: Asset, settings: Settings | None, mask: Image.Image | None) -> _VisionResult:
    box = asset.bbox
    aspect = asset.cup_aspect_ratio or 0.7
    angle: AssetAngle = "eye_level"
    state: DrinkState = "finished_hero"
    if box is not None:
        x, y, width, height = box
        upper, fullness = _mask_shape(asset, settings, mask)
        if height < 0.48 and width * height < 0.12:
            state = "store_scene"
        elif aspect > 1.5 and width > 0.48:
            state = "multi_cup"
        elif upper < 0.31 and height >= 0.45:
            state = "in_making"

        if 0.88 <= aspect <= 1.15 and 0.68 <= fullness <= 0.85 and upper >= 0.31:
            angle = "top_down"
        elif max(width, height) >= 0.88 and min(x, y, 1 - x - width, 1 - y - height) <= 0.02:
            angle = "closeup"
        elif 0.85 <= aspect <= 1.45 and 0.83 <= fullness <= 0.94 and state != "store_scene":
            angle = "angle_45"
    # Treat branding as present unless the merchant or an image classifier has inspected it.
    return _VisionResult(
        camera_angle=angle, drink_state=state, has_visible_logo=True,
        cup_geometry=asset.cup_geometry, liquid_visual=asset.liquid_visual,
    )


def _gemini_classification(asset: Asset, settings: Settings) -> _VisionResult | None:
    key = settings.gemini_vision_api_key
    model = (settings.gemini_vision_model or "").removeprefix("models/")
    if key is None or not re.fullmatch(r"gemini-[A-Za-z0-9_.-]+", model):
        return None
    instruction = (
        "Classify the main beverage as photographed. Choose eye_level for an approximately frontal view, angle_45 for "
        "an intermediate oblique view, top_down for an overhead view, and closeup if shot scale dominates and the "
        "view cannot be inferred. Choose finished_hero for a finished single product, in_making for ongoing preparation, "
        "multi_cup for multiple featured cups, or store_scene for a contextual environment view. Describe only observable "
        "cup proportions, material, rim, lid, and spatial order of observed liquids or ingredients in concise English. "
        "Use at most 200 characters per description. Keep markings in generic visual terms."
    )
    try:
        with Image.open(resolve_media(settings, asset.original_url or asset.raw_url)) as source:
            image = source.convert("RGB")
        image.thumbnail((768, 768), Image.Resampling.LANCZOS)
        content = BytesIO()
        image.save(content, format="JPEG", quality=88)
        request_body = {
            "contents": [{"parts": [
                {"text": instruction},
                {"inline_data": {
                    "mime_type": "image/jpeg", "data": base64.b64encode(content.getvalue()).decode("ascii"),
                }},
            ]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": _VisionResult.model_json_schema(),
                "temperature": 0,
            },
        }
        request = Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            data=json.dumps(request_body).encode(),
            headers={"Content-Type": "application/json", "x-goog-api-key": key.get_secret_value()},
            method="POST",
        )
        with build_opener(_NoRedirect()).open(request, timeout=settings.gemini_vision_timeout_sec) as response:
            received = json.loads(response.read(65_536))
        parts = received["candidates"][0]["content"]["parts"]
        result = _VisionResult.model_validate_json("".join(part.get("text", "") for part in parts))
        if not all(0 < len(text.strip()) <= 280 for text in (result.cup_geometry, result.liquid_visual)):
            return None
        return result
    except (MediaError, OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        logger.info("Gemini reference classification unavailable (%s)", type(error).__name__)
        return None


def profile_asset(asset: Asset, settings: Settings | None = None, *, mask: Image.Image | None = None) -> AssetProfile:
    """Keep confirmed classifications; fall back to measured geometry without network access."""
    previous = asset.asset_profile
    if previous and (previous.classification_source in {"manual", "gemini"} or (settings is None and mask is None)):
        classification = _VisionResult(
            camera_angle=previous.camera_angle, drink_state=previous.drink_state,
            has_visible_logo=previous.has_visible_logo, cup_geometry=previous.cup_geometry, liquid_visual=previous.liquid_visual,
        )
        classification_source = previous.classification_source
    else:
        vision = _gemini_classification(asset, settings) if settings else None
        classification = vision or _local_classification(asset, settings, mask)
        classification_source = "gemini" if vision else "heuristic"
    if asset.cup_geometry_confirmed:
        classification.cup_geometry = asset.cup_geometry
    if asset.liquid_visual_confirmed:
        classification.liquid_visual = asset.liquid_visual
    return AssetProfile(
        asset_id=asset.asset_id, **classification.model_dump(), classification_source=classification_source,
        dominant_palette=asset.dominant_palette, dominant_lab=asset.dominant_lab,
        original_url=asset.original_url or asset.raw_url, cutout_url=asset.cutout_url, mask_url=asset.mask_url,
        quality_warnings=asset.quality_warnings,
    )


def _quality(asset: Asset) -> tuple[bool, float, int, str]:
    report = asset.quality_report
    if report is None:
        return False, 0, min(asset.width, asset.height), asset.asset_id
    readable = 45 <= report.mean_brightness <= 225 and report.short_edge >= 720 and report.laplacian_variance >= 80
    return readable, report.laplacian_variance, report.short_edge, asset.asset_id


def _can_lock(asset: Asset) -> bool:
    return asset.cutout_engine is None or asset.bbox is not None


def select_subject_reference(assets: list[Asset]) -> Asset | None:
    """Use the clearest usable finished product as the project's color and identity reference."""
    heroes = [asset for asset in assets if (asset.asset_profile or profile_asset(asset)).drink_state == "finished_hero"]
    return max(heroes or assets, key=lambda asset: (_can_lock(asset), _quality(asset)), default=None)


def _angle_fit(actual: AssetAngle, required: AssetAngle, near_detail: bool) -> int:
    if actual == required:
        return 2
    return int(near_detail and {actual, required} == {"eye_level", "closeup"})


def target_asset_angle(camera_angle: str) -> AssetAngle:
    if camera_angle == "top_down_90":
        return "top_down"
    if "oblique" in camera_angle or camera_angle in {
        "over_shoulder", "first_person_pov", "eye_level_three_quarter", "angle_45_pour",
    }:
        return "angle_45"
    return "eye_level"


def route_assets_to_shots(
    assets: list[Asset],
    style_blueprint: dict[str, Any] | list[dict[str, Any]],
    shots: list[Shot],
    *,
    style: Style | None = None,
    reference_overrides: dict[str, str] | None = None,
) -> dict[str, AssetRoute]:
    """Lock a photograph only against a compatible view and beverage state."""
    blueprints = style_blueprint["shots"] if isinstance(style_blueprint, dict) else style_blueprint
    requirements = {item["role"]: item for item in blueprints}
    fallback = select_subject_reference(assets)
    if fallback is None:
        return {}
    profiles = {asset.asset_id: asset.asset_profile or profile_asset(asset) for asset in assets}
    by_id = {asset.asset_id: asset for asset in assets}
    result = {}
    for shot in shots:
        blueprint = requirements[shot.role]
        angle: AssetAngle = shot.required_angle or blueprint["required_angle"]
        state: DrinkState = shot.required_state or blueprint["required_state"]
        manual = by_id.get((reference_overrides or {}).get(shot.shot_id, ""))
        candidates = [manual] if manual else assets
        near_detail = style == "fresh_healing" and shot.role == "detail"
        if style == "nature_morph" and shot.role in {"detail_morph", "scene"}:
            result[shot.shot_id] = AssetRoute(
                fallback.asset_id, blueprint["keyframe_track"], angle, state,
            )
            continue

        compatible = [
            (angle_score, asset) for asset in candidates
            if profiles[asset.asset_id].drink_state == state and _can_lock(asset)
            and (angle_score := _angle_fit(profiles[asset.asset_id].camera_angle, angle, near_detail))
        ]
        # A finished-product opening uses the same photographed angle as the hero.
        lock_opening = (
            style == "nature_morph" and shot.role == "hook" and state == "finished_hero"
            and any(_can_lock(asset) for asset in candidates)
        )
        if lock_opening or (shot.role == "cta" and (style == "nature_morph" or len(assets) == 1)):
            reference = fallback
            if style == "nature_morph":
                usable = [asset for asset in assets if _can_lock(asset)]
                reference = manual if manual in usable else select_subject_reference(usable) or fallback
            source_angle = profiles[reference.asset_id].camera_angle
            override = None
            if source_angle != target_asset_angle(shot.camera_angle):
                override = {
                    "top_down": "top_down_90", "angle_45": "high_oblique_45",
                    "eye_level": "eye_level_front", "closeup": "closeup_reference",
                }[source_angle]
            result[shot.shot_id] = AssetRoute(reference.asset_id, "track_a_pixel_lock", angle, state, override)
            continue
        # The sole reference is reserved for the real final product and a compatible detail.
        best = None
        if compatible and (len(assets) > 1 or shot.role == "detail" or style == "nature_morph"):
            best = max(compatible, key=lambda match: (match[0], _quality(match[1])))[1]
        reference = best or manual or fallback
        result[shot.shot_id] = AssetRoute(
            reference.asset_id, "track_a_pixel_lock" if best else "track_b_recompose", angle, state,
        )
    return result

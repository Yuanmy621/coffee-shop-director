"""Prepare the liquid frame from the photographed drink's palette and the preset's macro plate."""

import re
from uuid import uuid4

from PIL import Image, ImageColor, ImageOps

from app.config import Settings
from app.media import public_url, resolve_media
from app.pipeline.s1_asset_processor import save_image
from app.schemas import Asset, Project

SALT_LAKE_SHORE = "/demo/salt-lake-shore.jpg"
_LIQUID = "/demo/salt-lake-liquid.jpg"


def prepare_salt_lake_liquid(settings: Settings, project: Project, asset: Asset, created: set[str]) -> str:
    description = " ".join((project.product_name, *project.selling_points))
    pearls = re.search(r"啵啵|波波|珍珠|\b(?:boba|pearls?)\b", description, re.I)
    if pearls and re.search(r"西瓜|\bwatermelon\b", description, re.I):
        return _LIQUID

    # Reuse only the flowing part of the macro when the brief does not call for pearls.
    with Image.open(resolve_media(settings, _LIQUID)) as plate:
        texture = plate.convert("L")
        if not pearls:
            texture = texture.crop((0, 0, texture.width, round(texture.height * .59)))
        texture = texture.resize(plate.size, Image.Resampling.LANCZOS)
    color = ImageColor.getrgb(asset.dominant_palette[0]) if asset.dominant_palette else (220, 105, 112)
    liquid = ImageOps.colorize(
        texture, black=tuple(round(channel * .36) for channel in color),
        mid=color, white=(255, 249, 242), midpoint=104,
    )
    filename = f"keyframe_{uuid4().hex}-salt-lake-liquid.png"
    url = public_url("normalized", filename)
    save_image(liquid, settings.coffee_storage_root / "normalized" / filename)
    created.add(url)
    return url

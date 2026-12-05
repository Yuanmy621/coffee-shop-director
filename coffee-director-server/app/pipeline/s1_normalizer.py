"""Compatibility imports for the original s1 thumbnail-normalization entry point."""

from .s1_asset_processor import (
    IMAGE_FORMATS,
    MAX_IMAGE_PIXELS,
    MAX_UPLOAD_BYTES,
    NORMALIZED_SIZE,
    SKILLS_ROOT,
    ImageNormalizationError,
    normalize_asset,
)

__all__ = [
    "IMAGE_FORMATS", "MAX_IMAGE_PIXELS", "MAX_UPLOAD_BYTES", "NORMALIZED_SIZE",
    "SKILLS_ROOT", "ImageNormalizationError", "normalize_asset",
]

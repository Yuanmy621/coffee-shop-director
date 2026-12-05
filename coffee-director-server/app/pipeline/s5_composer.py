"""Compatibility entrypoint for the FFmpeg export stage."""

from app.pipeline.ffmpeg_composer import compose, social_copy

__all__ = ["compose", "social_copy"]

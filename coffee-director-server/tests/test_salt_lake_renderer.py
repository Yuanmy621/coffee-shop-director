"""Regressions for local takes that use merchant frames and share the landscape cut."""

import asyncio
import shutil
from pathlib import Path

import cv2
import numpy as np
import pytest

from app.config import Settings
from app.media import run_command
from app.pipeline.s2_director import plan_storyboard
from app.runners import salt_lake_renderer as renderer
from app.runners.google_flow_runner import _package
from app.schemas import Project


def test_local_salt_lake_takes_preserve_supplied_frames_and_motion(tmp_path: Path, monkeypatch) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("Requires FFmpeg")
    settings = Settings(_env_file=None, coffee_storage_root=tmp_path, ffmpeg_bin=ffmpeg)
    folder = tmp_path / "normalized"
    folder.mkdir()
    size = (180, 320)
    monkeypatch.setattr(renderer, "FRAME_SIZE", size)
    x, y = np.meshgrid(np.arange(size[0]), np.arange(size[1]))
    frames = []
    for index in range(4):
        image = np.uint8(np.stack([
            62 + 48 * np.sin(x / 8 + index),
            100 + 48 * np.cos(y / 9 - index),
            135 + 90 * np.sin((x + y) / 18 + index),
        ], axis=-1))
        assert cv2.imwrite(str(folder / f"frame{index}.png"), image)
        frames.append(image)

    project = Project(project_id="proj_local", product_name="西瓜啵啵", style="nature_morph")
    project.shots, _ = plan_storyboard(project, settings.coffee_skills_root)
    for index, shot in enumerate(project.shots):
        shot.first_frame_ref = f"/storage/normalized/frame{index}.png"
        # Unequal fractional durations exercise cumulative frame rounding.
        shot.duration_sec = (.51, .62, .53, .57)[index]
    project.shots[1].last_frame_ref = project.shots[2].first_frame_ref
    project.shots[3].keyframe_track = "track_a_pixel_lock"
    project.shots[3].outpaint_mask_url = "/storage/normalized/mask.png"

    def render(index, package=None):
        shot = project.shots[index]
        file = tmp_path / f"shot{index}.mp4"
        package = package or _package(project, shot, "mock", settings.coffee_skills_root)
        asyncio.run(renderer.render_salt_lake(settings, project, package, file))
        decoded = asyncio.run(run_command(ffmpeg, "-v", "error", "-i", str(file),
                                          "-f", "rawvideo", "-pix_fmt", "bgr24", "pipe:1"))
        return np.frombuffer(decoded, dtype=np.uint8).reshape(-1, size[1], size[0], 3)

    hook, liquid, landscape, hero = [render(index) for index in range(4)]
    assert [len(take) for take in (hook, liquid, landscape, hero)] == [15, 19, 16, 17]

    def distance(a, b):
        return cv2.absdiff(a, b).mean()

    assert distance(hook[0], frames[0]) < 4
    assert distance(hook[-1], liquid[0]) < 4
    assert distance(liquid[0], frames[1]) < 4
    assert distance(liquid[-1], landscape[0]) < 4
    assert distance(landscape[0], frames[2]) < 4
    assert distance(landscape[0], landscape[-1]) > 7
    assert distance(hero[-1], frames[3]) < distance(hero[-1], frames[2])

    # A spatially uniform dissolve would match this midpoint blend.
    uniform = cv2.addWeighted(frames[1], .5, frames[2], .5, 0)
    assert distance(liquid[len(liquid) // 2], uniform) > 6

    opening = project.shots[0]
    flow = _package(project, opening, "flow_bridge", settings.coffee_skills_root)
    assert flow.generation_mode == "image_to_video" and flow.last_frame_url is None
    reserved = _package(project, opening, "mock", settings.coffee_skills_root)
    assert reserved.generation_mode == "first_last_frame" and reserved.last_frame_url == project.shots[1].first_frame_ref
    project.shots[1].first_frame_ref = "/storage/normalized/frame3.png"
    assert distance(render(0, reserved)[-1], frames[1]) < 4
    retake = _package(project, opening, "mock", settings.coffee_skills_root)
    assert retake.last_frame_url == project.shots[1].first_frame_ref
    assert distance(render(0, retake)[-1], frames[3]) < 4

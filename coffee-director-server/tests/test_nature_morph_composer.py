"""Cover the transition filters and sound cues used by the nature edit."""

import asyncio
from pathlib import Path

import pytest

from app.audio_catalog import audio_catalog
from app.config import Settings
from app.media import MediaError
from app.pipeline import ffmpeg_composer as composer
from app.pipeline.s3_prompt_compiler import read_skill_json
from app.schemas import AudioSettings, Project, Shot, ShotRevision, Transition

NATURE_PRESETS = ("vortex_fill_match", "first_last_shared_frame", "bokeh_rack_focus")


@pytest.mark.parametrize(("product", "provider"), [("山谷抹茶", "flow_bridge"), ("西瓜啵啵", "mock")])
def test_nature_morph_composer_presets_and_sound_bridges(monkeypatch, tmp_path: Path, product, provider):
    settings = Settings(_env_file=None, coffee_storage_root=tmp_path)
    presets = read_skill_json(settings.coffee_skills_root, "ad-transitions", "ffmpeg_presets.json")["presets"]
    project = Project(project_id="proj_nature", style="nature_morph", product_name=product)
    for order, (role, duration) in enumerate(
        zip(("hook", "detail_morph", "scene", "cta"), (4.5, 5, 5.5, 5), strict=True), start=1,
    ):
        revision = ShotRevision(
            revision=1, video_url=f"/storage/shots/shot_{order}.mp4", actual_duration_sec=6,
            provider=provider, compiled_veo_prompt="",
            generation_mode="first_last_frame" if order == 2 else "image_to_video",
            last_frame_ref="/storage/normalized/k3.png" if order == 2 else None,
            first_frame_ref=f"/storage/normalized/k{order}.png",
        )
        project.shots.append(Shot(
            shot_id=f"shot_{order}", order=order, role=role, title=role, scene_location="Sunlit landscape",
            duration_sec=duration, framing="close-up", camera_angle="eye-level",
            camera_movement="glide", movement_reason="Maintain the flow",
            eye_trace_entry=(.5, .5), eye_trace_exit=(.5, .5),
            ambience_cue="Nature ambience", primary_action="A gentle glide",
            secondary_ambient_motion="Mist", background_elements="Terraced hills",
            lighting_spec="Warm sunlight", color_mood="Foliage green",
            revision_history=[revision], active_revision=1,
            first_frame_ref=revision.first_frame_ref, last_frame_ref=revision.last_frame_ref,
            generation_mode=revision.generation_mode,
            keyframe_track="track_a_pixel_lock" if order == 4 else None,
            outpaint_mask_url="/storage/normalized/k4-mask.png" if order == 4 else None,
        ))
    project.transitions = [
        Transition(from_shot_id=f"shot_{index}", to_shot_id=f"shot_{index + 1}", preset=preset, **presets[preset])
        for index, preset in enumerate(NATURE_PRESETS, start=1)
    ]

    monkeypatch.setattr(composer, "resolve_media", lambda _settings, url: Path(url))

    async def stub_probe(_settings, source):
        streams = [{"index": 0, "codec_type": "video", "duration": "6"}]
        if source.name == "shot_3.mp4":
            streams.append({"index": 1, "codec_type": "audio", "duration": "6"})
        return {"streams": streams}

    monkeypatch.setattr(composer, "probe", stub_probe)
    if provider == "mock":
        opening = project.shots[0].revision_history[0]
        # Legacy local hooks never recorded which liquid image they used.
        with pytest.raises(MediaError, match="镜头 01.*当前关键帧不一致"):
            asyncio.run(composer._edits(settings, project))
        opening.generation_mode, opening.last_frame_ref = "first_last_frame", project.shots[1].first_frame_ref
        project.shots[1].first_frame_ref = "/storage/normalized/new-k2.png"
        project.shots[1].revision_history[0].first_frame_ref = project.shots[1].first_frame_ref
        with pytest.raises(MediaError, match="镜头 01.*当前关键帧不一致"):
            asyncio.run(composer._edits(settings, project))
        opening.last_frame_ref = project.shots[1].first_frame_ref
    edits, joins = asyncio.run(composer._edits(settings, project))
    assert [join.boundary for join in joins] == [135, 285, 450]
    assert [join.transition.ffmpeg_filter for join in joins] == [
        "xfade=transition=fade:duration=0.18", "concat=n=2:v=1:a=0", "xfade=transition=fade:duration=0.25",
    ]
    assert joins[1].duration == 0 and joins[1].transition.visual.requires_last_frame
    assert all(edit.playback_rate > 1 for edit in edits)
    assert joins[1].shared_frame_url == "/storage/normalized/k3.png"
    picture = composer._picture_filter(edits, joins)
    assert "xfade=transition=fade:duration=0.18000000" in picture
    assert "[joined1][cut2]concat=n=2:v=1:a=0" in picture
    assert "overlay=format=yuv444:enable='between(n,284,285)'" in picture
    assert "xfade=transition=fade:duration=0.25000000" in picture

    vortex, _, rack = (transition.audio_bridge for transition in project.transitions)
    assert (vortex.type, vortex.lead_sec, vortex.sfx_file) == ("j_cut", -.35, "liquid_pour.wav")
    assert (vortex.additional_cues[0].sfx_file, vortex.additional_cues[0].gain) == ("whip_whoosh.wav", .35)
    assert (rack.type, rack.native_tail_sec) == ("l_cut", .8)
    assert (rack.additional_cues[0].sfx_file, rack.additional_cues[0].lead_sec) == ("ice_clink.wav", .55)
    inputs, filters = composer._audio_inputs(settings, project, edits, joins, None)
    assert [Path(value).name for value in inputs if value.endswith(".wav")] == [
        "liquid_pour.wav", "whip_whoosh.wav", "ice_clink.wav",
    ]
    graph = ";".join(filters)
    assert graph.count("adelay=199200S:all=1") == 2
    assert "volume=0.35000,adelay=199200S:all=1" in graph
    assert "afade=t=out:st=0:d=0.80000000,adelay=720000S:all=1" in graph
    assert "adelay=746400S:all=1" in graph
    project.shots[2].revision_history[0].first_frame_ref = "/storage/normalized/other-k3.png"
    with pytest.raises(MediaError, match="当前关键帧不一致"):
        asyncio.run(composer._edits(settings, project))
    project.shots[2].first_frame_ref = project.shots[2].revision_history[0].first_frame_ref
    with pytest.raises(MediaError, match="必须共用 K3"):
        asyncio.run(composer._edits(settings, project))


def test_nature_morph_music_and_optional_title(tmp_path: Path):
    settings = Settings(_env_file=None)
    project = Project(project_id="proj_nature", style="nature_morph", product_name="山谷抹茶", promo_cta="第二杯半价")
    assert project.audio.bgm_track_id == "fresh_affogato"
    candidates = [
        track["id"] for track in audio_catalog(settings.coffee_audio_root)["bgm_catalog"]
        if "nature_morph" in track["style_tags"]
    ]
    assert candidates == ["fresh_affogato", "fresh_marshmallow", "fresh_lost_in_a_dream"]
    assert composer._render_end_card(settings, project, tmp_path) is None

    project.audio = AudioSettings(show_end_card=True, end_card_subtext="第二杯半价")
    card = composer._render_end_card(settings, project, tmp_path)
    assert card is not None
    pixels = card.read_bytes()
    project.promo_cta = ""
    project.audio.end_card_subtext = ""
    assert composer._render_end_card(settings, project, tmp_path).read_bytes() == pixels
    assert composer.NATURE_END_CARD_SECONDS == pytest.approx(2.2)

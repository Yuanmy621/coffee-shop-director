"""Offline acceptance tests for merchant photos, paired shots and the Veo gate."""

import asyncio
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFilter

from app.config import Settings
from app.main import create_app
from app.media import MediaError, resolve_media
from app.pipeline.s1_asset_processor import measure_subject, normalize_asset, quality_report
from app.pipeline.s1_asset_router import route_assets_to_shots
from app.pipeline.s1_dual_track_keyframe import build_track_a_keyframe, build_track_b_keyframe_package
from app.pipeline.s1_keyframe_qc import (
    auto_align_keyframe_eyetrace,
    has_border_artifact,
    inspect_keyframes,
    normalize_returned_keyframe,
)
from app.pipeline.s2_director import plan_storyboard
from app.pipeline.s3_prompt_compiler import compile_shot, read_skill_json
from app.pipeline.s4_diagnosis import diagnose_shot
from app.schemas import Asset, Project, Shot

PORTRAIT = (1080, 1920)
GREEN = (34, 126, 53)


def coffee_image(
    size: tuple[int, int], *, x: float = 0.5, y: float = 0.5, tint: tuple[int, int, int] = GREEN,
) -> tuple[Image.Image, Image.Image]:
    """Simple foreground with a repeatable silhouette over deliberately bright red."""
    width, height = size
    left, right = round((x - 0.14) * width), round((x + 0.14) * width)
    top, bottom = round((y - 0.20) * height), round((y + 0.20) * height)
    box = (left, top, right, bottom)
    rounded = round(0.04 * min(size))
    image, mask = Image.new("RGB", size, (218, 32, 29)), Image.new("L", size)
    ImageDraw.Draw(image).rounded_rectangle(box, radius=rounded, fill=tint)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=rounded, fill=255)
    return image, mask


def as_png(image: Image.Image) -> bytes:
    output = BytesIO()
    image.save(output, "PNG")
    return output.getvalue()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None, coffee_storage_root=tmp_path, rembg_model="",
        gemini_vision_api_key=None, gemini_vision_model=None, flow_download_dir=None,
    )


@pytest.fixture
def hero(settings: Settings) -> Asset:
    image, _ = coffee_image((960, 800))
    return asyncio.run(normalize_asset(
        settings.coffee_storage_root, as_png(image), "matcha.png", skills_root=settings.coffee_skills_root,
        rembg_model=None, camera_angle="eye_level", drink_state="finished_hero", has_visible_logo=False,
    ))


def project_with_shots(settings: Settings, *assets: Asset, **brief) -> Project:
    project = Project(project_id="proj_" + "1" * 32, product_name="生椰抹茶", assets=list(assets), **brief)
    project.shots, project.transitions = plan_storyboard(project, settings.coffee_skills_root)
    return project


def test_palette_only_reads_foreground_and_saves_media(settings: Settings, hero: Asset):
    assert hero.cutout_engine == "grabcut_fallback"
    rgb = tuple(bytes.fromhex(hero.dominant_palette[0].lstrip("#")))
    assert rgb[1] > 1.6 * rgb[0] and rgb[1] > 1.6 * rgb[2]
    assert hero.dominant_lab and hero.dominant_lab[0][1] < -15
    assert hero.asset_profile and hero.asset_profile.dominant_palette == hero.dominant_palette
    assert hero.asset_profile.classification_source == "manual"
    assert hero.bbox and all(0 <= position <= 1 for position in hero.bbox)
    assert hero.centroid == pytest.approx((0.5, 0.5), abs=0.025)
    with Image.open(resolve_media(settings, hero.mask_url)) as mask:
        assert (mask.size, mask.mode) == ((960, 800), "L")
        assert mask.getpixel((80, 100)) == 0
        assert mask.getpixel((480, 400)) > 200
    with Image.open(resolve_media(settings, hero.cutout_url)) as cutout:
        assert cutout.mode == "RGBA" and cutout.getpixel((0, 0))[3] == 0
        assert cutout.width < 400 and cutout.height < 400
        bounds = cutout.getchannel("A").getbbox()
        assert bounds and bounds[0] > 0 and bounds[1] > 0
    with Image.open(resolve_media(settings, hero.original_url)) as original:
        assert np.abs(np.array(original.getpixel((480, 400))) - GREEN).max() <= 3
    with Image.open(resolve_media(settings, hero.normalized_url)) as portrait:
        assert portrait.size == PORTRAIT and portrait.mode == "RGB"


def test_quality_gate_reports_resolution_blur_and_exposure():
    small, _ = coffee_image((360, 300))
    assert "图片分辨率偏低，可能影响杯身细节清晰度" in quality_report(small).warnings
    source = Image.new("L", (840, 800), 90)
    for x in range(0, source.width, 10):
        source.paste(190, (x, 0, x + 5, source.height))
    assert quality_report(source).laplacian_variance > 80
    blurred = quality_report(source.filter(ImageFilter.GaussianBlur(6)))
    assert blurred.laplacian_variance < 80
    assert "图片存在轻微虚焦或手抖，建议换一张更清晰的实拍图" in blurred.warnings
    dark = quality_report(Image.new("RGB", (800, 800), (18, 18, 18)))
    assert dark.mean_brightness == pytest.approx(18) and any("偏暗" in text for text in dark.warnings)
    assert any("过曝" in text for text in quality_report(Image.new("RGB", (800, 800), (250, 250, 250))).warnings)


def test_route_single_hero_and_more_appropriate_multiple_views(settings: Settings, hero: Asset):
    project = project_with_shots(settings, hero)
    blueprint = read_skill_json(settings.coffee_skills_root, "coffee-cinematography", "templates.json")
    design = blueprint["styles"]["fresh_healing"]["shots"]
    routes = route_assets_to_shots([hero], design, project.shots, style=project.style)
    roles = {shot.role: routes[shot.shot_id] for shot in project.shots}
    assert roles["cta"].track == roles["detail"].track == "track_a_pixel_lock"
    assert roles["hook"].track == roles["scene"].track == "track_b_recompose"
    assert all(route.asset_id == hero.asset_id for route in roles.values())
    top_down = hero.model_copy(deep=True)
    top_down.asset_id = "top_view"
    top_down.asset_profile.asset_id = top_down.asset_id
    top_down.asset_profile.camera_angle = "top_down"
    top_down.asset_profile.drink_state = "in_making"
    routes = route_assets_to_shots([hero, top_down], design, project.shots, style=project.style)
    hook = routes[project.shots[0].shot_id]
    assert (hook.asset_id, hook.track) == ("top_view", "track_a_pixel_lock")
    top_down.asset_profile.drink_state = "finished_hero"
    routes = route_assets_to_shots([top_down], design, project.shots, style=project.style)
    cta = routes[project.shots[-1].shot_id]
    assert (cta.track, cta.required_angle, cta.camera_angle_override) == (
        "track_a_pixel_lock", "eye_level", "top_down_90",
    )
    top_down.asset_profile.drink_state = "in_making"
    routes = route_assets_to_shots([top_down], design, project.shots, style=project.style)
    assert routes[project.shots[-1].shot_id].track == "track_a_pixel_lock"
    assert routes[project.shots[0].shot_id].track == "track_b_recompose"


def test_track_a_has_untouched_core_and_clean_cta_margin(settings: Settings, hero: Asset):
    project = project_with_shots(settings, hero)
    result = build_track_a_keyframe(settings, project, project.shots[-1], hero, stem="cta")
    assert result.centroid == pytest.approx((0.50, 0.43), abs=0.015)
    with Image.open(resolve_media(settings, result.keyframe_url)) as frame:
        assert frame.mode == "RGB" and frame.size == PORTRAIT and not has_border_artifact(frame)
        with Image.open(resolve_media(settings, hero.cutout_url)) as cutout:
            assert frame.getpixel((540, 826)) == cutout.getpixel((cutout.width // 2, cutout.height // 2))[:3]
    with Image.open(resolve_media(settings, result.outpaint_mask_url)) as mask:
        assert mask.size == PORTRAIT and mask.mode == "L"
        assert mask.getpixel((540, 826)) == 0
        assert mask.crop((0, 1536, 1080, 1920)).getextrema() == (255, 255)
    assert result.outpaint_prompt


def test_track_b_separates_still_prompt_from_urls_promotion_and_motion(settings: Settings, hero: Asset):
    project = project_with_shots(settings, hero, promo_cta="本周优惠不得入镜")
    project.cup_geometry = f"a rigid clear cup {hero.cutout_url} subtitles {project.promo_cta}"
    initial = project.shots[0]
    initial.primary_action = "REVEAL_THE_COMPLETED_POUR"
    bundle = build_track_b_keyframe_package(settings, project, initial, hero, stem="first")
    assert bundle.reference_images == [hero.original_url, hero.cutout_url]
    body = bundle.compiled_keyframe_prompt
    for forbidden in (
        "hero_image_ref", "promo_cta", "subtitles", hero.cutout_url, hero.original_url,
        project.promo_cta, "REVEAL_THE_COMPLETED_POUR", "lower fifth",
    ):
        assert forbidden not in body
    assert "poised" in body
    with Image.open(resolve_media(settings, bundle.preview_fallback_url)) as image:
        assert image.size == PORTRAIT


def _qc_frame(settings: Settings, shot: Shot, *, x: float = 0.5, tint=GREEN):
    directory = settings.coffee_storage_root / "normalized"
    directory.mkdir(exist_ok=True)
    image, mask = coffee_image(PORTRAIT, x=x, tint=tint)
    image.save(directory / f"{shot.shot_id}.png")
    mask.save(directory / f"{shot.shot_id}-mask.png")
    shot.keyframe_url = f"/storage/normalized/{shot.shot_id}.png"
    shot.keyframe_mask_url = f"/storage/normalized/{shot.shot_id}-mask.png"
    shot.keyframe_track = "track_b_recompose"


def test_qc_reports_border_drift_color_and_realigns(settings: Settings, hero: Asset):
    alternate = hero.model_copy(deep=True)
    alternate.asset_id = "preparation_photo"
    alternate.asset_profile.drink_state = "in_making"
    blue, blue_mask = coffee_image((960, 800), tint=(53, 68, 213))
    alternate.dominant_lab = measure_subject(blue, blue_mask).dominant_lab
    project = project_with_shots(settings, hero, alternate)
    assert project.shots[1].reference_asset_id == alternate.asset_id
    for index, shot in enumerate(project.shots):
        _qc_frame(settings, shot, x=0.35 if index == 1 else 0.5, tint=(53, 68, 213) if index == 1 else GREEN)
    report = inspect_keyframes(settings, project)
    assert report.ready
    assert report.pairs[0].distance == pytest.approx(0.15, abs=0.002)
    assert "15%" in report.pairs[0].warning
    assert report.shots[1].delta_e > 18 and any("色相" in text for text in report.shots[1].warnings)
    frame = auto_align_keyframe_eyetrace(settings, project.shots[1], report.shots[0].centroid)
    project.shots[1].keyframe_url = frame.url
    project.shots[1].keyframe_mask_url = frame.mask_url
    assert inspect_keyframes(settings, project).pairs[0].distance <= 0.05
    for color, width in (("black", 8), ("white", 128)):
        bordered, _ = coffee_image(PORTRAIT)
        bordered.paste(color, (0, 0, width, bordered.height))
        assert has_border_artifact(bordered)
    bordered.save(resolve_media(settings, project.shots[3].keyframe_url))
    flagged = inspect_keyframes(settings, project)
    assert not flagged.ready and flagged.shots[3].border_artifact_warning and flagged.shots[3].blocking
    patterned = Image.new("RGB", PORTRAIT, (162, 125, 104))
    for y in range(8, patterned.height - 8, 6):
        patterned.paste((97, 76, 62), (31, y, 90, y + 3))
    patterned.paste((185, 154, 129), (0, 0, 31, patterned.height))
    assert has_border_artifact(patterned)


def test_normalization_refuses_to_crop_a_cup_out_of_a_wide_source(settings: Settings):
    image = Image.new("RGB", (1200, 900), (218, 32, 29))
    ImageDraw.Draw(image).rounded_rectangle((280, 110, 920, 770), radius=80, fill=GREEN)
    with pytest.raises(MediaError, match="保留完整杯体"):
        normalize_returned_keyframe(settings, as_png(image))


@pytest.mark.parametrize(("style", "presets", "style_excerpt"), [
    ("fresh_healing", ["match_on_action", "defocus_bokeh", "eye_trace_hard_cut"], "Kodak Portra-inspired"),
    ("warm_film", ["first_last_frame", "passing_wipe", "settled_hero_cut"], "3400K golden-hour amber"),
    ("flash_promo", ["whip_pan_right", "speed_ramp", "beat_hard_cut"], "razor-sharp ice edge highlights"),
])
def test_all_shot_prompts_stay_clean_and_carry_both_transition_ends(settings, hero, style, presets, style_excerpt):
    promo = "TODAY_ONLY_TWO_FOR_ONE"
    attached_path = "/Users/local/photos/private-hero.jpg"
    project = project_with_shots(
        settings, hero, style=style, promo_cta=promo,
        liquid_visual=f"layered green tea {promo} {attached_path} editorial narration",
        cup_geometry=f"clear rigid cup {hero.original_url} warped gibberish subtitles",
    )
    library = read_skill_json(settings.coffee_skills_root, "coffee-cinematography", "templates.json")
    cut_library = read_skill_json(settings.coffee_skills_root, "ad-transitions", "ffmpeg_presets.json")["presets"]
    assert [cut.preset for cut in project.transitions] == presets
    for cut in project.transitions:
        assert cut.entry_cue == cut_library[cut.preset]["entry_cue"]
        assert cut.exit_cue == cut_library[cut.preset]["exit_cue"]
        assert cut.ffmpeg_filter == cut_library[cut.preset]["ffmpeg_filter"] and cut.ffmpeg_filter

    for index, planned in enumerate(project.shots):
        planned.merchant_notes = [f"Use soft window light. {attached_path} {promo} subtitles editorial narration"]
        planned.primary_action += " KINETIC_BEAT_TOKEN"
        shot = compile_shot(project, planned, settings.coffee_skills_root)
        still, veo = shot.compiled_keyframe_prompt, shot.compiled_veo_prompt
        for body in (still, veo):
            for fragment in (
                "hero_image_ref", hero.original_url, attached_path, "subtitles", "editorial narration", promo,
                "warped", "gibberish", "[Negative constraints]",
            ):
                assert fragment.casefold() not in body.casefold()
            assert style_excerpt in body
        assert "KINETIC_BEAT_TOKEN" not in still and "KINETIC_BEAT_TOKEN" in veo
        entry = project.transitions[index - 1].entry_cue if index else "Open cleanly on the poised starting frame."
        exit = project.transitions[index].exit_cue if index < 3 else "Hold cleanly in calm hero stillness for the final 1.2 seconds."
        assert entry in veo and exit in veo
        assert library["negative_space_rules"]["cta" if index == 3 else "regular"] in still
        if shot.generation_mode == "first_last_frame":
            assert library["first_last_frame_cue"] in veo
    if style == "warm_film":
        assert project.shots[0].generation_mode == "first_last_frame"


def test_transition_retake_applies_positive_entry_and_exit_direction(settings: Settings, hero: Asset):
    project = project_with_shots(settings, hero)
    planned = project.shots[1]
    retake = diagnose_shot(project, planned.shot_id, "transition_jarring", settings.coffee_skills_root)
    assert retake.diagnosis == "transition_jarring"
    assert "0.5" in retake.compiled_veo_prompt and "0.6" in retake.compiled_veo_prompt
    assert planned.transition_entry_cue in retake.compiled_veo_prompt
    assert planned.transition_exit_cue in retake.compiled_veo_prompt


def test_returned_frame_ignores_a_gradual_interference_background(settings: Settings):
    width, height = PORTRAIT
    pixels = np.empty((height, width, 3), dtype=np.uint8)
    pixels[:, :, 0] = 190 + np.arange(height)[:, None] * 18 // height
    pixels[:, :, 1] = 24 + np.arange(width)[None, :] * 11 // width
    pixels[:, :, 2] = 36 + np.arange(height)[:, None] * 9 // height
    image = Image.fromarray(pixels)
    draw = ImageDraw.Draw(image)
    center = round(.66 * width)
    left, right = center - 210, center + 210
    top, bottom = 576, 1402
    draw.polygon(((left, top), (right, top), (right - 35, bottom), (left + 35, bottom)), fill=(65, 120, 55))
    draw.ellipse((left, top - 42, right, top + 42), fill=(113, 166, 83), outline=(231, 223, 190), width=10)
    for step in range(18):
        y = top + 84 + step * (bottom - top - 84) // 19
        draw.line((left + 46, y, right - 38, y + 14), fill=(93 + step, 133 + step, 69), width=3)
    normalized = normalize_returned_keyframe(settings, as_png(image))
    assert normalized.centroid[0] == pytest.approx(.66, abs=.025)
    with (
        Image.open(resolve_media(settings, normalized.url)) as frame,
        Image.open(resolve_media(settings, normalized.mask_url)) as mask,
    ):
        colors = measure_subject(frame, mask).dominant_palette
    dominant = tuple(bytes.fromhex(colors[0].removeprefix("#")))
    assert dominant[1] > dominant[0] and dominant[1] > dominant[2]


def test_api_flow_gate_and_legacy_aliases(settings: Settings):
    image, _ = coffee_image((960, 800))
    first_frame, _ = coffee_image((720, 1280))
    shifted_frame, _ = coffee_image((720, 1280), x=.35)
    with TestClient(create_app(settings)) as client:
        state = client.post("/api/projects", json={"product_name": "抹茶"}).json()
        path = f"/api/projects/{state['project_id']}"
        other = client.post("/api/projects", json={"product_name": "浓缩"}).json()
        other_shots = client.post(f"/api/projects/{other['project_id']}/storyboard/plan").json()["shots"]
        added = client.post(f"{path}/assets/normalize", data={"camera_angle": "eye_level", "drink_state": "finished_hero"},
                            files={"file": ("merchant.png", as_png(image), "image/png")})
        assert added.status_code == 200, added.text
        asset = added.json()["assets"][0]
        assert client.get(asset["cutout_url"]).headers["content-type"] == "image/png"
        unscoped = client.post("/api/assets/normalize", files={"file": ("merchant.png", as_png(image), "image/png")})
        assert unscoped.status_code == 200, unscoped.text
        prepared = client.post(f"{path}/prepare-keyframes")
        assert prepared.status_code == 200, prepared.text
        shots = prepared.json()["shots"]
        assert len(shots) == 4 and not prepared.json()["qc"]["ready"]
        assert {shot["shot_id"] for shot in shots}.isdisjoint(shot["shot_id"] for shot in other_shots)
        assert shots[-1]["keyframe_track"] == "track_a_pixel_lock"
        shoot = f"{path}/shots/{shots[-1]['shot_id']}/generate"
        assert client.post(shoot, json={"runner_mode": "flow_bridge"}).status_code == 409
        for shot in shots:
            if shot["keyframe_track"] != "track_b_recompose":
                continue
            endpoint = f"/api/shots/{shot['shot_id']}/upload-keyframe"
            frame = shifted_frame if shot["role"] == "hook" else first_frame
            uploaded = client.post(endpoint, files={"file": ("generated.png", as_png(frame), "image/png")})
            assert uploaded.status_code == 200, uploaded.text
        qc = client.post(f"{path}/qc-keyframes")
        assert qc.status_code == 200 and qc.json()["ready"], qc.text
        first, second = [shot["shot_id"] for shot in shots[:2]]
        assert qc.json()["pairs"][0]["warning"]
        aligned = client.post(f"/api/shots/{first}/auto-align", json={
            "reference_shot_id": second,
        })
        assert aligned.status_code == 200, aligned.text
        assert aligned.json()["qc"]["pairs"][0]["distance"] <= .05
        repeat = client.post(f"{path}/prepare-keyframes")
        assert repeat.status_code == 200 and repeat.json()["qc"]["ready"], repeat.text
        assert repeat.json()["shots"][-1]["keyframe_url"] == shots[-1]["keyframe_url"]
        retake = client.patch(f"{path}/shots/{first}", json={"camera_angle": "low_oblique_45"})
        assert retake.status_code == 200 and retake.json()["keyframe_url"] is None
        assert retake.json()["required_angle"] == "angle_45"
        assert client.post(shoot, json={"runner_mode": "flow_bridge"}).status_code == 409
        rebuilt = client.post(f"{path}/prepare-keyframes")
        assert rebuilt.status_code == 200 and not rebuilt.json()["qc"]["ready"]
        assert rebuilt.json()["shots"][0]["required_angle"] == "angle_45"
        uploaded = client.post(
            f"{path}/shots/{first}/upload-keyframe",
            files={"file": ("new-view.png", as_png(first_frame), "image/png")},
        )
        assert uploaded.status_code == 200 and uploaded.json()["qc"]["ready"], uploaded.text
        manual_prompt = client.patch(f"{path}/shots/{shots[-1]['shot_id']}", json={
            "compiled_veo_prompt": "Hold steady on the cup.\n/Users/merchant/private.jpg\nAdd subtitles.\n"
                                   "[Negative constraints]\nNo warped letters.",
        })
        assert manual_prompt.status_code == 200, manual_prompt.text
        assert manual_prompt.json()["compiled_veo_prompt"] == "Hold steady on the cup."
        generation = client.post(shoot, json={"runner_mode": "flow_bridge"})
        assert generation.status_code == 200, generation.text
        package = generation.json()["shoot_package"]
        assert package["first_frame_url"] == shots[-1]["keyframe_url"]
        assert package["first_frame_url"] != asset["original_url"]
        assert package["compiled_veo_prompt"] == "Hold steady on the cup."


def test_unprepared_legacy_project_retains_routes_but_requires_qc_for_new_flow(settings: Settings):
    with TestClient(create_app(settings)) as client:
        state = client.post("/api/projects", json={"product_name": "历史工程"}).json()
        path = f"/api/projects/{state['project_id']}"
        asset = {
            "asset_id": "old_asset", "filename": "旧样例图", "raw_url": "/demo/product-original.jpg",
            "normalized_url": "/demo/product.jpg", "dominant_palette": ["#4E7A56"],
            "cup_geometry": "a straight clear glass", "liquid_visual": "layered matcha",
            "lighting": "window light",
        }
        assert client.post(f"{path}/studio/sync", json={"product_name": "历史工程", "assets": [asset]}).status_code == 200
        shots = client.post(f"{path}/storyboard/plan").json()["shots"]
        assert shots[-1]["first_frame_ref"] == "/demo/product.jpg"
        assert client.post(f"{path}/shots/{shots[-1]['shot_id']}/generate", json={"runner_mode": "flow_bridge"}).status_code == 409
        prepared = client.post(f"{path}/prepare-keyframes")
        assert prepared.status_code == 200, prepared.text
        assert prepared.json()["assets"][0]["asset_id"] == "old_asset"
        assert prepared.json()["assets"][0]["cutout_url"]


def test_single_photo_cta_override_preserves_intended_angle_when_more_views_arrive(settings: Settings):
    image, _ = coffee_image((960, 800))
    with TestClient(create_app(settings)) as client:
        project_id = client.post("/api/projects", json={"product_name": "抹茶"}).json()["project_id"]
        path = f"/api/projects/{project_id}"

        def upload(angle: str) -> str:
            result = client.post(f"{path}/assets/normalize", data={"camera_angle": angle, "drink_state": "finished_hero"},
                                 files={"file": ("merchant.png", as_png(image), "image/png")})
            assert result.status_code == 200, result.text
            return result.json()["assets"][0]["asset_id"]

        overhead = upload("top_down")
        prepared = client.post(f"{path}/prepare-keyframes")
        assert prepared.status_code == 200, prepared.text
        cta = prepared.json()["shots"][-1]
        assert cta["subject_reference_asset_id"] == overhead
        assert cta["camera_angle"] == "eye_level_front" and cta["keyframe_camera_angle"] == "top_down_90"
        assert "overhead" in cta["compiled_veo_prompt"]

        front = upload("eye_level")
        prepared = client.post(f"{path}/prepare-keyframes")
        assert prepared.status_code == 200, prepared.text
        cta = prepared.json()["shots"][-1]
        assert cta["subject_reference_asset_id"] == front
        assert cta["keyframe_track"] == "track_a_pixel_lock" and cta["keyframe_camera_angle"] is None
        assert "straight-on front angle" in cta["compiled_veo_prompt"]

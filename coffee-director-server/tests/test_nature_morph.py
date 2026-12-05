"""Exercise frame handoff and preserved product pixels through the Studio API."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from test_director_upgrade import PORTRAIT, as_png, coffee_image

from app.config import Settings
from app.main import create_app
from app.media import resolve_media
from app.pipeline.s1_keyframe_qc import MORPH_COLOR_WARNING, check_morph_pair_color_harmony
from app.pipeline.s1_keyframe_workflow import resolve_asset_routes
from app.pipeline.s2_director import plan_storyboard
from app.schemas import Asset, AssetProfile, Project
from app.studio_sync import StudioSync, apply_sync


def test_morph_pair_color_harmony(tmp_path: Path) -> None:
    k2, k3 = tmp_path / "k2.png", tmp_path / "k3.png"
    Image.new("RGB", (108, 192), "#328154").save(k2)
    Image.new("RGB", (108, 192), "#367C56").save(k3)
    nearby = check_morph_pair_color_harmony(k2, k3)
    assert nearby.status == "pass" and nearby.delta_e <= 15 and not nearby.warnings
    Image.new("RGB", (108, 192), "#CF342D").save(k3)
    distant = check_morph_pair_color_harmony(k2, k3)
    assert distant.status == "warning" and distant.delta_e > 15 and distant.warnings == [MORPH_COLOR_WARNING]


def test_nature_morph_routes_multiple_views_after_a_style_switch() -> None:
    settings = Settings(_env_file=None)
    assets = []
    for name, angle, state in (("pour", "angle_45", "in_making"), ("hero", "closeup", "finished_hero")):
        url = f"/storage/normalized/{name}.png"
        props = dict(asset_id=name, cup_geometry="a rigid glass", liquid_visual="green tea")
        assets.append(Asset(
            **props, filename=f"{name}.png", raw_url=url, normalized_url=url, cutout_url=url,
            dominant_palette=["#447250"], lighting="morning light",
            asset_profile=AssetProfile(
                **props, original_url=url, camera_angle=angle, drink_state=state, classification_source="manual",
            ),
        ))
    project = Project(project_id="proj_switch", product_name="抹茶", style="warm_film", assets=assets)
    project.shots, project.transitions = plan_storyboard(project, settings.coffee_skills_root)
    project.shots[1].order, project.shots[2].order = 3, 2
    apply_sync(project, StudioSync(
        product_name="抹茶", style="nature_morph", nature_morph_profile_override="berry_floral",
    ), settings)
    assert [shot.role for shot in project.shots] == ["hook", "detail_morph", "scene", "cta"]
    assert [shot.duration_sec for shot in project.shots] == [4.5, 5.0, 5.5, 5.0]
    assert "blossom valleys" in project.shots[1].compiled_last_keyframe_prompt
    routes = resolve_asset_routes(settings, project)
    assert [routes[shot.shot_id].track for shot in project.shots] == [
        "track_a_pixel_lock", "track_b_recompose", "reuse_previous_last_frame", "track_a_pixel_lock",
    ]
    assert routes[project.shots[0].shot_id].asset_id == "pour"
    assert routes[project.shots[3].shot_id].asset_id == "hero"
    project.assets[1].cutout_engine = "grabcut_fallback"
    assert resolve_asset_routes(settings, project)[project.shots[3].shot_id].asset_id == "pour"
    apply_sync(project, StudioSync(product_name="抹茶", style="fresh_healing"), settings)
    assert project.shots[1].role == "detail" and project.shots[1].compiled_last_keyframe_prompt is None
    assert all(shot.keyframe_id is None for shot in project.shots)


def test_nature_morph_frame_handoff_and_hero_lock(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None, coffee_storage_root=tmp_path, rembg_model="",
        gemini_vision_api_key=None, gemini_vision_model=None, flow_download_dir=None,
    )
    photo, _ = coffee_image((720, 1280))
    ImageDraw.Draw(photo).rectangle((338, 608, 382, 672), fill=(253, 212, 130))
    with TestClient(create_app(settings)) as client:
        project = client.post("/api/projects", json={"product_name": "生椰海盐抹茶拿铁", "style": "nature_morph"}).json()
        path = f"/api/projects/{project['project_id']}"
        assert project["audio"]["bgm_track_id"] == "fresh_affogato" and not project["audio"]["show_end_card"]
        assets = client.post(f"{path}/assets/normalize", files={"file": ("hero.png", as_png(photo), "image/png")}).json()
        cutout_url = assets["assets"][0]["cutout_url"]
        planned = client.post(f"{path}/storyboard/plan").json()
        assert [shot["duration_sec"] for shot in planned["shots"]] == [4.5, 5.0, 5.5, 5.0]
        assert planned["shots"][1]["first_frame_ref"] is None

        prepared = client.post(f"{path}/prepare-keyframes").json()
        hook, morph, scene, hero = prepared["shots"]
        assert morph["generation_mode"] == "first_last_frame" and morph["role"] == "detail_morph"
        assert morph["first_frame_package"]["keyframe_id"] == "K2"
        assert morph["first_frame_package"]["reference_images"] == []
        assert morph["last_frame_package"]["reference_keyframe_id"] == "K2"
        assert morph["last_frame_package"]["keyframe_id"] == "K3"
        assert scene["reuse_keyframe_from"] == "shot_2_last"
        assert scene["keyframe_track"] == "reuse_previous_last_frame" and scene["first_frame_url"] is None
        assert hero["keyframe_track"] == "track_a_pixel_lock"
        assert hero["keyframe_url"].endswith("_track_a_studio.png")
        assert hero["outpaint_mask_url"].endswith("_track_a_outpaint_mask.png")
        assert "Keep the lower fifth" in hero["outpaint_prompt"]
        assert hero["keyframe_centroid"] == pytest.approx([.36, .45], abs=.002)
        with Image.open(resolve_media(settings, hero["outpaint_mask_url"])) as mask:
            assert mask.size == PORTRAIT and mask.crop((0, 1536, 1080, 1920)).getextrema() == (255, 255)
            _, top, _, bottom = mask.point(lambda value: 255 if value == 0 else 0).getbbox()
            assert .46 <= (bottom - top) / PORTRAIT[1] <= .52

        def upload(shot: dict, image: Image.Image, frame_role: str = "first"):
            return client.post(
                f"{path}/shots/{shot['shot_id']}/upload-keyframe", data={"frame_role": frame_role},
                files={"file": ("frame.png", as_png(image), "image/png")},
            )

        green = Image.new("RGB", (360, 640), "#328154")
        nearby = Image.new("RGB", (360, 640), "#367C56")
        red = Image.new("RGB", (360, 640), "#CF342D")
        assert upload(morph, nearby, "last").status_code == 409
        assert upload(morph, photo).status_code == 422
        assert upload(scene, nearby).status_code == 409
        assert upload(hero, photo).status_code == 409
        shot_path = f"{path}/shots/{morph['shot_id']}"
        assert client.post(f"{shot_path}/generate", json={"runner_mode": "mock"}).status_code == 409
        first = upload(morph, green).json()["shots"][1]
        assert first["first_frame_ref"] == first["first_frame_url"]
        assert first["last_frame_package"]["reference_images"] == [first["first_frame_url"]]
        assert upload(morph, green, "last").status_code == 422
        paired = upload(morph, nearby, "last").json()
        _, middle, reused, final = paired["shots"]
        assert middle["last_frame_url"] == middle["last_frame_ref"] == reused["first_frame_url"] == reused["keyframe_url"]
        assert paired["qc"]["morph_pair_qc"] == middle["morph_pair_qc"]
        assert middle["morph_pair_qc"]["status"] == "pass"
        assert upload(morph, green).json()["shots"][1]["last_frame_url"] == middle["last_frame_url"]
        assert final["keyframe_url"] != hero["keyframe_url"]
        with (
            Image.open(resolve_media(settings, cutout_url)) as cutout,
            Image.open(resolve_media(settings, final["keyframe_url"])) as plate,
        ):
            original_mark = cutout.getpixel((cutout.width // 2, cutout.height // 2))[:3]
            assert plate.getpixel((389, 864)) == original_mark
            assert plate.getpixel((800, 640)) != plate.getpixel((800, 1730))

        warned = upload(morph, red, "last").json()
        assert warned["shots"][1]["morph_pair_qc"]["warnings"] == [MORPH_COLOR_WARNING]
        replacement = upload(morph, Image.new("RGB", (360, 640), "#3A8555")).json()
        assert replacement["shots"][1]["last_frame_url"] is None
        assert replacement["shots"][2]["first_frame_url"] is None
        assert replacement["qc"]["morph_pair_qc"] is None
        assert upload(hook, photo).status_code == 200
        assert upload(morph, nearby, "last").json()["qc"]["ready"]

        assert client.patch(shot_path, json={"order": 3}).status_code == 422
        diagnosed = client.post(f"{shot_path}/diagnose", json={"tag": "morph_abrupt"}).json()
        assert "over the middle three seconds" in diagnosed["compiled_veo_prompt"]
        assert client.post(f"{path}/shots/{hero['shot_id']}/diagnose", json={"tag": "morph_abrupt"}).status_code == 422
        shoot = client.post(f"{shot_path}/generate", json={"runner_mode": "flow_bridge"}).json()["shoot_package"]
        assert shoot["generation_mode"] == "first_last_frame"
        assert shoot["first_frame_url"] == diagnosed["first_frame_url"]
        assert shoot["last_frame_url"] == diagnosed["last_frame_url"]


def test_salt_lake_preset_sync_and_manual_flow_handoff(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, coffee_storage_root=tmp_path, rembg_model="",
                        gemini_vision_api_key=None, gemini_vision_model=None, flow_download_dir=None)
    photo, _ = coffee_image((720, 1280))
    with TestClient(create_app(settings)) as client:
        def request(method, suffix, **kwargs):
            response = client.request(method, suffix, **kwargs)
            assert response.is_success, response.text
            return response.json()

        brief = {"style": "nature_morph", "product_name": "青茶"}
        project = request("post", "/api/projects", json=brief)
        path = f"/api/projects/{project['project_id']}"
        assert not project["audio"]["show_end_card"]
        request("post", f"{path}/assets/normalize", files={"file": ("hero.png", as_png(photo), "image/png")},
                data={"drink_state": "finished_hero", "camera_angle": "closeup"})
        original = request("post", f"{path}/storyboard/plan")
        lake_brief = brief | {"nature_morph_profile_override": "watermelon_salt_lake"}
        project = request("post", f"{path}/studio/sync", json=lake_brief)
        assert project["shots"][0]["shot_id"] == original["shots"][0]["shot_id"]
        assert project["shots"][0]["title"] == "店内入杯" and project["audio"]["show_end_card"]
        request("post", f"{path}/studio/sync", json=lake_brief | {"audio": {"show_end_card": False}})
        project = request("post", f"{path}/studio/sync", json=lake_brief | {"audio": {"bgm_volume": .22}})
        assert not project["audio"]["show_end_card"] and project["audio"]["bgm_volume"] == .22
        assert request("get", path)["nature_morph_profile_override"] == "watermelon_salt_lake"
        assert request("post", "/api/projects", json=lake_brief)["audio"]["show_end_card"]

        prepared = request("post", f"{path}/prepare-keyframes")
        hook, morph, scene, hero = prepared["shots"]
        assert hook["keyframe_track"] == hero["keyframe_track"] == "track_a_pixel_lock"
        assert hook["keyframe_camera_angle"] == "closeup_reference"
        assert "S-shaped" in morph["first_frame_package"]["compiled_keyframe_prompt"]
        assert "salt lake" in morph["last_frame_package"]["compiled_keyframe_prompt"]
        shot_path = f"{path}/shots/{morph['shot_id']}"
        for frame_role, color in (("first", "#CF5565"), ("last", "#D25C68")):
            paired = request("post", f"{shot_path}/upload-keyframe", data={"frame_role": frame_role},
                             files={"file": ("frame.png", as_png(Image.new("RGB", (360, 640), color)), "image/png")})
        assert paired["qc"]["ready"]
        shoot = request("post", f"{shot_path}/generate", json={"runner_mode": "flow_bridge"})["shoot_package"]
        assert shoot["generation_mode"] == "first_last_frame"
        assert shoot["last_frame_url"] == paired["shots"][2]["first_frame_url"]
        assert shoot["last_frame_url"] != shoot["first_frame_url"]
        assert "white salt crust" in shoot["compiled_veo_prompt"]
        scene_shoot = request("post", f"{path}/shots/{scene['shot_id']}/generate",
                              json={"runner_mode": "flow_bridge"})["shoot_package"]
        assert scene_shoot["first_frame_url"] == shoot["last_frame_url"]


def test_salt_lake_default_frames_and_manual_replacements_survive_preparation(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, coffee_storage_root=tmp_path, rembg_model="",
                        gemini_vision_api_key=None, gemini_vision_model=None, flow_download_dir=None)
    with TestClient(create_app(settings)) as client:
        created = client.post("/api/projects", json={
            "style": "nature_morph", "product_name": "抹茶拿铁", "nature_morph_profile_override": "watermelon_salt_lake",
        })
        assert created.status_code == 201
        path = f"/api/projects/{created.json()['project_id']}"

        def post(route: str, **kwargs):
            response = client.post(f"{path}/{route}", **kwargs)
            assert response.is_success, response.text
            return response.json()

        # Use the photographed product from the offline Studio and the real bundled scene plates.
        photo = (settings.coffee_demo_root / "product-original.jpg").read_bytes()
        asset = post("assets/normalize", files={"file": ("商家商品.jpg", photo, "image/jpeg")},
                     data={"drink_state": "finished_hero", "camera_angle": "eye_level"})["assets"][0]
        prepared = post("prepare-keyframes")
        assert prepared["qc"]["ready"] and all(not row["blocking"] for row in prepared["qc"]["shots"])
        hook, morph, scene, hero = prepared["shots"]
        assert hook["subject_reference_asset_id"] == hero["subject_reference_asset_id"] == asset["asset_id"]
        assert morph["keyframe_source"] == scene["keyframe_source"] == "studio"
        assert morph["first_frame_ref"].startswith("/storage/normalized/")
        assert morph["last_frame_ref"] == scene["first_frame_ref"] == "/demo/salt-lake-shore.jpg"
        assert morph["last_frame_package"]["reference_images"] == [morph["first_frame_ref"]]
        for shot, background in ((hook, "shop"), (hero, "ledge")):
            with (
                Image.open(resolve_media(settings, shot["first_frame_ref"])) as picture,
                Image.open(settings.coffee_demo_root / f"salt-lake-{background}.jpg") as plate,
                Image.open(resolve_media(settings, shot["outpaint_mask_url"])) as matte,
            ):
                assert picture.size == PORTRAIT
                top = (0, 0, 1080, 96)
                assert picture.crop(top).tobytes() == plate.crop(top).tobytes()
                assert matte.getextrema() == (0, 255)
        assert post("prepare-keyframes")["shots"] == prepared["shots"]

        upload_path = f"shots/{morph['shot_id']}/upload-keyframe"
        liquid = Image.new("RGB", (360, 640), "#CF5565")
        shore = Image.new("RGB", (360, 640), "#D25C68")
        replacement = post(upload_path, data={"frame_role": "first"}, files={"file": ("liquid.png", as_png(liquid))})
        new_hook, new_morph, new_scene, new_hero = replacement["shots"]
        assert new_hook["keyframe_url"] == hook["keyframe_url"]
        assert new_morph["first_frame_url"] != morph["first_frame_url"]
        assert new_morph["keyframe_source"] == "flow"
        assert new_morph["last_frame_url"] is None and new_scene["first_frame_ref"] is None
        assert new_morph["last_frame_package"]["reference_images"] == [new_morph["first_frame_url"]]
        assert new_hero["keyframe_url"] != hero["keyframe_url"]
        assert not replacement["qc"]["ready"]
        assert post("prepare-keyframes")["shots"] == replacement["shots"]

        completed = post(upload_path, data={"frame_role": "last"}, files={"file": ("shore.png", as_png(shore))})
        _, final_morph, final_scene, final_hero = completed["shots"]
        assert completed["qc"]["ready"]
        assert final_morph["first_frame_ref"] == new_morph["first_frame_ref"]
        assert final_morph["last_frame_ref"] == final_scene["first_frame_ref"] != morph["last_frame_ref"]
        assert final_hero["keyframe_url"] != new_hero["keyframe_url"]
        assert post("prepare-keyframes")["shots"] == completed["shots"]

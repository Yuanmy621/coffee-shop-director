from pathlib import Path

import pytest

from app.pipeline.s2_director import plan_storyboard
from app.pipeline.s3_prompt_compiler import compile_shot, resolve_nature_morph_profile, sanitize_veo_prompt
from app.schemas import Asset, Project

SKILLS = Path(__file__).resolve().parents[1] / "skills"


@pytest.mark.parametrize(
    ("product_name", "expected"),
    [
        ("生椰海盐抹茶拿铁", "matcha_botanical"),
        ("桂花厚乳拿铁", "espresso_caramel"),
        ("海盐西柚气泡美式", "citrus_sparkling"),
        ("玫瑰白巧", "berry_floral"),
    ],
)
def test_nature_morph_profile_prefers_distinctive_flavors(product_name: str, expected: str):
    assert resolve_nature_morph_profile(product_name, [], ["#FFFFFF"])["id"] == expected


@pytest.mark.parametrize(
    ("color", "expected"),
    [
        ("#4C8F29", "matcha_botanical"),
        ("#B87D31", "espresso_caramel"),
        ("#38B3C7", "citrus_sparkling"),
        ("#A840B7", "berry_floral"),
        ("#E70000", "berry_floral"),
        ("#808080", "espresso_caramel"),
    ],
)
def test_nature_morph_profile_falls_back_to_dominant_hsv(color: str, expected: str):
    assert resolve_nature_morph_profile("季节特饮", [], [color, "#EEFFFF"])["id"] == expected


def test_nature_morph_profile_accepts_selling_points_and_manual_override():
    assert resolve_nature_morph_profile("季节特饮", ["玫瑰香"], ["#4C8F29"])["id"] == "berry_floral"
    assert resolve_nature_morph_profile("Greenhouse", [], ["#38B3C7"])["id"] == "citrus_sparkling"
    profile = resolve_nature_morph_profile(
        "玫瑰白巧", ["莓果香"], ["#4C8F29"], override="espresso_caramel",
    )
    assert profile["id"] == "espresso_caramel"
    assert "sandstone canyons" in profile["landscape_terrain"]


def test_nature_morph_compiles_four_pure_stills_and_video_prompts():
    hero_path = "/media/assets/nature-reference/hero.png"
    note_path = "https://static.example.com/private-cup-reference.jpg"
    promo = "仅今日限量第二杯半价"
    hero = Asset(
        asset_id="nature-reference",
        filename="hero.png",
        raw_url=hero_path,
        normalized_url="/media/assets/nature-reference/normalized.png",
        dominant_palette=["#4C8F29", "#F2EFE6"],
        cup_geometry="a straight clear cup with an embossed mark {{attachment_name}}",
        liquid_visual="a translucent green layer on visible coconut milk",
        lighting="soft daylight",
    )
    project = Project(
        project_id="proj_nature",
        product_name=f"生椰海盐抹茶拿铁 {promo} {hero_path}",
        promo_cta=promo,
        style="nature_morph",
        nature_morph_profile_override="berry_floral",
        assets=[
            hero,
            hero.model_copy(update={
                "asset_id": "alternate",
                "normalized_url": "/media/assets/alternate/normalized.png",
                "dominant_palette": ["#B87D31"],
            }),
        ],
    )
    project.shots, project.transitions = plan_storyboard(project, SKILLS)
    project.shots[1].lighting_spec = "coherent directional gold dawn light"
    for shot in project.shots:
        shot.merchant_notes = [
            f"Keep the light directional. {note_path} {promo} {{{{attachment_name}}}}",
            "Add subtitles, voiceover, editorial narration, warped props, melting cup and gibberish.",
            "Add dialogue and speech.",
            "hero_image_ref",
        ]
    shots = [compile_shot(project, shot, SKILLS) for shot in project.shots]
    assert [shot.duration_sec for shot in shots] == [4.5, 5.0, 5.5, 5.0]
    origin, morph, scene, hero_shot = shots
    assert morph.compiled_last_keyframe_prompt == scene.compiled_keyframe_prompt
    assert "filling the entire frame edge-to-edge with no cup rim visible" in morph.compiled_keyframe_prompt
    assert "matching the exact flow lines and color harmony" in scene.compiled_keyframe_prompt
    assert "blossom valleys" in scene.compiled_keyframe_prompt
    for body in (morph.compiled_keyframe_prompt, scene.compiled_keyframe_prompt):
        assert "a flowing clockwise curving flower-lined valley stream" in body
        assert "coherent directional gold dawn light" in body
    assert "left-center third" in hero_shot.compiled_keyframe_prompt
    assert "lower fifth" in hero_shot.compiled_keyframe_prompt
    assert "45-degree high-angle" in origin.compiled_keyframe_prompt
    bodies = [body for shot in shots for body in (shot.compiled_keyframe_prompt, shot.compiled_veo_prompt)]
    for body in bodies:
        assert "#4C8F29, #F2EFE6" in body
        assert "Shot in elevated commercial botanical cinema aesthetics" in body
        for forbidden in (
            "{{", "}}", "hero_image_ref", hero_path, note_path, promo, "subtitles",
            "voiceover", "editorial narration", "warped", "melting", "gibberish",
        ):
            assert forbidden.casefold() not in body.casefold()
    for shot in shots:
        assert "Diegetic ASMR Soundscape:" in shot.compiled_veo_prompt
        assert "completely free of " in shot.compiled_veo_prompt
        assert "Keep the light directional." in shot.compiled_veo_prompt
        assert sanitize_veo_prompt(project, shot.compiled_veo_prompt, shot) == shot.compiled_veo_prompt


@pytest.mark.parametrize(
    ("name", "selling_points", "override", "watermelon", "boba"),
    [
        ("西瓜啵啵", [], None, True, True),
        ("Summer drink", ["Watermelon"], None, True, False),
        ("白桃乌龙", [], "watermelon_salt_lake", False, False),
        ("燕麦拿铁", ["boba"], "watermelon_salt_lake", False, True),
    ],
)
def test_salt_lake_shot_design_uses_only_the_featured_ingredients(name, selling_points, override, watermelon, boba):
    project = Project(project_id="proj_lake", style="nature_morph", product_name=name,
                      selling_points=selling_points, nature_morph_profile_override=override)
    shots, transitions = plan_storyboard(project, SKILLS)
    assert [shot.title for shot in shots] == ["店内入杯", "液纹化盐岸", "沿岸航拍", "原杯归湖畔"]
    assert [shot.duration_sec for shot in shots] == [4.5, 5.0, 5.5, 5.0]
    assert [cut.preset for cut in transitions] == ["vortex_fill_match", "first_last_shared_frame", "bokeh_rack_focus"]
    hook, morph, aerial, hero = shots
    assert hook.required_state == "finished_hero" and "shop counter" in hook.compiled_veo_prompt
    assert "S-shaped" in morph.compiled_keyframe_prompt and "white salt" in morph.compiled_veo_prompt
    assert ("watermelon-red" in morph.compiled_keyframe_prompt) == watermelon
    assert ("boba pearls" in morph.compiled_veo_prompt) == boba
    assert morph.compiled_last_keyframe_prompt == aerial.compiled_keyframe_prompt
    assert "aerial glide" in aerial.compiled_veo_prompt and "salt-lake overlook" in hero.compiled_veo_prompt
    assert "watermelon_salt_lake" not in hero.compiled_veo_prompt

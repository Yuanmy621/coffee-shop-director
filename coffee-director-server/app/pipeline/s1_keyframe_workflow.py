"""Connect the cutout, routing and keyframe operations to project snapshots."""

import asyncio
from uuid import uuid4

from app.config import Settings
from app.media import MediaError, resolve_media
from app.pipeline.s1_asset_processor import normalize_asset
from app.pipeline.s1_asset_router import AssetRoute, route_assets_to_shots
from app.pipeline.s1_dual_track_keyframe import build_track_a_keyframe, build_track_b_keyframe_package
from app.pipeline.s1_keyframe_qc import ImportedFrame, inspect_keyframes
from app.pipeline.s1_salt_lake import SALT_LAKE_SHORE, prepare_salt_lake_liquid
from app.pipeline.s2_director import plan_storyboard, rebuild_transitions
from app.pipeline.s3_prompt_compiler import compile_shot, is_salt_lake, nature_morph_palette, read_skill_json
from app.schemas import Asset, FrameRole, KeyframePreparationResult, MorphFramePackage, Project, Shot


def asset_media_urls(asset: Asset) -> set[str]:
    return {url for url in (
        asset.raw_url, asset.original_url, asset.normalized_url, asset.alternate_normalized_url,
        asset.cutout_url, asset.mask_url,
    ) if url}


def discard_media(settings: Settings, urls: set[str]) -> None:
    root = settings.coffee_storage_root.resolve()
    for url in urls:
        try:
            path = resolve_media(settings, url)
            if path.resolve().is_relative_to(root):
                path.unlink(missing_ok=True)
                if path.parent.parent == root / "assets" and not any(path.parent.iterdir()):
                    path.parent.rmdir()
        except (OSError, MediaError):
            continue


def clear_keyframe(shot: Shot) -> Shot:
    return shot.model_copy(update={
        "keyframe_track": None, "keyframe_camera_angle": None, "subject_reference_asset_id": None, "keyframe_url": None,
        "keyframe_mask_url": None, "keyframe_bridge": None, "outpaint_mask_url": None,
        "outpaint_prompt": None, "keyframe_centroid": None, "keyframe_source": None,
        "first_frame_package": None, "last_frame_package": None, "morph_pair_qc": None,
        "first_frame_url": None, "last_frame_url": None, "compiled_last_keyframe_prompt": None,
        "keyframe_id": None, "last_frame_id": None, "reuse_keyframe_from": None,
    })


def keyframe_signature(project: Project) -> tuple:
    return (
        project.style, project.nature_morph_profile_override,
        tuple((shot.shot_id, shot.keyframe_track, shot.keyframe_url, shot.keyframe_mask_url, shot.first_frame_ref,
               shot.last_frame_ref, shot.subject_reference_asset_id) for shot in project.shots),
        tuple((pair.from_shot_id, pair.to_shot_id, pair.preset) for pair in project.transitions),
    )


async def upgrade_legacy_assets(settings: Settings, project: Project, created: set[str]) -> None:
    updated = []
    for asset in project.assets:
        if asset.cutout_url and asset.mask_url:
            updated.append(asset)
            continue
        data = await asyncio.to_thread(resolve_media(settings, asset.raw_url).read_bytes)
        profile = asset.asset_profile
        normalized = await normalize_asset(
            settings.coffee_storage_root, data, asset.filename, skills_root=settings.coffee_skills_root,
            cup_geometry=asset.cup_geometry if asset.cup_geometry_confirmed else None,
            liquid_visual=asset.liquid_visual if asset.liquid_visual_confirmed else None,
            rembg_model=settings.rembg_model,
            camera_angle=profile.camera_angle if profile and profile.classification_source == "manual" else None,
            drink_state=profile.drink_state if profile and profile.classification_source == "manual" else None,
            has_visible_logo=profile.has_visible_logo if profile and profile.classification_source == "manual" else None,
        )
        created.update(asset_media_urls(normalized))
        normalized.asset_id = asset.asset_id
        if normalized.asset_profile:
            normalized.asset_profile.asset_id = asset.asset_id
        updated.append(normalized)
    project.assets = updated


def refresh_keyframe_directions(settings: Settings, project: Project, before: dict[str, tuple] | None = None) -> None:
    rebuild_transitions(project, settings.coffee_skills_root)
    for index, shot in enumerate(project.shots):
        if before is not None and before.get(shot.shot_id) == shot.prompt_continuity():
            continue
        project.shots[index] = compile_shot(project, shot, settings.coffee_skills_root)


def resolve_asset_routes(settings: Settings, project: Project) -> dict[str, AssetRoute]:
    library = read_skill_json(settings.coffee_skills_root, "coffee-cinematography", "templates.json")
    overrides = {shot.shot_id: shot.reference_asset_id for shot in project.shots
                 if shot.reference_asset_confirmed and shot.reference_asset_id}
    return route_assets_to_shots(
        project.assets, library["styles"][project.style], project.shots,
        style=project.style, reference_overrides=overrides,
    )


def keyframe_matches_route(shot: Shot, route: AssetRoute) -> bool:
    prepared = (
        shot.keyframe_bridge is not None or shot.keyframe_url is not None
        or (shot.first_frame_package is not None and shot.last_frame_package is not None)
        or (route.track == "reuse_previous_last_frame" and shot.reuse_keyframe_from == "shot_2_last")
    )
    return (shot.keyframe_track, shot.subject_reference_asset_id, shot.keyframe_camera_angle,
            shot.required_angle, shot.required_state) == (
        route.track, route.asset_id, route.camera_angle_override, route.required_angle, route.required_state,
    ) and prepared


def _render_track_a(
    settings: Settings, project: Project, shot: Shot, asset: Asset, created: set[str], *,
    landscape_url: str | None = None,
) -> None:
    rendered = build_track_a_keyframe(
        settings, project, shot, asset, stem=f"keyframe_{uuid4().hex}", landscape_url=landscape_url,
    )
    created.update((rendered.keyframe_url, rendered.outpaint_mask_url))
    shot.keyframe_url = rendered.keyframe_url
    shot.outpaint_mask_url = rendered.outpaint_mask_url
    shot.outpaint_prompt = rendered.outpaint_prompt
    shot.keyframe_centroid = rendered.centroid
    shot.keyframe_source = "studio"


def _build_morph_packages(settings: Settings, project: Project, shot: Shot) -> None:
    library = read_skill_json(settings.coffee_skills_root, "coffee-cinematography", "templates.json")
    palette = nature_morph_palette(project, library)
    shot.first_frame_package = MorphFramePackage(
        keyframe_id="K2", compiled_keyframe_prompt=shot.compiled_keyframe_prompt, dominant_palette=palette,
    )
    shot.last_frame_package = MorphFramePackage(
        keyframe_id="K3", reference_keyframe_id="K2", compiled_keyframe_prompt=shot.compiled_last_keyframe_prompt or "",
        dominant_palette=palette, reference_images=[shot.keyframe_url] if shot.keyframe_url else [],
    )


def prepare_keyframes(settings: Settings, project: Project, created: set[str]) -> KeyframePreparationResult:
    if not project.assets:
        raise MediaError("请先上传至少一张清晰的商品参考图。")
    if len(project.shots) != 4:
        project.shots, project.transitions = plan_storyboard(project, settings.coffee_skills_root, settings.coffee_audio_root)
    routes = resolve_asset_routes(settings, project)
    assets = {asset.asset_id: asset for asset in project.assets}
    shots = []
    pending_bridges: dict[str, str] = {}
    changed = False
    salt_lake = is_salt_lake(project, settings.coffee_skills_root)
    landscape = next((shot.last_frame_url for shot in project.shots if shot.role == "detail_morph"
                      and keyframe_matches_route(shot, routes[shot.shot_id])), None)
    for shot in sorted(project.shots, key=lambda item: item.order):
        route = routes[shot.shot_id]
        if keyframe_matches_route(shot, route):
            shots.append(shot)
            continue
        changed = True
        asset = assets[route.asset_id]
        draft = clear_keyframe(shot).model_copy(update={
            "reference_asset_id": asset.asset_id, "subject_reference_asset_id": asset.asset_id,
            "required_angle": route.required_angle, "required_state": route.required_state, "keyframe_track": route.track,
            "keyframe_camera_angle": route.camera_angle_override,
        })
        if route.track == "track_a_pixel_lock":
            _render_track_a(settings, project, draft, asset, created, landscape_url=landscape)
        elif salt_lake and draft.role == "detail_morph":
            draft.keyframe_url = prepare_salt_lake_liquid(settings, project, asset, created)
            draft.keyframe_source = "studio"
            draft.last_frame_url = landscape = SALT_LAKE_SHORE
        elif draft.role != "detail_morph" and route.track == "track_b_recompose":
            pending_bridges[draft.shot_id] = f"keyframe_{uuid4().hex}"
        shots.append(draft)
    project.shots = shots
    if changed:
        refresh_keyframe_directions(settings, project)
    for shot in project.shots:
        if shot.role == "detail_morph" and not (shot.first_frame_package and shot.last_frame_package):
            _build_morph_packages(settings, project, shot)
        elif stem := pending_bridges.get(shot.shot_id):
            asset = assets[routes[shot.shot_id].asset_id]
            shot.keyframe_bridge = build_track_b_keyframe_package(settings, project, shot, asset, stem=stem)
            created.add(shot.keyframe_bridge.preview_fallback_url)
    return assess_keyframes(settings, project)


def assess_keyframes(settings: Settings, project: Project) -> KeyframePreparationResult:
    project.keyframe_qc = inspect_keyframes(settings, project)
    for shot in project.shots:
        if shot.role == "detail_morph":
            shot.morph_pair_qc = project.keyframe_qc.morph_pair_qc
    return KeyframePreparationResult(
        shots=project.shots, transitions=project.transitions, qc=project.keyframe_qc, assets=project.assets,
    )


def apply_keyframe(settings: Settings, project: Project, shot_id: str, frame: ImportedFrame, *,
                   aligned: bool = False, frame_role: FrameRole = "first",
                   created: set[str] | None = None) -> KeyframePreparationResult:
    before = {shot.shot_id: shot.prompt_continuity() for shot in project.shots}
    shot = project.shot(shot_id)
    if project.style == "nature_morph" and shot.role == "detail_morph":
        if not shot.first_frame_package or not shot.last_frame_package:
            raise MediaError("请先准备液境共生的首尾帧任务。")
        if frame_role == "last" and not shot.keyframe_url:
            raise MediaError("请先回传旋转液浪首帧 K2，再以它为参考生成 K3。")
        previous_landscape = shot.last_frame_url
        if frame_role == "first":
            shot.keyframe_url = frame.url
            shot.keyframe_source = "flow"
            shot.last_frame_url = None
            shot.last_frame_package.reference_images = [frame.url]
        else:
            shot.last_frame_url = frame.url
        hero = next((item for item in project.shots if item.role == "cta"), None)
        if hero and hero.keyframe_url and (frame_role == "last" or previous_landscape):
            reference = next(asset for asset in project.assets if asset.asset_id == hero.subject_reference_asset_id)
            _render_track_a(
                settings, project, hero, reference, created if created is not None else set(),
                landscape_url=shot.last_frame_url,
            )
        refresh_keyframe_directions(settings, project, before)
        return assess_keyframes(settings, project)
    shot.keyframe_url = frame.url
    shot.keyframe_mask_url = frame.mask_url
    shot.keyframe_centroid = frame.centroid
    shot.keyframe_source = "aligned" if aligned else "flow"
    if aligned:
        shot.outpaint_mask_url = frame.outpaint_mask_url
        if not shot.outpaint_mask_url:
            shot.outpaint_prompt = None
    refresh_keyframe_directions(settings, project, before)
    return assess_keyframes(settings, project)

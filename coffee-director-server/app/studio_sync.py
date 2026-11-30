"""Project-scoped import for the Studio's bundled demo and browser drafts."""

from pathlib import Path

from pydantic import BaseModel, Field

from .config import Settings
from .media import MediaError, resolve_media
from .pipeline.s2_director import plan_storyboard, rebuild_transitions, update_beat_recommendations
from .pipeline.s3_prompt_compiler import compile_shot, refresh_legacy_prompt
from .pipeline.s4_diagnosis import activate_revision
from .schemas import (
    Asset,
    AudioSettings,
    Brief,
    Key,
    MediaSource,
    MediaUrl,
    Note,
    Project,
    Role,
    Shot,
    ShotRevision,
    TransitionPreset,
)

MOVEMENT_PRESETS = {
    "slow_push": "motivated_push_in",
    "overhead_orbit": "micro_arc_15",
    "handheld_follow": "handheld_gentle_follow",
    "locked_macro": "locked_macro",
}
MOVEMENT_GROUPS = {
    "overhead_micro_push": "slow_push", "slow_dolly_in": "slow_push",
    "motivated_push_in": "slow_push", "crash_zoom_in": "slow_push",
    "micro_arc_15": "overhead_orbit", "handheld_gentle_follow": "handheld_follow",
    "short_motivated_follow": "handheld_follow", "first_person_walk": "handheld_follow",
    "locked_macro": "locked_macro", "locked_tripod": "locked_macro",
    "rack_focus_bokeh": "locked_macro",
}
STYLE_DIRECTION_FIELDS = {
    "title", "scene_location", "framing", "camera_angle", "camera_movement", "movement_reason",
    "primary_action", "secondary_ambient_motion", "background_elements", "lighting_spec",
    "color_mood", "ambience_cue", "pre_action_pose", "visual_hook_cue",
}


class StudioShotSeed(BaseModel):
    shot_id: Key
    role: Role
    order: int = Field(ge=1, le=4)
    duration_sec: float = Field(gt=0, le=30)
    reference_asset_id: Key | None = None
    asmr_cue: Note | None = None
    sfx_id: Key | None = None
    transition_preset: TransitionPreset | None = None
    camera_preset: Key | None = None
    director_intent: Note = ""
    compiled_veo_prompt: str | None = Field(default=None, max_length=15_000)
    video_url: MediaUrl | None = None
    actual_duration_sec: float | None = Field(default=None, gt=0)
    source: MediaSource | None = None
    active_revision: int | None = Field(default=None, ge=1)


class StudioSync(Brief):
    assets: list[Asset] | None = Field(default=None, max_length=40)
    shots: list[StudioShotSeed] | None = Field(default=None, max_length=4)
    audio: AudioSettings | None = None


def _validate_media(settings: Settings, url: str, types: set[str]) -> Path:
    media = resolve_media(settings, url)
    if media.suffix.lower() not in types:
        raise MediaError("工作室媒体类型与用途不匹配。")
    return media


def _asset_list(project: Project, assets: list[Asset], settings: Settings) -> None:
    if len({asset.asset_id for asset in assets}) != len(assets):
        raise ValueError("参考图编号必须唯一。")
    accepted = []
    for asset in assets:
        try:
            for url in (asset.raw_url, asset.normalized_url, asset.alternate_normalized_url):
                if url:
                    _validate_media(settings, url, {".jpg", ".png"})
        except MediaError:
            continue
        accepted.append(asset)
    project.assets = accepted


def _seed_preview(shot: Shot, seed: StudioShotSeed, settings: Settings) -> None:
    if not seed.video_url or not seed.actual_duration_sec or shot.revision_history or shot.pending_shoot:
        return
    try:
        path = _validate_media(settings, seed.video_url, {".mp4"})
    except MediaError:
        return
    source = "mock" if path.is_relative_to(settings.coffee_demo_root) else seed.source or "mock"
    shot.revision_history = [ShotRevision(
        revision=1, video_url=seed.video_url, actual_duration_sec=seed.actual_duration_sec, provider=source,
        compiled_veo_prompt=shot.compiled_veo_prompt, camera_angle=shot.camera_angle,
        camera_movement=shot.camera_movement, director_intent=shot.director_intent,
        reference_asset_id=shot.reference_asset_id, end_reference_asset_id=shot.end_reference_asset_id,
        first_frame_ref=shot.first_frame_ref, last_frame_ref=shot.last_frame_ref, generation_mode=shot.generation_mode,
    )]
    shot.active_revision = 1
    shot.video_url, shot.actual_duration_sec = seed.video_url, seed.actual_duration_sec
    shot.status, shot.progress = "ready", 100


def apply_sync(project: Project, payload: StudioSync, settings: Settings) -> None:
    visual_fields = set(Brief.model_fields) - {"promo_cta"}
    old_brief = project.model_dump(include=visual_fields)
    old_assets = project.assets
    for key in Brief.model_fields:
        if key in payload.model_fields_set:
            setattr(project, key, getattr(payload, key))
    if payload.audio is not None:
        project.audio = payload.audio
    if payload.assets is not None:
        _asset_list(project, payload.assets, settings)
    brief_changed = old_brief != project.model_dump(include=visual_fields) or old_assets != project.assets
    style_changed = old_brief["style"] != project.style
    seeds = payload.shots
    if seeds is None and brief_changed:
        seeds = [StudioShotSeed(
            shot_id=shot.shot_id, role=shot.role, order=shot.order, duration_sec=shot.duration_sec,
            reference_asset_id=shot.reference_asset_id,
        ) for shot in project.shots]
    if not seeds:
        update_beat_recommendations(project, settings.coffee_audio_root)
        return
    seeds = sorted(seeds, key=lambda shot: shot.order)
    if len({shot.shot_id for shot in seeds}) != len(seeds) or len({shot.order for shot in seeds}) != len(seeds):
        raise ValueError("镜头编号及排序必须唯一。")

    known = {shot.shot_id: shot for shot in project.shots}
    blueprint, _ = plan_storyboard(project, settings.coffee_skills_root, settings.coffee_audio_root)
    by_role = {shot.role: shot for shot in blueprint}
    valid_assets = {asset.asset_id for asset in project.assets}
    before_frames = {shot.shot_id: shot.prompt_continuity() for shot in project.shots}
    revised = []
    changed: set[str] = set()
    new_seeds: dict[str, StudioShotSeed] = {}
    for index, seed in enumerate(seeds, 1):
        old = known.get(seed.shot_id)
        current = old or by_role[seed.role].model_copy(update={"shot_id": seed.shot_id, "order": index})
        if style_changed and old is not None:
            direction = by_role[seed.role].model_dump(include=STYLE_DIRECTION_FIELDS)
            if old.diagnosis:
                for field in ("camera_angle", "camera_movement", "movement_reason", "lighting_spec"):
                    direction.pop(field)
            current = old.model_copy(update=direction)
        reference = seed.reference_asset_id if seed.reference_asset_id in valid_assets else None
        motion = current.camera_movement
        if seed.camera_preset and old is not None and seed.camera_preset != MOVEMENT_GROUPS.get(motion):
            motion = MOVEMENT_PRESETS.get(seed.camera_preset, motion)
        if (old is None or brief_changed or current.reference_asset_id != reference
                or current.duration_sec != seed.duration_sec or current.camera_movement != motion
                or (seed.asmr_cue is not None and seed.asmr_cue != current.asmr_cue)):
            changed.add(seed.shot_id)
        update = {
            "role": seed.role, "order": index, "duration_sec": seed.duration_sec,
            "camera_movement": motion, "reference_asset_id": reference,
        }
        if seed.asmr_cue is not None and not (old is None and seed.shot_id.startswith("demo-shot-")):
            update["asmr_cue"] = seed.asmr_cue
        for field in ("sfx_id", "transition_preset"):
            if field in seed.model_fields_set:
                update[field] = getattr(seed, field)
        if old is None and seed.director_intent and not seed.shot_id.startswith("demo-shot-"):
            update["director_intent"] = seed.director_intent
        shot = current.model_copy(update=update)
        if old is None:
            new_seeds[shot.shot_id] = seed
        elif seed.active_revision is not None and seed.active_revision != shot.active_revision:
            shot = activate_revision(shot, seed.active_revision)
        revised.append(shot)
    omitted = [shot for shot in project.shots if shot.shot_id not in {seed.shot_id for seed in seeds}]
    if any(shot.pending_shoot for shot in omitted):
        raise ValueError("请先回传待拍镜头，再替换分镜计划。")
    project.shots = revised
    rebuild_transitions(project, settings.coffee_skills_root)
    update_beat_recommendations(project, settings.coffee_audio_root)
    for index, shot in enumerate(project.shots):
        if shot.shot_id in changed or shot.prompt_continuity() != before_frames.get(shot.shot_id):
            shot = compile_shot(project, shot, settings.coffee_skills_root)
        if (seed := new_seeds.get(shot.shot_id)) is not None:
            if seed.compiled_veo_prompt and not seed.shot_id.startswith("demo-shot-"):
                shot.compiled_veo_prompt = seed.compiled_veo_prompt
            _seed_preview(shot, seed, settings)
        project.shots[index] = refresh_legacy_prompt(project, shot, settings.coffee_skills_root)

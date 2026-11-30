"""Compile a prospective repair for one shot without changing prior takes."""

from pathlib import Path

from app.pipeline.s3_prompt_compiler import compile_shot, read_skill_json, refresh_legacy_prompt
from app.schemas import DiagnosisTag, Project, Shot


def _unused_angle(project: Project, shot: Shot, vocabulary: dict) -> str:
    cycle = vocabulary["angle_cycle"]
    if len(cycle) < 2 or len(set(cycle)) != len(cycle) or set(cycle) - vocabulary["angles"].keys():
        raise ValueError("Camera vocabulary must define an ordered cycle of available angles.")
    current = cycle.index(shot.camera_angle) if shot.camera_angle in cycle else -1
    candidates = [angle for angle in cycle[current + 1:] + cycle[:current + 1] if angle != shot.camera_angle]
    used = {item.camera_angle for item in project.shots if item.shot_id != shot.shot_id}
    used.update(version.camera_angle for version in shot.revision_history)
    return next((angle for angle in candidates if angle not in used), candidates[0])


def diagnose_shot(project: Project, shot_id: str, tag: DiagnosisTag, skills_root: Path) -> Shot:
    shot = refresh_legacy_prompt(project, project.shot(shot_id), skills_root)
    rules = read_skill_json(skills_root, "veo-diagnosis-qc", "patches.json")
    patch = rules["patches"].get(tag)
    if patch is None:
        raise ValueError("该诊断没有对应的导演修正规则。")
    vocabulary = read_skill_json(skills_root, "coffee-cinematography", "camera_vocabulary.json")
    camera = _unused_angle(project, shot, vocabulary) if patch.get("rotate_to_unused_angle") else shot.camera_angle
    updated = shot.model_copy(update={
        "camera_angle": camera,
        "camera_movement": patch.get("camera_movement", shot.camera_movement),
        "movement_reason": patch.get("movement_reason", shot.movement_reason),
        "lighting_spec": patch.get("lighting_spec", shot.lighting_spec),
        "diagnosis": tag,
        "positive_patches": patch["positive"],
    })
    return compile_shot(project, updated, skills_root, vocabulary=vocabulary)


def activate_revision(shot: Shot, revision_index: int) -> Shot:
    if shot.pending_shoot is not None:
        raise ValueError("正在等待本镜回传，完成后可以切换历史版本。")
    revision = next((item for item in shot.revision_history if item.revision == revision_index), None)
    if revision is None:
        raise ValueError("找不到该镜头的历史版本。")
    return shot.model_copy(update={
        "active_revision": revision.revision,
        "video_url": revision.video_url,
        "actual_duration_sec": revision.actual_duration_sec,
        "compiled_veo_prompt": revision.compiled_veo_prompt,
        "director_intent": revision.director_intent or shot.director_intent,
        "camera_angle": revision.camera_angle or shot.camera_angle,
        "camera_movement": revision.camera_movement or shot.camera_movement,
        "reference_asset_id": revision.reference_asset_id or shot.reference_asset_id,
        "end_reference_asset_id": revision.end_reference_asset_id,
        "first_frame_ref": revision.first_frame_ref or shot.first_frame_ref,
        "last_frame_ref": revision.last_frame_ref,
        "generation_mode": revision.generation_mode or shot.generation_mode,
        "diagnosis": revision.diagnosis,
        "positive_patches": [],
        "status": "ready",
        "progress": 100,
        "error": None,
    })

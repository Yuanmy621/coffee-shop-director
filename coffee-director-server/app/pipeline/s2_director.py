"""Build the four-shot edit and resolve both sides of each cut."""

from math import ceil, dist, floor
from pathlib import Path
from typing import Any

from app.audio_catalog import bgm_record
from app.pipeline.s1_salt_lake import SALT_LAKE_SHORE
from app.pipeline.s3_prompt_compiler import (
    compile_shot,
    nature_morph_palette,
    read_skill_json,
    resolve_nature_morph_profile,
)
from app.schemas import GenerationMode, Position, Project, Shot, Transition

_ROLE_ORDER = ("hook", "detail", "scene", "cta")
NATURE_MORPH_ROLE_ORDER = ("hook", "detail_morph", "scene", "cta")


def take_frame_plan(project: Project, shot: Shot, *, local_salt_lake: bool) -> tuple[GenerationMode, str | None]:
    """The local opening actually travels from the product frame into the next liquid frame."""
    if local_salt_lake and shot.role == "hook":
        liquid = next((item.first_frame_ref for item in project.shots if item.role == "detail_morph"), None)
        return "first_last_frame", liquid
    return shot.generation_mode, shot.last_frame_ref


def _planned_durations(blueprint: list[dict[str, Any]], target_sec: float, fps: int) -> list[float]:
    reference = [shot["duration_sec"] for shot in blueprint]
    reference_total = sum(reference)
    frames = round(target_sec * fps)
    scaled = [frames * duration / reference_total for duration in reference]
    allotted = [floor(value) for value in scaled]
    priority = sorted(range(len(scaled)), key=lambda index: scaled[index] - allotted[index], reverse=True)
    for index in priority[:frames - sum(allotted)]:
        allotted[index] += 1
    return [value / fps for value in allotted]


def _bar_grid(
    project: Project, record: dict[str, Any] | None, total: int, fps: int, loop_sec: float | None = None,
) -> list[int]:
    if not record:
        return []
    anchor = record.get("beat_anchor_sec", record["hook_start_sec"])
    hook = project.audio.bgm_hook_start_sec
    if hook is None:
        hook = record["hook_start_sec"]
    bar = 60 * record.get("source_beats_per_bar", 4) / record.get("source_bpm", record["bpm"])
    phase = (anchor - hook) % bar
    duration = total / fps
    loop = min(duration, max(1 / fps, loop_sec)) if loop_sec is not None else duration
    return sorted({
        round((cycle * loop + phase + index * bar) * fps)
        for cycle in range(ceil(duration / loop))
        for index in range(ceil(loop / bar))
        if phase + index * bar < loop and cycle * loop + phase + index * bar < duration
    })


def beat_aligned_boundaries(
    project: Project, boundaries: list[int], audio_root: Path | None = None, *,
    fps: int = 30, loop_sec: float | None = None,
) -> list[int]:
    """Snap beat-marked cuts to the audible music's bar grid, keeping the edit's duration fixed."""
    if len(boundaries) < 3 or not project.audio.bgm_track_id or project.audio.bgm_volume <= 0:
        return boundaries
    record = bgm_record(project.audio.bgm_track_id, audio_root)
    if not record or not record["file_exists"]:
        return boundaries
    grid = _bar_grid(project, record, boundaries[-1], fps, loop_sec)
    beat_cuts = {(item.from_shot_id, item.to_shot_id) for item in project.transitions if item.visual.beat_sync}
    shots = sorted(project.shots, key=lambda item: item.order)
    aligned = [boundaries[0]]
    for index, authored in enumerate(boundaries[1:-1], 1):
        pair = (shots[index - 1].shot_id, shots[index].shot_id)
        if pair not in beat_cuts:
            aligned.append(authored)
            continue
        following = boundaries[index + 1]
        low = aligned[-1] + min(2 * fps, authored - boundaries[index - 1])
        high = following - min(2 * fps, following - authored)
        aligned.append(min((frame for frame in grid if low <= frame <= high),
                           key=lambda frame: abs(frame - authored), default=authored))
    return [*aligned, boundaries[-1]]


def update_beat_recommendations(project: Project, audio_root: Path | None = None, *, fps: int = 30) -> None:
    """Suggest cut points on the current music's bar grid without moving the active edit."""
    shots = sorted(project.shots, key=lambda shot: shot.order)
    if not shots:
        return
    if project.style == "nature_morph":
        for shot in shots:
            shot.beat_aligned_duration_sec = shot.duration_sec
        return
    durations = sum(shot.duration_sec for shot in shots)
    total = round(min(25, max(15, durations)) * fps)
    record = bgm_record(project.audio.bgm_track_id, audio_root) if project.audio.bgm_track_id else None
    grid = _bar_grid(project, record, total, fps)

    minimum = min(round(2 * fps), total // len(shots))
    previous, elapsed = 0, 0.0
    recommendations = {}
    for index, shot in enumerate(shots, 1):
        elapsed += shot.duration_sec
        if index == len(shots):
            cut = total
        else:
            low, high = previous + minimum, total - (len(shots) - index) * minimum
            desired = min(high, max(low, round(elapsed * total / durations)))
            cut = min((point for point in grid if low <= point <= high), key=lambda point: abs(point - desired), default=desired)
        recommendations[shot.shot_id] = (cut - previous) / fps
        previous = cut
    project.shots = [
        shot.model_copy(update={"beat_aligned_duration_sec": recommendations[shot.shot_id]})
        for shot in project.shots
    ]


def _shift_eye_trace(outgoing: Position, original: Position, current: Position) -> Position:
    x, y = (min(1.0, max(0.0, target + observed - start))
            for target, observed, start in zip(outgoing, current, original, strict=True))
    return x, y


def _rebuild(
    project: Project, library: dict[str, Any], transition_skill: dict[str, Any]
) -> list[Transition]:
    design = library["styles"][project.style]
    entries = design["transitions"]
    nature_morph = project.style == "nature_morph"
    roles = NATURE_MORPH_ROLE_ORDER if nature_morph else _ROLE_ORDER
    role_pairs = dict(zip(zip(roles[:-1], roles[1:], strict=True), entries, strict=True))
    presets = transition_skill["presets"]
    ordered = sorted(project.shots, key=lambda shot: shot.order)
    shot_directions = {shot["role"]: shot for shot in design["shots"]}
    asset_by_id = {asset.asset_id: asset for asset in project.assets}
    resolved: list[Shot] = []
    morph = next((shot for shot in ordered if shot.role == "detail_morph"), None) if nature_morph else None
    shared_frame = morph.last_frame_url if morph and morph.keyframe_url else None

    for index, shot in enumerate(ordered, start=1):
        asset = asset_by_id.get(shot.reference_asset_id)
        blueprint = shot_directions[shot.role]
        planned_entry = tuple(blueprint["eye_trace_entry"])
        planned_exit = tuple(blueprint["eye_trace_exit"])
        if nature_morph:
            first_frame = shared_frame if shot.role == "scene" else shot.keyframe_url
            entry = shot.keyframe_centroid or planned_entry
        elif shot.keyframe_track:
            entry = shot.keyframe_centroid or planned_entry
            first_frame = shot.keyframe_url
        else:
            entry = asset.eye_trace if asset else planned_entry
            first_frame = asset.normalized_url if asset else None
        update = {
            "order": index,
            "first_frame_ref": first_frame,
            "eye_trace_entry": entry,
            "eye_trace_exit": _shift_eye_trace(planned_exit, planned_entry, entry),
            "transition_entry_cue": library["initial_entry_cue"] if index == 1 else "",
        }
        if nature_morph:
            update.update(
                first_frame_url=first_frame, keyframe_url=first_frame,
                last_frame_url=shared_frame if shot.role == "detail_morph" else None,
                reuse_keyframe_from=blueprint.get("reuse_keyframe_from"),
                keyframe_id=blueprint["keyframe_id"], last_frame_id=blueprint.get("last_frame_id"),
            )
            if shot.role == "scene":
                update["keyframe_source"] = ("studio" if first_frame == SALT_LAKE_SHORE else "flow") if first_frame else None
        resolved.append(shot.model_copy(update=update))

    transitions = []
    for index, shot in enumerate(resolved):
        if index == len(resolved) - 1:
            resolved[index] = shot.model_copy(update={
                "generation_mode": shot_directions[shot.role]["generation_mode"] if nature_morph else "image_to_video",
                "last_frame_ref": shot.last_frame_url if nature_morph else None,
                "transition_exit_cue": library["final_exit_cue"],
            })
            continue

        incoming = resolved[index + 1]
        default_id = role_pairs.get((shot.role, incoming.role), {}).get("preset", "clean_hard_cut")
        preset_id = default_id if nature_morph else shot.transition_preset or default_id
        if preset_id not in presets:
            raise ValueError("该项目没有这个转场预设。")
        preset = presets[preset_id]
        cues = preset.get("alternate_cues", preset) if preset_id != default_id else preset
        eye_trace = preset["eye_trace"]
        requires_last = preset["visual"].get("requires_last_frame", False)
        last_frame = None
        exit_anchor = incoming.eye_trace_entry if eye_trace.get("lock_to_incoming") else shot.eye_trace_exit
        if nature_morph and shot.role == "detail_morph":
            last_frame = shared_frame
        elif requires_last:
            end_asset = asset_by_id.get(shot.end_reference_asset_id)
            matched_anchor = incoming.eye_trace_entry
            if shot.keyframe_track or incoming.keyframe_track:
                last_frame = incoming.keyframe_url
            elif end_asset:
                last_frame = end_asset.normalized_url
                matched_anchor = end_asset.eye_trace
            else:
                last_frame = incoming.first_frame_ref
                if shot.reference_asset_id == incoming.reference_asset_id and (
                    asset := asset_by_id.get(shot.reference_asset_id)
                ) and asset.alternate_normalized_url:
                    last_frame = asset.alternate_normalized_url
                if not last_frame:
                    last_frame = shot.first_frame_ref
                    matched_anchor = shot.eye_trace_entry
            if shot.first_frame_ref and last_frame:
                incoming = incoming.model_copy(update={
                    "first_frame_ref": last_frame,
                    "eye_trace_entry": matched_anchor,
                    "eye_trace_exit": _shift_eye_trace(incoming.eye_trace_exit, incoming.eye_trace_entry, matched_anchor),
                })
                exit_anchor = matched_anchor
            else:
                last_frame = None

        resolved[index] = shot.model_copy(update={
            "generation_mode": (
                shot_directions[shot.role]["generation_mode"] if nature_morph
                else "first_last_frame" if last_frame else "image_to_video"
            ),
            "last_frame_ref": last_frame,
            "eye_trace_exit": exit_anchor,
            "transition_exit_cue": cues["exit_cue"],
        })
        resolved[index + 1] = incoming.model_copy(update={"transition_entry_cue": cues["entry_cue"]})
        distance = dist(exit_anchor, incoming.eye_trace_entry)
        transitions.append(Transition(
            from_shot_id=shot.shot_id,
            to_shot_id=incoming.shot_id,
            preset=preset_id,
            visual=preset["visual"],
            ffmpeg_filter=preset.get("ffmpeg_filter"),
            audio_bridge=preset["audio_bridge"],
            eye_trace=eye_trace | {"distance": round(distance, 4), "matched": distance <= eye_trace["max_center_distance"]},
            entry_cue=cues["entry_cue"],
            exit_cue=cues["exit_cue"],
        ))

    project.shots = resolved
    project.transitions = transitions
    return transitions


def rebuild_transitions(project: Project, skills_root: Path) -> list[Transition]:
    """Resolve current adjacency and frame references before recompiling affected shots."""
    library = read_skill_json(skills_root, "coffee-cinematography", "templates.json")
    transition_skill = read_skill_json(skills_root, "ad-transitions", "ffmpeg_presets.json")
    return _rebuild(project, library, transition_skill)


def plan_storyboard(
    project: Project, skills_root: Path, audio_root: Path | None = None,
) -> tuple[list[Shot], list[Transition]]:
    library = read_skill_json(skills_root, "coffee-cinematography", "templates.json")
    transition_skill = read_skill_json(skills_root, "ad-transitions", "ffmpeg_presets.json")
    vocabulary = read_skill_json(skills_root, "coffee-cinematography", "camera_vocabulary.json")
    design = library["styles"][project.style]["shots"]
    if project.style == "nature_morph":
        profile = resolve_nature_morph_profile(
            project.product_name, project.selling_points, nature_morph_palette(project, library),
            override=project.nature_morph_profile_override, skills_root=skills_root,
        )
        overrides = profile.get("shot_overrides", {})
        design = [shot | overrides.get(shot["role"], {}) for shot in design]
    roles = NATURE_MORPH_ROLE_ORDER if project.style == "nature_morph" else _ROLE_ORDER
    if tuple(shot["role"] for shot in design) != roles:
        raise ValueError("镜头蓝图的角色顺序无效。")
    durations = _planned_durations(design, project.target_duration_sec, transition_skill["fps"])
    shots = []
    for position, (blueprint, duration) in enumerate(zip(design, durations, strict=True), start=1):
        asset = project.assets[(position - 1) % len(project.assets)] if project.assets else None
        template = {**blueprint}
        template["duration_sec"] = duration
        shots.append(Shot(
            shot_id=f"shot_{position}_{project.project_id.removeprefix('proj_')}",
            order=position,
            reference_asset_id=asset.asset_id if asset else None,
            first_frame_ref=asset.normalized_url if asset else None,
            director_intent=template["movement_reason"],
            **template,
        ))

    planned = project.model_copy(update={"shots": shots})
    transitions = _rebuild(planned, library, transition_skill)
    update_beat_recommendations(planned, audio_root, fps=transition_skill["fps"])
    shots = [compile_shot(planned, shot, skills_root, library=library, vocabulary=vocabulary) for shot in planned.shots]
    return shots, transitions

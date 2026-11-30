"""Fill the declarative portrait keyframe and Veo prompt templates."""

import json
import re
from pathlib import Path
from typing import Any

from app.schemas import Asset, Project, Shot

_PLACEHOLDER = re.compile(r"\{\{\s*([a-z_][a-z_0-9]*)\s*\}\}")
_ATTACHMENT_URL = re.compile(
    r"(?:https?://|file://|data:image/|/(?:api|storage|demo|static)/)[^\s，。！？；、]+", re.IGNORECASE,
)
_LEGACY_HEADINGS = ("Cinematography", "Subject", "Action", "Context", "Style & Ambiance", "Audio")
_LEGACY_DIRECTION = re.compile(r"^\[([^\]]+)\]\s*$")


def read_skill_json(skills_root: Path, directory: str, filename: str) -> dict[str, Any]:
    path = skills_root / directory / filename
    try:
        rules = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"Cannot load the skill file {directory}/{filename}: {error}") from error
    if not isinstance(rules, dict):
        raise ValueError(f"{directory}/{filename} must contain a JSON object")
    return rules


def render_template(template: str, values: dict[str, str]) -> str:
    keys = set(_PLACEHOLDER.findall(template))
    if missing := keys - values.keys():
        raise ValueError(f"Missing template values: {', '.join(sorted(missing))}")
    check = _PLACEHOLDER.sub("", template)
    if "{{" in check or "}}" in check:
        raise ValueError("Malformed placeholder in the cinematography skill")
    return _PLACEHOLDER.sub(lambda match: values[match[1]], template)


def merchant_values(
    project: Project, asset: Asset | None, library: dict[str, Any]
) -> dict[str, str]:
    defaults = library["defaults"]
    palette = (asset.dominant_palette if asset else None) or defaults["dominant_palette"]
    return {
        "product_name": project.product_name,
        "cup_geometry": project.cup_geometry or (asset.cup_geometry if asset else None) or defaults["cup_geometry"],
        "liquid_visual": project.liquid_visual or (asset.liquid_visual if asset else None) or defaults["liquid_visual"],
        "dominant_palette": ", ".join(palette),
        "store_vibe": project.store_vibe or defaults["store_vibe"],
    }


def visual_hook_for(
    project: Project, liquid_visual: str, fallback: str, library: dict[str, Any]
) -> str:
    """Translate claims into filmable texture without passing the original advertising wording through."""
    def translate(descriptions: list[str]) -> list[str]:
        cues: list[str] = []
        for description in descriptions:
            normalized = description.casefold()
            for rule in library["visual_hook_rules"]:
                if any(term.casefold() in normalized for term in rule["terms"]):
                    if rule["cue"] not in cues:
                        cues.append(rule["cue"])
                    break
            if len(cues) == 2:
                break
        return cues

    cues = translate(project.selling_points) or translate([project.product_name, liquid_visual])
    return " and ".join(cues) or fallback


def _anchor(coordinates: tuple[float, float]) -> str:
    x, y = coordinates
    return f"{x:.0%} across and {y:.0%} down the portrait frame"


def _sentences(entries: list[str], project: Project, shot: Shot) -> list[str]:
    media_urls = {
        value for value in (
            project.promo_cta.strip(), shot.first_frame_ref, shot.last_frame_ref,
            *(url for asset in project.assets for url in (
                asset.raw_url, asset.normalized_url, asset.alternate_normalized_url,
            )),
        ) if value
    }
    asset_ids = {asset.asset_id for asset in project.assets}
    asset_ids.update(reference for reference in (shot.reference_asset_id, shot.end_reference_asset_id) if reference)
    private_ids = [asset_id for asset_id in asset_ids if len(asset_id) > 2 or not asset_id.isalpha()]
    literals = sorted(media_urls, key=len, reverse=True)
    cleaned = []
    for entry in entries:
        for value in literals:
            entry = entry.replace(value, "")
        for asset_id in private_ids:
            entry = re.sub(rf"(?<![A-Za-z0-9_-]){re.escape(asset_id)}(?![A-Za-z0-9_-])", "", entry)
        paragraphs = []
        for line in entry.splitlines():
            heading = _LEGACY_DIRECTION.fullmatch(line.strip())
            if heading and heading[1].casefold().startswith("negative"):
                break
            if not heading:
                paragraphs.append(line)
        direction = " ".join(_ATTACHMENT_URL.sub("", " ".join(paragraphs)).split()).strip(" .,;:")
        if direction:
            cleaned.append(_sentence(direction))
    return list(dict.fromkeys(cleaned))


def _sentence(value: str) -> str:
    value = value.strip()
    if not value or value.endswith((".", "!", "?", "。", "！", "？")):
        return value
    return f"{value}."


def compile_shot(
    project: Project,
    shot: Shot,
    skills_root: Path,
    *,
    library: dict[str, Any] | None = None,
    vocabulary: dict[str, Any] | None = None,
) -> Shot:
    if library is None:
        library = read_skill_json(skills_root, "coffee-cinematography", "templates.json")
    if vocabulary is None:
        vocabulary = read_skill_json(skills_root, "coffee-cinematography", "camera_vocabulary.json")
    asset = next(
        (item for item in project.assets if shot.first_frame_ref and
         shot.first_frame_ref in {item.normalized_url, item.alternate_normalized_url}),
        next((item for item in project.assets if item.asset_id == shot.reference_asset_id), None),
    )
    fields = merchant_values(project, asset, library)
    design = library["styles"][project.style]
    blueprint = next(item for item in design["shots"] if item["role"] == shot.role)
    pre_action_pose = shot.pre_action_pose or blueprint["pre_action_pose"]
    visual_hook_cue = visual_hook_for(project, fields["liquid_visual"], blueprint["visual_hook_cue"], library)
    try:
        fields |= {
            "shot_size": vocabulary["framing"][shot.framing],
            "camera_angle": vocabulary["angles"][shot.camera_angle],
            "camera_movement_veo": vocabulary["movements"][shot.camera_movement],
        }
    except KeyError as error:
        raise ValueError(f"Unknown framing, angle or movement in the camera vocabulary: {error}") from error
    fields |= {
        "pre_action_pose": pre_action_pose.strip().rstrip("."),
        "visual_hook_cue": visual_hook_cue,
        "primary_action": shot.primary_action.strip().rstrip("."),
        "secondary_ambient_motion": _sentence(shot.secondary_ambient_motion),
        "background_elements": shot.background_elements,
        "lighting_spec": shot.lighting_spec,
        "color_mood": shot.color_mood,
        "eye_trace_anchor": _anchor(shot.eye_trace_entry),
        "eye_trace_exit_anchor": _anchor(shot.eye_trace_exit),
        "negative_space_rule": library["negative_space_rules"]["cta" if shot.role == "cta" else "regular"],
        "transition_entry_cue": _sentence(shot.transition_entry_cue or library["initial_entry_cue"]),
        "transition_exit_cue": _sentence(shot.transition_exit_cue or library["final_exit_cue"]),
        "first_last_frame_continuity": (
            f"{library['first_last_frame_cue']} " if shot.generation_mode == "first_last_frame" else ""
        ),
        "asmr_cue": shot.asmr_cue or blueprint["asmr_cue"],
        "ambience_cue": shot.ambience_cue,
    }
    keyframe = render_template(design["keyframe_template"], fields)
    veo = [render_template(design["veo_shot_template"], fields)]
    directions = (
        ("Follow the merchant's direction for this take.", shot.merchant_notes),
        ("Carry these refinements through the take.", shot.positive_patches),
    )
    for lead, notes in directions:
        entries = _sentences(notes, project, shot)
        if entries:
            veo.append(" ".join([lead, *entries]))
    return shot.model_copy(update={
        "pre_action_pose": pre_action_pose,
        "visual_hook_cue": visual_hook_cue,
        "compiled_keyframe_prompt": keyframe,
        "compiled_veo_prompt": "\n\n".join(veo),
    })


def is_legacy_generated_prompt(prompt: str) -> bool:
    """Recognize older generated section layouts without reclassifying free-form prompts."""
    lines = prompt.lstrip().splitlines()
    return len(lines) >= len(_LEGACY_HEADINGS) and all(
        line.startswith(f"[{heading}] ") for heading, line in zip(_LEGACY_HEADINGS, lines, strict=False)
    )


def refresh_legacy_prompt(project: Project, shot: Shot, skills_root: Path) -> Shot:
    """Migrate generated bodies, retaining merchant directions and past revision text."""
    if not is_legacy_generated_prompt(shot.compiled_veo_prompt):
        return shot
    notes = list(shot.merchant_notes)
    direction = None
    for line in shot.compiled_veo_prompt.lstrip().splitlines()[len(_LEGACY_HEADINGS):]:
        text = line.strip()
        if heading := _LEGACY_DIRECTION.fullmatch(text):
            direction = heading[1]
        elif text and direction in {None, "Merchant direction"} and text not in notes:
            notes.append(text)
    updated = shot.model_copy(update={"merchant_notes": notes[-12:]})
    return compile_shot(project, updated, skills_root)

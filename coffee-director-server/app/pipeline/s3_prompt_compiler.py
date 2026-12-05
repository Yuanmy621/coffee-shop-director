"""Fill the declarative portrait keyframe and Veo prompt templates."""

import json
import re
from colorsys import rgb_to_hsv
from pathlib import Path
from typing import Any

from app.schemas import Asset, Project, Shot

_PLACEHOLDER = re.compile(r"\{\{\s*([a-z_][a-z_0-9]*)\s*\}\}")
_ATTACHMENT_PATH = re.compile(
    r"(?:\b(?:https?|file|blob):/{0,3}|data:image/|(?<![\w:/])(?:[A-Za-z]:\\|\\\\|[.~]{1,2}/|/))"
    r"[^\s\"'<>，。！？；、]+"
    r"|(?<![\w.])(?:[\w.-]+[/\\])*[\w.-]+\.(?:png|jpe?g|webp|heic|gif|mp4|mov|wav)\b",
    re.IGNORECASE,
)
_NEGATIVE_BLOCK = re.compile(r"\[\s*negative[^\]\n]*\]|^\s*negative (?:constraints|prompt)\s*:", re.I | re.M)
_FORBIDDEN_DIRECTION = re.compile(
    r"\b(?:hero[-_ ]image[-_ ]ref|promo[-_ ]cta|subtitles?|captions?|editorial[\s_-]+narration"
    r"|narration|voice[-_ ]?overs?|speech|dialogue|warped|melting|gibberish)\b|不要变形|不要乱码|字幕|旁白|口播|配音",
    re.IGNORECASE,
)
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])(?=[ \t])|(?<=[。！？])")
_LEGACY_HEADINGS = ("Cinematography", "Subject", "Action", "Context", "Style & Ambiance", "Audio")
_LEGACY_DIRECTION = re.compile(r"^\[([^\]]+)\]\s*$")
_ASMR_SENTENCE = (
    "Pure tactile foley with clean acoustic space for instrumental background music, "
    "completely free of human speech or voiceover."
)
_SPEECH_FREE = re.compile(r"\bcompletely free of (?:human )?speech\b", re.IGNORECASE)
_NATURE_PROFILE_PRIORITY = ("watermelon_salt_lake", "matcha_botanical", "berry_floral", "citrus_sparkling", "espresso_caramel")
_NATURE_FIELDS = (
    "liquid_vortex_texture", "landscape_terrain", "landscape_geometry_motif",
    "foreground_ledge", "nature_ambience_sfx", "cup_placement_side",
)


def read_skill_json(skills_root: Path, directory: str, filename: str) -> dict[str, Any]:
    path = skills_root / directory / filename
    try:
        rules = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"Cannot load the skill file {directory}/{filename}: {error}") from error
    if not isinstance(rules, dict):
        raise ValueError(f"{directory}/{filename} must contain a JSON object")
    return rules


def _has_keyword(description: str, keywords: list[str]) -> bool:
    terms = (
        rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])" if term.isascii() else re.escape(term)
        for term in keywords
    )
    return re.search("|".join(terms), description, re.IGNORECASE) is not None


def resolve_nature_morph_profile(
    product_name: str,
    selling_points: list[str],
    dominant_palette: list[str],
    *,
    override: str | None = None,
    skills_root: Path | None = None,
) -> dict[str, Any]:
    """Match the named flavor first and the dominant uploaded color second."""
    root = skills_root or Path(__file__).resolve().parents[2] / "skills"
    mappings = read_skill_json(root, "coffee-cinematography", "nature_morph_mappings.json")
    descriptions = (product_name, " ".join(selling_points))

    def resolved(key: str) -> dict[str, Any]:
        profile = mappings[key] | {"id": key}
        for cue in profile.get("texture_cues", []):
            if any(_has_keyword(text, cue["keywords"]) for text in descriptions):
                profile["liquid_vortex_texture"] += ", " + cue["text"]
        return profile

    if override is not None:
        if override not in mappings:
            raise ValueError(f"Unknown nature morph profile: {override}")
        return resolved(override)

    for description in descriptions:
        for key in _NATURE_PROFILE_PRIORITY:
            if _has_keyword(description, mappings[key]["keywords"]):
                return resolved(key)

    key = "espresso_caramel"
    if dominant_palette and re.fullmatch(r"#[a-fA-F0-9]{6}", dominant_palette[0]):
        rgb = tuple(int(dominant_palette[0][offset:offset + 2], 16) / 255 for offset in (1, 3, 5))
        hue, saturation, _ = rgb_to_hsv(*rgb)
        if saturation:
            degrees = hue * 360

            def hue_distance(profile_key: str) -> float:
                low, high = mappings[profile_key]["hue_range"]
                if low <= degrees <= high:
                    return 0.0
                return min(abs((degrees - bound + 180) % 360 - 180) for bound in (low, high))

            # Extend the closest profile through gaps between ranges, wrapping at red.
            key = min((name for name in _NATURE_PROFILE_PRIORITY if mappings[name]["hue_range"]), key=hue_distance)
    return resolved(key)


def is_salt_lake(project: Project, skills_root: Path) -> bool:
    if project.style != "nature_morph":
        return False
    # Salt lake is opt-in by name or an explicit selection, never by color.
    choice = project.nature_morph_profile_override or resolve_nature_morph_profile(
        project.product_name, project.selling_points, [], skills_root=skills_root,
    )["id"]
    return choice == "watermelon_salt_lake"


def nature_morph_palette(project: Project, library: dict[str, Any]) -> list[str]:
    return next(
        (asset.dominant_palette for asset in project.assets if asset.dominant_palette),
        library["defaults"]["dominant_palette"],
    )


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
    if len(cues) == 2:
        return f"the interplay between {cues[0]} and {cues[1]}"
    return cues[0] if cues else fallback


def _anchor(coordinates: tuple[float, float]) -> str:
    x, y = coordinates
    return f"{x:.0%} across and {y:.0%} down the portrait frame"


def _private_prompt_pattern(project: Project, shot: Shot | None) -> re.Pattern[str] | None:
    references = {getattr(project, "hero_image_ref", None)}
    asset_ids = {asset.asset_id for asset in project.assets}
    for asset in project.assets:
        references.update((
            asset.raw_url, asset.normalized_url, asset.alternate_normalized_url,
            asset.original_url, asset.cutout_url, asset.mask_url,
        ))
    if shot:
        references.update((
            getattr(shot, "hero_image_ref", None), shot.first_frame_ref, shot.last_frame_ref,
            shot.keyframe_url, shot.keyframe_mask_url, shot.outpaint_mask_url,
        ))
        if shot.keyframe_bridge:
            references.update((*shot.keyframe_bridge.reference_images, shot.keyframe_bridge.preview_fallback_url))
        for package in (shot.first_frame_package, shot.last_frame_package):
            if package:
                references.update((*package.reference_images, package.preview_fallback_url))
        asset_ids.update((shot.reference_asset_id, shot.end_reference_asset_id, shot.subject_reference_asset_id))

    literals = [re.escape(value) for value in sorted(filter(None, references), key=len, reverse=True)]
    literals.extend(
        rf"(?<![\w-]){re.escape(value)}(?![\w-])"
        for value in sorted(filter(None, asset_ids), key=len, reverse=True)
        if len(value) > 2 or not value.isalpha()
    )
    if cta := project.promo_cta.strip():
        # Short promotional phrases can also be parts of unrelated words.
        start = r"(?<![A-Za-z0-9])" if cta[0].isascii() and cta[0].isalnum() else ""
        end = r"(?![A-Za-z0-9])" if cta[-1].isascii() and cta[-1].isalnum() else ""
        literals.append(f"{start}{re.escape(cta)}{end}")
    return re.compile("|".join(literals), re.IGNORECASE) if literals else None


def _clean_prompt_text(
    value: str, private: re.Pattern[str] | None, *, keep_asmr: bool = False, nature_morph: bool = False,
) -> str:
    def clean_line(line: str) -> str:
        sentences = []
        for sentence in _SENTENCE_BREAK.split(line):
            checked = _SPEECH_FREE.sub("", sentence) if keep_asmr and nature_morph else sentence
            legacy_asmr = keep_asmr and not nature_morph and sentence.strip() == _ASMR_SENTENCE
            if _FORBIDDEN_DIRECTION.search(checked) and not legacy_asmr:
                continue
            cleaned = private.sub("", sentence) if private else sentence
            sentences.append(_ATTACHMENT_PATH.sub("", cleaned))
        result = "".join(sentences)
        return result if result == line else re.sub(r"[ \t]{2,}", " ", result).strip()

    value = _NEGATIVE_BLOCK.split(value, maxsplit=1)[0]
    if nature_morph:
        value = _PLACEHOLDER.sub("", value)
    return "\n".join(clean_line(line) for line in value.splitlines()).strip()


def sanitize_veo_prompt(project: Project, text: str, shot: Shot | None = None) -> str:
    """Strip production metadata and incompatible directions from a provider prompt."""
    return _clean_prompt_text(
        text, _private_prompt_pattern(project, shot), keep_asmr=True, nature_morph=project.style == "nature_morph",
    )


def _sentences(entries: list[str], private: re.Pattern[str] | None) -> list[str]:
    cleaned = []
    for entry in entries:
        entry = _NEGATIVE_BLOCK.split(entry, maxsplit=1)[0]
        content = "\n".join(
            line for line in entry.splitlines() if not _LEGACY_DIRECTION.fullmatch(line.strip())
        )
        direction = " ".join(_clean_prompt_text(content, private).split()).strip(" .,;:")
        if direction:
            cleaned.append(_sentence(direction))
    return list(dict.fromkeys(cleaned))


def _sentence(value: str) -> str:
    value = value.strip()
    if not value or value.endswith((".", "!", "?", "。", "！", "？")):
        return value
    return f"{value}."


def _transition_cues(
    project: Project, shot: Shot, design: dict[str, Any], library: dict[str, Any], skills_root: Path,
) -> tuple[str, str]:
    entry = shot.transition_entry_cue or next(
        (transition.entry_cue for transition in project.transitions if transition.to_shot_id == shot.shot_id), ""
    )
    exit_cue = shot.transition_exit_cue or next(
        (transition.exit_cue for transition in project.transitions if transition.from_shot_id == shot.shot_id), ""
    )
    if not entry or not exit_cue:
        transitions = design["transitions"]
        presets = read_skill_json(skills_root, "ad-transitions", "ffmpeg_presets.json")["presets"]
        if not entry and 1 < shot.order <= len(transitions) + 1:
            entry = presets[transitions[shot.order - 2]["preset"]]["entry_cue"]
        if not exit_cue and shot.order <= len(transitions):
            exit_cue = presets[shot.transition_preset or transitions[shot.order - 1]["preset"]]["exit_cue"]
    return entry or library["initial_entry_cue"], exit_cue or library["final_exit_cue"]


def _sentence_start(value: str) -> str:
    return value[:1].upper() + value[1:]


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
    reference_id = shot.subject_reference_asset_id or shot.reference_asset_id
    asset = next(
        (item for item in project.assets if shot.first_frame_ref and
         shot.first_frame_ref in {item.normalized_url, item.alternate_normalized_url, item.original_url}),
        next((item for item in project.assets if item.asset_id == reference_id), None),
    )
    private = _private_prompt_pattern(project, shot)

    def clean(value: str, fallback: str = "") -> str:
        return _clean_prompt_text(value, private).strip(" ,;:") or fallback

    defaults = library["defaults"]
    fallback_fields = defaults | {
        "product_name": "the featured drink",
        "dominant_palette": ", ".join(defaults["dominant_palette"]),
    }
    fields = {
        name: clean(value, fallback_fields[name])
        for name, value in merchant_values(project, asset, library).items()
    }
    fields["cup_geometry"] = re.sub(r"^(?:an?|the)\s+", "", fields["cup_geometry"], flags=re.IGNORECASE)
    design = library["styles"][project.style]
    blueprint = next(item for item in design["shots"] if item["role"] == shot.role)
    pre_action_pose = clean(shot.pre_action_pose, blueprint["pre_action_pose"]).rstrip(".")
    visual_hook_cue = visual_hook_for(project, fields["liquid_visual"], blueprint["visual_hook_cue"], library)
    try:
        fields |= {
            "shot_size": vocabulary["framing"][shot.framing],
            "camera_angle": vocabulary["angles"][shot.keyframe_camera_angle or shot.camera_angle],
            "camera_movement_veo": vocabulary["movements"][shot.camera_movement],
        }
    except KeyError as error:
        raise ValueError(f"Unknown framing, angle or movement in the camera vocabulary: {error}") from error
    entry_cue, exit_cue = _transition_cues(project, shot, design, library, skills_root)
    fields |= {
        "pre_action_pose": pre_action_pose,
        "visual_hook_cue": visual_hook_cue,
        "primary_action": _sentence_start(clean(shot.primary_action, blueprint["primary_action"]).rstrip(".")),
        "secondary_ambient_motion": clean(shot.secondary_ambient_motion, blueprint["secondary_ambient_motion"]).rstrip("."),
        "background_elements": clean(shot.background_elements, blueprint["background_elements"]).rstrip("."),
        "lighting_spec": clean(shot.lighting_spec, blueprint["lighting_spec"]).rstrip("."),
        "color_mood": clean(shot.color_mood, blueprint["color_mood"]).rstrip("."),
        "eye_trace_anchor": _anchor(shot.eye_trace_entry),
        "negative_space_rule": library["negative_space_rules"]["cta" if shot.role == "cta" else "regular"],
        "transition_entry_cue": _sentence(clean(entry_cue)),
        "transition_exit_cue": _sentence(clean(exit_cue)),
        "first_last_frame_cue": (
            f"{library['first_last_frame_cue']} " if shot.generation_mode == "first_last_frame" else ""
        ),
        "sfx_cue": clean(shot.asmr_cue, blueprint["asmr_cue"]).rstrip("."),
        "ambience_cue": clean(shot.ambience_cue, blueprint["ambience_cue"]).rstrip("."),
        "style_sentence": design["style_sentence"],
    }
    nature = project.style == "nature_morph"
    if nature:
        palette = nature_morph_palette(project, library)
        profile = resolve_nature_morph_profile(
            fields["product_name"], [clean(point) for point in project.selling_points], palette,
            override=project.nature_morph_profile_override, skills_root=skills_root,
        )
        fields |= {name: profile[name] for name in _NATURE_FIELDS} | {"dominant_palette": ", ".join(palette)}
        keyframe_templates = design["keyframe_templates"] | profile.get("keyframe_templates", {})
        video_templates = design["veo_shot_templates"] | profile.get("veo_shot_templates", {})
        keyframe_template = keyframe_templates[blueprint["keyframe_template"]]
        veo_template = video_templates[blueprint["veo_shot_template"]]
        keyframe_values = fields
        if blueprint.get("reuse_keyframe_from"):
            source = next((item for item in project.shots if item.role == "detail_morph"), None)
            if source is not None:
                source_light = clean(source.lighting_spec, blueprint["lighting_spec"]).rstrip(".")
                keyframe_values = fields | {"lighting_spec": source_light}
        keyframe = _clean_prompt_text(render_template(keyframe_template, keyframe_values), private, nature_morph=True)
        last_keyframe = (
            _clean_prompt_text(
                render_template(keyframe_templates[template], fields), private, nature_morph=True,
            )
            if (template := blueprint.get("last_keyframe_template")) else None
        )
        veo = [render_template(veo_template, fields)]
    else:
        keyframe = _clean_prompt_text(render_template(design["keyframe_template"], fields), private)
        last_keyframe = None
        veo = [render_template(design["veo_shot_template"], fields | {
            "shot_size": _sentence_start(fields["shot_size"]),
            "lighting_spec": _sentence_start(fields["lighting_spec"]),
            "visual_hook_cue": _sentence_start(visual_hook_cue),
        })]
    directions = (
        ("Follow the merchant's direction for this take.", shot.merchant_notes),
        ("Carry these refinements through the take.", shot.positive_patches),
    )
    for lead, notes in directions:
        entries = _sentences(notes, private)
        if entries:
            veo.append(" ".join([lead, *entries]))
    prompt_updates: dict[str, Any] = {}
    if nature:
        prompt_updates["compiled_last_keyframe_prompt"] = last_keyframe
        for package_name, prompt in (("first_frame_package", keyframe), ("last_frame_package", last_keyframe)):
            if prompt and (package := getattr(shot, package_name)):
                prompt_updates[package_name] = package.model_copy(update={"compiled_keyframe_prompt": prompt})
    return shot.model_copy(update={
        "pre_action_pose": pre_action_pose,
        "visual_hook_cue": visual_hook_cue,
        "transition_entry_cue": fields["transition_entry_cue"],
        "transition_exit_cue": fields["transition_exit_cue"],
        "compiled_keyframe_prompt": keyframe,
        "compiled_veo_prompt": _clean_prompt_text("\n\n".join(veo), private, keep_asmr=True, nature_morph=nature),
        **prompt_updates,
        **({"keyframe_bridge": shot.keyframe_bridge.model_copy(update={"compiled_keyframe_prompt": keyframe})}
           if shot.keyframe_bridge else {}),
    })


def is_legacy_generated_prompt(prompt: str) -> bool:
    """Recognize older generated section layouts without reclassifying free-form prompts."""
    lines = prompt.lstrip().splitlines()
    bracketed = len(lines) >= len(_LEGACY_HEADINGS) and all(
        line.startswith(f"[{heading}] ") for heading, line in zip(_LEGACY_HEADINGS, lines, strict=False)
    )
    previous_prose = (
        prompt.lstrip().startswith("A vertical 9:16 specialty coffee commercial shot of ")
        and "Establish the opening point of attention at" in prompt
        and "The soundtrack captures close-miked, tactile coffee-bar ASMR:" in prompt
    )
    return bracketed or previous_prose


def refresh_legacy_prompt(project: Project, shot: Shot, skills_root: Path) -> Shot:
    """Migrate generated bodies, retaining merchant directions and past revision text."""
    if not is_legacy_generated_prompt(shot.compiled_veo_prompt):
        return shot
    library = read_skill_json(skills_root, "coffee-cinematography", "templates.json")
    blueprint = next(item for item in library["styles"][project.style]["shots"] if item["role"] == shot.role)
    notes = list(shot.merchant_notes)
    prompt = shot.compiled_veo_prompt.lstrip()
    if prompt.startswith("[Cinematography] "):
        direction = None
        for line in prompt.splitlines()[len(_LEGACY_HEADINGS):]:
            text = line.strip()
            if heading := _LEGACY_DIRECTION.fullmatch(text):
                direction = heading[1]
            elif text and direction in {None, "Merchant direction"} and text not in notes:
                notes.append(text)
    else:
        merchant_lead = "Follow the merchant's direction for this take."
        for paragraph in prompt.split("\n\n"):
            if paragraph.startswith(merchant_lead):
                text = paragraph.removeprefix(merchant_lead).strip()
                if text and text not in notes and text != " ".join(notes):
                    notes.append(text)
    updated = shot.model_copy(update={
        "merchant_notes": notes[-12:],
        "primary_action": blueprint["primary_action"],
        "secondary_ambient_motion": blueprint["secondary_ambient_motion"],
    })
    return compile_shot(project, updated, skills_root, library=library)

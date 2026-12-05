"""Contracts for project snapshots, shot directions, media and queued work."""

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, StringConstraints, field_validator

Style = Literal["fresh_healing", "warm_film", "flash_promo", "nature_morph"]
Role = Literal["hook", "detail", "detail_morph", "scene", "cta"]
NatureMorphProfile = Literal[
    "matcha_botanical", "espresso_caramel", "citrus_sparkling", "berry_floral", "watermelon_salt_lake",
]
KeyframeId = Literal["K1", "K2", "K3", "K4"]
FrameRole = Literal["first", "last"]
GenerationMode = Literal["image_to_video", "first_last_frame"]
RunnerMode = Literal["flow_bridge", "flow_playwright", "mock"]
MediaSource = Literal["flow_bridge", "flow_playwright", "mock", "veo_api"]
DiagnosisTag = Literal["cup_distorted", "too_static", "lighting_dull", "change_angle", "transition_jarring", "morph_abrupt"]
ShotStatus = Literal["pending", "generating", "ready", "error"]
JobStatus = Literal["queued", "rendering", "ready", "failed"]
TransitionPreset = Literal[
    "match_on_action", "defocus_bokeh", "whip_pan_right", "clean_hard_cut",
    "first_last_frame", "passing_wipe", "speed_ramp", "beat_hard_cut",
    "eye_trace_hard_cut", "settled_hero_cut", "vortex_fill_match", "first_last_shared_frame", "bokeh_rack_focus",
]
DEFAULT_BGM: dict[Style, str] = {
    "fresh_healing": "fresh_affogato",
    "warm_film": "warm_bossa_antigua",
    "flash_promo": "promo_you_got_jazz",
    "nature_morph": "fresh_affogato",
}
Key = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,90}$")]
Hex = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]
MediaUrl = Annotated[str, StringConstraints(min_length=1, max_length=2_000)]
Unit = Annotated[float, Field(ge=0, le=1)]
Position = tuple[Unit, Unit]
AssetAngle = Literal["eye_level", "angle_45", "top_down", "closeup"]
DrinkState = Literal["finished_hero", "in_making", "multi_cup", "store_scene"]
KeyframeTrack = Literal["track_a_pixel_lock", "track_b_recompose", "reuse_previous_last_frame"]
LabColor = tuple[float, float, float]
BBox = tuple[Unit, Unit, Unit, Unit]
Line = Annotated[str, StringConstraints(max_length=160)]
Note = Annotated[str, StringConstraints(max_length=1_600)]


def now() -> datetime:
    return datetime.now(UTC)


def default_end_card(style: Style, profile: NatureMorphProfile | None) -> bool:
    return style != "nature_morph" or profile == "watermelon_salt_lake"


class Brief(BaseModel):
    product_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    selling_points: list[Line] = Field(default_factory=list, max_length=20)
    promo_cta: Line = ""
    style: Style = "fresh_healing"
    nature_morph_profile_override: NatureMorphProfile | None = None
    target_duration_sec: float = Field(default=20, ge=15, le=30)
    store_vibe: Note | None = None
    cup_geometry: Note | None = None
    liquid_visual: Note | None = None


class ProjectCreate(Brief):
    model_config = ConfigDict(extra="forbid")
    runner_mode: RunnerMode | None = None


class ImageQualityReport(BaseModel):
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    short_edge: int = Field(gt=0)
    laplacian_variance: float = Field(ge=0)
    mean_brightness: float = Field(ge=0, le=255)
    warnings: list[str] = Field(default_factory=list)


class AssetProfile(BaseModel):
    asset_id: Key
    camera_angle: AssetAngle = "eye_level"
    drink_state: DrinkState = "finished_hero"
    has_visible_logo: bool = True
    cup_geometry: Note
    liquid_visual: Note
    dominant_palette: list[Hex] = Field(default_factory=list, max_length=3)
    dominant_lab: list[LabColor] = Field(default_factory=list, max_length=3)
    cutout_url: MediaUrl | None = None
    mask_url: MediaUrl | None = None
    original_url: MediaUrl
    quality_warnings: list[str] = Field(default_factory=list)
    classification_source: Literal["heuristic", "gemini", "manual"] = "heuristic"


class Asset(BaseModel):
    asset_id: Key
    filename: str = Field(max_length=255)
    raw_url: MediaUrl
    normalized_url: MediaUrl
    alternate_normalized_url: MediaUrl | None = None
    width: int = 1080
    height: int = 1920
    dominant_palette: list[Hex] = Field(max_length=3)
    cup_geometry: Note
    liquid_visual: Note
    lighting: Line
    eye_trace: Position = (0.5, 0.46)
    cup_geometry_confirmed: bool = False
    liquid_visual_confirmed: bool = False
    original_url: MediaUrl | None = None
    cutout_url: MediaUrl | None = None
    mask_url: MediaUrl | None = None
    dominant_lab: list[LabColor] = Field(default_factory=list, max_length=3)
    bbox: BBox | None = None
    cup_aspect_ratio: float | None = Field(default=None, gt=0)
    centroid: Position | None = None
    quality_report: ImageQualityReport | None = None
    quality_warnings: list[str] = Field(default_factory=list)
    cutout_engine: Literal["rembg", "grabcut_fallback", "source_alpha"] | None = None
    asset_profile: AssetProfile | None = None


class KeyframeBridgePackage(BaseModel):
    reference_images: list[MediaUrl] = Field(min_length=1, max_length=2)
    compiled_keyframe_prompt: str
    preview_fallback_url: MediaUrl


class MorphFramePackage(BaseModel):
    keyframe_id: KeyframeId
    reference_keyframe_id: KeyframeId | None = None
    reference_images: list[MediaUrl] = Field(default_factory=list, max_length=1)
    compiled_keyframe_prompt: str
    preview_fallback_url: MediaUrl | None = None
    dominant_palette: list[Hex] = Field(default_factory=list, max_length=3)


class MorphPairQC(BaseModel):
    status: Literal["pass", "warning"]
    delta_e: float = Field(ge=0)
    warnings: list[str] = Field(default_factory=list)


class KeyframeShotQC(BaseModel):
    shot_id: Key
    keyframe_url: MediaUrl | None = None
    width: int | None = None
    height: int | None = None
    centroid: Position | None = None
    delta_e: float | None = None
    border_artifact_warning: bool = False
    blocking: bool = False
    warnings: list[str] = Field(default_factory=list)


class KeyframePairQC(BaseModel):
    from_shot_id: Key
    to_shot_id: Key
    distance: float | None = None
    warning: str | None = None


class KeyframeQCReport(BaseModel):
    shots: list[KeyframeShotQC] = Field(default_factory=list, max_length=4)
    pairs: list[KeyframePairQC] = Field(default_factory=list, max_length=3)
    ready: bool = False
    morph_pair_qc: MorphPairQC | None = None


class TransitionBlur(BaseModel):
    filter: str
    axis: Literal["horizontal", "vertical"] | None = None
    before_sec: float = Field(ge=0, le=2)
    after_sec: float = Field(ge=0, le=2)


class SpeedRamp(BaseModel):
    before_sec: float = Field(gt=0, le=2)
    after_sec: float = Field(gt=0, le=2)
    peak_rate: float = Field(gt=1, le=3)


class VisualTransition(BaseModel):
    type: Literal[
        "none_hard_cut", "defocus_bokeh", "first_last_frame", "passing_wipe",
        "whip_pan_blur", "whip_pan_blur_0.22s", "speed_ramp",
        "vortex_fill_match", "first_last_shared_frame", "bokeh_rack_focus",
    ]
    duration_sec: float = Field(ge=0, le=1)
    xfade: Literal["fade", "slideleft", "wipeleft"] | None = None
    blur: TransitionBlur | None = None
    requires_last_frame: bool = False
    speed_ramp: SpeedRamp | None = None
    beat_sync: bool = False


class AudioBridgeCue(BaseModel):
    sfx_id: Key
    sfx_file: str | None = None
    lead_sec: float = Field(ge=-2, le=2)
    duration_sec: float = Field(gt=0, le=5)
    gain: Unit


class AudioBridge(BaseModel):
    type: Literal["none", "j_cut", "l_cut", "cut"]
    sfx_id: Key | None = None
    sfx_file: str | None = None
    lead_sec: float = Field(ge=-2, le=2)
    duration_sec: float = Field(ge=0, le=5)
    gain_db: float = Field(ge=-60, le=0)
    native_tail_sec: float = Field(default=0, ge=0, le=2)
    additional_cues: list[AudioBridgeCue] = Field(default_factory=list, max_length=3)


class EyeTraceRule(BaseModel):
    subject: str
    max_center_distance: Unit
    continuity_cue: str
    lock_to_incoming: bool = False
    distance: float | None = None
    matched: bool | None = None


class Transition(BaseModel):
    from_shot_id: Key
    to_shot_id: Key
    preset: Key
    visual: VisualTransition
    audio_bridge: AudioBridge
    eye_trace: EyeTraceRule
    exit_cue: str
    entry_cue: str = ""
    ffmpeg_filter: str | None = None


class ShootPackage(BaseModel):
    project_id: Key
    shot_id: Key
    revision: int = Field(ge=1)
    generation_mode: GenerationMode
    reference_asset_id: Key | None = None
    end_reference_asset_id: Key | None = None
    first_frame_url: MediaUrl | None = None
    last_frame_url: MediaUrl | None = None
    compiled_veo_prompt: str
    recommended_clip_sec: Literal[4, 6]
    target_filename: str
    provider: RunnerMode
    aspect_ratio: Literal["9:16"] = "9:16"
    model: str = "Veo 3.1"
    camera_angle: str = ""
    camera_movement: str = ""
    director_intent: str = ""
    diagnosis: DiagnosisTag | None = None
    requested_at: datetime = Field(default_factory=now)


class ShotRevision(BaseModel):
    revision: int = Field(ge=1)
    video_url: MediaUrl
    actual_duration_sec: float = Field(gt=0)
    provider: MediaSource
    render_effect: Literal["salt_lake_morph"] | None = None
    reference_asset_id: Key | None = None
    end_reference_asset_id: Key | None = None
    first_frame_ref: MediaUrl | None = None
    last_frame_ref: MediaUrl | None = None
    generation_mode: GenerationMode | None = None
    compiled_veo_prompt: str
    camera_angle: str = ""
    camera_movement: str = ""
    director_intent: str = ""
    diagnosis: DiagnosisTag | None = None
    created_at: datetime = Field(default_factory=now)


class Shot(BaseModel):
    shot_id: Key
    order: int = Field(ge=1, le=4)
    role: Role
    title: Line
    scene_location: Note
    duration_sec: float = Field(gt=0, le=30)
    framing: str
    camera_angle: str
    camera_movement: str
    movement_reason: Note
    eye_trace_entry: Position
    eye_trace_exit: Position
    generation_mode: GenerationMode = "image_to_video"
    reference_asset_id: Key | None = None
    end_reference_asset_id: Key | None = None
    reference_asset_confirmed: bool = False
    required_angle: AssetAngle | None = None
    required_state: DrinkState | None = None
    keyframe_track: KeyframeTrack | None = None
    keyframe_camera_angle: str | None = None
    subject_reference_asset_id: Key | None = None
    keyframe_url: MediaUrl | None = None
    keyframe_mask_url: MediaUrl | None = None
    keyframe_bridge: KeyframeBridgePackage | None = None
    keyframe_id: KeyframeId | None = None
    last_frame_id: KeyframeId | None = None
    reuse_keyframe_from: Literal["shot_2_last"] | None = None
    first_frame_package: MorphFramePackage | None = None
    last_frame_package: MorphFramePackage | None = None
    first_frame_url: MediaUrl | None = None
    last_frame_url: MediaUrl | None = None
    morph_pair_qc: MorphPairQC | None = None
    outpaint_mask_url: MediaUrl | None = None
    outpaint_prompt: str | None = None
    keyframe_centroid: Position | None = None
    keyframe_source: Literal["studio", "flow", "aligned"] | None = None
    first_frame_ref: MediaUrl | None = None
    last_frame_ref: MediaUrl | None = None
    asmr_cue: Note = Field(default="", validation_alias=AliasChoices("asmr_cue", "sfx_cue"))
    sfx_id: Key | None = None
    beat_aligned_duration_sec: float = Field(default_factory=lambda data: data["duration_sec"], gt=0, le=30)
    transition_preset: TransitionPreset | None = None
    ambience_cue: Note
    pre_action_pose: Note = ""
    visual_hook_cue: Note = ""
    primary_action: Note
    secondary_ambient_motion: Note
    background_elements: Note
    lighting_spec: Note
    color_mood: Note
    transition_entry_cue: Note = ""
    transition_exit_cue: Note = ""
    compiled_keyframe_prompt: str = ""
    compiled_last_keyframe_prompt: str | None = None
    compiled_veo_prompt: str = ""
    director_intent: Note = ""
    merchant_notes: list[Note] = Field(default_factory=list, max_length=12)
    diagnosis: DiagnosisTag | None = None
    positive_patches: list[str] = Field(default_factory=list)
    revision_history: list[ShotRevision] = Field(default_factory=list)
    active_revision: int | None = Field(default=None, ge=1)
    pending_shoot: ShootPackage | None = None
    video_url: MediaUrl | None = None
    actual_duration_sec: float | None = Field(default=None, gt=0)
    status: ShotStatus = "pending"
    progress: int = Field(default=0, ge=0, le=100)
    error: str | None = None

    def prompt_continuity(self) -> tuple:
        return (
            self.first_frame_ref, self.last_frame_ref, self.generation_mode,
            self.eye_trace_entry, self.eye_trace_exit, self.transition_entry_cue, self.transition_exit_cue,
        )


class AudioSettings(BaseModel):
    bgm_track_id: Key | None = None
    bgm_hook_start_sec: float | None = Field(default=None, ge=0, le=3600)
    bgm_volume: Unit = .78
    asmr_volume: Unit = .45
    enable_transition_sfx: bool = True
    show_end_card: bool = True
    end_card_subtext: Line | None = None


class AudioCatalogFile(BaseModel):
    id: Key
    file_path: str
    file_exists: bool
    original_file_exists: bool
    is_placeholder: bool
    availability: Literal["original", "placeholder", "missing"]
    preview_url: str | None
    url: str | None
    attribution: str | None
    display_title: str | None
    display_artist: str | None


class BgmCatalogItem(AudioCatalogFile):
    title: str
    artist: str
    style_tags: list[Style]
    bpm: float = Field(gt=0)
    hook_start_sec: float = Field(ge=0)
    source_platform: str
    license: str
    mood_desc: str
    beat_anchor_sec: float | None = None
    source_bpm: float | None = None
    source_beats_per_bar: int | None = None
    license_notice: str | None = None


class SfxCatalogItem(AudioCatalogFile):
    name: str
    category: Literal["asmr", "transition", "ambience"]
    default_gain: Unit
    j_cut_lead_sec: float = Field(ge=0, le=2)
    recommended_for: list[str]
    download_guide: str


class AudioCatalogResult(BaseModel):
    bgm_catalog: list[BgmCatalogItem]
    sfx_catalog: list[SfxCatalogItem]


class SocialCopy(BaseModel):
    titles: list[str]
    body: str
    tags: list[str]


class ExportJob(BaseModel):
    job_id: Key
    status: JobStatus = "queued"
    stage: str = "queued"
    progress: int = Field(default=0, ge=0, le=100)
    message: str | None = None
    video_url: MediaUrl | None = None
    duration_sec: float | None = Field(default=None, gt=0)
    sources: list[MediaSource] = Field(default_factory=list)
    music_credit: str | None = None
    social_copy: SocialCopy | None = None
    created_at: datetime = Field(default_factory=now)


class Project(Brief):
    project_id: Key
    runner_mode: RunnerMode | None = None
    assets: list[Asset] = Field(default_factory=list, max_length=40)
    shots: list[Shot] = Field(default_factory=list, max_length=4)
    transitions: list[Transition] = Field(default_factory=list, max_length=3)
    keyframe_qc: KeyframeQCReport | None = None
    audio: AudioSettings = Field(
        default_factory=lambda data: AudioSettings(
            bgm_track_id=DEFAULT_BGM[data["style"]],
            show_end_card=default_end_card(data["style"], data.get("nature_morph_profile_override")),
        )
    )
    export_jobs: list[ExportJob] = Field(default_factory=list, max_length=20)
    state_version: int = Field(default=0, ge=0)
    created_at: datetime = Field(default_factory=now)
    updated_at: datetime = Field(default_factory=now)

    def model_post_init(self, _context: object) -> None:
        if "bgm_track_id" not in self.audio.model_fields_set:
            self.audio = self.audio.model_copy(update={"bgm_track_id": DEFAULT_BGM[self.style]})
        if "show_end_card" not in self.audio.model_fields_set:
            self.audio = self.audio.model_copy(update={
                "show_end_card": default_end_card(self.style, self.nature_morph_profile_override),
            })

    @field_validator("shots")
    @classmethod
    def unique_shots(cls, value: list[Shot]) -> list[Shot]:
        if len({shot.shot_id for shot in value}) != len(value) or len({shot.order for shot in value}) != len(value):
            raise ValueError("镜头编号及排序必须唯一。")
        return value

    def shot(self, shot_id: str) -> Shot:
        match = next((shot for shot in self.shots if shot.shot_id == shot_id), None)
        if match is None:
            raise KeyError(shot_id)
        return match


class ShotPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asmr_cue: Note | None = None
    sfx_id: Key | None = None
    transition_preset: TransitionPreset | None = None
    camera_movement: Key | None = None
    camera_angle: Key | None = None
    camera_preset: Key | None = None
    order: int | None = Field(default=None, ge=1, le=4)
    duration_sec: float | None = Field(default=None, gt=0, le=30)
    reference_asset_id: Key | None = None
    end_reference_asset_id: Key | None = None
    director_intent: Note | None = None
    instruction: Annotated[str, StringConstraints(max_length=800)] | None = None
    active_revision: int | None = Field(default=None, ge=1)
    compiled_veo_prompt: Annotated[str, StringConstraints(max_length=15_000)] | None = None


class DiagnosisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tag: DiagnosisTag


class GenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    runner_mode: RunnerMode | None = None


class GenerateResult(BaseModel):
    runner_mode: RunnerMode
    shot: Shot
    shoot_package: ShootPackage


class AssetNormalizationResult(BaseModel):
    assets: list[Asset]


class StoryboardResult(BaseModel):
    shots: list[Shot]
    transitions: list[Transition]


class KeyframePreparationResult(StoryboardResult):
    qc: KeyframeQCReport
    assets: list[Asset] = Field(default_factory=list, max_length=40)

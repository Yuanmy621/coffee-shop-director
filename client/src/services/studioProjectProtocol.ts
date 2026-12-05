import type {
  AssetItem, AssetProfile, AudioCatalog, CameraPreset, ClipResult, DiagnosisId, KeyframeQCReport, MorphFramePackage, MorphPairQC,
  Provider, RunnerProvider, ShotItem, ShotRevision,
  StudioBrief, StudioFlowPackage, StudioJob, StudioProject, StudioStyle, StudioTransition,
} from "@/types/studio";

export const backendOrigin = (import.meta.env.VITE_API_ORIGIN || "").replace(/\/$/, "");

export type RunnerMode = "flow_bridge" | "flow_playwright" | "mock";
type MediaSource = RunnerMode | "veo_api";
type DiagnosisTag = "cup_distorted" | "too_static" | "lighting_dull" | "change_angle" | "transition_jarring" | "morph_abrupt";

export interface ServerAsset {
  asset_id: string;
  filename: string;
  raw_url: string;
  normalized_url: string;
  alternate_normalized_url?: string | null;
  width: number;
  height: number;
  dominant_palette: string[];
  cup_geometry: string;
  liquid_visual: string;
  lighting: string;
  eye_trace: [number, number];
  cup_geometry_confirmed: boolean;
  liquid_visual_confirmed: boolean;
  original_url?: string | null;
  cutout_url?: string | null;
  mask_url?: string | null;
  dominant_lab?: AssetItem["dominantLab"];
  bbox?: AssetItem["bbox"];
  centroid?: AssetItem["centroid"];
  cup_aspect_ratio?: number | null;
  cutout_engine?: AssetItem["cutoutEngine"];
  quality_warnings?: string[];
  quality_report?: {
    width: number; height: number; short_edge: number; laplacian_variance: number; mean_brightness: number; warnings: string[];
  } | null;
  asset_profile?: ServerAssetProfile | null;
}

interface ServerAssetProfile {
  asset_id: string;
  camera_angle: AssetProfile["cameraAngle"];
  drink_state: AssetProfile["drinkState"];
  has_visible_logo: boolean;
  classification_source?: AssetProfile["classificationSource"];
  cup_geometry: string;
  liquid_visual: string;
  dominant_palette: string[];
  dominant_lab: NonNullable<AssetItem["dominantLab"]>;
  original_url: string;
  cutout_url?: string | null;
  mask_url?: string | null;
  quality_warnings: string[];
}

interface ServerRevision {
  render_effect?: ShotRevision["renderEffect"];
  revision: number;
  video_url: string;
  actual_duration_sec: number;
  provider: MediaSource;
  compiled_veo_prompt: string;
  camera_angle: string;
  camera_movement: string;
  director_intent: string;
  diagnosis?: DiagnosisTag | null;
  created_at: string;
}

interface ServerMorphFramePackage {
  keyframe_id: MorphFramePackage["keyframeId"];
  reference_keyframe_id?: MorphFramePackage["referenceKeyframeId"];
  reference_images: string[];
  compiled_keyframe_prompt: string;
  preview_fallback_url?: string | null;
  dominant_palette: string[];
}

interface ServerMorphPairQC {
  status: MorphPairQC["status"];
  delta_e: number | null;
  warnings: string[];
}

export interface ServerShot {
  shot_id: string;
  order: number;
  title: string;
  role: ShotItem["role"];
  duration_sec: number;
  reference_asset_id: string | null;
  subject_reference_asset_id?: string | null;
  keyframe_track?: ShotItem["keyframeTrack"];
  keyframe_url?: string | null;
  keyframe_camera_angle?: string | null;
  keyframe_centroid?: ShotItem["keyframeCentroid"];
  outpaint_mask_url?: string | null;
  outpaint_prompt?: string | null;
  keyframe_bridge?: {
    reference_images: string[]; compiled_keyframe_prompt: string; preview_fallback_url: string;
  } | null;
  director_intent: string;
  asmr_cue: string;
  sfx_id: string | null;
  beat_aligned_duration_sec: number;
  transition_preset: string | null;
  pre_action_pose: string;
  visual_hook_cue: string;
  transition_entry_cue: string;
  transition_exit_cue: string;
  eye_trace_entry: [number, number];
  eye_trace_exit: [number, number];
  camera_angle: string;
  camera_movement: string;
  generation_mode?: ShotItem["generationMode"];
  first_frame_ref: string | null;
  last_frame_ref: string | null;
  first_frame_url?: string | null;
  last_frame_url?: string | null;
  first_frame_package?: ServerMorphFramePackage | null;
  last_frame_package?: ServerMorphFramePackage | null;
  reuse_keyframe_from?: ShotItem["reuseKeyframeFrom"];
  morph_pair_qc?: ServerMorphPairQC | null;
  compiled_keyframe_prompt: string;
  compiled_veo_prompt: string;
  status: ShotItem["status"];
  progress: number;
  video_url: string | null;
  actual_duration_sec: number | null;
  revision_history: ServerRevision[];
  active_revision: number | null;
  diagnosis?: DiagnosisTag | null;
  pending_shoot?: ServerShootPackage | null;
  error?: string | null;
}

export interface ServerProject {
  project_id: string;
  assets: ServerAsset[];
  shots: ServerShot[];
  transitions: ServerTransition[];
  keyframe_qc?: ServerKeyframeQC | null;
}

export interface ServerKeyframeQC {
  ready: boolean;
  morph_pair_qc?: ServerMorphPairQC | null;
  shots: {
    shot_id: string; warnings: string[]; blocking: boolean; border_artifact_warning: boolean;
    centroid?: [number, number] | null; delta_e?: number | null;
  }[];
  pairs: { from_shot_id: string; to_shot_id: string; distance?: number | null; warning?: string | null }[];
}

export interface ServerKeyframePreparation {
  shots: ServerShot[];
  transitions: ServerTransition[];
  assets: ServerAsset[];
  qc: ServerKeyframeQC;
}

export interface ServerTransition {
  from_shot_id: string;
  to_shot_id: string;
  preset: string;
  entry_cue: string;
  exit_cue: string;
  eye_trace?: { subject?: string; lock_to_incoming?: boolean };
  visual: { duration_sec: number; beat_sync?: boolean; requires_last_frame?: boolean };
  audio_bridge: {
    type: StudioTransition["audioBridge"]["type"];
    sfx_id?: string | null;
    sfx_file?: string | null;
    lead_sec: number;
    duration_sec?: number;
    gain_db?: number;
    native_tail_sec?: number;
    additional_cues?: { sfx_id: string; lead_sec: number; duration_sec: number; gain: number }[];
  };
}

export interface ServerAudioCatalog {
  bgm_catalog: {
    id: string; title: string; artist: string; style_tags: StudioStyle[]; bpm: number;
    hook_start_sec: number; mood_desc: string; license: string; file_exists: boolean;
    preview_url: string | null; duration_sec?: number | null; is_placeholder: boolean;
    attribution: string | null; display_title: string | null; display_artist: string | null;
    license_notice?: string | null; source_bpm?: number | null;
    source_beats_per_bar?: number | null; beat_anchor_sec?: number | null;
  }[];
  sfx_catalog: {
    id: string; name: string; category: AudioCatalog["sfxCatalog"][number]["category"];
    default_gain: number; j_cut_lead_sec: number; recommended_for: string[];
    file_exists: boolean; preview_url: string | null; is_placeholder: boolean;
  }[];
}

export interface ServerShootPackage {
  project_id: string;
  shot_id: string;
  revision: number;
  generation_mode: "image_to_video" | "first_last_frame";
  first_frame_url: string | null;
  last_frame_url: string | null;
  compiled_veo_prompt: string;
  recommended_clip_sec: 4 | 6;
  target_filename: string;
  provider: RunnerMode;
  model: string;
  requested_at?: string;
}

export interface ServerJob {
  job_id: string;
  status: StudioJob["status"];
  stage: string;
  progress: number;
  message?: string | null;
  video_url?: string | null;
  duration_sec?: number | null;
  sources: MediaSource[];
  music_credit?: string | null;
  social_copy?: { titles: string[]; body: string; tags: string[] } | null;
}

export function mediaUrl(url: string): string;
export function mediaUrl(url: string | null | undefined): string | null;
export function mediaUrl(url: string | null | undefined) {
  return url && ["/api/", "/storage/", "/static/audio/"].some((prefix) => url.startsWith(prefix))
    ? backendOrigin + url : url || null;
}

function fromSource(source: RunnerMode): RunnerProvider;
function fromSource(source: MediaSource): Provider;
function fromSource(source: MediaSource): Provider {
  return source === "flow_bridge" ? "google_flow_bridge" : source;
}

export function runnerMode(provider: Provider): RunnerMode {
  if (provider === "google_flow_bridge") return "flow_bridge";
  if (provider === "veo_api") return "flow_playwright";
  return provider;
}

const diagnosisToServer: Record<DiagnosisId, DiagnosisTag> = {
  cup_deformed: "cup_distorted",
  motion_stiff: "too_static",
  lighting_flat: "lighting_dull",
  alternate_angle: "change_angle",
  transition_jarring: "transition_jarring",
  morph_abrupt: "morph_abrupt",
};

const diagnosisFromServer: Record<DiagnosisTag, DiagnosisId> = {
  cup_distorted: "cup_deformed",
  too_static: "motion_stiff",
  lighting_dull: "lighting_flat",
  change_angle: "alternate_angle",
  transition_jarring: "transition_jarring",
  morph_abrupt: "morph_abrupt",
};

export function diagnosisTag(diagnosis: DiagnosisId) {
  return diagnosisToServer[diagnosis];
}

function cameraPreset(movement: string): CameraPreset {
  switch (movement) {
    case "locked_tripod":
    case "locked_macro":
    case "rack_focus_bokeh":
      return "locked_macro";
    case "micro_arc_15":
      return "overhead_orbit";
    case "first_person_walk":
    case "handheld_gentle_follow":
    case "short_motivated_follow":
      return "handheld_follow";
    default:
      return "slow_push";
  }
}

export function mapAsset(asset: ServerAsset): AssetItem {
  const profile = asset.asset_profile;
  const quality = asset.quality_report;
  return {
    id: asset.asset_id, name: asset.filename,
    originalUrl: mediaUrl(asset.original_url || asset.raw_url), normalizedFrameUrl: mediaUrl(asset.normalized_url),
    alternateNormalizedFrameUrl: mediaUrl(asset.alternate_normalized_url),
    useNormalized: true, cupGeometry: asset.cup_geometry, liquidVisual: asset.liquid_visual,
    eyeTrace: asset.eye_trace, cupGeometryConfirmed: asset.cup_geometry_confirmed,
    liquidVisualConfirmed: asset.liquid_visual_confirmed,
    cutoutUrl: mediaUrl(asset.cutout_url), maskUrl: mediaUrl(asset.mask_url), cutoutEngine: asset.cutout_engine,
    centroid: asset.centroid, bbox: asset.bbox, cupAspectRatio: asset.cup_aspect_ratio, dominantLab: asset.dominant_lab,
    qualityWarnings: asset.quality_warnings,
    qualityReport: quality ? {
      width: quality.width, height: quality.height, shortEdge: quality.short_edge,
      laplacianVariance: quality.laplacian_variance, meanBrightness: quality.mean_brightness, warnings: quality.warnings,
    } : null,
    assetProfile: profile ? {
      cameraAngle: profile.camera_angle, drinkState: profile.drink_state, hasVisibleLogo: profile.has_visible_logo,
      classificationSource: profile.classification_source, dominantPalette: profile.dominant_palette,
    } : null,
    visionTags: { cupType: asset.cup_geometry_confirmed ? asset.cup_geometry : "商品参考图", dominantColors: asset.dominant_palette, lighting: asset.lighting },
  };
}

export function mapFlowPackage(bundle: ServerShootPackage): StudioFlowPackage {
  return {
    projectId: bundle.project_id, shotId: bundle.shot_id, revision: bundle.revision, requestedAt: bundle.requested_at,
    firstFrameUrl: mediaUrl(bundle.first_frame_url), lastFrameUrl: mediaUrl(bundle.last_frame_url),
    compiledPrompt: bundle.compiled_veo_prompt, recommendedClipSec: bundle.recommended_clip_sec,
    targetFilename: bundle.target_filename, generationMode: bundle.generation_mode,
    provider: fromSource(bundle.provider), model: bundle.model, watching: true,
  };
}

function mapMorphFrame(pack?: ServerMorphFramePackage | null): MorphFramePackage | null {
  return pack ? {
    keyframeId: pack.keyframe_id, referenceKeyframeId: pack.reference_keyframe_id,
    referenceImages: pack.reference_images.map((url) => mediaUrl(url)),
    compiledKeyframePrompt: pack.compiled_keyframe_prompt, previewFallbackUrl: mediaUrl(pack.preview_fallback_url),
    dominantPalette: pack.dominant_palette,
  } : null;
}

function mapMorphPairQC(source?: ServerMorphPairQC | null): MorphPairQC | null {
  return source ? { status: source.status, deltaE: source.delta_e, warnings: source.warnings } : null;
}

export function mapShot(source: ServerShot): ShotItem {
  const versions: ShotRevision[] = source.revision_history.map((item) => ({
    id: `${source.shot_id}-v${item.revision}`, serverRevision: item.revision, renderEffect: item.render_effect,
    videoClipUrl: mediaUrl(item.video_url), actualDurationSec: item.actual_duration_sec,
    provider: fromSource(item.provider), createdAt: item.created_at, compiledPrompt: item.compiled_veo_prompt,
    cameraPreset: cameraPreset(item.camera_movement), cameraMovement: item.camera_movement,
    cameraAngle: item.camera_angle, directorIntent: item.director_intent,
    diagnosis: item.diagnosis ? diagnosisFromServer[item.diagnosis] : undefined,
  }));
  const active = versions.find((version) => version.serverRevision === source.active_revision);
  const keyframe = source.keyframe_bridge;
  return {
    id: source.shot_id, index: source.order, title: source.title, role: source.role,
    durationSec: source.duration_sec, referenceAssetId: source.reference_asset_id,
    subjectReferenceAssetId: source.subject_reference_asset_id, keyframeTrack: source.keyframe_track,
    keyframeUrl: mediaUrl(source.keyframe_url), keyframeCentroid: source.keyframe_centroid,
    keyframeCameraAngle: source.keyframe_camera_angle,
    outpaintMaskUrl: mediaUrl(source.outpaint_mask_url), outpaintPrompt: source.outpaint_prompt,
    keyframeBridge: keyframe ? {
      referenceImages: keyframe.reference_images.map((url) => mediaUrl(url)),
      compiledKeyframePrompt: keyframe.compiled_keyframe_prompt, previewFallbackUrl: mediaUrl(keyframe.preview_fallback_url),
    } : null,
    directorIntent: source.director_intent, asmrCue: source.asmr_cue ?? "", sfxId: source.sfx_id ?? null,
    beatAlignedDurationSec: source.beat_aligned_duration_sec ?? source.duration_sec,
    transitionPreset: source.transition_preset ?? null,
    preActionPose: source.pre_action_pose,
    visualHookCue: source.visual_hook_cue,
    transitionEntryCue: source.transition_entry_cue,
    transitionExitCue: source.transition_exit_cue,
    eyeTraceEntry: source.eye_trace_entry, eyeTraceExit: source.eye_trace_exit,
    cameraPreset: cameraPreset(source.camera_movement), cameraMovement: source.camera_movement, cameraAngle: source.camera_angle,
    compiledPrompt: source.compiled_veo_prompt, compiledKeyframePrompt: source.compiled_keyframe_prompt,
    firstFrameUrl: mediaUrl(source.first_frame_url ?? source.first_frame_ref),
    lastFrameUrl: mediaUrl(source.last_frame_url ?? source.last_frame_ref),
    firstFramePackage: mapMorphFrame(source.first_frame_package), lastFramePackage: mapMorphFrame(source.last_frame_package),
    reuseKeyframeFrom: source.reuse_keyframe_from,
    morphPairQc: mapMorphPairQC(source.morph_pair_qc),
    generationMode: source.generation_mode,
    status: source.status, progress: source.progress, videoClipUrl: mediaUrl(source.video_url),
    actualDurationSec: source.actual_duration_sec, revisionHistory: versions, versionId: active?.id ?? null,
    source: active?.provider, diagnosis: source.diagnosis ? diagnosisFromServer[source.diagnosis] : undefined,
    error: source.error || undefined,
  };
}

const oldAudioFiles: Record<string, string> = {
  "ice_clink.wav": "sfx_ice_clink",
  "liquid_pour.wav": "sfx_liquid_pour",
  "soft_whoosh.wav": "sfx_whip_whoosh",
  "cafe_murmur.wav": "sfx_cafe_ambience",
};

export function mapTransition(source: ServerTransition): StudioTransition {
  const bridge = source.audio_bridge;
  return {
    fromShotId: source.from_shot_id, toShotId: source.to_shot_id, preset: source.preset,
    entryCue: source.entry_cue, exitCue: source.exit_cue,
    lockEyeTrace: source.eye_trace?.lock_to_incoming ?? false,
    visual: {
      durationSec: source.visual.duration_sec, beatSync: source.visual.beat_sync ?? false,
      requiresLastFrame: source.visual.requires_last_frame ?? false,
    },
    audioBridge: {
      type: bridge.type, leadSec: bridge.lead_sec, durationSec: bridge.duration_sec, gainDb: bridge.gain_db,
      sfxId: bridge.sfx_id ?? oldAudioFiles[bridge.sfx_file?.split("/").at(-1) ?? ""] ?? null,
      nativeTailSec: bridge.native_tail_sec,
      additionalCues: bridge.additional_cues?.map((cue) => ({
        sfxId: cue.sfx_id, leadSec: cue.lead_sec, durationSec: cue.duration_sec, gain: cue.gain,
      })),
    },
  };
}

export function mapKeyframeQC(source: ServerKeyframeQC): KeyframeQCReport {
  return {
    ready: source.ready,
    morphPairQc: mapMorphPairQC(source.morph_pair_qc),
    shots: source.shots.map((row) => ({
      shotId: row.shot_id, warnings: row.warnings, blocking: row.blocking,
      borderArtifactWarning: row.border_artifact_warning, centroid: row.centroid, deltaE: row.delta_e,
    })),
    pairs: source.pairs.map((pair) => ({
      fromShotId: pair.from_shot_id, toShotId: pair.to_shot_id, distance: pair.distance, warning: pair.warning,
    })),
  };
}

export function mapKeyframes(result: ServerKeyframePreparation) {
  return {
    shots: result.shots.map(mapShot), transitions: result.transitions.map(mapTransition),
    assets: result.assets.map(mapAsset), keyframeQc: mapKeyframeQC(result.qc),
  };
}

export function mapAudioCatalog(source: ServerAudioCatalog): AudioCatalog {
  return {
    bgmCatalog: source.bgm_catalog.map((track) => ({
      id: track.id, title: track.title, artist: track.artist, styleTags: track.style_tags,
      bpm: track.source_bpm ?? track.bpm, beatsPerBar: track.source_beats_per_bar ?? undefined,
      beatAnchorSec: track.beat_anchor_sec ?? undefined,
      hookStartSec: track.hook_start_sec, moodDesc: track.mood_desc, license: track.license,
      fileExists: track.file_exists, previewUrl: mediaUrl(track.preview_url), durationSec: track.duration_sec,
      placeholder: track.is_placeholder, attribution: track.attribution,
      displayTitle: track.display_title, displayArtist: track.display_artist, licenseNotice: track.license_notice,
    })),
    sfxCatalog: source.sfx_catalog.map((track) => ({
      id: track.id, name: track.name, category: track.category, defaultGain: track.default_gain,
      jCutLeadSec: track.j_cut_lead_sec, recommendedFor: track.recommended_for,
      fileExists: track.file_exists, previewUrl: mediaUrl(track.preview_url), placeholder: track.is_placeholder,
    })),
  };
}

export function mapClip(source: ServerShot): ClipResult {
  const revision = source.revision_history.find((item) => item.revision === source.active_revision);
  if (!source.video_url || !source.actual_duration_sec || !revision) {
    throw new Error("媒体服务尚未完成这个镜头。");
  }
  return {
    videoClipUrl: mediaUrl(source.video_url), durationSec: source.actual_duration_sec, renderEffect: revision.render_effect,
    provider: fromSource(revision.provider), serverRevision: revision.revision,
  };
}

export function mapJob(job: ServerJob): StudioJob {
  return {
    jobId: job.job_id, status: job.status, stage: job.stage, progress: job.progress,
    message: job.message, videoUrl: mediaUrl(job.video_url), durationSec: job.duration_sec,
    sources: job.sources.map(fromSource), socialCopy: job.social_copy ?? undefined, musicCredit: job.music_credit,
  };
}

export function serverBrief(brief: StudioBrief) {
  return {
    product_name: brief.productName, selling_points: brief.sellingPoints, promo_cta: brief.promoText,
    style: brief.style, target_duration_sec: brief.targetDurationSec,
    ...(brief.style === "nature_morph" && { nature_morph_profile_override: brief.natureMorphProfileOverride ?? null }),
  };
}

export function serverAudio(audio: StudioProject["audio"]) {
  return {
    bgm_track_id: audio.bgmTrackId, bgm_hook_start_sec: audio.bgmHookStartSec,
    bgm_volume: audio.bgmVolume, asmr_volume: audio.asmrVolume,
    enable_transition_sfx: audio.enableTransitionSfx, show_end_card: audio.showEndCard,
    end_card_subtext: audio.endCardSubtext,
  };
}

export function serverAsset(asset: AssetItem): ServerAsset {
  const profile = asset.assetProfile;
  const quality = asset.qualityReport;
  const cup = asset.cupGeometry || "the original vessel in the merchant photograph";
  const liquid = asset.liquidVisual || "the drink surface, color, layers and visible ingredients";
  return {
    asset_id: asset.id, filename: (asset.name || "商品参考图").slice(0, 255),
    raw_url: asset.originalUrl, normalized_url: asset.normalizedFrameUrl,
    alternate_normalized_url: asset.alternateNormalizedFrameUrl ?? null,
    width: 1080, height: 1920,
    dominant_palette: asset.visionTags.dominantColors,
    cup_geometry: cup,
    liquid_visual: liquid,
    lighting: asset.visionTags.lighting,
    eye_trace: asset.eyeTrace || [0.5, 0.46],
    cup_geometry_confirmed: asset.cupGeometryConfirmed || false,
    liquid_visual_confirmed: asset.liquidVisualConfirmed || false,
    original_url: asset.originalUrl, cutout_url: asset.cutoutUrl, mask_url: asset.maskUrl,
    dominant_lab: asset.dominantLab, bbox: asset.bbox, centroid: asset.centroid,
    cup_aspect_ratio: asset.cupAspectRatio, cutout_engine: asset.cutoutEngine,
    quality_warnings: asset.qualityWarnings,
    quality_report: quality ? {
      width: quality.width, height: quality.height, short_edge: quality.shortEdge,
      laplacian_variance: quality.laplacianVariance, mean_brightness: quality.meanBrightness, warnings: quality.warnings,
    } : null,
    asset_profile: profile ? {
      asset_id: asset.id, camera_angle: profile.cameraAngle, drink_state: profile.drinkState,
      has_visible_logo: profile.hasVisibleLogo, classification_source: profile.classificationSource,
      cup_geometry: cup, liquid_visual: liquid, original_url: asset.originalUrl,
      dominant_palette: asset.visionTags.dominantColors, dominant_lab: asset.dominantLab ?? [],
      cutout_url: asset.cutoutUrl, mask_url: asset.maskUrl, quality_warnings: asset.qualityWarnings ?? [],
    } : null,
  };
}

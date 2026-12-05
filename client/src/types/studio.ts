export type StudioMode = "atelier" | "storyboard" | "edit";
export type VisualStyle = "fresh_healing" | "warm_film" | "flash_promo" | "nature_morph";
export type StudioStyle = VisualStyle;
export type RunnerProvider = "mock" | "google_flow_bridge" | "flow_playwright";
export type Provider = RunnerProvider | "veo_api";
export type ShotRole = "hook" | "detail" | "detail_morph" | "scene" | "cta";
export type ShotStatus = "pending" | "queued" | "generating" | "ready" | "error";
export type CameraPreset = "slow_push" | "overhead_orbit" | "handheld_follow" | "locked_macro";
export type DiagnosisId = "cup_deformed" | "motion_stiff" | "lighting_flat" | "alternate_angle" | "transition_jarring" | "morph_abrupt";
export type AssetAngle = "eye_level" | "angle_45" | "top_down" | "closeup";
export type DrinkState = "finished_hero" | "in_making" | "multi_cup" | "store_scene";
export type KeyframeTrack = "track_a_pixel_lock" | "track_b_recompose" | "reuse_previous_last_frame";
export type KeyframeRole = "first" | "last";
export type NatureMorphProfile = "matcha_botanical" | "espresso_caramel" | "citrus_sparkling" | "berry_floral" | "watermelon_salt_lake";

export interface AssetProfile {
  cameraAngle: AssetAngle;
  drinkState: DrinkState;
  hasVisibleLogo: boolean;
  classificationSource?: "heuristic" | "gemini" | "manual";
  dominantPalette: string[];
}

export type AssetProfilePatch = Partial<Pick<AssetProfile, "cameraAngle" | "drinkState" | "hasVisibleLogo">> & {
  cupGeometry?: string;
  liquidVisual?: string;
};

export interface KeyframeBridgePackage {
  referenceImages: string[];
  compiledKeyframePrompt: string;
  previewFallbackUrl: string;
}

export interface MorphFramePackage {
  keyframeId: "K2" | "K3";
  referenceKeyframeId?: "K2" | null;
  referenceImages: string[];
  compiledKeyframePrompt: string;
  previewFallbackUrl: string | null;
  dominantPalette: string[];
}

export interface MorphPairQC {
  status: "pass" | "warning" | null;
  deltaE: number | null;
  warnings: string[];
}

export interface KeyframeQCReport {
  ready: boolean;
  morphPairQc?: MorphPairQC | null;
  shots: {
    shotId: string;
    warnings: string[];
    blocking: boolean;
    borderArtifactWarning: boolean;
    centroid?: [number, number] | null;
    deltaE?: number | null;
  }[];
  pairs: {
    fromShotId: string;
    toShotId: string;
    distance?: number | null;
    warning?: string | null;
  }[];
}

export interface VisionTags {
  cupType: string;
  dominantColors: string[];
  lighting: string;
}

export interface AssetItem {
  id: string;
  name?: string;
  originalUrl: string;
  normalizedFrameUrl: string;
  alternateNormalizedFrameUrl?: string | null;
  useNormalized: boolean;
  visionTags: VisionTags;
  cupGeometry?: string;
  cupGeometryConfirmed?: boolean;
  liquidVisual?: string;
  liquidVisualConfirmed?: boolean;
  eyeTrace?: [number, number];
  cutoutUrl?: string | null;
  maskUrl?: string | null;
  dominantLab?: [number, number, number][];
  bbox?: [number, number, number, number] | null;
  centroid?: [number, number] | null;
  cupAspectRatio?: number | null;
  cutoutEngine?: "rembg" | "grabcut_fallback" | "source_alpha" | null;
  qualityReport?: {
    width: number; height: number; shortEdge: number; laplacianVariance: number; meanBrightness: number; warnings: string[];
  } | null;
  qualityWarnings?: string[];
  assetProfile?: AssetProfile | null;
  awaitingProcessing?: boolean;
}

export interface ShotRevision {
  renderEffect?: "salt_lake_morph" | null;
  id: string;
  serverRevision?: number;
  videoClipUrl: string;
  actualDurationSec: number;
  provider: Provider;
  createdAt: string;
  compiledPrompt: string;
  cameraPreset: CameraPreset;
  cameraAngle?: string;
  cameraMovement?: string;
  directorIntent: string;
  diagnosis?: DiagnosisId;
}

export interface ShotItem {
  id: string;
  index: number;
  title: string;
  role: ShotRole;
  durationSec: number;
  referenceAssetId: string | null;
  subjectReferenceAssetId?: string | null;
  keyframeTrack?: KeyframeTrack | null;
  keyframeUrl?: string | null;
  keyframeCameraAngle?: string | null;
  keyframeBridge?: KeyframeBridgePackage | null;
  keyframeCentroid?: [number, number] | null;
  outpaintMaskUrl?: string | null;
  outpaintPrompt?: string | null;
  directorIntent: string;
  asmrCue: string;
  sfxId: string | null;
  beatAlignedDurationSec: number;
  transitionPreset: string | null;
  preActionPose?: string;
  visualHookCue?: string;
  transitionEntryCue?: string;
  transitionExitCue?: string;
  eyeTraceEntry?: [number, number];
  eyeTraceExit?: [number, number];
  cameraPreset: CameraPreset;
  cameraAngle?: string;
  cameraMovement?: string;
  generationMode?: "image_to_video" | "first_last_frame";
  firstFrameUrl?: string | null;
  lastFrameUrl?: string | null;
  firstFramePackage?: MorphFramePackage | null;
  lastFramePackage?: MorphFramePackage | null;
  reuseKeyframeFrom?: "shot_2_last" | null;
  morphPairQc?: MorphPairQC | null;
  compiledKeyframePrompt?: string;
  compiledPrompt: string;
  status: ShotStatus;
  progress: number;
  videoClipUrl: string | null;
  revisionHistory: ShotRevision[];
  versionId: string | null;
  actualDurationSec: number | null;
  source?: Provider;
  diagnosis?: DiagnosisId;
  error?: string;
}

export interface StudioBrief {
  productName: string;
  sellingPoints: string[];
  promoText: string;
  style: StudioStyle;
  targetDurationSec: number;
  natureMorphProfileOverride?: NatureMorphProfile | null;
}

export interface AudioSettings {
  bgmTrackId: string | null;
  bgmHookStartSec: number | null;
  bgmVolume: number;
  asmrVolume: number;
  enableTransitionSfx: boolean;
  showEndCard: boolean;
  endCardSubtext: string | null;
}

export interface StudioTransition {
  fromShotId: string;
  toShotId: string;
  preset: string;
  entryCue: string;
  exitCue: string;
  lockEyeTrace: boolean;
  visual: {
    durationSec: number;
    beatSync: boolean;
    requiresLastFrame: boolean;
  };
  audioBridge: {
    type: "none" | "j_cut" | "l_cut" | "cut";
    sfxId?: string | null;
    leadSec: number;
    durationSec?: number;
    gainDb?: number;
    nativeTailSec?: number;
    additionalCues?: { sfxId: string; leadSec: number; durationSec: number; gain: number }[];
  };
}

export interface BgmTrack {
  id: string;
  title: string;
  artist: string;
  styleTags: StudioStyle[];
  bpm: number;
  beatsPerBar?: number;
  beatAnchorSec?: number;
  hookStartSec: number;
  moodDesc: string;
  license: string;
  fileExists: boolean;
  previewUrl: string | null;
  durationSec?: number | null;
  placeholder: boolean;
  attribution: string | null;
  displayTitle: string | null;
  displayArtist: string | null;
  licenseNotice?: string | null;
}

export interface SfxTrack {
  id: string;
  name: string;
  category: "asmr" | "transition" | "ambience";
  defaultGain: number;
  jCutLeadSec: number;
  recommendedFor: string[];
  fileExists: boolean;
  previewUrl: string | null;
  placeholder: boolean;
}

export interface AudioCatalog {
  bgmCatalog: BgmTrack[];
  sfxCatalog: SfxTrack[];
}

export interface StudioProject extends StudioBrief {
  activeMode: StudioMode;
  provider: Provider;
  selectedShotId: string | null;
  copilotOpen: boolean;
  assets: AssetItem[];
  shots: ShotItem[];
  transitions: StudioTransition[];
  keyframeQc?: KeyframeQCReport | null;
  audio: AudioSettings;
}

export type CopilotMessageType = "text" | "reasoning" | "style_selector" | "shot_action_card";

export interface CopilotMessage {
  id: string;
  type: CopilotMessageType;
  role: "assistant" | "user";
  content: string;
  shotId?: string;
  previousShot?: ShotItem;
  updatedShot?: ShotItem;
  undone?: boolean;
}

export interface ClipResult {
  renderEffect?: ShotRevision["renderEffect"];
  videoClipUrl: string;
  durationSec: number;
  provider: Provider;
  serverRevision?: number;
}

export interface StudioFlowPackage {
  projectId: string;
  shotId: string;
  revision: number;
  requestedAt?: string;
  firstFrameUrl: string | null;
  lastFrameUrl: string | null;
  compiledPrompt: string;
  targetFilename: string;
  recommendedClipSec: number;
  generationMode: "image_to_video" | "first_last_frame";
  provider: RunnerProvider;
  model: string;
  watching: boolean;
}

export interface StudioProjectEvent {
  type: string;
  projectId?: string;
  shotId?: string;
  revision?: number;
  shot?: ShotItem;
  shots?: ShotItem[];
  flowPackage?: StudioFlowPackage;
  flowPackages?: StudioFlowPackage[];
  clip?: ClipResult;
  status?: ShotStatus;
  progress?: number;
  reason?: string | null;
  message?: string | null;
  job?: StudioJob;
}

export interface StudioJob {
  jobId: string;
  status: "queued" | "rendering" | "ready" | "failed";
  progress: number;
  stage: string;
  message?: string | null;
  videoUrl?: string | null;
  durationSec?: number | null;
  sources?: Provider[] | null;
  musicCredit?: string | null;
  clip?: ClipResult | null;
  socialCopy?: { titles: string[]; body: string; tags: string[] } | null;
}

export type StudioMode = "atelier" | "storyboard" | "edit";
export type StudioStyle = "fresh_healing" | "warm_film" | "flash_promo";
export type RunnerProvider = "mock" | "google_flow_bridge" | "flow_playwright";
export type Provider = RunnerProvider | "veo_api";
export type ShotRole = "hook" | "detail" | "scene" | "cta";
export type ShotStatus = "pending" | "queued" | "generating" | "ready" | "error";
export type CameraPreset = "slow_push" | "overhead_orbit" | "handheld_follow" | "locked_macro";
export type DiagnosisId = "cup_deformed" | "motion_stiff" | "lighting_flat" | "alternate_angle" | "transition_jarring";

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
}

export interface ShotRevision {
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
  firstFrameUrl?: string | null;
  lastFrameUrl?: string | null;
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

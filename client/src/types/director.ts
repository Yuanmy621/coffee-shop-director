export type WorkspaceStage =
  | "IDLE"
  | "INGESTING"
  | "STORYBOARD_REVIEW"
  | "GENERATING_VIDEO"
  | "PREVIEW_AND_EDIT"
  | "EXPORTED";

export type ShotStatus =
  "PENDING" | "QUEUED" | "RENDERING" | "COMPLETED" | "FAILED";
export type ProviderMode = "mock" | "veo_api" | "flow_bridge";
export type StyleId = "fresh_healing" | "warm_vlog" | "flash_promo";
export type DiagnosisTag =
  "CUP_DEFORMED" | "TOO_STATIC" | "TOO_DARK" | "MOTION_TOO_FAST" | "CUSTOM";

export interface CreativeBrief {
  product_name: string;
  selling_points: string[];
  priority_map: Partial<Record<"P0" | "P1" | "P2", string>>;
  promo_hook: string;
  style_id: StyleId | null;
  target_duration: number;
  aspect_ratio: "9:16";
}

export interface VisualAnchor {
  cup_type: string;
  liquid_layers: string;
  has_logo: boolean;
  dominant_hex: string;
  temperature_type: "iced" | "hot";
}

export interface Asset {
  asset_id: string;
  raw_url: string;
  normalized_url: string;
  width: number;
  height: number;
  normalize_strategy: "smart_crop" | "outpaint";
  visual_anchor: VisualAnchor;
}

export interface ShotVersion {
  version: number;
  video_url: string;
  duration_actual: number;
  provider: ProviderMode;
  diagnosis_tag: DiagnosisTag | null;
  created_at: string;
}

export interface ShotTask {
  shot_id: string;
  order: number;
  role: string;
  duration: number;
  ref_asset_id: string;
  visual_summary: string;
  director_note: string;
  veo_prompt: string;
  negative_prompt: string;
  status: ShotStatus;
  error_message: string | null;
  qa_flag: "PASS" | "NEEDS_REVIEW" | null;
  active_version: number | null;
  versions: ShotVersion[];
}

export interface QuickOption {
  value: string;
  label: string;
  desc: string;
}

export interface Message {
  message_id: string;
  role: "assistant" | "user";
  content: string;
  widget: {
    type: "single_select";
    field: string;
    options: QuickOption[];
  } | null;
  created_at: string;
}

export interface SocialCopy {
  title: string;
  body: string;
  tags: string[];
}

export interface FinalShotTiming {
  shot_id: string;
  duration: number;
}

export interface Project {
  project_id: string;
  stage: WorkspaceStage;
  provider_mode: ProviderMode;
  created_at: string;
  updated_at: string;
  brief: CreativeBrief;
  assets: Asset[];
  shots: ShotTask[];
  messages: Message[];
  final_video_url: string | null;
  final_timeline?: FinalShotTiming[];
  social_copy: SocialCopy | null;
}

export interface ApiErrorBody {
  code: string;
  message: string;
  detail?: unknown;
}

export type ApiResponse<T> =
  | { ok: true; data: T; request_id: string }
  | { ok: false; error: ApiErrorBody; request_id: string };

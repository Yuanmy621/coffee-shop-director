import { SHOT_ROLES, compileLocalStoryboard, defaultAudio, defaultSoundCue, planTransitions, suggestBeatDurations } from "@/lib/studio";
import type { CameraPreset, CopilotMessage, DiagnosisId, Provider, ShotItem, ShotRole, StudioProject } from "@/types/studio";
import { mediaUrl } from "./apiClient";
import type { ApiResponse, Project, ProviderMode } from "@/types/director";

const projectIdPattern = /^proj_\d{8}_[a-z0-9]{4}$/;
const providers: Record<ProviderMode, Provider> = { mock: "mock", veo_api: "veo_api", flow_bridge: "google_flow_bridge" };
const roles: ShotRole[] = ["hook", "detail", "scene", "cta"];
const cameras: Record<ShotRole, CameraPreset> = {
  hook: "slow_push", detail: "locked_macro", detail_morph: "locked_macro", scene: "handheld_follow", cta: "overhead_orbit",
};
const diagnoses: Record<string, DiagnosisId> = {
  CUP_DEFORMED: "cup_deformed", TOO_STATIC: "motion_stiff", TOO_DARK: "lighting_flat", MOTION_TOO_FAST: "alternate_angle",
};

function linkedId() {
  const linked = new URLSearchParams(location.search).get("project");
  if (linked && projectIdPattern.test(linked)) return linked;
  try {
    const saved = localStorage.getItem("coffee-shop-director.project");
    return saved && projectIdPattern.test(saved) ? saved : null;
  } catch {
    return null;
  }
}

export async function readLegacyProject(): Promise<(StudioProject & { messages: CopilotMessage[] }) | null> {
  const id = linkedId();
  if (!id) return null;
  const origin = (import.meta.env.VITE_API_ORIGIN || "").replace(/\/$/, "");
  const response = await fetch(`${origin}/api/v1/projects/${encodeURIComponent(id)}`, { signal: AbortSignal.timeout(5_000) });
  if (!response.ok || !response.headers.get("content-type")?.includes("json")) return null;
  const body: ApiResponse<Project> = await response.json();
  if (!body.ok) return null;
  const { brief, assets, shots, messages, stage, provider_mode: provider } = body.data;
  const style = brief.style_id === "warm_vlog" ? "warm_film" : brief.style_id || "fresh_healing";

  const migrated: ShotItem[] = [...shots].sort((a, b) => a.order - b.order).map((shot, i) => {
    const role = roles.includes(shot.role as ShotRole) ? shot.role as ShotRole : roles[i];
    const prompt = [shot.veo_prompt, shot.negative_prompt && `Avoid: ${shot.negative_prompt}`].filter(Boolean).join("\n\n");
    const revisionHistory = shot.versions.map((version) => ({
      id: `${shot.shot_id}-v${version.version}`, videoClipUrl: mediaUrl(version.video_url),
      actualDurationSec: version.duration_actual, provider: providers[version.provider],
      createdAt: version.created_at, compiledPrompt: prompt, directorIntent: shot.director_note,
      cameraPreset: cameras[role], diagnosis: version.diagnosis_tag ? diagnoses[version.diagnosis_tag] : undefined,
    }));
    const current = revisionHistory.find((version) => version.id === `${shot.shot_id}-v${shot.active_version}`);
    return {
      id: shot.shot_id, index: i + 1, title: SHOT_ROLES[role], role, durationSec: shot.duration,
      referenceAssetId: shot.ref_asset_id, directorIntent: shot.director_note,
      asmrCue: defaultSoundCue(style, role), sfxId: null, beatAlignedDurationSec: shot.duration,
      transitionPreset: null, cameraPreset: cameras[role],
      compiledPrompt: prompt, status: current ? "ready" : "pending", progress: current ? 100 : 0,
      videoClipUrl: current?.videoClipUrl ?? null, revisionHistory,
      versionId: current?.id ?? null, actualDurationSec: current?.actualDurationSec ?? null,
      source: current?.provider, diagnosis: current?.diagnosis,
    };
  });

  const audio = defaultAudio(style);
  const draft: StudioProject & { messages: CopilotMessage[] } = {
    activeMode: ["PREVIEW_AND_EDIT", "EXPORTED"].includes(stage) && migrated.length
      ? "edit" : migrated.length ? "storyboard" : "atelier",
    productName: brief.product_name || "我的咖啡新品",
    sellingPoints: brief.selling_points,
    promoText: brief.promo_hook,
    style,
    targetDurationSec: [15, 20, 25, 30].reduce((best, number) =>
      Math.abs(number - brief.target_duration) < Math.abs(best - brief.target_duration) ? number : best, 20),
    provider: providers[provider], copilotOpen: true, selectedShotId: null,
    assets: assets.map((asset) => ({
      id: asset.asset_id, originalUrl: mediaUrl(asset.raw_url), normalizedFrameUrl: mediaUrl(asset.normalized_url),
      useNormalized: true, visionTags: {
        cupType: asset.visual_anchor.cup_type,
        lighting: "参考图光线",
        dominantColors: [asset.visual_anchor.dominant_hex],
      },
    })),
    shots: suggestBeatDurations(migrated, audio), transitions: planTransitions(style, migrated),
    messages: messages.map((item) => ({
      id: item.message_id, role: item.role, type: item.widget?.field === "style_id" ? "style_selector" : "text", content: item.content,
    })),
    audio,
  };
  draft.shots = compileLocalStoryboard(draft, draft.shots, draft.assets, draft.transitions);
  return draft;
}

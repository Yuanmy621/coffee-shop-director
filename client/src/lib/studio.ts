import type {
  AssetItem, AudioSettings, CameraPreset, DiagnosisId, ShotItem, ShotRole,
  StudioBrief, StudioProject, StudioStyle, StudioTransition,
} from "@/types/studio";
import cinematography from "../../../coffee-director-server/skills/coffee-cinematography/templates.json";
import vocabulary from "../../../coffee-director-server/skills/coffee-cinematography/camera_vocabulary.json";
import transitionLibrary from "../../../coffee-director-server/skills/ad-transitions/ffmpeg_presets.json";
import diagnosisRules from "../../../coffee-director-server/skills/veo-diagnosis-qc/patches.json";
import bgmCatalog from "../../../server/data/bgm_catalog.json";
import { mapTransition, type ServerTransition } from "@/services/studioProjectProtocol";

export const STYLE_OPTIONS: { id: StudioStyle; label: string; description: string; color: string }[] = [
  { id: "fresh_healing", label: "清爽治愈", description: "冷饮特写 · 轻盈呼吸感", color: "var(--accent-matcha)" },
  { id: "warm_film", label: "暖调探店", description: "午后逆光 · 慢节奏叙事", color: "var(--accent-amber)" },
  { id: "flash_promo", label: "限时促销", description: "快切钩子 · 强到店转化", color: "var(--accent-berry)" },
];

export const SHOT_ROLES: Record<ShotRole, string> = {
  hook: "开场钩子", detail: "液态特写", scene: "场景治愈", cta: "优惠收口",
};

export const CAMERA_OPTIONS: { id: CameraPreset; label: string; direction: string }[] = [
  { id: "slow_push", label: "缓慢推近", direction: "Slow, stabilized macro dolly-in, stopping on an appetizing detail." },
  { id: "overhead_orbit", label: "俯拍旋转", direction: "Controlled overhead arc around the centered cup with a level horizon." },
  { id: "handheld_follow", label: "手持自然跟拍", direction: "A gentle stabilized handheld follow with subtle parallax and natural rhythm." },
  { id: "locked_macro", label: "定格特写", direction: "Locked macro shot, holding focus while condensation and liquid naturally move." },
];
export const CAMERAS = CAMERA_OPTIONS;

export const DEFAULT_BGM: Record<StudioStyle, string> = {
  fresh_healing: "fresh_affogato", warm_film: "warm_bossa_antigua", flash_promo: "promo_you_got_jazz",
};

export function defaultAudio(style: StudioStyle): AudioSettings {
  return {
    bgmTrackId: DEFAULT_BGM[style], bgmHookStartSec: null, bgmVolume: .78, asmrVolume: .45,
    enableTransitionSfx: true, showEndCard: true, endCardSubtext: null,
  };
}

const roles: ShotRole[] = ["hook", "detail", "scene", "cta"];
type EyePosition = [number, number];
const eyeAnchor = ([x, y]: EyePosition) =>
  `${Math.round(x * 100)}% across and ${Math.round(y * 100)}% down the portrait frame`;

function draftEyePosition(style: StudioStyle, role: ShotRole, asset?: AssetItem): EyePosition {
  const [x, y] = roleBlueprint(style, role).eye_trace_entry;
  return asset?.eyeTrace ?? [x, y];
}
const movementForPreset = {
  slow_push: "motivated_push_in", overhead_orbit: "micro_arc_15",
  handheld_follow: "handheld_gentle_follow", locked_macro: "locked_macro",
} as const;
const presetForMovement: Record<string, CameraPreset> = {
  overhead_micro_push: "slow_push", slow_dolly_in: "slow_push", motivated_push_in: "slow_push",
  crash_zoom_in: "slow_push", micro_arc_15: "overhead_orbit", handheld_gentle_follow: "handheld_follow",
  short_motivated_follow: "handheld_follow", first_person_walk: "handheld_follow", locked_macro: "locked_macro",
  locked_tripod: "locked_macro", rack_focus_bokeh: "locked_macro",
};

function roleBlueprint(style: StudioStyle, role: ShotRole) {
  return cinematography.styles[style].shots[roles.indexOf(role)];
}

export function nextLocalCameraAngle(style: StudioStyle, shot: ShotItem, shots: ShotItem[]) {
  const angleFor = (item: ShotItem) => item.cameraAngle ?? roleBlueprint(style, item.role).camera_angle;
  const current = angleFor(shot);
  const cycle = vocabulary.angle_cycle;
  const offset = cycle.indexOf(current) + 1;
  const candidates = [...cycle.slice(offset), ...cycle.slice(0, offset)].filter((angle) => angle !== current);
  const used = new Set([
    ...shots.filter((item) => item.id !== shot.id).map(angleFor),
    ...shot.revisionHistory.map((item) => item.cameraAngle),
  ]);
  return candidates.find((angle) => !used.has(angle)) ?? candidates[0] ?? current;
}

export function defaultSoundCue(style: StudioStyle, role: ShotRole) {
  return roleBlueprint(style, role).asmr_cue;
}

export function suggestBeatDurations(shots: ShotItem[], audio: AudioSettings): ShotItem[] {
  const edited = shots.reduce((total, shot) => total + shot.durationSec, 0);
  if (!edited) return shots;
  const fps = 30;
  const total = Math.round(Math.min(25, Math.max(15, edited)) * fps);
  const music = bgmCatalog.find((item) => item.id === audio.bgmTrackId);
  const bar = music ? (60 / music.bpm) * 4 : 0;
  const hook = music?.hook_start_sec ?? 0;
  const phase = bar ? (((hook - (audio.bgmHookStartSec ?? hook)) % bar) + bar) % bar : 0;
  const grid = bar ? Array.from({ length: Math.ceil(total / (bar * fps)) }, (_, index) =>
    Math.round((phase + index * bar) * fps)) : [];
  const minimum = Math.min(2 * fps, Math.floor(total / shots.length));
  let elapsed = 0;
  let previous = 0;
  return shots.map((shot, index) => {
    elapsed += shot.durationSec;
    const low = previous + minimum;
    const high = total - (shots.length - index - 1) * minimum;
    const desired = Math.min(high, Math.max(low, Math.round(elapsed * total / edited)));
    const candidates = grid.filter((point) => low <= point && point <= high);
    const cut = index === shots.length - 1 ? total : candidates.slice(1).reduce(
      (best, point) => Math.abs(point - desired) < Math.abs(best - desired) ? point : best,
      candidates[0] ?? desired,
    );
    const beatAlignedDurationSec = (cut - previous) / fps;
    previous = cut;
    return { ...shot, beatAlignedDurationSec };
  });
}

export function planTransitions(style: StudioStyle, shots: ShotItem[]): StudioTransition[] {
  const directions = cinematography.styles[style].transitions;
  const presets = transitionLibrary.presets;
  return shots.slice(0, -1).map((shot, index) => {
    const next = shots[index + 1];
    const roleIndex = roles.indexOf(shot.role);
    const baseline = (roles[roleIndex + 1] === next.role ? directions[roleIndex]?.preset : null) ?? "clean_hard_cut";
    const requested = shot.transitionPreset || baseline;
    const preset = requested in presets ? requested as keyof typeof presets : "clean_hard_cut";
    const configured = presets[preset];
    const cues = preset !== baseline && "alternate_cues" in configured && configured.alternate_cues
      ? configured.alternate_cues : configured;
    return mapTransition({
      from_shot_id: shot.id, to_shot_id: next.id, preset,
      entry_cue: cues.entry_cue, exit_cue: cues.exit_cue,
      eye_trace: configured.eye_trace,
      visual: configured.visual,
      audio_bridge: configured.audio_bridge as ServerTransition["audio_bridge"],
    });
  });
}

export const DIAGNOSES: Record<DiagnosisId, {
  label: string; positive: string[]; lighting_spec?: string; camera_movement?: string;
}> = {
  cup_deformed: diagnosisRules.patches.cup_distorted,
  motion_stiff: diagnosisRules.patches.too_static,
  lighting_flat: diagnosisRules.patches.lighting_dull,
  alternate_angle: diagnosisRules.patches.change_angle,
  transition_jarring: diagnosisRules.patches.transition_jarring,
};

export function assetFrame(asset?: AssetItem | null) {
  if (!asset) return "";
  return asset.useNormalized ? asset.normalizedFrameUrl || asset.originalUrl : asset.originalUrl;
}

const directionHints = [
  { pattern: /慢|slow/i, direction: "Slow the motion into an intentional, stabilized take. Retain natural liquid momentum." },
  { pattern: /流|丝|倒|pour|flow/i, direction: "Emphasize the tactile, continuous pour and visible liquid strands, with convincing surface tension." },
  { pattern: /快|动感|fast|snappy/i, direction: "Begin movement immediately and use a tighter, rhythmic commercial beat." },
  { pattern: /暖|亮|光|warm|light/i, direction: "Use luminous window backlight, clean specular highlights and soft fill." },
  { pattern: /近|细节|特写|macro|detail/i, direction: "Move closer to the cup and reserve the focus plane for ice, condensation and liquid layers." },
  { pattern: /稳|杯|变形|logo|cup/i, direction: "Keep the cup in frame with stable geometry, an accurate rim and undistorted original markings." },
];

export function cinematicDirection(instruction = "") {
  if (/^[\x20-\x7e]+$/.test(instruction)) return instruction;
  return directionHints.filter(({ pattern }) => pattern.test(instruction)).map(({ direction }) => direction).join(" ");
}

export function compileLocalShot(brief: StudioBrief, shot: ShotItem, asset?: AssetItem, direction?: string): ShotItem {
  const design = cinematography.styles[brief.style];
  const recipe = roleBlueprint(brief.style, shot.role);
  const diagnosis = shot.diagnosis && DIAGNOSES[shot.diagnosis];
  const liquid = asset?.liquidVisual || cinematography.defaults.liquid_visual;
  const rules = cinematography.visual_hook_rules;
  const translate = (value: string) => rules.find(({ terms }) =>
    terms.some((term) => value.toLowerCase().includes(term.toLowerCase())))?.cue;
  const sellingCues = brief.sellingPoints.map(translate).filter(Boolean);
  const visualHookCue = [...new Set(sellingCues)].slice(0, 2).join(" and ")
    || translate(brief.productName) || translate(liquid) || recipe.visual_hook_cue;
  const palette = asset?.visionTags.dominantColors;
  const entryPosition = shot.eyeTraceEntry ?? draftEyePosition(brief.style, shot.role, asset);
  const shifted = (index: number) => Math.min(1, Math.max(0,
    recipe.eye_trace_exit[index] + entryPosition[index] - recipe.eye_trace_entry[index]));
  const exitPosition: EyePosition = shot.eyeTraceExit ?? [shifted(0), shifted(1)];
  const motion = diagnosis?.camera_movement || shot.cameraMovement || movementForPreset[shot.cameraPreset];
  const angle = shot.cameraAngle || recipe.camera_angle;
  const forCta = shot.role === "cta";
  const preActionPose = shot.preActionPose || recipe.pre_action_pose;
  const transitionEntryCue = shot.transitionEntryCue || cinematography.initial_entry_cue;
  const transitionExitCue = shot.transitionExitCue || cinematography.final_exit_cue;
  const framing = vocabulary.framing[recipe.framing as keyof typeof vocabulary.framing];
  const values: Record<string, string> = {
    product_name: brief.productName,
    cup_geometry: asset?.cupGeometry || cinematography.defaults.cup_geometry,
    liquid_visual: liquid,
    dominant_palette: (palette?.length ? palette : cinematography.defaults.dominant_palette).join(", "),
    store_vibe: cinematography.defaults.store_vibe,
    shot_size: framing,
    camera_angle: vocabulary.angles[angle as keyof typeof vocabulary.angles] ?? angle,
    camera_movement_veo: vocabulary.movements[motion as keyof typeof vocabulary.movements] ?? motion,
    eye_trace_anchor: eyeAnchor(entryPosition),
    eye_trace_exit_anchor: eyeAnchor(exitPosition),
    pre_action_pose: preActionPose.replace(/\.$/, ""),
    visual_hook_cue: visualHookCue,
    negative_space_rule: cinematography.negative_space_rules[forCta ? "cta" : "regular"],
    transition_entry_cue: transitionEntryCue,
    transition_exit_cue: transitionExitCue,
    first_last_frame_continuity: shot.firstFrameUrl && shot.lastFrameUrl ? `${cinematography.first_last_frame_cue} ` : "",
    primary_action: recipe.primary_action.replace(/\.$/, ""),
    secondary_ambient_motion: recipe.secondary_ambient_motion.replace(/\.?$/, "."),
    background_elements: recipe.background_elements,
    lighting_spec: diagnosis?.lighting_spec || recipe.lighting_spec,
    color_mood: recipe.color_mood,
    asmr_cue: shot.asmrCue || recipe.asmr_cue,
    ambience_cue: recipe.ambience_cue,
  };
  const fill = (template: string) => template.replace(/\{\{\s*([a-z_0-9]+)\s*\}\}/g, (_, key) =>
    values[key] ?? "").replace(/[ \t]+\n/g, "\n").replace(/ {2,}/g, " ").trim();
  let note = (direction ?? cinematicDirection(shot.directorIntent)).replace(/https?:\/\/\S+|(?:^|\s)\/(?:api|storage|demo)\/\S+/g, "");
  if (brief.promoText) note = note.replaceAll(brief.promoText, "");
  const compiledPrompt = [fill(design.veo_shot_template), note.trim(), ...(diagnosis?.positive ?? [])].filter(Boolean).join("\n\n");
  return {
    ...shot, preActionPose, visualHookCue, transitionEntryCue, transitionExitCue,
    eyeTraceEntry: entryPosition, eyeTraceExit: exitPosition,
    cameraAngle: angle, cameraMovement: motion, cameraPreset: presetForMovement[motion] ?? shot.cameraPreset,
    compiledKeyframePrompt: fill(design.keyframe_template), compiledPrompt,
  };
}

export function compileLocalStoryboard(
  brief: StudioBrief, shots: ShotItem[], assets: AssetItem[], transitions = planTransitions(brief.style, shots),
  options: { preserveDrafts?: boolean; onlyChanged?: boolean } = {},
) {
  const assetFor = (shot: ShotItem) => assets.find(({ id }) => id === shot.referenceAssetId);
  const frameAsset = (frame: string | null | undefined) => assets.find((item) =>
    frame && [item.normalizedFrameUrl, item.alternateNormalizedFrameUrl].includes(frame));
  let sharedOpening: string | undefined;
  return shots.map((shot, index) => {
    const asset = assetFor(shot);
    const entry = transitions[index - 1];
    const exit = transitions[index];
    const following = shots[index + 1];
    const followingAsset = following && assetFor(following);
    const firstFrameUrl = sharedOpening || asset?.normalizedFrameUrl || null;
    const openingAsset = frameAsset(firstFrameUrl) ?? asset;
    const lastFrameUrl = exit?.visual.requiresLastFrame && firstFrameUrl
      ? ((shot.referenceAssetId === following?.referenceAssetId && asset?.alternateNormalizedFrameUrl)
        || followingAsset?.normalizedFrameUrl || firstFrameUrl)
      : null;
    sharedOpening = lastFrameUrl || undefined;
    const eyeTraceEntry = draftEyePosition(brief.style, shot.role, openingAsset);
    const eyeTraceExit = following && (exit?.lockEyeTrace || lastFrameUrl)
      ? draftEyePosition(brief.style, following.role, frameAsset(lastFrameUrl) ?? followingAsset) : undefined;
    const legacyNote = shot.compiledPrompt.match(/\[Merchant direction\]\s*([\s\S]*?)(?=\n\[(?:Retake direction|Negative constraints)\]|$)/)?.[1];
    const result = compileLocalShot(brief, {
      ...shot, firstFrameUrl, lastFrameUrl, eyeTraceEntry, eyeTraceExit,
      transitionEntryCue: entry?.entryCue, transitionExitCue: exit?.exitCue,
    }, openingAsset, legacyNote);
    if (options.onlyChanged && shot.transitionEntryCue === result.transitionEntryCue
      && shot.transitionExitCue === result.transitionExitCue && shot.firstFrameUrl === firstFrameUrl
      && shot.lastFrameUrl === lastFrameUrl && shot.eyeTraceEntry?.every((value, axis) => value === result.eyeTraceEntry?.[axis])
      && shot.eyeTraceExit?.every((value, axis) => value === result.eyeTraceExit?.[axis])) return shot;
    const oldGenerated = shot.compiledPrompt.startsWith("[Cinematography]") ||
      shot.compiledPrompt.startsWith("Vertical 9:16 photorealistic specialty-coffee commercial");
    return options.preserveDrafts && shot.compiledPrompt && !oldGenerated
      ? { ...result, compiledPrompt: shot.compiledPrompt } : result;
  });
}

export function planLocally(brief: StudioBrief, assets: AssetItem[]): ShotItem[] {
  const duration = brief.targetDurationSec;
  const fps = 30;
  const referenceTotal = cinematography.styles[brief.style].shots.reduce((total, shot) => total + shot.duration_sec, 0);
  const frames = Math.round(duration * fps);
  const scaled = roles.map((role) => frames * roleBlueprint(brief.style, role).duration_sec / referenceTotal);
  const counts = scaled.map(Math.floor);
  const priority = scaled.map((_, index) => index).sort((a, b) => (scaled[b] - counts[b]) - (scaled[a] - counts[a]));
  priority.slice(0, frames - counts.reduce((total, count) => total + count, 0)).forEach((index) => { counts[index] += 1; });
  const shots = roles.map((role, i): ShotItem => {
    const recipe = roleBlueprint(brief.style, role);
    const seconds = counts[i] / fps;
    return {
      id: crypto.randomUUID(), index: i + 1, role, title: recipe.title, durationSec: seconds,
      referenceAssetId: assets.length ? assets[i % assets.length].id : null,
      directorIntent: recipe.movement_reason, asmrCue: recipe.asmr_cue, cameraPreset: presetForMovement[recipe.camera_movement],
      cameraAngle: recipe.camera_angle, cameraMovement: recipe.camera_movement,
      sfxId: recipe.sfx_id, beatAlignedDurationSec: seconds, transitionPreset: null,
      compiledPrompt: "", status: "pending", progress: 0,
      videoClipUrl: null, revisionHistory: [], versionId: null, actualDurationSec: null,
    };
  });
  return compileLocalStoryboard(brief, shots, assets);
}

export function makeSocialCopy(project: Pick<StudioProject, "productName" | "sellingPoints" | "promoText">) {
  const { productName, sellingPoints, promoText } = project;
  return {
    titles: [
      `在校园附近喝到一杯${productName} 🍵`,
      `给今天的下午，留一杯${productName}`,
      promoText ? `${productName}上新｜${promoText}` : `新品来了，第一口${productName}是什么味道？`,
    ],
    body: [
      `${productName}今天上新。 ${sellingPoints.filter(Boolean).join("，") || "给忙碌的下午一点喝咖啡的时间"}。`,
      promoText ? `来店点单可享「${promoText}」，把这一口分享给同伴。` : "路过小店，进来尝尝这杯新品。",
    ].join("\n\n"),
    tags: ["#校园咖啡", `#${productName.replace(/\s+/g, "")}`, "#咖啡店探店", "#新品上线"],
  };
}

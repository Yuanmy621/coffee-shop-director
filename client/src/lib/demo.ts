import type { AssetItem, CopilotMessage, ShotItem, StudioProject } from "@/types/studio";
import { compileLocalStoryboard, defaultAudio, planTransitions, suggestBeatDurations } from "./studio";

const demoAssets: AssetItem[] = [
  { id: "demo-product", name: "生椰抹茶 · 主杯", originalUrl: "/demo/product-original.jpg", normalizedFrameUrl: "/demo/product.jpg", useNormalized: true, visionTags: { cupType: "主杯特写", dominantColors: ["#738547", "#AB8A56", "#E9D5B2"], lighting: "自然窗光" } },
  { id: "demo-pour", name: "抹茶倾倒", originalUrl: "/demo/pour-original.jpg", normalizedFrameUrl: "/demo/pour.jpg", useNormalized: true, visionTags: { cupType: "倾倒镜头", dominantColors: ["#718637", "#D2A671", "#E5DAB6"], lighting: "柔和侧光" } },
  { id: "demo-studio", name: "咖啡店窗边", originalUrl: "/demo/studio-original.jpg", normalizedFrameUrl: "/demo/studio.jpg", useNormalized: true, visionTags: { cupType: "窗边主杯", dominantColors: ["#A58B58", "#D1AB70", "#6B703D"], lighting: "午后逆光" } },
  { id: "demo-detail", name: "冰块与奶沫", originalUrl: "/demo/detail-original.jpg", normalizedFrameUrl: "/demo/detail.jpg", useNormalized: true, visionTags: { cupType: "液态层次", dominantColors: ["#77883E", "#F1DFC3", "#9E7B4E"], lighting: "玻璃反光" } },
];

export const demoProject: StudioProject = {
  activeMode: "atelier",
  productName: "生椰海盐抹茶拿铁",
  sellingPoints: ["鲜抹茶入口回甘", "轻盈椰香与一撮海盐"],
  promoText: "第二杯半价",
  style: "fresh_healing",
  targetDurationSec: 20,
  provider: "mock",
  selectedShotId: null,
  copilotOpen: true,
  assets: demoAssets,
  shots: [],
  transitions: [],
  audio: defaultAudio("fresh_healing"),
};

const shotDetails = [
  { role: "hook", title: "抹茶入杯", durationSec: 3, referenceAssetId: "demo-pour", directorIntent: "前 3 秒用抹茶入杯的瞬间留住视线，抹茶流线与杯身都留在画面内。", asmrCue: "a close clean pour with one distinct ice clink", cameraPreset: "slow_push" },
  { role: "detail", title: "抹茶倾倒特写", durationSec: 5, referenceAssetId: "demo-detail", directorIntent: "把抹茶和椰奶的自然分层拍清楚，让海盐与椰香的卖点落在冰块和杯壁细节上。", asmrCue: "a soft liquid swirl and settling ice", cameraPreset: "locked_macro" },
  { role: "scene", title: "窗边小歇", durationSec: 6, referenceAssetId: "demo-studio", directorIntent: "稍微拉开视角，让窗影和石台交代咖啡店的午后氛围。", asmrCue: "quiet café room tone and settling ice", cameraPreset: "handheld_follow" },
  { role: "cta", title: "给朋友留一杯", durationSec: 6, referenceAssetId: "demo-product", directorIntent: "回到主杯正面，画面稳定停留，留好优惠角标的呼吸空间。", asmrCue: "one faint natural ice tick", cameraPreset: "overhead_orbit" },
] as const;

demoProject.shots = shotDetails.map((item, position) => {
  const id = `demo-shot-${position + 1}`;
  const versionId = `${id}-v1`;
  const videoClipUrl = `/demo/clips/shot_${position + 1}.mp4`;
  const shot: ShotItem = {
    ...item, id, index: position + 1, compiledPrompt: "",
    sfxId: null, beatAlignedDurationSec: item.durationSec, transitionPreset: null,
    status: "ready", progress: 100, videoClipUrl, revisionHistory: [],
    versionId, actualDurationSec: 8, source: "mock",
  };
  shot.revisionHistory = [{
    id: versionId, videoClipUrl, actualDurationSec: 8, provider: "mock",
    createdAt: "2026-11-30T00:00:00.000Z", compiledPrompt: "",
    cameraPreset: shot.cameraPreset, directorIntent: shot.directorIntent,
  }];
  return shot;
});

demoProject.transitions = planTransitions(demoProject.style, demoProject.shots);
demoProject.shots = suggestBeatDurations(
  compileLocalStoryboard(demoProject, demoProject.shots, demoAssets, demoProject.transitions), demoProject.audio,
).map((shot) => ({
  ...shot, revisionHistory: shot.revisionHistory.map((revision) => ({ ...revision, compiledPrompt: shot.compiledPrompt })),
}));

export const demoMessages: CopilotMessage[] = [
  { id: "opening", type: "text", role: "assistant", content: "生椰海盐抹茶拿铁的四镜脚本已准备好。现有片段是图片推拉，用来预览剪辑节奏和「第二杯半价」尾标。" },
  { id: "opening-reasoning", type: "reasoning", role: "assistant", content: "正式拍摄时，先让抹茶落入冰杯，再近拍椰乳和抹茶的流动。第三镜拉到窗边，最后留一拍给优惠。四镜都已有图生视频提示词。" },
  { id: "opening-style", type: "style_selector", role: "assistant", content: "这条短片想要什么光线和节奏？" },
];

import { Check, Clipboard, Download, Film, LoaderCircle } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { assetFrame, makeSocialCopy, shotVisualSource } from "@/lib/studio";
import { makeDownload, studioApi } from "@/services/apiClient";
import { useStudioStore } from "@/stores/useStudioStore";
import type { Provider, ShotItem, StudioJob, StudioProject } from "@/types/studio";
import { useAudioCatalog } from "../timeline/audio-scene";
import { StudioDialog } from "./StudioDialog";

const renderStages = [
  ["align", "对齐分镜与广告转场"],
  ["music", "截取轻音乐高潮段"],
  ["mix", "混音咖啡 ASMR 与声桥"],
  ["pack", "封装 1080×1920 成片"],
] as const;

const sourceLabels: Partial<Record<string, string>> = {
  mock: "本地生成",
  demo_still: "图片推拉（静帧演示）",
  salt_lake_morph: "本地转场（关键帧运镜与液纹形变）",
  google_flow_bridge: "Google Flow (Veo 3.1)",
  flow_playwright: "Google Flow 自动拍摄 (Veo 3.1)",
  veo_api: "Veo API 历史镜头",
};

function exportSources(shots: ShotItem[], reported?: Provider[] | null) {
  const visual = [...new Set(shots.map(shotVisualSource))];
  if (!reported?.length) return visual;
  const local = visual.filter((source) => source === "demo_still" || source === "salt_lake_morph" || source === "mock");
  return reported.flatMap((source): string[] => source === "mock" && local.length ? local : [source]);
}

function outputLabel(sources: string[]) {
  if (sources.length === 1) {
    if (sources[0] === "salt_lake_morph") return "本地转场成片";
    if (sources[0] === "demo_still") return "静帧演示";
  }
  return "成片";
}

function deliveryFingerprint(project: Pick<StudioProject, "productName" | "promoText" | "assets" | "shots" | "audio" | "transitions">) {
  return JSON.stringify([
    project.productName, project.promoText, project.audio, project.transitions,
    project.assets.map(({ id, useNormalized }) => [id, useNormalized]),
    project.shots.map(({ id, referenceAssetId, durationSec, sfxId, transitionPreset, versionId, videoClipUrl }) =>
      [id, referenceAssetId, durationSec, sfxId, transitionPreset, versionId, videoClipUrl]),
  ]);
}

async function copyText(content: string, label: string) {
  try {
    await navigator.clipboard.writeText(content);
    toast.success(label);
  } catch {
    toast.error("剪贴板不可用，可以选中文字手动复制。");
  }
}

export function ExportModal() {
  const open = useStudioStore((state) => state.exportOpen);
  const setOpen = useStudioStore((state) => state.setExportOpen);
  const dark = useStudioStore((state) => state.activeMode === "edit");
  const productName = useStudioStore((state) => state.productName);
  const promoText = useStudioStore((state) => state.promoText);
  const sellingPoints = useStudioStore((state) => state.sellingPoints);
  const assets = useStudioStore((state) => state.assets);
  const shots = useStudioStore((state) => state.shots);
  const transitions = useStudioStore((state) => state.transitions);
  const audio = useStudioStore((state) => state.audio);
  const { catalog } = useAudioCatalog(open);
  const fingerprint = deliveryFingerprint({ productName, promoText, assets, shots, audio, transitions });
  const firstShot = shots[0];
  const poster = assetFrame(assets.find((asset) => asset.id === firstShot?.referenceAssetId));
  const [job, setJob] = useState<StudioJob | null>(null);
  const [renderFingerprint, setRenderFingerprint] = useState("");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const [downloading, setDownloading] = useState(false);
  const abort = useRef<AbortController | null>(null);

  useEffect(() => () => abort.current?.abort(), []);

  const currentEdit = renderFingerprint === fingerprint;
  const currentJob = currentEdit ? job : null;
  const copy = currentJob?.socialCopy ?? makeSocialCopy({ productName, sellingPoints, promoText });
  const currentError = currentEdit ? error : "";
  const url = currentJob?.status === "ready" ? currentJob.videoUrl : null;
  const duration = currentJob?.durationSec ?? shots.reduce((total, shot) => total + shot.durationSec, 0);
  const canRender = shots.length > 0 && shots.every((shot) => shot.videoClipUrl || assets.some((asset) => asset.id === shot.referenceAssetId));
  const progress = currentJob ? Math.max(0, Math.min(100, currentJob.progress)) : 0;
  const stageIndex = currentJob?.status === "ready" ? renderStages.length : renderStages.findIndex(([stage]) => stage === currentJob?.stage);
  const sources = exportSources(shots, currentJob?.sources);
  const exportLabel = outputLabel(sources);
  const hasSaltLake = sources.includes("salt_lake_morph");
  const description = exportLabel === "本地转场成片" ? "合成关键帧运镜、液纹形变与湖畔归杯，导出竖屏 MP4。"
    : exportLabel === "静帧演示" ? "用图片推拉验证分镜、氛围混音和竖屏 MP4 导出。" : "合成为竖屏 MP4，并携带门店发布文案。";
  const track = catalog.bgmCatalog.find(({ id }) => id === audio.bgmTrackId);
  const plannedMusicCredit = track?.fileExists && audio.bgmVolume > 0
    ? track.attribution || (track.placeholder ? "本地占位音轨" : `${track.title} by ${track.artist} · ${track.license}`)
    : null;
  const musicCredit = currentJob?.status === "ready" && currentJob.musicCredit !== undefined
    ? currentJob.musicCredit
    : plannedMusicCredit;
  const musicLicenseNotice = musicCredit && !track?.placeholder ? track?.licenseNotice : null;

  async function render() {
    if (abort.current || !canRender) return;
    const controller = new AbortController();
    abort.current = controller;
    setRunning(true);
    setRenderFingerprint(fingerprint);
    setJob(null);
    setError("");
    try {
      const project = useStudioStore.getState();
      const result = await studioApi.renderProject(project, setJob, controller.signal);
      setJob(result);
      if (!result.videoUrl) throw new Error(result.message || "服务未返回成片，请重新合成。");
      toast.success(`${outputLabel(exportSources(project.shots, result.sources))}已合成`);
    } catch (problem) {
      if (!controller.signal.aborted) setError(problem instanceof Error ? problem.message : "成片合成失败，请重试。");
    } finally {
      if (!controller.signal.aborted) setRunning(false);
      if (abort.current === controller) abort.current = null;
    }
  }

  async function download() {
    if (!url || downloading) return;
    setDownloading(true);
    try {
      await makeDownload(url, `${(productName || "小店导演").replace(/[\\/:*?"<>|]/g, "-")}-${exportLabel}.mp4`);
    } catch (problem) {
      toast.error(problem instanceof Error ? problem.message : "下载失败，请重试。");
    } finally {
      setDownloading(false);
    }
  }

  return (
    <StudioDialog
      open={open}
      dark={dark}
      title={`导出${exportLabel}`}
      description={description}
      onClose={() => setOpen(false)}
    >
      <div className="export-dialog-body studio-dialog-scroll">
        <div className="export-dialog-grid">
          <section className="export-media" aria-label="成片预览与导出">
            <div className="export-film">
              {url ? <video src={url} poster={poster || undefined} controls playsInline preload="metadata" aria-label="导出成片预览" />
                : poster ? <img src={poster} alt="成片首镜参考画面" /> : <Film size={31} strokeWidth={1.5} />}
            </div>
            <p className="export-specs">1080 × 1920 · 30fps · MP4 · {url ? duration.toFixed(1) : `约 ${Math.round(duration)}`}s</p>
            {(running || currentJob || currentError) && (
              <div className="export-render" role="status" aria-live="polite">
                <div className="export-render-header">
                  <span>{currentError ? "合成未完成" : currentJob?.status === "ready" ? `${exportLabel}已就绪` : currentJob?.message ?? "正在准备素材…"}</span>
                  <span>{Math.round(progress)}%</span>
                </div>
                <progress value={progress} max={100} aria-label="MP4 合成进度" />
                <ol>
                  {renderStages.map(([stage, label], index) => (
                    <li key={stage} data-complete={index < stageIndex} data-current={index === stageIndex}>
                      {index < stageIndex ? <Check size={12} strokeWidth={1.5} /> : <i />}
                      {hasSaltLake && stage === "mix" ? "混合配乐、环境音与声桥" : label}
                    </li>
                  ))}
                </ol>
              </div>
            )}
            {url ? (
              <button type="button" className="studio-bridge-button studio-bridge-primary" disabled={downloading} onClick={() => void download()}>
                {downloading ? <LoaderCircle className="studio-bridge-spin" size={16} strokeWidth={1.5} /> : <Download size={16} strokeWidth={1.5} />}
                下载 MP4 {exportLabel}
              </button>
            ) : (
              <button type="button" className="studio-bridge-button studio-bridge-primary" disabled={running || !canRender} onClick={() => void render()}>
                {running ? <LoaderCircle className="studio-bridge-spin" size={16} strokeWidth={1.5} /> : <Film size={16} strokeWidth={1.5} />}
                {running ? "合成中…" : currentError ? "重新合成 MP4" : `合成 MP4 ${exportLabel}`}
              </button>
            )}
            {currentError && <p className="studio-bridge-error" role="alert">{currentError}</p>}
            {!canRender && <p className="studio-bridge-note">请先给每镜添加参考图或导入视频。</p>}
          </section>

          <section className="export-copy" aria-labelledby="export-copy-title">
            <h3 id="export-copy-title">小店发布配套包</h3>
            <div className="export-copy-section">
              <h4>抖音 / 小红书标题</h4>
              <ul>
                {copy.titles.map((title) => (
                  <li key={title}>
                    <span>{title}</span>
                    <button className="export-copy-single" type="button" aria-label={`复制标题：${title}`} title="复制标题" onClick={() => void copyText(title, "标题已复制")}>
                      <Clipboard size={14} strokeWidth={1.5} />
                    </button>
                  </li>
                ))}
              </ul>
            </div>
            <div className="export-copy-section">
              <h4>正文与门店引导</h4>
              <p>{copy.body}</p>
              <div className="export-tags">{copy.tags.map((tag) => <span key={tag}>{tag}</span>)}</div>
            </div>
            <button
              type="button"
              className="studio-bridge-button"
              onClick={() => void copyText([...copy.titles, copy.body, copy.tags.join(" ")].join("\n\n"), "发布配套包已复制")}
            >
              <Clipboard size={15} strokeWidth={1.5} /> 复制发布配套包
            </button>
          </section>
        </div>
        <p className="export-attribution">
          {sources.length > 0 && <span>画面来源 {sources.map((source) => sourceLabels[source] ?? source).join("、")}</span>}
          {musicCredit && <span>背景音乐 {musicCredit}{musicLicenseNotice && ` · ${musicLicenseNotice}`}</span>}
          <span>后期合成 FFmpeg</span>
        </p>
      </div>
    </StudioDialog>
  );
}

import { ArrowRight, ArrowUpRight, Check, Clipboard, Download, Film, LoaderCircle, Radio, Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { FLOW_URL, makeDownload, studioApi } from "@/services/apiClient";
import { useStudioStore } from "@/stores/useStudioStore";
import type { MorphFramePackage, ShotItem, StudioFlowPackage } from "@/types/studio";
import { MorphPairStatus, useKeyframeUpload } from "../stages/KeyframeTools";
import { StudioDialog } from "./StudioDialog";

function returned(shot: ShotItem, flow?: StudioFlowPackage) {
  const active = shot.revisionHistory.find(({ id }) => id === shot.versionId);
  if (flow?.projectId) return shot.revisionHistory.some((version) => version.serverRevision === flow.revision);
  if (flow && shot.revisionHistory.length < flow.revision) return false;
  return (active?.provider === "google_flow_bridge" || active?.provider === "flow_playwright")
    && active.compiledPrompt === shot.compiledPrompt;
}

function FrameDownload({ url, label, filename }: { url?: string | null; label: string; filename: string }) {
  return (
    <div className="flow-reference-frame">
      <div className="flow-frame">
        {url ? <img src={url} alt={`9:16 ${label}`} /> : <Film size={24} strokeWidth={1.5} />}
        <span>{label} · 9:16</span>
      </div>
      {url && (
        <button type="button" className="studio-bridge-button" onClick={async () => {
          try {
            await makeDownload(url, filename);
          } catch {
            toast.error(`${label}下载失败，请重试。`);
          }
        }}>
          <Download size={14} strokeWidth={1.5} /> 下载{label}图
        </button>
      )}
    </div>
  );
}

function MorphFrameStep({ pack, url, first, disabled, uploading, onUpload }: {
  pack?: MorphFramePackage | null;
  url?: string | null;
  first?: string | null;
  disabled: boolean;
  uploading: boolean;
  onUpload: (file?: File) => Promise<void>;
}) {
  const input = useRef<HTMLInputElement>(null);
  const isTail = first !== undefined;
  const key = isTail ? "K3" : "K2";
  const label = isTail ? "同构景观尾帧 K3" : "旋转液浪首帧 K2";
  const reference = pack?.referenceImages[0] ?? first;
  const prompt = pack?.compiledKeyframePrompt;
  return (
    <section className="flow-morph-step" aria-label={`步骤 ${isTail ? "1B" : "1A"} ${label}`}>
      <div className="flow-step-heading"><h3>步骤 {isTail ? "1B" : "1A"} · {label}</h3></div>
      <p>{isTail ? "以 K2 为构图与配色参考。K3 回传后同步为镜头 03 首帧。" : "液浪须填满画面，画面中只保留液体与泡沫。"}</p>
      <FrameDownload url={url} label={key} filename={`${key}.${url?.split("?")[0].endsWith(".png") ? "png" : "jpg"}`} />
      <div className="studio-bridge-buttons">
        {reference && isTail && <button type="button" className="studio-bridge-button" onClick={async () => {
          try {
            await makeDownload(reference, `K2-构图参考.${reference.split("?")[0].endsWith(".png") ? "png" : "jpg"}`);
          } catch {
            toast.error("K2 下载失败，请重试。");
          }
        }}><Download size={14} strokeWidth={1.5} /> 下载 K2 参考</button>}
        <button type="button" className="studio-bridge-button" disabled={!prompt || (isTail && !first)}
          onClick={() => { if (prompt) void copy(prompt, `${key} 生图提示词已复制`); }}>
          <Clipboard size={14} strokeWidth={1.5} /> 复制生图提示词
        </button>
        <button type="button" className="studio-bridge-button" disabled={disabled || (isTail && !first)}
          onClick={() => input.current?.click()}>
          {uploading ? <LoaderCircle className="studio-bridge-spin" size={14} /> : <Upload size={14} strokeWidth={1.5} />}
          {uploading ? "检查中" : `${url ? "替换" : "上传"} ${key}`}
        </button>
      </div>
      <input type="file" accept="image/*" hidden ref={input} aria-label={`上传 ${key}`} onChange={(event) => {
        const file = event.currentTarget.files?.[0];
        event.currentTarget.value = "";
        void onUpload(file);
      }} />
      {prompt && <details className="flow-morph-copy">
        <summary>查看生图提示词</summary>
        <textarea readOnly lang="en" rows={4} aria-label={`${key} 生图提示词`} value={prompt} />
      </details>}
    </section>
  );
}

function MorphFrames({ shot, disabled }: { shot: ShotItem; disabled: boolean }) {
  const prepare = useStudioStore((state) => state.prepareKeyframes);
  const [preparing, setPreparing] = useState(false);
  const first = useKeyframeUpload(shot.id, false, "first");
  const last = useKeyframeUpload(shot.id, false, "last");
  const prepared = Boolean(shot.keyframeTrack && shot.firstFramePackage && shot.lastFramePackage);
  const busy = disabled || preparing || first.uploading || last.uploading;

  async function prepareFrames() {
    setPreparing(true);
    try {
      await prepare();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "双帧准备失败，请重试。");
    } finally {
      setPreparing(false);
    }
  }

  return (
    <section className="flow-morph-frames" aria-label="准备 K2 与 K3">
      <div className="flow-morph-bar">
        <MorphPairStatus qc={shot.morphPairQc} />
        {!prepared && <button type="button" className="studio-bridge-button" disabled={busy} onClick={() => void prepareFrames()}>
          {preparing && <LoaderCircle size={14} className="studio-bridge-spin" />}
          {preparing ? "正在准备画面" : "准备双帧任务"}
        </button>}
        <a href={FLOW_URL} target="_blank" rel="noreferrer" className="studio-bridge-button">
          去 Flow 生图 <ArrowUpRight size={14} strokeWidth={1.5} />
        </a>
      </div>
      <div className="flow-morph-grid">
        <MorphFrameStep url={shot.firstFrameUrl} pack={shot.firstFramePackage} disabled={!prepared || busy}
          uploading={first.uploading} onUpload={first.submit} />
        <MorphFrameStep url={shot.lastFrameUrl} first={shot.firstFrameUrl ?? null} pack={shot.lastFramePackage}
          disabled={!prepared || busy} uploading={last.uploading} onUpload={last.submit} />
      </div>
      {shot.morphPairQc?.warnings.map((warning) => <p key={warning} className="flow-morph-warning" role="status">{warning}</p>)}
    </section>
  );
}

async function copy(value: string, label: string) {
  try {
    await navigator.clipboard.writeText(value);
    toast.success(label);
  } catch {
    toast.error("剪贴板不可用，可以手动选中并复制。");
  }
}

function FlowQueue({ shots }: { shots: ShotItem[] }) {
  const flowPackages = useStudioStore((state) => state.flowPackages);
  const flowMessages = useStudioStore((state) => state.flowMessages);
  const assets = useStudioStore((state) => state.assets);
  const keyframesReady = useStudioStore((state) => state.keyframeQc?.ready === true);
  const prepareFlow = useStudioStore((state) => state.prepareFlow);
  const applyClip = useStudioStore((state) => state.applyClip);
  const [queueId, setQueueId] = useState(() =>
    shots.find((shot) => flowPackages[shot.id] && !returned(shot, flowPackages[shot.id]))?.id
      ?? shots.find((shot) => !returned(shot, flowPackages[shot.id]))?.id ?? shots[0]?.id,
  );
  const selected = shots.find((shot) => shot.id === queueId) ?? shots[0];
  const selectedId = selected?.id;
  const flow = selectedId ? flowPackages[selectedId] : undefined;
  const morph = selected?.role === "detail_morph" && selected.generationMode === "first_last_frame";
  const morphFramesReady = Boolean(selected?.firstFrameUrl && selected.lastFrameUrl);
  const canReserve = !morph || (morphFramesReady && keyframesReady);
  const feedback = selectedId ? flowMessages[selectedId] : undefined;
  const [working, setWorking] = useState<string | null>(null);
  const [localError, setLocalError] = useState<{ id: string; message: string }>();
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const uploading = useRef(false);

  useEffect(() => {
    if (!selectedId || flow || morph) return;
    let active = true;
    void prepareFlow(selectedId).catch((error: unknown) => {
      if (active) setLocalError({
        id: selectedId,
        message: error instanceof Error ? error.message : "任务包准备失败，请重试。",
      });
    });
    return () => { active = false; };
  }, [flow, morph, prepareFlow, selectedId]);

  if (!selected) return <p className="flow-dialog-body">请先在分镜带准备镜头。</p>;

  const asset = assets.find((entry) => entry.id === selected.referenceAssetId);
  const firstFrame = flow?.firstFrameUrl ?? selected.firstFrameUrl ?? (selected.reuseKeyframeFrom ? null : asset?.normalizedFrameUrl);
  const lastFrame = flow?.lastFrameUrl ?? selected.lastFrameUrl;
  const shotNumber = String(selected.index).padStart(2, "0");
  const stem = flow?.targetFilename.replace(/\.mp4$/i, "") ?? `shot-${shotNumber}`;
  const complete = returned(selected, flow);
  const readyCount = shots.filter((shot) => returned(shot, flowPackages[shot.id])).length;
  const next = shots.find((shot) => shot.id !== selected.id && !returned(shot, flowPackages[shot.id]));
  const error = localError?.id === selected.id ? localError.message : undefined;
  const waiting = Boolean(flow) && !complete;

  function choose(id: string) {
    setLocalError(undefined);
    setDragging(false);
    setQueueId(id);
  }

  async function reserveAgain(id: string, nextVersion = false) {
    setWorking(id);
    setLocalError(undefined);
    try {
      await prepareFlow(id, nextVersion);
    } catch (error) {
      setLocalError({ id, message: error instanceof Error ? error.message : "任务包准备失败，请重试。" });
    } finally {
      setWorking(null);
    }
  }

  async function upload(file?: File) {
    if (!file || !selected || !waiting || uploading.current) return;
    const id = selected.id;
    if (!file.name.toLowerCase().endsWith(".mp4") || !file.size) {
      setLocalError({ id, message: "请选择 Google Flow 导出的 MP4 片段。" });
      return;
    }
    uploading.current = true;
    setWorking(id);
    setLocalError(undefined);
    try {
      const clip = await studioApi.uploadClip(id, file);
      if (flow?.projectId && clip.serverRevision === undefined) {
        throw new Error("媒体服务暂时离线。服务恢复后，请重新回传这个任务包。");
      }
      applyClip(id, clip);
      toast.success(`镜头 ${shotNumber} 已回传`);
    } catch (error) {
      setLocalError({ id, message: error instanceof Error ? error.message : "片段回传失败，请重试。" });
    } finally {
      uploading.current = false;
      setWorking(null);
    }
  }

  return (
    <div className="flow-dialog-body studio-dialog-scroll">
      {shots.length > 1 && (
        <div className="flow-queue" aria-label="Flow 拍摄队列">
          <div className="flow-queue-heading"><span>拍摄队列</span><span>{readyCount}/{shots.length} 已回传</span></div>
          <div role="group" aria-label="选择回传镜头">
            {shots.map((shot) => (
              <button
                type="button"
                key={shot.id}
                className="studio-bridge-chip"
                aria-pressed={selected.id === shot.id}
                disabled={Boolean(working)}
                onClick={() => choose(shot.id)}
              >
                {returned(shot, flowPackages[shot.id]) && <Check size={12} strokeWidth={1.5} />}
                {String(shot.index).padStart(2, "0")} {shot.title}
              </button>
            ))}
          </div>
        </div>
      )}

      {morph && <MorphFrames key={selected.id} shot={selected} disabled={waiting || Boolean(working)} />}
      <div className="flow-dialog-grid" data-two-frames={!morph && lastFrame ? true : undefined} data-morph={morph || undefined}>
        {!morph && <section className="flow-first-frame" aria-label={lastFrame ? "锁定首尾帧" : "锁定首帧"}>
          <FrameDownload url={firstFrame} label="首帧" filename={`${stem}-first-frame.jpg`} />
          {lastFrame && <FrameDownload url={lastFrame} label="尾帧" filename={`${stem}-last-frame.jpg`} />}
          {!firstFrame && <p>{selected.reuseKeyframeFrom ? "请先回传镜头 02 的景观尾帧 K3。" : "请先为本镜绑定参考图。"}</p>}
        </section>}

        <div className="flow-instructions">
          <section className="flow-prompt-section" aria-label="Veo 英文提示词">
            <div className="flow-step-heading">
              <h3>{morph ? "步骤 2 · 在 Flow 合成首尾帧" : "导演英文 Prompt"}</h3>
              <span>镜头 {shotNumber}{flow && ` · v${flow.revision}`}</span>
            </div>
            {morph && <p className="studio-bridge-note">在 Google Flow 选择 <strong>Frames to Video</strong>，依次加入 K2、K3 与下方 Veo Prompt。</p>}
            <textarea readOnly aria-label="完整 Veo 英文提示词" value={flow?.compiledPrompt ?? selected.compiledPrompt} rows={5} />
            {flow && (
              <p className="studio-bridge-note">
                {flow.model} · {flow.recommendedClipSec}s · {flow.generationMode === "first_last_frame" ? "首尾帧插值" : "首帧图生视频"}
              </p>
            )}
            <div className="studio-bridge-buttons">
              {morph && !flow && <button type="button" className="studio-bridge-button studio-bridge-primary"
                disabled={!canReserve || Boolean(working)} onClick={() => void reserveAgain(selected.id)}>
                {working === selected.id && <LoaderCircle size={14} className="studio-bridge-spin" />}
                {working === selected.id ? "正在准备任务包" : "准备视频任务包"}
              </button>}
              <button type="button" className="studio-bridge-button" disabled={!flow?.compiledPrompt} onClick={() => {
                if (flow?.compiledPrompt) void copy(flow.compiledPrompt, "Prompt 已复制");
              }}>
                <Clipboard size={15} strokeWidth={1.5} /> 复制 Prompt
              </button>
              {(!morph || flow) && <a href={FLOW_URL} target="_blank" rel="noreferrer" className="studio-bridge-button studio-bridge-primary">
                打开 Google Flow <ArrowUpRight size={15} strokeWidth={1.5} />
              </a>}
            </div>
          </section>

          <section className="flow-upload-section" aria-label="回传视频片段">
            <div className="flow-step-heading">
              <h3>回传成片片段</h3>
              {complete && <span className="flow-upload-ready"><Check size={13} strokeWidth={1.5} /> 已回传</span>}
            </div>
            {feedback && <p className="studio-bridge-note" role="status">{feedback}</p>}
            {!flow && !canReserve && <p className="studio-bridge-note" role="status">
              {morphFramesReady ? "K2 与 K3 已就绪。请在分镜带完成其余镜头首帧并通过画面检查，再回到这里送拍。" : "请先上传 K2 和 K3，再准备视频任务包。"}
            </p>}
            {!morph && !flow && canReserve && !error && (
              <p className="flow-watcher" role="status"><LoaderCircle className="studio-bridge-spin" size={14} strokeWidth={1.5} /> 正在准备镜头任务包</p>
            )}
            {!morph && !flow && canReserve && error && (
              <button type="button" className="studio-bridge-button" disabled={Boolean(working)} onClick={() => void reserveAgain(selected.id)}>
                重试准备任务包
              </button>
            )}
            {flow && (
              <div className="flow-target">
                <code aria-label="目标回传文件名">{flow.targetFilename}</code>
                <button type="button" className="studio-bridge-button" onClick={() => void copy(flow.targetFilename, "回传文件名已复制")}>
                  <Clipboard size={13} strokeWidth={1.5} /> 复制回传文件名
                </button>
              </div>
            )}
            {waiting && (
              <>
                <input hidden type="file" accept=".mp4,video/mp4" ref={input} onChange={(event) => {
                  void upload(event.currentTarget.files?.[0]);
                  event.currentTarget.value = "";
                }} />
                <button
                  type="button" className="flow-dropzone" data-dragging={dragging} disabled={Boolean(working)}
                  onClick={() => input.current?.click()}
                  onDragOver={(event) => {
                    event.preventDefault();
                    if (!uploading.current) {
                      event.dataTransfer.dropEffect = "copy";
                      setDragging(true);
                    }
                  }}
                  onDragLeave={() => setDragging(false)}
                  onDrop={(event) => {
                    event.preventDefault();
                    setDragging(false);
                    void upload(event.dataTransfer.files[0]);
                  }}
                >
                  <Upload size={17} strokeWidth={1.5} />
                  {working === selected.id ? "正在读取片段与时长…" : "拖入 .mp4，或点击选择文件"}
                </button>
                {flow?.watching && (
                  <p className="flow-watcher" role="status"><Radio size={13} strokeWidth={1.5} />
                    将同名 MP4 放入工作室回传目录，会自动入库到镜头 {shotNumber} · v{flow.revision}
                  </p>
                )}
                {!flow?.watching && (
                  <button type="button" className="studio-bridge-button" disabled={Boolean(working)} onClick={() => void reserveAgain(selected.id, true)}>
                    刷新在线任务包
                  </button>
                )}
              </>
            )}
            {error && <p className="studio-bridge-error" role="alert">{error}</p>}
          </section>
        </div>
      </div>

      {complete && flow && (
        <footer className="flow-dialog-footer">
          <button type="button" className="studio-bridge-button" disabled={Boolean(working)} onClick={() => void reserveAgain(selected.id, true)}>
            {working === selected.id ? "正在准备新版本…" : "准备新版本"}
          </button>
          {next && <button type="button" className="studio-bridge-button" onClick={() => choose(next.id)}>
            处理下一镜 <ArrowRight size={15} strokeWidth={1.5} />
          </button>}
        </footer>
      )}
    </div>
  );
}

export function FlowBridgeModal() {
  const shotId = useStudioStore((state) => state.bridgeShotId);
  const open = useStudioStore((state) => state.bridgeOpen);
  const close = useStudioStore((state) => state.closeBridge);
  const shots = useStudioStore((state) => state.shots);
  const dark = useStudioStore((state) => state.activeMode === "edit");
  const selectedShots = shotId ? shots.filter((shot) => shot.id === shotId) : shots;

  return (
    <StudioDialog
      open={open}
      dark={dark}
      title="Google Flow 拍摄桥接"
      description="使用任务包中的参考帧和提示词，在 Google Flow 生成竖屏镜头。"
      onClose={close}
    >
      {open && <FlowQueue key={shotId ?? "queue"} shots={selectedShots} />}
    </StudioDialog>
  );
}

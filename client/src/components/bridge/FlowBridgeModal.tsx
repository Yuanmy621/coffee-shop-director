import { ArrowRight, ArrowUpRight, Check, Clipboard, Download, Film, LoaderCircle, Radio, Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { FLOW_URL, makeDownload, studioApi } from "@/services/apiClient";
import { useStudioStore } from "@/stores/useStudioStore";
import type { ShotItem, StudioFlowPackage } from "@/types/studio";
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
        {url ? <img src={url} alt={`9:16 归一化${label}`} /> : <Film size={24} strokeWidth={1.5} />}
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
  const prepareFlow = useStudioStore((state) => state.prepareFlow);
  const applyClip = useStudioStore((state) => state.applyClip);
  const [queueId, setQueueId] = useState(() =>
    shots.find((shot) => flowPackages[shot.id] && !returned(shot, flowPackages[shot.id]))?.id
      ?? shots.find((shot) => !returned(shot, flowPackages[shot.id]))?.id ?? shots[0]?.id,
  );
  const selected = shots.find((shot) => shot.id === queueId) ?? shots[0];
  const selectedId = selected?.id;
  const flow = selectedId ? flowPackages[selectedId] : undefined;
  const feedback = selectedId ? flowMessages[selectedId] : undefined;
  const [working, setWorking] = useState<string | null>(null);
  const [localError, setLocalError] = useState<{ id: string; message: string }>();
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const uploading = useRef(false);

  useEffect(() => {
    if (!selectedId || flow) return;
    let active = true;
    void prepareFlow(selectedId).catch((error: unknown) => {
      if (active) setLocalError({
        id: selectedId,
        message: error instanceof Error ? error.message : "任务包准备失败，请重试。",
      });
    });
    return () => { active = false; };
  }, [flow, prepareFlow, selectedId]);

  if (!selected) return <p className="flow-dialog-body">请先在分镜带准备镜头。</p>;

  const asset = assets.find((entry) => entry.id === selected.referenceAssetId);
  const firstFrame = flow?.firstFrameUrl ?? selected.firstFrameUrl ?? asset?.normalizedFrameUrl;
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

      <div className="flow-dialog-grid" data-two-frames={lastFrame ? true : undefined}>
        <section className="flow-first-frame" aria-label={lastFrame ? "锁定首尾帧" : "锁定首帧"}>
          <FrameDownload url={firstFrame} label="首帧" filename={`${stem}-first-frame.jpg`} />
          {lastFrame && <FrameDownload url={lastFrame} label="尾帧" filename={`${stem}-last-frame.jpg`} />}
          {!firstFrame && <p>请先为本镜绑定参考图。</p>}
        </section>

        <div className="flow-instructions">
          <section className="flow-prompt-section" aria-label="Veo 英文提示词">
            <div className="flow-step-heading">
              <h3>导演英文 Prompt</h3>
              <span>镜头 {shotNumber}{flow && ` · v${flow.revision}`}</span>
            </div>
            <textarea readOnly aria-label="完整 Veo 英文提示词" value={flow?.compiledPrompt ?? selected.compiledPrompt} rows={5} />
            {flow && (
              <p className="studio-bridge-note">
                {flow.model} · {flow.recommendedClipSec}s · {flow.generationMode === "first_last_frame" ? "首尾帧插值" : "首帧图生视频"}
              </p>
            )}
            <div className="studio-bridge-buttons">
              <button type="button" className="studio-bridge-button" disabled={!flow?.compiledPrompt} onClick={() => {
                if (flow?.compiledPrompt) void copy(flow.compiledPrompt, "Prompt 已复制");
              }}>
                <Clipboard size={15} strokeWidth={1.5} /> 复制 Prompt
              </button>
              <a href={FLOW_URL} target="_blank" rel="noreferrer" className="studio-bridge-button studio-bridge-primary">
                打开 Google Flow <ArrowUpRight size={15} strokeWidth={1.5} />
              </a>
            </div>
          </section>

          <section className="flow-upload-section" aria-label="回传视频片段">
            <div className="flow-step-heading">
              <h3>回传成片片段</h3>
              {complete && <span className="flow-upload-ready"><Check size={13} strokeWidth={1.5} /> 已回传</span>}
            </div>
            {feedback && <p className="studio-bridge-note" role="status">{feedback}</p>}
            {!flow && !error && (
              <p className="flow-watcher" role="status"><LoaderCircle className="studio-bridge-spin" size={14} strokeWidth={1.5} /> 正在准备镜头任务包</p>
            )}
            {!flow && error && (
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

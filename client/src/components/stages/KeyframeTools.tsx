import { AlertCircle, ArrowUpRight, Clipboard, Download, LoaderCircle, Upload } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";
import { toast } from "sonner";
import { FLOW_URL, makeDownload } from "@/services/apiClient";
import { useStudioStore } from "@/stores/useStudioStore";
import type { KeyframeRole, MorphPairQC, ShotItem } from "@/types/studio";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";

export function KeyframeTrack({ track }: { track: ShotItem["keyframeTrack"] }) {
  if (!track) return null;
  if (track === "reuse_previous_last_frame") return <span className="keyframe-track">复用景观帧 K3</span>;
  const pixelLocked = track === "track_a_pixel_lock";
  return (
    <span className="keyframe-track" data-track={pixelLocked ? "a" : "b"}>
      <b aria-hidden="true">{pixelLocked ? "A" : "B"}</b>
      <span className="creative-sr-only">{pixelLocked ? "Track A" : "Track B"} · </span>
      {pixelLocked ? "原杯锁定" : "跨视角首帧"}
    </span>
  );
}

export function MorphPairStatus({ qc }: { qc?: MorphPairQC | null }) {
  const label = qc?.status === "pass" ? "色差通过" : qc?.status === "warning" ? "色差提醒" : "待查色差";
  const delta = typeof qc?.deltaE === "number" ? ` · ΔE ${qc.deltaE.toFixed(1)}` : "";
  return (
    <span className="morph-pair-status" data-qc={qc?.status ?? "pending"} title={qc?.warnings.join("\n")}>
      <i aria-hidden="true" />{label}{delta}
    </span>
  );
}

export function useKeyframeUpload(shotId: string, allowDrop: boolean, role?: KeyframeRole) {
  const upload = useStudioStore((state) => state.uploadKeyframe);
  const inFlight = useRef(false);
  const [uploading, setUploading] = useState(false);
  const [dropping, setDropping] = useState(false);

  async function submit(file?: File) {
    if (!file || inFlight.current) return;
    const label = role === "last" ? "尾帧" : "首帧";
    if (!file.type.startsWith("image/") && !/\.(jpe?g|png|webp|heic|heif)$/i.test(file.name)) {
      toast.error(`请选择一张 Google Flow 导出的${label}图片。`);
      return;
    }
    inFlight.current = true;
    setUploading(true);
    try {
      await upload(shotId, file, role);
      toast.success(role === "last" ? "尾帧 K3 已同步为镜头 03 的首帧。" : "首帧已回传，画面检查已更新。");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : `${label}回传失败，请重试。`);
    } finally {
      inFlight.current = false;
      setUploading(false);
    }
  }

  const dropHandlers = allowDrop ? {
    onDragOver(event: DragEvent<HTMLElement>) {
      if (!event.dataTransfer.types.includes("Files")) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "copy";
      setDropping(true);
    },
    onDragLeave(event: DragEvent<HTMLElement>) {
      const next = event.relatedTarget;
      if (!(next instanceof Node) || !event.currentTarget.contains(next)) setDropping(false);
    },
    onDrop(event: DragEvent<HTMLElement>) {
      if (!event.dataTransfer.types.includes("Files")) return;
      event.preventDefault();
      setDropping(false);
      void submit(event.dataTransfer.files[0]);
    },
  } : undefined;

  return { submit, uploading, dropping, dropHandlers };
}

async function copyPrompt(text: string, label: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast.success(`${label}已复制`);
  } catch {
    toast.error("剪贴板不可用，可展开提示词后手动复制。");
  }
}

async function downloadImage(url: string, name: string, label: string) {
  try {
    await makeDownload(url, name);
  } catch {
    toast.error(`${label}下载失败，请重试。`);
  }
}

type BridgeActionsProps = {
  shot: ShotItem;
  uploading: boolean;
  onUpload: (file?: File) => Promise<void>;
};

export function KeyframeBridgeActions({ shot, uploading, onUpload }: BridgeActionsProps) {
  const input = useRef<HTMLInputElement>(null);
  const pack = shot.keyframeBridge;
  const number = String(shot.index).padStart(2, "0");
  const prompt = pack?.compiledKeyframePrompt || shot.compiledKeyframePrompt || "";

  return (
    <div className="keyframe-bridge-actions">
      <div className="keyframe-bridge-commands">
        <button type="button" disabled={!prompt} onClick={() => void copyPrompt(prompt, "首帧提示词")}>
          <Clipboard size={13} strokeWidth={1.5} aria-hidden="true" />
          复制首帧提示词
        </button>
        {pack?.referenceImages[0] && (
          <button type="button" onClick={() => void downloadImage(pack.referenceImages[0], `shot-${number}-reference.jpg`, "商品原图")}>
            <Download size={13} strokeWidth={1.5} aria-hidden="true" />
            下载商品原图
          </button>
        )}
        {pack?.referenceImages[1] && (
          <button type="button" onClick={() => void downloadImage(pack.referenceImages[1], `shot-${number}-cutout.png`, "透明抠图")}>
            <Download size={13} strokeWidth={1.5} aria-hidden="true" />
            下载透明抠图
          </button>
        )}
        <a href={FLOW_URL} target="_blank" rel="noreferrer">
          <ArrowUpRight size={13} strokeWidth={1.5} aria-hidden="true" />
          去 Flow 生图
        </a>
        <button type="button" disabled={uploading} onClick={() => input.current?.click()}>
          {uploading
            ? <LoaderCircle size={13} strokeWidth={1.5} className="creative-spin" aria-hidden="true" />
            : <Upload size={13} strokeWidth={1.5} aria-hidden="true" />}
          {uploading ? "正在检查首帧" : shot.keyframeUrl ? "替换 9:16 首帧" : "上传 9:16 首帧"}
        </button>
        <input
          ref={input}
          hidden
          type="file"
          accept="image/*"
          aria-label={`上传镜头 ${number} 的首帧图片`}
          onChange={(event) => {
            const file = event.currentTarget.files?.[0];
            event.currentTarget.value = "";
            void onUpload(file);
          }}
        />
      </div>
      {prompt && (
        <details className="keyframe-prompt-view">
          <summary>查看首帧提示词</summary>
          <textarea readOnly value={prompt} rows={4} aria-label="首帧提示词" lang="en" />
        </details>
      )}
    </div>
  );
}

export function KeyframeBridgePopover(props: BridgeActionsProps) {
  const number = String(props.shot.index).padStart(2, "0");
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button type="button" aria-label={`镜头 ${number} 的跨视角首帧操作`}>
          <Upload size={12} strokeWidth={1.5} aria-hidden="true" />
          首帧
        </button>
      </PopoverTrigger>
      <PopoverContent className="keyframe-tools-popover" side="top" align="start" aria-label={`镜头 ${number} 的跨视角首帧操作`}>
        <div className="keyframe-tools-title">
          <strong>跨视角首帧</strong>
          <span>镜头 {number}</span>
        </div>
        <KeyframeBridgeActions {...props} />
      </PopoverContent>
    </Popover>
  );
}

export function KeyframeWarnings({ shot, messages, label, alignTo }: {
  shot: ShotItem;
  messages: string[];
  label: string;
  alignTo?: ShotItem;
}) {
  const align = useStudioStore((state) => state.autoAlignKeyframe);
  const [working, setWorking] = useState(false);
  if (!messages.length) return null;

  async function alignFrame() {
    if (!alignTo || working) return;
    setWorking(true);
    try {
      await align(shot.id, alignTo.id);
      toast.success("已对齐杯体位置");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "暂时无法对齐这张首帧。");
    } finally {
      setWorking(false);
    }
  }

  const number = String(shot.index).padStart(2, "0");
  return (
    <div className="keyframe-warning-actions">
      <Popover>
        <PopoverTrigger asChild>
          <button type="button" className="keyframe-warning-chip" aria-label={`镜头 ${number} 有 ${messages.length} 项首帧提醒`}>
            <AlertCircle size={12} strokeWidth={1.6} aria-hidden="true" />
            {label}
          </button>
        </PopoverTrigger>
        <PopoverContent className="keyframe-tools-popover" side="top" align="start" aria-label={`镜头 ${number} 首帧提醒`}>
          <ul className="keyframe-warning-list">
            {messages.map((message) => <li key={message}>{message}</li>)}
          </ul>
        </PopoverContent>
      </Popover>
      {alignTo && (
        <button type="button" disabled={working} onClick={() => void alignFrame()} aria-label={`一键对齐镜头 ${number}`}>
          {working ? "对齐中" : "一键对齐"}
        </button>
      )}
    </div>
  );
}

export function KeyframeOutpaintActions({ shot }: { shot: ShotItem }) {
  const number = String(shot.index).padStart(2, "0");
  const { outpaintMaskUrl, outpaintPrompt } = shot;
  if (!outpaintMaskUrl && !outpaintPrompt) return null;
  return (
    <details className="shot-prompt">
      <summary>外扩遮罩与提示词</summary>
      <div className="keyframe-bridge-commands">
        {outpaintMaskUrl && (
          <button type="button" onClick={() => void downloadImage(outpaintMaskUrl, `shot-${number}-outpaint-mask.png`, "外扩遮罩")}>
            <Download size={13} strokeWidth={1.5} aria-hidden="true" /> 下载外扩遮罩
          </button>
        )}
        {outpaintPrompt && (
          <button type="button" onClick={() => void copyPrompt(outpaintPrompt, "外扩提示词")}>
            <Clipboard size={13} strokeWidth={1.5} aria-hidden="true" /> 复制外扩提示词
          </button>
        )}
      </div>
      {outpaintPrompt && <textarea readOnly value={outpaintPrompt} rows={4} aria-label="外扩提示词" lang="en" />}
    </details>
  );
}

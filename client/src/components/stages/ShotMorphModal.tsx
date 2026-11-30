import * as Dialog from "@radix-ui/react-dialog";
import {
  Aperture,
  ChevronDown,
  Film,
  LoaderCircle,
  ScanLine,
  X,
} from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import type { Ref } from "react";
import { toast } from "sonner";
import { SPRING_STAGE, SPRING_UI } from "@/lib/motion";
import { assetFrame, CAMERA_OPTIONS, SHOT_ROLES } from "@/lib/studio";
import { useStudioStore } from "@/stores/useStudioStore";
import type { ShotItem } from "@/types/studio";
import { outgoingTransition, TRANSITION_OPTIONS, transitionOption, useAudioCatalog } from "../timeline/audio-scene";

function RefinementPane({
  shot,
  onClose,
  restoreFocus,
  ref,
}: {
  shot: ShotItem;
  onClose: () => void;
  restoreFocus: () => void;
  ref?: Ref<HTMLDivElement>;
}) {
  const assets = useStudioStore((state) => state.assets);
  const shots = useStudioStore((state) => state.shots);
  const transitions = useStudioStore((state) => state.transitions);
  const provider = useStudioStore((state) => state.provider);
  const bridgeProvider = useStudioStore((state) => state.flowPackages[shot.id]?.provider);
  const openBridge = useStudioStore((state) => state.openBridge);
  const generateShot = useStudioStore((state) => state.generateShot);
  const updateShot = useStudioStore((state) => state.updateShot);
  const { catalog, unavailable } = useAudioCatalog();
  const asset = assets.find(({ id }) => id === shot.referenceAssetId);
  const source = shot.firstFrameUrl || assetFrame(asset);
  const number = String(shot.index).padStart(2, "0");
  const index = shots.findIndex(({ id }) => id === shot.id);
  const next = index >= 0 ? shots[index + 1] : undefined;
  const transition = outgoingTransition(shot, next, transitions);
  const selectedPreset = shot.transitionPreset ?? "";
  const shownSound = catalog.sfxCatalog.some(({ id }) => id === shot.sfxId);
  const beatTime = shot.beatAlignedDurationSec;
  const pending = shot.status === "queued" || shot.status === "generating";
  const manual = provider === "google_flow_bridge" || (pending && bridgeProvider === "google_flow_bridge");
  const busy = !manual && pending;

  function openCamera() {
    if (manual) {
      onClose();
      openBridge(shot.id);
      return;
    }
    void generateShot(shot.id).catch((error) =>
      toast.error(
        error instanceof Error ? error.message : "暂时无法开拍，请重试。",
      ),
    );
  }

  return (
    <Dialog.Content
      asChild
      forceMount
      ref={ref}
      onCloseAutoFocus={(event) => {
        event.preventDefault();
        restoreFocus();
      }}
    >
      <motion.div
        className="shot-morph-dialog"
        layoutId={`shot-card-${shot.id}`}
        transition={SPRING_STAGE}
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
      >
        <header className="shot-morph-header">
          <div>
            <p>
              镜头 {number} · {SHOT_ROLES[shot.role]} · {shot.durationSec}s
            </p>
            <Dialog.Title>{shot.title}</Dialog.Title>
            <Dialog.Description className="creative-sr-only">
              精修当前镜头的构图、运镜、咖啡声景和转场
            </Dialog.Description>
          </div>
          <Dialog.Close type="button" aria-label="关闭镜头精修">
            <X size={20} strokeWidth={1.5} />
          </Dialog.Close>
        </header>

        <div className="shot-morph-body">
          <div className="shot-morph-media">
            <figure className="shot-morph-preview">
              {source ? (
                <img
                  src={source}
                  alt={`镜头 ${number} 的参考构图`}
                  draggable={false}
                />
              ) : (
                <Film size={34} strokeWidth={1.5} aria-label="暂无参考图" />
              )}
            </figure>
            <label className="shot-reference-input">
              <ScanLine size={15} strokeWidth={1.5} aria-hidden="true" />
              <select
                aria-label="选择商品参考图"
                value={shot.referenceAssetId ?? ""}
                disabled={!assets.length}
                onChange={(event) =>
                  updateShot(shot.id, { referenceAssetId: event.target.value })
                }
              >
                {!asset && <option value="">暂无参考图</option>}
                {assets.map(({ id, visionTags }, index) => (
                  <option key={id} value={id}>
                    参考图 {index + 1} · {visionTags.cupType}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              className="shot-morph-record"
              onClick={openCamera}
              disabled={!asset || busy}
            >
              {busy ? (
                <LoaderCircle
                  className="creative-spin"
                  size={15}
                  strokeWidth={1.5}
                />
              ) : (
                <Aperture size={15} strokeWidth={1.5} />
              )}
              {busy
                ? "正在拍摄"
                : manual
                  ? "打开 Flow 桥接"
                  : provider === "flow_playwright"
                    ? "使用 Flow 积分拍摄本镜"
                    : shot.videoClipUrl
                    ? "重拍本镜"
                    : "开拍本镜"}
            </button>
          </div>

          <div className="shot-morph-controls">
            <label className="shot-field shot-field--intent">
              <span>导演意图</span>
              <textarea
                rows={2}
                maxLength={1600}
                value={shot.directorIntent}
                onChange={(event) =>
                  updateShot(shot.id, { directorIntent: event.target.value })
                }
              />
            </label>
            <fieldset className="shot-morph-section shot-soundscape-fieldset">
              <legend>本镜声景与转场氛围</legend>
              {shot.asmrCue && <p className="shot-asmr-cue">{shot.asmrCue}</p>}
              <label className="shot-field">
                <span>咖啡 ASMR 音效</span>
                <select value={shot.sfxId ?? ""} aria-label="咖啡 ASMR 音效"
                  onChange={(event) => updateShot(shot.id, { sfxId: event.target.value || null })}>
                  <option value="">保留片段原声</option>
                  {!shownSound && shot.sfxId && <option value={shot.sfxId}>已选音效 · {shot.sfxId}</option>}
                  {catalog.sfxCatalog.filter(({ category }) => category !== "transition" || !!next).map(({ id, name, fileExists, placeholder }) => (
                    <option value={id} key={id}>{name}{!fileExists ? " · 未安装" : placeholder ? " · 占位音源" : ""}</option>
                  ))}
                </select>
              </label>
              {unavailable && <p className="shot-asmr-cue" role="status">暂时无法读取咖啡音效库。</p>}
              {next && (
                <label className="shot-field">
                  <span>切入下一镜</span>
                  <select aria-label="下一镜转场" value={selectedPreset}
                    onChange={(event) => updateShot(shot.id, { transitionPreset: event.target.value || null })}>
                    <option value="">按风格设置{!selectedPreset && transition ? ` · ${transitionOption(transition.preset).label}` : ""}</option>
                    {selectedPreset && !TRANSITION_OPTIONS.some(({ id }) => id === selectedPreset) && (
                      <option value={selectedPreset}>{transitionOption(selectedPreset).label}</option>
                    )}
                    {TRANSITION_OPTIONS.map(({ id, label }) => <option value={id} key={id}>{label}</option>)}
                  </select>
                </label>
              )}
            </fieldset>
            <fieldset className="shot-morph-section shot-camera-fieldset">
              <legend>运镜与节奏</legend>
              {beatTime > 0 && Math.abs(beatTime - shot.durationSec) >= 0.05 && (
                <p className="shot-asmr-cue">按当前音乐推荐 {beatTime.toFixed(1)}s</p>
              )}
              <div>
                {CAMERA_OPTIONS.map(({ id, label }) => (
                  <motion.button
                    key={id}
                    type="button"
                    aria-pressed={shot.cameraPreset === id}
                    onClick={() => updateShot(shot.id, { cameraPreset: id })}
                    whileTap={{ scale: 0.96 }}
                    transition={SPRING_UI}
                  >
                    {label}
                  </motion.button>
                ))}
              </div>
            </fieldset>
            <details className="shot-prompt">
              <summary>
                底层 Veo 提示词 <ChevronDown size={15} strokeWidth={1.5} />
              </summary>
              <textarea
                aria-label="编辑英文 Veo 提示词"
                lang="en"
                rows={5}
                maxLength={12000}
                value={shot.compiledPrompt}
                onChange={(event) =>
                  updateShot(shot.id, { compiledPrompt: event.target.value })
                }
              />
            </details>
          </div>
        </div>
      </motion.div>
    </Dialog.Content>
  );
}

export function ShotMorphModal({
  shot,
  container,
  onClose,
  restoreFocus,
}: {
  shot?: ShotItem;
  container: HTMLElement | null;
  onClose: () => void;
  restoreFocus: () => void;
}) {
  return (
    <Dialog.Root
      open={Boolean(shot)}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <AnimatePresence>
        {shot && container && (
          <Dialog.Portal forceMount container={container} key={shot.id}>
            <Dialog.Overlay asChild forceMount>
              <motion.div
                className="shot-morph-overlay"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                transition={SPRING_UI}
              />
            </Dialog.Overlay>
            <RefinementPane
              shot={shot}
              onClose={onClose}
              restoreFocus={restoreFocus}
            />
          </Dialog.Portal>
        )}
      </AnimatePresence>
    </Dialog.Root>
  );
}

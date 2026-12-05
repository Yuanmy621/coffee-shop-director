import { Aperture, ChevronDown, CupSoda, Headphones, Link2, Mountain, Music2, Pause, RotateCcw, Sparkles, Waves, X } from "lucide-react";
import { motion } from "motion/react";
import { memo, useState } from "react";
import { SPRING_STAGE } from "@/lib/motion";
import { useStudioStore } from "@/stores/useStudioStore";
import type { AudioCatalog, BgmTrack, DiagnosisId, ShotItem } from "@/types/studio";
import { timecode } from "./timing";

const diagnosisOptions = [
  { id: "cup_deformed", label: "杯身 / Logo 变形了", icon: CupSoda },
  { id: "motion_stiff", label: "液体 / 动作太慢太僵", icon: Waves },
  { id: "lighting_flat", label: "光影不够透亮", icon: Sparkles },
  { id: "alternate_angle", label: "换一种镜头视角", icon: Aperture },
  { id: "transition_jarring", label: "和前后镜头接得生硬", icon: Link2 },
  { id: "morph_abrupt", label: "液体化境过渡太生硬", icon: Mountain },
] as const;

interface DiagnosisDrawerProps {
  shot?: ShotItem;
  catalog: AudioCatalog;
  unavailable: boolean;
  auditioningId: string | null;
  bgmDurations: Record<string, number>;
  onClose: () => void;
  onTrackChange: (track: BgmTrack | null) => void;
  onAudition: (track: BgmTrack, start: number) => void;
  onHookChange: (start: number) => void;
}

export const DiagnosisDrawer = memo(function DiagnosisDrawer({
  shot, catalog, unavailable, auditioningId, bgmDurations, onClose, onAudition, onHookChange, onTrackChange,
}: DiagnosisDrawerProps) {
  const audio = useStudioStore((state) => state.audio);
  const provider = useStudioStore((state) => state.provider);
  const style = useStudioStore((state) => state.style);
  const natureMorph = style === "nature_morph";
  const keyframesReady = useStudioStore((state) => state.keyframeQc?.ready === true);
  const options = diagnosisOptions.filter(({ id }) => id !== "morph_abrupt" || (natureMorph && shot?.role === "detail_morph"));
  const productName = useStudioStore((state) => state.productName);
  const promoText = useStudioStore((state) => state.promoText);
  const setBrief = useStudioStore((state) => state.setBrief);
  const setAudio = useStudioStore((state) => state.setAudio);
  const generateShot = useStudioStore((state) => state.generateShot);
  const activateRevision = useStudioStore((state) => state.activateRevision);
  const [showAll, setShowAll] = useState(false);
  const [reasonFor, setReasonFor] = useState<{ shotId: string; id: DiagnosisId } | null>(null);
  const [submittingFor, setSubmittingFor] = useState<string | null>(null);
  const reason = reasonFor?.shotId === shot?.id && options.some(({ id }) => id === reasonFor?.id) ? reasonFor?.id : null;
  const submitting = submittingFor === shot?.id;
  const working = shot?.status === "generating" || (shot?.status === "queued" && provider !== "google_flow_bridge");
  const recommended = catalog.bgmCatalog.filter(({ styleTags }) => styleTags.includes(style));
  const otherTracks = catalog.bgmCatalog.filter(({ styleTags }) => !styleTags.includes(style));
  const selectedTrack = catalog.bgmCatalog.find(({ id }) => id === audio.bgmTrackId);
  const tracks = showAll ? [...recommended, ...otherTracks] : [...recommended, ...otherTracks.filter(({ id }) => id === audio.bgmTrackId)];
  const hook = audio.bgmHookStartSec ?? selectedTrack?.hookStartSec ?? 0;
  const knownDuration = selectedTrack ? bgmDurations[selectedTrack.id] ?? selectedTrack.durationSec : null;
  const maxHook = knownDuration ? Math.max(hook, Math.floor((knownDuration - 0.2) * 10) / 10) : Math.max(hook, 24);

  async function retake() {
    if (!shot || !reason || working || submitting || (natureMorph && !keyframesReady)) return;
    setSubmittingFor(shot.id);
    try {
      await generateShot(shot.id, reason);
    } finally {
      setSubmittingFor((current) => current === shot.id ? null : current);
    }
  }

  return (
    <motion.aside className="diagnosis-drawer"
      aria-label={shot ? `镜头 ${shot.index} 诊断与微调` : "氛围配乐与尾标盘"}
      initial={{ x: "100%", opacity: 0.5 }} animate={{ x: 0, opacity: 1 }}
      exit={{ x: "100%", opacity: 0 }} transition={SPRING_STAGE}>
      <div className="diagnosis-header">
        <div>
          {shot && <span>镜头 {String(shot.index).padStart(2, "0")} · {shot.durationSec}s</span>}
          <h2>{shot?.title ?? "氛围与尾标"}</h2>
        </div>
        <button type="button" aria-label={shot ? "关闭镜头诊断" : "关闭氛围与尾标"} className="edit-icon-button" onClick={onClose}>
          <X size={17} strokeWidth={1.5} />
        </button>
      </div>

      <div className="diagnosis-scroll">
        <section className="diagnosis-section diagnosis-mix" aria-labelledby="diagnosis-mix-title">
          <h3 id="diagnosis-mix-title"><Music2 size={16} strokeWidth={1.5} /> 氛围配乐与尾标盘</h3>

          <div className="diagnosis-library">
            <div className="diagnosis-library-head">
              <span>{showAll ? "全部轻音乐" : "当前风格推荐"}</span>
              {otherTracks.length > 0 && (
                <button type="button" aria-expanded={showAll} className="diagnosis-expand" onClick={() => setShowAll((open) => !open)}>
                  {showAll ? "收起" : `全部 ${catalog.bgmCatalog.length} 首`} <ChevronDown size={13} strokeWidth={1.5} />
                </button>
              )}
            </div>
            {unavailable ? <p role="status">暂时无法读取本地曲库。</p>
              : !catalog.bgmCatalog.length && <p role="status">正在读取曲库…</p>}
            <div className="diagnosis-tracks" role="group" aria-label="氛围轻音乐选曲">
              {tracks.map((track) => {
                const { id, title, artist, moodDesc, fileExists, placeholder } = track;
                const current = auditioningId === id;
                return (
                  <div className="diagnosis-track" key={id} data-selected={audio.bgmTrackId === id} title={moodDesc}>
                    <button type="button" className="diagnosis-track-select" aria-pressed={audio.bgmTrackId === id}
                      onClick={() => onTrackChange(track)}>
                      <span>{title} <small>{placeholder ? "占位音源" : fileExists ? artist : "未安装"}</small></span>
                      <span>{moodDesc}</span>
                    </button>
                    <button type="button" className="diagnosis-audition" aria-pressed={current}
                      aria-label={`${current ? "停止试听" : "试听"} ${title}`} disabled={!fileExists || !track.previewUrl}
                      title={fileExists ? placeholder ? "试听本地占位音轨" : "从高潮点试听" : "此曲尚未安装"}
                      onClick={() => onAudition(track, audio.bgmTrackId === id ? hook : track.hookStartSec)}>
                      {current ? <Pause size={15} strokeWidth={1.5} /> : <Headphones size={15} strokeWidth={1.5} />}
                    </button>
                  </div>
                );
              })}
            </div>
            {selectedTrack && (
              <button type="button" className="diagnosis-clear-music"
                onClick={() => onTrackChange(null)}>
                关闭轻音乐
              </button>
            )}
          </div>

          <div className="diagnosis-mix-controls">
            <label className="diagnosis-hook">
              <span>高潮切入点</span>
              <output>{timecode(hook)}</output>
              <input aria-label="高潮切入点" type="range" min={0} max={maxHook} step={0.1} value={hook}
                disabled={!selectedTrack} onChange={(event) => onHookChange(Number(event.target.value))} />
            </label>
            <label className="diagnosis-volume">
              <span>音乐</span>
              <input aria-label="音乐音量" type="range" min={0} max={1} step={0.01} value={audio.bgmVolume}
                onChange={(event) => setAudio({ bgmVolume: Number(event.target.value) })} />
              <output>{Math.round(audio.bgmVolume * 100)}%</output>
            </label>
            <label className="diagnosis-volume">
              <span>咖啡原声</span>
              <input aria-label="咖啡原声音量" type="range" min={0} max={1} step={0.01} value={audio.asmrVolume}
                onChange={(event) => setAudio({ asmrVolume: Number(event.target.value) })} />
              <output>{Math.round(audio.asmrVolume * 100)}%</output>
            </label>
          </div>

          <label className="diagnosis-switch">
            <span>启用转场声桥音效</span>
            <input type="checkbox" role="switch" checked={audio.enableTransitionSfx}
              onChange={(event) => setAudio({ enableTransitionSfx: event.target.checked })} />
          </label>
          <label className="diagnosis-switch">
            <span>末镜显示极简杂志尾标</span>
            <input type="checkbox" role="switch" checked={audio.showEndCard}
              onChange={(event) => setAudio({ showEndCard: event.target.checked })} />
          </label>
          {audio.showEndCard && (
            <div className="diagnosis-endcard-fields">
              <label className="diagnosis-field">
                <span>商品主标题</span>
                <input type="text" maxLength={48} value={productName}
                  onChange={(event) => setBrief({ productName: event.target.value })} />
              </label>
              {!natureMorph && <label className="diagnosis-field">
                <span>优惠副标</span>
                <input type="text" maxLength={80} value={audio.endCardSubtext ?? promoText}
                  onChange={(event) => setAudio({ endCardSubtext: event.target.value })} />
              </label>}
            </div>
          )}
        </section>

        {shot && (
          <section className="diagnosis-section" aria-labelledby="diagnosis-retake-title">
            <h3 id="diagnosis-retake-title"><RotateCcw size={16} strokeWidth={1.5} /> 单镜头诊断重拍</h3>
            <p>选择画面问题，只重拍这一镜。</p>
            <div className="diagnosis-options" role="group" aria-label="重拍原因">
              {options.map(({ id, label, icon: Icon }) => (
                <button key={id} type="button" aria-pressed={reason === id} className="diagnosis-chip"
                  onClick={() => setReasonFor({ shotId: shot.id, id })}>
                  <Icon size={14} strokeWidth={1.5} /> {label}
                </button>
              ))}
            </div>
            {reason === "transition_jarring" && <p>入镜和离镜会沿用相邻镜头的运动方向与视线落点。</p>}
            {shot.error && <p role="alert" className="diagnosis-error">{shot.error}</p>}
            <button type="button" className="diagnosis-retake" disabled={submitting || working || !reason || (natureMorph && !keyframesReady)} onClick={() => void retake()}>
              {working ? `正在重拍 · ${Math.round(shot.progress)}%` : submitting ? "正在准备…" : provider === "google_flow_bridge" ? "准备 Flow 重拍" : "重拍本镜"}
            </button>
          </section>
        )}

        {shot && shot.revisionHistory.length > 0 && (
          <section className="diagnosis-section" aria-labelledby="diagnosis-versions-title">
            <h3 id="diagnosis-versions-title">历史版本</h3>
            <div className="diagnosis-chips" role="group" aria-label="镜头历史版本">
              {shot.revisionHistory.map((revision, index) => (
                <button key={revision.id} type="button" className="diagnosis-chip"
                  title={diagnosisOptions.find(({ id }) => id === revision.diagnosis)?.label ?? "初版"}
                  aria-pressed={shot.versionId === revision.id} disabled={working}
                  onClick={() => activateRevision(shot.id, revision.id)}>
                  v{index + 1}
                </button>
              ))}
            </div>
          </section>
        )}
      </div>
    </motion.aside>
  );
});

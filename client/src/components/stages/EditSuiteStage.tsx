import { Clapperboard, Music2, Pause, Play, RotateCcw, Volume2, VolumeX } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties } from "react";
import { shotFrame } from "@/lib/studio";
import { useStudioStore } from "@/stores/useStudioStore";
import type { BgmTrack } from "@/types/studio";
import { buildSoundCues, outgoingTransition, useAudioCatalog, type TimelineCue } from "../timeline/audio-scene";
import { DiagnosisDrawer } from "../timeline/DiagnosisDrawer";
import { MultiTrackBar } from "../timeline/MultiTrackBar";
import { buildTimeline, timecode } from "../timeline/timing";
import "./edit-suite.css";

const defaultLight = "#AD8050";
const playbackAttempts = new WeakMap<HTMLMediaElement, number>();
const endCardDurationSec = 2.5;
const endCardFadeSec = 0.42;

function startMedia(element: HTMLMediaElement | null, immediate = false) {
  if (!element?.paused) return;
  const now = performance.now();
  if (!immediate && now - (playbackAttempts.get(element) ?? -Infinity) < 250) return;
  playbackAttempts.set(element, now);
  void element.play().catch(() => {});
}

function syncMedia(element: HTMLMediaElement | null, time: number, playing: boolean) {
  if (!element) return;
  if (!playing && !element.paused) element.pause();
  if (!Number.isFinite(element.duration) || element.duration <= 0) return;

  const end = Math.max(0, element.duration - 0.04);
  const target = Math.max(0, Math.min(end, time));
  const drift = Math.abs(element.currentTime - target);
  if (drift > (playing ? 0.17 : 0.025)) element.currentTime = target;
  if (playing && time < end) startMedia(element);
  if (time >= end && !element.paused) element.pause();
}

function fadeAtEdges(position: number, duration: number, fadeIn: number, fadeOut: number) {
  return Math.max(0, Math.min(1, position / fadeIn, (duration - position) / fadeOut));
}

function musicTime(element: HTMLAudioElement, hook: number, position: number) {
  const remaining = element.duration - hook;
  return Number.isFinite(remaining) && remaining > 0 ? hook + position % remaining : hook + position;
}

function CueAudio({ cue, position, running, gain, asmrVolume }: {
  cue: TimelineCue; position: number; running: boolean; gain: number; asmrVolume: number;
}) {
  const element = useRef<HTMLAudioElement>(null);
  const offset = position - cue.time;
  const active = running && offset >= 0 && offset < cue.durationSec;
  const volume = cue.gain * gain * (cue.isBridge ? 1 : asmrVolume) * fadeAtEdges(offset, cue.durationSec, 0.012, 0.012);

  useEffect(() => {
    if (!element.current) return;
    element.current.volume = volume;
    syncMedia(element.current, offset, active);
  }, [offset, active, volume]);

  return <audio ref={element} src={cue.track.previewUrl ?? undefined} preload="auto"
    onLoadedMetadata={() => syncMedia(element.current, offset, active)} />;
}

interface Audition {
  track: BgmTrack;
  start: number;
}

export function EditSuiteStage() {
  const assets = useStudioStore((state) => state.assets);
  const shots = useStudioStore((state) => state.shots);
  const transitions = useStudioStore((state) => state.transitions);
  const audio = useStudioStore((state) => state.audio);
  const natureMorph = useStudioStore((state) => state.style === "nature_morph");
  const productName = useStudioStore((state) => state.productName);
  const promoText = useStudioStore((state) => state.promoText);
  const visible = useStudioStore((state) => state.activeMode === "edit");
  const selectedShotId = useStudioStore((state) => state.selectedShotId);
  const selectShot = useStudioStore((state) => state.selectShot);
  const updateShot = useStudioStore((state) => state.updateShot);
  const setAudio = useStudioStore((state) => state.setAudio);
  const { catalog, unavailable } = useAudioCatalog(visible);

  const [bgmDurations, setBgmDurations] = useState<Record<string, number>>({});
  const selectedTrack = catalog.bgmCatalog.find(({ id }) => id === audio.bgmTrackId);
  const musicDuration = selectedTrack ? bgmDurations[selectedTrack.id] : undefined;
  const { segments, total } = useMemo(
    () => buildTimeline(shots, transitions, audio, selectedTrack, musicDuration),
    [shots, transitions, audio, selectedTrack, musicDuration],
  );
  const soundCues = useMemo(() => buildSoundCues(
    segments, transitions, catalog.sfxCatalog, audio.enableTransitionSfx,
  ), [segments, transitions, catalog.sfxCatalog, audio.enableTransitionSfx]);
  const [playhead, setPlayhead] = useState(() => segments.find(({ shot }) => shot.id === selectedShotId)?.start ?? 0);
  const [playing, setPlaying] = useState(false);
  const [mixOpen, setMixOpen] = useState(false);
  const [muted, setMuted] = useState(false);
  const [masterVolume, setMasterVolume] = useState(1);
  const [audition, setAudition] = useState<Audition | null>(null);
  const clock = useRef(playhead);
  const clip = useRef<HTMLVideoElement>(null);
  const music = useRef<HTMLAudioElement>(null);

  const position = Math.min(playhead, total);
  const running = visible && playing;
  const activeIndex = segments.findIndex(({ end }) => position < end);
  const current = activeIndex < 0 ? segments.at(-1) : segments[activeIndex];
  const currentShot = current?.shot;
  const selectedShot = shots.find(({ id }) => id === selectedShotId);
  const diagnosing = Boolean(mixOpen || selectedShot);
  const activeAsset = assets.find(({ id }) => id === currentShot?.referenceAssetId);
  const still = currentShot ? shotFrame(currentShot, activeAsset) : undefined;
  const videoUrl = currentShot?.videoClipUrl;
  const activeTrack = audition?.track ?? selectedTrack;
  const musicUrl = activeTrack?.fileExists ? activeTrack.previewUrl : null;
  const hook = audio.bgmHookStartSec ?? selectedTrack?.hookStartSec ?? 0;
  const localTime = Math.max(0, position - (current?.start ?? 0));
  const localDuration = currentShot?.durationSec ?? 0;
  const gain = muted ? 0 : masterVolume;
  const endCardStart = Math.max(segments.at(-1)?.start ?? total, total - (natureMorph ? 2.2 : endCardDurationSec));
  const endCardOpacity = Math.max(0, Math.min(1, (position - endCardStart) / endCardFadeSec));
  const showEndCard = audio.showEndCard && currentShot?.role === "cta" && current === segments.at(-1) && position >= endCardStart;
  const endCardTitle = productName.replace(/\s+/g, " ").trim();
  const endCardSubtext = (audio.endCardSubtext ?? promoText).replace(/\s+/g, " ").trim();

  const seek = useCallback((value: number) => {
    const next = Math.min(Math.max(0, value), total);
    clock.current = next;
    setPlayhead(next);
    if (next >= total) setPlaying(false);
  }, [total]);

  useEffect(() => {
    if (!running) return;
    let previous = performance.now();
    let frame = 0;
    function advance(now: number) {
      const next = Math.min(total, clock.current + (now - previous) / 1000);
      previous = now;
      clock.current = next;
      setPlayhead(next);
      if (next < total) frame = requestAnimationFrame(advance);
      else setPlaying(false);
    }
    frame = requestAnimationFrame(advance);
    return () => cancelAnimationFrame(frame);
  }, [running, total]);

  useEffect(() => {
    if (!clip.current) return;
    clip.current.volume = audio.asmrVolume * gain * fadeAtEdges(localTime, localDuration, 0.012, 0.012);
    syncMedia(clip.current, localTime, running);
  }, [audio.asmrVolume, gain, localDuration, localTime, running, videoUrl]);

  useEffect(() => {
    const element = music.current;
    if (!element) return;
    if (audition && visible) {
      element.volume = audio.bgmVolume * gain;
      return;
    }
    const fade = fadeAtEdges(position, total, 0.6, 1.5);
    element.volume = audio.bgmVolume * gain * fade;
    syncMedia(element, musicTime(element, hook, position), running && Boolean(musicUrl));
  }, [audio.bgmVolume, audition, gain, hook, musicUrl, position, running, total, visible]);

  useEffect(() => {
    const element = music.current;
    if (!visible || !audition || !element) return;

    function fromHook() {
      if (!element || !audition || !Number.isFinite(element.duration)) return;
      element.currentTime = Math.max(0, Math.min(audition.start, element.duration - 0.1));
      startMedia(element, true);
    }
    if (element.readyState >= HTMLMediaElement.HAVE_METADATA) fromHook();
    else element.addEventListener("loadedmetadata", fromHook, { once: true });
    return () => element.removeEventListener("loadedmetadata", fromHook);
  }, [audition, musicUrl, visible]);

  const stopAudition = useCallback(() => {
    music.current?.pause();
    setAudition(null);
  }, []);

  const onAudition = useCallback((track: BgmTrack, start: number, force = false) => {
    if (!track.previewUrl || !track.fileExists) return;
    if (audition?.track.id === track.id && !force) {
      stopAudition();
      return;
    }
    clip.current?.pause();
    setPlaying(false);
    setAudition({ track, start });
    const element = music.current;
    if (element) {
      const url = new URL(track.previewUrl, window.location.href).href;
      if (element.src !== url) element.src = track.previewUrl;
      if (Number.isFinite(element.duration)) element.currentTime = Math.min(start, Math.max(0, element.duration - 0.1));
      startMedia(element, true);
    }
  }, [audition, stopAudition]);

  const changeHook = useCallback((start: number) => {
    setAudio({ bgmHookStartSec: start });
    if (selectedTrack && !running) onAudition(selectedTrack, start, true);
  }, [onAudition, running, selectedTrack, setAudio]);

  const changeTrack = useCallback((track: BgmTrack | null) => {
    if (track?.id === selectedTrack?.id) return;
    setAudio({ bgmTrackId: track?.id ?? null, bgmHookStartSec: null });
    if (!audition) return;
    if (track?.fileExists && track.previewUrl) onAudition(track, track.hookStartSec, true);
    else stopAudition();
  }, [audition, onAudition, selectedTrack, setAudio, stopAudition]);

  const closeInspector = useCallback(() => {
    setMixOpen(false);
    selectShot(null);
    if (audition) stopAudition();
  }, [audition, selectShot, stopAudition]);

  function togglePlayback() {
    if (!total) return;
    if (playing) {
      setPlaying(false);
      return;
    }
    if (audition) stopAudition();
    if (position >= total) seek(0);
    startMedia(clip.current, true);
    if (!audition && selectedTrack?.fileExists) startMedia(music.current, true);
    setPlaying(true);
  }

  const adjacentEffects = useMemo(() => segments.slice(0, -1).map(({ shot, end }, index) => {
    const transition = outgoingTransition(shot, segments[index + 1].shot, transitions);
    return { cut: end, preset: shot.transitionPreset ?? transition?.preset, duration: transition?.visual.durationSec || 0.22 };
  }), [segments, transitions]);
  const activeEffect = adjacentEffects.find(({ cut, preset, duration }) => preset && /defocus|whip/.test(preset)
    && Math.abs(position - cut) < duration / 2);
  const strength = activeEffect ? 1 - Math.abs(position - activeEffect.cut) / (activeEffect.duration / 2) : 0;
  const whip = !!activeEffect?.preset?.includes("whip");
  const frameStyle = activeEffect ? {
    filter: `blur(${strength * (whip ? 12 : 7)}px)`,
    transform: whip ? `translateX(${(position < activeEffect.cut ? -1 : 1) * strength * 5}%) scale(1.13)` : "scale(1.045)",
  } : undefined;

  return (
    <section className="edit-suite" aria-label="剪辑室" data-diagnosing={diagnosing}>
      <div className="edit-workspace">
        <header className="edit-heading">
          <Clapperboard size={19} strokeWidth={1.5} />
          <div><h1>剪辑室</h1><span>竖屏成片预览</span></div>
        </header>
        <div className="edit-screen-area">
          <div className="edit-monitor-wrap">
            <motion.div className="edit-ambient" animate={{ backgroundColor: activeAsset?.visionTags.dominantColors[0] ?? defaultLight }}
              transition={{ duration: 0.55 }} aria-hidden="true" />
            <div className="edit-monitor">
              <div className="edit-visual" style={frameStyle}>
                {videoUrl ? (
                  <video src={videoUrl} ref={clip} poster={still} preload="auto" playsInline muted={!gain || !audio.asmrVolume}
                    onLoadedMetadata={() => syncMedia(clip.current, localTime, running)} aria-label={currentShot?.title ?? "分镜画面"} />
                ) : still ? (
                  <motion.img src={still} alt="" key={still} initial={false}
                    animate={{ scale: 1.015 + ((localTime / (currentShot?.durationSec || 1)) * 0.065) }}
                    transition={{ duration: 0.14, ease: "linear" }} />
                ) : <Clapperboard className="edit-monitor-empty" size={36} strokeWidth={1.5} />}
              </div>
              {showEndCard && (
                <div className="edit-end-card" aria-label="极简杂志尾标" style={{ opacity: endCardOpacity }}>
                  {endCardTitle && (
                    <span className="edit-end-card-title" style={{ "--fit-size": Math.min(5.926, 83 / Math.max(1, Array.from(endCardTitle).length)) + "cqw" } as CSSProperties}>{endCardTitle}</span>
                  )}
                  {!natureMorph && endCardSubtext && (
                    <span className="edit-end-card-subtext" style={{ "--fit-size": Math.min(3.055, 83 / Math.max(1, Array.from(endCardSubtext).length)) + "cqw" } as CSSProperties}>{endCardSubtext}</span>
                  )}
                </div>
              )}
            </div>
          </div>

          <div className="edit-screen-toolbar">
            <div className="edit-player-controls" aria-label="预览播放控制">
              <button type="button" className="edit-play-button" aria-label={playing ? "暂停" : "播放"} disabled={!total} onClick={togglePlayback}>
                {playing ? <Pause size={15} strokeWidth={1.5} /> : <Play size={15} strokeWidth={1.5} />}
              </button>
              <span className="edit-timecode">{timecode(position)} <span>/ {timecode(total)}</span></span>
              <div className="edit-control-divider" />
              <button type="button" className="edit-icon-button" aria-label={muted ? "取消静音" : "静音"} aria-pressed={muted} onClick={() => setMuted((value) => !value)}>
                {muted || !masterVolume ? <VolumeX size={16} strokeWidth={1.5} /> : <Volume2 size={16} strokeWidth={1.5} />}
              </button>
              <input className="edit-master-volume" type="range" min={0} max={1} step={0.01} value={gain}
                aria-label="预览音量" onChange={(event) => { setMuted(false); setMasterVolume(Number(event.target.value)); }} />
            </div>
            <div className="edit-monitor-actions">
              <button type="button" className="edit-monitor-adjust" aria-pressed={diagnosing}
                aria-label="打开氛围与尾标" onClick={() => setMixOpen(true)}>
                <Music2 size={14} strokeWidth={1.5} /> 氛围与尾标
              </button>
              {currentShot && (
                <button type="button" className="edit-monitor-adjust" aria-label="修改本镜" onClick={() => selectShot(currentShot.id)}>
                  <RotateCcw size={14} strokeWidth={1.5} /> 修改本镜
                </button>
              )}
            </div>
          </div>
        </div>

        <MultiTrackBar segments={segments} total={total} time={position} assets={assets} transitions={transitions}
          soundCues={soundCues} asmrVolume={audio.asmrVolume} music={selectedTrack} hook={hook}
          auditioning={!!selectedTrack && audition?.track.id === selectedTrack.id}
          selectedShotId={selectedShotId} onSeek={seek}
          onSelectShot={(id, start) => { selectShot(id); seek(start); }}
          onTransitionChange={natureMorph ? undefined : (id, transitionPreset) => updateShot(id, { transitionPreset })}
          onAudition={() => {
            if (selectedTrack?.fileExists) onAudition(selectedTrack, hook);
            else setMixOpen(true);
          }} />
      </div>
      <audio ref={music} src={musicUrl ?? undefined} preload="metadata"
        onEnded={() => { if (audition) stopAudition(); }}
        onError={() => { if (audition) stopAudition(); }}
        onLoadedMetadata={(event) => {
          const element = event.currentTarget;
          if (activeTrack && Number.isFinite(element.duration)) {
            const { id } = activeTrack;
            const length = element.duration;
            setBgmDurations((previous) => previous[id] === length ? previous : { ...previous, [id]: length });
          }
          if (!audition) syncMedia(element, musicTime(element, hook, position), running);
        }} />
      {soundCues.filter(({ track }) => track.fileExists && !!track.previewUrl).map((cue) => (
        <CueAudio cue={cue} key={cue.id} position={position} running={running} gain={gain} asmrVolume={audio.asmrVolume} />
      ))}
      <AnimatePresence initial={false}>
        {diagnosing && (
          <DiagnosisDrawer key="diagnosis" shot={selectedShot} catalog={catalog} unavailable={unavailable}
            auditioningId={audition?.track.id ?? null} bgmDurations={bgmDurations}
            onClose={closeInspector} onAudition={onAudition} onHookChange={changeHook} onTrackChange={changeTrack} />
        )}
      </AnimatePresence>
    </section>
  );
}

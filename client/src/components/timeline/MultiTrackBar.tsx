import { AudioLines, Film, Headphones, Music2, Pause } from "lucide-react";
import { useRef } from "react";
import type { CSSProperties, KeyboardEvent, PointerEvent } from "react";
import { Popover, PopoverClose, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { shotFrame } from "@/lib/studio";
import type { AssetItem, BgmTrack, StudioTransition } from "@/types/studio";
import { cueLabel, outgoingTransition, TRANSITION_OPTIONS, transitionOption, type TimelineCue } from "./audio-scene";
import { timecode, type TimelineSegment } from "./timing";

interface MultiTrackBarProps {
  segments: TimelineSegment[];
  total: number;
  time: number;
  selectedShotId: string | null;
  assets: AssetItem[];
  transitions: StudioTransition[];
  soundCues: TimelineCue[];
  asmrVolume: number;
  music?: BgmTrack;
  hook: number;
  auditioning: boolean;
  onSeek: (time: number) => void;
  onSelectShot: (id: string, start: number) => void;
  onTransitionChange?: (id: string, preset: typeof TRANSITION_OPTIONS[number]["id"]) => void;
  onAudition: () => void;
}

const waveform = [4, 7, 5, 9, 10, 5, 8, 5, 4, 7, 10, 6, 9, 4, 5, 8, 4, 7, 5, 6, 9, 5, 3, 7, 4, 8];
const lanes = [
  ["V1", "视频分镜", Film],
  ["A1", "咖啡 ASMR 与声桥", AudioLines],
  ["A2", "氛围轻音乐", Music2],
] as const;

export function MultiTrackBar({
  segments, total, time, selectedShotId, assets, transitions, soundCues, asmrVolume,
  music, hook, auditioning, onSeek, onSelectShot, onTransitionChange, onAudition,
}: MultiTrackBarProps) {
  const ruler = useRef<HTMLDivElement>(null);
  const tickStep = total > 24 ? 5 : 4;
  const ticks = [0, ...Array.from({ length: Math.max(0, Math.ceil(total / tickStep) - 1) }, (_, index) => (index + 1) * tickStep)];
  if (total > 0) ticks.push(total);
  const ratio = (value: number) => `${total ? value / total * 100 : 0}%`;
  const clipWidth = (segment: TimelineSegment): CSSProperties => ({ flexBasis: ratio(segment.end - segment.start) });

  function seekByPointer(event: PointerEvent<HTMLElement>) {
    const bounds = ruler.current?.getBoundingClientRect();
    if (!bounds?.width) return;
    const progress = Math.max(0, Math.min(1, (event.clientX - bounds.left) / bounds.width));
    onSeek(progress * total);
  }

  function capturePlayhead(event: PointerEvent<HTMLElement>) {
    if (!total || event.button !== 0) return;
    event.preventDefault();
    event.currentTarget.focus();
    event.currentTarget.setPointerCapture(event.pointerId);
    seekByPointer(event);
  }

  function dispatchSeekKey(event: KeyboardEvent<HTMLElement>) {
    const step = event.shiftKey ? 1 : 0.2;
    const keys: Partial<Record<string, number>> = {
      ArrowLeft: time - step,
      ArrowRight: time + step,
      Home: 0,
      End: total,
    };
    const target = keys[event.key];
    if (target === undefined) return;
    event.preventDefault();
    onSeek(Math.min(total, Math.max(0, target)));
  }

  let musicLabel = "选择氛围轻音乐";
  if (music) {
    const title = music.displayTitle || music.title;
    const artist = music.placeholder ? null : music.displayArtist || music.artist;
    musicLabel = [title, artist, `${music.bpm} BPM`, `从 ${timecode(hook)} 切入`].filter(Boolean).join(" · ");
  }

  return (
    <section className="edit-timeline" aria-label="三轨时间轴">
      <div className="edit-track-labels">
        <div className="edit-timeline-heading">时间轴</div>
        {lanes.map(([code, name, Icon]) => (
          <div className="edit-track-label" key={code}>
            <Icon size={14} strokeWidth={1.5} />
            <span>{name}</span>
            <small>{code}</small>
          </div>
        ))}
      </div>

      <div className="edit-track-area">
        <div ref={ruler} className="edit-ruler" role="slider" aria-label="时间轴播放头"
          aria-valuemin={0} aria-valuemax={total} aria-valuenow={Number(time.toFixed(1))}
          aria-valuetext={timecode(time)} tabIndex={total ? 0 : -1}
          onPointerDown={capturePlayhead} onPointerMove={(event) => {
            if (event.currentTarget.hasPointerCapture(event.pointerId)) seekByPointer(event);
          }} onKeyDown={dispatchSeekKey}>
          {ticks.map((tick, index) => (
            <span className={index === 0 ? "edit-tick-first" : index === ticks.length - 1 ? "edit-tick-last" : undefined}
              key={tick} style={{ left: ratio(tick) }} aria-hidden="true">
              {timecode(tick).slice(0, -2)}
            </span>
          ))}
        </div>

        <div className="edit-video-row">
          <div className="edit-track edit-track-video" aria-label="视频分镜">
            {segments.map((segment) => {
              const { shot, start } = segment;
              const frame = shotFrame(shot, assets.find((asset) => asset.id === shot.referenceAssetId));
              const live = time >= start && (time < segment.end || (time === total && segment.end === total));
              return (
                <button className="edit-track-clip edit-video-clip" type="button" key={shot.id}
                  data-live={live} aria-pressed={selectedShotId === shot.id}
                  aria-label={`镜头 ${shot.index} · ${shot.title} · ${shot.durationSec} 秒`}
                  style={clipWidth(segment)} onClick={() => onSelectShot(shot.id, start)}>
                  {frame && <img src={frame} alt="" draggable={false} />}
                  <span>{String(shot.index).padStart(2, "0")} <b>{shot.title}</b></span>
                </button>
              );
            })}
          </div>
          {segments.slice(0, -1).map(({ shot, end }, index) => {
            const transition = outgoingTransition(shot, segments[index + 1].shot, transitions);
            const current = transitionOption(shot.transitionPreset ?? transition?.preset);
            if (!onTransitionChange) return (
              <span key={shot.id} className="edit-cut-button" data-fixed style={{ left: ratio(end) }} role="img" aria-label={current.label} title={current.label}>
                {current.badge}
              </span>
            );
            return (
              <Popover key={shot.id}>
                <PopoverTrigger asChild>
                  <button type="button" className="edit-cut-button" style={{ left: ratio(end) }}
                    aria-label={`更改镜头 ${shot.index} 转场 · ${current.label}`}>
                    {current.badge}
                  </button>
                </PopoverTrigger>
                <PopoverContent className="edit-cut-options" align="center" aria-label="转场方式">
                  {TRANSITION_OPTIONS.map(({ id, label, badge }) => (
                    <PopoverClose asChild key={id}>
                      <button type="button" aria-pressed={current.id === id} onClick={() => onTransitionChange(shot.id, id)}>
                        <span>{label}</span><small>{badge}</small>
                      </button>
                    </PopoverClose>
                  ))}
                </PopoverContent>
              </Popover>
            );
          })}
        </div>

        <div className="edit-asmr-row" aria-label="咖啡 ASMR 与声桥">
          <div className="edit-track edit-track-asmr">
            {segments.map((segment, index) => (
              <div className="edit-track-clip edit-asmr-clip" key={segment.shot.id} style={clipWidth(segment)}
                data-silent={!segment.shot.videoClipUrl || segment.shot.source === "mock" || !asmrVolume}>
                <span className="edit-waveform" aria-hidden="true" style={{ "--audio-level": asmrVolume } as CSSProperties}>
                  {waveform.map((height, bar) => <i key={bar} style={{ height: waveform[(bar + index * 4) % waveform.length] ?? height }} />)}
                </span>
              </div>
            ))}
          </div>
          <span className="edit-asmr-level">原声 {Math.round(asmrVolume * 100)}%</span>
          {soundCues.map((cue) => (
            <span className="edit-asmr-cue" key={cue.id} data-unavailable={!cue.track.fileExists || undefined}
              data-bridge={cue.isBridge || undefined} data-edge={cue.time < 0.8 || undefined}
              style={{ left: ratio(cue.time) }} title={`${cueLabel(cue)} · ${timecode(cue.time)}${cue.track.fileExists ? "" : " · 未安装"}`}>
              <i aria-hidden="true" /><span>{cueLabel(cue)}</span>
            </span>
          ))}
        </div>

        <div className="edit-track" aria-label="氛围轻音乐">
          <button className="edit-track-clip edit-music-clip" type="button"
            aria-label={music?.fileExists ? auditioning ? "停止试听配乐" : "试听当前配乐" : "打开氛围配乐面板"}
            aria-pressed={music?.fileExists ? auditioning : undefined} data-silent={!music?.fileExists}
            title={musicLabel} onClick={onAudition}>
            <span className="edit-waveform" aria-hidden="true">
              {waveform.concat(waveform, waveform, waveform).map((height, index) => <i key={index} style={{ height }} />)}
            </span>
            {auditioning ? <Pause size={13} strokeWidth={1.5} /> : <Headphones size={13} strokeWidth={1.5} />}
            <span>{musicLabel}</span>
          </button>
        </div>

        {total > 0 && <div aria-hidden="true" className="edit-playhead" style={{ left: ratio(time) }} />}
      </div>
    </section>
  );
}

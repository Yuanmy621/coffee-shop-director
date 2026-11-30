import type { AudioSettings, BgmTrack, ShotItem, StudioTransition } from "@/types/studio";

export interface TimelineSegment {
  shot: ShotItem;
  start: number;
  end: number;
}

const fps = 30;

export function buildTimeline(
  shots: ShotItem[], transitions: StudioTransition[], audio: AudioSettings, music?: BgmTrack, musicDuration?: number,
) {
  let elapsed = 0;
  const authored = [0, ...shots.map((shot) => Math.round((elapsed += shot.durationSec) * fps))];
  const boundaries = [...authored];
  const total = authored[authored.length - 1];
  if (total > 0 && music?.fileExists && audio.bgmVolume > 0 && music.bpm > 0) {
    const bar = 60 * (music.beatsPerBar ?? 4) / music.bpm;
    const anchor = music.beatAnchorSec ?? music.hookStartSec;
    const start = audio.bgmHookStartSec ?? music.hookStartSec;
    const phase = (((anchor - start) % bar) + bar) % bar;
    const duration = total / fps;
    const loop = musicDuration ? Math.min(duration, Math.max(1 / fps, musicDuration - start)) : duration;
    const grid: number[] = [];
    for (let offset = 0; offset < duration; offset += loop) {
      for (let beat = phase; beat < loop && offset + beat < duration; beat += bar) {
        grid.push(Math.round((offset + beat) * fps));
      }
    }
    for (let index = 1; index < shots.length; index += 1) {
      const from = shots[index - 1].id;
      const to = shots[index].id;
      if (!transitions.some((cut) => cut.fromShotId === from && cut.toShotId === to && cut.visual.beatSync)) continue;
      const cut = authored[index];
      const low = boundaries[index - 1] + Math.min(2 * fps, cut - authored[index - 1]);
      const high = authored[index + 1] - Math.min(2 * fps, authored[index + 1] - cut);
      const candidates = grid.filter((frame) => frame >= low && frame <= high);
      boundaries[index] = candidates.slice(1).reduce(
        (best, frame) => Math.abs(frame - cut) < Math.abs(best - cut) ? frame : best,
        candidates[0] ?? cut,
      );
    }
  }
  const segments = shots.map((shot, index): TimelineSegment => ({
    shot, start: boundaries[index] / fps, end: boundaries[index + 1] / fps,
  }));
  return { segments, total: total / fps };
}

export function timecode(seconds: number) {
  const tenths = Math.max(0, Math.floor((seconds + 0.00001) * 10));
  const minutes = Math.floor(tenths / 600);
  const wholeSeconds = Math.floor(tenths / 10) % 60;
  return `${String(minutes).padStart(2, "0")}:${String(wholeSeconds).padStart(2, "0")}.${tenths % 10}`;
}

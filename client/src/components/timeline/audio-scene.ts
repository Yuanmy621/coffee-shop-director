import { useEffect, useState } from "react";
import { studioApi } from "@/services/apiClient";
import type { AudioCatalog, ShotItem, SfxTrack, StudioTransition } from "@/types/studio";
import type { TimelineSegment } from "./timing";

export const TRANSITION_OPTIONS = [
  { id: "match_on_action", label: "动作匹配", badge: "Match Cut" },
  { id: "defocus_bokeh", label: "失焦散景", badge: "Defocus" },
  { id: "whip_pan_right", label: "甩镜模糊", badge: "Whip Pan" },
] as const;

const OTHER_TRANSITIONS: Record<string, { label: string; badge: string }> = {
  clean_hard_cut: { label: "干净硬切", badge: "Cut" },
  eye_trace_hard_cut: { label: "视线居中定帧", badge: "Eye Match" },
  settled_hero_cut: { label: "抽手居中接定帧", badge: "Hero Cut" },
  first_last_frame: { label: "首尾帧接续", badge: "Frame Match" },
  passing_wipe: { label: "前景划过", badge: "Wipe" },
  speed_ramp: { label: "速度坡度", badge: "Ramp" },
  beat_hard_cut: { label: "踩点硬切", badge: "Beat Cut" },
  vortex_fill_match: { label: "满幅液浪叠化", badge: "液浪叠化" },
  first_last_shared_frame: { label: "共享 K3 硬切", badge: "K3 硬切" },
  bokeh_rack_focus: { label: "散景合焦叠化", badge: "散景合焦" },
};

export const emptyAudioCatalog: AudioCatalog = { bgmCatalog: [], sfxCatalog: [] };

export function useAudioCatalog(enabled = true) {
  const [catalog, setCatalog] = useState(emptyAudioCatalog);
  const [unavailable, setUnavailable] = useState(false);

  useEffect(() => {
    if (!enabled) return;
    let active = true;
    void studioApi.audioCatalog().then((next) => {
      if (!active) return;
      setCatalog(next);
      setUnavailable(false);
    }).catch(() => {
      if (active) setUnavailable(true);
    });
    return () => { active = false; };
  }, [enabled]);

  return { catalog, unavailable };
}

export function outgoingTransition(shot: ShotItem, next: ShotItem | undefined, transitions: StudioTransition[]) {
  if (!next) return undefined;
  return transitions.find(({ fromShotId, toShotId }) => fromShotId === shot.id && toShotId === next.id);
}

export function transitionOption(preset: string | null | undefined) {
  const exact = TRANSITION_OPTIONS.find(({ id }) => id === preset);
  if (exact) return exact;
  if (preset?.includes("defocus")) return TRANSITION_OPTIONS[1];
  if (preset?.includes("whip")) return TRANSITION_OPTIONS[2];
  const id = preset || "clean_hard_cut";
  return { id, ...(OTHER_TRANSITIONS[id] ?? OTHER_TRANSITIONS.clean_hard_cut) };
}

export interface TimelineCue {
  id: string;
  track: SfxTrack;
  time: number;
  leadSec: number;
  isBridge: boolean;
  durationSec: number;
  gain: number;
}

export function buildSoundCues(
  segments: TimelineSegment[],
  transitions: StudioTransition[],
  catalog: SfxTrack[],
  enableBridge: boolean,
) {
  const cues: TimelineCue[] = [];

  segments.forEach(({ shot, start, end }, index) => {
    const sfx = catalog.find(({ id }) => id === shot.sfxId);
    if (sfx && sfx.category !== "transition") {
      cues.push({
        id: `${shot.id}-sound`, track: sfx, time: start, leadSec: 0, isBridge: false,
        durationSec: end - start, gain: sfx.defaultGain,
      });
    }
    if (!enableBridge || !segments[index + 1]) return;

    const bridge = outgoingTransition(shot, segments[index + 1].shot, transitions)?.audioBridge;
    const override = sfx?.category === "transition" ? sfx : undefined;
    const bridgeTrack = override ?? catalog.find(({ id }) => id === bridge?.sfxId);
    if (bridgeTrack && (override || bridge?.type !== "none")) {
      const leadSec = override ? -override.jCutLeadSec : bridge?.leadSec ?? 0;
      cues.push({
        id: `${shot.id}-bridge`,
        track: bridgeTrack,
        time: Math.max(0, end + leadSec),
        leadSec,
        isBridge: true,
        durationSec: override ? Math.max(0.45, -leadSec + 0.25) : bridge?.durationSec ?? 0.65,
        gain: bridgeTrack.defaultGain * (override ? 1 : 10 ** ((bridge?.gainDb ?? 0) / 20)),
      });
    }
    for (const layer of bridge?.additionalCues ?? []) {
      if (layer.sfxId === bridgeTrack?.id) continue;
      const track = catalog.find(({ id }) => id === layer.sfxId);
      if (!track) continue;
      cues.push({
        id: `${shot.id}-bridge-${track.id}`, track, time: Math.max(0, end + layer.leadSec),
        leadSec: layer.leadSec, isBridge: true, durationSec: layer.durationSec, gain: layer.gain,
      });
    }
  });

  return cues;
}

export function cueLabel({ track, leadSec }: TimelineCue) {
  const offset = leadSec === 0 ? "" : ` ${leadSec > 0 ? "+" : "−"}${Math.abs(leadSec)}s`;
  const name = track.id === "sfx_ice_clink" ? "冰块声"
    : track.id === "sfx_whip_whoosh" ? "Whoosh"
      : track.name;
  return name + offset;
}

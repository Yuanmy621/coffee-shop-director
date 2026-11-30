import { arrayMove } from "@dnd-kit/sortable";
import { toast } from "sonner";
import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";
import { demoMessages, demoProject } from "@/lib/demo";
import { compileLocalShot, compileLocalStoryboard, DEFAULT_BGM, defaultAudio, defaultSoundCue, DIAGNOSES, planTransitions, STYLE_OPTIONS, suggestBeatDurations } from "@/lib/studio";
import { FlowBridgeRequired, studioApi } from "@/services/apiClient";
import { readLegacyProject } from "@/services/legacyProject";
import type {
  AssetItem, AudioSettings, ClipResult, CopilotMessage, DiagnosisId, Provider, ShotItem,
  ShotRevision, StudioBrief, StudioFlowPackage, StudioMode, StudioProject, StudioProjectEvent, StudioStyle,
} from "@/types/studio";
import { projectStorage } from "./projectStorage";

interface StudioState extends StudioProject {
  messages: CopilotMessage[];
  bridgeShotId: string | null;
  bridgeOpen: boolean;
  flowPackages: Record<string, StudioFlowPackage>;
  flowMessages: Record<string, string>;
  exportOpen: boolean;
  assistantBusy: boolean;
  planning: boolean;
  planSignature: string;
  setActiveMode: (mode: StudioMode) => void;
  setCopilotOpen: (open: boolean) => void;
  setBrief: (patch: Partial<Omit<StudioBrief, "style">>) => void;
  setStyle: (style: StudioStyle) => void;
  setProvider: (provider: Provider) => void;
  setAudio: (patch: Partial<AudioSettings>) => void;
  selectShot: (id: string | null) => void;
  addAssets: (files: File[]) => Promise<void>;
  removeAsset: (id: string) => void;
  toggleNormalized: (id: string) => void;
  planStoryboard: (force?: boolean) => Promise<void>;
  reorderShots: (activeId: string, overId: string) => void;
  updateShot: (id: string, patch: Partial<ShotItem>) => void;
  sendInstruction: (text: string) => Promise<void>;
  undoShotEdit: (messageId: string) => void;
  generateAll: () => Promise<void>;
  generateShot: (id: string, diagnosis?: DiagnosisId) => Promise<void>;
  openBridge: (id: string | null) => void;
  closeBridge: () => void;
  prepareFlow: (id: string, nextVersion?: boolean) => Promise<StudioFlowPackage>;
  acceptProjectEvent: (event: StudioProjectEvent) => void;
  applyClip: (id: string, clip: ClipResult) => void;
  activateRevision: (id: string, versionId: string) => void;
  setExportOpen: (open: boolean) => void;
}

function message(role: CopilotMessage["role"], type: CopilotMessage["type"], content: string, details?: Partial<CopilotMessage>): CopilotMessage {
  return { id: crypto.randomUUID(), role, type, content, ...details };
}

function briefOf(state: StudioBrief): StudioBrief {
  const { productName, promoText, sellingPoints, style, targetDurationSec } = state;
  return { productName, promoText, sellingPoints, style, targetDurationSec };
}

function planSignature(state: Pick<StudioProject, "productName" | "promoText" | "sellingPoints" | "assets" | "style" | "targetDurationSec">) {
  return JSON.stringify([
    state.productName, state.promoText, state.sellingPoints, state.style, state.targetDurationSec,
    state.assets.map((asset) => asset.id),
  ]);
}

function shotDirection(shot: Pick<ShotItem, "directorIntent" | "compiledPrompt" | "cameraPreset" | "cameraAngle" | "cameraMovement">) {
  const { directorIntent, compiledPrompt, cameraPreset, cameraAngle, cameraMovement } = shot;
  return { directorIntent, compiledPrompt, cameraPreset, cameraAngle, cameraMovement };
}

function describeError(error: unknown) {
  return error instanceof Error ? error.message : "暂时无法完成，请重试。";
}

function requireShot(id: string, state: StudioState) {
  return state.shots.find((item) => item.id === id);
}

function clipVersion(shot: ShotItem, clip: ClipResult, filmed: ShotItem): ShotItem {
  if (clip.serverRevision && shot.revisionHistory.some((revision) => revision.serverRevision === clip.serverRevision)) {
    return shot;
  }
  const revision: ShotRevision = {
    id: crypto.randomUUID(), serverRevision: clip.serverRevision, videoClipUrl: clip.videoClipUrl,
    actualDurationSec: clip.durationSec, provider: clip.provider,
    createdAt: new Date().toISOString(), ...shotDirection(filmed), diagnosis: filmed.diagnosis,
  };
  const revisionHistory = [...shot.revisionHistory, revision];
  return clip.serverRevision && clip.serverRevision < newestServerRevision(shot)
    ? { ...shot, revisionHistory }
    : applyRevision({ ...shot, revisionHistory }, revision);
}

function newestServerRevision(shot: ShotItem) {
  return Math.max(0, ...shot.revisionHistory.map(({ serverRevision }) => serverRevision ?? 0));
}

function applyRevision(shot: ShotItem, revision: ShotRevision, restoreDirection = false): ShotItem {
  return {
    ...shot, ...(restoreDirection && shotDirection(revision)),
    videoClipUrl: revision.videoClipUrl, actualDurationSec: revision.actualDurationSec,
    source: revision.provider, versionId: revision.id, diagnosis: revision.diagnosis,
    status: "ready", progress: 100, error: undefined,
  };
}

function mergeRemoteShot(local: ShotItem, remote: ShotItem, adopt: boolean): ShotItem {
  const revisionHistory = [...local.revisionHistory];
  for (const version of remote.revisionHistory) {
    const known = revisionHistory.findIndex((entry) =>
      entry.id === version.id || (version.serverRevision !== undefined && entry.serverRevision === version.serverRevision) ||
      (entry.serverRevision === undefined && entry.videoClipUrl === version.videoClipUrl),
    );
    if (known < 0) revisionHistory.push(version);
    else revisionHistory[known] = { ...version, id: revisionHistory[known].id };
  }
  const remoteActive = remote.revisionHistory.find((version) => version.id === remote.versionId);
  const selected = remoteActive?.serverRevision
    ? revisionHistory.find((version) => version.serverRevision === remoteActive.serverRevision)
    : revisionHistory.find((version) => version.id === remote.versionId);
  if (adopt && selected) return applyRevision({ ...local, revisionHistory }, selected);
  return { ...local, revisionHistory };
}

function reflowDuration(shots: ShotItem[], target: number) {
  const current = shots.reduce((total, shot) => total + shot.durationSec, 0);
  if (!current || target === current) return shots;
  let assigned = 0;
  return shots.map((shot, index) => {
    const next = index === shots.length - 1 ? Math.round((target - assigned) * 10) / 10
      : Math.round(shot.durationSec / current * target * 10) / 10;
    assigned += next;
    return { ...shot, durationSec: next };
  });
}

function restoreShot(shot: ShotItem, style: StudioStyle): ShotItem {
  const { id, index, title, role, durationSec, referenceAssetId, directorIntent, cameraPreset, cameraAngle,
    cameraMovement, firstFrameUrl, lastFrameUrl, compiledKeyframePrompt, compiledPrompt, status, progress,
    videoClipUrl, revisionHistory, versionId, actualDurationSec, source, diagnosis, error } = shot;
  return {
    id, index, title, role, durationSec, referenceAssetId, directorIntent, cameraPreset, cameraAngle,
    cameraMovement, firstFrameUrl, lastFrameUrl, compiledKeyframePrompt, compiledPrompt, status, progress,
    videoClipUrl, revisionHistory, versionId, actualDurationSec, source, diagnosis, error,
    asmrCue: defaultSoundCue(style, role), sfxId: null, beatAlignedDurationSec: durationSec, transitionPreset: null,
  };
}

const studioPersistence = createJSONStorage(() => projectStorage);
const storageKey = "studio-project-v2";
const pending = (shot: ShotItem) => shot.status === "queued" || shot.status === "generating";

export const useStudioStore = create<StudioState>()(persist((set, get) => {
  const packageRequests = new Map<string, Promise<StudioFlowPackage>>();
  const queuedEdits = new Map<string, { updates: Partial<ShotItem>; timer: number }>();
  const editWrites = new Map<string, Promise<void>>();

  function mutateShot(id: string, mutate: (shot: ShotItem) => ShotItem) {
    set((state) => {
      const index = state.shots.findIndex((shot) => shot.id === id);
      if (index === -1) return state;
      const current = state.shots[index];
      const next = mutate(current);
      if (current === next) return state;
      const shots = [...state.shots];
      shots[index] = next;
      return { shots };
    });
  }

  async function flushShotEdit(id: string) {
    const prior = editWrites.get(id);
    const queued = queuedEdits.get(id);
    if (!queued) return prior;
    clearTimeout(queued.timer);
    queuedEdits.delete(id);
    const writing = (async () => {
      await prior?.catch(() => undefined);
      const state = get();
      const edited = requireShot(id, state);
      if (!edited) return;
      const asset = state.assets.find((entry) => entry.id === edited.referenceAssetId);
      const direction = await studioApi.patchShot({ ...briefOf(state), shot: edited, asset, changes: queued.updates });
      mutateShot(id, (shot) => shot.compiledPrompt === edited.compiledPrompt && shot.directorIntent === edited.directorIntent
        ? { ...shot, ...direction } : shot);
    })();
    editWrites.set(id, writing);
    try { await writing; }
    finally { if (editWrites.get(id) === writing) editWrites.delete(id); }
  }

  function queueShotEdit(id: string, updates: Partial<ShotItem>) {
    const previous = queuedEdits.get(id);
    if (previous) clearTimeout(previous.timer);
    queuedEdits.set(id, {
      updates: { ...previous?.updates, ...updates },
      timer: window.setTimeout(() => void flushShotEdit(id).catch(() => {
        // Offline edits remain available in the local project.
      }), 230),
    });
  }

  function adoptPackage(flowPackage: StudioFlowPackage, reason?: string | null) {
    const state = get();
    const shot = requireShot(flowPackage.shotId, state);
    const current = state.flowPackages[flowPackage.shotId];
    if (!shot || (current && current.projectId === flowPackage.projectId && current.revision > flowPackage.revision)) return;
    if (current?.projectId === flowPackage.projectId && newestServerRevision(shot) >= flowPackage.revision) return;
    const fallback = Boolean(reason) && state.provider === "flow_playwright";
    const newPackage = current?.projectId !== flowPackage.projectId || current.revision !== flowPackage.revision;
    set({
      flowPackages: { ...state.flowPackages, [flowPackage.shotId]: flowPackage },
      flowMessages: { ...state.flowMessages, [flowPackage.shotId]: reason ?? "" },
      ...(fallback && { bridgeOpen: true, bridgeShotId: flowPackage.shotId }),
    });
    mutateShot(flowPackage.shotId, (item) => ({
      ...item, status: "generating", error: undefined,
      ...(newPackage && {
        progress: 0, compiledPrompt: flowPackage.compiledPrompt,
        firstFrameUrl: flowPackage.firstFrameUrl, lastFrameUrl: flowPackage.lastFrameUrl,
      }),
    }));
  }

  function append(next: CopilotMessage) {
    set((state) => ({ messages: [...state.messages, next] }));
  }

  async function stream(content: string) {
    const reply = message("assistant", "text", "");
    append(reply);
    const pieces = Array.from(content);
    for (let i = 5; i < pieces.length + 5; i += 5) {
      const visible = pieces.slice(0, i).join("");
      set((state) => ({ messages: state.messages.map((item) => item.id === reply.id ? { ...item, content: visible } : item) }));
      if (i < pieces.length) await new Promise((resolve) => window.setTimeout(resolve, 28));
    }
  }

  return {
    ...demoProject,
    messages: demoMessages,
    bridgeShotId: null,
    bridgeOpen: false,
    flowPackages: {},
    flowMessages: {},
    exportOpen: false,
    assistantBusy: false,
    planning: false,
    planSignature: planSignature(demoProject),
    setActiveMode: (activeMode) => set({ activeMode }),
    setCopilotOpen: (copilotOpen) => set({ copilotOpen }),
    setBrief: (patch) => set((state) => {
      const next = { ...briefOf(state), ...patch };
      if (patch.productName === undefined && patch.sellingPoints === undefined && patch.targetDurationSec === undefined) {
        return next;
      }
      const resized = reflowDuration(state.shots, next.targetDurationSec);
      const shots = patch.productName !== undefined || patch.sellingPoints !== undefined
        ? compileLocalStoryboard(next, resized, state.assets, state.transitions)
        : resized;
      return { ...next, shots: suggestBeatDurations(shots, state.audio) };
    }),
    setStyle: (style) => {
      if (style === get().style) return;
      const selected = STYLE_OPTIONS.find((option) => option.id === style);
      const notice = selected
        ? `已切换到「${selected.label}」，已按${selected.description.replace(" · ", "和")}同步更新拍摄提示。`
        : null;
      set((state) => {
        const audio = state.audio.bgmTrackId === DEFAULT_BGM[state.style] && state.audio.bgmHookStartSec === null
          ? { ...state.audio, bgmTrackId: DEFAULT_BGM[style] } : state.audio;
        const directed = state.shots.map((shot) => ({
          ...shot, preActionPose: undefined, asmrCue: shot.asmrCue === defaultSoundCue(state.style, shot.role)
            ? defaultSoundCue(style, shot.role) : shot.asmrCue,
        }));
        const transitions = planTransitions(style, directed);
        const shots = suggestBeatDurations(compileLocalStoryboard({ ...state, style }, directed, state.assets, transitions), audio);
        const updated = { style, shots, audio, transitions };
        if (!notice) return updated;
        const last = state.messages.at(-1);
        if (last?.role === "assistant" && last.type === "text" && last.content.startsWith("已切换到「")) {
          return {
            ...updated,
            messages: state.messages.map((item, idx) =>
              idx === state.messages.length - 1 ? { ...item, content: notice } : item,
            ),
          };
        }
        return { ...updated, messages: [...state.messages, message("assistant", "text", notice)] };
      });
    },
    setProvider: (provider) => set({
      provider: provider === "veo_api" ? "google_flow_bridge" : provider,
      bridgeOpen: false, bridgeShotId: null,
    }),
    setAudio: (patch) => set((state) => {
      const audio = { ...state.audio, ...patch };
      const updateBeats = audio.bgmTrackId !== state.audio.bgmTrackId || audio.bgmHookStartSec !== state.audio.bgmHookStartSec;
      return { audio, ...(updateBeats && { shots: suggestBeatDurations(state.shots, audio) }) };
    }),
    selectShot: (selectedShotId) => set({ selectedShotId }),
    async addAssets(files) {
      const openSlots = 40 - get().assets.length;
      if (files.length > openSlots) toast.error("每个项目最多保存 40 张参考图。");
      const results = await Promise.allSettled(files.slice(0, openSlots).map((file) => {
        if (file.size > 15 * 1024 * 1024) return Promise.reject(new Error("每张照片最多 15 MB。"));
        return studioApi.normalizeAsset(file);
      }));
      const assets: AssetItem[] = [];
      for (const result of results) {
        if (result.status === "fulfilled") assets.push(result.value);
        else toast.error(describeError(result.reason));
      }
      if (assets.length) {
        set((state) => ({ assets: [...state.assets, ...assets].slice(0, 40) }));
        toast.success(`已整理 ${assets.length} 张参考图`, { description: "9:16 首帧已准备好。" });
      }
    },
    removeAsset(id) {
      studioApi.forgetPendingAsset(id);
      set((state) => {
        const assets = state.assets.filter((asset) => asset.id !== id);
        const rebound = state.shots.map((shot, i) => shot.referenceAssetId === id
          ? { ...shot, referenceAssetId: assets.length ? assets[i % assets.length].id : null } : shot);
        return { assets, shots: compileLocalStoryboard(state, rebound, assets, state.transitions, { onlyChanged: true }) };
      });
    },
    toggleNormalized: (id) => set((state) => ({
      assets: state.assets.map((asset) => asset.id === id ? { ...asset, useNormalized: !asset.useNormalized } : asset),
    })),
    async planStoryboard(force = false) {
      const state = get();
      if (state.planning) return;
      const signature = planSignature(state);
      if (!force && state.shots.length === 4 && state.planSignature === signature) return;
      const briefing = briefOf(state);
      set({ planning: true });
      try {
        const next = await studioApi.plan(briefing, state.assets);
        const current = get();
        if (planSignature(current) !== signature) return;
        set({ ...next, selectedShotId: null, planSignature: signature, flowPackages: {}, flowMessages: {} });
        append(message("assistant", "reasoning", `已按 ${state.targetDurationSec} 秒拆出四镜。开场锁住商品动作，液态特写呈现卖点，第三镜交代门店氛围，末镜保留活动角标的位置。每镜英文提示词已经准备好。`));
      } catch (error) {
        toast.error(describeError(error));
      } finally {
        set({ planning: false });
      }
    },
    reorderShots(activeId, overId) {
      if (activeId === overId) return;
      set((state) => {
        const from = state.shots.findIndex((shot) => shot.id === activeId);
        const to = state.shots.findIndex((shot) => shot.id === overId);
        if (from < 0 || to < 0) return {};
        const ordered = arrayMove(state.shots, from, to).map((shot, i) => ({ ...shot, index: i + 1 }));
        const transitions = planTransitions(state.style, ordered);
        const shots = compileLocalStoryboard(state, ordered, state.assets, transitions, { onlyChanged: true });
        return { shots: suggestBeatDurations(shots, state.audio), transitions };
      });
      const moved = requireShot(activeId, get());
      if (moved) queueShotEdit(activeId, { index: moved.index });
    },
    updateShot(id, patch) {
      const initial = get();
      if (!requireShot(id, initial)) return;
      set((state) => {
        const cameraChanged = patch.cameraPreset !== undefined;
        const pairedEdit = patch.transitionPreset !== undefined || patch.referenceAssetId !== undefined;
        let shots = state.shots.map((shot) => {
          if (shot.id !== id) return shot;
          const next = { ...shot, ...patch, ...(cameraChanged && { cameraMovement: undefined }) };
          if (patch.compiledPrompt !== undefined || pairedEdit ||
              !(cameraChanged || patch.directorIntent !== undefined || patch.asmrCue !== undefined)) return next;
          return compileLocalShot(state, next, state.assets.find((asset) => asset.id === next.referenceAssetId));
        });
        const transitions = pairedEdit ? planTransitions(state.style, shots) : state.transitions;
        if (pairedEdit) shots = compileLocalStoryboard(state, shots, state.assets, transitions, { onlyChanged: true });
        if (patch.durationSec !== undefined) shots = suggestBeatDurations(shots, state.audio);
        return { shots, transitions };
      });
      queueShotEdit(id, patch);
    },
    async sendInstruction(text) {
      const instruction = text.trim();
      const state = get();
      if (!instruction || state.assistantBusy) return;
      append(message("user", "text", instruction));
      set({ assistantBusy: true });
      try {
        const shot = state.selectedShotId ? requireShot(state.selectedShotId, state) : undefined;
        if (shot) {
          await flushShotEdit(shot.id);
          const currentDraft = requireShot(shot.id, get()) ?? shot;
          const patch = await studioApi.patchShot({
            ...briefOf(state), shot: currentDraft, instruction,
            asset: state.assets.find((asset) => asset.id === currentDraft.referenceAssetId),
          });
          const current = requireShot(shot.id, get());
          if (!current) return;
          if (current.compiledPrompt !== currentDraft.compiledPrompt) {
            await stream("这镜的提示词刚刚改过。可以在选中该镜头后重新发送这条指令。");
            return;
          }
          mutateShot(shot.id, (item) => ({ ...item, ...patch }));
          append(message("assistant", "shot_action_card", `已为你更新镜头 ${String(current.index).padStart(2, "0")}`, {
            shotId: shot.id, previousShot: current, updatedShot: { ...current, ...patch },
          }));
          toast.success(`镜头 ${String(current.index).padStart(2, "0")} 的拍摄提示已更新`);
          return;
        }
        const style = STYLE_OPTIONS.find(({ label }) => instruction.includes(label));
        if (style) {
          get().setStyle(style.id);
          return;
        }
        if (/拆|脚本|重写|分镜/.test(instruction)) {
          await get().planStoryboard(true);
          get().setActiveMode("storyboard");
          return;
        }
        await stream("可以在分镜带点选一镜，我会把这条指令写进该镜的导演意图和拍摄提示。需要调整整条短片的光线和节奏，可以直接选下方的风格。");
        append(message("assistant", "style_selector", "选择一套视觉风格"));
      } catch (error) {
        await stream(describeError(error));
      } finally {
        set({ assistantBusy: false });
      }
    },
    undoShotEdit(messageId) {
      const item = get().messages.find((entry) => entry.id === messageId);
      if (!item?.shotId || !item.previousShot || !item.updatedShot || item.undone) return;
      const id = item.shotId;
      const previous = item.previousShot;
      const latest = item.updatedShot;
      const current = requireShot(id, get());
      if (!current || current.compiledPrompt !== latest.compiledPrompt) {
        toast.info("这镜在该指令后还有新的编辑。");
        return;
      }
      get().updateShot(id, shotDirection(previous));
      set((state) => ({ messages: state.messages.map((entry) => entry.id === messageId ? { ...entry, undone: true } : entry) }));
      toast.success("已撤销这条镜头指令");
    },
    async generateAll() {
      const state = get();
      if (!state.shots.length) return;
      if (state.provider === "google_flow_bridge" || state.provider === "veo_api") {
        state.openBridge(null);
        return;
      }
      const provider = state.provider;
      const ids = state.shots.filter((shot) => !pending(shot)).map((shot) => shot.id);
      for (let i = 0; i < ids.length; i += 2) {
        if (get().provider !== provider) break;
        await Promise.all(ids.slice(i, i + 2).map((id) => get().generateShot(id)));
      }
    },
    async generateShot(id, diagnosis) {
      const state = get();
      const original = requireShot(id, state);
      if (!original) return;
      const provider = state.provider;
      const manual = provider === "google_flow_bridge" || provider === "veo_api";
      if ((manual && !diagnosis) || (pending(original) && state.flowPackages[id]?.provider === "google_flow_bridge")) {
        state.openBridge(id);
        return;
      }
      if (pending(original)) return;
      mutateShot(id, (item) => ({ ...item, status: "queued", error: undefined, progress: 0 }));
      let filmed = original;
      try {
        await flushShotEdit(id);
        filmed = requireShot(id, get()) ?? original;
        const asset = state.assets.find((item) => item.id === original.referenceAssetId);
        if (diagnosis) {
          const direction = await studioApi.patchShot({
            ...briefOf(state), shot: filmed, diagnosis, asset,
          });
          filmed = { ...filmed, ...direction, diagnosis };
          mutateShot(id, (item) => ({ ...item, ...direction, diagnosis }));
        }
        if (manual) {
          mutateShot(id, (item) => ({ ...item, status: item.videoClipUrl ? "ready" : "pending", progress: item.videoClipUrl ? 100 : 0 }));
          await get().prepareFlow(id, true);
          get().openBridge(id);
          return;
        }
        mutateShot(id, (item) => ({ ...item, status: "generating", progress: 8 }));
        const clip = await studioApi.generateClip(provider, filmed, asset, (progress) => {
          mutateShot(id, (item) => pending(item) ? { ...item, progress: Math.max(progress, item.progress) } : item);
        }, get());
        mutateShot(id, (item) => clipVersion(item, clip, filmed));
        if (diagnosis) toast.success("本镜新版本已就绪", { description: DIAGNOSES[diagnosis].label });
      } catch (error) {
        if (error instanceof FlowBridgeRequired) {
          adoptPackage(error.flowPackage, error.message);
          get().openBridge(id);
          return;
        }
        const detail = describeError(error);
        mutateShot(id, (item) => ({ ...item, status: "error", progress: 0, error: detail }));
        toast.error(detail);
      }
    },
    openBridge: (bridgeShotId) => set({ bridgeOpen: true, bridgeShotId }),
    closeBridge: () => set({ bridgeOpen: false, bridgeShotId: null }),
    prepareFlow(id, nextVersion = false) {
      const existing = get().flowPackages[id];
      if (existing && !nextVersion) return Promise.resolve(existing);
      const inFlight = packageRequests.get(id);
      if (inFlight) return inFlight;
      const request = flushShotEdit(id)
        .then(() => studioApi.prepareFlow(id, get()))
        .then((flowPackage) => {
          adoptPackage(flowPackage);
          return flowPackage;
        }).finally(() => packageRequests.delete(id));
      packageRequests.set(id, request);
      return request;
    },
    acceptProjectEvent(event) {
      if (event.type === "snapshot") {
        if (event.projectId) {
          set((state) => ({
            flowPackages: Object.fromEntries(Object.entries(state.flowPackages)
              .filter(([, pkg]) => pkg.projectId === event.projectId)),
          }));
        }
        for (const remote of event.shots ?? []) {
          mutateShot(remote.id, (local) => {
            const fresh = newestServerRevision(remote) > newestServerRevision(local);
            const merged = mergeRemoteShot(local, remote, fresh);
            return pending(remote) || remote.status === "error"
              ? { ...merged, status: remote.status, progress: remote.progress, error: remote.error }
              : merged;
          });
        }
        for (const flowPackage of event.flowPackages ?? []) {
          adoptPackage(flowPackage, get().provider === "flow_playwright" && flowPackage.provider === "google_flow_bridge"
            ? "本镜已切换为 Flow 手动回传。" : null);
        }
        return;
      }
      if (event.type === "flow_bridge_ready" && event.flowPackage) {
        adoptPackage(event.flowPackage, event.reason);
        return;
      }
      const id = event.shotId;
      if (!id) return;
      if (event.type === "shot_ready" && event.shot) {
        const remote = event.shot;
        mutateShot(id, (local) => mergeRemoteShot(local, remote,
          (event.revision ?? newestServerRevision(remote)) > newestServerRevision(local)));
      } else if (event.type === "shot_ready" && event.clip) {
        get().applyClip(id, event.clip);
      } else if (event.type === "shot_progress" && typeof event.progress === "number") {
        const progress = event.progress;
        mutateShot(id, (shot) => pending(shot) ? { ...shot, status: "generating", progress: Math.max(progress, shot.progress) } : shot);
      } else if (event.type === "shot_failed" || event.type === "shot_ingest_error") {
        const detail = event.message ?? "Flow 片段入库失败，请检查文件后重试。";
        if (event.type === "shot_failed") mutateShot(id, (shot) => pending(shot) ? { ...shot, status: "error", progress: 0, error: detail } : shot);
        else set((state) => ({ flowMessages: { ...state.flowMessages, [id]: detail } }));
      }
    },
    applyClip: (id, clip) => mutateShot(id, (shot) => clipVersion(shot, clip, shot)),
    activateRevision(id, versionId) {
      const shot = requireShot(id, get());
      if (!shot || pending(shot)) return;
      const revision = shot.revisionHistory.find((item) => item.id === versionId);
      if (!revision || versionId === shot.versionId) return;
      mutateShot(id, (current) => applyRevision(current, revision, true));
      if (revision.serverRevision !== undefined) {
        void studioApi.activateRevision(id, revision.serverRevision).catch((error) => {
          const previous = shot.revisionHistory.find((entry) => entry.id === shot.versionId);
          if (previous) mutateShot(id, (current) => current.versionId === versionId ? applyRevision(current, previous, true) : current);
          toast.error(describeError(error));
        });
      }
    },
    setExportOpen: (exportOpen) => set({ exportOpen }),
  };
}, {
  name: storageKey,
  version: 3,
  migrate: (persisted, version) => {
    const previous = persisted as Partial<StudioState>;
    const style = previous.style ?? demoProject.style;
    const audio = version < 2 ? defaultAudio(style) : previous.audio ?? defaultAudio(style);
    const restored = previous.shots?.map((shot) => version < 2 ? restoreShot(shot, style) : shot) ?? demoProject.shots;
    const transitions = planTransitions(style, restored);
    const shots = suggestBeatDurations(compileLocalStoryboard(
      { ...demoProject, ...previous, style }, restored, previous.assets ?? demoProject.assets, transitions, { preserveDrafts: true },
    ), audio);
    return {
      ...previous, audio, shots, transitions,
      messages: version >= 2 ? previous.messages : previous.messages?.map((entry) => ({
        ...entry,
        previousShot: entry.previousShot && restoreShot(entry.previousShot, style),
        updatedShot: entry.updatedShot && restoreShot(entry.updatedShot, style),
      })),
    } as StudioState;
  },
  storage: studioPersistence,
  merge: (persisted, current) => {
    const state = { ...current, ...(persisted as Partial<StudioState> | undefined) };
    return state.provider === "veo_api" ? { ...state, provider: "google_flow_bridge" } : state;
  },
  partialize: (state) => ({
    ...briefOf(state), activeMode: state.activeMode, provider: state.provider,
    selectedShotId: state.selectedShotId, copilotOpen: state.copilotOpen, assets: state.assets,
    shots: state.shots.map((shot) => pending(shot) && !state.flowPackages[shot.id]
      ? { ...shot, status: shot.videoClipUrl ? "ready" : "pending", progress: shot.videoClipUrl ? 100 : 0 } : shot),
    audio: state.audio, transitions: state.transitions, messages: state.messages.filter((item) => !!item.content), planSignature: state.planSignature,
    flowPackages: Object.fromEntries(Object.entries(state.flowPackages).filter(([, pkg]) => pkg.projectId)),
  }),
}));

export async function restoreLegacyStudio() {
  try {
    if (await projectStorage.getItem(storageKey)) return;
    const original = useStudioStore.getState();
    const previous = await readLegacyProject();
    if (previous && useStudioStore.getState() === original) {
      useStudioStore.setState({
        ...previous, planSignature: planSignature(previous),
        provider: previous.provider === "veo_api" ? "google_flow_bridge" : previous.provider,
      });
    }
  } catch {
    // The workspace remains available when a previous server project cannot be reached.
  }
}

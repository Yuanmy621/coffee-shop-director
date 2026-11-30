import Ajv from "ajv/dist/2020";
import studioSchema from "../../../coffee-director-server/app/studio.schema.json";
import type {
  AssetItem, AudioCatalog, CameraPreset, ClipResult, DiagnosisId, Provider, ShotItem, StudioBrief, StudioJob,
  StudioFlowPackage, StudioProject, StudioProjectEvent,
} from "@/types/studio";
import { cinematicDirection, compileLocalShot, compileLocalStoryboard, nextLocalCameraAngle, planLocally, planTransitions, suggestBeatDurations } from "@/lib/studio";
import {
  backendOrigin, diagnosisTag, mapAsset, mapAudioCatalog, mapClip, mapFlowPackage, mapJob, mapShot, mapTransition, mediaUrl,
  runnerMode, serverAsset, serverAudio, serverBrief,
  type ServerAsset, type ServerAudioCatalog, type ServerJob, type ServerProject, type ServerShot, type ServerShootPackage,
  type ServerTransition,
} from "./studioProjectProtocol";

export const FLOW_URL = "https://labs.google/fx/tools/flow";
export { mediaUrl };
const api = (path: string) => `${backendOrigin}/api${path}`;

class OfflineError extends Error {
  constructor() {
    super("本地媒体服务暂时离线。");
  }
}

class HttpError extends Error {
  constructor(readonly status: number, message: string) { super(message); }
}

export class FlowBridgeRequired extends Error {
  constructor(readonly flowPackage: StudioFlowPackage, message = "请按拍摄任务包在 Flow 中完成镜头并回传。") { super(message); }
}

type ShotDirection = Pick<ShotItem,
  "directorIntent" | "compiledPrompt" | "compiledKeyframePrompt" | "cameraPreset" | "cameraMovement" | "cameraAngle" |
  "preActionPose" | "visualHookCue" | "transitionEntryCue" | "transitionExitCue">;
type ShotPatchRequest = StudioBrief & {
  shot: ShotItem;
  diagnosis?: DiagnosisId;
  instruction?: string;
  asset?: AssetItem;
  changes?: Partial<ShotItem>;
};

async function request<T>(path: string, body?: object, signal?: AbortSignal, method = body ? "POST" : "GET"): Promise<T> {
  const multipart = body instanceof FormData;
  let response: Response;
  const timeout = AbortSignal.timeout(45_000);
  const requestSignal = signal ? AbortSignal.any([signal, timeout]) : timeout;
  try {
    response = await fetch(api(path), {
      method,
      cache: "no-store",
      signal: requestSignal,
      ...(body && {
        body: multipart ? body : JSON.stringify(body),
        headers: multipart ? undefined : { "Content-Type": "application/json" },
      }),
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    if (timeout.aborted) throw new Error("媒体服务处理超时，请重试。");
    throw new OfflineError();
  }
  if (!response.headers.get("content-type")?.includes("json")) {
    if (response.status === 413) throw new Error("文件超出服务支持的大小。");
    throw new OfflineError();
  }

  const result = await response.json();
  if (!response.ok) {
    const detail = typeof result.detail === "string" ? result.detail
      : result.error?.message || result.message || result.detail?.[0]?.msg;
    throw new HttpError(response.status, detail || `媒体服务返回了错误（${response.status}）。`);
  }
  return result as T;
}

const schemas = new Ajv({ strict: false, formats: { "date-time": true } });
schemas.addSchema(studioSchema, "studio");

function checked<T>(name: string, data: T): T {
  const validate = schemas.getSchema(`studio#/$defs/${name}`);
  if (!validate?.(data)) throw new Error("媒体服务的数据格式与工作室不一致。");
  return data;
}

async function withOffline<T>(online: () => Promise<T>, local: () => T | Promise<T>): Promise<T> {
  try {
    return await online();
  } catch (error) {
    if (error instanceof OfflineError) return local();
    throw error;
  }
}

function postFile<T>(path: string, file: File) {
  const data = new FormData();
  data.set("file", file);
  return request<T>(path, data);
}

function readFile(file: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error("读取文件失败，请重新选择。"));
    reader.readAsDataURL(file);
  });
}

async function normalizeLocally(file: File): Promise<AssetItem> {
  const originalUrl = await readFile(file);
  const image = new Image();
  image.src = originalUrl;
  try {
    await image.decode();
  } catch {
    throw new Error("无法读取这张图片，请使用 JPG、PNG 或 WebP。");
  }
  const canvas = document.createElement("canvas");
  canvas.width = 1080;
  canvas.height = 1920;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("浏览器暂时无法处理图片。");
  const ratio = Math.max(canvas.width / image.naturalWidth, canvas.height / image.naturalHeight);
  const width = image.naturalWidth * ratio;
  const height = image.naturalHeight * ratio;
  context.fillStyle = "#e9ddc8";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(image, (canvas.width - width) / 2, (canvas.height - height) / 2, width, height);

  const data = context.getImageData(0, 0, canvas.width, canvas.height).data;
  const palette = new Map<string, { count: number; rgb: number[] }>();
  let luma = 0;
  let samples = 0;
  for (let i = 0; i < data.length; i += 4 * 257) {
    const rgb = [data[i], data[i + 1], data[i + 2]];
    luma += rgb[0] * .2126 + rgb[1] * .7152 + rgb[2] * .0722;
    samples += 1;
    const key = rgb.map((channel) => channel >> 5).join(",");
    const bucket = palette.get(key);
    if (bucket) {
      bucket.count++;
      rgb.forEach((value, index) => { bucket.rgb[index] += value; });
    } else {
      palette.set(key, { count: 1, rgb });
    }
  }
  const dominantColors = [...palette.values()]
    .sort((a, b) => b.count - a.count)
    .slice(0, 3)
    .map(({ rgb, count }) => `#${rgb.map((channel) => Math.round(channel / count).toString(16).padStart(2, "0")).join("")}`);
  const average = luma / samples;
  return {
    id: crypto.randomUUID(), name: file.name, originalUrl,
    normalizedFrameUrl: canvas.toDataURL("image/jpeg", .89), useNormalized: true,
    visionTags: {
      cupType: "商品参考图", dominantColors,
      lighting: average > 165 ? "明亮柔光" : average < 98 ? "低调光线" : "自然中间调",
    },
  };
}

function fileFromUrl(url: string, filename: string) {
  return fetch(url).then(async (response) => {
    if (!response.ok) throw new Error("素材读取失败，请重新导入。");
    const blob = await response.blob();
    return new File([blob], filename, { type: blob.type });
  });
}

function browserOnly(url?: string | null) {
  return !!url && /^(data|blob):/.test(url);
}

function delay(ms: number, signal?: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    if (signal?.aborted) {
      reject(signal.reason);
      return;
    }
    const cancel = () => {
      clearTimeout(timer);
      reject(signal?.reason);
    };
    const timer = window.setTimeout(() => {
      signal?.removeEventListener("abort", cancel);
      resolve();
    }, ms);
    signal?.addEventListener("abort", cancel, { once: true });
  });
}

function patchLocally(input: ShotPatchRequest): ShotDirection {
  const { shot, diagnosis, instruction } = input;
  const changed = { ...shot, ...input.changes };
  const compiled = compileLocalShot(input, {
    ...changed, diagnosis: diagnosis ?? changed.diagnosis,
    cameraAngle: diagnosis === "alternate_angle" ? nextLocalCameraAngle(input.style, shot, projectContext().shots) : changed.cameraAngle,
    cameraMovement: changed.cameraPreset !== shot.cameraPreset ? undefined : changed.cameraMovement,
  }, input.asset, instruction ? cinematicDirection(instruction) : undefined);
  return {
    cameraPreset: compiled.cameraPreset, cameraMovement: compiled.cameraMovement, cameraAngle: compiled.cameraAngle,
    directorIntent: instruction ? `${changed.directorIntent}\n本次精修：${instruction}` : changed.directorIntent,
    compiledPrompt: input.changes?.compiledPrompt ?? compiled.compiledPrompt,
    compiledKeyframePrompt: compiled.compiledKeyframePrompt, preActionPose: compiled.preActionPose,
    visualHookCue: compiled.visualHookCue, transitionEntryCue: compiled.transitionEntryCue, transitionExitCue: compiled.transitionExitCue,
  };
}

const projectKey = "coffee-director-server.project";
const deferredKey = "coffee-director-server.pending-shot-edits";
const projectIdFormat = /^proj_[a-f0-9]{32}$/;
const projectEvents = [
  "snapshot", "resync", "shot_progress", "shot_ready", "flow_bridge_ready", "shot_failed",
  "shot_ingest_error", "export_progress", "export_ready", "export_failed",
];
type ProjectListener = (event: StudioProjectEvent) => void;

interface ServerEvent {
  type: string;
  shot_id?: string;
  revision?: number;
  status?: ShotItem["status"];
  progress?: number;
  shot?: ServerShot;
  project?: ServerProject;
  package?: ServerShootPackage;
  job?: ServerJob;
  reason?: string | null;
  message?: string | null;
}

interface StartResult {
  runner_mode: "flow_bridge" | "flow_playwright" | "mock";
  shot: ServerShot;
  shoot_package: ServerShootPackage;
}

let boundProject: (() => StudioProject) | undefined;
let linkedId: string | undefined;
let openingProject: Promise<string> | undefined;
let source: EventSource | undefined;
let sourceId: string | undefined;
let syncQueue: Promise<unknown> = Promise.resolve();
const projectListeners = new Set<ProjectListener>();
const assetPromotions = new Map<string, { source: string; result: Promise<AssetItem> }>();
const clipPromotions = new Map<string, { source: string; result: Promise<ClipResult> }>();
const pendingAssets = new Map<string, AssetItem>();
type DeferredEdit = { shotId: string; kind: "patch" | "diagnose"; body: object; revisionProject?: string };
let deferred: DeferredEdit[] | undefined;

function projectContext(project?: StudioProject) {
  const state = project || boundProject?.();
  if (!state) throw new Error("工作室项目暂未初始化。");
  return state;
}

function savedProjectId() {
  try {
    const value = localStorage.getItem(projectKey);
    return value && projectIdFormat.test(value) ? value : undefined;
  } catch {
    return undefined;
  }
}

function deferredEdits() {
  if (deferred) return deferred;
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(deferredKey) || "[]");
    const allowed = studioSchema.$defs.ShotPatch.properties;
    deferred = Array.isArray(saved) ? (saved as DeferredEdit[]).flatMap((edit) => {
      if (edit.kind !== "patch") return [edit];
      const body = Object.fromEntries(Object.entries(edit.body).filter(([key]) => Object.hasOwn(allowed, key)));
      return Object.keys(body).length ? [{ ...edit, body }] : [];
    }) : [];
  } catch {
    deferred = [];
  }
  return deferred;
}

function saveEdits(edits: DeferredEdit[]) {
  deferred = edits;
  try {
    if (edits.length) localStorage.setItem(deferredKey, JSON.stringify(edits));
    else localStorage.removeItem(deferredKey);
  } catch {
    // Still replay pending edits from memory when browser storage is unavailable.
  }
}

function deferEdit(edit: DeferredEdit) {
  const previous = deferredEdits();
  const updates = Object.fromEntries(Object.entries(edit.body).filter(([, value]) => value !== undefined));
  const tail = previous.at(-1);
  if (edit.kind === "patch" && tail?.kind === "patch" && tail.shotId === edit.shotId
      && !("instruction" in updates) && !("instruction" in tail.body)
      && !edit.revisionProject && !tail.revisionProject) {
    saveEdits([...previous.slice(0, -1), { ...edit, body: { ...tail.body, ...updates } }]);
    return;
  }
  saveEdits([...previous, { ...edit, body: updates }]);
}

async function replayEdits(id: string, project: StudioProject, signal?: AbortSignal) {
  const existing = new Set(project.shots.map((shot) => shot.id));
  for (const edit of deferredEdits()) {
    if (existing.has(edit.shotId) && (!edit.revisionProject || edit.revisionProject === id)) {
      const path = shotPath(id, edit.shotId);
      await request(edit.kind === "diagnose" ? `${path}/diagnose` : path, edit.body, signal,
        edit.kind === "diagnose" ? "POST" : "PATCH");
    }
    saveEdits(deferredEdits().filter((pending) => pending !== edit));
  }
}

function rememberProjectId(id?: string) {
  linkedId = id;
  try {
    if (id) localStorage.setItem(projectKey, id);
    else localStorage.removeItem(projectKey);
  } catch {
    // Keep the project link in memory when browser storage is unavailable.
  }
  connectProjectEvents();
}

const projectPath = (id: string) => `/projects/${encodeURIComponent(id)}`;
const shotPath = (id: string, shot: string) => `${projectPath(id)}/shots/${encodeURIComponent(shot)}`;

async function readProject(id: string, signal?: AbortSignal) {
  return checked("Project", await request<ServerProject>(projectPath(id), undefined, signal));
}

function emitEvent(event: StudioProjectEvent) {
  for (const listener of projectListeners) listener(event);
}

function emitSnapshot(id: string, project: ServerProject) {
  emitEvent({
    type: "snapshot", projectId: id, shots: project.shots.map(mapShot),
    flowPackages: project.shots.flatMap((shot) => shot.pending_shoot ? [mapFlowPackage(shot.pending_shoot)] : []),
  });
}

function connectProjectEvents() {
  const id = linkedId || savedProjectId();
  if (source && id === sourceId && projectListeners.size) return;
  source?.close();
  source = undefined;
  sourceId = undefined;
  if (!id || !projectListeners.size || typeof EventSource === "undefined") return;
  const events = new EventSource(api(`${projectPath(id)}/stream`));
  source = events;
  sourceId = id;
  const receive = (incoming: MessageEvent<string>) => {
    let event: ServerEvent;
    try {
      event = JSON.parse(incoming.data) as ServerEvent;
    } catch {
      return;
    }
    if (source !== events) return;
    if (event.type === "snapshot" && event.project) {
      emitSnapshot(id, event.project);
      return;
    }
    if (event.type === "resync") {
      void readProject(id).then((project) => {
        if (source === events) emitSnapshot(id, project);
      }).catch(() => {});
      return;
    }
    const ready = event.type === "shot_ready" && event.shot?.video_url ? event.shot : null;
    emitEvent({
      type: event.type, projectId: id, shotId: event.shot_id, revision: event.revision,
      status: event.status, progress: event.progress, message: event.message ?? undefined,
      reason: event.reason || undefined, shot: event.shot ? mapShot(event.shot) : undefined,
      clip: ready ? mapClip(ready) : undefined, flowPackage: event.package ? mapFlowPackage(event.package) : undefined,
      job: event.job ? mapJob(event.job) : undefined,
    });
  };
  events.onmessage = receive;
  for (const type of projectEvents) events.addEventListener(type, receive as EventListener);
}

function listenProject(listener: ProjectListener) {
  projectListeners.add(listener);
  connectProjectEvents();
  return () => {
    projectListeners.delete(listener);
    connectProjectEvents();
  };
}

async function ensureProject(brief: StudioBrief) {
  if (linkedId) return linkedId;
  if (openingProject) return openingProject;
  const opening = (async () => {
    const existing = savedProjectId();
    if (existing) {
      try {
        await readProject(existing);
        rememberProjectId(existing);
        return existing;
      } catch (error) {
        if (!(error instanceof HttpError) || error.status !== 404) throw error;
        rememberProjectId();
      }
    }
    const project = checked("Project", await request<ServerProject>("/projects", serverBrief(brief)));
    rememberProjectId(project.project_id);
    return project.project_id;
  })();
  openingProject = opening;
  try {
    return await opening;
  } finally {
    if (openingProject === opening) openingProject = undefined;
  }
}

async function withProject<T>(brief: StudioBrief, action: (id: string) => Promise<T>) {
  const id = await ensureProject(brief);
  try {
    return await action(id);
  } catch (error) {
    if (!(error instanceof HttpError) || error.status !== 404) throw error;
    try {
      await readProject(id);
    } catch (problem) {
      if (!(problem instanceof HttpError) || problem.status !== 404) throw problem;
      if (linkedId === id) rememberProjectId();
      return action(await ensureProject(brief));
    }
    throw error;
  }
}

async function normalizeOnline(id: string, file: File) {
  const response = checked("AssetNormalizationResult", await postFile<{ assets: ServerAsset[] }>(
    `${projectPath(id)}/assets/normalize`, file,
  ));
  if (!response.assets[0]) throw new Error("媒体服务未返回已归一化的照片。");
  return mapAsset(response.assets[0]);
}

function promoteAsset(id: string, asset: AssetItem): Promise<AssetItem> {
  if (!browserOnly(asset.originalUrl)) return Promise.resolve(asset);
  const key = `${id}:${asset.id}`;
  const cached = assetPromotions.get(key);
  if (cached?.source === asset.originalUrl) return cached.result;
  const result = fileFromUrl(asset.originalUrl, asset.name || "asset.jpg")
    .then((file) => normalizeOnline(id, file))
    .then((promoted) => ({
      ...promoted, id: asset.id, useNormalized: asset.useNormalized,
      cupGeometry: asset.cupGeometry ?? promoted.cupGeometry, liquidVisual: asset.liquidVisual ?? promoted.liquidVisual,
      cupGeometryConfirmed: asset.cupGeometryConfirmed, liquidVisualConfirmed: asset.liquidVisualConfirmed,
    }));
  assetPromotions.set(key, { source: asset.originalUrl, result });
  void result.catch(() => {
    if (assetPromotions.get(key)?.result === result) assetPromotions.delete(key);
  });
  return result;
}

function seedShot(shot: ShotItem) {
  return {
    shot_id: shot.id, order: shot.index, role: shot.role, duration_sec: shot.durationSec,
    reference_asset_id: shot.referenceAssetId, asmr_cue: shot.asmrCue || undefined,
    sfx_id: shot.sfxId, transition_preset: shot.transitionPreset,
    director_intent: shot.directorIntent,
    video_url: browserOnly(shot.videoClipUrl) ? null : shot.videoClipUrl,
    actual_duration_sec: shot.actualDurationSec,
    source: shot.source === "google_flow_bridge" ? "flow_bridge" : shot.source,
  };
}

function queueOperation<T>(action: () => Promise<T>) {
  const queued = syncQueue.then(action);
  syncQueue = queued.catch(() => {});
  return queued;
}

function command<T>(project: StudioProject, action: (id: string) => Promise<T>, signal?: AbortSignal) {
  return queueOperation(() => withProject(project, async (id) => {
    signal?.throwIfAborted();
    const draft = new Map(project.assets.map((asset) => [asset.id, asset]));
    for (const [assetId, asset] of pendingAssets) {
      if (draft.has(assetId)) pendingAssets.delete(assetId);
      else if (draft.size < 40) draft.set(assetId, asset);
    }
    const assets = await Promise.all([...draft.values()].map((asset) => promoteAsset(id, asset)));
    await request(`${projectPath(id)}/studio/sync`, {
      ...serverBrief(project), assets: assets.map(serverAsset), shots: project.shots.map(seedShot),
      audio: serverAudio(project.audio),
    }, signal);
    await replayEdits(id, project, signal);
    return action(id);
  }));
}

function direction(shot: ServerShot): ShotDirection {
  const {
    directorIntent, compiledPrompt, compiledKeyframePrompt, cameraPreset, cameraMovement, cameraAngle,
    preActionPose, visualHookCue, transitionEntryCue, transitionExitCue,
  } = mapShot(shot);
  return {
    directorIntent, compiledPrompt, compiledKeyframePrompt, cameraPreset, cameraMovement, cameraAngle,
    preActionPose, visualHookCue, transitionEntryCue, transitionExitCue,
  };
}

function serverChanges(input: ShotPatchRequest) {
  const update = input.changes || (input.instruction ? {} : {
    cameraPreset: input.shot.cameraPreset, directorIntent: input.shot.directorIntent,
  });
  return {
    asmr_cue: update.asmrCue, sfx_id: update.sfxId, transition_preset: update.transitionPreset,
    camera_preset: update.cameraPreset,
    camera_angle: update.cameraAngle, camera_movement: update.cameraMovement,
    order: update.index, duration_sec: update.durationSec, reference_asset_id: update.referenceAssetId,
    director_intent: update.directorIntent, instruction: input.instruction, compiled_veo_prompt: update.compiledPrompt,
  };
}

async function uploadOnline(id: string, shotId: string, file: File) {
  return mapClip(checked("Shot", await postFile<ServerShot>(`${shotPath(id, shotId)}/upload-clip`, file)));
}

function promoteClip(id: string, shot: ShotItem) {
  const local = shot.videoClipUrl;
  if (!local || !browserOnly(local)) return Promise.resolve();
  const key = `${id}:${shot.id}`;
  const cached = clipPromotions.get(key);
  if (cached?.source === local) return cached.result;
  const result = fileFromUrl(local, `${shot.id}.mp4`).then((file) => uploadOnline(id, shot.id, file));
  clipPromotions.set(key, { source: local, result });
  void result.catch(() => {
    if (clipPromotions.get(key)?.result === result) clipPromotions.delete(key);
  });
  return result;
}

async function importClip(shotId: string, file: File, project?: StudioProject) {
  if (!file.name.toLowerCase().endsWith(".mp4")) throw new Error("请选择 Google Flow 导出的 MP4 片段。");
  if (file.size > 200 * 1024 * 1024) throw new Error("每段 MP4 最多 200 MB。");
  return withOffline(() => command(projectContext(project), (id) => uploadOnline(id, shotId, file)), async (): Promise<ClipResult> => {
    const objectUrl = URL.createObjectURL(file);
    const timeout = new AbortController();
    try {
      const video = document.createElement("video");
      video.preload = "metadata";
      const metadata = new Promise<void>((resolve, reject) => {
        video.onloadedmetadata = () => resolve();
        video.onerror = () => reject(new Error("这个 MP4 无法播放，请检查文件后重试。"));
      });
      video.src = objectUrl;
      await Promise.race([metadata, delay(10_000, timeout.signal).then(() => { throw new Error("读取视频时长超时。"); })]);
      if (!Number.isFinite(video.duration) || video.duration <= 0) throw new Error("无法读取视频时长。");
      if (Math.abs(video.videoWidth / video.videoHeight - 9 / 16) > .02) throw new Error("请选择 9:16 竖屏 MP4。");
      return { videoClipUrl: await readFile(file), durationSec: video.duration, provider: "google_flow_bridge" };
    } finally {
      timeout.abort();
      URL.revokeObjectURL(objectUrl);
    }
  });
}

async function watchProjectResult<T>(
  id: string,
  inspect: (event: StudioProjectEvent) => T | undefined,
  poll: (signal: AbortSignal) => Promise<T | undefined>,
  signal?: AbortSignal,
) {
  const control = new AbortController();
  const pollingSignal = signal ? AbortSignal.any([control.signal, signal]) : control.signal;
  let unlisten = () => {};
  const stream = new Promise<T>((resolve, reject) => {
    unlisten = listenProject((event) => {
      if (event.projectId !== id) return;
      try {
        const result = inspect(event);
        if (result !== undefined) resolve(result);
      } catch (error) {
        reject(error);
      }
    });
  });
  const polling = (async () => {
    for (;;) {
      const result = await poll(pollingSignal);
      if (result !== undefined) return result;
      await delay(950, pollingSignal);
    }
  })();
  try {
    return await Promise.race([stream, polling]);
  } finally {
    unlisten();
    control.abort();
  }
}

function startClip(id: string, shotId: string, provider: Provider) {
  return request<StartResult>(`${shotPath(id, shotId)}/generate`, { runner_mode: runnerMode(provider) })
    .then((result) => checked("GenerateResult", result));
}

async function generateOffline(provider: Provider, shot: ShotItem, onProgress: (progress: number) => void): Promise<ClipResult> {
  if (provider !== "mock") throw new Error("Flow 自动拍摄需要启动本地服务。");
  for (const value of [24, 52, 79, 96]) {
    await delay(260);
    onProgress(value);
  }
  const cameraOrder: Record<CameraPreset, number> = { slow_push: 1, locked_macro: 2, handheld_follow: 3, overhead_orbit: 4 };
  const clipIndex = shot.diagnosis ? cameraOrder[shot.cameraPreset] % 4 + 1 : cameraOrder[shot.cameraPreset];
  return { videoClipUrl: `/demo/clips/shot_${clipIndex}.mp4`, durationSec: 8, provider: "mock" };
}

function localFlowPackage(project: StudioProject, shotId: string): StudioFlowPackage {
  const shot = compileLocalStoryboard(project, project.shots, project.assets, undefined, { preserveDrafts: true })
    .find((item) => item.id === shotId);
  if (!shot) throw new Error("工作室中找不到这段分镜。");
  const image = project.assets.find((asset) => asset.id === shot.referenceAssetId);
  return {
    projectId: "", shotId, revision: shot.revisionHistory.length + 1,
    firstFrameUrl: shot.firstFrameUrl || image?.normalizedFrameUrl || null, lastFrameUrl: shot.lastFrameUrl || null,
    compiledPrompt: shot.compiledPrompt, recommendedClipSec: shot.durationSec <= 4 ? 4 : 6,
    targetFilename: `shot_${shot.index}_v${shot.revisionHistory.length + 1}.mp4`,
    generationMode: shot.lastFrameUrl ? "first_last_frame" : "image_to_video",
    provider: "google_flow_bridge", model: "Veo 3.1", watching: false,
  };
}

export const studioApi = {
  bindProject(getProject: () => StudioProject) { boundProject = getProject; },
  listenProject,
  forgetPendingAsset(assetId: string) { pendingAssets.delete(assetId); },
  normalizeAsset: (file: File) => withOffline(
    () => queueOperation(() => withProject(projectContext(), async (id) => {
      const asset = await normalizeOnline(id, file);
      pendingAssets.set(asset.id, asset);
      return asset;
    })),
    () => normalizeLocally(file),
  ),
  plan: (brief: StudioBrief, assets: AssetItem[]) => withOffline(
    () => command({ ...projectContext(), ...brief, assets }, async (id) => {
      const result = checked("StoryboardResult", await request<{ shots: ServerShot[]; transitions: ServerTransition[] }>(
        `${projectPath(id)}/storyboard/plan`, {},
      ));
      return { shots: result.shots.map(mapShot), transitions: result.transitions.map(mapTransition) };
    }),
    () => {
      const shots = suggestBeatDurations(planLocally(brief, assets), projectContext().audio);
      return { shots, transitions: planTransitions(brief.style, shots) };
    },
  ),
  patchShot: (input: ShotPatchRequest) => withOffline(
    () => command(projectContext(), async (id) => {
      const path = shotPath(id, input.shot.id);
      const result = input.diagnosis
        ? await request<ServerShot>(`${path}/diagnose`, { tag: diagnosisTag(input.diagnosis) })
        : await request<ServerShot>(path, serverChanges(input), undefined, "PATCH");
      return direction(checked("Shot", result));
    }),
    () => {
      deferEdit({
        shotId: input.shot.id, kind: input.diagnosis ? "diagnose" : "patch",
        body: input.diagnosis ? { tag: diagnosisTag(input.diagnosis) } : serverChanges(input),
      });
      return patchLocally(input);
    },
  ),
  async activateRevision(shotId: string, revision: number, project?: StudioProject): Promise<ShotItem | null> {
    return withOffline(
      () => command(projectContext(project), async (id) => mapShot(checked("Shot", await request<ServerShot>(
        shotPath(id, shotId), { active_revision: revision }, undefined, "PATCH",
      )))),
      () => {
        const owner = linkedId || savedProjectId();
        if (owner) deferEdit({ shotId, kind: "patch", body: { active_revision: revision }, revisionProject: owner });
        return null;
      },
    );
  },
  async audioCatalog(): Promise<AudioCatalog> {
    return mapAudioCatalog(checked("AudioCatalogResult", await request<ServerAudioCatalog>("/audio/catalog")));
  },
  prepareFlow(shotId: string, project?: StudioProject): Promise<StudioFlowPackage> {
    const draft = projectContext(project);
    return withOffline(
      () => command(draft, async (id) => mapFlowPackage((await startClip(id, shotId, "google_flow_bridge")).shoot_package)),
      () => localFlowPackage(draft, shotId),
    );
  },
  async generateClip(
    provider: Exclude<Provider, "google_flow_bridge">, shot: ShotItem, _asset: AssetItem | undefined,
    onProgress: (progress: number) => void, project?: StudioProject,
  ): Promise<ClipResult> {
    let started;
    try {
      started = await command(projectContext(project), async (id) => ({ id, result: await startClip(id, shot.id, provider) }));
    } catch (error) {
      if (error instanceof OfflineError) return generateOffline(provider, shot, onProgress);
      throw error;
    }
    const { id, result } = started;
    const packageInfo = mapFlowPackage(result.shoot_package);
    if (result.runner_mode === "flow_bridge") throw new FlowBridgeRequired(packageInfo);
    const revision = packageInfo.revision;
    return watchProjectResult(
      id,
      (event) => {
        if (event.shotId !== shot.id) return;
        if (event.type === "shot_progress" && event.progress !== undefined) onProgress(event.progress);
        if (event.type === "shot_ready" && event.clip && (event.revision ?? 0) >= revision) return event.clip;
        if (event.type === "shot_failed") throw new Error(event.message || "本镜生成失败，请重试。");
        if (event.type === "flow_bridge_ready" && event.flowPackage?.revision === revision) {
          throw new FlowBridgeRequired(event.flowPackage, event.reason || undefined);
        }
      },
      async (signal) => {
        const current = (await readProject(id, signal)).shots.find((item) => item.shot_id === shot.id);
        if (!current) throw new Error("找不到生成中的镜头。");
        if (current.status === "ready" && (current.active_revision ?? 0) >= revision) return mapClip(current);
        if (current.status === "error") throw new Error(current.error || "本镜生成失败，请重试。");
        if (current.pending_shoot?.provider === "flow_bridge" && current.pending_shoot.revision === revision) {
          throw new FlowBridgeRequired(mapFlowPackage(current.pending_shoot));
        }
        onProgress(current.progress);
      },
    );
  },
  uploadClip: importClip,
  async renderProject(project: StudioProject, onProgress: (job: StudioJob) => void, signal?: AbortSignal) {
    function follow(job: StudioJob) {
      onProgress(job);
      if (job.status === "failed") throw new Error(job.message || "成片合成失败，请重试。");
      return job.status === "ready" ? job : undefined;
    }
    try {
      const { id, first } = await command(project, async (id) => {
        for (const shot of project.shots) await promoteClip(id, shot);
        const first = mapJob(checked("ExportJob", await request<ServerJob>(
          `${projectPath(id)}/export/render?wait=false`, {}, signal,
        )));
        return { id, first };
      }, signal);
      return follow(first) ?? await watchProjectResult(
        id,
        (event) => event.job?.jobId === first.jobId ? follow(event.job) : undefined,
        async (pollSignal) => follow(mapJob(checked("ExportJob", await request<ServerJob>(
          `${projectPath(id)}/export/${encodeURIComponent(first.jobId)}`, undefined, pollSignal,
        )))),
        signal,
      );
    } catch (error) {
      if (error instanceof OfflineError) throw new Error("可继续离线预览和编辑。启动本地 FastAPI 服务后可合成 MP4。");
      throw error;
    }
  },
};

export async function makeDownload(url: string, filename: string) {
  if (!url) throw new Error("文件还没有准备好。");
  const response = await fetch(url);
  if (!response.ok) throw new Error("文件暂时无法下载，请重试。");
  const objectUrl = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 15_000);
}

import {
  DndContext,
  KeyboardSensor,
  PointerSensor,
  closestCenter,
  useSensor,
  useSensors,
} from "@dnd-kit/core";
import {
  SortableContext,
  horizontalListSortingStrategy,
  sortableKeyboardCoordinates,
  useSortable,
} from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import {
  ArrowUpRight,
  Film,
  GripVertical,
  LoaderCircle,
  Play,
  WandSparkles,
} from "lucide-react";
import { motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { SPRING_STAGE, SPRING_UI } from "@/lib/motion";
import { assetFrame, CAMERA_OPTIONS, SHOT_ROLES } from "@/lib/studio";
import { useStudioStore } from "@/stores/useStudioStore";
import type { AssetItem, ShotItem } from "@/types/studio";
import { ShotMorphModal } from "./ShotMorphModal";
import "./creative-stages.css";

const stripVariants = {
  hidden: {},
  shown: { transition: { staggerChildren: 0.06 } },
};
const tileVariants = {
  hidden: { opacity: 0, y: 9 },
  shown: { opacity: 1, y: 0, transition: SPRING_STAGE },
};

function shotStatus(shot: ShotItem) {
  switch (shot.status) {
    case "ready":
      return shot.source === "mock" ? "静帧演示" : "已就绪";
    case "error":
      return "重试拍摄";
    case "generating":
      return `生成中 ${Math.round(shot.progress)}%`;
    case "queued":
      return "排队中";
    default:
      return "待开拍";
  }
}

function StoryboardFrame({
  shot,
  asset,
  sharedFrame,
  selected,
  onSelect,
  onRefine,
}: {
  shot: ShotItem;
  asset?: AssetItem;
  sharedFrame: boolean;
  selected: boolean;
  onSelect: () => void;
  onRefine: (trigger: HTMLElement) => void;
}) {
  const {
    setNodeRef,
    setActivatorNodeRef,
    isDragging,
    attributes,
    listeners,
    transform,
    transition,
  } = useSortable({ id: shot.id });
  const video = useRef<HTMLVideoElement>(null);
  const hovering = useRef(false);
  const [previewing, setPreviewing] = useState(false);
  const frame = shot.firstFrameUrl || assetFrame(asset);
  const number = String(shot.index).padStart(2, "0");
  const cameraLabel = CAMERA_OPTIONS.find(
    ({ id }) => id === shot.cameraPreset,
  )?.label;
  const move = CSS.Transform.toString(transform);

  function startPreview() {
    hovering.current = true;
    const element = video.current;
    if (element) void element.play().catch(() => setPreviewing(false));
  }

  function stopPreview() {
    hovering.current = false;
    video.current?.pause();
    setPreviewing(false);
  }

  return (
    <div
      className="storyboard-item"
      ref={setNodeRef}
      style={{
        transform: move || undefined,
        transition,
        zIndex: isDragging ? 4 : undefined,
      }}
      data-shot-id={shot.id}
    >
      <motion.article
        className="storyboard-frame"
        data-selected={selected || undefined}
        variants={tileVariants}
        layoutId={`shot-card-${shot.id}`}
        onPointerEnter={(event) => {
          if (event.pointerType === "mouse") startPreview();
        }}
        onPointerLeave={stopPreview}
        transition={SPRING_STAGE}
      >
        <motion.div
          className="storyboard-picture"
          layoutId={
            sharedFrame && asset ? `asset-frame-${asset.id}` : undefined
          }
          transition={SPRING_STAGE}
        >
          {frame ? (
            <img src={frame} alt="" draggable={false} />
          ) : (
            <div className="storyboard-missing-frame">
              <Film size={34} strokeWidth={1.5} />
              暂无参考图
            </div>
          )}
        </motion.div>
        {shot.status === "ready" && shot.videoClipUrl && (
          <video
            ref={video}
            src={shot.videoClipUrl}
            preload="metadata"
            muted
            playsInline
            loop
            data-previewing={previewing || undefined}
            onPlaying={() => setPreviewing(hovering.current)}
            onError={() => setPreviewing(false)}
            aria-hidden="true"
          />
        )}
        <button
          type="button"
          className="storyboard-frame-hit"
          aria-label={`选中镜头 ${number} · ${shot.title}`}
          aria-pressed={selected}
          onClick={onSelect}
          onDoubleClick={(event) => onRefine(event.currentTarget)}
        />
        <div className="storyboard-frame-heading">
          <div>
            <span className="storyboard-frame-role">
              <b>{number}</b>
              <i />
              {SHOT_ROLES[shot.role]} <small>{shot.durationSec}s</small>
            </span>
            <span
              className="storyboard-frame-status"
              data-status={shot.status}
              title={shot.error}
            >
              <i />
              {shotStatus(shot)}
            </span>
          </div>
          <button
            type="button"
            ref={setActivatorNodeRef}
            className="storyboard-grip"
            {...attributes}
            {...listeners}
            aria-label={`拖动调整镜头 ${number} 顺序`}
            title="拖动排序，键盘按空格开始移动"
          >
            <GripVertical size={17} strokeWidth={1.5} aria-hidden="true" />
          </button>
        </div>
        <div className="storyboard-frame-foot">
          <div>
            <span className="storyboard-frame-cues" title={[cameraLabel, shot.asmrCue].filter(Boolean).join(" · ")}>
              <b>{cameraLabel}</b>
              {shot.asmrCue && <span> · {shot.asmrCue}</span>}
            </span>
            <button
              type="button"
              aria-label={`精修镜头 ${number}`}
              onClick={(event) => onRefine(event.currentTarget)}
            >
              精修 <ArrowUpRight size={13} strokeWidth={1.5} />
            </button>
          </div>
        </div>
      </motion.article>
    </div>
  );
}

export function StoryboardStage() {
  const shots = useStudioStore((state) => state.shots);
  const assets = useStudioStore((state) => state.assets);
  const selectedShotId = useStudioStore((state) => state.selectedShotId);
  const selectShot = useStudioStore((state) => state.selectShot);
  const reorderShots = useStudioStore((state) => state.reorderShots);
  const generateAll = useStudioStore((state) => state.generateAll);
  const provider = useStudioStore((state) => state.provider);
  const flowPackages = useStudioStore((state) => state.flowPackages);
  const openBridge = useStudioStore((state) => state.openBridge);
  const setActiveMode = useStudioStore((state) => state.setActiveMode);
  const [refining, setRefining] = useState<string | null>(null);
  const [portal, setPortal] = useState<HTMLElement | null>(null);
  const [starting, setStarting] = useState(false);
  const previousFocus = useRef<HTMLElement | null>(null);
  const strip = useRef<HTMLDivElement>(null);
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, {
      coordinateGetter: sortableKeyboardCoordinates,
    }),
  );
  const refinedShot = shots.find(({ id }) => id === refining);
  const totalSeconds = shots.reduce((sum, shot) => sum + shot.durationSec, 0);
  const waiting = shots.some(({ id, status }) => status === "generating" && flowPackages[id]?.provider === "google_flow_bridge");
  const working =
    provider !== "google_flow_bridge" &&
    shots.some(({ id, status }) => (status === "queued" || status === "generating") && flowPackages[id]?.provider !== "google_flow_bridge");
  let shootLabel = "制作静帧运镜演示";
  if (working || starting) shootLabel = provider === "mock" ? "准备静帧演示中" : "镜头拍摄中";
  else if (waiting || provider === "google_flow_bridge" || provider === "veo_api") shootLabel = "打开 Flow 回传队列";
  else if (provider === "flow_playwright") shootLabel = "使用 Flow 积分拍摄全部镜头";

  const firstAssetUse = new Map<string, string>();
  for (const shot of shots) {
    if (shot.referenceAssetId && !firstAssetUse.has(shot.referenceAssetId))
      firstAssetUse.set(shot.referenceAssetId, shot.id);
  }

  useEffect(() => {
    const viewport = strip.current;
    if (!viewport || !selectedShotId) return;
    const selected = Array.from(
      viewport.querySelectorAll<HTMLElement>("[data-shot-id]"),
    ).find((node) => node.dataset.shotId === selectedShotId);
    if (!selected) return;
    const { left, right } = selected.getBoundingClientRect();
    const bounds = viewport.getBoundingClientRect();
    if (left < bounds.left + 8)
      viewport.scrollBy({ left: left - bounds.left - 16, behavior: "smooth" });
    if (right > bounds.right - 8)
      viewport.scrollBy({
        left: right - bounds.right + 16,
        behavior: "smooth",
      });
  }, [selectedShotId]);

  async function generate() {
    if (waiting && !working) {
      openBridge(null);
      return;
    }
    setStarting(true);
    try {
      await generateAll();
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "暂时无法开拍，请重试。",
      );
    } finally {
      setStarting(false);
    }
  }

  return (
    <section
      className="storyboard-stage"
      aria-labelledby="storyboard-stage-title"
      ref={setPortal}
    >
      <header className="storyboard-heading">
        <div>
          <h1 id="storyboard-stage-title">分镜带</h1>
          <span>
            {shots.length} 镜 · 共 {totalSeconds.toFixed(1)}s
          </span>
        </div>
        <motion.button
          type="button"
          className="creative-primary"
          disabled={!shots.length || starting || working}
          onClick={() => void generate()}
          whileTap={{ scale: 0.96 }}
          transition={SPRING_UI}
        >
          {working || starting ? (
            <LoaderCircle
              size={15}
              strokeWidth={1.5}
              className="creative-spin"
            />
          ) : (
            <Play size={15} strokeWidth={1.5} />
          )}
          {shootLabel}
        </motion.button>
      </header>

      {shots.length ? (
        <motion.div
          className="storyboard-viewport"
          layoutScroll
          ref={strip}
          tabIndex={0}
          aria-label="分镜胶片，可横向浏览"
        >
          <DndContext
            sensors={sensors}
            collisionDetection={closestCenter}
            accessibility={{
              screenReaderInstructions: {
                draggable:
                  "按空格拿起镜头。使用方向键调整顺序，再按空格放下，按 Escape 取消。",
              },
            }}
            onDragEnd={({ active, over }) => {
              if (over && active.id !== over.id)
                reorderShots(String(active.id), String(over.id));
            }}
          >
            <SortableContext
              items={shots.map(({ id }) => id)}
              strategy={horizontalListSortingStrategy}
            >
              <motion.div
                className="storyboard-strip"
                initial="hidden"
                animate="shown"
                variants={stripVariants}
              >
                {shots.map((shot) => (
                  <StoryboardFrame
                    key={shot.id}
                    shot={shot}
                    asset={assets.find(
                      ({ id }) => id === shot.referenceAssetId,
                    )}
                    sharedFrame={Boolean(
                      shot.referenceAssetId &&
                      firstAssetUse.get(shot.referenceAssetId) === shot.id,
                    )}
                    selected={selectedShotId === shot.id}
                    onSelect={() => selectShot(shot.id)}
                    onRefine={(trigger) => {
                      previousFocus.current = trigger;
                      selectShot(shot.id);
                      setRefining(shot.id);
                    }}
                  />
                ))}
              </motion.div>
            </SortableContext>
          </DndContext>
        </motion.div>
      ) : (
        <div className="storyboard-empty">
          <WandSparkles size={28} strokeWidth={1.5} />
          <p>添加参考照片，让导演拆解短片脚本。</p>
          <button
            type="button"
            className="creative-primary"
            onClick={() => setActiveMode("atelier")}
          >
            回到筹备台
          </button>
        </div>
      )}

      <ShotMorphModal
        shot={refinedShot}
        container={portal}
        onClose={() => setRefining(null)}
        restoreFocus={() =>
          previousFocus.current?.focus({ preventScroll: true })
        }
      />
    </section>
  );
}

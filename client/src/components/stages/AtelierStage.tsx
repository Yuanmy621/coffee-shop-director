import {
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  ImagePlus,
  Layers2,
  LoaderCircle,
  Plus,
  SlidersHorizontal,
  Trash2,
} from "lucide-react";
import { motion } from "motion/react";
import {
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type DragEvent,
} from "react";
import { toast } from "sonner";
import { SPRING_STAGE, SPRING_UI } from "@/lib/motion";
import { assetFrame } from "@/lib/studio";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { useStudioStore } from "@/stores/useStudioStore";
import type { AssetItem } from "@/types/studio";
import "./creative-stages.css";

const cameraAngles = {
  eye_level: "平视",
  angle_45: "45° 斜拍",
  top_down: "90° 俯拍",
  closeup: "近距离特写",
} as const;
const drinkStates = {
  finished_hero: "成品单杯",
  in_making: "制作中",
  multi_cup: "多杯",
  store_scene: "门店场景",
} as const;

function AssetProfileEditor({ asset, position }: { asset: AssetItem; position: number }) {
  const [open, setOpen] = useState(false);
  const updateProfile = useStudioStore((state) => state.updateAssetProfile);
  const [saving, setSaving] = useState(false);
  const profile = asset.assetProfile;
  const cupGeometry = asset.cupGeometry ?? "";
  const liquidVisual = asset.liquidVisual ?? "";
  const title = useId();
  const options = {
    heuristic: "自动估计",
    gemini: "视觉识别",
    manual: "手动确认",
  };

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button type="button" aria-label={`编辑照片 ${position} 的视角档案`} title="编辑视角档案">
          <SlidersHorizontal size={13} strokeWidth={1.6} aria-hidden="true" />
        </button>
      </PopoverTrigger>
      <PopoverContent className="asset-profile-popover" align="end" aria-labelledby={title}>
        <form className="studio-popover__form" onSubmit={async (event) => {
          event.preventDefault();
          if (saving) return;
          const fields = new FormData(event.currentTarget);
          const nextGeometry = String(fields.get("geometry") ?? "").trim();
          const nextLiquid = String(fields.get("liquid") ?? "").trim();
          setSaving(true);
          try {
            await updateProfile(asset.id, {
              cameraAngle: fields.get("angle") as keyof typeof cameraAngles,
              drinkState: fields.get("drink") as keyof typeof drinkStates,
              hasVisibleLogo: fields.has("logo"),
              ...(nextGeometry && nextGeometry !== cupGeometry && { cupGeometry: nextGeometry }),
              ...(nextLiquid && nextLiquid !== liquidVisual && { liquidVisual: nextLiquid }),
            });
            setOpen(false);
          } catch (error) {
            toast.error(error instanceof Error ? error.message : "暂时无法保存视角档案。");
          } finally {
            setSaving(false);
          }
        }}>
          <div className="asset-profile-title">
            <strong id={title}>照片视角档案</strong>
            {profile?.classificationSource && <small>{options[profile.classificationSource]}</small>}
          </div>
          <label>
            拍摄角度
            <select name="angle" aria-label="拍摄角度" defaultValue={profile?.cameraAngle ?? "eye_level"}>
              {Object.entries(cameraAngles).map(([id, label]) =>
                <option key={id} value={id}>{label}</option>
              )}
            </select>
          </label>
          <label>
            饮品状态
            <select name="drink" aria-label="饮品状态" defaultValue={profile?.drinkState ?? "finished_hero"}>
              {Object.entries(drinkStates).map(([id, label]) =>
                <option key={id} value={id}>{label}</option>
              )}
            </select>
          </label>
          <label className="asset-profile-check">
            <input name="logo" type="checkbox" defaultChecked={profile?.hasVisibleLogo ?? false} />
            杯身有可见标识
          </label>
          <details className="asset-profile-directions">
            <summary>杯型与液态描述</summary>
            <label>
              杯型描述
              <textarea name="geometry" lang="en" rows={2} maxLength={1600} defaultValue={cupGeometry} />
            </label>
            <label>
              液态描述
              <textarea name="liquid" lang="en" rows={2} maxLength={1600} defaultValue={liquidVisual} />
            </label>
          </details>
          <button type="submit" className="creative-primary" disabled={saving}>
            {saving && <LoaderCircle className="creative-spin" size={13} aria-hidden="true" />}
            保存档案
          </button>
        </form>
      </PopoverContent>
    </Popover>
  );
}

function PhotoWarnings({ warnings, position }: { warnings: string[]; position: number }) {
  const tooltip = useId();
  return (
    <div className="contact-warning">
      <button
        type="button"
        aria-label={`照片 ${position} 有 ${warnings.length} 项画质提醒`}
        aria-describedby={tooltip}
      >
        <i aria-hidden="true" />
      </button>
      <ul className="contact-warning__hint" id={tooltip} role="tooltip">
        {warnings.map((warning) => <li key={warning}>{warning}</li>)}
      </ul>
    </div>
  );
}

function ContactPrint({
  asset,
  position,
}: {
  asset: AssetItem;
  position: number;
}) {
  const toggleNormalized = useStudioStore((state) => state.toggleNormalized);
  const removeAsset = useStudioStore((state) => state.removeAsset);
  const [showCutout, setShowCutout] = useState(false);
  const tags = asset.visionTags;
  const palette = asset.assetProfile?.dominantPalette ?? (asset.maskUrl ? tags.dominantColors : []);
  const warnings = asset.qualityWarnings ?? [];
  const { cutoutUrl } = asset;
  const cutout = showCutout && Boolean(cutoutUrl);
  const normalized = !cutoutUrl && asset.useNormalized;
  const view = cutout ? "cutout" : normalized ? "frame" : "original";
  const viewLabel = cutout ? "透明抠图" : normalized ? "9:16 首帧" : "原图";
  const nextLabel = cutout || normalized ? "原图" : cutoutUrl ? "透明抠图" : "9:16 首帧";
  const image = cutout ? cutoutUrl : normalized ? assetFrame(asset) : asset.originalUrl;

  return (
    <motion.div
      className="contact-tile"
      data-warnings={warnings.length > 0 || undefined}
      whileHover={{ y: -2 }}
      transition={SPRING_UI}
    >
      <motion.div
        className="contact-picture"
        data-view={view}
        layoutId={`asset-frame-${asset.id}`}
        transition={SPRING_STAGE}
      >
        <img
          src={image || undefined}
          alt={`${asset.name || `商品照片 ${position}`} · ${viewLabel}`}
          draggable={false}
        />
      </motion.div>
      <div className="contact-picture-tools" data-processed={cutoutUrl ? true : undefined}>
        <button
          type="button"
          aria-label={`照片 ${position} 显示 ${nextLabel}`}
          title={`切换到 ${nextLabel}`}
          onClick={() => cutoutUrl ? setShowCutout(!cutout) : toggleNormalized(asset.id)}
        >
          <Layers2 size={13} strokeWidth={1.6} aria-hidden="true" />
          {viewLabel}
        </button>
        <AssetProfileEditor asset={asset} position={position} />
        <button
          type="button"
          aria-label={`删除照片 ${position}`}
          title="删除照片"
          onClick={() => removeAsset(asset.id)}
        >
          <Trash2 size={14} strokeWidth={1.5} aria-hidden="true" />
        </button>
      </div>
      {warnings.length > 0 && <PhotoWarnings warnings={warnings} position={position} />}
      <div className="contact-picture-meta">
        <strong>{tags.cupType}</strong>
        <div>
          {palette.length > 0 && (
            <span
              className="contact-color-samples"
              aria-label={`饮品主色 ${palette.join("、")}`}
            >
              {palette.map((color, index) => (
                <i
                  key={`${color}:${index}`}
                  style={{ backgroundColor: color }}
                />
              ))}
            </span>
          )}
          <span>{asset.assetProfile
            ? `${cameraAngles[asset.assetProfile.cameraAngle]} · ${drinkStates[asset.assetProfile.drinkState]}`
            : tags.lighting}</span>
        </div>
      </div>
    </motion.div>
  );
}

export function AtelierStage() {
  const assets = useStudioStore((state) => state.assets);
  const addAssets = useStudioStore((state) => state.addAssets);
  const setActiveMode = useStudioStore((state) => state.setActiveMode);
  const planStoryboard = useStudioStore((state) => state.planStoryboard);
  const planning = useStudioStore((state) => state.planning);
  const input = useRef<HTMLInputElement>(null);
  const reel = useRef<HTMLDivElement>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [reelEdges, setReelEdges] = useState({ left: true, right: true });

  const measureReel = useCallback(() => {
    if (!reel.current) return;
    const { scrollLeft, scrollWidth, clientWidth } = reel.current;
    const left = scrollLeft < 2;
    const right = scrollWidth - clientWidth - scrollLeft < 2;
    setReelEdges((current) =>
      current.left === left && current.right === right
        ? current
        : { left, right },
    );
  }, []);

  useEffect(() => {
    const viewport = reel.current;
    if (!viewport) return;
    const observer = new ResizeObserver(measureReel);
    observer.observe(viewport);
    if (viewport.firstElementChild)
      observer.observe(viewport.firstElementChild);
    measureReel();
    return () => observer.disconnect();
  }, [measureReel]);

  function scrollReel(direction: number) {
    const viewport = reel.current;
    viewport?.scrollBy({
      left: viewport.clientWidth * 0.72 * direction,
      behavior: "smooth",
    });
  }

  async function upload(files: File[]) {
    if (!files.length || uploading) return;
    setUploading(true);
    try {
      await addAssets(files);
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "照片上传失败，请重试。",
      );
    } finally {
      setUploading(false);
    }
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    void upload(Array.from(event.dataTransfer.files));
  }

  async function startPlanning() {
    try {
      await planStoryboard();
      if (useStudioStore.getState().activeMode === "atelier")
        setActiveMode("storyboard");
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "暂时无法拆解脚本，请重试。",
      );
    }
  }

  return (
    <section className="atelier-stage" aria-labelledby="atelier-stage-title">
      <header className="atelier-heading">
        <div className="atelier-heading__copy">
          <h1 id="atelier-stage-title">筹备台</h1>
          <span className="atelier-heading__meta">
            {assets.length} 张素材 · 拖入实拍图提取杯体
          </span>
        </div>
        <div className="atelier-heading__actions">
          <button
            type="button"
            className="atelier-secondary"
            disabled={uploading}
            onClick={() => input.current?.click()}
          >
            {uploading ? (
              <LoaderCircle size={14} strokeWidth={1.8} className="creative-spin" />
            ) : (
              <Plus size={14} strokeWidth={1.8} />
            )}
            添加照片
          </button>
          <motion.button
            className="creative-primary"
            type="button"
            disabled={planning || !assets.length}
            whileTap={{ scale: 0.97 }}
            transition={SPRING_UI}
            onClick={() => void startPlanning()}
          >
            {planning ? "正在拆解脚本" : "拆解 4 镜脚本"}
            {planning ? (
              <LoaderCircle
                size={15}
                strokeWidth={1.7}
                className="creative-spin"
              />
            ) : (
              <ArrowRight size={15} strokeWidth={1.7} />
            )}
          </motion.button>
        </div>
      </header>

      <div className="contact-reel">
        <motion.div
          className="contact-sheet-viewport"
          layoutScroll
          ref={reel}
          onScroll={measureReel}
          data-dragging={dragging || undefined}
          tabIndex={0}
          aria-label="参考图胶片，可横向浏览"
          onDragOver={(event) => {
            if (!event.dataTransfer.types.includes("Files")) return;
            event.preventDefault();
            event.dataTransfer.dropEffect = "copy";
            setDragging(true);
          }}
          onDragLeave={(event) => {
            const next = event.relatedTarget;
            if (!(next instanceof Node) || !event.currentTarget.contains(next))
              setDragging(false);
          }}
          onDrop={handleDrop}
        >
          <div className="contact-sheet">
            {assets.map((asset, index) => (
              <ContactPrint key={asset.id} asset={asset} position={index + 1} />
            ))}
            <input
              ref={input}
              type="file"
              multiple
              hidden
              accept="image/*"
              onChange={(event) => {
                const files = Array.from(event.currentTarget.files ?? []);
                event.currentTarget.value = "";
                void upload(files);
              }}
            />
            <motion.button
              type="button"
              className="contact-tile contact-upload"
              data-dragging={dragging || undefined}
              disabled={uploading}
              onClick={() => input.current?.click()}
              animate={{ scale: dragging ? 1.018 : 1 }}
              whileTap={{ scale: 0.98 }}
              transition={SPRING_UI}
            >
              <span className="contact-upload-icon">
                {uploading ? (
                  <LoaderCircle
                    className="creative-spin"
                    size={25}
                    strokeWidth={1.5}
                  />
                ) : (
                  <ImagePlus size={25} strokeWidth={1.5} />
                )}
              </span>
              <strong>{uploading ? "正在提取杯体" : "添加商品照片"}</strong>
              <small>{dragging ? "松开即可上传" : "点击选择或拖入照片"}</small>
            </motion.button>
          </div>
        </motion.div>
        {!reelEdges.left && (
          <button
            type="button"
            className="contact-reel-nav"
            data-direction="left"
            title="向左浏览参考图"
            aria-label="向左浏览参考图"
            onClick={() => scrollReel(-1)}
          >
            <ChevronLeft size={17} strokeWidth={1.5} aria-hidden="true" />
          </button>
        )}
        {!reelEdges.right && (
          <button
            type="button"
            className="contact-reel-nav"
            data-direction="right"
            title="向右浏览参考图"
            aria-label="向右浏览参考图"
            onClick={() => scrollReel(1)}
          >
            <ChevronRight size={17} strokeWidth={1.5} aria-hidden="true" />
          </button>
        )}
      </div>
    </section>
  );
}

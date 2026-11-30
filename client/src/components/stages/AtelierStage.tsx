import {
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  ImagePlus,
  Layers2,
  LoaderCircle,
  Plus,
  Trash2,
} from "lucide-react";
import { motion } from "motion/react";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type DragEvent,
} from "react";
import { toast } from "sonner";
import { SPRING_STAGE, SPRING_UI } from "@/lib/motion";
import { assetFrame } from "@/lib/studio";
import { useStudioStore } from "@/stores/useStudioStore";
import type { AssetItem } from "@/types/studio";
import "./creative-stages.css";

function ContactPrint({
  asset,
  position,
}: {
  asset: AssetItem;
  position: number;
}) {
  const toggleNormalized = useStudioStore((state) => state.toggleNormalized);
  const removeAsset = useStudioStore((state) => state.removeAsset);
  const tags = asset.visionTags;

  return (
    <motion.div
      className="contact-tile"
      whileHover={{ y: -2 }}
      transition={SPRING_UI}
    >
      <motion.div
        className="contact-picture"
        layoutId={`asset-frame-${asset.id}`}
        transition={SPRING_STAGE}
      >
        <img
          src={assetFrame(asset) || undefined}
          alt={asset.name || `商品照片 ${position} · ${tags.cupType}`}
          draggable={false}
        />
      </motion.div>
      <div className="contact-picture-tools">
        <button
          type="button"
          aria-label={
            asset.useNormalized
              ? `照片 ${position} 显示原图`
              : `照片 ${position} 显示 9:16 首帧`
          }
          title={asset.useNormalized ? "切换到原图" : "切换到 9:16 首帧"}
          aria-pressed={asset.useNormalized}
          onClick={() => toggleNormalized(asset.id)}
        >
          <Layers2 size={13} strokeWidth={1.6} aria-hidden="true" />
          {asset.useNormalized ? "9:16 首帧" : "原图"}
        </button>
        <button
          type="button"
          aria-label={`删除照片 ${position}`}
          title="删除照片"
          onClick={() => removeAsset(asset.id)}
        >
          <Trash2 size={14} strokeWidth={1.5} aria-hidden="true" />
        </button>
      </div>
      <div className="contact-picture-meta">
        <strong>{tags.cupType}</strong>
        <div>
          {tags.dominantColors.length > 0 && (
            <span
              className="contact-color-samples"
              aria-label={`主色 ${tags.dominantColors.join("、")}`}
            >
              {tags.dominantColors.map((color, index) => (
                <i
                  key={`${color}:${index}`}
                  style={{ backgroundColor: color }}
                />
              ))}
            </span>
          )}
          {tags.lighting && <span>{tags.lighting}</span>}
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
            {assets.length} 张素材 · 拖入实拍图自动归一 9:16 首帧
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
              <strong>{uploading ? "正在归一构图" : "添加商品照片"}</strong>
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

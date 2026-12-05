import { ArrowUpRight, Check, Coffee, Download, PanelLeftClose, PanelLeftOpen, Search } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { NATURE_PROFILE_LABELS, usesSaltLakeRenderer } from "@/lib/natureMorph";
import { selectedStyleOption, STYLE_OPTIONS } from "@/lib/studio";
import { useStudioStore } from "@/stores/useStudioStore";
import type { NatureMorphProfile, RunnerProvider } from "@/types/studio";

const durations = [15, 20, 25, 30];
const providers: { id: RunnerProvider; label: string; short: string; note: string }[] = [
  { id: "mock", label: "静帧运镜演示", short: "静帧演示", note: "图片推拉，供离线预览和导出验证" },
  { id: "google_flow_bridge", label: "Google Flow 桥接", short: "Flow 积分", note: "使用自己的 Flow 账户拍摄并回传" },
  { id: "flow_playwright", label: "Google Flow 自动拍摄", short: "自动 Flow", note: "开拍使用 Flow 积分，需专用 Chrome 登录配置" },
];

function ProductFields({ close }: { close: () => void }) {
  const name = useStudioStore((state) => state.productName);
  const sellingPoints = useStudioStore((state) => state.sellingPoints);
  const style = useStudioStore((state) => state.style);
  const natureProfile = useStudioStore((state) => state.natureMorphProfileOverride);
  const setBrief = useStudioStore((state) => state.setBrief);
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const productName = String(form.get("productName")).trim();
    if (!productName) return;
    const points = String(form.get("points")).split(/[\n,，、]+/).map((point) => point.trim()).filter(Boolean);
    const profile = String(form.get("natureMorphProfile") ?? "");
    setBrief({ productName, sellingPoints: points, ...(style === "nature_morph" && {
      natureMorphProfileOverride: profile in NATURE_PROFILE_LABELS ? profile as NatureMorphProfile : null,
    }) });
    close();
  }
  return (
    <form onSubmit={submit} className="studio-popover__form">
      <label>商品名称<input name="productName" required maxLength={48} defaultValue={name} /></label>
      <label>商品卖点<textarea name="points" rows={3} maxLength={180} defaultValue={sellingPoints.join("\n")} /></label>
      {style === "nature_morph" && (
        <label>化境地貌<select name="natureMorphProfile" defaultValue={natureProfile ?? ""}>
          <option value="">按风味和主色自动匹配</option>
          {Object.entries(NATURE_PROFILE_LABELS).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
        </select></label>
      )}
      <Button type="submit" variant="primary">保存商品</Button>
    </form>
  );
}

function PromoField({ close }: { close: () => void }) {
  const promo = useStudioStore((state) => state.promoText);
  const setBrief = useStudioStore((state) => state.setBrief);
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBrief({ promoText: String(new FormData(event.currentTarget).get("promo")).trim() });
    close();
  }
  return (
    <form onSubmit={submit} className="studio-popover__form">
      <label>优惠收口<input name="promo" maxLength={40} defaultValue={promo} placeholder="输入门店活动" /></label>
      <Button type="submit" variant="primary">保存活动</Button>
    </form>
  );
}

type MetadataField = "product" | "style" | "duration" | "promo" | "provider" | null;

export function StudioTopBar({ onCommand, copilotOpen, toggleCopilot }: {
  onCommand: () => void;
  copilotOpen: boolean;
  toggleCopilot: () => void;
}) {
  const name = useStudioStore((state) => state.productName);
  const currentStyle = useStudioStore(selectedStyleOption);
  const saltLake = useStudioStore(usesSaltLakeRenderer);
  const duration = useStudioStore((state) => state.targetDurationSec);
  const promo = useStudioStore((state) => state.promoText);
  const provider = useStudioStore((state) => state.provider);
  const setBrief = useStudioStore((state) => state.setBrief);
  const setStyle = useStudioStore((state) => state.setStyle);
  const setProvider = useStudioStore((state) => state.setProvider);
  const setExportOpen = useStudioStore((state) => state.setExportOpen);
  const [open, setOpen] = useState<MetadataField>(null);

  const modes = saltLake ? providers.map((item) => item.id === "mock" ? {
    ...item, short: "本地转场", label: "本地转场", note: "用关键帧运镜，将杯中液纹形变为盐湖岸线",
  } : item) : providers;
  const currentProvider = modes.find((item) => item.id === provider) || modes[0];
  const close = () => setOpen(null);
  const popover = (field: NonNullable<MetadataField>) => ({
    open: open === field,
    onOpenChange: (expanded: boolean) => setOpen((current) => expanded ? field : current === field ? null : current),
  });

  return (
    <header className="studio-topbar">
      <div className="studio-topbar__brand">
        <span className="studio-brand-mark"><Coffee size={19} strokeWidth={1.5} aria-hidden /></span>
        <span className="studio-brand-name">小店导演</span>
        <span className="studio-topbar__divider" aria-hidden />
        <Button size="icon" aria-label={copilotOpen ? "收起导演副驾驶" : "展开导演副驾驶"} title={copilotOpen ? "收起副驾驶" : "展开副驾驶"} aria-expanded={copilotOpen} onClick={toggleCopilot}>
          {copilotOpen ? <PanelLeftClose size={17} strokeWidth={1.5} /> : <PanelLeftOpen size={17} strokeWidth={1.5} />}
        </Button>
      </div>
      <div className="studio-topbar__metadata" aria-label="短片项目设置">
        <Popover {...popover("product")}>
          <PopoverTrigger asChild><button type="button" className="studio-chip studio-chip--product" aria-label={`编辑商品 · ${name}`}><span>{name}</span></button></PopoverTrigger>
          <PopoverContent aria-label="编辑商品"><ProductFields close={close} /></PopoverContent>
        </Popover>
        <span className="studio-chip-dot" aria-hidden>·</span>
        <Popover {...popover("style")}>
          <PopoverTrigger asChild>
            <button type="button" className="studio-chip" aria-label={`切换风格 · ${currentStyle.label}`}><i className="studio-theme-dot" /><span>{currentStyle.label}</span></button>
          </PopoverTrigger>
          <PopoverContent aria-label="视觉风格">
            <div className="studio-popover__choices">
              {STYLE_OPTIONS.map((item) => (
                <button type="button" key={item.id} className="studio-choice" aria-pressed={currentStyle.id === item.id} onClick={() => { setStyle(item.id); close(); }}>
                  <i className="studio-theme-dot" style={{ backgroundColor: item.color }} />
                  <span><strong>{item.label}</strong><small>{item.description}</small></span>
                  {currentStyle.id === item.id && <Check size={15} strokeWidth={1.5} />}
                </button>
              ))}
            </div>
          </PopoverContent>
        </Popover>
        <span className="studio-chip-dot" aria-hidden>·</span>
        <Popover {...popover("duration")}>
          <PopoverTrigger asChild><button type="button" className="studio-chip studio-chip--time" aria-label={`修改目标时长 · ${duration}秒`}>{duration}s</button></PopoverTrigger>
          <PopoverContent className="studio-popover--duration" aria-label="目标时长">
            <div className="studio-duration-options">
              {durations.map((seconds) => (
                <button type="button" key={seconds} aria-pressed={seconds === duration} onClick={() => { setBrief({ targetDurationSec: seconds }); close(); }}>
                  {seconds}s
                </button>
              ))}
            </div>
          </PopoverContent>
        </Popover>
        <span className="studio-chip-dot studio-chip-dot--promo" aria-hidden>·</span>
        <Popover {...popover("promo")}>
          <PopoverTrigger asChild><button type="button" className="studio-chip studio-chip--promo" aria-label="编辑营销活动"><span>{promo || "添加活动"}</span></button></PopoverTrigger>
          <PopoverContent aria-label="编辑营销活动"><PromoField close={close} /></PopoverContent>
        </Popover>
      </div>
      <div className="studio-topbar__actions">
        <Button size="icon" aria-label="打开命令面板" title="命令面板 Ctrl / ⌘ K" onClick={onCommand}><Search size={16} strokeWidth={1.5} /></Button>
        <Popover {...popover("provider")}>
          <PopoverTrigger asChild><button type="button" className="studio-chip studio-provider" aria-label={`生成模式 · ${currentProvider.label}`}><i /><span>{currentProvider.short}</span></button></PopoverTrigger>
          <PopoverContent align="end" aria-label="生成模式">
            <div className="studio-popover__choices">
              {modes.map((item) => (
                <button key={item.id} type="button" className="studio-choice" aria-pressed={provider === item.id} onClick={() => { setProvider(item.id); close(); }}>
                  <span><strong>{item.label}</strong><small>{item.note}</small></span>
                  {provider === item.id && <Check size={15} strokeWidth={1.5} />}
                </button>
              ))}
            </div>
            {(provider === "google_flow_bridge" || provider === "flow_playwright") && <a className="studio-credit-link" href="https://support.google.com/flow/answer/16526234" target="_blank" rel="noreferrer">在 Flow 中查看实际积分<ArrowUpRight size={14} strokeWidth={1.5} /></a>}
          </PopoverContent>
        </Popover>
        <Button className="studio-export-button" variant="primary" type="button" aria-label="导出成片" onClick={() => setExportOpen(true)}>
          <Download size={15} strokeWidth={1.5} aria-hidden /><span>导出成片</span>
        </Button>
      </div>
    </header>
  );
}

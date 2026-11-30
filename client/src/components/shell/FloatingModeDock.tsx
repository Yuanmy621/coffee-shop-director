import { Clapperboard, Images, PanelsTopLeft } from "lucide-react";
import { motion } from "motion/react";
import { SPRING_UI } from "@/lib/motion";
import { useStudioStore } from "@/stores/useStudioStore";
import type { StudioMode } from "@/types/studio";

export const STUDIO_MODES = [
  { id: "atelier", label: "筹备台", icon: Images },
  { id: "storyboard", label: "分镜带", icon: PanelsTopLeft },
  { id: "edit", label: "剪辑室", icon: Clapperboard },
] as const;

export function FloatingModeDock() {
  const mode = useStudioStore((state) => state.activeMode);
  const selectMode = useStudioStore((state) => state.setActiveMode);

  return (
    <nav className="studio-dock" aria-label="工作室模式">
      {STUDIO_MODES.map(({ id, label, icon: Icon }) => (
        <button
          key={id}
          type="button"
          className="studio-dock__item"
          aria-current={mode === id ? "page" : undefined}
          onClick={() => selectMode(id satisfies StudioMode)}
        >
          {mode === id && <motion.div className="studio-dock__pill" layoutId="active-mode-pill" transition={SPRING_UI} />}
          <Icon size={16} strokeWidth={1.6} aria-hidden />
          <span>{label}</span>
        </button>
      ))}
    </nav>
  );
}

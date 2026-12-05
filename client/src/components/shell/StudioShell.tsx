import * as Dialog from "@radix-ui/react-dialog";
import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { AnimatePresence, LayoutGroup, motion } from "motion/react";
import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";
import { Panel, PanelGroup, PanelResizeHandle, type ImperativePanelHandle } from "react-resizable-panels";
import { Toaster } from "sonner";
import { ExportModal } from "@/components/bridge/ExportModal";
import { FlowBridgeModal } from "@/components/bridge/FlowBridgeModal";
import { CopilotRail } from "@/components/copilot/CopilotRail";
import { AtelierStage } from "@/components/stages/AtelierStage";
import { EditSuiteStage } from "@/components/stages/EditSuiteStage";
import { StoryboardStage } from "@/components/stages/StoryboardStage";
import { selectedStyleOption } from "@/lib/studio";
import { SPRING_STAGE } from "@/lib/motion";
import { useStudioStore } from "@/stores/useStudioStore";
import { FloatingModeDock } from "./FloatingModeDock";
import { StudioCommand } from "./StudioCommand";
import { StudioTopBar } from "./StudioTopBar";
import "@/styles/shell.css";

const stages = { atelier: AtelierStage, storyboard: StoryboardStage, edit: EditSuiteStage };
const compactQuery = "(max-width: 720px)";
function subscribeToViewport(listener: () => void) {
  const media = matchMedia(compactQuery);
  media.addEventListener("change", listener);
  return () => media.removeEventListener("change", listener);
}
const readViewport = () => matchMedia(compactQuery).matches;

export function StudioShell() {
  const mode = useStudioStore((state) => state.activeMode);
  const style = useStudioStore(selectedStyleOption).id;
  const copilotOpen = useStudioStore((state) => state.copilotOpen);
  const setCopilotOpen = useStudioStore((state) => state.setCopilotOpen);
  const panel = useRef<ImperativePanelHandle>(null);
  const [commandOpen, setCommandOpen] = useState(false);
  const compact = useSyncExternalStore(subscribeToViewport, readViewport);
  const [compactCopilotOpen, setCompactCopilotOpen] = useState(false);
  const showCopilot = compact ? compactCopilotOpen : copilotOpen;
  const Stage = stages[mode];
  const toggleCopilot = () => compact ? setCompactCopilotOpen(!compactCopilotOpen) : setCopilotOpen(!copilotOpen);

  useLayoutEffect(() => {
    document.documentElement.dataset.theme = style;
    document.documentElement.dataset.stage = mode;
  }, [style, mode]);

  useLayoutEffect(() => {
    if (copilotOpen && panel.current?.isCollapsed()) panel.current.expand(24);
    if (!copilotOpen && panel.current?.isExpanded()) panel.current.collapse();
  }, [compact, copilotOpen]);

  useEffect(() => {
    const keyboardShortcut = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setCommandOpen((current) => !current);
      }
    };
    document.addEventListener("keydown", keyboardShortcut);
    return () => document.removeEventListener("keydown", keyboardShortcut);
  }, []);

  return (
    <div className="studio-shell h-dvh w-screen overflow-hidden flex flex-col" data-mode={mode}>
      <StudioTopBar onCommand={() => setCommandOpen(true)} copilotOpen={showCopilot} toggleCopilot={toggleCopilot} />
      <PanelGroup key={compact ? "compact" : "desktop"} className="studio-panels" direction="horizontal">
        {!compact && <Panel
          id="director"
          defaultSize={copilotOpen ? 24 : 0}
          minSize={20}
          maxSize={34}
          collapsedSize={0}
          collapsible
          ref={panel}
          onCollapse={() => setCopilotOpen(false)}
          onExpand={() => setCopilotOpen(true)}
        >
          <CopilotRail />
        </Panel>}
        {!compact && <PanelResizeHandle className="studio-resize-handle" aria-label="调整副驾驶宽度" />}
        <Panel id="stage" defaultSize={!compact && copilotOpen ? 76 : 100}>
          <LayoutGroup id="coffee-studio">
            <main className="studio-stage relative flex-1 overflow-hidden" aria-label="创作舞台">
              {!compact && !copilotOpen && (
                <button type="button" className="studio-reopen" aria-label="从舞台左缘展开副驾驶" onClick={toggleCopilot} title="展开导演副驾驶">
                  <PanelLeftOpen size={15} strokeWidth={1.5} aria-hidden />
                  <span>导演</span>
                </button>
              )}
              <AnimatePresence initial={false}>
                <motion.div
                  key={mode}
                  className="studio-stage__view"
                  initial={{ opacity: 0, scale: .985 }}
                  animate={{ opacity: 1, scale: 1 }}
                  exit={{ opacity: 0, scale: 1.012, pointerEvents: "none" }}
                  transition={{ ...SPRING_STAGE, opacity: { duration: .24 } }}
                >
                  <Stage />
                </motion.div>
              </AnimatePresence>
              <FloatingModeDock />
            </main>
          </LayoutGroup>
        </Panel>
      </PanelGroup>
      {compact && (
        <Dialog.Root open={compactCopilotOpen} onOpenChange={setCompactCopilotOpen}>
          <Dialog.Portal>
            <Dialog.Overlay className="compact-director-overlay" />
            <Dialog.Content className="compact-director" aria-describedby={undefined}>
              <Dialog.Title className="sr-only">导演副驾驶</Dialog.Title>
              <Dialog.Close className="compact-director-close" aria-label="关闭导演侧栏">
                <PanelLeftClose size={17} strokeWidth={1.5} />
              </Dialog.Close>
              <CopilotRail />
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>
      )}
      <StudioCommand open={commandOpen} setOpen={setCommandOpen} copilotOpen={showCopilot} toggleCopilot={toggleCopilot} />
      <FlowBridgeModal />
      <ExportModal />
      <Toaster theme={mode === "edit" ? "dark" : "light"} position="top-right" closeButton toastOptions={{ className: "studio-toast" }} />
    </div>
  );
}

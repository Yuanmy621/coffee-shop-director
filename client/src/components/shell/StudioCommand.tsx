import * as Dialog from "@radix-ui/react-dialog";
import { Command } from "cmdk";
import { ArrowUpRight, Download, PanelLeft, Search, X } from "lucide-react";
import { useSyncExternalStore } from "react";
import { Drawer } from "vaul";
import { useStudioStore } from "@/stores/useStudioStore";
import { STUDIO_MODES } from "./FloatingModeDock";

const compactQuery = "(max-width: 600px)";
const compactSnapshot = () => matchMedia(compactQuery).matches;
function listenCompact(update: () => void) {
  const query = matchMedia(compactQuery);
  query.addEventListener("change", update);
  return () => query.removeEventListener("change", update);
}

export function StudioCommand({ open, setOpen, copilotOpen, toggleCopilot }: {
  open: boolean;
  setOpen: (open: boolean) => void;
  copilotOpen: boolean;
  toggleCopilot: () => void;
}) {
  const compact = useSyncExternalStore(listenCompact, compactSnapshot);
  const setActiveMode = useStudioStore((state) => state.setActiveMode);
  const setExportOpen = useStudioStore((state) => state.setExportOpen);

  function run(action: () => void) {
    setOpen(false);
    action();
  }

  const actions = (
    <Command label="搜索工作室命令" loop className="studio-command__search">
      <div className="studio-command__input">
        <Search size={17} strokeWidth={1.5} aria-hidden />
        <Command.Input placeholder="搜索工作室命令…" />
        <button type="button" aria-label="关闭命令面板" onClick={() => setOpen(false)}><X size={17} strokeWidth={1.5} /></button>
      </div>
      <Command.List>
        <Command.Empty>没有匹配的命令。</Command.Empty>
        <Command.Group heading="工作室">
          {STUDIO_MODES.map(({ id, label, icon: Icon }) => (
            <Command.Item key={id} value={label} onSelect={() => run(() => setActiveMode(id))}>
              <Icon strokeWidth={1.5} size={16} />{label}<ArrowUpRight strokeWidth={1.5} size={14} />
            </Command.Item>
          ))}
          <Command.Item onSelect={() => run(toggleCopilot)}>
            <PanelLeft size={16} strokeWidth={1.5} />{copilotOpen ? "收起导演副驾驶" : "展开导演副驾驶"}
          </Command.Item>
          <Command.Item onSelect={() => run(() => setExportOpen(true))}>
            <Download size={16} strokeWidth={1.5} />导出成片
          </Command.Item>
        </Command.Group>
      </Command.List>
    </Command>
  );

  if (compact) {
    return (
      <Drawer.Root open={open} onOpenChange={setOpen} noBodyStyles>
        <Drawer.Portal>
          <Drawer.Overlay className="studio-command-overlay" />
          <Drawer.Content className="studio-command studio-command--drawer" aria-describedby={undefined}>
            <Drawer.Title className="sr-only">工作室命令</Drawer.Title>
            <Drawer.Handle />
            {actions}
          </Drawer.Content>
        </Drawer.Portal>
      </Drawer.Root>
    );
  }
  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Portal>
        <Dialog.Overlay className="studio-command-overlay" />
        <Dialog.Content className="studio-command" aria-describedby={undefined}>
          <Dialog.Title className="sr-only">工作室命令</Dialog.Title>
          {actions}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { useRef } from "react";
import type { ReactNode } from "react";
import "./bridge-dialogs.css";

interface StudioDialogProps {
  open: boolean;
  dark: boolean;
  title: string;
  description: ReactNode;
  onClose: () => void;
  children: ReactNode;
}

export function StudioDialog({ open, dark, title, description, onClose, children }: StudioDialogProps) {
  const opener = useRef<HTMLElement | null>(null);

  return (
    <Dialog.Root open={open} onOpenChange={(value) => { if (!value) onClose(); }}>
      <Dialog.Portal>
        <Dialog.Overlay className="studio-dialog-shade" />
        <Dialog.Content
          className="studio-dialog"
          data-dark={dark}
          onOpenAutoFocus={() => {
            opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
          }}
          onCloseAutoFocus={(event) => {
            if (!opener.current?.isConnected) return;
            event.preventDefault();
            opener.current.focus();
          }}
        >
          <div className="studio-dialog-header">
            <div>
              <Dialog.Title>{title}</Dialog.Title>
              <Dialog.Description>{description}</Dialog.Description>
            </div>
            <Dialog.Close className="studio-dialog-close" aria-label={`关闭${title}`}>
              <X size={19} strokeWidth={1.5} />
            </Dialog.Close>
          </div>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

import { ArrowUp, Crosshair, Paperclip, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useRef, useState } from "react";
import { toast } from "sonner";
import { SPRING_UI } from "@/lib/motion";
import { useStudioStore } from "@/stores/useStudioStore";

export function ContextInputBar() {
  const shot = useStudioStore((state) =>
    state.shots.find(({ id }) => id === state.selectedShotId),
  );
  const selectShot = useStudioStore((state) => state.selectShot);
  const sendInstruction = useStudioStore((state) => state.sendInstruction);
  const assistantBusy = useStudioStore((state) => state.assistantBusy);
  const addAssets = useStudioStore((state) => state.addAssets);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const upload = useRef<HTMLInputElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const suggestion = shot ? "动作再慢一点" : "突出原料和口感";

  async function send() {
    const text = draft.trim();
    if (!text || sending || useStudioStore.getState().assistantBusy) return;
    setDraft("");
    setSending(true);
    try {
      await sendInstruction(text);
    } catch (error) {
      setDraft((current) => current || text);
      toast.error(
        error instanceof Error ? error.message : "指令发送失败，请重试。",
      );
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="director-composer">
      <AnimatePresence initial={false} mode="popLayout">
        {shot && (
          <motion.div
            className="director-focus"
            key={shot.id}
            initial={{ y: 8, opacity: 0, scale: 0.97 }}
            animate={{ y: 0, opacity: 1, scale: 1 }}
            exit={{ y: 8, opacity: 0, scale: 0.97 }}
            transition={SPRING_UI}
          >
            <Crosshair size={13} strokeWidth={1.5} aria-hidden="true" />
            <span
              title={`正在聚焦：镜头 ${String(shot.index).padStart(2, "0")} · ${shot.title}`}
            >
              正在聚焦：镜头 {String(shot.index).padStart(2, "0")} ·{" "}
              {shot.title}
            </span>
            <button
              type="button"
              aria-label="解除镜头聚焦"
              onClick={() => selectShot(null)}
            >
              <X size={14} strokeWidth={1.5} />
            </button>
          </motion.div>
        )}
      </AnimatePresence>
      <form
        className="director-input"
        onSubmit={(event) => {
          event.preventDefault();
          void send();
        }}
      >
        <textarea
          ref={field}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (
              event.key !== "Enter" ||
              event.shiftKey ||
              event.nativeEvent.isComposing
            )
              return;
            event.preventDefault();
            void send();
          }}
          rows={2}
          maxLength={800}
          placeholder={shot ? "写下你想改的画面或节奏…" : "告诉导演想怎么拍…"}
          aria-label={shot ? "修改当前镜头的指令" : "导演指令"}
        />
        <div className="director-input-tools">
          <input
            ref={upload}
            type="file"
            accept="image/*"
            multiple
            hidden
            onChange={(event) => {
              const files = Array.from(event.currentTarget.files ?? []);
              event.currentTarget.value = "";
              if (files.length)
                void addAssets(files).catch((error) =>
                  toast.error(
                    error instanceof Error ? error.message : "照片上传失败。",
                  ),
                );
            }}
          />
          <button
            type="button"
            title="上传商品照片"
            aria-label="上传商品照片"
            onClick={() => upload.current?.click()}
          >
            <Paperclip size={16} strokeWidth={1.5} />
          </button>
          <button
            type="button"
            className="director-suggestion"
            onClick={() => {
              setDraft(suggestion);
              field.current?.focus();
            }}
          >
            {suggestion}
          </button>
          <motion.button
            className="director-send"
            type="submit"
            title="发送指令"
            aria-label="发送指令"
            disabled={!draft.trim() || sending || assistantBusy}
            whileTap={{ scale: 0.9 }}
            transition={SPRING_UI}
          >
            <ArrowUp size={18} strokeWidth={1.5} />
          </motion.button>
        </div>
      </form>
    </div>
  );
}

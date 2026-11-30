import {
  ArrowUpRight,
  Check,
  ChevronDown,
  GitBranch,
  Undo2,
} from "lucide-react";
import { motion } from "motion/react";
import { useEffect, useRef, type ComponentType } from "react";
import { SPRING_UI } from "@/lib/motion";
import { useStudioStore } from "@/stores/useStudioStore";
import { ContextInputBar } from "./ContextInputBar";
import { StyleSwatchCard } from "./StyleSwatchCard";
import "./copilot.css";

type DirectorMessage = ReturnType<
  typeof useStudioStore.getState
>["messages"][number];
type MessageProps = { message: DirectorMessage };

function TextMessage({ message }: MessageProps) {
  return (
    <p className={`director-message director-message--${message.role}`}>
      {message.content}
    </p>
  );
}

function ReasoningMessage({ message }: MessageProps) {
  return (
    <details className="director-reasoning">
      <summary>
        <GitBranch size={15} strokeWidth={1.5} aria-hidden="true" />
        导演思考脉络
        <ChevronDown
          size={14}
          strokeWidth={1.5}
          aria-hidden="true"
          className="director-reasoning-chevron"
        />
      </summary>
      <p>{message.content}</p>
    </details>
  );
}

function StyleMessage({ message }: MessageProps) {
  return (
    <div className="director-style-message">
      {message.content && (
        <p className="director-message director-message--assistant">
          {message.content}
        </p>
      )}
      <StyleSwatchCard />
    </div>
  );
}

function ShotActionMessage({ message }: MessageProps) {
  const selectShot = useStudioStore((state) => state.selectShot);
  const setActiveMode = useStudioStore((state) => state.setActiveMode);
  const undo = useStudioStore((state) => state.undoShotEdit);
  const shot = useStudioStore((state) =>
    state.shots.find(({ id }) => "shotId" in message && id === message.shotId),
  );
  const undone = "undone" in message && message.undone;

  return (
    <div className="director-action">
      <p>
        <Check size={15} strokeWidth={1.5} aria-hidden="true" />
        {undone ? "已撤销这次镜头修改" : message.content}
      </p>
      {shot && !undone && (
        <div>
          <button
            type="button"
            onClick={() => {
              selectShot(shot.id);
              setActiveMode("storyboard");
            }}
          >
            查看镜头{" "}
            <ArrowUpRight size={13} strokeWidth={1.5} aria-hidden="true" />
          </button>
          <button type="button" onClick={() => undo(message.id)}>
            <Undo2 size={13} strokeWidth={1.5} aria-hidden="true" /> 撤销
          </button>
        </div>
      )}
    </div>
  );
}

const messageRegistry: Record<
  DirectorMessage["type"],
  ComponentType<MessageProps>
> = {
  text: TextMessage,
  reasoning: ReasoningMessage,
  style_selector: StyleMessage,
  shot_action_card: ShotActionMessage,
};

export function CopilotRail() {
  const messages = useStudioStore((state) => state.messages);
  const shotCount = useStudioStore((state) => state.shots.length);
  const dark = useStudioStore((state) => state.activeMode === "edit");
  const stream = useRef<HTMLDivElement>(null);
  const stickToBottom = useRef(true);
  const previousCount = useRef<number | null>(null);

  useEffect(() => {
    const pane = stream.current;
    const hasUserMessage =
      messages.at(-1)?.role === "user" &&
      previousCount.current !== messages.length;
    if (
      pane &&
      messages.length &&
      previousCount.current !== null &&
      (stickToBottom.current || hasUserMessage)
    ) {
      pane.scrollTop = pane.scrollHeight;
    }
    previousCount.current = messages.length;
  }, [messages]);

  return (
    <aside
      className="director-rail"
      data-dark={dark || undefined}
      aria-label="导演协作侧栏"
    >
      <div className="director-rail-meta">
        <span>导演协作</span>
        {shotCount > 0 && <span className="director-rail-count">{shotCount} 镜脚本</span>}
      </div>
      <div
        className="director-stream"
        ref={stream}
        role="log"
        aria-label="导演对话"
        onScroll={(event) => {
          const pane = event.currentTarget;
          stickToBottom.current =
            pane.scrollHeight - pane.scrollTop - pane.clientHeight < 56;
        }}
      >
        {messages.map((message) => {
          const Message = messageRegistry[message.type];
          return (
            <motion.div
              key={message.id}
              initial={{ opacity: 0, y: 5 }}
              animate={{ opacity: 1, y: 0 }}
              transition={SPRING_UI}
            >
              <Message message={message} />
            </motion.div>
          );
        })}
      </div>
      <ContextInputBar />
    </aside>
  );
}

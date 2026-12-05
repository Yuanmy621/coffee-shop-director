import { Check } from "lucide-react";
import { motion } from "motion/react";
import { SPRING_UI } from "@/lib/motion";
import { selectedStyleOption, STYLE_OPTIONS } from "@/lib/studio";
import { useStudioStore } from "@/stores/useStudioStore";

export function StyleSwatchCard() {
  const style = useStudioStore(selectedStyleOption).id;
  const setStyle = useStudioStore((state) => state.setStyle);

  return (
    <div className="director-swatches" aria-label="短片视觉风格">
      {STYLE_OPTIONS.map(({ id, label, description }) => (
        <motion.button
          type="button"
          key={id}
          className="director-swatch"
          aria-pressed={style === id}
          onClick={() => style !== id && setStyle(id)}
          whileTap={{ scale: 0.99 }}
          transition={SPRING_UI}
        >
          <span
            className="director-swatch-gradient"
            data-style={id}
            aria-hidden="true"
          />
          <span className="director-swatch-copy">
            <strong>{label}</strong>
            <small>{description}</small>
          </span>
          {style === id && (
            <motion.span
              className="director-swatch-check"
              initial={{ scale: 0.7, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              transition={SPRING_UI}
            >
              <Check size={12} strokeWidth={2.4} aria-hidden="true" />
            </motion.span>
          )}
        </motion.button>
      ))}
    </div>
  );
}

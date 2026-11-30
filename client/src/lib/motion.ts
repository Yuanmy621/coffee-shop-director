import type { Transition } from "motion/react";

export const SPRING_STAGE = { type: "spring", stiffness: 300, damping: 32, mass: 0.9 } as const satisfies Transition;
export const SPRING_UI = { type: "spring", stiffness: 450, damping: 30 } as const satisfies Transition;

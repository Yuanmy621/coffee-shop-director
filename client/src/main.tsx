import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { MotionConfig } from "motion/react";
import "@fontsource-variable/cormorant-garamond";
import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import "@fontsource-variable/noto-serif-sc";
import "@/styles/app.css";
import { StudioShell } from "@/components/shell/StudioShell";
import { studioApi } from "@/services/apiClient";
import { restoreLegacyStudio, useStudioStore } from "@/stores/useStudioStore";

studioApi.bindProject(() => useStudioStore.getState());
let disconnect: (() => void) | undefined;
let disposed = false;
const startProjectStream = async () => {
  await restoreLegacyStudio();
  if (!disposed) disconnect = studioApi.listenProject((event) => useStudioStore.getState().acceptProjectEvent(event));
};
let stopHydration: (() => void) | undefined;
if (useStudioStore.persist.hasHydrated()) void startProjectStream();
else stopHydration = useStudioStore.persist.onFinishHydration(() => void startProjectStream());
import.meta.hot?.dispose(() => {
  disposed = true;
  stopHydration?.();
  disconnect?.();
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <MotionConfig reducedMotion="user">
      <StudioShell />
    </MotionConfig>
  </StrictMode>,
);

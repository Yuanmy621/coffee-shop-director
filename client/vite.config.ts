import { fileURLToPath, URL } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv, type ProxyOptions } from "vite";

const workspace = fileURLToPath(new URL("..", import.meta.url));

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, workspace, "");
  const target = env.VITE_API_PROXY_TARGET ||
    (env.SERVER_PORT ? `http://127.0.0.1:${env.SERVER_PORT}` : env.NEXT_PUBLIC_API_BASE_URL) ||
    "http://127.0.0.1:8000";
  const backend: ProxyOptions = { target, changeOrigin: true };
  const proxy = { "/api": backend, "/storage": backend, "/static/audio": backend };

  return {
    envDir: workspace,
    plugins: [react(), tailwindcss()],
    resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
    build: {
      rollupOptions: {
        output: {
          manualChunks: {
            "react-runtime": ["react", "react-dom/client"],
            "studio-motion": ["motion/react"],
            "studio-schema": ["ajv/dist/2020"],
          },
        },
      },
    },
    server: {
      host: "127.0.0.1",
      port: Number(env.CLIENT_PORT || 3000),
      proxy,
      fs: { allow: [workspace] },
    },
    preview: { host: "127.0.0.1", proxy },
  };
});

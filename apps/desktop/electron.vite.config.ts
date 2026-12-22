import { resolve } from "node:path";
import { defineConfig, externalizeDepsPlugin } from "electron-vite";

// We build only the main and preload processes. The renderer is the separate @meshshare/web
// app: in dev it runs on its own Vite server (loaded by URL); in production the built web
// assets are served by the FastAPI backend, and the window loads that local URL. This keeps
// a single UI codebase for both the desktop window and LAN browser clients.
const sharedAlias = {
  "@meshshare/shared": resolve(__dirname, "../../packages/shared/src"),
};

export default defineConfig({
  main: {
    plugins: [externalizeDepsPlugin()],
    resolve: { alias: sharedAlias },
    build: {
      outDir: "out/main",
      lib: { entry: resolve(__dirname, "src/main/index.ts") },
    },
  },
  preload: {
    plugins: [externalizeDepsPlugin()],
    resolve: { alias: sharedAlias },
    build: {
      outDir: "out/preload",
      lib: { entry: resolve(__dirname, "src/preload/index.ts") },
    },
  },
});

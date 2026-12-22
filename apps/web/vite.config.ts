import path from "node:path";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The backend runs on :8765. In dev, Vite serves the UI with HMR and proxies API and
// WebSocket traffic to the backend so the app talks to one origin, just like production
// (where FastAPI serves both the built UI and the API).
const BACKEND = process.env.MESHSHARE_BACKEND_URL ?? "http://127.0.0.1:8765";

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
      // Alias to source (outside node_modules) so Vite transpiles the shared TS directly,
      // keeping one source of truth without a separate build step.
      "@meshshare/shared": path.resolve(__dirname, "../../packages/shared/src"),
    },
  },
  server: {
    port: 5173,
    strictPort: true,
    host: true, // expose on the LAN for testing from other PCs
    proxy: {
      "/api": { target: BACKEND, changeOrigin: true },
      "/ws": { target: BACKEND, ws: true, changeOrigin: true },
    },
  },
  build: {
    outDir: "dist",
    sourcemap: true,
  },
});

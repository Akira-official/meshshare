import { existsSync } from "node:fs";
import { join } from "node:path";
import { app } from "electron";

/**
 * Runtime configuration for the desktop host, resolved once. Distinguishes the two modes:
 *  - dev (not packaged): backend launched via `uv run`, UI from the Vite dev server.
 *  - production (packaged): backend is a frozen exe bundled as a resource, UI served by it.
 */

/** Preferred backend port; a free port is chosen at runtime if this one is taken. */
export const PREFERRED_PORT = 8765;

export const isDev = !app.isPackaged;

/** In dev, the UI comes from the Vite dev server. Overridable for LAN testing. */
export const WEB_DEV_URL = process.env.MESHSHARE_WEB_URL ?? "http://localhost:5173";

/** When set, the updater emits a simulated "available" state so the banner can be demoed. */
export const SIMULATE_UPDATE = process.env.MESHSHARE_SIMULATE_UPDATE === "1";

/** All persistent server data lives here (db, storage, logs, backups). */
export function dataDir(): string {
  // %PROGRAMDATA%\MeshShare in production; a repo-local folder in dev for easy inspection.
  if (isDev) {
    return join(app.getAppPath(), "..", "..", "data");
  }
  const programData = process.env.PROGRAMDATA;
  return programData ? join(programData, "MeshShare") : join(app.getPath("userData"), "data");
}

/** Absolute path to the backend executable / launch command. */
export function backendCommand(): { command: string; args: string[]; cwd: string } {
  if (isDev) {
    // apps/desktop -> apps/server
    const serverDir = join(app.getAppPath(), "..", "server");
    // Prefer the project's virtualenv Python if present (works whether it was created by
    // `uv sync` or a plain `python -m venv`); fall back to `uv run` on PATH.
    const venvPython = join(serverDir, ".venv", "Scripts", "python.exe");
    if (existsSync(venvPython)) {
      return { command: venvPython, args: ["-m", "app"], cwd: serverDir };
    }
    return { command: "uv", args: ["run", "meshshare-server"], cwd: serverDir };
  }
  // Packaged: the PyInstaller onefile exe is shipped under resources/server/.
  const exe = join(process.resourcesPath, "server", "meshshare-server.exe");
  return { command: exe, args: [], cwd: join(process.resourcesPath, "server") };
}

/** Environment passed to the backend process. */
export function backendEnv(port: number): NodeJS.ProcessEnv {
  const env: NodeJS.ProcessEnv = {
    ...process.env,
    MESHSHARE_HOST: "0.0.0.0",
    MESHSHARE_PORT: String(port),
    MESHSHARE_DATA_DIR: dataDir(),
    // Lets the backend exit if this app is killed, instead of lingering on our port.
    MESHSHARE_PARENT_PID: String(process.pid),
    MESHSHARE_ENVIRONMENT: isDev ? "development" : "production",
  };
  if (!isDev) {
    // Tell the packaged backend where the bundled React build lives so it can serve the
    // UI to LAN browsers. In dev the UI is served by Vite instead.
    env.MESHSHARE_WEB_DIR = join(process.resourcesPath, "server", "web");
  }
  return env;
}

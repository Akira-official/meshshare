import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { app, powerSaveBlocker } from "electron";
import type { HostSettings } from "@meshshare/shared";
import { isDev } from "./config";

/** Passed at sign-in so the server starts quietly in the tray, without a window. */
export const HIDDEN_FLAG = "--hidden";

const file = () => join(app.getPath("userData"), "host-settings.json");
let blocker: number | null = null;
let keepAwake = true;

function applyKeepAwake(): void {
  if (keepAwake && blocker === null) {
    // The screen may still turn off; only automatic sleep, which would cut everyone off, is held.
    blocker = powerSaveBlocker.start("prevent-app-suspension");
  } else if (!keepAwake && blocker !== null) {
    powerSaveBlocker.stop(blocker);
    blocker = null;
  }
}

export function initHostSettings(): void {
  try {
    const saved = JSON.parse(readFileSync(file(), "utf8")) as Partial<HostSettings>;
    if (typeof saved.keepAwake === "boolean") keepAwake = saved.keepAwake;
  } catch {
    /* first run */
  }
  applyKeepAwake();
}

export function getHostSettings(): HostSettings {
  return {
    keepAwake,
    openAtLogin: app.getLoginItemSettings({ args: [HIDDEN_FLAG] }).openAtLogin,
    // In development this would register the bare Electron binary.
    canOpenAtLogin: !isDev,
  };
}

export function setHostSettings(patch: Partial<HostSettings>): HostSettings {
  if (typeof patch.keepAwake === "boolean") {
    keepAwake = patch.keepAwake;
    applyKeepAwake();
    writeFileSync(file(), JSON.stringify({ keepAwake }, null, 2), "utf8");
  }
  if (typeof patch.openAtLogin === "boolean" && !isDev) {
    app.setLoginItemSettings({ openAtLogin: patch.openAtLogin, args: [HIDDEN_FLAG] });
  }
  return getHostSettings();
}

import { app, BrowserWindow, dialog, ipcMain } from "electron";
import { IpcChannel, type ServerInfo, type UpdateState } from "@meshshare/shared";
import type { AppLockService } from "./applock";
import { firewallStatus, repairFirewall } from "./firewall";
import { getHostSettings, setHostSettings } from "./hostsettings";
import { lanUrls } from "./network";
import type { UpdaterService } from "./updater";

interface IpcContext {
  port: number;
  localUrl: string;
  updater: UpdaterService;
}

/**
 * App-lock IPC is registered separately — and first — because the lock window needs it
 * while the backend may still be booting. Payload fields are re-validated here; the
 * renderer is untrusted input as far as the main process is concerned.
 */
export function registerAppLockIpc(lock: AppLockService): void {
  const str = (value: unknown): string => (typeof value === "string" ? value : "");

  ipcMain.handle(IpcChannel.AppLockGetState, () => lock.getState());
  ipcMain.handle(IpcChannel.AppLockSetup, (_e, password: unknown) => lock.setup(str(password)));
  ipcMain.handle(IpcChannel.AppLockUnlock, (_e, secret: unknown) => lock.unlock(str(secret)));
  ipcMain.handle(IpcChannel.AppLockChangePassword, (_e, payload: unknown) => {
    const { current, next } = (payload ?? {}) as Record<string, unknown>;
    return lock.changePassword(str(current), str(next));
  });
  ipcMain.handle(IpcChannel.AppLockSetEnabled, (_e, payload: unknown) => {
    const { enabled, current } = (payload ?? {}) as Record<string, unknown>;
    return lock.setEnabled(enabled === true, str(current));
  });
  ipcMain.handle(IpcChannel.AppLockTotpBegin, (_e, payload: unknown) => {
    const { current } = (payload ?? {}) as Record<string, unknown>;
    return lock.totpBegin(str(current));
  });
  ipcMain.handle(IpcChannel.AppLockTotpEnable, (_e, payload: unknown) => {
    const { code } = (payload ?? {}) as Record<string, unknown>;
    return lock.totpEnable(str(code));
  });
  ipcMain.handle(IpcChannel.AppLockTotpDisable, (_e, payload: unknown) => {
    const { current } = (payload ?? {}) as Record<string, unknown>;
    return lock.totpDisable(str(current));
  });
  ipcMain.handle(IpcChannel.AppLockRegenerateRecovery, (_e, payload: unknown) => {
    const { current } = (payload ?? {}) as Record<string, unknown>;
    return lock.regenerateRecoveryCodes(str(current));
  });
}

/**
 * Registers all main-process IPC handlers and wires updater state pushes to every window.
 * Handlers are the only privileged surface the renderer can call, mirroring the typed
 * contract in @meshshare/shared.
 */
export function registerIpc({ port, localUrl, updater }: IpcContext): void {
  ipcMain.handle(IpcChannel.GetServerInfo, (): ServerInfo => ({
    appVersion: app.getVersion(),
    platform: process.platform,
    localUrl,
    lanUrls: lanUrls(port),
    port,
  }));

  ipcMain.handle(IpcChannel.GetFirewallStatus, () => firewallStatus());
  ipcMain.handle(IpcChannel.RepairFirewall, () => repairFirewall());
  ipcMain.handle(IpcChannel.GetHostSettings, () => getHostSettings());
  ipcMain.handle(IpcChannel.SetHostSettings, (_e, patch: unknown) => {
    const { keepAwake, openAtLogin } = (patch ?? {}) as Record<string, unknown>;
    return setHostSettings({
      ...(typeof keepAwake === "boolean" && { keepAwake }),
      ...(typeof openAtLogin === "boolean" && { openAtLogin }),
    });
  });

  ipcMain.handle(IpcChannel.GetUpdateState, (): UpdateState => updater.getState());
  ipcMain.handle(IpcChannel.CheckForUpdates, () => updater.checkForUpdates());
  ipcMain.handle(IpcChannel.DownloadUpdate, () => updater.downloadUpdate());
  // Fire-and-forget: quitting the app can't return a response to the renderer.
  ipcMain.on(IpcChannel.QuitAndInstall, () => updater.quitAndInstall());

  // Native folder picker (used to choose the mirror drive). Runs on the server PC only —
  // this dialog exists solely in the desktop host, never in a LAN browser.
  ipcMain.handle(IpcChannel.SelectFolder, async (): Promise<string | null> => {
    const window = BrowserWindow.getFocusedWindow() ?? BrowserWindow.getAllWindows()[0];
    const result = window
      ? await dialog.showOpenDialog(window, { properties: ["openDirectory", "createDirectory"] })
      : await dialog.showOpenDialog({ properties: ["openDirectory", "createDirectory"] });
    return result.canceled ? null : result.filePaths[0] ?? null;
  });

  // Broadcast update-state changes to all renderer windows.
  updater.on("changed", (state: UpdateState) => {
    for (const window of BrowserWindow.getAllWindows()) {
      window.webContents.send(IpcChannel.UpdateStateChanged, state);
    }
  });
}

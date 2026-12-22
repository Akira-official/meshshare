import { contextBridge, ipcRenderer } from "electron";
import {
  IpcChannel,
  type AppLockAttemptResult,
  type AppLockRecoveryCodesResult,
  type AppLockState,
  type AppLockTotpBeginResult,
  type MeshShareBridge,
  type FirewallStatus,
  type HostSettings,
  type ServerInfo,
  type UpdateState,
} from "@meshshare/shared";

/**
 * The preload bridge: the only channel between the sandboxed renderer and the privileged
 * main process. It exposes a small, typed API on `window.meshshare`. Plain LAN browsers
 * never load this script, so `window.meshshare` is undefined there — that's how the UI
 * tells "desktop host" apart from "web client".
 */
const bridge: MeshShareBridge = {
  isDesktop: true,
  getServerInfo: () => ipcRenderer.invoke(IpcChannel.GetServerInfo) as Promise<ServerInfo>,
  getUpdateState: () => ipcRenderer.invoke(IpcChannel.GetUpdateState) as Promise<UpdateState>,
  checkForUpdates: () => ipcRenderer.invoke(IpcChannel.CheckForUpdates) as Promise<UpdateState>,
  downloadUpdate: () => ipcRenderer.invoke(IpcChannel.DownloadUpdate) as Promise<void>,
  quitAndInstall: () => void ipcRenderer.send(IpcChannel.QuitAndInstall),
  selectFolder: () => ipcRenderer.invoke(IpcChannel.SelectFolder) as Promise<string | null>,
  getFirewallStatus: () => ipcRenderer.invoke(IpcChannel.GetFirewallStatus) as Promise<FirewallStatus>,
  repairFirewall: () => ipcRenderer.invoke(IpcChannel.RepairFirewall) as Promise<FirewallStatus>,
  getHostSettings: () => ipcRenderer.invoke(IpcChannel.GetHostSettings) as Promise<HostSettings>,
  setHostSettings: (patch) =>
    ipcRenderer.invoke(IpcChannel.SetHostSettings, patch) as Promise<HostSettings>,
  onUpdateStateChanged: (listener) => {
    const handler = (_event: unknown, state: UpdateState) => listener(state);
    ipcRenderer.on(IpcChannel.UpdateStateChanged, handler);
    return () => ipcRenderer.removeListener(IpcChannel.UpdateStateChanged, handler);
  },
  applock: {
    getState: () => ipcRenderer.invoke(IpcChannel.AppLockGetState) as Promise<AppLockState>,
    setup: (password: string) =>
      ipcRenderer.invoke(IpcChannel.AppLockSetup, password) as Promise<AppLockAttemptResult>,
    unlock: (secret) =>
      ipcRenderer.invoke(IpcChannel.AppLockUnlock, secret) as Promise<AppLockAttemptResult>,
    changePassword: (current, next) =>
      ipcRenderer.invoke(IpcChannel.AppLockChangePassword, {
        current,
        next,
      }) as Promise<AppLockAttemptResult>,
    setEnabled: (enabled, current) =>
      ipcRenderer.invoke(IpcChannel.AppLockSetEnabled, {
        enabled,
        current,
      }) as Promise<AppLockAttemptResult>,
    totpBegin: (current) =>
      ipcRenderer.invoke(IpcChannel.AppLockTotpBegin, {
        current,
      }) as Promise<AppLockTotpBeginResult>,
    totpEnable: (code) =>
      ipcRenderer.invoke(IpcChannel.AppLockTotpEnable, { code }) as Promise<AppLockAttemptResult>,
    totpDisable: (current) =>
      ipcRenderer.invoke(IpcChannel.AppLockTotpDisable, {
        current,
      }) as Promise<AppLockAttemptResult>,
    regenerateRecoveryCodes: (current) =>
      ipcRenderer.invoke(IpcChannel.AppLockRegenerateRecovery, {
        current,
      }) as Promise<AppLockRecoveryCodesResult>,
  },
};

contextBridge.exposeInMainWorld("meshshare", bridge);

/**
 * The single source of truth for the contract between the Electron main process and the
 * renderer (React UI). Both sides import these types and channel names, so the desktop
 * bridge can never drift from what the UI expects.
 */

/** Lifecycle of the opportunistic (online-only) auto-updater. */
export type UpdatePhase =
  | "idle" // no check performed yet, or offline
  | "checking" // contacting the update feed
  | "not-available" // up to date
  | "available" // a newer version exists (download may be in progress)
  | "downloading" // download progress is being reported
  | "downloaded" // ready to install on next quit/restart
  | "error"; // check or download failed (e.g. no internet)

export interface UpdateProgress {
  /** 0–100. */
  percent: number;
  bytesPerSecond: number;
  transferred: number;
  total: number;
}

export interface UpdateState {
  phase: UpdatePhase;
  /** The version currently installed and running. */
  currentVersion: string;
  /** The version available to update to, when phase is available/downloading/downloaded. */
  availableVersion: string | null;
  /** Whether the host currently appears to have internet access. */
  online: boolean;
  /** Download progress, present while phase is "downloading". */
  progress: UpdateProgress | null;
  /** Human-readable error, present when phase is "error". */
  error: string | null;
  /** Optional release notes for the available version. */
  releaseNotes: string | null;
  /** Epoch millis of the last completed check. */
  lastCheckedAt: number | null;
}

/** Static info about the running server, surfaced to the UI for the "connect" panel. */
export interface ServerInfo {
  appVersion: string;
  /** e.g. "win32", "linux" (the host OS the server runs on). */
  platform: string;
  /** URL the desktop window itself is pointed at. */
  localUrl: string;
  /** LAN URLs other PCs can use, e.g. ["http://192.168.1.20:8765"]. */
  lanUrls: string[];
  /** The port the backend is listening on. */
  port: number;
}

/**
 * Whether Windows Firewall lets other PCs reach the server. "blocked" means a rule actively
 * refuses them; "missing" means no rule exists yet; "unknown" when it can't be determined.
 */
export type FirewallStatus = "open" | "blocked" | "missing" | "unknown";

/** Preferences of the PC that hosts the server. */
export interface HostSettings {
  /** Hold off automatic sleep while the server is running. */
  keepAwake: boolean;
  /** Start the server (in the tray) when this user signs in to Windows. */
  openAtLogin: boolean;
  /** False where openAtLogin is unsupported (development builds). */
  canOpenAtLogin: boolean;
}

// ── App lock (desktop host only) ─────────────────────────────────────────────
// The desktop window is gated behind a local password before the UI loads. The lock is
// entirely host-side: LAN browsers never see it (they authenticate with their accounts).

/** Snapshot of the app-lock configuration, safe to show in the UI (no secrets). */
export interface AppLockState {
  /** False only if the lock was explicitly turned off from the settings card. */
  enabled: boolean;
  /** Whether a Google Authenticator (TOTP) secret is enrolled as a backup unlock. */
  totpEnabled: boolean;
  /** How many one-time recovery codes remain unused. */
  recoveryCodesRemaining: number;
  /** True while the password is still the factory-initial one — the UI nudges to change it. */
  usingInitialPassword: boolean;
  /** True until someone chooses the first password on the lock screen. */
  needsSetup: boolean;
}

/** Result of unlock/verify style operations. Failures come back as data, never as throws. */
export interface AppLockAttemptResult {
  ok: boolean;
  /** Human-readable reason when ok is false. */
  error?: string;
  /** Present while throttled after repeated failures. */
  retryInSeconds?: number;
}

export interface AppLockTotpBeginResult extends AppLockAttemptResult {
  /** Base32 secret to enter manually in the authenticator app. */
  secret?: string;
  /** otpauth:// URI to render as a QR code. */
  otpauthUri?: string;
}

export interface AppLockRecoveryCodesResult extends AppLockAttemptResult {
  /** Plaintext one-time codes — shown exactly once, only hashes are stored. */
  codes?: string[];
}

/** IPC channel names. `invoke` = renderer→main request/response; `event` = main→renderer push. */
export const IpcChannel = {
  // invoke (request/response)
  GetServerInfo: "meshshare:get-server-info",
  GetUpdateState: "meshshare:get-update-state",
  CheckForUpdates: "meshshare:check-for-updates",
  DownloadUpdate: "meshshare:download-update",
  QuitAndInstall: "meshshare:quit-and-install",
  SelectFolder: "meshshare:select-folder",
  GetFirewallStatus: "meshshare:get-firewall-status",
  RepairFirewall: "meshshare:repair-firewall",
  GetHostSettings: "meshshare:get-host-settings",
  SetHostSettings: "meshshare:set-host-settings",
  AppLockGetState: "meshshare:applock-get-state",
  AppLockSetup: "meshshare:applock-setup",
  AppLockUnlock: "meshshare:applock-unlock",
  AppLockChangePassword: "meshshare:applock-change-password",
  AppLockSetEnabled: "meshshare:applock-set-enabled",
  AppLockTotpBegin: "meshshare:applock-totp-begin",
  AppLockTotpEnable: "meshshare:applock-totp-enable",
  AppLockTotpDisable: "meshshare:applock-totp-disable",
  AppLockRegenerateRecovery: "meshshare:applock-regenerate-recovery",
  // event (main → renderer)
  UpdateStateChanged: "meshshare:update-state-changed",
} as const;

export type IpcChannelName = (typeof IpcChannel)[keyof typeof IpcChannel];

/**
 * The API surface exposed on `window.meshshare` by the preload script. In a plain LAN
 * browser this is `undefined`; the UI uses that to distinguish desktop host vs. web client.
 */
export interface MeshShareBridge {
  readonly isDesktop: true;
  getServerInfo(): Promise<ServerInfo>;
  getUpdateState(): Promise<UpdateState>;
  checkForUpdates(): Promise<UpdateState>;
  downloadUpdate(): Promise<void>;
  quitAndInstall(): void;
  /** Open a native folder picker on the server PC (e.g. to choose a mirror drive). */
  selectFolder(): Promise<string | null>;
  getFirewallStatus(): Promise<FirewallStatus>;
  /** Fix the firewall rule. Windows shows its own administrator prompt. */
  repairFirewall(): Promise<FirewallStatus>;
  getHostSettings(): Promise<HostSettings>;
  setHostSettings(patch: Partial<HostSettings>): Promise<HostSettings>;
  /** Subscribe to update-state pushes. Returns an unsubscribe function. */
  onUpdateStateChanged(listener: (state: UpdateState) => void): () => void;
  /** App-lock management (the local password gate on opening the desktop app). */
  applock: {
    getState(): Promise<AppLockState>;
    /** Choose the first password; refused once one exists. */
    setup(password: string): Promise<AppLockAttemptResult>;
    /** Try to unlock with the password, a 6-digit authenticator code, or a recovery code. */
    unlock(secret: string): Promise<AppLockAttemptResult>;
    /**
     * Set a new password. `current` accepts the same secrets as unlock (password, TOTP or
     * recovery code) so a forgotten password can be replaced after a backup unlock.
     */
    changePassword(current: string, next: string): Promise<AppLockAttemptResult>;
    /** Turn the lock on/off. Requires a current secret, like changePassword. */
    setEnabled(enabled: boolean, current: string): Promise<AppLockAttemptResult>;
    /** Start authenticator enrollment: returns the secret + otpauth URI to scan. */
    totpBegin(current: string): Promise<AppLockTotpBeginResult>;
    /** Confirm enrollment with a code generated by the authenticator app. */
    totpEnable(code: string): Promise<AppLockAttemptResult>;
    totpDisable(current: string): Promise<AppLockAttemptResult>;
    /** Replace all recovery codes; returns the new plaintext codes exactly once. */
    regenerateRecoveryCodes(current: string): Promise<AppLockRecoveryCodesResult>;
  };
}

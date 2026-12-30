import { lookup } from "node:dns/promises";
import { EventEmitter } from "node:events";
import { app } from "electron";
import electronUpdater from "electron-updater";
import type { UpdateProgress, UpdateState } from "@meshshare/shared";
import { isDev, SIMULATE_UPDATE } from "./config";

const { autoUpdater } = electronUpdater;

/** How often to re-check for updates while the app is running (when online). */
const CHECK_INTERVAL_MS = 6 * 60 * 60 * 1000; // 6 hours
/** Host used purely to detect whether the machine currently has internet. */
const CONNECTIVITY_HOST = "github.com";

/**
 * Opportunistic auto-updater.
 *
 * The core product is fully offline/LAN. This service only reaches the internet to check
 * for a newer build, and only when the host actually has connectivity — so an air-gapped
 * install behaves normally and simply never sees an update. When a newer version exists it
 * pushes an "available" state to the UI (the "Update available" banner); the user then
 * downloads and installs on their schedule.
 */
export class UpdaterService extends EventEmitter {
  private state: UpdateState = {
    phase: "idle",
    currentVersion: app.getVersion(),
    availableVersion: null,
    online: false,
    progress: null,
    error: null,
    releaseNotes: null,
    lastCheckedAt: null,
  };

  private timer: NodeJS.Timeout | null = null;

  init(): void {
    // We surface "available" first and let the user choose to download, so autoDownload off.
    autoUpdater.autoDownload = false;
    autoUpdater.autoInstallOnAppQuit = true;
    autoUpdater.logger = null;
    if (isDev) autoUpdater.forceDevUpdateConfig = true;

    autoUpdater.on("checking-for-update", () => this.patch({ phase: "checking", error: null }));
    autoUpdater.on("update-available", (info) =>
      this.patch({
        phase: "available",
        availableVersion: info.version,
        releaseNotes: typeof info.releaseNotes === "string" ? info.releaseNotes : null,
      }),
    );
    autoUpdater.on("update-not-available", () =>
      this.patch({ phase: "not-available", availableVersion: null }),
    );
    autoUpdater.on("download-progress", (p) => {
      const progress: UpdateProgress = {
        percent: p.percent,
        bytesPerSecond: p.bytesPerSecond,
        transferred: p.transferred,
        total: p.total,
      };
      this.patch({ phase: "downloading", progress });
    });
    autoUpdater.on("update-downloaded", (info) =>
      this.patch({ phase: "downloaded", availableVersion: info.version, progress: null }),
    );
    autoUpdater.on("error", (err) =>
      this.patch({ phase: "error", error: err?.message ?? String(err) }),
    );

    // Kick off an initial check shortly after startup, then on an interval.
    setTimeout(() => void this.checkForUpdates(), 5_000);
    this.timer = setInterval(() => void this.checkForUpdates(), CHECK_INTERVAL_MS);
  }

  getState(): UpdateState {
    return this.state;
  }

  /** Returns true when the host can reach the internet (DNS resolves). */
  private async isOnline(): Promise<boolean> {
    try {
      await lookup(CONNECTIVITY_HOST);
      return true;
    } catch {
      return false;
    }
  }

  async checkForUpdates(): Promise<UpdateState> {
    // A new check would replace the download progress or the "Restart & install" button.
    if (this.state.phase === "downloading" || this.state.phase === "downloaded") return this.state;

    const online = await this.isOnline();
    this.patch({ online });

    if (!online) {
      // No internet: stay idle, never error the UI over a missing connection.
      this.patch({ phase: "idle", error: null, lastCheckedAt: Date.now() });
      return this.state;
    }

    if (SIMULATE_UPDATE) {
      this.patch({
        phase: "available",
        availableVersion: `${app.getVersion()}-demo`,
        releaseNotes: "Simulated update for local testing (MESHSHARE_SIMULATE_UPDATE=1).",
        lastCheckedAt: Date.now(),
      });
      return this.state;
    }

    if (isDev && !autoUpdater.forceDevUpdateConfig) {
      this.patch({ phase: "idle", lastCheckedAt: Date.now() });
      return this.state;
    }

    try {
      await autoUpdater.checkForUpdates();
    } catch (err) {
      this.patch({ phase: "error", error: err instanceof Error ? err.message : String(err) });
    }
    this.patch({ lastCheckedAt: Date.now() });
    return this.state;
  }

  async downloadUpdate(): Promise<void> {
    if (SIMULATE_UPDATE) {
      // Drive a fake progress bar so the flow is demoable without a release server.
      for (let percent = 0; percent <= 100; percent += 20) {
        this.patch({
          phase: "downloading",
          progress: { percent, bytesPerSecond: 5_000_000, transferred: percent, total: 100 },
        });
        await new Promise((r) => setTimeout(r, 300));
      }
      this.patch({ phase: "downloaded", progress: null });
      return;
    }
    this.patch({ phase: "downloading", progress: null, error: null });
    try {
      await autoUpdater.downloadUpdate();
    } catch (err) {
      // Keep offering the update, so a dropped connection can be retried from the banner.
      const error = err instanceof Error ? err.message : String(err);
      this.patch({ phase: "available", progress: null, error });
    }
  }

  quitAndInstall(): void {
    if (SIMULATE_UPDATE) {
      app.relaunch();
      app.quit();
      return;
    }
    // Install without the setup wizard, then start the app again so the server comes back.
    autoUpdater.quitAndInstall(true, true);
  }

  dispose(): void {
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
  }

  private patch(partial: Partial<UpdateState>): void {
    this.state = { ...this.state, ...partial };
    this.emit("changed", this.state);
  }
}

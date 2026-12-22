import { app, BrowserWindow, dialog, type Tray } from "electron";
import { AppLockService } from "./applock";
import { BackendSupervisor } from "./backend";
import { isDev, PREFERRED_PORT, WEB_DEV_URL } from "./config";
import { HIDDEN_FLAG, initHostSettings } from "./hostsettings";
import { registerAppLockIpc, registerIpc } from "./ipc";
import { createLockWindow } from "./lockwindow";
import { findFreePort } from "./network";
import { createTray } from "./tray";
import { UpdaterService } from "./updater";
import { createMainWindow } from "./window";

/**
 * Desktop host entry point. Boot order:
 *   1. Acquire a single-instance lock (only one server per machine).
 *   2. Pick the port and start the FastAPI backend (in the background).
 *   3. Put an icon in the tray. From here on the server runs until "Quit" is chosen there;
 *      closing the window only closes the window.
 *   4. Show the window (behind the lock screen if the app lock is on). Every reopening from the
 *      tray goes through the lock again, so closing the window also locks the app.
 *   5. Start the opportunistic auto-updater.
 */

let backend: BackendSupervisor | null = null;
let updater: UpdaterService | null = null;
let tray: Tray | null = null; // referenced for the app's lifetime, or Windows drops the icon
let lock: AppLockService | null = null;
let backendReady: Promise<void> = Promise.resolve();
let opening: Promise<void> | null = null;
let toldAboutTray = false;
let quitting = false;

// A single instance guarantees one backend/port/data-dir owner. A second launch just
// brings up the existing window.
if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", showWindow);
  app.on("activate", showWindow);
  app.whenReady().then(bootstrap).catch(handleFatal);
}

async function bootstrap(): Promise<void> {
  // Ties taskbar grouping and notifications to the installed shortcut.
  app.setAppUserModelId("com.vyomagroup.meshshare");
  initHostSettings();
  lock = new AppLockService();
  registerAppLockIpc(lock);

  const port = await findFreePort(PREFERRED_PORT);
  backend = new BackendSupervisor(port);
  updater = new UpdaterService();
  registerIpc({ port, localUrl: backend.baseUrl, updater });

  // Start the backend while the lock screen is up so LAN clients aren't kept waiting.
  backendReady = backend.start();
  backendReady.catch(handleFatal);
  tray = createTray(showWindow);
  updater.init();

  if (!process.argv.includes(HIDDEN_FLAG)) showWindow();
}

/** Bring up the window, creating it (and asking for the password) if it isn't open. */
function showWindow(): void {
  const [existing] = BrowserWindow.getAllWindows();
  if (existing) {
    if (existing.isMinimized()) existing.restore();
    existing.show();
    existing.focus();
    return;
  }
  opening ??= openWindow()
    .catch(handleFatal)
    .finally(() => {
      opening = null;
    });
}

async function openWindow(): Promise<void> {
  if (!backend || !lock) return;
  const uiUrl = isDev ? WEB_DEV_URL : `${backend.baseUrl}/`;

  let lockWindow: BrowserWindow | null = null;
  if (lock.isEnabled()) {
    const service = lock;
    const win = createLockWindow();
    lockWindow = win;
    const unlocked = await new Promise<boolean>((resolve) => {
      const onUnlocked = () => resolve(true);
      service.once("unlocked", onUnlocked);
      win.once("closed", () => {
        service.removeListener("unlocked", onUnlocked);
        resolve(false);
      });
    });
    if (!unlocked) return; // dismissed: stay in the tray, still serving the network
  }

  await backendReady;
  const main = createMainWindow(uiUrl);
  main.once("closed", () => {
    if (quitting || toldAboutTray) return;
    toldAboutTray = true;
    tray?.displayBalloon({
      title: "Mesh Share is still running",
      content: "Others can keep using it. To stop sharing, right-click this icon and choose Quit.",
      iconType: "info",
    });
  });
  if (lockWindow && !lockWindow.isDestroyed()) lockWindow.close();
}

async function handleFatal(error: unknown): Promise<void> {
  const message = error instanceof Error ? error.message : String(error);
  dialog.showErrorBox(
    "Mesh Share failed to start",
    `The Mesh Share server could not start.\n\n${message}`,
  );
  await shutdown();
  app.exit(1);
}

async function shutdown(): Promise<void> {
  updater?.dispose();
  tray?.destroy();
  tray = null;
  await backend?.stop();
  backend = null;
}

// Without a listener Electron would quit here; the server lives on in the tray instead.
app.on("window-all-closed", () => undefined);

// Ensure the backend child is always stopped before the process exits.
app.on("before-quit", (event) => {
  if (quitting) return;
  event.preventDefault();
  quitting = true;
  void shutdown().finally(() => app.quit());
});

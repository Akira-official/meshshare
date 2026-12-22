import { join } from "node:path";
import { app, BrowserWindow, dialog, shell } from "electron";

let quitting = false;
app.on("before-quit", () => {
  quitting = true;
});

/**
 * Creates the main host window. Security is locked down (context isolation on, node
 * integration off, sandboxed) — the renderer only reaches privileged APIs through the
 * narrow, typed preload bridge.
 */
export function createMainWindow(loadUrl: string): BrowserWindow {
  const window = new BrowserWindow({
    width: 1280,
    height: 820,
    minWidth: 940,
    minHeight: 640,
    show: false,
    backgroundColor: "#0a0d14", // matches the dark theme so there's no white flash
    title: "Mesh Share",
    icon: join(app.getAppPath(), "resources", "icon.png"),
    autoHideMenuBar: true,
    webPreferences: {
      preload: join(__dirname, "../preload/index.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
    },
  });

  window.once("ready-to-show", () => window.show());

  // Open external links (docs, release notes) in the system browser, never in-app.
  window.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith("http:") || url.startsWith("https:")) {
      void shell.openExternal(url);
    }
    return { action: "deny" };
  });

  // The page asks to stay open while it is uploading. Electron would otherwise just ignore the
  // close button without saying why.
  window.webContents.on("will-prevent-unload", (event) => {
    if (quitting) return event.preventDefault(); // already decided; the server has stopped
    const choice = dialog.showMessageBoxSync(window, {
      type: "question",
      buttons: ["Keep uploading", "Close anyway"],
      defaultId: 0,
      cancelId: 0,
      title: "Uploads in progress",
      message: "Files are still uploading from this window.",
      detail: "If you close it now, choose the same files again later to continue where they stopped.",
    });
    if (choice === 1) event.preventDefault();
  });

  void window.loadURL(loadUrl);
  return window;
}

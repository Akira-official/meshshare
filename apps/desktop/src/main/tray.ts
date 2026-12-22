import { join } from "node:path";
import { app, Menu, nativeImage, Tray } from "electron";

/**
 * Tray icon. Closing the window must not cut off everybody else on the network, so the server
 * keeps running here until someone explicitly chooses Quit.
 */
export function createTray(onOpen: () => void): Tray {
  const tray = new Tray(nativeImage.createFromPath(join(app.getAppPath(), "resources", "tray.png")));
  tray.setToolTip("Mesh Share — sharing files on your network");
  tray.setContextMenu(
    Menu.buildFromTemplate([
      { label: "Open Mesh Share", click: onOpen },
      { type: "separator" },
      { label: "Quit and stop sharing", click: () => app.quit() },
    ]),
  );
  tray.on("click", onOpen);
  tray.on("balloon-click", onOpen);
  return tray;
}

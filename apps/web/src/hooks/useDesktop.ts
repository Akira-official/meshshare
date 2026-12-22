import { useEffect, useState } from "react";
import type { ServerInfo, UpdateState } from "@meshshare/shared";

/** The desktop bridge, or null when running as a plain LAN browser client. */
export function useDesktopBridge() {
  return typeof window !== "undefined" && window.meshshare ? window.meshshare : null;
}

/**
 * Live auto-update state from the Electron shell. When running in a browser (no desktop
 * shell) this stays null and the UI simply omits update controls.
 */
export function useUpdateState(): UpdateState | null {
  const bridge = useDesktopBridge();
  const [state, setState] = useState<UpdateState | null>(null);

  useEffect(() => {
    if (!bridge) return;
    let active = true;
    void bridge.getUpdateState().then((s) => active && setState(s));
    const unsubscribe = bridge.onUpdateStateChanged(setState);
    return () => {
      active = false;
      unsubscribe();
    };
  }, [bridge]);

  return state;
}

/** Static server info (version, LAN URLs) from the desktop shell. */
export function useServerInfo(): ServerInfo | null {
  const bridge = useDesktopBridge();
  const [info, setInfo] = useState<ServerInfo | null>(null);

  useEffect(() => {
    if (!bridge) return;
    let active = true;
    void bridge.getServerInfo().then((i) => active && setInfo(i));
    return () => {
      active = false;
    };
  }, [bridge]);

  return info;
}

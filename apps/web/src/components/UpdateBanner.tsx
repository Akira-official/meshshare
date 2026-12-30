import { AnimatePresence, motion } from "framer-motion";
import { Download, Loader2, RefreshCw, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/http";
import { useDesktopBridge, useUpdateState } from "@/hooks/useDesktop";
import { formatBytes } from "@/lib/utils";

/**
 * The "Update available" banner. Renders only inside the desktop shell and only when the
 * updater has something to report — so LAN browser clients and up-to-date hosts see nothing.
 */
export function UpdateBanner() {
  const bridge = useDesktopBridge();
  const state = useUpdateState();

  const [waiting, setWaiting] = useState(false);

  // Installing restarts the server. Hold it until nobody is in the middle of a transfer.
  useEffect(() => {
    if (!waiting || !bridge) return;
    let stopped = false;
    let timer: number | undefined;
    const check = async () => {
      const busy = await apiFetch<{ active: boolean }>("/transfers").then(
        (t) => t.active,
        () => true, // can't tell: keep waiting, "Install now" is still there
      );
      if (stopped) return;
      if (busy) timer = window.setTimeout(() => void check(), 3000);
      else bridge.quitAndInstall();
    };
    void check();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [waiting, bridge]);

  if (!bridge || !state) return null;
  const show = state.phase === "available" || state.phase === "downloading" || state.phase === "downloaded";
  if (!show) return null;

  return (
    <AnimatePresence>
      <motion.div
        initial={{ opacity: 0, y: -12 }}
        animate={{ opacity: 1, y: 0 }}
        exit={{ opacity: 0, y: -12 }}
        className="mx-6 mt-4 flex items-center gap-3 rounded-xl border border-primary/30 bg-primary/10 px-4 py-3 text-sm"
      >
        <Sparkles className="h-4 w-4 shrink-0 text-primary" />

        {state.phase === "available" && (
          <>
            <span className="flex-1">
              <span className="font-medium">{state.error ? "Download failed" : "Update available"}</span>
              {state.availableVersion && (
                <span className="text-muted-foreground"> Version {state.availableVersion} is ready to download.</span>
              )}
            </span>
            <button
              onClick={() => void bridge.downloadUpdate()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 font-medium text-primary-foreground transition hover:opacity-90"
            >
              <Download className="h-3.5 w-3.5" /> {state.error ? "Try again" : "Download"}
            </button>
          </>
        )}

        {state.phase === "downloading" && (
          <span className="flex flex-1 items-center gap-2">
            <Loader2 className="h-4 w-4 animate-spin text-primary" />
            <span className="flex-1">
              Downloading update… {Math.round(state.progress?.percent ?? 0)}%
              {state.progress && (
                <span className="text-muted-foreground"> ({formatBytes(state.progress.bytesPerSecond)}/s)</span>
              )}
            </span>
          </span>
        )}

        {state.phase === "downloaded" && (
          <>
            <span className="flex-1">
              <span className="font-medium">{waiting ? "Waiting for transfers to finish." : "Update ready."}</span>
              <span className="text-muted-foreground">
                {waiting
                  ? " Mesh Share restarts by itself when nobody is uploading or downloading."
                  : ` Restart to install v${state.availableVersion}.`}
              </span>
            </span>
            {waiting && (
              <button onClick={() => setWaiting(false)} className="rounded-lg px-3 py-1.5 font-medium hover:bg-primary/10">
                Not now
              </button>
            )}
            <button
              onClick={() => (waiting ? bridge.quitAndInstall() : setWaiting(true))}
              className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 font-medium text-primary-foreground transition hover:opacity-90"
            >
              <RefreshCw className="h-3.5 w-3.5" /> {waiting ? "Install now" : "Restart & install"}
            </button>
          </>
        )}
      </motion.div>
    </AnimatePresence>
  );
}

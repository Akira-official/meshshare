import { createStore } from "@/lib/store";

/** Whether the server currently answers. */
export const onlineStore = createStore(true);

const HEALTHY_EVERY = 10_000;
const RETRY_EVERY = 2_000;
const TIMEOUT = 6_000;

/**
 * Watch the connection to the server; returns a stop function. Two misses in a row are needed
 * before reporting a problem, so one lost packet on busy Wi-Fi doesn't alarm anybody.
 */
export function watchConnection(onRecovered: () => void): () => void {
  let stopped = false;
  let misses = 0;
  let timer: ReturnType<typeof setTimeout>;

  const check = async () => {
    clearTimeout(timer);
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), TIMEOUT);
    let ok = false;
    try {
      ok = (await fetch("/api/health", { signal: controller.signal, cache: "no-store" })).ok;
    } catch {
      /* unreachable */
    }
    clearTimeout(timeout);
    if (stopped) return;
    misses = ok ? 0 : misses + 1;
    if (ok && !onlineStore.get()) {
      onlineStore.set(true);
      onRecovered();
    } else if (misses >= 2) {
      onlineStore.set(false);
    }
    timer = setTimeout(check, ok ? HEALTHY_EVERY : RETRY_EVERY);
  };

  const now = () => void check();
  timer = setTimeout(check, HEALTHY_EVERY);
  window.addEventListener("online", now);
  window.addEventListener("offline", now);
  return () => {
    stopped = true;
    clearTimeout(timer);
    window.removeEventListener("online", now);
    window.removeEventListener("offline", now);
  };
}

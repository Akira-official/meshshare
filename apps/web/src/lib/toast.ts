import { createStore } from "./store";
import { genId } from "./utils";

export interface Toast {
  id: string;
  title: string;
  message?: string;
  level: string;
  action?: { label: string; run: () => void };
}

export const toastStore = createStore<Toast[]>([]);

export function dismissToast(id: string): void {
  toastStore.set((list) => list.filter((t) => t.id !== id));
}

/** Show a short message in the corner. Errors stay a little longer so they can be read. */
export function toast(options: Omit<Toast, "id" | "level"> & { level?: string }): void {
  const item: Toast = { id: genId(), level: "success", ...options };
  toastStore.set((list) => [item, ...list].slice(0, 4));
  setTimeout(() => dismissToast(item.id), item.level === "error" || item.action ? 8000 : 4000);
}

export function toastError(title: string, error: unknown): void {
  toast({ title, message: error instanceof Error ? error.message : undefined, level: "error" });
}

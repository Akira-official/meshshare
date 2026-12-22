import { filesApi } from "@/features/files/api";
import { ApiError, apiFetch, refreshSession, toApiError } from "@/lib/http";
import { createStore } from "@/lib/store";
import { genId } from "@/lib/utils";

/**
 * Upload queue. Lives outside React, so uploads carry on while people move between pages.
 *
 * Large files go up in chunks the server appends to one partial file. When the connection drops
 * (Wi-Fi, sleep, a server restart, a new IP behind the same name) the upload waits, asks the
 * server how much arrived, and continues from exactly there.
 */

export type UploadStatus = "queued" | "uploading" | "waiting" | "done" | "error";

export interface UploadItem {
  id: string;
  file: File;
  folderId: number;
  status: UploadStatus;
  sent: number;
  speed: number;
  error?: string;
}

interface Session {
  id: string;
  received: number;
  chunk_bytes: number;
}

const PARALLEL = 3;
/** Below this, one plain request is quicker than opening an upload session. */
const SMALL_FILE = 4 * 1024 * 1024;
/** A connection that moves nothing for this long is dead, even if the browser hasn't noticed. */
const STALL_MS = 30_000;

export const uploadStore = createStore<UploadItem[]>([]);
/** Bumped as uploads finish; listeners refresh folder listings. */
export const uploadsFinished = createStore(0);

const controllers = new Map<string, AbortController>();
const sessions = new Map<string, string>();

export const isActive = (u: UploadItem) =>
  u.status === "queued" || u.status === "uploading" || u.status === "waiting";

function patch(id: string, change: Partial<UploadItem>): void {
  uploadStore.set((list) => list.map((u) => (u.id === id ? { ...u, ...change } : u)));
}

export function enqueue(files: { file: File; folderId: number }[]): void {
  if (files.length === 0) return;
  uploadStore.set((list) => [
    ...list,
    ...files.map(({ file, folderId }) => ({
      id: genId(),
      file,
      folderId,
      status: "queued" as const,
      sent: 0,
      speed: 0,
    })),
  ]);
  pump();
}

export function cancelUpload(id: string): void {
  controllers.get(id)?.abort();
  const session = sessions.get(id);
  sessions.delete(id);
  uploadStore.set((list) => list.filter((u) => u.id !== id));
  if (session) void apiFetch(`/uploads/${session}`, { method: "DELETE" }).catch(() => undefined);
  pump();
}

export function retryUpload(id: string): void {
  patch(id, { status: "queued", error: undefined });
  pump();
}

export function clearFinished(): void {
  uploadStore.set((list) => list.filter(isActive));
}

function pump(): void {
  const list = uploadStore.get();
  const running = list.filter((u) => u.status === "uploading" || u.status === "waiting").length;
  for (const item of list.filter((u) => u.status === "queued").slice(0, Math.max(0, PARALLEL - running))) {
    void run(item);
  }
}

async function run(item: UploadItem): Promise<void> {
  const controller = new AbortController();
  controllers.set(item.id, controller);
  patch(item.id, { status: "uploading" });
  try {
    await uploadWithRecovery(item, controller.signal);
    if (controller.signal.aborted) return;
    patch(item.id, { status: "done", sent: item.file.size, speed: 0 });
    uploadsFinished.set((n) => n + 1);
  } catch (err) {
    if (controller.signal.aborted) return;
    patch(item.id, {
      status: "error",
      speed: 0,
      error: err instanceof Error ? err.message : "Upload failed",
    });
  } finally {
    controllers.delete(item.id);
    pump();
  }
}

async function uploadWithRecovery(item: UploadItem, signal: AbortSignal): Promise<void> {
  let failures = 0;
  let furthest = 0;
  for (;;) {
    try {
      patch(item.id, { status: "uploading" });
      if (item.file.size <= SMALL_FILE) await uploadSmall(item, signal);
      else await uploadLarge(item, signal);
      return;
    } catch (err) {
      if (signal.aborted) throw err;
      // 0 = unreachable, 409/410 = the server had to interrupt this chunk, 50x = restarting.
      const temporary =
        err instanceof ApiError && [0, 409, 410, 500, 502, 503, 504].includes(err.status);
      if (!temporary) throw err;
      if (!(await stillReadable(item.file))) {
        throw new Error("This file was moved or changed on your PC. Add it again.");
      }
      const sent = uploadStore.get().find((u) => u.id === item.id)?.sent ?? 0;
      if (sent > furthest) failures = 0;
      furthest = Math.max(furthest, sent);
      failures += 1;
      // Being offline is waited out for as long as it takes; a server that answers but keeps
      // failing is reported.
      if (!err.isNetwork && failures > 6) throw err;
      patch(item.id, { status: "waiting", speed: 0 });
      await pause(Math.min(1000 * 1.6 ** failures, 10_000), signal);
    }
  }
}

/** A failed local read looks just like a network error, so tell them apart. */
async function stillReadable(file: File): Promise<boolean> {
  try {
    await file.slice(0, 1).arrayBuffer();
    return true;
  } catch {
    return false;
  }
}

/** Wait, but wake up at once if the PC comes back online. */
function pause(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    const finish = () => {
      clearTimeout(timer);
      window.removeEventListener("online", finish);
      signal.removeEventListener("abort", finish);
      resolve();
    };
    const timer = setTimeout(finish, ms);
    window.addEventListener("online", finish);
    signal.addEventListener("abort", finish);
  });
}

async function uploadSmall(item: UploadItem, signal: AbortSignal): Promise<void> {
  await put(filesApi.uploadUrl(item.folderId, item.file.name), item.file, item.id, 0, signal);
}

async function uploadLarge(item: UploadItem, signal: AbortSignal): Promise<void> {
  const { file } = item;
  const session = await openSession(item, signal);
  if (signal.aborted) {
    void apiFetch(`/uploads/${session.id}`, { method: "DELETE" }).catch(() => undefined);
    return;
  }
  sessions.set(item.id, session.id);
  let offset = session.received;
  while (offset < file.size) {
    const body = file.slice(offset, offset + session.chunk_bytes);
    try {
      await put(`/api/uploads/${session.id}?offset=${offset}`, body, item.id, offset, signal);
      offset += body.size;
    } catch (err) {
      if (!(err instanceof ApiError) || err.received === null) throw err;
      offset = err.received; // out of step: continue from what the server really has
    }
  }
  await apiFetch(`/uploads/${session.id}/complete`, { method: "POST", signal });
  sessions.delete(item.id);
}

async function openSession(item: UploadItem, signal: AbortSignal): Promise<Session> {
  const existing = sessions.get(item.id);
  if (existing) {
    try {
      return await apiFetch<Session>(`/uploads/${existing}`, { signal });
    } catch (err) {
      if (!(err instanceof ApiError) || err.status !== 404) throw err;
      // Possibly completed, with the answer lost on the way back: completing again confirms it.
      // Otherwise it expired, and a fresh session starts below.
      sessions.delete(item.id);
      try {
        await apiFetch(`/uploads/${existing}/complete`, { method: "POST", signal });
        return { id: existing, received: item.file.size, chunk_bytes: 1 };
      } catch (inner) {
        if (!(inner instanceof ApiError) || inner.status !== 404) throw inner;
      }
    }
  }
  const { file } = item;
  return apiFetch<Session>("/uploads", {
    method: "POST",
    signal,
    body: JSON.stringify({
      folder_id: item.folderId,
      filename: file.name,
      size: file.size,
      fingerprint: `${file.name}|${file.size}|${file.lastModified}`,
    }),
  });
}

/** PUT with progress (which fetch can't report) and stall detection. */
async function put(
  url: string,
  body: Blob,
  itemId: string,
  base: number,
  signal: AbortSignal,
  retried = false,
): Promise<void> {
  const status = await new Promise<number>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    let stall: ReturnType<typeof setTimeout>;
    const touch = () => {
      clearTimeout(stall);
      stall = setTimeout(() => xhr.abort(), STALL_MS);
    };
    const settle = () => {
      clearTimeout(stall);
      signal.removeEventListener("abort", onAbort);
    };
    const onAbort = () => xhr.abort();
    const unreachable = () => {
      settle();
      reject(new ApiError(0, "Connection lost"));
    };

    xhr.open("PUT", url);
    xhr.withCredentials = true;
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    let mark = { at: performance.now(), sent: 0 };
    xhr.upload.onprogress = (event) => {
      touch();
      const now = performance.now();
      const seconds = (now - mark.at) / 1000;
      if (seconds < 0.4) return; // a few updates a second is plenty
      const current = (event.loaded - mark.sent) / seconds;
      const previous = uploadStore.get().find((u) => u.id === itemId)?.speed ?? 0;
      patch(itemId, {
        sent: Math.min(base + event.loaded, base + body.size),
        speed: previous ? previous * 0.6 + current * 0.4 : current,
      });
      mark = { at: now, sent: event.loaded };
    };
    xhr.onerror = unreachable;
    xhr.onabort = unreachable;
    xhr.onload = () => {
      settle();
      if (xhr.status === 401 && !retried) resolve(401);
      else if (xhr.status >= 200 && xhr.status < 300) resolve(xhr.status);
      else {
        const received = xhr.getResponseHeader("X-Upload-Received");
        reject(toApiError(xhr.status, xhr.responseText, received));
      }
    };
    signal.addEventListener("abort", onAbort);
    touch();
    xhr.send(body);
  });
  if (status === 401) {
    await refreshSession();
    return put(url, body, itemId, base, signal, true);
  }
  patch(itemId, { sent: base + body.size });
}

// Closing the tab would interrupt these, so let the browser ask first.
window.addEventListener("beforeunload", (event) => {
  if (uploadStore.get().some(isActive)) event.preventDefault();
});

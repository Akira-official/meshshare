/**
 * Shared HTTP layer. Same-origin in production (FastAPI serves the SPA); proxied by Vite in
 * dev. Cookies are sent automatically (auth is httpOnly-cookie based), so callers never touch
 * tokens. Failures throw a typed {@link ApiError}; status 0 means the server was unreachable.
 */

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
    /** For uploads that are out of step: how many bytes the server actually has. */
    public readonly received: number | null = null,
  ) {
    super(message);
    this.name = "ApiError";
  }

  get isNetwork(): boolean {
    return this.status === 0;
  }
}

/** Fired when a session has truly ended, so the app can return to the sign-in page. */
export const SIGNED_OUT_EVENT = "meshshare:signed-out";

function errorDetail(text: string, fallback: string): string {
  try {
    const data = JSON.parse(text);
    if (typeof data?.detail === "string") return data.detail;
    if (Array.isArray(data?.detail) && data.detail[0]?.msg) return data.detail[0].msg;
  } catch {
    /* not JSON */
  }
  return fallback;
}

export function toApiError(status: number, body: string, received: string | null): ApiError {
  return new ApiError(
    status,
    errorDetail(body, `Request failed (${status})`),
    received === null ? null : Number(received),
  );
}

let refreshing: Promise<void> | null = null;

/**
 * Renew the 30-minute access cookie. Concurrent callers share one request, because a refresh
 * token can only be used once.
 */
export function refreshSession(): Promise<void> {
  refreshing ??= fetch("/api/auth/refresh", { method: "POST", credentials: "include" })
    .then(
      () => undefined,
      () => undefined,
    )
    .finally(() => {
      refreshing = null;
    });
  return refreshing;
}

async function send(path: string, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(`/api${path}`, {
      headers: init?.body ? { "Content-Type": "application/json" } : undefined,
      credentials: "include",
      ...init,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError(0, "Can't reach the server. Check your network connection.");
  }
}

/** Endpoints where a 401 is an answer about credentials, not an expired session. */
const NO_REFRESH = /^\/(auth\/(login|refresh|logout)|share\/)/;

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  let response = await send(path, init);
  if (response.status === 401 && !NO_REFRESH.test(path)) {
    await refreshSession();
    // Retry even if our refresh was refused: another tab may have just renewed the session.
    response = await send(path, init);
    if (response.status === 401 && path !== "/auth/me") {
      window.dispatchEvent(new Event(SIGNED_OUT_EVENT));
    }
  }

  if (!response.ok) {
    throw toApiError(
      response.status,
      await response.text().catch(() => ""),
      response.headers.get("X-Upload-Received"),
    );
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

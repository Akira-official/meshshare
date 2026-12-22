import { apiFetch } from "@/lib/http";

export interface NetworkAddress {
  url: string;
  ip: string;
  interface: string;
  kind: "lan" | "vpn" | "virtual";
  primary: boolean;
}

export interface NetworkInfo {
  hostname: string;
  port: number;
  /** Name-based addresses that survive an IP change, best first. */
  stable_urls: string[];
  addresses: NetworkAddress[];
}

export const networkApi = { get: () => apiFetch<NetworkInfo>("/network") };

const isLoopback = (host: string) => host === "localhost" || host === "[::1]" || host.startsWith("127.");
export const isIpHost = (host: string) => /^\d+\.\d+\.\d+\.\d+$/.test(host);

/** True when this page is open on the server PC itself, whose own address is useless to others. */
export const onServerPc = () => isLoopback(window.location.hostname);

const KEY = "meshshare.stable-urls";

/** Remembered so that they can still be offered once the server is no longer reachable. */
export function rememberStableUrls(urls: string[]): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(urls));
  } catch {
    /* storage unavailable */
  }
}

export function rememberedStableUrls(): string[] {
  try {
    const urls: unknown = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(urls) ? urls.filter((u): u is string => typeof u === "string") : [];
  } catch {
    return [];
  }
}

/**
 * The address to put in a link meant for someone else. On the server PC the page itself is at
 * 127.0.0.1, which would point every recipient at their own computer.
 */
export function shareableOrigin(info: NetworkInfo | undefined): string {
  if (!onServerPc()) return window.location.origin;
  const lan = info?.addresses.find((a) => a.primary && a.kind !== "virtual");
  const named = info?.stable_urls.find((u) => u.includes(".local"));
  return named ?? lan?.url ?? info?.stable_urls[0] ?? window.location.origin;
}

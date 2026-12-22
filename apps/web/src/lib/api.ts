/** Thin API client for system/health endpoints. Auth lives in features/auth/api. */

import { apiFetch } from "@/lib/http";

export { ApiError } from "@/lib/http";

export interface HealthResponse {
  status: string;
  version: string;
  uptime_seconds: number;
}

export interface SystemStats {
  cpu_percent: number;
  memory_total: number;
  memory_used: number;
  disk_total: number;
  disk_used: number;
  disk_free: number;
}

export const api = {
  health: () => apiFetch<HealthResponse>("/health"),
  system: () => apiFetch<SystemStats>("/system"),
};

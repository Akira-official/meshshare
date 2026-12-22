import { apiFetch } from "@/lib/http";

export interface MonitoringSnapshot {
  cpu: { percent: number; per_core: number[]; cores: number; frequency_mhz: number | null };
  memory: { total: number; used: number; available: number; percent: number };
  disk: { total: number; used: number; free: number; percent: number };
  temperatures: { label: string; celsius: number; high: number | null }[];
  network: { bytes_sent: number; bytes_recv: number };
  process_count: number;
  boot_time: number;
  uptime_seconds: number;
  sampled_at: number;
}

export const monitoringApi = {
  snapshot: () => apiFetch<MonitoringSnapshot>("/monitoring"),
};

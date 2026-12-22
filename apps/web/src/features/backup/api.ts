import { apiFetch } from "@/lib/http";

export interface BackupItem {
  name: string;
  created_at: string;
  created_by: string | null;
  app_version: string;
  size_bytes: number;
  file_count: number;
}

export type BackupFrequency = "hourly" | "daily" | "weekly";

export interface BackupSchedule {
  enabled: boolean;
  frequency: BackupFrequency;
  hour: number;
  minute: number;
  day_of_week: number;
  retention_count: number;
  last_run_at: string | null;
  next_run_at: string | null;
  last_status: string;
  last_error: string | null;
}

export const backupApi = {
  list: () => apiFetch<BackupItem[]>("/backups"),
  create: (label: string) =>
    apiFetch<BackupItem>("/backups", { method: "POST", body: JSON.stringify({ label }) }),
  restore: (name: string) =>
    apiFetch<{ message: string }>(`/backups/${encodeURIComponent(name)}/restore`, { method: "POST" }),
  remove: (name: string) =>
    apiFetch<{ message: string }>(`/backups/${encodeURIComponent(name)}`, { method: "DELETE" }),
  upload: async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    const res = await fetch("/api/backups/upload", { method: "POST", credentials: "include", body: form });
    if (!res.ok) {
      const detail = await res.json().catch(() => ({}));
      throw new Error(detail.detail ?? "Upload failed");
    }
    return (await res.json()) as BackupItem;
  },
  downloadUrl: (name: string) => `/api/backups/${encodeURIComponent(name)}/download`,

  getSchedule: () => apiFetch<BackupSchedule>("/backups/schedule"),
  updateSchedule: (patch: Partial<Omit<BackupSchedule, "last_run_at" | "next_run_at" | "last_status" | "last_error">>) =>
    apiFetch<BackupSchedule>("/backups/schedule", { method: "PUT", body: JSON.stringify(patch) }),
};

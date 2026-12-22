import { apiFetch } from "@/lib/http";

export interface DeviceInfo {
  id: number;
  name: string;
  status: "pending" | "approved" | "blocked";
  first_username: string | null;
  user_agent: string | null;
  first_ip: string | null;
  last_ip: string | null;
  last_seen_at: string | null;
  approved_at: string | null;
  created_at: string;
  current: boolean;
}

export interface DeviceSettings {
  require_device_approval: boolean;
}

export const devicesApi = {
  list: (statusFilter?: string) =>
    apiFetch<DeviceInfo[]>(`/devices${statusFilter ? `?status_filter=${statusFilter}` : ""}`),
  myStatus: () => apiFetch<{ status: string }>("/devices/me"),
  approve: (id: number) => apiFetch<DeviceInfo>(`/devices/${id}/approve`, { method: "POST" }),
  block: (id: number) => apiFetch<DeviceInfo>(`/devices/${id}/block`, { method: "POST" }),
  remove: (id: number) => apiFetch<{ message: string }>(`/devices/${id}`, { method: "DELETE" }),
  getSettings: () => apiFetch<DeviceSettings>("/devices/settings"),
  updateSettings: (settings: DeviceSettings) =>
    apiFetch<DeviceSettings>("/devices/settings", {
      method: "PUT",
      body: JSON.stringify(settings),
    }),
};

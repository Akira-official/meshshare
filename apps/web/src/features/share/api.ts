import { apiFetch } from "@/lib/http";

export interface ShareLink {
  id: number;
  token: string;
  url: string;
  file_id: number;
  file_name: string;
  has_password: boolean;
  allow_download: boolean;
  expires_at: string | null;
  max_downloads: number | null;
  download_count: number;
  downloads_left: number | null;
  is_expired: boolean;
  is_revoked: boolean;
  note: string;
  created_at: string;
}

export interface CreateSharePayload {
  password?: string | null;
  expires_in_hours?: number | null;
  max_downloads?: number | null;
  allow_download: boolean;
  note?: string;
}

export interface SharePublicInfo {
  file_name: string;
  size_bytes: number;
  mime_type: string;
  requires_password: boolean;
  allow_download: boolean;
  is_expired: boolean;
  is_revoked: boolean;
  downloads_left: number | null;
}

export const shareApi = {
  listForFile: (fileId: number) => apiFetch<ShareLink[]>(`/files/${fileId}/shares`),
  create: (fileId: number, payload: CreateSharePayload) =>
    apiFetch<ShareLink>(`/files/${fileId}/shares`, { method: "POST", body: JSON.stringify(payload) }),
  revoke: (shareId: number) => apiFetch<{ message: string }>(`/shares/${shareId}`, { method: "DELETE" }),
};

export const publicShareApi = {
  info: (token: string) => apiFetch<SharePublicInfo>(`/share/${token}`),
  authorize: (token: string, password: string) =>
    apiFetch<{ download_token: string; expires_in: number }>(`/share/${token}/authorize`, {
      method: "POST",
      body: JSON.stringify({ password }),
    }),
  downloadUrl: (token: string, dlToken: string, inline = false) =>
    `/api/share/${token}/download?t=${encodeURIComponent(dlToken)}${inline ? "&inline=1" : ""}`,
};

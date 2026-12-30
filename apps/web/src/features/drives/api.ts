import type { FolderNode } from "@/features/files/api";
import { apiFetch } from "@/lib/http";

/** A disk on the server PC that could be shared. */
export interface Disk {
  path: string;
  label: string;
  total_bytes: number | null;
  free_bytes: number | null;
  is_shared: boolean;
}

export interface DriveFolder {
  name: string;
  /** Relative to the drive, with forward slashes. */
  path: string;
  modified_at: string;
}

export interface DriveFile extends DriveFolder {
  size_bytes: number;
  mime_type: string;
  extension: string;
}

export interface DriveContents {
  drive: FolderNode;
  path: string;
  folders: DriveFolder[];
  files: DriveFile[];
  truncated: boolean;
}

const at = (id: number, action: string, path: string) => `/drives/${id}/${action}?path=${encodeURIComponent(path)}`;

export const drivesApi = {
  /** These three only work in the app on the server PC. */
  available: () => apiFetch<Disk[]>("/drives/available"),
  share: (body: { path: string; name: string; restricted: boolean }) =>
    apiFetch<FolderNode>("/drives", { method: "POST", body: JSON.stringify(body) }),
  stop: (id: number) => apiFetch<{ message: string }>(`/drives/${id}`, { method: "DELETE" }),

  items: (id: number, path: string) => apiFetch<DriveContents>(at(id, "items", path)),
  downloadUrl: (id: number, path: string) => `/api${at(id, "download", path)}`,
  previewUrl: (id: number, path: string) => `/api${at(id, "download", path)}&inline=1`,
};

import { apiFetch } from "@/lib/http";

export interface MirrorConfig {
  enabled: boolean;
  target_path: string;
  status: string;
  last_error: string | null;
  last_activity_at: string | null;
  files_mirrored: number;
  bytes_mirrored: number;
}

export interface MirrorResyncResult {
  files_copied: number;
  bytes_copied: number;
}

export const mirrorApi = {
  get: () => apiFetch<MirrorConfig>("/mirror"),
  update: (patch: { enabled?: boolean; target_path?: string }) =>
    apiFetch<MirrorConfig>("/mirror", { method: "PUT", body: JSON.stringify(patch) }),
  resync: () => apiFetch<MirrorResyncResult>("/mirror/resync", { method: "POST" }),
};

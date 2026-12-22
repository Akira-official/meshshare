import { apiFetch } from "@/lib/http";

export interface StorageConfig {
  custom_path: string;
  effective_path: string;
  is_custom: boolean;
  last_moved_at: string | null;
}

export interface StorageRelocateResult extends StorageConfig {
  files_moved: number;
}

export const storageApi = {
  get: () => apiFetch<StorageConfig>("/storage"),
  getUploadLimit: () => apiFetch<{ max_upload_bytes: number }>("/storage/upload-limit"),
  setUploadLimit: (max_upload_bytes: number) =>
    apiFetch<{ max_upload_bytes: number }>("/storage/upload-limit", {
      method: "PUT",
      body: JSON.stringify({ max_upload_bytes }),
    }),
  relocate: (target_path: string) =>
    apiFetch<StorageRelocateResult>("/storage", {
      method: "PUT",
      body: JSON.stringify({ target_path }),
    }),
};

import { apiFetch } from "@/lib/http";

export interface FolderNode {
  id: number;
  name: string;
  parent_id: number | null;
  owner_id: number | null;
  is_hidden: boolean;
  is_read_only: boolean;
  is_restricted: boolean;
  /** A drive shared straight from the server PC; its contents come from features/drives. */
  is_drive: boolean;
  created_at: string;
  updated_at: string;
  my_permissions: string[];
}

export interface FileNode {
  id: number;
  name: string;
  folder_id: number;
  owner_id: number | null;
  size_bytes: number;
  mime_type: string;
  extension: string;
  checksum_sha256: string | null;
  current_version: number;
  created_at: string;
  updated_at: string;
}

export interface Breadcrumb {
  id: number;
  name: string;
}

export interface FolderContents {
  folder: FolderNode | null;
  breadcrumbs: Breadcrumb[];
  folders: FolderNode[];
  files: FileNode[];
  my_permissions: string[];
}

export interface FileVersion {
  id: number;
  version_number: number;
  size_bytes: number;
  checksum_sha256: string | null;
  created_by: number | null;
  created_at: string;
  comment: string;
}

export interface FileDetail {
  file: FileNode;
  versions: FileVersion[];
}

export interface SearchResults {
  query: string;
  folders: FolderNode[];
  files: FileNode[];
  truncated: boolean;
}

export interface FilesOverview {
  recent: FileNode[];
  file_count: number;
  files_bytes: number;
  disk_total: number;
  disk_free: number;
}

export interface AccessGrant {
  kind: "role" | "user";
  id: number;
  level: "view" | "edit";
}

export interface FolderAccess {
  restricted: boolean;
  grants: AccessGrant[];
  inherited_from: string | null;
  candidates: { kind: "role" | "user"; id: number; name: string; detail: string }[];
}

export const filesApi = {
  list: (folderId: number | null) =>
    apiFetch<FolderContents>(folderId == null ? "/files/folders" : `/files/folders/${folderId}`),

  createFolder: (name: string, parentId: number | null) =>
    apiFetch<FolderNode>("/files/folders", {
      method: "POST",
      body: JSON.stringify({ name, parent_id: parentId }),
    }),

  updateFolder: (
    id: number,
    patch: Partial<{ name: string; parent_id: number | null; is_hidden: boolean; is_read_only: boolean }>,
  ) => apiFetch<FolderNode>(`/files/folders/${id}`, { method: "PATCH", body: JSON.stringify(patch) }),

  deleteFolder: (id: number) =>
    apiFetch<{ message: string }>(`/files/folders/${id}`, { method: "DELETE" }),

  /** Single-request upload for small files; large ones go through features/uploads. */
  uploadUrl: (folderId: number, filename: string) =>
    `/api/files/folders/${folderId}/upload-raw?filename=${encodeURIComponent(filename)}`,

  getAccess: (folderId: number) => apiFetch<FolderAccess>(`/files/folders/${folderId}/access`),
  setAccess: (folderId: number, rule: Pick<FolderAccess, "restricted" | "grants">) =>
    apiFetch<FolderAccess>(`/files/folders/${folderId}/access`, { method: "PUT", body: JSON.stringify(rule) }),

  overview: () => apiFetch<FilesOverview>("/files/overview"),

  detail: (fileId: number) => apiFetch<FileDetail>(`/files/${fileId}`),

  updateFile: (id: number, patch: Partial<{ name: string; folder_id: number }>) =>
    apiFetch<FileNode>(`/files/${id}`, { method: "PATCH", body: JSON.stringify(patch) }),

  deleteFile: (id: number) => apiFetch<{ message: string }>(`/files/${id}`, { method: "DELETE" }),

  restoreVersion: (fileId: number, versionId: number) =>
    apiFetch<FileNode>(`/files/${fileId}/versions/${versionId}/restore`, { method: "POST" }),

  search: (q: string) => apiFetch<SearchResults>(`/files/search?q=${encodeURIComponent(q)}`),

  downloadUrl: (fileId: number) => `/api/files/${fileId}/download`,
  previewUrl: (fileId: number) => `/api/files/${fileId}/download?inline=1`,
};

import { apiFetch } from "@/lib/http";

export interface TrashItem {
  kind: "file" | "folder";
  id: number;
  name: string;
  location: string;
  size_bytes: number;
  deleted_at: string;
}

export interface TrashContents {
  items: TrashItem[];
  total_bytes: number;
  can_purge: boolean;
}

export const trashApi = {
  list: () => apiFetch<TrashContents>("/trash"),
  restore: (kind: TrashItem["kind"], id: number) =>
    apiFetch<{ message: string }>(`/trash/${kind}/${id}/restore`, { method: "POST" }),
  purge: (kind: TrashItem["kind"], id: number) =>
    apiFetch<{ message: string }>(`/trash/${kind}/${id}`, { method: "DELETE" }),
  empty: () => apiFetch<{ message: string }>("/trash", { method: "DELETE" }),
};

import type { AuthRole, AuthUser } from "@/features/auth/api";
import { apiFetch } from "@/lib/http";

export interface PermissionInfo {
  key: string;
  label: string;
  group: string;
}

export interface CreateUserPayload {
  username: string;
  display_name: string;
  password: string;
  email?: string | null;
  department?: string | null;
  employee_id?: string | null;
  role_ids: number[];
  storage_quota_bytes?: number | null;
}

export interface UpdateUserPayload {
  display_name?: string;
  email?: string | null;
  department?: string | null;
  status?: "active" | "disabled" | "blocked";
  role_ids?: number[];
}

export interface RolePayload {
  name: string;
  description?: string;
  color?: string;
  rank?: number;
  permissions: string[];
}

export const usersApi = {
  list: () => apiFetch<AuthUser[]>("/users"),
  create: (payload: CreateUserPayload) =>
    apiFetch<AuthUser>("/users", { method: "POST", body: JSON.stringify(payload) }),
  update: (id: number, payload: UpdateUserPayload) =>
    apiFetch<AuthUser>(`/users/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),
  resetPassword: (id: number, newPassword: string) =>
    apiFetch<{ message: string }>(`/users/${id}/password`, {
      method: "POST",
      body: JSON.stringify({ new_password: newPassword }),
    }),
  remove: (id: number) => apiFetch<{ message: string }>(`/users/${id}`, { method: "DELETE" }),
};

export const rolesApi = {
  list: () => apiFetch<AuthRole[]>("/roles"),
  catalog: () => apiFetch<PermissionInfo[]>("/roles/permissions/catalog"),
  create: (payload: RolePayload) =>
    apiFetch<AuthRole>("/roles", { method: "POST", body: JSON.stringify(payload) }),
  update: (id: number, payload: Partial<RolePayload>) =>
    apiFetch<AuthRole>(`/roles/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),
  remove: (id: number) => apiFetch<{ message: string }>(`/roles/${id}`, { method: "DELETE" }),
};

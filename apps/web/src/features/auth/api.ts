import { apiFetch } from "@/lib/http";

export interface AuthRole {
  id: number;
  name: string;
  description: string;
  color: string;
  rank: number;
  is_system: boolean;
  permissions: string[];
}

export interface AuthUser {
  id: number;
  username: string;
  display_name: string;
  email: string | null;
  avatar_path: string | null;
  department: string | null;
  employee_id: string | null;
  status: string;
  storage_quota_bytes: number | null;
  storage_used_bytes: number;
  last_login_at: string | null;
  created_at: string;
  roles: AuthRole[];
  permissions: string[];
  two_factor_enabled: boolean;
}

export interface LoginPayload {
  username: string;
  password: string;
  remember_me: boolean;
  totp_code?: string;
}

/** Returned by /login when the password is right but a 2FA code is still needed. */
export interface MfaChallenge {
  mfa_required: true;
}

export function isMfaChallenge(x: AuthUser | MfaChallenge): x is MfaChallenge {
  return (x as MfaChallenge).mfa_required === true;
}

export interface PasswordChangePayload {
  current_password: string;
  new_password: string;
}

export const authApi = {
  me: () => apiFetch<AuthUser>("/auth/me"),
  login: (payload: LoginPayload) =>
    apiFetch<AuthUser | MfaChallenge>("/auth/login", { method: "POST", body: JSON.stringify(payload) }),
  logout: () => apiFetch<{ message: string }>("/auth/logout", { method: "POST" }),
  refresh: () => apiFetch<AuthUser>("/auth/refresh", { method: "POST" }),
  changePassword: (payload: PasswordChangePayload) =>
    apiFetch<{ message: string }>("/auth/password", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // ── Two-factor authentication ─────────────────────────────────────────────
  setup2fa: () =>
    apiFetch<{ secret: string; otpauth_uri: string }>("/auth/2fa/setup", { method: "POST" }),
  enable2fa: (code: string) =>
    apiFetch<{ recovery_codes: string[] }>("/auth/2fa/enable", {
      method: "POST",
      body: JSON.stringify({ code }),
    }),
  disable2fa: (password: string) =>
    apiFetch<{ message: string }>("/auth/2fa/disable", {
      method: "POST",
      body: JSON.stringify({ password }),
    }),
};

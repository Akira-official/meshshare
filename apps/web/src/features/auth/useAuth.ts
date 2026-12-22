import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import { authApi, isMfaChallenge, type AuthUser, type LoginPayload } from "./api";

const ME_KEY = ["auth", "me"] as const;

/**
 * Current authenticated user. A 401 is a normal "logged out" state, not an error to retry —
 * we swallow it and expose `user = null`. Any other failure surfaces via `error`.
 */
export function useCurrentUser() {
  const query = useQuery<AuthUser | null>({
    queryKey: ME_KEY,
    queryFn: async () => {
      try {
        return await authApi.me();
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) return null;
        throw err;
      }
    },
    staleTime: 60_000,
    retry: false,
  });

  return {
    user: query.data ?? null,
    isLoading: query.isLoading,
    isError: query.isError,
    error: query.error,
  };
}

export function useLogin() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: LoginPayload) => authApi.login(payload),
    onSuccess: (result) => {
      // A 2FA challenge is not a logged-in user — the login page prompts for the code.
      if (!isMfaChallenge(result)) queryClient.setQueryData(ME_KEY, result);
    },
  });
}

export function useLogout() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => authApi.logout(),
    onSettled: () => {
      // Drop everything: the next person at this PC must not glimpse this one's files.
      queryClient.clear();
      queryClient.setQueryData(ME_KEY, null);
    },
  });
}

/** True when the user's effective permissions include the given permission key. */
export function useHasPermission(permission: string): boolean {
  const { user } = useCurrentUser();
  if (!user) return false;
  return user.permissions.includes("ADMINISTRATOR") || user.permissions.includes(permission);
}

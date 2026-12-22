import { apiFetch } from "@/lib/http";

export interface LogEntry {
  id: number;
  timestamp: string;
  category: string;
  action: string;
  status: string;
  user_id: number | null;
  username: string | null;
  target_type: string | null;
  target_id: string | null;
  ip_address: string | null;
  user_agent: string | null;
  message: string;
  duration_ms: number | null;
}

export interface LogPage {
  items: LogEntry[];
  total: number;
  limit: number;
  offset: number;
}

export interface LogFilters {
  category?: string;
  status?: string;
  q?: string;
  limit: number;
  offset: number;
}

export const logsApi = {
  list: (filters: LogFilters) => {
    const params = new URLSearchParams();
    if (filters.category) params.set("category", filters.category);
    if (filters.status) params.set("status", filters.status);
    if (filters.q) params.set("q", filters.q);
    params.set("limit", String(filters.limit));
    params.set("offset", String(filters.offset));
    return apiFetch<LogPage>(`/logs?${params.toString()}`);
  },
};

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Loader2, ScrollText, Search } from "lucide-react";
import { useState } from "react";
import { PageHeader } from "@/components/ui/page";
import { Input } from "@/components/ui/input";
import { useDebouncedValue } from "@/hooks/useDebouncedValue";
import { logsApi } from "./api";
import { formatDateTime } from "@/lib/utils";

const CATEGORIES = ["", "auth", "permission", "file", "server", "security"];
const CATEGORY_COLORS: Record<string, string> = {
  auth: "#5865F2",
  permission: "#FAA61A",
  file: "#3BA55D",
  server: "#00A8FC",
  security: "#F04747",
};
const PAGE_SIZE = 50;

export function LogsPage() {
  const [category, setCategory] = useState("");
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const term = useDebouncedValue(q.trim(), 250);

  const logs = useQuery({
    queryKey: ["logs", category, term, offset],
    queryFn: () => logsApi.list({ category: category || undefined, q: term || undefined, limit: PAGE_SIZE, offset }),
    placeholderData: keepPreviousData, // no flash between pages/filters
    refetchInterval: 20_000,
  });

  const total = logs.data?.total ?? 0;
  const page = Math.floor(offset / PAGE_SIZE) + 1;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="px-6 py-6">
      <PageHeader icon={ScrollText} title="Activity" note={`${total.toLocaleString()} recorded event${total === 1 ? "" : "s"}`} />

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            aria-label="Search activity"
            placeholder="Search activity"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setOffset(0);
            }}
            className="w-64 pl-9"
          />
        </div>
        <select
          aria-label="Category"
          value={category}
          onChange={(e) => {
            setCategory(e.target.value);
            setOffset(0);
          }}
          className="h-10 rounded-lg border border-input bg-secondary/40 px-3 text-sm capitalize"
        >
          {CATEGORIES.map((c) => (
            <option key={c} value={c}>
              {c || "All categories"}
            </option>
          ))}
        </select>
        {logs.isFetching && <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />}
      </div>

      <div className="overflow-x-auto rounded-2xl border bg-card">
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-muted-foreground">
            <tr>
              <th className="px-4 py-3 font-medium">Time</th>
              <th className="px-4 py-3 font-medium">Category</th>
              <th className="px-4 py-3 font-medium">Action</th>
              <th className="px-4 py-3 font-medium">User</th>
              <th className="px-4 py-3 font-medium">IP</th>
              <th className="px-4 py-3 font-medium">Details</th>
            </tr>
          </thead>
          <tbody className="divide-y border-t">
            {logs.data?.items.map((log) => (
              <tr key={log.id} className="hover:bg-secondary/50">
                <td className="whitespace-nowrap px-4 py-2.5 text-xs text-muted-foreground">
                  {formatDateTime(log.timestamp)}
                </td>
                <td className="px-4 py-2.5">
                  <span
                    className="rounded-full px-2 py-0.5 text-xs font-medium capitalize"
                    style={{
                      backgroundColor: `${CATEGORY_COLORS[log.category] ?? "#747F8D"}22`,
                      color: CATEGORY_COLORS[log.category] ?? "#747F8D",
                    }}
                  >
                    {log.category}
                  </span>
                </td>
                <td className="px-4 py-2.5 capitalize">{log.action.replace(/_/g, " ")}</td>
                <td className="px-4 py-2.5">{log.username ?? "—"}</td>
                <td className="px-4 py-2.5 font-mono text-xs text-muted-foreground">{log.ip_address ?? "—"}</td>
                <td className="px-4 py-2.5">
                  <span className={log.status === "denied" || log.status === "error" ? "text-destructive" : ""}>
                    {log.message}
                  </span>
                </td>
              </tr>
            ))}
            {logs.data?.items.length === 0 && (
              <tr>
                <td colSpan={6} className="px-4 py-12 text-center text-muted-foreground">
                  No log entries match your filters.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="mt-3 flex items-center justify-between text-sm text-muted-foreground">
        <span>
          Page {page} of {pages}
        </span>
        <div className="flex gap-1">
          <button
            aria-label="Newer"
            disabled={offset === 0}
            onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
            className="rounded-lg border p-2 disabled:opacity-40 enabled:hover:bg-secondary"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>
          <button
            aria-label="Older"
            disabled={page >= pages}
            onClick={() => setOffset(offset + PAGE_SIZE)}
            className="rounded-lg border p-2 disabled:opacity-40 enabled:hover:bg-secondary"
          >
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );
}

import { useQueryClient } from "@tanstack/react-query";
import { AlertCircle, CheckCircle2, ChevronDown, Loader2, RotateCw, WifiOff, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useStore } from "@/lib/store";
import { cn, formatBytes, formatEta, formatRate } from "@/lib/utils";
import {
  cancelUpload,
  clearFinished,
  isActive,
  retryUpload,
  uploadsFinished,
  uploadStore,
  type UploadItem,
} from "./store";

/** Floating progress panel. Mounted in the app layout, so it follows people across pages. */
export function UploadPanel() {
  const items = useStore(uploadStore);
  const finished = useStore(uploadsFinished);
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(true);

  useEffect(() => {
    if (finished === 0) return;
    // Hundreds of small files can finish within a second; refresh once they settle.
    const timer = setTimeout(() => {
      void queryClient.invalidateQueries({ queryKey: ["files"] });
      void queryClient.invalidateQueries({ queryKey: ["files-overview"] });
    }, 250);
    return () => clearTimeout(timer);
  }, [finished, queryClient]);

  if (items.length === 0) return null;

  const active = items.filter(isActive);
  const failed = items.filter((u) => u.status === "error").length;
  const waiting = active.some((u) => u.status === "waiting");
  const total = items.reduce((n, u) => n + u.file.size, 0);
  const sent = items.reduce((n, u) => n + u.sent, 0);
  const speed = active.reduce((n, u) => n + u.speed, 0);
  const left = active.reduce((n, u) => n + u.file.size - u.sent, 0);
  const percent = total ? Math.floor((sent / total) * 100) : 100;

  const title = active.length
    ? `Uploading ${active.length} file${active.length === 1 ? "" : "s"}`
    : failed
      ? `${failed} upload${failed === 1 ? "" : "s"} failed`
      : "Uploads complete";
  const detail = waiting
    ? "Waiting for the connection…"
    : active.length
      ? [`${percent}%`, formatRate(speed), speed > 0 && formatEta(left / speed)].filter(Boolean).join(" · ")
      : `${items.length - failed} of ${items.length} uploaded`;

  // Show what needs attention first; a dropped folder can hold thousands of files.
  const rank = { error: 0, waiting: 1, uploading: 2, queued: 3, done: 4 };
  const visible = [...items].sort((a, b) => rank[a.status] - rank[b.status]).slice(0, 60);

  return (
    <section
      aria-label="Uploads"
      className="fixed bottom-4 right-4 z-40 w-[22rem] max-w-[calc(100vw-2rem)] overflow-hidden rounded-2xl border bg-card shadow-2xl"
    >
      <div className="flex items-center gap-3 px-4 py-3">
        <button
          className="flex min-w-0 flex-1 items-center gap-3 text-left"
          onClick={() => setOpen((o) => !o)}
          aria-expanded={open}
        >
          <StatusIcon status={waiting ? "waiting" : active.length ? "uploading" : failed ? "error" : "done"} />
          <span className="min-w-0 flex-1" role="status">
            <span className="block truncate text-sm font-medium">{title}</span>
            <span className="block truncate text-xs tabular-nums text-muted-foreground">{detail}</span>
          </span>
          <ChevronDown className={cn("h-4 w-4 text-muted-foreground transition-transform", !open && "rotate-180")} />
        </button>
        {active.length === 0 && (
          <button
            onClick={clearFinished}
            aria-label="Close uploads"
            className="rounded-lg p-1 text-muted-foreground hover:bg-secondary hover:text-foreground"
          >
            <X className="h-4 w-4" />
          </button>
        )}
      </div>
      {active.length > 0 && <Bar percent={percent} muted={waiting} />}
      {open && (
        <ul className="max-h-64 overflow-y-auto border-t scrollbar-thin">
          {visible.map((item) => (
            <Row key={item.id} item={item} />
          ))}
          {items.length > visible.length && (
            <li className="px-4 py-2 text-xs text-muted-foreground">and {items.length - visible.length} more</li>
          )}
        </ul>
      )}
    </section>
  );
}

function Row({ item }: { item: UploadItem }) {
  const percent = item.file.size ? (item.sent / item.file.size) * 100 : 0;
  return (
    <li className="flex items-center gap-3 px-4 py-2">
      <StatusIcon status={item.status} />
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm" title={item.file.name}>
          {item.file.name}
        </p>
        {item.status === "error" ? (
          <p className="text-xs text-destructive">{item.error}</p>
        ) : (
          <p className="text-xs tabular-nums text-muted-foreground">
            {item.status === "queued"
              ? "Waiting its turn"
              : item.status === "waiting"
                ? `Will continue from ${formatBytes(item.sent)}`
                : item.status === "done"
                  ? formatBytes(item.file.size)
                  : `${formatBytes(item.sent)} of ${formatBytes(item.file.size)}`}
          </p>
        )}
        {item.status === "uploading" && <Bar percent={percent} className="mt-1.5 rounded-full" />}
      </div>
      {item.status === "error" && (
        <button
          onClick={() => retryUpload(item.id)}
          aria-label={`Retry ${item.file.name}`}
          title="Retry"
          className="rounded-lg p-1.5 text-muted-foreground hover:bg-secondary hover:text-foreground"
        >
          <RotateCw className="h-3.5 w-3.5" />
        </button>
      )}
      {item.status !== "done" && (
        <button
          onClick={() => cancelUpload(item.id)}
          aria-label={`Cancel ${item.file.name}`}
          title="Cancel"
          className="rounded-lg p-1.5 text-muted-foreground hover:bg-secondary hover:text-foreground"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      )}
    </li>
  );
}

function Bar({ percent, muted, className }: { percent: number; muted?: boolean; className?: string }) {
  return (
    <div className={cn("h-1 overflow-hidden bg-secondary", className)}>
      <div
        className={cn("h-full transition-[width] duration-500", muted ? "bg-muted-foreground" : "bg-primary")}
        style={{ width: `${percent}%` }}
      />
    </div>
  );
}

function StatusIcon({ status }: { status: UploadItem["status"] }) {
  const base = "h-4 w-4 shrink-0";
  if (status === "done") return <CheckCircle2 className={cn(base, "text-success")} />;
  if (status === "error") return <AlertCircle className={cn(base, "text-destructive")} />;
  if (status === "waiting") return <WifiOff className={cn(base, "text-warning")} />;
  if (status === "uploading") return <Loader2 className={cn(base, "animate-spin text-primary")} />;
  return <span className={cn(base, "grid place-items-center")}><span className="h-1.5 w-1.5 rounded-full bg-muted-foreground" /></span>;
}

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, FolderOpen, Loader2, MonitorSmartphone, ShieldAlert } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/page";
import { useCurrentUser, useHasPermission } from "@/features/auth/useAuth";
import { filesApi, type FileNode } from "@/features/files/api";
import { FilePreview } from "@/features/files/FilePreview";
import { FileTypeIcon } from "@/features/files/FileTypeIcon";
import { networkApi } from "@/features/network/api";
import { copyText, formatBytes, formatWhen } from "@/lib/utils";
import { useDesktopBridge } from "@/hooks/useDesktop";
import { toast } from "@/lib/toast";

export function DashboardPage() {
  const { user } = useCurrentUser();
  const canView = useHasPermission("VIEW");
  const overview = useQuery({ queryKey: ["files-overview"], queryFn: filesApi.overview, enabled: canView });
  const network = useQuery({ queryKey: ["network"], queryFn: networkApi.get });
  const [preview, setPreview] = useState<FileNode | null>(null);

  const data = overview.data;
  const address = network.data?.stable_urls[0];
  const used = data ? data.disk_total - data.disk_free : 0;
  const usedPercent = data ? (used / data.disk_total) * 100 : 0;
  const low = usedPercent >= 90;

  return (
    <div className="mx-auto max-w-5xl px-6 py-6">
      <div className="mb-6 flex flex-wrap items-center gap-3">
        <h1 className="mr-auto text-2xl font-semibold tracking-tight">Hello, {user?.display_name}</h1>
        {canView && (
          <Link to="/files">
            <Button>
              <FolderOpen className="h-4 w-4" /> Open files
            </Button>
          </Link>
        )}
      </div>

      <StartingPasswordNotice />

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <section className="rounded-2xl border bg-card">
          <h2 className="border-b px-5 py-3.5 text-sm font-medium">Recently changed</h2>
          {overview.isLoading ? (
            <Loader2 className="mx-auto my-16 h-5 w-5 animate-spin text-muted-foreground" />
          ) : !data?.recent.length ? (
            <EmptyState icon={FolderOpen} title="No files yet" note="Files people upload will show up here." />
          ) : (
            <ul className="divide-y">
              {data.recent.map((file) => (
                <li key={file.id}>
                  <button
                    onClick={() => setPreview(file)}
                    className="flex w-full items-center gap-3 px-5 py-3 text-left hover:bg-secondary/50"
                  >
                    <FileTypeIcon name={file.name} />
                    <span className="min-w-0 flex-1 truncate text-sm font-medium" title={file.name}>
                      {file.name}
                    </span>
                    <span className="shrink-0 text-sm text-muted-foreground">{formatWhen(file.updated_at)}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <div className="space-y-4">
          {data && (
            <section className="rounded-2xl border bg-card p-5">
              <h2 className="text-sm font-medium">Space on the server</h2>
              <p className="mt-2 text-2xl font-semibold tabular-nums">{formatBytes(data.disk_free)} free</p>
              <div className="mt-3 h-2 overflow-hidden rounded-full bg-secondary">
                <div className={low ? "h-full bg-destructive" : "h-full bg-primary"} style={{ width: `${usedPercent}%` }} />
              </div>
              <p className="mt-2 text-sm text-muted-foreground">
                {low
                  ? "Nearly full. Empty the trash or move storage to a bigger disk."
                  : `${data.file_count.toLocaleString()} files use ${formatBytes(data.files_bytes)} of ${formatBytes(data.disk_total)}`}
              </p>
            </section>
          )}
          {address && (
            <section className="rounded-2xl border bg-card p-5">
              <h2 className="flex items-center gap-2 text-sm font-medium">
                <MonitorSmartphone className="h-4 w-4 text-primary" /> Open on another PC
              </h2>
              <button
                title="Copy"
                onClick={() => void copyText(address).then((ok) => ok && toast({ title: "Address copied" }))}
                className="mt-3 w-full break-all rounded-lg bg-secondary/60 px-3 py-2 text-left font-mono text-sm text-primary hover:bg-secondary"
              >
                {address}
              </button>
              <Link to="/connect" className="mt-3 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
                More ways to connect <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </section>
          )}
        </div>
      </div>
      {preview && (
        <FilePreview
          file={preview}
          previewUrl={filesApi.previewUrl(preview.id)}
          downloadUrl={filesApi.downloadUrl(preview.id)}
          onClose={() => setPreview(null)}
        />
      )}
    </div>
  );
}

/** On the server PC only: the app lock ships with a password every install shares. */
function StartingPasswordNotice() {
  const bridge = useDesktopBridge();
  const lock = useQuery({
    queryKey: ["app-lock"],
    queryFn: () => bridge!.applock.getState(),
    enabled: Boolean(bridge),
  });
  if (!lock.data?.enabled || !lock.data.usingInitialPassword) return null;
  return (
    <div className="mb-4 flex flex-wrap items-center gap-4 rounded-2xl border border-warning/40 bg-warning/10 p-5">
      <ShieldAlert className="h-6 w-6 shrink-0 text-warning" />
      <div className="min-w-0 flex-1 basis-64">
        <p className="font-medium">Choose your own app password</p>
        <p className="text-sm text-muted-foreground">
          Mesh Share on this PC still opens with the password it was installed with.
        </p>
      </div>
      <Link to="/security">
        <Button variant="secondary">Change it</Button>
      </Link>
    </div>
  );
}

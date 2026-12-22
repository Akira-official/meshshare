import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  FolderSearch,
  HardDrive,
  Loader2,
  Lock,
  MonitorCheck,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page";
import { Switch } from "@/components/ui/switch";
import { toastError } from "@/lib/toast";
import { useDesktopBridge } from "@/hooks/useDesktop";
import { ApiError } from "@/lib/http";
import { formatBytes } from "@/lib/utils";
import { mirrorApi } from "./api";

export function MirrorPage() {
  return (
    <div className="px-6 py-6">
      <PageHeader icon={HardDrive} title="Mirror drive" note="A live second copy of every file on a separate drive." />
      <MirrorSection />
    </div>
  );
}

/** The mirror configuration card, without a page header — reused by the Storage page. */
export function MirrorSection() {
  const bridge = useDesktopBridge();
  const queryClient = useQueryClient();
  const config = useQuery({ queryKey: ["mirror"], queryFn: mirrorApi.get, retry: false });

  const [path, setPath] = useState("");
  useEffect(() => {
    if (config.data) setPath(config.data.target_path);
  }, [config.data]);

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["mirror"] });
  const update = useMutation({
    mutationFn: (patch: { enabled?: boolean; target_path?: string }) => mirrorApi.update(patch),
    onSuccess: (data) => queryClient.setQueryData(["mirror"], data),
  });
  const resync = useMutation({ mutationFn: () => mirrorApi.resync(), onSuccess: invalidate, onError: (err) => toastError("Resync failed", err) });

  // Loopback-only: a LAN browser gets 403 here. Explain instead of showing a broken page.
  if (config.error instanceof ApiError && config.error.status === 403) {
    return <ServerOnlyNotice />;
  }
  if (config.isLoading || !config.data) {
    return <Loader2 className="mx-auto mt-24 h-6 w-6 animate-spin text-muted-foreground" />;
  }

  const data = config.data;
  const browse = async () => {
    const chosen = await bridge?.selectFolder();
    if (chosen) setPath(chosen);
  };

  return (
    <div>
      <div className="mb-3 flex items-center gap-2">
        <HardDrive className="h-4 w-4 text-primary" />
        <p className="text-sm font-medium">Secure mirror drive (optional)</p>
      </div>

      <div className="mb-4 flex items-start gap-2 rounded-xl border border-primary/30 bg-primary/10 px-4 py-3 text-sm">
        <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
        <p className="text-muted-foreground">
          The mirror drive is <span className="font-medium text-foreground">never shared over the network</span>. It
          can only be opened and set up here, on the server PC.
        </p>
      </div>

      <div className="rounded-2xl border bg-card p-5">
        <label className="mb-1.5 block text-sm font-medium">Mirror drive / folder</label>
        <div className="flex gap-2">
          <Input
            value={path}
            onChange={(e) => setPath(e.target.value)}
            placeholder="E:\MeshShareMirror"
            className="font-mono"
          />
          {bridge && (
            <Button variant="secondary" onClick={browse}>
              <FolderSearch className="h-4 w-4" /> Browse…
            </Button>
          )}
          <Button
            onClick={() => update.mutate({ target_path: path })}
            loading={update.isPending}
            disabled={path === data.target_path}
          >
            Save path
          </Button>
        </div>
        {update.isError && <p className="mt-2 text-sm text-destructive">{(update.error as Error).message}</p>}

        <div className="mt-4 border-t pt-4">
          <Switch
            checked={data.enabled}
            onChange={(enabled) => update.mutate({ enabled, target_path: path })}
            label="Mirroring"
            note={data.enabled ? "Every new file is copied to the mirror as it arrives." : "Off. Choose a drive, then switch it on."}
          />
        </div>
      </div>

      {/* Status */}
      <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-3">
        <StatusTile
          icon={data.status === "error" ? XCircle : data.enabled ? CheckCircle2 : Lock}
          label="Status"
          value={data.status === "error" ? "Error" : data.enabled ? "Active" : "Idle"}
          tone={data.status === "error" ? "bad" : data.enabled ? "good" : "muted"}
        />
        <StatusTile icon={MonitorCheck} label="Files mirrored" value={data.files_mirrored.toLocaleString()} />
        <StatusTile icon={HardDrive} label="Data mirrored" value={formatBytes(data.bytes_mirrored)} />
      </div>

      {data.last_error && (
        <p className="mt-3 text-sm text-destructive">Last error: {data.last_error}</p>
      )}

      <div className="mt-5 flex items-center gap-3">
        <Button
          variant="outline"
          onClick={() => resync.mutate()}
          loading={resync.isPending}
          disabled={!data.enabled}
        >
          <RefreshCw className="h-4 w-4" /> Resync all files now
        </Button>
        <p className="text-xs text-muted-foreground">
          Copies any files that aren't on the mirror yet (useful after connecting a new drive).
        </p>
      </div>
      {resync.isSuccess && (
        <p className="mt-2 text-sm text-success">
          Copied {resync.data.files_copied} files ({formatBytes(resync.data.bytes_copied)}).
        </p>
      )}
    </div>
  );
}

function StatusTile({
  icon: Icon,
  label,
  value,
  tone = "muted",
}: {
  icon: typeof HardDrive;
  label: string;
  value: string;
  tone?: "good" | "bad" | "muted";
}) {
  const color = tone === "good" ? "text-success" : tone === "bad" ? "text-destructive" : "text-foreground";
  return (
    <div className="rounded-2xl border bg-card p-4">
      <div className="mb-1 flex items-center gap-2 text-xs text-muted-foreground">
        <Icon className="h-4 w-4" /> {label}
      </div>
      <p className={`text-lg font-semibold ${color}`}>{value}</p>
    </div>
  );
}

function ServerOnlyNotice() {
  return (
    <div className="grid place-items-center px-6 py-24 text-center">
      <div className="mb-4 grid h-14 w-14 place-items-center rounded-2xl bg-secondary">
        <Lock className="h-7 w-7 text-muted-foreground" />
      </div>
      <h1 className="text-lg font-semibold">Server PC only</h1>
      <p className="mt-1 max-w-md text-sm text-muted-foreground">
        For security, the mirror drive can only be set up on the server PC itself, not from another computer.
      </p>
    </div>
  );
}

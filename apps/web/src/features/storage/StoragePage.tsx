import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, FolderSearch, HardDrive, Loader2, Lock, RotateCcw } from "lucide-react";
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/ui/page";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useDesktopBridge } from "@/hooks/useDesktop";
import { ApiError } from "@/lib/http";
import { MirrorSection } from "@/features/mirror/MirrorPage";
import { storageApi } from "./api";
import { UploadLimitCard } from "./UploadLimitCard";

/**
 * Storage setup — server-PC only (loopback-locked, like the mirror). Two simple sections:
 *   1. where your files live (pick any disk/folder in one click; existing files are migrated),
 *   2. the optional secure mirror drive (a live second copy).
 */
export function StoragePage() {
  const bridge = useDesktopBridge();
  const queryClient = useQueryClient();
  const config = useQuery({ queryKey: ["storage"], queryFn: storageApi.get, retry: false });

  const [path, setPath] = useState("");
  useEffect(() => {
    if (config.data) setPath(config.data.custom_path);
  }, [config.data]);

  const relocate = useMutation({
    mutationFn: (target: string) => storageApi.relocate(target),
    onSuccess: (data) => {
      queryClient.setQueryData(["storage"], data);
      queryClient.invalidateQueries({ queryKey: ["storage"] });
    },
  });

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
    <div className="px-6 py-6">
      <PageHeader icon={HardDrive} title="Storage" note="Where files are kept, how big they can be, and an optional second copy." />

      {/* ── Storage location ─────────────────────────────────────────────── */}
      <div className="rounded-2xl border bg-card p-5">
        <div className="mb-1 flex items-center gap-2">
          <HardDrive className="h-4 w-4 text-primary" />
          <p className="text-sm font-medium">Files are stored on</p>
        </div>
        <p className="mb-3 break-all font-mono text-sm text-muted-foreground">
          {data.effective_path}
          {!data.is_custom && <span className="ml-2 not-italic text-xs">(default)</span>}
        </p>

        <label className="mb-1.5 block text-sm font-medium">Move to another disk or folder</label>
        <div className="flex gap-2">
          <Input
            value={path}
            onChange={(e) => setPath(e.target.value)}
            placeholder="D:\MeshShareData"
            className="font-mono"
          />
          {bridge && (
            <Button variant="secondary" onClick={browse}>
              <FolderSearch className="h-4 w-4" /> Browse…
            </Button>
          )}
          <Button
            onClick={() => relocate.mutate(path)}
            loading={relocate.isPending}
            disabled={!path || path === data.custom_path}
          >
            Move here
          </Button>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-3">
          {data.is_custom && (
            <Button
              variant="outline"
              size="sm"
              onClick={() => relocate.mutate("")}
              loading={relocate.isPending}
            >
              <RotateCcw className="h-4 w-4" /> Reset to default
            </Button>
          )}
          <p className="text-xs text-muted-foreground">
            Existing files move there too, which can take a while.
          </p>
        </div>

        {relocate.isError && (
          <p className="mt-2 text-sm text-destructive">{(relocate.error as Error).message}</p>
        )}
        {relocate.isSuccess && (
          <p className="mt-2 flex items-center gap-1.5 text-sm text-success">
            <CheckCircle2 className="h-4 w-4" />
            Storage is now {relocate.data.is_custom ? "on your chosen disk" : "back in the default folder"}.
            Moved {relocate.data.files_moved.toLocaleString()} file
            {relocate.data.files_moved === 1 ? "" : "s"}.
          </p>
        )}
      </div>

      <UploadLimitCard />

      {/* ── Optional mirror drive ────────────────────────────────────────── */}
      <div className="mt-8">
        <MirrorSection />
      </div>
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
        For security, storage settings can only be changed directly on the server PC that runs
        Mesh Share, not from another computer on the network.
      </p>
    </div>
  );
}

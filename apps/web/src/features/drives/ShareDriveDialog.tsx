import { useMutation, useQuery } from "@tanstack/react-query";
import { FolderSearch, HardDrive, Loader2 } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import type { FolderNode } from "@/features/files/api";
import { useDesktopBridge } from "@/hooks/useDesktop";
import { cn, formatBytes } from "@/lib/utils";
import { drivesApi, type Disk } from "./api";

const titleOf = (disk: Disk) => {
  const letter = disk.path.replace(/\\$/, "");
  return disk.label ? `${disk.label} (${letter})` : `Drive ${letter}`;
};

/** Share a disk, or a folder on one, exactly where it is. Only opens in the app on the server PC. */
export function ShareDriveDialog({
  onShared,
  onClose,
}: {
  /** `choosePeople` is true when nobody but owners can open it yet. */
  onShared: (drive: FolderNode, choosePeople: boolean) => void;
  onClose: () => void;
}) {
  const bridge = useDesktopBridge();
  const disks = useQuery({ queryKey: ["drives-available"], queryFn: drivesApi.available, gcTime: 0 });
  const [path, setPath] = useState("");
  const [name, setName] = useState("");
  const [restricted, setRestricted] = useState(false);

  const share = useMutation({
    mutationFn: () => drivesApi.share({ path, name: name.trim(), restricted }),
    onSuccess: (drive) => onShared(drive, restricted),
  });

  const choose = (nextPath: string, nextName: string) => {
    share.reset();
    setPath(nextPath);
    setName(nextName);
  };
  const browse = async () => {
    const picked = await bridge?.selectFolder();
    if (picked) choose(picked, picked.split(/[\\/]/).filter(Boolean).pop() ?? picked);
  };
  const isFolder = path !== "" && !disks.data?.some((d) => d.path === path);

  return (
    <Modal
      open
      onClose={onClose}
      title="Share a drive"
      description="People open it straight from this PC. Nothing is uploaded or copied."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={() => share.mutate()} loading={share.isPending} disabled={!path || !name.trim()}>
            {restricted ? "Share and choose people" : "Share"}
          </Button>
        </>
      }
    >
      <div className="space-y-2">
        {disks.isLoading && <Loader2 className="mx-auto my-6 h-5 w-5 animate-spin text-muted-foreground" />}
        {disks.isError && <p className="text-sm text-destructive">{disks.error.message}</p>}
        {disks.data?.map((disk) => (
          <button
            key={disk.path}
            onClick={() => choose(disk.path, titleOf(disk))}
            disabled={disk.is_shared}
            aria-pressed={path === disk.path}
            className={cn(
              "flex w-full items-center gap-3 rounded-xl border px-4 py-3 text-left hover:bg-secondary/50 disabled:opacity-60",
              path === disk.path && "border-primary bg-primary/10",
            )}
          >
            <HardDrive className="h-5 w-5 shrink-0 text-primary" />
            <span className="min-w-0 flex-1">
              <span className="block truncate text-sm font-medium">{titleOf(disk)}</span>
              {disk.total_bytes !== null && (
                <span className="block text-xs text-muted-foreground">
                  {formatBytes(disk.total_bytes - (disk.free_bytes ?? 0))} used of {formatBytes(disk.total_bytes)}
                </span>
              )}
            </span>
            {disk.is_shared && <span className="text-xs text-muted-foreground">Already shared</span>}
          </button>
        ))}
        <button
          onClick={() => void browse()}
          className={cn(
            "flex w-full items-center gap-3 rounded-xl border border-dashed px-4 py-3 text-left hover:bg-secondary/50",
            isFolder && "border-solid border-primary bg-primary/10",
          )}
        >
          <FolderSearch className="h-5 w-5 shrink-0 text-muted-foreground" />
          <span className="min-w-0 flex-1">
            <span className="block text-sm font-medium">Choose a folder on this PC</span>
            <span className="block truncate text-xs text-muted-foreground">
              {isFolder ? path : "The drive with Windows on it can only be shared folder by folder."}
            </span>
          </span>
        </button>
      </div>

      {path && (
        <div className="mt-4 space-y-4">
          <label className="block">
            <span className="mb-1.5 block text-sm font-medium">Name people see</span>
            <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={255} />
          </label>
          <fieldset className="space-y-2 text-sm">
            <legend className="mb-1.5 font-medium">Who can open it</legend>
            {[
              { value: false, label: "Everyone with an account" },
              { value: true, label: "Only people and roles I choose next" },
            ].map((option) => (
              <label key={option.label} className="flex cursor-pointer items-center gap-3">
                <input
                  type="radio"
                  name="who"
                  className="h-4 w-4 accent-primary"
                  checked={restricted === option.value}
                  onChange={() => setRestricted(option.value)}
                />
                {option.label}
              </label>
            ))}
          </fieldset>
          <p className="text-sm text-muted-foreground">
            They can view and download, but not change or delete anything. Hidden and system files stay private.
          </p>
        </div>
      )}
      {share.isError && <p className="mt-3 text-sm text-destructive">{share.error.message}</p>}
    </Modal>
  );
}

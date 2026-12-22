import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Archive,
  Database,
  Download,
  HardDriveDownload,
  Loader2,
  RotateCcw,
  Trash2,
  Upload,
} from "lucide-react";
import { useRef, useState } from "react";
import { PageHeader } from "@/components/ui/page";
import { Button } from "@/components/ui/button";
import { confirm } from "@/components/ui/confirm";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { toast, toastError } from "@/lib/toast";
import { formatBytes, formatDateTime } from "@/lib/utils";
import { backupApi, type BackupItem } from "./api";
import { ScheduleCard } from "./ScheduleCard";

export function BackupPage() {
  const queryClient = useQueryClient();
  const uploadInput = useRef<HTMLInputElement>(null);
  const [label, setLabel] = useState("");
  const [restoreTarget, setRestoreTarget] = useState<BackupItem | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const backups = useQuery({ queryKey: ["backups"], queryFn: backupApi.list });
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["backups"] });

  const create = useMutation({
    mutationFn: () => backupApi.create(label),
    onSuccess: () => {
      setLabel("");
      invalidate();
      toast({ title: "Backup created" });
    },
    onError: (err) => toastError("Backup failed", err),
  });
  const remove = useMutation({ mutationFn: (name: string) => backupApi.remove(name), onSuccess: invalidate, onError: (err) => toastError("Couldn't delete the backup", err) });
  const upload = useMutation({
    mutationFn: (file: File) => backupApi.upload(file),
    onSuccess: invalidate,
  });
  const restore = useMutation({
    mutationFn: (name: string) => backupApi.restore(name),
    onSuccess: (res) => {
      setRestoreTarget(null);
      setNotice(res.message);
      invalidate();
    },
  });

  return (
    <div className="px-6 py-6">
      <PageHeader icon={Archive} title="Backup and restore" note="Each backup holds everything: accounts, files, versions and settings." />

      {notice && (
        <div className="mb-4 rounded-lg border border-success/40 bg-success/10 px-4 py-3 text-sm text-success">
          {notice}
        </div>
      )}

      <div className="mb-5">
        <ScheduleCard />
      </div>

      {/* Actions */}
      <div className="mb-5 flex flex-wrap items-end gap-3 rounded-2xl border bg-card p-4">
        <div className="flex-1">
          <label className="mb-1.5 block text-sm font-medium">Create a backup now</label>
          <div className="flex gap-2">
            <Input
              placeholder="Optional label (e.g. before-upgrade)"
              value={label}
              onChange={(e) => setLabel(e.target.value)}
              className="max-w-xs"
            />
            <Button onClick={() => create.mutate()} loading={create.isPending}>
              <Database className="h-4 w-4" /> Back up now
            </Button>
          </div>
        </div>
        <div>
          <Button variant="secondary" onClick={() => uploadInput.current?.click()} loading={upload.isPending}>
            <Upload className="h-4 w-4" /> Import backup file
          </Button>
          <input
            ref={uploadInput}
            type="file"
            accept=".zip"
            hidden
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) upload.mutate(file);
              if (uploadInput.current) uploadInput.current.value = "";
            }}
          />
        </div>
      </div>

      {upload.isError && <p className="mb-3 text-sm text-destructive">{(upload.error as Error).message}</p>}

      {/* List */}
      {backups.isLoading ? (
        <Loader2 className="mx-auto mt-12 h-6 w-6 animate-spin text-muted-foreground" />
      ) : backups.data?.length === 0 ? (
        <div className="grid place-items-center py-16 text-center">
          <HardDriveDownload className="mb-3 h-10 w-10 text-muted-foreground" />
          <p className="font-medium">No backups yet</p>
          <p className="text-sm text-muted-foreground">Create one above, or switch on automatic backups.</p>
        </div>
      ) : (
        <div className="space-y-2">
          {backups.data?.map((backup) => (
            <div key={backup.name} className="flex items-center gap-4 rounded-2xl border bg-card px-4 py-3">
              <Archive className="h-5 w-5 text-primary" />
              <div className="min-w-0 flex-1">
                <p className="truncate font-medium">{formatDateTime(backup.created_at)}</p>
                <p className="truncate text-xs text-muted-foreground">
                  {formatBytes(backup.size_bytes)} · {backup.file_count} files · v{backup.app_version}
                  {backup.created_by ? ` · by ${backup.created_by}` : ""}
                </p>
              </div>
              <div className="flex items-center gap-1">
                <a
                  href={backupApi.downloadUrl(backup.name)}
                  download
                  className="rounded-lg p-2 text-muted-foreground hover:bg-secondary hover:text-foreground"
                  title="Download"
                  aria-label="Download backup"
                >
                  <Download className="h-4 w-4" />
                </a>
                <Button variant="outline" size="sm" onClick={() => setRestoreTarget(backup)}>
                  <RotateCcw className="h-4 w-4" /> Restore
                </Button>
                <button
                  onClick={() => confirm({ title: "Delete this backup?", message: "You won't be able to restore from it any more.", action: "Delete backup", destructive: true }).then((ok) => ok && remove.mutate(backup.name))}
                  className="rounded-lg p-2 text-muted-foreground hover:bg-destructive/15 hover:text-destructive"
                  title="Delete"
                  aria-label="Delete backup"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      <Modal
        open={Boolean(restoreTarget)}
        onClose={() => setRestoreTarget(null)}
        title="Restore this backup?"
        footer={
          <>
            <Button variant="ghost" onClick={() => setRestoreTarget(null)}>
              Cancel
            </Button>
            <Button
              variant="destructive"
              loading={restore.isPending}
              onClick={() => restoreTarget && restore.mutate(restoreTarget.name)}
            >
              <RotateCcw className="h-4 w-4" /> Restore now
            </Button>
          </>
        }
      >
        <div className="flex gap-3">
          <AlertTriangle className="h-5 w-5 shrink-0 text-warning" />
          <div className="text-sm text-muted-foreground">
            <p className="mb-2">
              This replaces <span className="font-medium text-foreground">all current data</span> (database, files,
              versions and settings) with the contents of this backup.
            </p>
            <p>
              A safety backup of the current state is taken automatically first, so you can always undo. You may need
              to sign in again afterwards.
            </p>
            {restore.isError && <p className="mt-2 text-destructive">{(restore.error as Error).message}</p>}
          </div>
        </div>
      </Modal>
    </div>
  );
}

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { formatBytes, formatWhen } from "@/lib/utils";
import { filesApi, type FileNode } from "./api";

/** Version history for a file, with one-click restore of any prior version. */
export function VersionsDialog({
  file,
  onClose,
  canRestore,
}: {
  file: FileNode;
  onClose: () => void;
  canRestore: boolean;
}) {
  const queryClient = useQueryClient();
  const detail = useQuery({ queryKey: ["file", file.id], queryFn: () => filesApi.detail(file.id) });

  const restore = useMutation({
    mutationFn: (versionId: number) => filesApi.restoreVersion(file.id, versionId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["file", file.id] });
      void queryClient.invalidateQueries({ queryKey: ["files"] });
    },
  });

  return (
    <Modal open onClose={onClose} title={`Versions of ${file.name}`} description="Every change keeps the previous content.">
      {detail.isLoading ? (
        <div className="grid place-items-center py-10">
          <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
        </div>
      ) : (
        <div className="space-y-2">
          <div className="flex items-center justify-between rounded-lg border border-primary/30 bg-primary/10 px-3 py-2.5">
            <div>
              <p className="text-sm font-medium">Current version, v{detail.data?.file.current_version}</p>
              <p className="text-xs text-muted-foreground">{formatBytes(detail.data?.file.size_bytes ?? 0)}</p>
            </div>
            <span className="text-xs text-primary">Active</span>
          </div>

          {detail.data?.versions.length === 0 && (
            <p className="py-4 text-center text-sm text-muted-foreground">No previous versions yet.</p>
          )}

          {detail.data?.versions.map((version) => (
            <div key={version.id} className="flex items-center justify-between rounded-lg border px-3 py-2.5">
              <div>
                <p className="text-sm font-medium">Version {version.version_number}</p>
                <p className="text-xs text-muted-foreground">
                  {formatBytes(version.size_bytes)} · {formatWhen(version.created_at)}
                </p>
              </div>
              {canRestore && (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => restore.mutate(version.id)}
                  loading={restore.isPending && restore.variables === version.id}
                >
                  <RotateCcw className="h-3.5 w-3.5" /> Restore
                </Button>
              )}
            </div>
          ))}
        </div>
      )}
    </Modal>
  );
}
